"""WORKPKG-BO1：app 映像 ECR 鏡像＋驗證服務。

根因背景（見 docs/WORKPKG-BO1.md）：集群准入（Kyverno VAP ``tenant-image-source``）
只允許 ECR digest 引用（``<ECR host>/...@sha256:<64hex>``）；而 portal
``POST /v1/apps`` 把使用者給的 ``docker.io/...:latest`` 直接寫進 DB 交給 ArgoCD
→ 要嘛被准入拒絕、要嘛 registry 不存在（``docker.io/library/n8n`` 實測 404），
且完全沒有狀態回寫，app 永遠卡 CREATING。

本服務補上 create→deploy 鏈缺的那一步（由 ``app.jobs.app_deploy_sync`` 每輪呼叫）：

1. 已是 ECR digest 引用 → no-op（回 False）。
2. 否則 ``image_registry.inspect_image()`` 驗證＋解析（固定選 linux/amd64 平台
   manifest digest、讀 EXPOSE ports）；解析不了抛 ``ImageUnavailableError``
   （呼叫端寫 ``app.status=ERROR``＋audit，不再無聲猜測）。
3. ``APP_IMAGE_MIRROR_ENABLED`` 開啟時，用集群內 buildkitd（與 BG1
   ``buildkit_executor`` 同機制）``FROM <source>@<digest>`` 重推至
   ``<ECR host>/docker-hub/<repo>``，把推得的 digest 寫回 ``app.image``；
   ECR repo 以 boto3 冪等預建（backend SA 已有 ECR 權限，BO1 實測）。
4. ``run_options.ports`` 为空時用 EXPOSE ports 回填（如 n8n=5678），讓 chart
   能渲染 Service／IngressRoute（BO1 根因之一：DB ports 全空）。

離線測試：runner／``_ensure_ecr_repository``／``inspect_image`` 均可注入或
monkeypatch，零集群呼叫、零網路。
"""
from __future__ import annotations

import json
import logging
import os
import re
import shlex
import subprocess
import uuid

from sqlalchemy.orm import Session

from app.models import App, AuditLog
from app.services import image_registry, image_suggest

logger = logging.getLogger(__name__)

SCHEDULER_OPERATOR = "system"
_DEFAULT_ECR_HOST = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
_MIRROR_REPO_PREFIX = "docker-hub"
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
# WORKPKG-CF1：buildctl --metadata-file 輸出的 JSON 同時含 containerimage.config
# （config blob digest）與 containerimage.digest（manifest digest）。必須按鍵名
# 取值——全域 sha256 regex 會抓到先出現者（實測 config 在前 → 寫回 config
# digest → ECR 沒有該 digest → 部署必失敗）。同 buildkit_executor.py 模式。
_META_DIGEST_RE = re.compile(r'"containerimage\.digest"\s*:\s*"(sha256:[0-9a-f]{64})"')
_REF_RE = re.compile(r"^[A-Za-z0-9._@:/+-]{1,300}$")


class ImageUnavailableError(RuntimeError):
    """映像無法解析、或不符合准入且未開啟自動鏡像：呼叫端應標記 app ERROR。"""


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def ecr_host() -> str:
    return os.environ.get("BUILD_ECR_REGISTRY") or _DEFAULT_ECR_HOST


def is_ecr_digest_ref(image: str) -> bool:
    """``<ECR host>/<repo>@sha256:<64hex>``（准入策略 ``tenant-image-source`` 允許形）。"""
    host = re.escape(ecr_host())
    return bool(re.match(rf"^{host}/[\w./-]+@sha256:[0-9a-f]{{64}}$", (image or "").strip()))


def mirror_target(image: str) -> tuple[str, str]:
    """來源引用 → ``(ECR 目標 repo 路径, push tag)``。

    ``docker.io/library/n8n:latest`` → ``(<ECR>/docker-hub/library-n8n, latest)``；
    repo 路径中的 ``/`` 摺成 ``-``（一個映像一個 repo，與 ECR 命名慣例一致）。
    """
    _, repo, tag, _ = image_registry.parse_image_ref(image)
    repo_path = f"{ecr_host()}/{_MIRROR_REPO_PREFIX}/{repo.replace('/', '-')}"
    return repo_path, (tag or "latest")


def _default_runner(argv, stdin=None, timeout=60.0):
    proc = subprocess.run(  # nosec - argv 由本模組構造，不经 shell
        argv, input=stdin, capture_output=True, text=True, timeout=timeout
    )
    return proc.returncode, proc.stdout, proc.stderr


