"""任務 2.7 最後一哩（工作包 BG1）：真 BuildKit executor。

把 ``build_runner.make_build_runner`` 骨架接到集群內 buildkitd
（``build-system`` ns、Kata runtime、tcp/1234——AA5b 已實測
buildctl build→push ECR→digest→pull 執行）：

1. ``kubectl``（image 內自帶 binary、in-cluster SA；RBAC：ClusterRole
   ``hwyuan-portal-backend`` 的 pods get/list＋``hwyuan-portal-backend-exec-get``
   的 pods/exec create，均经 SSAR 實測 allowed）找到 Running 的 buildkitd pod。
2. ``kubectl exec`` 在 pod 內跑建置腳本：``git clone`` 公共 repo →
   ``buildctl build``（dockerfile.v0 frontend、``--output type=image,push=true``、
   ``--metadata-file``）。push 憑據＝pod 內既有的 ``DOCKER_CONFIG=/docker-config``。
3. 從 metadata JSON 解析 ``containerimage.digest``（``sha256:<hex>``）回傳；
   ``make_build_runner`` 推進 pushing→succeeded 並寫入 ``image_digest``。

設計邊界（承 ``build_runner.py``）：
- 不寫任何憑據：portal process 不經手 registry 憑證；推送认证由 buildkitd pod
  挂载的 ``DOCKER_CONFIG``（``ecr-push-auth`` secret，``ecr-secret-refresh``
  cronjob 持續刷新）處理。
- CT1：push 前冪等預建目標 ECR repo（``tenants/<ns>/<image>``；重用
  ``image_mirror`` 的 boto3 ensure，backend SA 已有 ECR 權限——BO1 實測）。
  根因：repo 不存在時 buildkitd push 回 ``The repository … does not exist``。
- 輸入再驗證：repo_url 走 ``builds.validate_repo_url``（僅公共 GitHub HTTPS）；
  ref／context／dockerfile／image_name／job id 均白名单正则防注入，腳本參數
  另经 ``shlex.quote``。
- 不偽造 digest：任何步驟失敗（pod 找不到、clone／build／push 失敗、逾時、
  digest 解析不出）都抛 ``RuntimeError``，由 ``dispatch_build`` 標記 ``failed``。

接線：env ``BUILD_RUNNER_BACKEND=buildkit``（＋``BUILD_ECR_REGISTRY``、
``BUILDKIT_NAMESPACE``、``BUILDKIT_POD_LABEL``、``BUILD_RUNNER_TIMEOUT_SECONDS``）
→ ``main.py`` lifespan 呼叫 ``apply_build_backend()``；預設 ``none`` 不注入
（維持骨架離線行為：dispatch 標「runner 未設定」）。
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
from typing import Callable

from app.services.build_runner import image_repo_path

logger = logging.getLogger(__name__)

# Lab ECR registry（非密鑰；與 gitops backend.yaml 的映像位址同源）。
DEFAULT_REGISTRY = "175827184138.dkr.ecr.us-west-2.amazonaws.com"

_DEFAULT_POD_LABEL = "app=buildkitd"
_DEFAULT_ADDR = "tcp://127.0.0.1:1234"
_DEFAULT_TIMEOUT = 600

# buildctl --metadata-file 輸出内的 digest 欄位。
_DIGEST_RE = re.compile(r'"containerimage\.digest"\s*:\s*"(sha256:[0-9a-f]{64})"')
# 白名单（防 shell／路徑注入；腳本參數仍另经 shlex.quote 双保险）。
_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,253}$")
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]{0,253}$")
_IMAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _db_namespace_resolver(job) -> str:
    """預設 namespace resolver：由 job.tenant_id 查 Tenant.namespace。

    延遲 import＋自建 session（executor 在 dispatch_build 的 runner 內被呼叫，
    不复用請求 session，避免長交易）。
    """
    from app.db import SessionLocal
    from app.models import Tenant

    with SessionLocal() as db:
        tenant = db.get(Tenant, job.tenant_id)
        if tenant is None:
            raise RuntimeError(f"tenant 不存在：{job.tenant_id}")
        return tenant.namespace or ""


def _ensure_ecr_repo_default(repo_uri: str) -> None:
    """預設 ECR repo 預建（CT1）：重用 ``image_mirror._ensure_ecr_repository``。

    BO1 實測 backend SA（IRSA）已有 ECR 權限；boto3 ``create_repository`` 冪等，
    已存在（RepositoryExists）／暫時性失敗由該函式吞掉（debug log）——repo 真的
    不存在時，後續 buildctl push 會 fail-loud 給出明確 ECR 錯誤，不偽造成功。
    """
    from app.services.image_mirror import _ensure_ecr_repository

    _ensure_ecr_repository(repo_uri)


class BuildkitExecutor:
    """BuildKit executor：kubectl exec → buildkitd pod 內 build→push ECR。

    ``runner`` 注入 seam（離線測試用）：``Callable[[list[str]],
    subprocess.CompletedProcess]``；預設 ``subprocess.run(capture_output,
    text, timeout)``。``namespace_resolver``  likewise 可注入。
    """

    def __init__(
        self,
        *,
        registry: str = DEFAULT_REGISTRY,
        buildkit_namespace: str = "build-system",
        pod_label: str = _DEFAULT_POD_LABEL,
        buildkit_addr: str = _DEFAULT_ADDR,
        timeout_s: int = _DEFAULT_TIMEOUT,
        namespace_resolver: Callable[[object], str] | None = None,
        runner: Callable[[list[str]], subprocess.CompletedProcess] | None = None,
        ecr_ensurer: Callable[[str], None] | None = None,
    ) -> None:
        self.registry = (registry or DEFAULT_REGISTRY).rstrip("/")
        self.buildkit_namespace = buildkit_namespace
        self.pod_label = pod_label
        self.buildkit_addr = buildkit_addr
        self.timeout_s = timeout_s
        self._namespace_resolver = namespace_resolver or _db_namespace_resolver
        self._runner = runner
        # CT1：push 前冪等預建 tenants/<ns>/<image> ECR repo（seam 供離線測試）。
        self._ecr_ensurer = ecr_ensurer or _ensure_ecr_repo_default

    # -- internals ---------------------------------------------------
    def _run(self, cmd: list[str]) -> subprocess.CompletedProcess:
        try:
            if self._runner is not None:
                return self._runner(cmd)
            return subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout_s
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"kubectl 指令逾時（{self.timeout_s}s）：{' '.join(cmd[:5])} …"
            ) from exc

    def find_pod(self) -> str:
        """找 build-system ns 內第一支 Running 的 buildkitd pod。"""
        cmd = [
            "kubectl", "-n", self.buildkit_namespace, "get", "pods",
            "-l", self.pod_label,
            "--field-selector=status.phase=Running",
            "-o", "jsonpath={.items[0].metadata.name}",
        ]
        cp = self._run(cmd)
        if cp.returncode != 0:
            raise RuntimeError(
                f"查詢 buildkitd pod 失敗：{(cp.stderr or '').strip()[-300:]}"
            )
        pod = (cp.stdout or "").strip()
        if not pod:
            raise RuntimeError(
                f"{self.buildkit_namespace} ns 找不到 Running 的 buildkitd pod"
                f"（label {self.pod_label}）"
            )
        return pod

    @staticmethod
    def _validate(job) -> None:
        from app.services import builds

        err = builds.validate_repo_url(job.repo_url)
        if err:
            raise RuntimeError(f"repo URL 不合法：{err}")
        ref = (job.repo_ref or "main").strip()
        if not _SAFE_REF_RE.match(ref) or ".." in ref:
            raise RuntimeError(f"repo_ref 含非法字元：{ref!r}")
        ctx = (job.context or ".").strip() or "."
        if not _SAFE_PATH_RE.match(ctx) or ".." in ctx or ctx.startswith("/"):
            raise RuntimeError(f"context 路徑不合法：{ctx!r}")
        df = (job.dockerfile or "").strip()
        if df and (not _SAFE_REF_RE.match(df) or ".." in df):
            raise RuntimeError(f"dockerfile 路徑不合法：{df!r}")
        if not _IMAGE_NAME_RE.match(job.image_name or ""):
            raise RuntimeError(f"image_name 不合法：{job.image_name!r}")
        if not _JOB_ID_RE.match(job.id or ""):
            raise RuntimeError(f"job id 不合法（無法作為映像 tag）：{job.id!r}")

    def build_script(self, job, tenant_namespace: str) -> str:
        """組 buildkitd pod 內執行的 sh 腳本（所有變數已驗證＋quote）。

        流程：clone（--branch 失敗時 fallback 到 fetch ref，支援 SHA）→
        cd context → buildctl build（push ECR、metadata-file）→ cat metadata。
        context 路径组件已过白名单（无空白／特殊字元），可安全內嵌。
        """
        repo = image_repo_path(job, tenant_namespace, self.registry)
        tag = job.id  # 32-hex，ECR tag 合法且每 job 唯一
        q = shlex.quote
        # CQ1 防呆：register_build 已正規化（repo_url＝repo 根），但若 DB 內
        # 仍有旧／外來的 /tree/ URL，clone 前再解析一次取 repo 根（git clone
        # 不吃 /tree/ 路徑）；ref 以 job.repo_ref 優先、URL /tree/<ref> 次之。
        from app.services import builds as _builds

        _parsed = _builds.parse_github_repo_url(job.repo_url or "")
        clone_url = _parsed.repo_url if _parsed else (job.repo_url or "").strip()
        ref = q((job.repo_ref or "").strip() or (_parsed.ref if _parsed else "") or "main")
        url = q(clone_url)
        ctx = (job.context or ".").strip() or "."
        src = "$W/src" if ctx in ("", ".") else f"$W/src/{ctx}"
        df = (job.dockerfile or "").strip()
        df_opt = f" --opt filename={q(df)}" if df else ""
        # 缺失 Dockerfile 前測（CI1）：clone 後、buildctl 前先確認檔存在，
        # 不存在時直接輸出友善錯誤＋repo 顶层文件樹，避免 buildkit 的
        # 「open Dockerfile: no such file or directory」裸訊息。
        df_target = df or "Dockerfile"
        precheck = f"""if [ ! -f {q(df_target)} ]; then
  echo "ERROR_DOCKERFILE_MISSING: 在 context「{ctx}」找不到 Dockerfile（{df_target}）。" >&2
  echo "請在建置表單的 dockerfile 欄位指定正確路徑（相對於 context，例如 docker/Dockerfile），" >&2
  echo "或確認 repo 內含 Dockerfile。" >&2
  echo "--- repo 顶层文件（$W/src）---" >&2
  ls -1 "$W/src" 2>/dev/null | head -30 >&2
  echo "--- context 目录内容 ---" >&2
  ls -1 . 2>/dev/null | head -30 >&2
  exit 3
