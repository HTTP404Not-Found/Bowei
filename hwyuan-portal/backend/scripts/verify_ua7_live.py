"""UA7 真測探针（工作包 UA7；task 1.36b／1.38／1.49／2.3／2.4）。

目的：驗證 backend 的真實 client／provisioner 接線在**真實 AWS 與 Lab
集群**上可用（離線 pytest 只覆蓋 Fake／注入路徑，不能證明真接線）。

探针（各自獨立，失敗不阻斷後續；全部自帶清理）：

- ``sm``    ：1.36b ``AwsSecretsManager`` put→get→exists→delete 往返
              （测试密钥名 ``hwyuan/tenants/ua7-live-probe/registries/probe``，
              载荷不含任何真实凭证；结束后删除）。
- ``sns``   ：2.3 ``create_boto_sns_notifier`` → 真实 SNS topic publish
              （topic 取自 ``ABUSE_ALERT_SNS_TOPIC_ARN`` 或预设 abuse-alerts；
              subject 带 ``ua7_live_probe`` 标记，订阅端会收到一封测试信）。
- ``acm``   ：2.4 ``apply_cert_backend("acm")`` 注入路径＋``acm_dns_provisioner``
              真实 ``request_certificate``（DNS 验证法），describe 确认状态后
              立即 ``delete_certificate`` 清理。
- ``argocd``：1.38 ``KubectlArgoCDClient.from_env`` apply→list→delete 一个测试
              Application（manual sync，不部署任何资源；结束后删除）。
- ``trust`` ：1.49 ``create_kubernetes_syncer`` → 建测试 namespace、下发
              ``hwyuan.trust-level`` 标签、读回、删除；另测非法 namespace 名
              必抛 ``TrustSyncError``。

用法：
    AWS_PROFILE=hwyuan KUBECONFIG=/path/kubeconfig.yaml \
    .venv/bin/python scripts/verify_ua7_live.py            # 全部探针
    .venv/bin/python scripts/verify_ua7_live.py --only sm,acm

环境：凭证全部来自环境（``AWS_PROFILE``／default chain／``KUBECONFIG``）；
本脚本不读取、不写入、不打印任何金钥内容。

退出码：0＝全部通过；1＝任一探针失败（标「待处理」依据）。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# --- 探针常量（全部为测试用假资料，不含真实凭证） -------------------------
PROBE_REGION = os.environ.get("AWS_REGION") or "us-west-2"
PROBE_SECRET = "hwyuan/tenants/ua7-live-probe/registries/probe"
DEFAULT_SNS_TOPIC = "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts"
DEFAULT_ARGOCD_REPO = (
    "git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git"
)
PROBE_DOMAIN = "ua7-live-probe.hwyuan.uk"
PROBE_APP = "ua7-live-probe"
PROBE_NS = "ua7-trust-probe"


def _result(name: str, ok: bool, detail: str) -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    return ok


# --- 1.36b Secrets Manager 往返 -------------------------------------------
def probe_sm() -> bool:
    from app.services.secrets_manager import AwsSecretsManager

    try:
        mgr = AwsSecretsManager(region=PROBE_REGION)
        ref = mgr.put_secret(PROBE_SECRET, {"probe": "ua7", "note": "verify_ua7_live"})
        got = mgr.get_secret(ref)
        exists = mgr.secret_exists(ref)
        mgr.delete_secret(ref)
        after = mgr.get_secret(ref)
        ok = bool(got) and got.get("probe") == "ua7" and exists and after is None
        return _result("sm(1.36b)", ok, f"put→get={got is not None} exists={exists} 删除后={after is None}")
    except Exception as exc:
        return _result("sm(1.36b)", False, f"{type(exc).__name__}: {exc}")


# --- 2.3 SNS 真实发布 -------------------------------------------------------
def probe_sns() -> bool:
    from app.services.sns_boto import create_boto_sns_notifier

    topic = os.environ.get("ABUSE_ALERT_SNS_TOPIC_ARN") or DEFAULT_SNS_TOPIC
    try:
        notifier = create_boto_sns_notifier(topic_arn=topic, region=PROBE_REGION)
        notifier.notify(
            "ua7_live_probe",
            "ua7-probe",
            {"note": "WORKPKG-UA7 真测（测试消息，可忽略）", "probe": True},
        )
        return _result("sns(2.3)", True, f"已 publish 至 {topic}")
    except Exception as exc:
        return _result("sns(2.3)", False, f"{type(exc).__name__}: {exc}")


# --- 2.4 ACM provisioner 真请求＋清理 --------------------------------------
def probe_acm() -> bool:
    from app.services.certs_boto import (
        acm_dns_provisioner,
        apply_cert_backend,
        create_boto_acm_client,
    )

    arn = None
    try:
        used = apply_cert_backend("acm")  # 注入路径（进程内生效）
        if used != "acm":
            return _result("acm(2.4)", False, f"apply_cert_backend 回 {used}（期望 acm）")
        client = create_boto_acm_client(region=PROBE_REGION)
        arn = acm_dns_provisioner(PROBE_DOMAIN, client=client)
        if not arn:
            return _result("acm(2.4)", False, "request_certificate 回 None（检查 AWS 权限）")
        status = client.describe_certificate(CertificateArn=arn)["Certificate"]["Status"]
        client.delete_certificate(CertificateArn=arn)
        return _result("acm(2.4)", True, f"注入={used}；请求 {PROBE_DOMAIN} → {status}；已删除清理")
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        if arn:
            try:
                create_boto_acm_client(region=PROBE_REGION).delete_certificate(CertificateArn=arn)
                detail += "（已尽力删除残留凭证）"
            except Exception:
                detail += "（残留凭证删除失败，需人工清理）"
        return _result("acm(2.4)", False, detail)


# --- 1.38 ArgoCD client 真 CRUD --------------------------------------------
def probe_argocd() -> bool:
    from app.services.app_reconciler import AppSpec
    from app.services.argocd_kubectl import KubectlArgoCDClient, KubectlError

    repo = os.environ.get("ARGOCD_REPO_URL") or DEFAULT_ARGOCD_REPO
    try:
        client = KubectlArgoCDClient.from_env(repo_url=repo)
        spec = AppSpec(name=PROBE_APP, image="probe:latest", replicas=1,
                       values={"probe": "ua7"})
        client.apply(spec)
        names = [a.name for a in client.list_applications()]
        present = PROBE_APP in names
        client.delete(PROBE_APP)
        gone = False
        for _ in range(10):  # 删除后最多等 10s
            time.sleep(1)
            if PROBE_APP not in [a.name for a in client.list_applications()]:
                gone = True
                break
        ok = present and gone
        return _result("argocd(1.38)", ok,
                       f"apply→list 含={present}→delete 消失={gone}（repo={repo}，manual sync 不部署）")
    except KubectlError as exc:
        return _result("argocd(1.38)", False, f"KubectlError: {exc}")
    except Exception as exc:
        return _result("argocd(1.38)", False, f"{type(exc).__name__}: {exc}")


# --- 1.49 Trust 标签同步真测 -------------------------------------------------
def probe_trust() -> bool:
    from app.services.trust import TRUST_LABEL_KEY
    from app.services.trust_k8s import (
        KubernetesNamespaceLabelSyncer,
        TrustSyncError,
        create_kubernetes_syncer,
    )
    from kubernetes import client as k8s

    syncer: KubernetesNamespaceLabelSyncer | None = None
    try:
        syncer = create_kubernetes_syncer()
        core = syncer.core_api
        # 清掉可能的残留
        try:
            core.delete_namespace(PROBE_NS)
            time.sleep(2)
        except Exception:
            pass
        core.create_namespace(k8s.V1Namespace(
            metadata=k8s.V1ObjectMeta(name=PROBE_NS)))
        for _ in range(30):  # 等 namespace Active
            ns = core.read_namespace(PROBE_NS)
            if (ns.status.phase or "") == "Active":
                break
            time.sleep(1)
        syncer.sync_namespace_labels(PROBE_NS, {TRUST_LABEL_KEY: "standard"})
        ns = core.read_namespace(PROBE_NS)
        label = (ns.metadata.labels or {}).get(TRUST_LABEL_KEY)
        # 负面：非法名称必须抛 TrustSyncError（不打 API）
        neg = False
        try:
            syncer.sync_namespace_labels("INVALID_NS", {TRUST_LABEL_KEY: "standard"})
        except TrustSyncError:
            neg = True
        core.delete_namespace(PROBE_NS)
        ok = label == "standard" and neg
        return _result("trust(1.49)", ok,
                       f"标签下发={label!r}（期望 'standard'）；非法名拒绝={neg}")
    except Exception as exc:
        return _result("trust(1.49)", False, f"{type(exc).__name__}: {exc}")
    finally:
        if syncer is not None:
            try:
                syncer.core_api.delete_namespace(PROBE_NS)
            except Exception:
                pass


# --- 2.4 域名 E2E：真 Route53＋真 DNS＋真 ACM → active ---------------------
def probe_domains() -> bool:
    """完整狀態機真測：create_domain → Route53 寫入 TXT/CNAME → dig 真解析
    → verify_domain（TXT→CNAME→ACM provisioner）→ 应到 ``active``。

    探针網域 ``ua7-live-probe.apps.hwyuan.uk``（委派 zona 下）；finally
    必清理：Route53 記錄＋ACM 憑證＋resolver/provisioner 重設。
    """
    import re
    import subprocess
    import time as _time

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import config as config_mod
    from app.db import Base
    from app.models import App, DomainStatus, Tenant
    from app.services import domains as domains_svc
    from app.services.certs_boto import apply_cert_backend, create_boto_acm_client
    from app.services.route53 import DNSRecord
    from app.services.route53_boto import create_boto_route53_client

    domain = "ua7-live-probe.apps.hwyuan.uk"
    zone = "apps.hwyuan.uk"
    cname_target = "ingress.hwyuan.uk"
    r53 = None
    acm_arn: str | None = None
    _ns_cache: list[str] = []
    try:
        os.environ.setdefault("AWS_REGION", PROBE_REGION)
        # settings 为 frozen dataclass：以 replace 产生新实例替换模块属性
        # （verify_domain 在函数内 import settings，会取到新值）。
        import dataclasses

        config_mod.settings = dataclasses.replace(
            config_mod.settings, custom_domain_cname_target=cname_target
        )

        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
        tenant = Tenant(username="ua7probe", namespace="ua7probe")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
        app_row = App(tenant_id=tenant.id, name="ua7probe", image="probe:latest")
        db.add(app_row)
        db.commit()
        db.refresh(app_row)
        row = domains_svc.create_domain(
            db, tenant_id=tenant.id, app_id=app_row.id, domain=domain
        )

        # 真 Route53：TXT（所有權）＋CNAME（指向平台 ingress target）
        r53 = create_boto_route53_client(region=PROBE_REGION)
        r53.upsert_record(zone, DNSRecord(
            name=f"_hwyuan-verify.{domain}", type="TXT",
            values=[row.verification_token], ttl=60))
        r53.upsert_record(zone, DNSRecord(
            name=domain, type="CNAME", values=[cname_target], ttl=60))

        def dig_resolver(name: str, rtype: str) -> list[str]:
            # 直問 zona 權威 NS（本地 stub resolver 對新記錄有負快取，
            # 權威回答無傳播延遲）。NS 清單快取；逐个 NS 尝试直到有答案。
            nonlocal _ns_cache
            if not _ns_cache:
                out = subprocess.run(
                    ["dig", "+short", "NS", zone],
                    capture_output=True, text=True, timeout=15,
                ).stdout
                _ns_cache = [l.strip() for l in out.splitlines() if l.strip()]
            vals: list[str] = []
            for ns in (_ns_cache or [None]):
                cmd = ["dig", "+short"]
                if ns:
                    cmd.append(f"@{ns}")
                cmd += [name, rtype, "+time=5", "+tries=2"]
                try:
                    out = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=20
                    ).stdout
                except Exception:
                    continue
                for line in out.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if rtype == "TXT":
                        vals.extend(re.findall(r'"((?:[^"\\]|\\.)*)"', line))
                    else:
                        vals.append(line)
            return vals

        domains_svc.set_dns_resolver(dig_resolver)
        used = apply_cert_backend("acm")  # 注入路徑：真 ACM provisioner
        if used != "acm":
            return _result("domains(2.4)", False, f"CERT_BACKEND 注入回 {used}（期望 acm）")

        # 等真 DNS 傳播（Route53  public zona 通常數秒；上限 90s）
        deadline = _time.time() + 90
        txt_ok = False
        while _time.time() < deadline:
            vals = dig_resolver(f"_hwyuan-verify.{domain}", "TXT")
            if row.verification_token in [v.strip('"') for v in vals]:
                txt_ok = True
                break
            _time.sleep(5)
        if not txt_ok:
            return _result("domains(2.4)", False, "DNS 傳播逾時：dig 未見 TXT token（90s）")

        # verify_domain 單次解析可能遇到瞬時 NS 超时；重試至多 3 次
        result = None
        for attempt in range(3):
            result = domains_svc.verify_domain(db, row)
            if result.status is DomainStatus.ACTIVE:
                break
            if attempt < 2:
                _time.sleep(10)
        acm_arn = result.certificate_ref
        ok = result.status is DomainStatus.ACTIVE and (acm_arn or "").startswith("arn:aws:acm")
        detail = (f"status={result.status.value}；txt={result.txt_verified_at is not None}"
                  f"；cname={result.cname_verified_at is not None}；cert={'有 ARN' if acm_arn else '無'}")
        if result.last_error:
            detail += f"；last_error={result.last_error}"
        return _result("domains(2.4)", ok, detail)
    except Exception as exc:
        return _result("domains(2.4)", False, f"{type(exc).__name__}: {exc}")
    finally:
        # 清理：Route53 記錄＋ACM 憑證＋進程內注入重設
        try:
            if r53 is not None:
                r53.delete_record(zone, f"_hwyuan-verify.{domain}", "TXT")
                r53.delete_record(zone, domain, "CNAME")
        except Exception:
            pass
        if acm_arn:
            try:
                create_boto_acm_client(region=PROBE_REGION).delete_certificate(
                    CertificateArn=acm_arn)
            except Exception:
                pass
        domains_svc.set_dns_resolver(None)
        domains_svc.set_certificate_provisioner(None)
        try:
            db.close()
        except Exception:
            pass


PROBES = {
    "sm": probe_sm,
    "sns": probe_sns,
    "acm": probe_acm,
    "argocd": probe_argocd,
    "trust": probe_trust,
    "domains": probe_domains,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="UA7 真测探针（见模块 docstring）")
    parser.add_argument("--only", default="",
                        help="逗号分隔探针清单（sm,sns,acm,argocd,trust）；默认全部")
    args = parser.parse_args()
    selected = [p.strip() for p in args.only.split(",") if p.strip()] or list(PROBES)
    unknown = [p for p in selected if p not in PROBES]
    if unknown:
        parser.error(f"未知探针：{unknown}（可选：{list(PROBES)}）")
    results = {name: PROBES[name]() for name in selected}
    failed = [n for n, ok in results.items() if not ok]
    print(f"\n总结：{len(results) - len(failed)}/{len(results)} 通过"
          + (f"；失败：{failed}（依规则标「待处理」）" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
