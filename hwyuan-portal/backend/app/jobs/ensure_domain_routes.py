"""WORKPKG-PR6：單次 CLI——收斂所有 active 自訂網域路由＋清孤兒綁定。

用途：部署後／手工修好 DNS 後，跑一次立即收斂，不必等背景任務第一輪：

    kubectl -n hwyuan-portal exec deploy/backend -- python -m app.jobs.ensure_domain_routes

孤兒清理（P1-5）亦可單獨跑（同邏輯）：

    kubectl -n hwyuan-portal exec deploy/backend -- python -m app.jobs.domain_sync --once
"""
from __future__ import annotations

import logging

from app.db import SessionLocal
from app.jobs.domain_sync import run_once


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        summary = run_once(db)
    print(
        "PR6 ensure_domain_routes: "
        f"checked={summary['checked']} routed={summary['routed']} "
        f"orphan_purged={summary['orphan_purged']} errors={summary['errors']}"
    )
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())