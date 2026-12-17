"""1.38 真實 Argo CD 介面實作：以 kubectl 子程序下達 Application CRUD。

``app_reconciler.interfaces.ArgoCDClient`` 是 Protocol；本模块提供其真實實作——
所有集群操作經 ``kubectl`` 子程序發出，``runner`` 可注入（預設為
``subprocess.run``），測試用 FakeRunner，零真實集群呼叫（沿用 billing-worker
``k8s_client.py`` 的範式）。

操作映射：
- ``list_applications``  → ``kubectl get applications.argoproj.io -n <ns> -o json``
- ``create_application`` → ``kubectl apply -f -``（Application manifest 经 stdin）
- ``update_application`` → 同上（kubectl apply 为幂等 upsert）
- ``delete_application`` → ``kubectl delete application.argoproj.io/<name> -n <ns> --ignore-not-found``

Manifest 慣例（漂移比對的 source of truth）：
- Application 名 = ``AppSpec.name``（portal 慣例 ``<tenant>--<app>``）。
- label ``hwyuan.uk/managed-by: app-reconciler`` 標記本元件管理的 Application；
  ``list_applications`` 只回傳有此 label 的 Application——集群內 platform／
  其他管轄的 Application 不纳入 diff 範圍，绝不会被误判为 orphan 删除。
- annotation ``hwyuan.uk/app-spec`` 存 JSON ``{image, replicas, values}``，
  list 时读回组 ``ActualApplication``（image/replicas/values 三 tracked 欄位）。
- destination namespace：name 含 ``--`` 时取前缀组 ``t-<prefix>``
  （portal 租戶 ns 慣例 ``t-<username>``，见 portal services/tenants.py）；
  否则用 ``default_namespace``。【不確定】portal 内另有 ``tenant-<tenant_id>``
  写法（services/k8s_exec.py），正式接线前需校准。
- 默认无 syncPolicy（manual sync）：创建 Application 不会自动部署任何资源，
  演练安全；要自动同步时设 ``auto_sync=True``（prune+selfHeal）。

设计边界：
- ``repo_url`` 必须由调用端提供（参数或 ``ARGOCD_REPO_URL`` 环境变数）；
  未设置时抛 ``KubectlError``（fail-loud，不产 placeholder source 的 manifest）。
- 不写任何 kubeconfig／凭据；认证由 kubectl 环境提供（KUBECONFIG／IRSA 等）。
- helm parameters 仅为参考资讯；漂移比对以 annotation 为准。
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Callable

from .models import ActualApplication, AppSpec

MANAGED_LABEL = "hwyuan.uk/managed-by"
MANAGED_LABEL_VALUE = "app-reconciler"
APP_SPEC_ANNOTATION = "hwyuan.uk/app-spec"
TASK_ANNOTATION = "hwyuan.uk/task"
DESTINATION_SERVER = "https://kubernetes.default.svc"

# runner 介面：(argv, stdin) -> (returncode, stdout, stderr)
Runner = Callable[[list[str], "str | None"], tuple[int, str, str]]


class KubectlError(RuntimeError):
    """kubectl 调用失败（非零结束码、JSON 解析错误、配置缺失）。"""


def default_runner(
    argv: list[str], stdin: str | None = None, timeout: float = 60.0
) -> tuple[int, str, str]:
    """真实子进程执行（标准函式库，零第三方依赖）。"""
    proc = subprocess.run(  # nosec - argv 由本模块构造，不经 shell
        argv, input=stdin, capture_output=True, text=True, timeout=timeout
    )
    return proc.returncode, proc.stdout, proc.stderr


@dataclass
class KubectlArgoCDClient:
    """以 kubectl 实现 ``ArgoCDClient`` Protocol 的真實 Argo CD client。

    - ``runner``：注入点（测试用 fake；预设 subprocess）。
    - ``namespace``：Application 所在 namespace（预设 ``argocd``）。
    - ``project``：AppProject（预设 ``default``；租戶应用应设 ``tenants``）。
    - ``repo_url``：chart source repoURL（必填，fail-loud）。
    - ``context``：kubectl context（预设用 KUBECONFIG 环境）。
    - ``dry_run``：apply 加 ``--dry-run=server``（服务端校验、不落盘）。
    - ``calls``：所有 (argv, stdin) 审计记录。
    """

    runner: Runner = field(default=default_runner)
    context: str | None = None
    namespace: str = "argocd"
    project: str = "default"
    repo_url: str | None = None
    target_revision: str = "main"
    chart_path: str = ""
    default_namespace: str = "default"
    auto_sync: bool = False
    dry_run: bool = False
    calls: list[tuple[list[str], str | None]] = field(default_factory=list)

    @classmethod
    def from_env(cls, **overrides) -> "KubectlArgoCDClient":
        """从环境变数组态（不读任何凭据；认证交给 kubectl 环境）。"""
        kwargs = {
            "context": os.environ.get("ARGOCD_CONTEXT") or None,
            "namespace": os.environ.get("ARGOCD_NAMESPACE", "argocd"),
            "project": os.environ.get("ARGOCD_PROJECT", "default"),
            "repo_url": os.environ.get("ARGOCD_REPO_URL") or None,
            "target_revision": os.environ.get("ARGOCD_TARGET_REVISION", "main"),
            "chart_path": os.environ.get("ARGOCD_CHART_PATH", ""),
            "default_namespace": os.environ.get("ARGOCD_DEFAULT_NAMESPACE", "default"),
            "auto_sync": os.environ.get("ARGOCD_AUTO_SYNC", "").lower()
            in ("1", "true", "yes"),
        }
        kwargs.update(overrides)
        return cls(**kwargs)

    # --- ArgoCDClient Protocol ---

    def list_applications(self) -> list[ActualApplication]:
        """列出本元件管理的 Application（无 managed-by label 的不纳入）。"""
        rc, out, err = self._run(
            self._argv(
                "get", "applications.argoproj.io", "-n", self.namespace, "-o", "json"
            )
        )
        self._check(rc, err, f"list applications in {self.namespace}")
        try:
            payload = json.loads(out or "{}")
        except json.JSONDecodeError as e:
            raise KubectlError(f"kubectl 输出无法解析为 JSON: {e}") from e
        apps: list[ActualApplication] = []
        for item in payload.get("items", []):
            meta = item.get("metadata") or {}
            labels = meta.get("labels") or {}
            if labels.get(MANAGED_LABEL) != MANAGED_LABEL_VALUE:
                continue  # 非本元件管理：不纳入 diff（避免误删 orphan）
            annotations = meta.get("annotations") or {}
            raw = annotations.get(APP_SPEC_ANNOTATION)
            try:
                tracked = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                tracked = {}  # 损坏的 annotation 视为空 spec（drift 会捕获）
            status = item.get("status") or {}
            replicas_raw = tracked.get("replicas", 1)
            apps.append(
                ActualApplication(
                    name=str(meta.get("name", "")),
                    image=str(tracked.get("image", "")),
                    replicas=int(replicas_raw) if replicas_raw is not None else 1,
                    values=dict(tracked.get("values") or {}),
                    sync_status=str(
                        (status.get("sync") or {}).get("status", "OutOfSync")
                    ),
                    health_status=str(
                        (status.get("health") or {}).get("status", "Unknown")
                    ),
                )
            )
        return apps

    def create_application(self, spec: AppSpec) -> None:
        self._apply(spec, f"create application {spec.name}")

    def update_application(self, spec: AppSpec) -> None:
        # kubectl apply 为幂等 upsert：create/update 语义相同
        self._apply(spec, f"update application {spec.name}")

    def delete_application(self, name: str) -> None:
        rc, _out, err = self._run(
            self._argv(
                "delete",
                f"application.argoproj.io/{name}",
                "-n",
                self.namespace,
                "--ignore-not-found",
            )
        )
        self._check(rc, err, f"delete application {name}")

    # --- 内部 ---

    def destination_namespace(self, name: str) -> str:
        """``<tenant>--<app>`` → ``t-<tenant>``；无分隔符则用 default_namespace。"""
        if "--" in name:
            return f"t-{name.split('--', 1)[0]}"
        return self.default_namespace

    def build_manifest(self, spec: AppSpec) -> dict:
        """组 Argo CD Application manifest（annotation 存 tracked 欄位）。"""
        if not self.repo_url:
            raise KubectlError(
                "repo_url 未设置（ARGOCD_REPO_URL）：拒绝生成 placeholder source 的 manifest"
            )
        tracked = {
            "image": spec.image,
            "replicas": int(spec.replicas),
            "values": dict(spec.values),
        }
        source: dict[str, object] = {
            "repoURL": self.repo_url,
            "targetRevision": self.target_revision,
        }
        if self.chart_path:
            source["path"] = self.chart_path
        source["helm"] = {
            "parameters": [
                {"name": "image", "value": spec.image},
                {"name": "replicas", "value": str(int(spec.replicas))},
            ]
        }
        manifest: dict[str, object] = {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "Application",
            "metadata": {
                "name": spec.name,
                "namespace": self.namespace,
                "labels": {MANAGED_LABEL: MANAGED_LABEL_VALUE},
                "annotations": {
                    APP_SPEC_ANNOTATION: json.dumps(
                        tracked, sort_keys=True, ensure_ascii=False
                    ),
                    TASK_ANNOTATION: "1.38",
                },
            },
            "spec": {
                "project": self.project,
                "source": source,
                "destination": {
                    "server": DESTINATION_SERVER,
                    "namespace": self.destination_namespace(spec.name),
                },
            },
        }
        if self.auto_sync:
            manifest["spec"]["syncPolicy"] = {  # type: ignore[index]
                "automated": {"prune": True, "selfHeal": True}
            }
        return manifest

    def _apply(self, spec: AppSpec, what: str) -> None:
        manifest = self.build_manifest(spec)
        argv = self._argv("apply", "-f", "-")
        if self.dry_run:
            argv.append("--dry-run=server")
        rc, _out, err = self._run(argv, stdin=json.dumps(manifest, ensure_ascii=False))
        self._check(rc, err, what)

    def _argv(self, *args: str) -> list[str]:
        argv = ["kubectl", *args]
        if self.context:
            argv += ["--context", self.context]
        return argv

    def _run(self, argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
        self.calls.append((list(argv), stdin))
        return self.runner(argv, stdin)

    @staticmethod
    def _check(rc: int, err: str, what: str) -> None:
        if rc != 0:
            raise KubectlError(f"{what} 失败（rc={rc}）: {err.strip()[:300]}")
