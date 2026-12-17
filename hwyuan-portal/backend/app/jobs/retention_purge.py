"""2.23 purge 排程器（工作包 MN）。

把 WORKPKG-IN §5.2 標記「未接」的 purge（過去僅手動／外部觸發）接上週期執行。
核心是 ``run_once(db)``：走 ``app.services.retention.purge`` 一輪，結果寫入
``purge_runs`` 與 audit_logs（actor=system），與手動 API 路徑完全同源。

三種使用方式：

1. ``python -m app.jobs.retention_purge --once``
   單輪執行後退出；供 K8s CronJob 使用
   （manifest：``hwyuan-gitops/platform/retention-purge/``）。
2. ``python -m app.jobs.retention_purge --loop [--interval N]``
   常駐 worker 回圈；每輪呼叫 run_once，任一輪失敗不中斷回圈。
3. API 行程內背景執行緒：``app.main`` lifespan 偵測到
   ``RETENTION_PURGE_ENABLED=true`` 時啟動（供 lab 單 pod SQLite 部署等
   無法共用 DB 檔案的場景；正式部署仍以 CronJob／worker 為準）。

設計重點（對齊 docs/ops/retention-policy.md §3.6 分工）：

- 只處理 ``delete_method=purge_job`` 的類別（預設僅 audit_logs）；
  Loki／S3 lifecycle／CloudWatch 等類別由基礎設施端刪除，排程器不越權。
- legal hold（平台級／類別級）造成 purge 409 時記為 skipped，**不視為失敗**；
  租戶級 hold 由 svc.purge 內部排除該租戶條目。
- 非預期例外以類別為隔離單位（status=error、rollback、繼續下一類別）；
  單輪有任何 error 時 CLI exit code 為 1，供 CronJob backoff／告警。
- 全部設定來自環境變數，不寫任何金鑰；DB 連線沿用 ``DATABASE_URL``。

環境變數：

- ``RETENTION_PURGE_ENABLED``：true/1 時 API lifespan 啟動背景執行緒（預設关）。
- ``RETENTION_PURGE_DRY_RUN``：true/1 時每輪只算不刪（預設 false＝實刪）。
- ``RETENTION_PURGE_INTERVAL_SECONDS``：worker 回圈間隔秒數（預設 86400）。
- ``RETENTION_PURGE_CATEGORIES``：逗号分隔類別清單（預設＝全部 purge_job 類別）。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import threading
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import RetentionPolicy
from app.services import retention as svc

logger = logging.getLogger("hwyuan.retention.purge")

#: 排程器寫入 audit_logs／purge_runs 的身分（models.AuditLog.actor 慣例：
#: cognito sub 或 "system"；排程器非人類操作者，固定用 system）。
SCHEDULER_OPERATOR = "system"

#: worker 回圈預設間隔（秒）：每日輪替乙次；audit_logs 保留期 365 天，
#: 每日執行已有極大餘裕。
DEFAULT_INTERVAL_SECONDS = 24 * 3600

_TRUE_VALUES = ("1", "true", "yes", "on")


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in _TRUE_VALUES


def purgeable_categories(db: Session) -> list[str]:
    """目前可由 DB purge 的類別（delete_method=purge_job；預設僅 audit_logs）。"""
    svc.ensure_default_policies(db)
    rows = (
        db.query(RetentionPolicy.category)
        .filter(RetentionPolicy.delete_method == svc.PURGEABLE_METHOD)
        .order_by(RetentionPolicy.category)
        .all()
    )
    return [row[0] for row in rows]


def run_once(
    db: Session,
    *,
    categories: list[str] | None = None,
    dry_run: bool | None = None,
    operator: str = SCHEDULER_OPERATOR,
) -> dict:
    """執行一輪 purge；回傳摘要 dict（不丟例外，逐類別隔離錯誤）。

    - ``categories``： None／空 list＝全部 purge_job 類別。
    - ``dry_run``： None＝跟随 ``RETENTION_PURGE_DRY_RUN`` 環境變數（預設 false）。
    - 摘要 ``total_deleted_rows`` 為各類別 deleted_rows 加總；dry_run 時
      該值為「預估刪除筆數」（``results[].status`` 会標記 dry_run）。
    """
    started = datetime.now(timezone.utc)
    if dry_run is None:
        dry_run = _env_flag("RETENTION_PURGE_DRY_RUN")
    cats = [c.strip() for c in (categories or []) if c and c.strip()]
    if not cats:
        cats = purgeable_categories(db)

    results: list[dict] = []
    total_deleted_rows = 0
    skipped = 0
    errors = 0
    for category in cats:
        try:
            res = svc.purge(db, category=category, dry_run=dry_run, operator=operator)
            results.append(
                {
                    "category": category,
                    "status": "dry_run" if dry_run else "purged",
                    "deleted_rows": res["deleted_rows"],
                    "cutoff": res["cutoff"],
                    "policy_retention_days": res["policy_retention_days"],
                    "purge_run_id": res["purge_run_id"],
                }
            )
            total_deleted_rows += res["deleted_rows"]
            logger.info(
                "purge %s (%s): deleted_rows=%s cutoff=%s",
                category,
                "dry-run" if dry_run else "real",
                res["deleted_rows"],
                res["cutoff"],
            )
        except svc.PurgeError as exc:
            # legal hold（409）或非 purge_job 類別（400）：跳過、不中斷、不計失敗。
            skipped += 1
            results.append(
                {
                    "category": category,
                    "status": "skipped",
                    "status_code": exc.status_code,
                    "reason": exc.detail,
                }
            )
            logger.warning("skip purge %s: %s", category, exc.detail)
        except Exception as exc:  # noqa: BLE001 — 非預期例外：隔離該類別
            db.rollback()
            errors += 1
            results.append(
                {
                    "category": category,
                    "status": "error",
                    "reason": f"{type(exc).__name__}: {exc}",
                }
            )
            logger.exception("purge %s failed", category)

    return {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": dry_run,
        "operator": operator,
        "results": results,
        "total_deleted_rows": total_deleted_rows,
        "skipped": skipped,
        "errors": errors,
    }


def run_forever(
    *,
    interval_s: float | None = None,
    dry_run: bool | None = None,
    categories: list[str] | None = None,
    stop_event: threading.Event | None = None,
    max_iterations: int | None = None,
    session_factory=None,
) -> list[dict]:
    """worker 回圈：每 ``interval_s`` 秒執行一輪 run_once，直到 stop_event 被 set。

    單輪任何例外（含 DB 连线問題）只記 log，不中斷回圈；
    ``max_iterations`` 供測試與一次性補跑使用。回傳各輪摘要 list。
    """
    if interval_s is None:
        raw = os.environ.get("RETENTION_PURGE_INTERVAL_SECONDS", "")
        interval_s = float(raw) if raw.strip() else float(DEFAULT_INTERVAL_SECONDS)
    if interval_s <= 0:
        raise ValueError("interval_s 須為正數")
    stop_event = stop_event if stop_event is not None else threading.Event()
    session_factory = session_factory or SessionLocal

    runs: list[dict] = []
    iterations = 0
    while not stop_event.is_set():
        db = session_factory()
        try:
            summary = run_once(db, categories=categories, dry_run=dry_run)
            runs.append(summary)
            logger.info(
                "retention purge summary: %s",
                json.dumps(summary, ensure_ascii=False),
            )
        except Exception:  # noqa: BLE001 — 回圈生存優先：單輪失敗不退出
            logger.exception("retention purge iteration failed")
        finally:
            db.close()
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        stop_event.wait(interval_s)
    return runs


def start_background_scheduler() -> threading.Event | None:
    """API lifespan 鉤子：``RETENTION_PURGE_ENABLED=true`` 時啟動背景執行緒。

    回傳 stop_event（lifespan 結束時 set 以停機）；未啟用時回傳 None。
    執行緒為 daemon，不阻塞行程結束。
    """
    if not _env_flag("RETENTION_PURGE_ENABLED"):
        return None
    stop_event = threading.Event()

    def _loop() -> None:
        try:
            run_forever(stop_event=stop_event)
        except Exception:  # noqa: BLE001
            logger.exception("retention purge background scheduler crashed")

    thread = threading.Thread(target=_loop, name="retention-purge", daemon=True)
    thread.start()
    logger.info(
        "retention purge background scheduler started (interval=%ss, dry_run=%s)",
        os.environ.get("RETENTION_PURGE_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS),
        _env_flag("RETENTION_PURGE_DRY_RUN"),
    )
    return stop_event


def main(argv: list[str] | None = None) -> int:
    """CLI 進入點（``python -m app.jobs.retention_purge``）。

    - ``--once``（或無模式旗標，最安全預設）：單輪後退出；有 error 時 exit 1。
    - ``--loop``／``--interval N``：常駐 worker 回圈。
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.retention_purge",
        description="2.23 保留期 purge 排程器（docs/WORKPKG-MN.md）",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--once",
        action="store_true",
        help="執行一輪後退出（CronJob 模式；亦為無旗標時的預設）",
    )
    mode.add_argument(
        "--loop",
        action="store_true",
        help="常駐回圈（worker 模式；間隔見 --interval／環境變數）",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="回圈間隔秒數（預設 RETENTION_PURGE_INTERVAL_SECONDS 或 86400）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=None,
        help="強制 dry-run（只回筆數不刪除；未給時跟随 RETENTION_PURGE_DRY_RUN）",
    )
    parser.add_argument(
        "--categories",
        default=None,
        help="逗号分隔類別清單（預設＝全部 delete_method=purge_job 類別）",
    )
    args = parser.parse_args(argv)

    dry_run = True if args.dry_run else None
    categories = None
    if args.categories:
        categories = [c.strip() for c in args.categories.split(",") if c.strip()]

    if args.loop or args.interval is not None:
        runs = run_forever(
            interval_s=args.interval, dry_run=dry_run, categories=categories
        )
        print(json.dumps({"mode": "loop", "iterations": len(runs)}, ensure_ascii=False))
        return 0

    db = SessionLocal()
    try:
        summary = run_once(db, categories=categories, dry_run=dry_run)
    finally:
        db.close()
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())