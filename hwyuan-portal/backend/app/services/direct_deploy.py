"""工作包 V1：``ARGOCD_BACKEND=direct`` — backend 直建 k8s 資源。

背景（docs/WORKPKG-SW.md §5 FAIL-1）：``POST /v1/apps`` 過去只寫 DB 記錄
（``InMemoryArgoCDClient`` 為 no-op），pod／URL／logs 永遠不會真的出現——
Demo「不能真的用」的根本原因。本模組以 kubectl 子程序直接在租戶 namespace
建 ``Deployment``＋``ClusterIP Service``＋``traefik IngressRoute``，繞過尚未
接線的 Argo CD 路徑；所需 RBAC 見
``lab/rc4-git/work/platform/portal/rbac.yaml``（工作包 V1 新增）。

資源命名與標籤（對齊 :mod:`app.services.k8s_exec`／``select_pod`` 協定）：
- Deployment／Service／IngressRoute 名 = ``AppSpec.name`` =
  ``<tenant.username>--<app.name>``（:func:`app_reconciler.application_name`）
- pod label ``hwyuan.uk/app-id`` = ``app.id``（logs／exec 的 pod 選取依賴此）
- Service 僅 ``ClusterIP``（VAP ``tenant-kata-annotations-and-svc`` 禁
  NodePort／LoadBalancer；對外入口走 IngressRoute）
- IngressRoute：``traefik.io/v1alpha1``、``Host(`<subdomain>`)``、
  ``entryPoints: [websecure]``、``tls.secretName`` = ``DEPLOY_TLS_SECRET``
  （預設 ``apps-hwyuan-uk-tls``，萬用憑證需先存在於租戶 namespace）
- ``apply()`` 同步等待 rollout 完成（``DEPLOY_READY_TIMEOUT_S`` 預設 90s）；
  逾時／失敗抛 :class:`DeployError` → ``sync_app`` 寫 audit
  ``app.reconcile_failed`` 並把 app 標記 ``error``
- 租戶 namespace 不存在時自動建立（帶 ``platform.hwyuan.uk/tenant`` 標籤，
  供 VAP ``tenant-image-source`` 等 policy 變數使用）

映像限制：集群 VAP ``tenant-image-source`` 強制映像為 ECR digest 形式
（``<ecrHost>/<org>/<repo>@sha256:<64hex>``），外部 registry tag（如
``nginx:1.27-alpine``）會被 Deny；see docs/WORKPKG-V1.md。
"""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any, Callable

from app.services.app_reconciler import ActualApplication, AppSpec
from app.services.template_ports import resolve_primary_port

# --- 協定常數（與 k8s_exec.select_pod／build_kubectl_logs_command 對齊） ---
MANAGED_BY_LABEL = "hwyuan.uk/managed-by"
MANAGED_BY_VALUE = "app-reconciler"
APP_ID_LABEL = "hwyuan.uk/app-id"
APP_NAME_LABEL = "hwyuan.uk/app-name"
SPEC_ANNOTATION = "hwyuan.uk/app-spec"
DEFAULT_TLS_CERT = "apps-hwyuan-uk-tls"
# BZ3（2026-12-17）：租戶 namespace 的 tier（共享池）。platform.hwyuan.uk/tier 是
# VAP tenant-runtimeclass-and-nodes 與 Kyverno shared-pool-* 政策的比對鍵——
# 沒有 tier 標籤的 ns 不會觸發任何共享池准入（隔離靜默失效），建 ns 時必須一併寫入。
DEFAULT_TIER = "shared"
DEFAULT_READY_TIMEOUT_S = 90.0
DEFAULT_SUBPROCESS_TIMEOUT_S = 300.0


class DeployError(RuntimeError):
    """kubectl 直接部署失敗（manifest 組裝／apply／rollout／delete）。"""