def _ensure_ecr_repository(repo_uri: str) -> None:
    """冪等建立 ECR repo（boto3；backend SA 已有 ECR 權限，BO1 實測）。

    失敗不阻斷（RepositoryExists／暫時性網路問題等）：後續 buildctl push 會
    fail-loud 給出明確錯誤。離線測試以 monkeypatch 替換。
    """
    path = repo_uri.split("/", 1)[1] if "/" in repo_uri else repo_uri
    try:
        import boto3  # lazy import：離線測試不需要

        boto3.client("ecr", region_name=os.environ.get("AWS_REGION", "us-west-2")).create_repository(
            repositoryName=path
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("ECR repo ensure skipped (%s): %s", path, exc)


def _find_buildkit_pod(runner) -> str:
    namespace = os.environ.get("BUILDKIT_NAMESPACE", "build-system")
    label = os.environ.get("BUILDKIT_POD_LABEL", "app=buildkitd")
    rc, out, err = runner(
        [
            "kubectl", "-n", namespace, "get", "pods", "-l", label,
            "--field-selector", "status.phase=Running",
            "-o", "jsonpath={.items[0].metadata.name}",
        ],
        None,
        timeout=30,
    )
    if rc != 0 or not (out or "").strip():
        raise ImageUnavailableError(
            f"{namespace} ns 找不到 Running 的 buildkitd pod（label {label}）："
            f"{(err or out).strip()[:200]}"
        )
    return out.strip()


# 【WORKPKG-DF1／DC1 2026-12-18】buildctl 失敗輸出摘要：
# 原本 [:300] 保留「前端」，audit 只看得到 build log 中段（例如 #3 [internal] load
# .dockerignore），真正錯誤（failed to push/denied/token expired）在「尾端」被切掉，
# UI/audit 無法診斷（DC1：53 筆 denied 全部呈現為無意義中段）。
# 策略：① 先抽 error 樣式的行（含 push/denied/auth/ERROR 等关键词）；② 抽不到就保留尾端。
_BK_ERROR_LINE_RE = re.compile(
    r"(failed to push|denied|unauthorized|forbidden|token has expired|"
    r"no match for platform|manifest unknown|manifest blob unknown|"
    r"unexpected|ERROR|error[:.]|EOF|timeout|no space left)",
    re.IGNORECASE,
)


def _summarize_buildkit_failure(err: str | None, out: str | None, *, limit: int = 600) -> str:
    """從 buildctl 的 stdout/stderr 抽出可診斷摘要（錯誤行優先，否則保留尾端）。"""
    text = ((err or "").strip() + "\n" + (out or "").strip()).strip()
    if not text:
        return "（buildctl 無輸出）"
    hits: list[str] = []
    seen: set[str] = set()
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and _BK_ERROR_LINE_RE.search(ln) and ln not in seen:
            seen.add(ln)
            hits.append(ln)
    if hits:
        return " | ".join(hits[:5])[:limit]
    # 抽不到錯誤行 → 保留尾端（buildkit 的總結在最後）
    return text[-limit:]


def _mirror_via_buildkit(
    pinned_ref: str, target: str, *, runner=None, timeout_s: float = 600.0
) -> str:
    """buildkitd ``FROM <pinned_ref>`` 重推 → 回傳推得映像 digest。

    與 BG1 ``buildkit_executor`` 同機制（buildctl dockerfile.v0 frontend＋
    ``--output type=image,push=true --metadata-file``），差別：來源釘選
    ``<source>@<digest>``（保證鏡像內容＝已驗證內容），ECR repo 由本服務
    冪等預建。失败抛 ``ImageUnavailableError``。
    """
    runner = runner or _default_runner
    for ref in (pinned_ref, target):
        if not _REF_RE.match(ref) or ".." in ref:
            raise ImageUnavailableError(f"不合法的鏡像引用：{ref!r}")
    addr = os.environ.get("BUILDKIT_ADDR", "tcp://127.0.0.1:1234")
    namespace = os.environ.get("BUILDKIT_NAMESPACE", "build-system")
    pod = _find_buildkit_pod(runner)
    workdir = f"/tmp/bo1-mirror-{uuid.uuid4().hex[:8]}"
    script = (
        "set -eu\n"
        f"W={shlex.quote(workdir)}\n"
        f"rm -rf \"$W\"; mkdir -p \"$W\"\n"
        f"printf 'FROM %s\\n' {shlex.quote(pinned_ref)} > \"$W/Dockerfile\"\n"
        f"buildctl --addr {shlex.quote(addr)} build"
        " --frontend dockerfile.v0"
        f" --local context=\"$W\" --local dockerfile=\"$W\""
        f" --output type=image,name={shlex.quote(target)},push=true"
        f" --metadata-file=\"$W/meta.json\"\n"
        "cat \"$W/meta.json\"\n"
        f"rm -rf \"$W\"\n"
    )
    rc, out, err = runner(
        ["kubectl", "-n", namespace, "exec", pod, "--", "sh", "-c", script],
        None,
        timeout=timeout_s,
    )
    if rc != 0:
        raise ImageUnavailableError(
            f"buildkit 鏡像失敗（rc={rc}）：{_summarize_buildkit_failure(err, out)}"
        )
    match = _META_DIGEST_RE.search(out or "")
    if not match:
        raise ImageUnavailableError(
            f"無法從 buildctl 輸出解析 containerimage.digest：{_summarize_buildkit_failure(out, err, limit=300)}"
        )
    return match.group(1)


def ensure_ecr_image_for(
    db: Session,
    tenant_id: str,
    image: str,
    *,
    audit_target: str,
    audit_action: str = "app.image_mirrored",
    runner=None,
) -> tuple[str, dict]:
    """通用映像合規（WORKPKG-BZ7）：任意映像 → ECR digest 引用。

    與 ``ensure_ecr_image``（寫回 App 記錄）不同，本函式不改動任何
    app／stack 記錄——只回傳最終引用，由呼叫端（stack 部署 worker）
    自行寫回 definition；audit action／target 由呼叫端指定。

    回傳 ``(final_image, exposed_ports)``：
    - 已是 ECR digest 引用 → ``(image, {})``（no-op，無網路）。
    - 否則驗證＋解析 digest；``APP_IMAGE_MIRROR_ENABLED`` 開啟時經
      buildkitd 鏡像到 ECR 並寫 audit。

    失敗抛 ``ImageUnavailableError``（呼叫端標記 status ERROR）。
    """
    image = (image or "").strip()
    if is_ecr_digest_ref(image):
        return image, {}  # 已是合規 ECR digest 引用：no-op
    # 1) 驗證＋解析（固定 linux/amd64；404／401／網路等全轉成明確錯誤）
    try:
        info = image_registry.inspect_image(
            image,
            timeout_s=float(os.environ.get("APP_IMAGE_INSPECT_TIMEOUT_SECONDS", "20")),
        )
    except Exception as exc:  # noqa: BLE001 - RegistryUpstreamError／404／網路等
        # WORKPKG-CF1：短名不存在時附 Docker Hub 同名查詢建議（例 n8n →
        # n8nio/n8n）；查詢失敗回空字串、不影響主錯誤路徑。
        hint = image_suggest.suggestion_hint(image)
        suffix = f"（{hint}）" if hint else ""
        raise ImageUnavailableError(
            f"映像 {image} 無法解析：{str(exc)[:300]}{suffix}") from exc
    digest = str(info.get("digest") or "")
    if not _DIGEST_RE.fullmatch(digest):
        raise ImageUnavailableError(
            f"映像 {image} 取不到平台 digest：{json.dumps(info, ensure_ascii=False)[:200]}"
        )
    # 2) 自動鏡像（未啟用時 fail-loud：准入只收 ECR digest，繼續下去也是死）
    if not _env_flag("APP_IMAGE_MIRROR_ENABLED"):
        raise ImageUnavailableError(
            f"映像 {image} 非 ECR digest 引用；集群准入只允許 ECR 鏡像，"
            "且未開啟自動鏡像（APP_IMAGE_MIRROR_ENABLED）"
        )
    host, repo, _, _ = image_registry.parse_image_ref(image)
    pinned = f"{host}/{repo}@{digest}"
    repo_path, tag = mirror_target(image)
    _ensure_ecr_repository(repo_path)
    timeout_s = float(os.environ.get("APP_IMAGE_MIRROR_TIMEOUT_SECONDS", "600"))
    new_digest = _mirror_via_buildkit(
        pinned, f"{repo_path}:{tag}", runner=runner, timeout_s=timeout_s
    )
    new_image = f"{repo_path}@{new_digest}"
    if new_image != image:
        db.add(
            AuditLog(
                tenant_id=tenant_id,
                actor=SCHEDULER_OPERATOR,
                action=audit_action,
                target=audit_target,
                detail={"from": image, "to": new_image},
            )
        )
        db.commit()
    return new_image, (info.get("exposed_ports") or {})


def ensure_ecr_image(db: Session, app: App, *, runner=None) -> bool:
    """驗證＋鏡像＋EXPOSE ports 回填；回傳是否有修改 DB。

    失败抛 ``ImageUnavailableError``（呼叫端寫 ``app.status=ERROR``＋audit）。
    """
    old_image = (app.image or "").strip()
    new_image, exposed = ensure_ecr_image_for(
        db,
        app.tenant_id,
        old_image,
        audit_target=app.id,
        audit_action="app.image_mirrored",
        runner=runner,
    )
    changed = False
    if app.image != new_image:
        app.image = new_image
        changed = True
    # 3) EXPOSE ports 回填（run_options.ports 为空且是 service 時；n8n=5678 等）
    ports = sorted(
        {
            int(part)
            for part in (str(key).split("/", 1)[0] for key in exposed)
            if part.isdigit()
        }
    )
    run_options = dict(app.run_options or {})
    if not run_options.get("ports") and ports:
        run_options["ports"] = ports
        app.run_options = run_options
        changed = True
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action="app.ports_derived",
                target=app.id,
                detail={"ports": ports, "source": "image EXPOSE"},
            )
        )
    if changed:
        db.commit()
    return changed