fi
"""
        return f"""set -eu
W=/tmp/bg1-{job.id}
rm -rf "$W"
mkdir -p "$W"
trap 'rm -rf "$W"' EXIT
git clone --quiet --depth 1 --branch {ref} {url} "$W/src" || {{
  rm -rf "$W/src"
  git clone --quiet --depth 1 {url} "$W/src"
  cd "$W/src"
  git fetch --quiet --depth 1 origin {ref}
  git checkout --quiet FETCH_HEAD
}}
cd {src}
{precheck}buildctl --addr {q(self.buildkit_addr)} build \\
  --frontend dockerfile.v0 \\
  --local context={src} --local dockerfile={src}{df_opt} \\
  --output type=image,name={q(repo + ':' + tag)},push=true \\
  --metadata-file="$W/meta.json"
cat "$W/meta.json"
"""

    def _ensure_repo_best_effort(self, repo_uri: str) -> None:
        """CT1：buildctl push 前冪等預建 ECR repo（best-effort，不阻斷）。

        根因（CT1 實測）：``tenants/<tenant>/app`` repo 不存在時 buildkitd push
        回 ``The repository with name … does not exist`` → 建置失败。預建後
        push 直接成功；預建本身失敗（權限／網路）則照樣讓 push fail-loud，
        錯誤訊息仍指向同一根因，不偽造成功。
        """
        try:
            self._ecr_ensurer(repo_uri)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "ECR repo 預建失敗（%s）：%s——若 repo 真的不存在，push 會报错",
                repo_uri,
                exc,
            )

    def __call__(self, job) -> str:
        """BuildExecutor 契約：build＋push，回傳 ``sha256:<hex>`` digest。"""
        self._validate(job)
        tenant_namespace = self._namespace_resolver(job)
        if not tenant_namespace:
            raise RuntimeError("tenant namespace 為空，無法定推送路徑")
        # CT1：先確保目標 ECR repo 存在（describe→不存在就 create，冪等），
        # 再找 pod／buildctl，避免 push 階段才報 repository does not exist。
        repo_uri = image_repo_path(job, tenant_namespace, self.registry)
        self._ensure_repo_best_effort(repo_uri)
        pod = self.find_pod()
        script = self.build_script(job, tenant_namespace)
        cmd = [
            "kubectl", "-n", self.buildkit_namespace, "exec", pod,
            "--", "sh", "-c", script,
        ]
        cp = self._run(cmd)
        if cp.returncode != 0:
            out = (cp.stderr or cp.stdout or "").strip()
            tail = out[-400:]
            # CI1：Dockerfile 缺失的裸錯誤 → 友善引導＋repo 顶层文件樹。
            if "ERROR_DOCKERFILE_MISSING" in out or "failed to read dockerfile" in out:
                lines = [
                    ln for ln in out.splitlines()
                    if ln.strip() and not ln.startswith(("#1", "#2", "#3", "#4", "#5"))
                ]
                raise RuntimeError(
                    "找不到 Dockerfile。可能原因：repo 根目錄沒有 Dockerfile，"
                    "或未在表單 dockerfile 欄位指定子路徑。詳細資訊：\n"
                    + "\n".join(lines[-20:])
                )
            raise RuntimeError(
                f"buildkitd 建置失敗（pod {pod}、rc={cp.returncode}）：{tail}"
            )
        m = _DIGEST_RE.search(cp.stdout or "")
        if not m:
            raise RuntimeError("無法從 buildctl metadata 輸出解析 containerimage.digest")
        return m.group(1)


def apply_build_backend(
    backend: str | None = None,
    *,
    registry: str | None = None,
    buildkit_namespace: str | None = None,
    timeout_s: int | None = None,
    executor: "BuildkitExecutor | None" = None,
) -> str:
    """依 ``BUILD_RUNNER_BACKEND`` 注入真 BuildKit executor，回傳實際後端名稱。

    - ``buildkit`` → ``builds.set_build_runner(make_build_runner(executor))``。
    - 其他（預設 ``none``）→ 不注入，維持骨架行為（離線／測試）。

    ``executor`` 參數供測試注入；其餘 env：``BUILD_ECR_REGISTRY``、
    ``BUILDKIT_NAMESPACE``、``BUILDKIT_POD_LABEL``、
    ``BUILD_RUNNER_TIMEOUT_SECONDS``。
    """
    backend = (backend or os.environ.get("BUILD_RUNNER_BACKEND", "none")).strip().lower()
    if backend != "buildkit":
        return backend or "none"
    if executor is None:
        executor = BuildkitExecutor(
            registry=registry
            or os.environ.get("BUILD_ECR_REGISTRY")
            or DEFAULT_REGISTRY,
            buildkit_namespace=buildkit_namespace
            or os.environ.get("BUILDKIT_NAMESPACE")
            or "build-system",
            pod_label=os.environ.get("BUILDKIT_POD_LABEL") or _DEFAULT_POD_LABEL,
            timeout_s=timeout_s
            or int(os.environ.get("BUILD_RUNNER_TIMEOUT_SECONDS") or _DEFAULT_TIMEOUT),
        )
    from app.services import builds
    from app.services.build_runner import make_build_runner

    builds.set_build_runner(make_build_runner(executor))
    return backend


def build_backend_from_env() -> str:
    """目前環境變數選擇的後端（不實際注入，供診斷／測試）。"""
    return (os.environ.get("BUILD_RUNNER_BACKEND", "none") or "none").strip().lower()