def _subprocess_runner(
    argv: list[str], stdin: str | None = None, timeout: float = DEFAULT_SUBPROCESS_TIMEOUT_S
) -> tuple[int, str, str]:
    """預設執行器：subprocess.run 收 capture，回傳 (rc, stdout, stderr)。"""
    proc = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def build_manifests(spec: AppSpec, tls_cert: str = DEFAULT_TLS_CERT) -> list[dict[str, Any]]:
    """把 AppSpec 轉成 ``[Deployment, Service, IngressRoute?]`` manifest（純函數）。

    ``spec.values`` 需含（:func:`app_reconciler.spec_for` 注入）：
    ``namespace``／``app_id``／``subdomain``／``run_options``／
    ``cpu_millicores``／``memory_mb``。缺 ``namespace``／``app_id`` 抛
    :class:`DeployError`（呼叫端資料不完整，不猜測）。

    Service 暴露全部 ``run_options.ports``（主埠名 ``http``、其餘名
    ``port-<n>``）；IngressRoute 指向主埠且僅在 ``subdomain`` 存在時產生
    （無 subdomain 的 app 仍可部署，只無對外 URL）。

    WORKPKG-BQ1: 主埠以通用規則選擇（HTTP 候選優先、不取 SSH，無 per-image
    特例），使用者可顯式指定 ``run_options.primary_port``；只剩 SSH 埠時抛
    :class:`DeployError`——不默默把 SSH 當 HTTP 對外。
    """
    values = spec.values or {}
    namespace = values.get("namespace")
    app_id = values.get("app_id")
    if not namespace or not app_id:
        raise DeployError(
            "spec.values 缺 namespace/app_id（spec_for 未注入？direct backend 無法部署）"
        )
    subdomain = values.get("subdomain")
    run_options = values.get("run_options") or {}
    ports = [int(p) for p in (run_options.get("ports") or [80])]
    # WORKPKG-BQ1: 通用主埠選擇（HTTP 候選優先、不取 SSH）——原本 ports[0]
    # 會把 gitea [22,3000] 的 SSH 埠 22 當對外主埠。
    primary_port = resolve_primary_port(ports, run_options.get("primary_port"))
    if primary_port is None:
        raise DeployError(
            f"無法確定 HTTP 主埠：ports {ports} 全部是 SSH 埠（22），"
            "請指定 run_options.primary_port 或調整映像曝露埠"
        )
    cpu = int(values.get("cpu_millicores", 250))
    mem = int(values.get("memory_mb", 256))
    # WORKPKG-QP1：與 argocd_kubectl 同一條 request／limit 拆分規則
    # （direct fallback 路徑保持一致）：request 取 run_options.
    # cpu_request_millicores（未填＝cpu），limit 維持 min(cpu*2,32000)m。
    limit_cpu = min(cpu * 2, 32000)
    req_cpu = max(1, min(int(run_options.get("cpu_request_millicores") or cpu), limit_cpu))

    container: dict[str, Any] = {
        "name": "app",
        "image": spec.image,
        "ports": [{"containerPort": p, "protocol": "TCP"} for p in ports],
        "resources": {
            "requests": {"cpu": f"{req_cpu}m", "memory": f"{mem}Mi"},
            "limits": {"cpu": f"{limit_cpu}m", "memory": f"{mem * 2}Mi"},
        },
    }
    env = run_options.get("env") or {}
    if env:
        container["env"] = [{"name": str(k), "value": str(v)} for k, v in env.items()]
    command = run_options.get("command")
    if command:
        container["command"] = [str(c) for c in command]

    # WORKPKG-PR5：compose volumes → Pod emptyDir volumes/volumeMounts。
    # direct 路徑没有 StatefulSet/PVC 编排：persistent volume 以 DeployError
    # fail-loud（指向 kubectl backend），绝不静默丢；emptyDir 直接渲染
    # （卷名沿 chart generic-app.volName 惯例：小寫、``_``/``/``→``-``、
    # 去首尾 ``-``）。
    pod_volumes: list[dict[str, Any]] = []
    volume_mounts: list[dict[str, Any]] = []
    for i, v in enumerate(values.get("volumes") or []):
        if not isinstance(v, dict):
            continue
        if str(v.get("type") or "emptyDir") == "persistent":
            raise DeployError(
                "direct backend 不支援 persistent volume（PVC/StatefulSet）；"
                "請改用 ARGOCD_BACKEND=kubectl（chart generic-app 渲染 "
                "volumeClaimTemplates）或將卷改為 emptyDir"
            )
        raw_name = str(v.get("name") or "") or str(v.get("path") or f"vol-{i}")
        vname = (
            raw_name.lower().replace("_", "-").replace("/", "-").strip("-")
            or f"vol-{i}"
        )
        pod_volumes.append({"name": vname, "emptyDir": {}})
        mount: dict[str, Any] = {"name": vname, "mountPath": str(v.get("path") or "")}
        if v.get("readOnly"):
            mount["readOnly"] = True
        volume_mounts.append(mount)
    if volume_mounts:
        container["volumeMounts"] = volume_mounts

    pod_labels = {
        APP_ID_LABEL: str(app_id),
        APP_NAME_LABEL: spec.name,
        MANAGED_BY_LABEL: MANAGED_BY_VALUE,
    }
    metadata = {
        "name": spec.name,
        "namespace": namespace,
        "labels": dict(pod_labels),
        "annotations": {SPEC_ANNOTATION: json.dumps(values, sort_keys=True, default=str)},
    }

    deployment = {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": dict(metadata),
        "spec": {
            "replicas": int(spec.replicas),
            "selector": {"matchLabels": {APP_ID_LABEL: str(app_id), APP_NAME_LABEL: spec.name}},
            "template": {
                "metadata": {"labels": dict(pod_labels)},
                "spec": {
                    "automountServiceAccountToken": False,
                    # BZ3（2026-12-17）：共享池租戶 Pod 必須跑 kata（VM 隔離）——
                    # VAP tenant-runtimeclass-and-nodes 要求 tier=shared 必須
                    # runtimeClassName=kata（未指定 → 拒）；chart generic-app 同寫。
                    "runtimeClassName": "kata",
                    "imagePullSecrets": [{"name": "ecr-pull"}],
                    "containers": [container],
                    **({"volumes": pod_volumes} if pod_volumes else {}),
                },
            },
        },
    }
    service = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": spec.name, "namespace": namespace, "labels": dict(pod_labels)},
        "spec": {
            "type": "ClusterIP",  # VAP tenant-kata-annotations-and-svc：禁 NodePort/LB
            "selector": {APP_ID_LABEL: str(app_id), APP_NAME_LABEL: spec.name},
            "ports": [
                {
                    "name": "http" if p == primary_port else f"port-{p}",
                    "port": p,
                    "targetPort": p,
                    "protocol": "TCP",
                }
                for p in dict.fromkeys(ports)  # 去重保序（Service port 名需唯一）
            ],
        },
    }
    manifests = [deployment, service]
    if subdomain:
        manifests.append(
            {
                "apiVersion": "traefik.io/v1alpha1",
                "kind": "IngressRoute",
                "metadata": {"name": spec.name, "namespace": namespace, "labels": dict(pod_labels)},
                "spec": {
                    "entryPoints": ["websecure"],
                    "routes": [
                        {
                            "kind": "Rule",
                            "match": f"Host(`{subdomain}`)",
                            "services": [{"name": spec.name, "port": "http"}],
                        }
                    ],
                    "tls": {"secretName": tls_cert},
                },
            }
        )
    return manifests


