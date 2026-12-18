"""WORKPKG-PR6 P1-4：自訂網域的集群路由（IngressRoute ＋ cert-manager Certificate）。

``CustomDomain`` 進入 ``active`` 後，由 ``domain_sync`` 任務在租戶 ns
（``t-<username>``）生成兩個資源（名稱 ``cd-<domain-slug>``，不含 app 資訊——
孤兒清理只需 domain＋namespace）：

1. ``cert-manager.io/v1 Certificate``：dnsNames=[domain]，issuer
   ``letsencrypt-prod``（HTTP01——網域已 CNAME 到平台 NLB，LE 經 NLB:80
   存取 Traefik web entrypoint 驗證），secretName 供 IngressRoute tls 使用。
2. ``traefik.io/v1alpha1 IngressRoute``：entryPoints=[websecure]，
   ``Host(`<domain>`)`` → app Service（``<tenant.username>--<app.name>``，
   與 ArgoCD chart／direct_deploy 同命名，主埠名 ``http``）。

為何 ACM 與 cert-manager 並存：ACM 憑證無法匯出私鑰，Traefik 用不到；
ACM 作為網域所有權驗證閘門（P1-3，ISSUED 才標 active），實際 TLS 終止
用集群內簽發的 LE 憑證（與 ``cloud-hwyuan-uk`` 同範式，已有 Ready 先例）。

RBAC：租戶 ns Role（Kyverno ``portal-tenant-rbac``）既有 ``traefik.io/
ingressroutes`` 全 CRUD；本包新增 ``cert-manager.io/certificates``
（policies/kyverno/portal-tenant-rbac.yaml）。

執行器可注入（``apply_manifests(manifests, runner=…)``），預設為 kubectl
子行程；測試不打網路、不呼叫真 kubectl。
"""
from __future__ import annotations

import json
import logging
import subprocess
from typing import Callable, Optional

logger = logging.getLogger(__name__)

DEFAULT_ISSUER = "letsencrypt-prod"
DEFAULT_ENTRY_POINT = "websecure"
MANAGED_BY_LABEL = "hwyuan.uk/managed-by"
MANAGED_BY_VALUE = "domain-sync"
DEFAULT_KUBECTL_TIMEOUT_S = 120.0


def domain_slug(domain: str) -> str:
    """網域 → k8s 資源名稱片段（RFC1123：僅英數字與連字號）。"""
    slug = "".join(c if c.isalnum() else "-" for c in domain.lower()).strip("-")
    return slug or "domain"


def route_name(domain: str) -> str:
    return f"cd-{domain_slug(domain)}"


def tls_secret_name(domain: str) -> str:
    return f"{route_name(domain)}-tls"


def build_manifests(
    domain: str,
    namespace: str,
    service_name: str,
    issuer: str = DEFAULT_ISSUER,
    entry_point: str = DEFAULT_ENTRY_POINT,
) -> list[dict]:
    """生成 [Certificate, IngressRoute]（apply 順序：Certificate 先）。"""
    name = route_name(domain)
    labels = {MANAGED_BY_LABEL: MANAGED_BY_VALUE}
    return [
        {
            "apiVersion": "cert-manager.io/v1",
            "kind": "Certificate",
            "metadata": {"name": name, "namespace": namespace, "labels": dict(labels)},
            "spec": {
                "dnsNames": [domain],
                "issuerRef": {"name": issuer, "kind": "ClusterIssuer"},
                "secretName": tls_secret_name(domain),
            },
        },
        {
            "apiVersion": "traefik.io/v1alpha1",
            "kind": "IngressRoute",
            "metadata": {"name": name, "namespace": namespace, "labels": dict(labels)},
            "spec": {
                "entryPoints": [entry_point],
                "routes": [
                    {
                        "kind": "Rule",
                        "match": f"Host(`{domain}`)",
                        "services": [{"name": service_name, "port": "http"}],
                    }
                ],
                "tls": {"secretName": tls_secret_name(domain)},
            },
        },
    ]


def build_delete_manifests(domain: str, namespace: str) -> list[dict]:
    """删除用的最小 manifest（僅依名稱，不依賴 app 資訊）。"""
    name = route_name(domain)
    return [
        {
            "apiVersion": "cert-manager.io/v1",
            "kind": "Certificate",
            "metadata": {"name": name, "namespace": namespace},
        },
        {
            "apiVersion": "traefik.io/v1alpha1",
            "kind": "IngressRoute",
            "metadata": {"name": name, "namespace": namespace},
        },
    ]


def _default_runner(args: list[str], stdin_text: Optional[str] = None):
    return subprocess.run(
        ["kubectl", *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=DEFAULT_KUBECTL_TIMEOUT_S,
    )


def apply_manifests(manifests: list[dict], runner: Optional[Callable] = None):
    """kubectl apply -f -；失敗抛 RuntimeError（呼叫端記錄、下輪重收斂）。"""
    runner = runner or _default_runner
    res = runner(["apply", "-f", "-"], stdin_text=json.dumps(manifests))
    if res.returncode != 0:
        raise RuntimeError(f"kubectl apply failed: {(res.stderr or res.stdout)[:300]}")
    return res


def delete_manifests(manifests: list[dict], runner: Optional[Callable] = None) -> None:
    """kubectl delete --ignore-not-found；best-effort，失敗只記錄。"""
    runner = runner or _default_runner
    try:
        res = runner(["delete", "-f", "-", "--ignore-not-found"], stdin_text=json.dumps(manifests))
        if res.returncode != 0:
            logger.warning("kubectl delete failed: %s", (res.stderr or "")[:200])
    except Exception:  # noqa: BLE001
        logger.exception("自訂網域路由清理失敗（best-effort）")