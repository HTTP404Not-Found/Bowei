"""1.38 真實 Argo CD 介面實作（工作包 NZ）：以 kubectl 子程序下達 Application CRUD。

``app.services.app_reconciler.ArgoCDClient`` 是 Protocol
（``list_applications``／``apply``／``delete``）；本模組提供其真實實作——
所有集群操作經 ``kubectl`` 子程序發出，``runner`` 可注入（預設為
``subprocess.run``），測試用 FakeRunner，零真實集群呼叫（沿用
operators/app-reconciler ``k8s_client.py`` 的範式）。

操作映射：
- ``list_applications`` → ``kubectl get applications.argoproj.io -n <ns> -o json``
- ``apply``             → ``kubectl apply -f -``（Application manifest 經 stdin；
                          kubectl apply 為冪等 upsert，create/update 語意相同）
- ``delete``            → ``kubectl delete application.argoproj.io/<name> -n <ns> --ignore-not-found``
- apply 後主動硬刷新（WORKPKG-PR3）→ ``kubectl annotate`` 先移除再設定
  ``argocd.argoproj.io/refresh=hard``（消除 repo-server 旧 chart 快取算繪新
  Application 的時序窗口，見 ``hard_refresh``）

Manifest 慣例（漂移比對的 source of truth）：
- Application 名 = ``AppSpec.name``（portal 慣例 ``<tenant>--<app>``）。
- label ``hwyuan.uk/managed-by: app-reconciler`` 標記本元件管理的 Application；
  ``list_applications`` 只回傳有此 label 的 Application——集群內 platform／
  其他管轄的 Application 不納入 diff 範圍，絕不會被誤判為 orphan 刪除。
- annotation ``hwyuan.uk/app-spec`` 存 JSON ``{image, replicas, values}``，
  list 時讀回組 ``ActualApplication``（image/replicas/values 三 tracked 欄位）。
- destination namespace：name 含 ``--`` 時取前綴組 ``t-<prefix>``
  （portal 租戶 ns 慣例 ``t-<username>``，見 services/tenants.py）；
  否則用 ``default_namespace``。（WORKPKG-BZ8 已統一：services/k8s_exec.py
  的 ``pod_selector_for`` 現亦以 DB ``tenant.namespace`` 為準，
  ``tenant-<tenant_id>`` 僅作 detached-instance legacy fallback。）
- 預設無 syncPolicy（manual sync）：建立 Application 不會自動部署任何資源，
  演練安全；要自動同步時設 ``auto_sync=True``（prune+selfHeal）。

設計邊界：
- ``repo_url`` 必須由呼叫端提供（參數或 ``ARGOCD_REPO_URL`` 環境變數）；
  未設置時抛 ``KubectlError``（fail-loud，不產 placeholder source 的 manifest）。
- 不寫任何 kubeconfig／憑據；認證由 kubectl 環境提供（KUBECONFIG／IRSA 等）。
- helm parameters 僅為參考資訊；漂移比對以 annotation 為準。
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Callable

from app.services.app_reconciler import ActualApplication, AppSpec
from app.services.template_ports import resolve_primary_port

MANAGED_LABEL = "hwyuan.uk/managed-by"
MANAGED_LABEL_VALUE = "app-reconciler"
APP_SPEC_ANNOTATION = "hwyuan.uk/app-spec"
TASK_ANNOTATION = "hwyuan.uk/task"
DESTINATION_SERVER = "https://kubernetes.default.svc"

# WORKPKG-PR3（DF1 §4 缺口 1）：ArgoCD 硬刷新觸發 annotation。chart 更新推送後
# repo-server 可能以旧 revision 快取算繪新 Application → helm template 對旧
# schema 失敗 → ComparisonError；設此 annotation 為 hard 会让 controller 做一
# 次绕过快取的硬刷新（v2.13 處理後自動移除 annotation，故每次 apply 重設可再觸發）。
REFRESH_ANNOTATION = "argocd.argoproj.io/refresh"
HARD_REFRESH_VALUE = "hard"

# WORKPKG-BO1：TLS／imagePullSecret／entrypoint 默认值（env 可覆盖；显式设空值＝
# 停用该参数）。与 direct_deploy.DEFAULT_TLS_CERT 及 BD1 手動修正的集群實態一致。
# WORKPKG-BY1 fix：原值誤植為脱敏佔位符「***」（3 個星號，0x2a2a2a）——YAML 的
# 「*」是 alias 前綴，ArgoCD helm template 算繪出「secretName: ***」時拋
# 「did not find expected alphabetic or numeric character」，令所有走
# argocd_kubectl 路徑的部署失败（BY1 e2e 實測）。改回集群實態：TLS wildcard
# 憑證 secret（與 direct_deploy.DEFAULT_TLS_CERT 同值）＋ ECR pull secret
# 「ecr-pull」（租户 ns 實測存在）。
DEFAULT_TLS_SECRET_NAME = "apps-hwyuan-uk-tls"
DEFAULT_IMAGE_PULL_SECRET = "ecr-pull"
DEFAULT_ENTRY_POINT = "websecure"

# runner 介面：(argv, stdin) -> (returncode, stdout, stderr)
Runner = Callable[[list[str], "str | None"], tuple[int, str, str]]


class KubectlError(RuntimeError):
    """kubectl 呼叫失敗（非零結束碼、JSON 解析錯誤、配置缺失）。"""


def default_runner(
    argv: list[str], stdin: str | None = None, timeout: float = 60.0
) -> tuple[int, str, str]:
    """真實子程序執行（標準函式庫，零第三方依賴）。"""
    proc = subprocess.run(  # nosec - argv 由本模組構造，不经 shell
        argv, input=stdin, capture_output=True, text=True, timeout=timeout
    )
    return proc.returncode, proc.stdout, proc.stderr


def _split_image_ref(image: str) -> tuple[str, str, str]:
    """映像引用拆成 ``(repository, digest, tag)``；digest 優先，無 tag 回 ``""``。

    WORKPKG-BO1：chart 的 ``image.digest``／``image.tag`` 是兩個獨立參數，
    ECR digest 引用（``repo@sha256:...``）不得再附 tag。
    """
    image = (image or "").strip()
    if "@" in image:
        repository, _, digest = image.rpartition("@")
        return repository or image, digest, ""
    head, sep, tail = image.rpartition(":")
    if sep and "/" not in tail:  # tag 不含 '/'；host:port 不算 tag
        return head, "", tail
    return image, "", ""


def _cfg(name: str, fallback: str) -> str:
    """env 覆蓋；显式设空值代表停用该参数（回空字串）。"""
    value = os.environ.get(name)
    return fallback if value is None else value


def _helm_parameters(spec: AppSpec) -> list[dict[str, str]]:
    """AppSpec → generic-app chart helm parameters（WORKPKG-BO1 根因修正）。

    舊實作只傳 ``image``／``replicas`` 兩參數：chart ``hostname`` 預設空 →
    IngressRoute 不渲染（URL 404）；``ports`` 預設空 → Service 不渲染；
    TLS／imagePullSecrets 缺失 → 准入與拉 image 失敗（BD1 曾手動補同一組）。
    此處把 ``app_reconciler.spec_for`` 的 values 完整映射為 chart
    ``values.schema.json``（``additionalProperties: false``）合法的參數。
    """
    values = dict(spec.values or {})
    run_options = dict(values.get("run_options") or {})
    params: list[dict[str, str]] = []

    def put(name: str, value: object, force_string: bool = False) -> None:
        param: dict = {"name": name, "value": str(value)}
        if force_string:
            # 純數字／true／null 這類值，helm --set 會解析成數字或布林，
            # env.value 等字串欄位就 unmarshal 失敗（例：MYSQL_ROOT_PASSWORD=123456）。
            param["forceString"] = True
        params.append(param)

    repository, digest, tag = _split_image_ref(spec.image)
    put("image.repository", repository)
    if digest:
        put("image.digest", digest)
    if tag:
        put("image.tag", tag)
    mode = str(values.get("mode") or "service")
    if mode in ("service", "job", "cronjob", "interactive"):
        put("mode", mode)
    # WORKPKG-CW1：keep terminal（等同 docker run -it）。mode: interactive 與
    # run_options.stdin／tty 都映射成 chart 的 stdin＋tty 兩個獨立 values；
    # 開啟時副本固定 1、不送 autoscaling（HPA 會蓋掉固定副本）、不自動補 80 埠。
    keep_terminal = (
        mode == "interactive"
        or bool(run_options.get("stdin"))
        or bool(run_options.get("tty"))
    )
    if keep_terminal:
        put("stdin", "true")
        put("tty", "true")
    os_name = str(values.get("os") or "")
    if os_name in ("linux", "windows"):
        put("os", os_name)
    hostname = str(values.get("subdomain") or "").strip()
    if hostname:
        put("hostname", hostname)
    # keep terminal：副本固定 1（chart deployment.yaml 對 interactive 也強制 1，
    # 這裡顯式送出以覆蓋 spec.replicas 的舊值）。
    put("replicas", 1 if keep_terminal else int(spec.replicas))
    cpu = int(values.get("cpu_millicores") or 0)
    memory = int(values.get("memory_mb") or 0)
    if cpu > 0:
        # WORKPKG-QP1：CPU request 與 limit 拆分。request 取
        # run_options.cpu_request_millicores（新欄位；未填＝cpu_millicores，
        # 與舊行為一致）；limit 維持舊公式 min(cpu*2,32000)m 不動——應用要用
        # CPU 時照樣可以衝到 limit。request 只影響排程 reservation：tenant
        # shared pool（2000m/node）250m request 比 500m 多塞一倍應用。
        limit_cpu = min(cpu * 2, 32000)
        req_cpu = int(run_options.get("cpu_request_millicores") or cpu)
        # 防呆 clamp：request 不得超過 limit（request>limit 會被 API server 拒）。
        req_cpu = max(1, min(req_cpu, limit_cpu))
        put("resources.requests.cpu", f"{req_cpu}m")
        put("resources.limits.cpu", f"{limit_cpu}m")
    if memory > 0:
        put("resources.requests.memory", f"{memory}Mi")
        put("resources.limits.memory", f"{min(memory * 2, 65536)}Mi")
    ports = run_options.get("ports") or []
    if not ports and mode == "service" and not keep_terminal:
        # 映像無 EXPOSE metadata／未填 ports 時：service 模式預設暴露 80，
        # 否則 chart 不渲染 Service／IngressRoute，URL 永遠 404（BO1 根因）。
        # WORKPKG-CW1：keep terminal 的部署不補 80（沒有服務在聽，補了只是
        # 讓前端顯示一個連不上的 URL）。
        ports = [80]
    # WORKPKG-CW1：使用者自訂 command／args／env 傳遞。chart values.schema.json
    # 支援 command／args／env，但舊實作只映射 ports／resources／autoscaling 等——
    # run_options.command（docker run 的 ENTRYPOINT 覆寫）與 run_options.env 被
    # 靜默丟棄，部署結果与使用者輸入不符（ubuntu app 實測：自訂 command 不生效）。
    # helm parameters 陣列語法：command[0]、env[0].name／env[0].value。
    command = run_options.get("command")
    if isinstance(command, list) and command:
        for i, item in enumerate(command):
            put(f"command[{i}]", str(item), force_string=True)
    args = run_options.get("args")
    if isinstance(args, list) and args:
        for i, item in enumerate(args):
            put(f"args[{i}]", str(item), force_string=True)
    env = run_options.get("env")
    if isinstance(env, dict) and env:
        for i, (key, val) in enumerate(env.items()):
            put(f"env[{i}].name", str(key))
            put(f"env[{i}].value", "" if val is None else str(val), force_string=True)
    # WORKPKG-BQ1: 通用主埠選擇（HTTP 候選優先、不取 SSH；無 per-image 特例）。
    # 原本所有 int port 都是 name=http/expose=http → 多埠映像（如 gitea 22+3000）
    # 會產生同名 Service port，且 chart IngressRoute 取最後一個 expose=http
    # （可能是 SSH 22）。現在：主埠 expose=http（IngressRoute 路由到它），
    # 其餘 expose=tcp（僅集群內 Service 存取）；使用者可顯式指定 primary_port。
    int_ports = [int(p) for p in ports if not isinstance(p, dict)]
    primary = resolve_primary_port(int_ports, run_options.get("primary_port"))
    if primary is None and int_ports and mode in ("service", "interactive"):
        raise KubectlError(
            f"無法確定 HTTP 主埠：ports {int_ports} 全部是 SSH 埠（22），"
            "請指定 run_options.primary_port 或調整映像曝露埠"
        )
    # WORKPKG-PA2：dict port 的 ``protocol`` 下傳到 chart（舊寫死 TCP → UDP 無法生效；
    # Service／NetworkPolicy／containerPort 的 protocol 全部來自此參數）。名稱規則
    # 穩定：HTTP 主埠＝``http``、其餘＝``port-<n>-<proto>``（如 ``port-22-tcp``、
    # ``port-53-udp``）——dict 未填 name 時不再一律預設 ``http``（多個未命名埠會
    # 同名衝突，Service port name 必須唯一）；显式 name 照用，撞名時加數字後綴。
    used_names: set[str] = set()

    def unique_name(base: str) -> str:
        name = base
        n = 2
        while name in used_names:
            name = f"{base}-{n}"
            n += 1
        used_names.add(name)
        return name

    # WORKPKG-PA4：per-port 对外 hostname 的追蹤旗標——bare <subdomain> 只配給
    # 「主 http 埠」一個（其余 http／tls 埠用 <port>-<subdomain>）。
    base_hostname_assigned = False
    for i, port in enumerate(ports):
        if isinstance(port, dict):
            container = int(port.get("containerPort") or port.get("port") or 80)
            protocol = str(port.get("protocol") or "TCP").upper()
            if protocol not in ("TCP", "UDP"):
                protocol = "TCP"  # 未知協定回落 TCP（chart schema 只收 TCP|UDP）
            expose = str(port.get("expose") or "http")
            if expose == "only-cluster":  # 前端詞彙（PA3）→ 後端詞彙（PA4）
                expose = "none"
            name = str(port.get("name") or "").strip()
            if not name:
                name = (
                    "http"
                    if expose == "http"
                    else f"port-{container}-{protocol.lower()}"
                )
        else:
            container = int(port)
            protocol = "TCP"
            if primary is not None and container == primary:
                name, expose = "http", "http"
            else:
                name, expose = f"port-{container}-tcp", "tcp"
        put(f"ports[{i}].name", unique_name(name))
        put(f"ports[{i}].containerPort", container)
        put(f"ports[{i}].protocol", protocol)
        if expose in ("http", "tls", "tcp", "udp", "none"):
            put(f"ports[{i}].expose", expose)
        # WORKPKG-PA4：每埠对外 hostname（只有 http／tls 埠有）。
        # 主 http 埠 → <subdomain>（不變；primary 未定時——全 dict 埠的舊資料——
        # 第一個 http 埠拿 bare subdomain，維持 PA4 前行為）；其余 http 埠与
        # tls 埠 → <port>-<subdomain>（例 8080-myapp-user1.apps.hwyuan.uk，
        # 现有 wildcard *.apps.hwyuan.uk 已蓋；Traefik 依網域名稱／SNI 轉到
        # 对应埠，使用者一律走 443）。tcp／udp／none 埠无对外 hostname，不送。
        if hostname and expose in ("http", "tls"):
            if (
                expose == "http"
                and not base_hostname_assigned
                and (primary is None or container == primary)
            ):
                put(f"ports[{i}].hostname", hostname)
                base_hostname_assigned = True
            else:
                put(f"ports[{i}].hostname", f"{container}-{hostname}")
    # WORKPKG-PR5：volumes 传递——compose named volume → PVC（StatefulSet
    # volumeClaimTemplates）／host path、anonymous → emptyDir。旧实作不送
    # volumes → chart 收到 ``volumes: []`` → Deployment 没有挂载、没有 PVC，
    # 也没有任何警告（USER-JOURNEY-4 P1-2 静默缺口）。阵列语法
    # ``volumes[i].*``；chart schema：path（``^/``）、type（emptyDir|
    # persistent）、name、size、storageClass、readOnly。
    for i, v in enumerate(values.get("volumes") or []):
        if not isinstance(v, dict):
            continue
        path = str(v.get("path") or "")
        if not path.startswith("/"):
            continue  # chart schema 要求 ^/；无效值已在转换层挡下
        put(f"volumes[{i}].path", path)
        vtype = str(v.get("type") or "emptyDir")
        put(
            f"volumes[{i}].type",
            vtype if vtype in ("emptyDir", "persistent") else "emptyDir",
        )
        if v.get("name"):
            put(f"volumes[{i}].name", str(v["name"]))
        if v.get("size"):
            put(f"volumes[{i}].size", str(v["size"]))
        if v.get("storageClass"):
            put(f"volumes[{i}].storageClass", str(v["storageClass"]))
        if v.get("readOnly"):
            put(f"volumes[{i}].readOnly", "true")
    entry_point = _cfg("ARGOCD_ENTRY_POINT", DEFAULT_ENTRY_POINT)
    if entry_point:
        put("ingressRoute.entryPoints[0]", entry_point)
    tls_secret = _cfg("ARGOCD_TLS_SECRET", DEFAULT_TLS_SECRET_NAME)
    if tls_secret:
        put("ingressRoute.tls.secretName", tls_secret)
    pull_secret = _cfg("ARGOCD_IMAGE_PULL_SECRET", DEFAULT_IMAGE_PULL_SECRET)
    if pull_secret:
        put("imagePullSecrets[0].name", pull_secret)
    # WORKPKG-CW1：keep terminal 部署不送 autoscaling——HPA 的 minReplicas 會把
    # 副本撐回去，蓋掉「副本固定 1」的語意（chart hpa.yaml 也已條件收緊）。
    autoscaling = run_options.get("autoscaling") or {}
    if autoscaling.get("enabled") and not keep_terminal:
        put("autoscaling.enabled", True)
        put("autoscaling.min", int(autoscaling.get("min") or autoscaling.get("min_replicas") or 1))
        put("autoscaling.max", int(autoscaling.get("max") or autoscaling.get("max_replicas") or 6))
        cpu_target = autoscaling.get("cpu") or autoscaling.get("target_cpu_percent")
        if cpu_target:
            put("autoscaling.cpu", int(cpu_target))
    return params


@dataclass
class KubectlArgoCDClient:
    """以 kubectl 實現 ``ArgoCDClient`` Protocol 的真實 Argo CD client。

    - ``runner``：注入點（測試用 fake；預設 subprocess）。
    - ``namespace``：Application 所在 namespace（預設 ``argocd``）。
    - ``project``：AppProject（預設 ``default``；租戶应用应设 ``tenants``）。
    - ``repo_url``：chart source repoURL（必填，fail-loud）。
    - ``context``：kubectl context（預設用 KUBECONFIG 環境）。
    - ``dry_run``：apply 加 ``--dry-run=server``（伺服端校驗、不落盤）。
    - ``calls``：所有 (argv, stdin) 审计记录。
    """

    runner: Runner = field(default=default_runner)
    context: str | None = None
    namespace: str = "argocd"
    project: str = "default"
    repo_url: str | None = None
    target_revision: str = "main"
    chart_path: str = ""
    # 租戶 namespace 不存在時先建立（帶 tenant／tier 標籤）。from_env 預設開啟；
    # 否則新租戶第一個應用會因 namespaces "t-<user>" not found 永遠 Missing。
    ensure_namespace: bool = False
    default_namespace: str = "default"
    auto_sync: bool = False
    dry_run: bool = False
    calls: list[tuple[list[str], str | None]] = field(default_factory=list)

    @classmethod
    def from_env(cls, **overrides) -> "KubectlArgoCDClient":
        """從環境變數組態（不讀任何憑據；認證交給 kubectl 環境）。"""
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
        kwargs.setdefault("ensure_namespace", True)
        return cls(**kwargs)

    # --- ArgoCDClient Protocol ---

    def list_applications(self) -> list[ActualApplication]:
        """列出本元件管理的 Application（無 managed-by label 的不納入）。"""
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
                continue  # 非本元件管理：不納入 diff（避免誤刪 orphan）
            annotations = meta.get("annotations") or {}
            raw = annotations.get(APP_SPEC_ANNOTATION)
            try:
                tracked = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                tracked = {}  # 损坏的 annotation 视为空 spec（drift 会捕获）
            status = item.get("status") or {}
            # WORKPKG-BO1：condition／health message → error 欄位（供
            # app_deploy_sync 回寫 app.status；如 InvalidSpecError）。
            conditions = status.get("conditions") or []
            error_parts = [
                # 带上 condition type 前綴（如「InvalidSpecError: ...」），便於
                # portal／audit 直接看出失敗種類。
                f"{c.get('type')}: {c.get('message')}"
                if c.get("message") and c.get("type")
                else str(c.get("message") or c.get("type") or "")
                for c in conditions
                if isinstance(c, dict) and (c.get("message") or c.get("type"))
            ]
            error = "; ".join(part for part in error_parts if part)[:500]
            if not error:
                error = str((status.get("health") or {}).get("message") or "")[:500]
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
                    error=error,
                )
            )
        return apps

    def apply(self, spec: AppSpec) -> None:
        """建立或更新 Application（kubectl apply 冪等 upsert）。

        WORKPKG-PR3：apply 後主動觸發一次硬刷新（``hard_refresh``），消除
        「chart 已更新但 repo-server 以旧快取算繪」的時序窗口（DF1 §4 缺口 1：
        新 Application ComparisonError）。dry-run 不落盤資源，不刷新。
        """
        self._apply(spec, f"apply application {spec.name}")
        if not self.dry_run:
            self.hard_refresh(spec.name)

    def hard_refresh(self, name: str) -> None:
        """WORKPKG-PR3：對 Application 觸發一次硬刷新（绕過 repo-server 快取）。

        根因（DF1 §4 缺口 1）：chart 更新推送後，ArgoCD repo-server 可能仍以
        旧 revision 快取算繪 → helm template 對旧 schema 失敗 → Application
        ComparisonError、app 卡 error（df1-nginx 首測實測）。DF1 實測：設
        ``argocd.argoproj.io/refresh=hard`` 立即恢复 Synced。

        實作：先移除再設定（兩次 annotate）——annotation 已是同值時直接
        overwrite 不會產生變更事件、controller 不会重觸發；移除不存在的
        annotation 對 API server 為 no-op，故兩步恒安全。後端 SA 已具 argocd ns
        applications 的 patch 權限（gitops platform/portal/rbac.yaml，BZ5），
        无需额外 RBAC。失敗抛 ``KubectlError``（fail-loud，sync_app 會記
        ``app.reconcile_failed`` audit）。
        """
        for patch in (
            f"{REFRESH_ANNOTATION}-",
            f"{REFRESH_ANNOTATION}={HARD_REFRESH_VALUE}",
        ):
            rc, _out, err = self._run(
                self._argv(
                    "annotate",
                    f"application.argoproj.io/{name}",
                    "-n",
                    self.namespace,
                    patch,
                    "--overwrite",
                )
            )
            self._check(
                rc, err, f"hard-refresh annotation {patch} for application {name}"
            )

    def delete(self, name: str) -> None:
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
        # WORKPKG-BO1 根因修正①：chart_path 缺席時 ArgoCD 報 InvalidSpecError
        # （spec.source.repoURL and either spec.source.path or spec.source.chart
        # are required），Application 永不 sync（n8n 卡死即此）。fail-loud。
        if not self.chart_path:
            raise KubectlError(
                "chart_path 未设置（ARGOCD_CHART_PATH）：拒绝生成无 source.path 的 "
                "Application（ArgoCD 会报 InvalidSpecError；见 docs/WORKPKG-BO1.md）"
            )
        tracked = {
            "image": spec.image,
            "replicas": int(spec.replicas),
            "values": dict(spec.values),
        }
        source: dict[str, object] = {
            "repoURL": self.repo_url,
            "targetRevision": self.target_revision,
            "path": self.chart_path,
        }
        # WORKPKG-BO1 根因修正②：完整 helm 參數映射（hostname／ports／resources／
        # TLS／imagePullSecrets／autoscaling），不再只傳 image＋replicas。
        source["helm"] = {"parameters": _helm_parameters(spec)}
        manifest: dict[str, object] = {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "Application",
            "metadata": {
                "name": spec.name,
                "namespace": self.namespace,
                "labels": {MANAGED_LABEL: MANAGED_LABEL_VALUE},
                # WORKPKG-BO1 根因修正③：ArgoCD resource finalizer——刪除
                # Application 時由 ArgoCD 級聯 prune 其渲染出的
                # Deployment／Service／IngressRoute／HPA（否則留孤兒資源，
                # 同名 App 重建時衝突）。通用機制，不 tied 任何映像。
                "finalizers": ["resources-finalizer.argocd.argoproj.io"],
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

    def _ensure_tenant_namespace(self, spec: AppSpec) -> None:
        ns = str((spec.values or {}).get("namespace") or self.destination_namespace(spec.name))
        if not ns.startswith("t-"):
            return
        rc, _o, _e = self._run(self._argv("get", "namespace", ns))
        if rc == 0:
            return
        username = spec.name.split("--", 1)[0]
        # kubectl create namespace 不支援 --label，改用 apply manifest（冪等）。
        manifest = {
            "apiVersion": "v1",
            "kind": "Namespace",
            "metadata": {
                "name": ns,
                "labels": {
                    "platform.hwyuan.uk/tenant": username,
                    "platform.hwyuan.uk/tier": "shared",
                },
            },
        }
        rc, _o, err = self._run(self._argv("apply", "-f", "-"), stdin=json.dumps(manifest))
        self._check(rc, err, f"create namespace {ns}")

    def _apply(self, spec: AppSpec, what: str) -> None:
        if self.ensure_namespace and not self.dry_run:
            self._ensure_tenant_namespace(spec)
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