class DirectDeployClient:
    """kubectl 直接部署 client（實作 ``app_reconciler.ArgoCDClient`` 協定）。

    ``waits_for_readiness = True``：``sync_app`` 據此在 apply 成功後把 app 標記
    ``running``、失敗標記 ``error``（memory／kubectl-argo 後端無此屬性，行為不變）。
    """

    waits_for_readiness = True

    def __init__(
        self,
        runner: Callable[..., tuple[int, str, str]] | None = None,
        ready_timeout_s: float = DEFAULT_READY_TIMEOUT_S,
        tls_cert: str = DEFAULT_TLS_CERT,
        kubectl_bin: str = "kubectl",
    ) -> None:
        self._runner = runner or _subprocess_runner
        self._ready_timeout_s = float(ready_timeout_s)
        self._tls_cert = tls_cert
        self._kubectl = kubectl_bin

    @classmethod
    def from_env(cls) -> "DirectDeployClient":
        return cls(
            ready_timeout_s=float(
                os.environ.get("DEPLOY_READY_TIMEOUT_S", DEFAULT_READY_TIMEOUT_S)
            ),
            tls_cert=os.environ.get("DEPLOY_TLS_SECRET", DEFAULT_TLS_CERT),
            kubectl_bin=os.environ.get("DEPLOY_KUBECTL_BIN", "kubectl"),
        )

    # -- 協定方法 ---------------------------------------------------------

    def apply(self, spec: AppSpec) -> None:
        """建（或更新）Deployment＋Service＋IngressRoute，同步等待 rollout 完成。"""
        manifests = build_manifests(spec, tls_cert=self._tls_cert)
        namespace = spec.values.get("namespace")
        self._ensure_namespace(namespace, spec.name)
        for manifest in manifests:
            kind = manifest["kind"]
            rc, _out, err = self._run(
                [self._kubectl, "apply", "-f", "-"], stdin=json.dumps(manifest)
            )
            if rc != 0:
                raise DeployError(
                    f"kubectl apply {kind}/{spec.name} 失敗（rc={rc}）：{err.strip()[:300]}"
                )
        timeout_arg = f"--timeout={int(self._ready_timeout_s)}s"
        rc, out, err = self._run(
            [
                self._kubectl,
                "-n",
                namespace,
                "rollout",
                "status",
                f"deployment/{spec.name}",
                timeout_arg,
            ]
        )
        if rc != 0:
            detail = (err.strip() or out.strip())[:300]
            raise DeployError(
                f"rollout status deployment/{spec.name} 未於 {timeout_arg} 內完成：{detail}"
            )

    def delete(self, name: str) -> None:
        """移除 ``<username>--<app>`` 的三類資源；namespace 由 name 前綴推導。"""
        username = name.split("--", 1)[0]
        namespace = f"t-{username}"
        rc, out, err = self._run(
            [
                self._kubectl,
                "delete",
                "deployment,service,ingressroute",
                name,
                "-n",
                namespace,
                "--ignore-not-found",
            ]
        )
        if rc != 0:
            # 工作包 V1b：原本未檢查 rc——RBAC 缺 deployments delete 時
            # kubectl 静默失敗、資源殘留且無 audit（生产回归 2026-12-16）。
            raise DeployError(
                f"kubectl delete {name} -n {namespace} 失敗（rc={rc}）："
                f"{(err.strip() or out.strip())[:300]}"
            )

    def list_applications(self) -> list[ActualApplication]:
        """列出本 client 建的 Deployment（供 ``reconcile_all`` 漂移比對）。"""
        rc, out, err = self._run(
            [
                self._kubectl,
                "get",
                "deployments",
                "-A",
                "-l",
                f"{MANAGED_BY_LABEL}={MANAGED_BY_VALUE}",
                "-o",
                "json",
            ]
        )
        if rc != 0:
            raise DeployError(f"kubectl get deployments 失敗（rc={rc}）：{err.strip()[:300]}")
        apps: list[ActualApplication] = []
        for item in (json.loads(out) if out.strip() else {}).get("items", []):
            meta = item.get("metadata", {})
            status = item.get("status", {})
            desired = int(item.get("spec", {}).get("replicas", 1) or 1)
            ready = int(status.get("readyReplicas", 0) or 0)
            raw_values = (meta.get("annotations") or {}).get(SPEC_ANNOTATION)
            try:
                values = json.loads(raw_values) if raw_values else {}
            except json.JSONDecodeError:
                values = {}
            apps.append(
                ActualApplication(
                    name=meta.get("name", ""),
                    image=item.get("spec", {}).get("template", {})
                    .get("spec", {})
                    .get("containers", [{}])[0]
                    .get("image", ""),
                    replicas=desired,
                    values=values,
                    sync_status="Synced",
                    health_status="Healthy" if ready >= desired else "Progressing",
                )
            )
        return apps

    # -- 內部 helper ------------------------------------------------------

    def _run(self, argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
        try:
            return self._runner(argv, stdin)
        except subprocess.TimeoutExpired:
            raise DeployError(f"kubectl 子程序逾時：{' '.join(argv[:5])}…")

    def _ensure_namespace(self, namespace: str, spec_name: str) -> None:
        """租戶 namespace 不存在時建立（帶 tenant＋tier 標籤，供 VAP／Kyverno 政策比對；BZ3）。"""
        rc, _out, _err = self._run([self._kubectl, "get", "namespace", namespace])
        if rc == 0:
            return
        username = spec_name.split("--", 1)[0]
        rc2, _o2, err2 = self._run(
            [
                self._kubectl,
                "create",
                "namespace",
                namespace,
                f"--label=platform.hwyuan.uk/tenant={username}",
                # BZ3：tier 標籤一併寫入——缺它 VAP／Kyverno 共享池政策不比對本 ns
                f"--label=platform.hwyuan.uk/tier={DEFAULT_TIER}",
            ]
        )
        if rc2 != 0:
            raise DeployError(
                f"建立 namespace {namespace} 失敗（rc={rc2}）：{err2.strip()[:300]}"
            )