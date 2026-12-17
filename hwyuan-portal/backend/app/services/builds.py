"""Git repo build service (task 2.7).

Registers a public repository URL and enqueues a build job. Execution is
delegated to an injected runner (``set_build_runner``) so the portal never
clones or builds in-process; production would hand the job to the
image-builder operator (BuildKit inside Kata) which pushes to
``tenants/<namespace>/`` and deploys by digest.

State machine: queued -> building -> pushing -> succeeded | failed;
queued -> cancelled is allowed only before pickup.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.models import BuildJob, BuildStatus

# 公共 GitHub HTTPS URL（task scope: 公共 GitHub）。工作包 CQ1：除 repo 根
# URL 外，也接受 GitHub 網頁的 subdirectory URL ``/tree/<ref>[/<path>]``
# （使用者常直接貼瀏覽器網址列的位址）；register_build 會解析並正規化。
_ORG_REPO = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
_GITHUB_REPO_RE = re.compile(
    rf"^(https://github\.com/{_ORG_REPO}(?:\.git)?)/?$"
)
# /tree/<ref>[/<path>]：ref 非空；path 為斜線分隔的白名單字元段（可多層）。
_GITHUB_TREE_RE = re.compile(
    rf"^(https://github\.com/{_ORG_REPO}(?:\.git)?)/tree/"
    r"([^/]+)(?:/((?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+))?/?$"
)

_build_runner: Callable[[BuildJob], None] | None = None


@dataclass(frozen=True)
class ParsedRepoUrl:
    """解析後的 GitHub repo 位址三要素。

    - ``repo_url``：repo 根（``https://github.com/<org>/<repo>``，保留原样
      的 ``.git`` 後綴——git clone 兩者都吃）。
    - ``ref``：``/tree/<ref>`` 的分支／標籤；repo 根 URL 時為 None。
    - ``subpath``：``/tree/<ref>/<path>`` 的子目錄（repo 根相對路徑）；
      無子目錄時為 None。
    """

    repo_url: str
    ref: str | None
    subpath: str | None


def parse_github_repo_url(url: str) -> ParsedRepoUrl | None:
    """解析公共 GitHub HTTPS URL；不合法回 None（零網路、純字串）。"""
    url = (url or "").strip()
    m = _GITHUB_TREE_RE.match(url)
    if m:
        ref, subpath = m.group(2), m.group(3)
        if ".." in ref.split("/") or (subpath and ".." in subpath.split("/")):
            return None
        return ParsedRepoUrl(repo_url=m.group(1), ref=ref, subpath=subpath)
    m = _GITHUB_REPO_RE.match(url)
    if m:
        return ParsedRepoUrl(repo_url=m.group(1), ref=None, subpath=None)
    return None


def set_build_runner(runner: Callable[[BuildJob], None] | None) -> None:
    global _build_runner
    _build_runner = runner


def validate_repo_url(url: str) -> str | None:
    """Return an error message, or None when the URL is acceptable.

    工作包 CQ1：接受 ``https://github.com/<org>/<repo>``（可含 ``.git``／尾斜線）
    與 ``https://github.com/<org>/<repo>/tree/<ref>[/<path>]``。
    """
    url = (url or "").strip()
    if not url:
        return "repo URL 不可為空"
    if parse_github_repo_url(url) is None:
        return (
            "僅支援公共 GitHub HTTPS URL"
            "（https://github.com/<org>/<repo>，可含 .git；"
            "或 https://github.com/<org>/<repo>/tree/<ref>[/<path>]）："
            f"{url}"
        )
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def register_build(
    db: Session,
    *,
    tenant_id: str,
    repo_url: str,
    repo_ref: str | None = None,
    context: str | None = None,
    dockerfile: str | None = None,
    image_name: str = "app",
) -> BuildJob:
    parsed = parse_github_repo_url(repo_url)
    if parsed is None:
        raise ValueError(validate_repo_url(repo_url) or f"repo URL 格式不合法：{repo_url}")
    # ref：呼叫端明確給的優先；否則用 URL /tree/<ref>；再否则 main。
    ref = (repo_ref or "").strip() or parsed.ref or "main"
    # context／dockerfile：呼叫端明確給的優先；否則從 URL 子目錄推導：
    # - …/tree/<ref>/docker（末段為 docker）→ Dockerfile 在 <subpath>/Dockerfile，
    #   context 為 repo 根（此類 repo 慣例：build -f docker/Dockerfile .）。
    # - 其他子目錄 → 子目錄即 context，Dockerfile 預設其根目錄的 Dockerfile。
    ctx = (context or "").strip()
    df = (dockerfile or "").strip() or None
    if parsed.subpath and not ctx:
        last = parsed.subpath.rstrip("/").rsplit("/", 1)[-1]
        if last.lower() == "docker":
            ctx = "."
            df = df or f"{parsed.subpath}/Dockerfile"
        else:
            ctx = parsed.subpath
    job = BuildJob(
        tenant_id=tenant_id,
        repo_url=parsed.repo_url,
        repo_ref=ref,
        context=ctx or ".",
        dockerfile=df,
        image_name=image_name or "app",
        status=BuildStatus.QUEUED,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def dispatch_build(db: Session, job: BuildJob) -> BuildJob:
    """Hand the job to the runner (skeleton: synchronous call).

    The runner is responsible for moving the job through building ->
    pushing -> succeeded/failed and setting ``image_digest``. Without a
    runner configured, the job stays queued with an explanatory error.
    """
    if _build_runner is None:
        job.error_message = "build runner 未設定（離線環境；job 維持 queued）"
        db.commit()
        db.refresh(job)
        return job
    try:
        job.status = BuildStatus.BUILDING
        job.started_at = _now()
        db.commit()
        _build_runner(job)
        db.commit()
        db.refresh(job)
    except Exception as exc:
        job.status = BuildStatus.FAILED
        job.error_message = f"建置失敗：{exc}"
        job.finished_at = _now()
        db.commit()
        db.refresh(job)
    return job


def cancel_build(db: Session, job: BuildJob) -> BuildJob:
    if job.status != BuildStatus.QUEUED:
        raise ValueError(f"狀態 {job.status.value} 的 job 不可取消（僅 queued 可取消）")
    job.status = BuildStatus.CANCELLED
    job.finished_at = _now()
    db.commit()
    db.refresh(job)
    return job
