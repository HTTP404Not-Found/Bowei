"""pod-cleanup 排程器（WORKPKG-PN1）：定期清理殭屍／舊 Pod／失敗 Job。

供 K8s CronJob 使用（manifest：``hwyuan-gitops/platform/pod-cleanup/``），
用法对齊 ``app.jobs.retention_purge``：

1. ``python -m app.jobs.pod_cleanup --once``
   單輪執行後退出；供 K8s CronJob 使用。
2. ``python -m app.jobs.pod_cleanup --loop [--interval N]``
   常駐 worker 回圈；單輪失敗不中斷回圈。

清理邏輯與 admin API（POST /v1/admin/cleanup）完全同源：同一
``app.services.pod_cleanup.run_cleanup``、同一組候選規則（只有四條、
不擴大：舊 Failed／Succeeded Pod、孤兒 Pod、卡 Terminating Pod、失敗 Job）。

環境變數：

- ``POD_CLEANUP_DRY_RUN``：true/1 時只算不刪（預設 false＝實刪；
  觀察期可先改 true）。
- ``POD_CLEANUP_INTERVAL_SECONDS``：worker 回圈間隔秒數（預設 1800）。
- ``POD_CLEANUP_SYSTEM_NAMESPACES``：逗号分隔加值系統 ns 白名單。

本 job 不連 DB、不寫 audit_logs（CronJob 路徑的刪除證據在 K8s events
與本 job log；admin 手動按鈕路徑才寫 AuditLog admin.cleanup）。單輪
初始 list 失敗時 CLI exit code 為 1（供 CronJob backoff／告警）；個別
刪除失敗只記 log 與摘要、不 exit 1（避免無意義重試）。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import threading

from app.services.cluster_executor import ClusterCommandError
from app.services.pod_cleanup import run_cleanup

logger = logging.getLogger("hwyuan.pod_cleanup.job")

_TRUE_VALUES = ("1", "true", "yes", "on")

#: worker 回圈預設間隔（秒）：每 30 分鐘一輪（與 CronJob schedule 同頻）。
DEFAULT_INTERVAL_SECONDS = 1800


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in _TRUE_VALUES


def _summary(result: dict) -> dict:
    return {
        "dry_run": result["dry_run"],
        "candidate_count": len(result["candidates"]),
        "deleted": sum(1 for d in result["deleted"] if d["status"] == "deleted"),
        "delete_failed": sum(1 for d in result["deleted"] if d["status"] == "failed"),
        "errors": result["errors"],
    }


def run_once(*, dry_run: bool | None = None) -> dict:
    """執行一輪清理；``dry_run=None`` 時跟随 ``POD_CLEANUP_DRY_RUN``。"""
    if dry_run is None:
        dry_run = _env_flag("POD_CLEANUP_DRY_RUN")
    return run_cleanup(dry_run=dry_run)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    parser = argparse.ArgumentParser(
        prog="pod-cleanup", description="殭屍／舊 Pod 清理（WORKPKG-PN1）"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="單輪執行後退出（CronJob 模式）")
    mode.add_argument("--loop", action="store_true", help="常駐回圈")
    parser.add_argument(
        "--interval", type=int, default=None, help="回圈間隔秒數（預設 POD_CLEANUP_INTERVAL_SECONDS 或 1800）"
    )
    parser.add_argument("--dry-run", action="store_true", default=None, help="只算不刪")
    args = parser.parse_args(argv)

    if args.loop:
        raw = os.environ.get("POD_CLEANUP_INTERVAL_SECONDS", "")
        interval = float(args.interval or (raw if raw.strip() else DEFAULT_INTERVAL_SECONDS))
        if interval <= 0:
            parser.error("interval 須為正數")
        stop_event = threading.Event()
        while not stop_event.is_set():
            try:
                summary = _summary(run_once(dry_run=args.dry_run))
                logger.info("pod cleanup summary: %s", json.dumps(summary, ensure_ascii=False))
            except Exception:  # noqa: BLE001 — 回圈生存優先：單輪失敗不退出
                logger.exception("pod cleanup iteration failed")
            stop_event.wait(interval)
        return 0

    # --once（或預設）：單輪執行
    try:
        result = run_once(dry_run=args.dry_run)
    except (ClusterCommandError, ValueError, json.JSONDecodeError) as exc:
        logger.error("pod cleanup failed: %s", exc)
        return 1
    summary = _summary(result)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())