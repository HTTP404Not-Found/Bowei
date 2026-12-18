"""WORKPKG-PR2：用量計量排程器＋CLI（補 ``usage_records`` 无人写入缺口）。

把 ``app.services.usage_meter.meter_once`` 接上週期執行，讓
``GET /v1/usage/summary``（及 /billing 用量、costguard 月用量）有真資料——
USER-JOURNEY-7 P1-1：/usage 全零、加減 app 不變。

三種使用方式（對齊 ``app/jobs/node_sync.py``）：

1. ``python -m app.jobs.usage_meter --once``
   單輪執行後退出；供 K8s CronJob 或部署後手動触发。
2. ``python -m app.jobs.usage_meter --loop [--interval N]``
   常駐 worker 回圈；每輪呼叫 run_once，任一輪失敗不中斷回圈。
3. API 行程內背景執行緒：``app.main`` lifespan 偵測到
   ``USAGE_METERING_ENABLED=true`` 時啟動（lab 單 pod SQLite 部署用）。

環境變數：

- ``USAGE_METERING_ENABLED``：true/1 時 API lifespan 啟動背景執行緒（預設关）。
- ``USAGE_METERING_INTERVAL_SECONDS``：worker 回圈間隔秒數（預設 300）。
- ``USAGE_METERING_WINDOW_SECONDS``：每筆 UsageRecord 的視窗長度（預設 3600
  ＝每小時一筆；每輪 upsert 当前小時桶，同視窗冪等）。
- ``USAGE_RATE_CPU_CORE_HOUR_CENTS``／``USAGE_RATE_MEMORY_GB_HOUR_CENTS``：
  展示用牌價（見 services/usage_meter.py）。
"""
from __future__ import annotations

import argparse
import logging
import os
import threading

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.services.usage_meter import meter_once

logger = logging.getLogger("hwyuan.usage_meter.job")

#: worker 回圈預設間隔（秒）：5 分鐘一輪，upsert 当前小時的 UsageRecord 桶。
DEFAULT_INTERVAL_SECONDS = 300

_TRUE_VALUES = ("1", "true", "yes", "on")


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


def run_once(db: Session | None = None, runner=None) -> dict:
    """單輪計量。``db`` 省略時自建 SessionLocal（呼叫端无需 close）。"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        summary = meter_once(db, runner=runner)
        logger.info("usage meter run_once：%s", summary)
        return summary
    finally:
        if own_session:
            db.close()


def run_forever(
    *,
    interval_s: float | None = None,
    stop_event: threading.Event | None = None,
    max_iterations: int | None = None,
    runner=None,
) -> list[dict]:
    """常駐回圈：每輪 run_once，任一輪失敗（例外）不中斷；回傳各輪 summary。

    ``max_iterations`` 供測試限制輪數。
    """
    stop_event = stop_event or threading.Event()
    interval = float(
        interval_s
        if interval_s is not None
        else os.environ.get(
            "USAGE_METERING_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS
        )
    )
    runs: list[dict] = []
    iterations = 0
    while not stop_event.is_set():
        try:
            runs.append(run_once(runner=runner))
        except Exception:  # noqa: BLE001
            logger.exception("usage meter 本輪失敗，繼續下一輪")
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        stop_event.wait(interval)
    return runs


def start_background_scheduler() -> threading.Event | None:
    """API lifespan 鉤子：``USAGE_METERING_ENABLED=true`` 時啟動背景執行緒。

    回傳 stop_event（lifespan 結束時 set 以停機）；未啟用時回傳 None。
    執行緒為 daemon，不阻塞行程結束。
    """
    if not _env_flag("USAGE_METERING_ENABLED"):
        return None
    stop_event = threading.Event()

    def _loop() -> None:
        try:
            run_forever(stop_event=stop_event)
        except Exception:  # noqa: BLE001
            logger.exception("usage meter background scheduler crashed")

    thread = threading.Thread(target=_loop, name="usage-meter", daemon=True)
    thread.start()
    logger.info(
        "usage meter background scheduler started (interval=%ss)",
        os.environ.get("USAGE_METERING_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS),
    )
    return stop_event


def main(argv: list[str] | None = None) -> int:
    """CLI 進入點（``python -m app.jobs.usage_meter``）。

    - ``--once``（或無模式旗標，最安全預設）：單輪後退出；pod metrics 与
      估算都失败（完全没写任何 record）時 exit 1，供 CronJob 告警。
    - ``--loop``／``--interval N``：常駐 worker 回圈。
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.usage_meter",
        description="WORKPKG-PR2：用量計量排程器（metrics→usage_records）",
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
        help="回圈間隔秒數（預設 USAGE_METERING_INTERVAL_SECONDS 或 300）",
    )
    args = parser.parse_args(argv)

    if args.loop:
        run_forever(interval_s=args.interval)
        return 0

    summary = run_once()
    # 完全没寫入（且有 error）時 exit 1；正常零用量（無 app）不告警。
    failed = bool(summary["errors"]) and summary["records_created"] + summary[
        "records_updated"
    ] == 0
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())