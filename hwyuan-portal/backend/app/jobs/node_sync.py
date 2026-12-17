"""WORKPKG-V3：cluster→DB 節點同步排程器＋CLI（補 UA10-B3 缺口）。

把 ``app.services.node_sync.sync_nodes`` 接上週期執行，讓 ``nodes`` 表
持續有真集群資料（``GET /v1/admin/nodes`` 不再回空清單）。核心是
``run_once(db)``：一輪 kubectl get nodes／top nodes／get pods → upsert。

三種使用方式（對齊 ``app/jobs/retention_purge.py``）：

1. ``python -m app.jobs.node_sync --once``
   單輪執行後退出；供 K8s CronJob 或部署後手動触发。
2. ``python -m app.jobs.node_sync --loop [--interval N]``
   常駐 worker 回圈；每輪呼叫 run_once，任一輪失敗不中斷回圈。
3. API 行程內背景執行緒：``app.main`` lifespan 偵測到
   ``NODE_SYNC_ENABLED=true`` 時啟動（lab 單 pod SQLite 部署用；
   正式部署可改用 CronJob／獨立 worker）。

環境變數：

- ``NODE_SYNC_ENABLED``：true/1 時 API lifespan 啟動背景執行緒（預設关）。
- ``NODE_SYNC_INTERVAL_SECONDS``：worker 回圈間隔秒數（預設 60）。

手動触发端點：``POST /v1/admin/nodes:sync``（require_operator，寫 audit）。
"""
from __future__ import annotations

import argparse
import logging
import os
import threading

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.services.node_sync import sync_nodes

logger = logging.getLogger("hwyuan.node_sync.job")

#: 排程器写 audit_logs 的身分慣例（同 retention_purge.SCHEDULER_OPERATOR）。
SCHEDULER_OPERATOR = "system"

#: worker 回圈預設間隔（秒）：节点狀態变化快，每分鐘一輪足够。
DEFAULT_INTERVAL_SECONDS = 60

_TRUE_VALUES = ("1", "true", "yes", "on")


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


def run_once(db: Session | None = None, runner=None) -> dict:
    """單輪同步。``db`` 省略時自建 SessionLocal（呼叫端无需 close）。"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        summary = sync_nodes(db, runner=runner)
        logger.info("node sync run_once：%s", summary)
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

    ``max_iterations`` 供測試限制輪數。"""
    stop_event = stop_event or threading.Event()
    interval = float(
        interval_s
        if interval_s is not None
        else os.environ.get("NODE_SYNC_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS)
    )
    runs: list[dict] = []
    iterations = 0
    while not stop_event.is_set():
        try:
            runs.append(run_once(runner=runner))
        except Exception:  # noqa: BLE001
            logger.exception("node sync 本輪失敗，繼續下一輪")
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        stop_event.wait(interval)
    return runs


def start_background_scheduler() -> threading.Event | None:
    """API lifespan 鉤子：``NODE_SYNC_ENABLED=true`` 時啟動背景執行緒。

    回傳 stop_event（lifespan 結束時 set 以停機）；未啟用時回傳 None。
    執行緒為 daemon，不阻塞行程結束。
    """
    if not _env_flag("NODE_SYNC_ENABLED"):
        return None
    stop_event = threading.Event()

    def _loop() -> None:
        try:
            run_forever(stop_event=stop_event)
        except Exception:  # noqa: BLE001
            logger.exception("node sync background scheduler crashed")

    thread = threading.Thread(target=_loop, name="node-sync", daemon=True)
    thread.start()
    logger.info(
        "node sync background scheduler started (interval=%ss)",
        os.environ.get("NODE_SYNC_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS),
    )
    return stop_event


def main(argv: list[str] | None = None) -> int:
    """CLI 進入點（``python -m app.jobs.node_sync``）。

    - ``--once``（或無模式旗標，最安全預設）：單輪後退出；get nodes 失败
      （errors 含且 node_count=0 且无任何写入）時 exit 1，供 CronJob 告警。
    - ``--loop``／``--interval N``：常駐 worker 回圈。
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.node_sync",
        description="WORKPKG-V3：cluster→DB 節點同步排程器",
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
        help="回圈間隔秒數（預設 NODE_SYNC_INTERVAL_SECONDS 或 60）",
    )
    args = parser.parse_args(argv)

    if args.loop:
        run_forever(interval_s=args.interval)
        return 0

    summary = run_once()
    # get nodes 失敗（本輪完全没同步到）時 exit 1；best-effort 降级
    # （top／pods 失敗）不影響 exit code。
    failed = any(e.startswith("get nodes") for e in summary["errors"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())