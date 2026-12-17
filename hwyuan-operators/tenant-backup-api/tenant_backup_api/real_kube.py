"""真实 KubeClient：kubernetes python client 的 CustomObjectsApi 转接器（WORKPKG-JQ）。

实现 ``service.py`` 的 ``KubeClient`` Protocol，供 BackupService 直接对接真实
K8s API（velero ns 内的 Backup／Restore CR）。凭据来源与骨架其他部分一致：
``config.load_kube_config()``（读 ``KUBECONFIG``）或 in-cluster ServiceAccount
（与 ``manifests/tenant-backup-rbac.yaml`` 同一 SA）。

離線单元测试见 ``tests/test_real_kube.py``（fake CustomObjectsApi，不连网）。
"""

from __future__ import annotations

from kubernetes import client
from kubernetes.client.exceptions import ApiException

API_GROUP = "velero.io"
API_VERSION = "v1"
PLURAL_BY_KIND = {
    "Backup": "backups",
    "Restore": "restores",
    "DeleteBackupRequest": "deletebackuprequests",
}


class RealKubeError(Exception):
    """真实 K8s 呼叫失败（非 404 的 API 错误等）。"""


def _label_selector_str(label_selector: dict | None) -> str | None:
    if not label_selector:
        return None
    return ",".join(f"{k}={v}" for k, v in label_selector.items())


class RealKubeClient:
    """KubeClient Protocol 的真实实现（同步）。

    - ``create``：回传 API 回传的完整 CR（含 metadata/resourceVersion/status）。
    - ``get``：404 → ``None``（与 fake 行为对齐，供 service 层抛 NotFoundError）。
    - ``list``：支持 label selector（dict → ``k=v,k2=v2``）。
    - ``delete``：404 → 静默（幂等；service 层已先 get 确认存在）。
    """

    def __init__(self, api: client.CustomObjectsApi | None = None) -> None:
        self._api = api or client.CustomObjectsApi()

    def create(self, body: dict) -> dict:
        kind = body["kind"]
        ns = body["metadata"]["namespace"]
        plural = PLURAL_BY_KIND[kind]
        try:
            return self._api.create_namespaced_custom_object(
                group=API_GROUP, version=API_VERSION, namespace=ns, plural=plural, body=body
            )
        except ApiException as e:  # pragma: no cover - 真实集群路径
            raise RealKubeError(f"create {kind} 失败: HTTP {e.status} {e.reason}") from e

    def get(self, kind: str, namespace: str, name: str) -> dict | None:
        plural = PLURAL_BY_KIND[kind]
        try:
            return self._api.get_namespaced_custom_object(
                group=API_GROUP, version=API_VERSION, namespace=namespace, plural=plural, name=name
            )
        except ApiException as e:
            if e.status == 404:
                return None
            raise RealKubeError(f"get {kind}/{name} 失败: HTTP {e.status} {e.reason}") from e

    def list(self, kind: str, namespace: str, label_selector: dict | None = None) -> list[dict]:
        plural = PLURAL_BY_KIND[kind]
        try:
            res = self._api.list_namespaced_custom_object(
                group=API_GROUP,
                version=API_VERSION,
                namespace=namespace,
                plural=plural,
                label_selector=_label_selector_str(label_selector),
            )
            return res.get("items", [])
        except ApiException as e:  # pragma: no cover - 真实集群路径
            raise RealKubeError(f"list {kind} 失败: HTTP {e.status} {e.reason}") from e

    def delete(self, kind: str, namespace: str, name: str) -> None:
        plural = PLURAL_BY_KIND[kind]
        try:
            self._api.delete_namespaced_custom_object(
                group=API_GROUP, version=API_VERSION, namespace=namespace, plural=plural, name=name
            )
        except ApiException as e:
            if e.status == 404:
                return  # 幂等：已不存在视为删除成功
            raise RealKubeError(f"delete {kind}/{name} 失败: HTTP {e.status} {e.reason}") from e


def load_and_build() -> RealKubeClient:
    """从 KUBECONFIG／in-cluster 加载凭据并回传 RealKubeClient。"""
    from kubernetes import config

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return RealKubeClient()