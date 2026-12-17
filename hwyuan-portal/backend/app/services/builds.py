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
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.models import BuildJob, BuildStatus

# Public GitHub HTTPS URLs only (task scope: 公共 GitHub).
_GITHUB_RE = re.compile(
    r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?(\.git)?$"
)

_build_runner: Callable[[BuildJob], None] | None = None


def set_build_runner(runner: Callable[[BuildJob], None] | None) -> None:
    global _build_runner
    _build_runner = runner


def validate_repo_url(url: str) -> str | None:
    """Return an error message, or None when the URL is acceptable."""
    url = (url or "").strip()
    if not url:
        return "repo URL 不可為空"
    if not _GITHUB_RE.match(url):
        return f"僅支援公共 GitHub HTTPS URL（https://github.com/<org>/<repo>）：{url}"
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def register_build(
    db: Session,
    *,
    tenant_id: str,
    repo_url: str,
    repo_ref: str = "main",
    context: str = ".",
    dockerfile: str | None = None,
    image_name: str = "app",
) -> BuildJob:
    err = validate_repo_url(repo_url)
    if err:
        raise ValueError(err)
    job = BuildJob(
        tenant_id=tenant_id,
        repo_url=repo_url.strip(),
        repo_ref=repo_ref or "main",
        context=context or ".",
        dockerfile=dockerfile,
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
