"""真 E2E（WORKPKG-JQ）：tenant-backup-api 接真实 K8s（RealKubeClient）跑 backup list/create/delete。

链路：FastAPI（TestClient，HTTP 层）→ BackupService（业务层，骨架原样）→
RealKubeClient（kubernetes python client）→ 真实 API server → Velero controller 实际执行备份。

前置：
- KUBECONFIG 指向可用 cluster（预设 /home/ubuntu/hwyuan/lab/kubeconfig.yaml）。
- velero ns 存在、velero deployment Running、BSL default Available。

流程（全部资源以 ``t-jq-e2e``／tenant ``jqe2e`` 命名，结束清理）：
1. 建测试 namespace ＋ ConfigMap（让备份有实际内容）。
2. HTTP POST /v1/tenants/jqe2e/backups → 201，真实 velero ns 出现 Backup CR。
3. HTTP GET 列表／单笔 → 200；label 过滤（租戶隔离）在真实 API 上生效。
4. 轮询 phase 至 Completed（Velero 实际上传，snapshotVolumes=false＋FSB）。
5. 跨租戶 list 看不到该备份（真实 labelSelector 语义实测）。
6. HTTP DELETE → 204；真实 API 上 CR 消失（含 finalizer 清完）。
7. 清理 namespace。

用法：
    python3 scripts/real_e2e.py [--kubeconfig PATH] [--timeout 300] [--keep-ns]
退出码 0＝PASS，1＝FAIL。不写任何金钥。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from kubernetes import client, config  # noqa: E402
from kubernetes.client.rest import ApiException  # noqa: E402

from tenant_backup_api.app import create_app  # noqa: E402
from tenant_backup_api.auth import FakeTenantResolver  # noqa: E402
from tenant_backup_api.real_kube import RealKubeClient  # noqa: E402
from tenant_backup_api.service import BackupService  # noqa: E402

TENANT_ID = "jqe2e"
TENANT_NS = "t-jq-e2e"
OTHER_TENANT = "otherz"
VELERO_NS = "velero"

PASS, FAIL = [], []


def check(name: str, ok: bool, detail: str = "") -> bool:
    (PASS if ok else FAIL).append(name)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def preclean(real: RealKubeClient) -> None:
    """清掉之前跑殘留的 tb-jqe2e-* backup（走 DeleteBackupRequest，避免复活）。"""
    leftovers = real.list(
        "Backup", VELERO_NS, label_selector={"hwyuan.uk/tenant": TENANT_ID}
    )
    for cr in leftovers:
        name = cr["metadata"]["name"]
        print(f"[preclean] 發現殘留 backup {name}，建立 DeleteBackupRequest 清除")
        try:
            real.create(
                {
                    "apiVersion": "velero.io/v1",
                    "kind": "DeleteBackupRequest",
                    "metadata": {"name": f"dbr-{name}", "namespace": VELERO_NS},
                    "spec": {"backupName": name},
                }
            )
        except Exception as e:  # 已存在同名 DBR 等
            print(f"[preclean] {name}: {e}")
    deadline = time.time() + 180
    while time.time() < deadline:
        remaining = real.list(
            "Backup", VELERO_NS, label_selector={"hwyuan.uk/tenant": TENANT_ID}
        )
        if not remaining:
            return
        time.sleep(5)
    print(f"[preclean] 警告：180s 後仍有殘留 {len(remaining)} 筆")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kubeconfig", default="/home/ubuntu/hwyuan/lab/kubeconfig.yaml")
    ap.add_argument("--timeout", type=int, default=300, help="等待备份 Completed 的秒数")
    ap.add_argument("--keep-ns", action="store_true", help="结束不删测试 namespace")
    args = ap.parse_args()

    if os.path.exists(args.kubeconfig):
        config.load_kube_config(config_file=args.kubeconfig)
        os.environ["KUBECONFIG"] = args.kubeconfig
    else:
        config.load_incluster_config()

    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    real = RealKubeClient()
    preclean(real)

    # ---------- 0. 前置探测 ----------
    ns_list = core.list_namespace()
    check("velero namespace 存在", any(n.metadata.name == VELERO_NS for n in ns_list.items))
    dep = apps.read_namespaced_deployment("velero", VELERO_NS)
    check("velero deployment 就绪", (dep.status.ready_replicas or 0) >= 1,
          f"ready={dep.status.ready_replicas}")
    # BSL 不是 Backup/Restore kind，直接用 CustomObjectsApi 查
    bsl_items = client.CustomObjectsApi().list_namespaced_custom_object(
        group="velero.io", version="v1", namespace=VELERO_NS, plural="backupstoragelocations")
    default_bsl = [i for i in bsl_items.get("items", [])
                   if i["metadata"]["name"] == "default"]
    check("BSL default Available",
          bool(default_bsl) and default_bsl[0].get("spec", {}).get("phase") == "Available"
          or (bool(default_bsl) and default_bsl[0].get("status", {}).get("phase") == "Available"),
          f"phase={default_bsl[0].get('status', {}).get('phase') if default_bsl else 'N/A'}")

    token = f"Bearer {TENANT_ID}"
    headers = {"Authorization": token}

    # ---------- 1. 测试 namespace ----------
    try:
        core.read_namespace(TENANT_NS)
        print(f"namespace {TENANT_NS} 已存在（沿用）")
    except ApiException as e:
        if e.status != 404:
            raise
        core.create_namespace(client.V1Namespace(metadata=client.V1ObjectMeta(name=TENANT_NS)))
        print(f"已创建 namespace {TENANT_NS}")
    core.create_namespaced_config_map(
        TENANT_NS,
        client.V1ConfigMap(
            metadata=client.V1ObjectMeta(name="jq-e2e-probe"),
            data={"hello": "world", "task": "2.1a-workpkg-jq"},
        ),
    )

    # ---------- 2. 组装真链路 app ----------
    service = BackupService(client=real, velero_namespace=VELERO_NS)
    resolver = FakeTenantResolver(namespaces={TENANT_ID: TENANT_NS, OTHER_TENANT: TENANT_NS})
    app = create_app(service, resolver)
    from fastapi.testclient import TestClient

    tc = TestClient(app)

    try:
        # ---------- 3. list（初始，应为空） ----------
        r = tc.get(f"/v1/tenants/{TENANT_ID}/backups", headers=headers)
        check("HTTP GET backups（初始）→ 200 空列表", r.status_code == 200 and r.json() == [],
              f"status={r.status_code} body={r.text[:120]}")

        # ---------- 4. create → 201，真实 CR 落地 ----------
        r = tc.post(f"/v1/tenants/{TENANT_ID}/backups", headers=headers, json={})
        check("HTTP POST backups → 201", r.status_code == 201, f"status={r.status_code} body={r.text[:200]}")
        info = r.json() if r.status_code == 201 else {}
        name = info.get("name", "")
        check("命名格式 tb-jqe2e-*", name.startswith(f"tb-{TENANT_ID[:8]}-"), f"name={name}")

        cr = real.get("Backup", VELERO_NS, name)
        check("真实 API：Backup CR 存在于 velero ns", cr is not None)
        if cr:
            labels = cr["metadata"].get("labels", {})
            spec = cr.get("spec", {})
            check("CR label hwyuan.uk/tenant", labels.get("hwyuan.uk/tenant") == TENANT_ID)
            check("CR includedNamespaces=[租戶 ns]",
                  spec.get("includedNamespaces") == [TENANT_NS], f"{spec.get('includedNamespaces')}")
            check("CR snapshotVolumes=false＋FSB",
                  spec.get("snapshotVolumes") is False and spec.get("defaultVolumesToFsBackup") is True)

        # ---------- 5. get／list 投影 ----------
        r = tc.get(f"/v1/tenants/{TENANT_ID}/backups/{name}", headers=headers)
        check("HTTP GET backups/{name} → 200", r.status_code == 200, f"status={r.status_code}")
        r = tc.get(f"/v1/tenants/{TENANT_ID}/backups", headers=headers)
        check("HTTP GET backups → 含刚建的一笔",
              r.status_code == 200 and any(b["name"] == name for b in r.json()))

        # ---------- 6. 等 Velero 实际执行至 Completed ----------
        deadline = time.time() + args.timeout
        phase = "?"
        while time.time() < deadline:
            cr = real.get("Backup", VELERO_NS, name)
            phase = ((cr or {}).get("status") or {}).get("phase", "?")
            if phase in ("Completed", "PartiallyFailed", "Failed"):
                break
            time.sleep(5)
        check(f"Velero 实际执行：phase→{phase}", phase == "Completed", f"phase={phase}")
        if phase == "Completed" and cr:
            st = cr.get("status", {})
            check("备份进度 totalItems>0", (st.get("progress") or {}).get("totalItems", 0) > 0,
                  f"totalItems={(st.get('progress') or {}).get('totalItems')}")
            check("expiration 已计算（ttl 168h）", bool(st.get("expiration")),
                  f"expiration={st.get('expiration')}")

        # ---------- 7. 跨租戶隔离（真实 labelSelector） ----------
        r = tc.get(f"/v1/tenants/{OTHER_TENANT}/backups",
                   headers={"Authorization": f"Bearer {OTHER_TENANT}"})
        others = r.json() if r.status_code == 200 else []
        check("跨租戶 list 看不到该备份",
              r.status_code == 200 and all(b["name"] != name for b in others),
              f"other_count={len(others)}")
        r = tc.get(f"/v1/tenants/{OTHER_TENANT}/backups/{name}",
                   headers={"Authorization": f"Bearer {OTHER_TENANT}"})
        check("跨租戶 get → 403", r.status_code == 403, f"status={r.status_code}")

        # ---------- 8. delete → 204，CR 真消失 ----------
        r = tc.delete(f"/v1/tenants/{TENANT_ID}/backups/{name}", headers=headers)
        check("HTTP DELETE backups/{name} → 204", r.status_code == 204, f"status={r.status_code}")
        gone_deadline = time.time() + 120
        gone = real.get("Backup", VELERO_NS, name) is None
        while not gone and time.time() < gone_deadline:
            time.sleep(5)
            gone = real.get("Backup", VELERO_NS, name) is None
        check("真实 API：Backup CR 已删除（Velero 经 DBR 清 storage 后移除）", gone)
        r = tc.get(f"/v1/tenants/{TENANT_ID}/backups", headers=headers)
        check("删除后 list 不再含该笔",
              r.status_code == 200 and all(b["name"] != name for b in r.json()))

        # ---------- 8b. 复活监控（WORKPKG-JQ 缺陷回归） ----------
        # 实测：直接 delete CR 时 backup-sync controller 会在 ~60s 内把 storage
        # 中仍存在的 backup sync 回 cluster。走 DBR 路径后 storage 资料已删，
        # 等两个 sync 周期（~130s）确认不会复活。
        time.sleep(130)
        check("等待 130s（2 个 backup-sync 周期）后未复活",
              real.get("Backup", VELERO_NS, name) is None)
    finally:
        if not args.keep_ns:
            try:
                core.delete_namespace(TENANT_NS)
                print(f"已清理 namespace {TENANT_NS}")
            except ApiException as e:
                print(f"[warn] 清理 namespace 失败：{e.status} {e.reason}")

    print()
    print(f"RESULT: {'PASS' if not FAIL else 'FAIL'}（{len(PASS)} passed / {len(FAIL)} failed）")
    if FAIL:
        print("失败项：" + ", ".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())