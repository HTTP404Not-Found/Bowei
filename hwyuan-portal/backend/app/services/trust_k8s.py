"""TRUST_SYNC 真實 Kubernetes client（工作包 MM）。

``app/services/trust.py`` 的 ``NamespaceLabelSyncer`` Protocol 之真實實作：

- :class:`KubernetesNamespaceLabelSyncer` — 經 ``CoreV1Api.patch_namespace``
  （strategic-merge-patch+json）把 ``hwyuan.trust-level`` 標籤下發到租戶
  namespace；``core_api`` 可注入（測試用 fake，不打真集群）。
- :func:`create_kubernetes_syncer` — 載入集群設定（in-cluster 優先、
  本機 ``~/.kube/config`` 備援）後建立 syncer；**不寫入任何金鑰**，
  credential 全部來自環境（service account / kubeconfig）。
- :class:`TrustSyncError` — 下發失敗（集群不可達、namespace 不存在、
  API 錯誤）統一例外，呼叫端（``sync_tenant_trust``）不另處理。

接線點：``app/services/trust.py`` ``get_namespace_label_syncer()`` 於
``TRUST_SYNC_BACKEND=kubernetes`` 時惰性 import 本模組。
"""
from __future__ import annotations

import re

from app.services.trust import TRUST_LABEL_KEY

# namespace 名必須是 DNS-1123 label（小寫英數字與連字號、≤63 字元）。
_NAMESPACE_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")


class TrustSyncError(RuntimeError):
    """namespace 標籤下發失敗（集群設定、API 呼叫、validation）。"""


class KubernetesNamespaceLabelSyncer:
    """``NamespaceLabelSyncer`` Protocol 的真實 Kubernetes 實作。

    - ``core_api`` 可注入（測試用 fake；預設 ``None``，第一次同步時
      經 ``CoreV1Api()`` 惰性建立）。
    - 下發內容：``{"metadata": {"labels": <labels>}}`` 的 strategic
      merge patch——只增改 ``TRUST_LABEL_KEY``，不動其他標籤。
    """

    def __init__(self, core_api=None) -> None:
        self._core_api = core_api

    @property
    def core_api(self):
        if self._core_api is None:
            # 惰性 import：memory backend 環境不必安裝 kubernetes 套件。
            from kubernetes import client

            self._core_api = client.CoreV1Api()
        return self._core_api

    def sync_namespace_labels(
        self, namespace: str, labels: dict[str, str]
    ) -> None:
        _validate_namespace(namespace)
        if not labels:
            return
        body = {"metadata": {"labels": dict(labels)}}
        try:
            self.core_api.patch_namespace(name=namespace, body=body)
        except TrustSyncError:
            raise
        except Exception as exc:  # kubernetes.client.ApiException 等
            raise TrustSyncError(
                f"namespace {namespace!r} 信任標籤下發失敗"
                f"（{TRUST_LABEL_KEY}）：{exc}"
            ) from exc


def _validate_namespace(namespace: str) -> None:
    if (
        not isinstance(namespace, str)
        or len(namespace) > 63
        or not _NAMESPACE_RE.match(namespace or "")
    ):
        raise TrustSyncError(
            f"namespace 名稱不合法（DNS-1123 label，≤63 字元）：{namespace!r}"
        )


def _load_cluster_config() -> None:
    """in-cluster service account 優先；本機 kubeconfig 備援。不寫金鑰。"""
    from kubernetes import config

    try:
        config.load_incluster_config()
    except Exception:
        config.load_kube_config()


def create_kubernetes_syncer() -> KubernetesNamespaceLabelSyncer:
    """建立真實 syncer（載入集群設定＋CoreV1Api）；失敗拋 :class:`TrustSyncError`。"""
    try:
        _load_cluster_config()
    except Exception as exc:
        raise TrustSyncError(f"Kubernetes 集群設定載入失敗：{exc}") from exc
    from kubernetes import client

    return KubernetesNamespaceLabelSyncer(core_api=client.CoreV1Api())