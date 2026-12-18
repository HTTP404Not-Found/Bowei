"""WORKPKG-PR2：cluster→DB 用量計量（補 ``usage_records`` 無人寫入的缺口）。

背景（USER-JOURNEY-7 P1-1）：``/usage`` 數字全零、加減 app 不變——
``GET /v1/usage/summary`` 只讀 ``usage_records``，但全 repo 沒有任何
寫入端（metering pipeline 从未落地）。本服務把計量鏈接上：

每輪 ``meter_once``：

1. ``kubectl get --raw /apis/metrics.k8s.io/v1beta1/pods``（metrics-server，
   cluster-wide）→ 每支 pod 的實際 CPU／memory usage，依 label
   ``hwyuan.uk/app-id`` 彙總到 app（**實測**）。
2. metrics 拿不到該 app（metrics-server 故障、pod 尚未建立）且 app 為
   RUNNING → 以 ``app.cpu_millicores × replicas``／``app.memory_mb × replicas``
   （request × replicas）**估算**並标记 ``estimated``。
3. 每 app 寫一筆 ``UsageRecord``：對齊視窗 ``[bucket×N, (bucket+1)×N)``
   （N＝window_seconds，預設 3600s＝每小時一筆；job 每 5 分鐘一輪，
   同視窗重跑＝upsert 当前小時桶——冪等，重啟不重複計）。數值＝
   「最新量測速率 × N」的近似（進行中的小時每輪刷新，見文件声明）。
4. 費用：``cost_cents = cpu_core_hours×RATE_CPU + memory_gb_hours×RATE_MEM``
   （展示用牌價，env 可調；見下方常數註解）。storage／network 無穩定
   量測來源，本輪記 0（文件已声明）。

設計對齊 ``app/services/node_sync.py``：

- ``runner(argv) -> str`` 可注入（測試用 fake runner，不打真集群）；
  預設 subprocess kubectl。
- 單輪失敗不丟例外：回傳 summary dict，錯誤只記 log＋進 ``errors``。
- quantity 解析重用 ``node_sync.parse_cpu_millicores``／``parse_memory_mb``
  （metrics API 的 nanocores／Ki 格式已處理）。
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.models import App, AppStatus, UsageRecord
from app.services.node_sync import (
    DEFAULT_TIMEOUT_S,
    _default_runner,
    parse_cpu_millicores,
    parse_memory_mb,
)

logger = logging.getLogger("hwyuan.usage_meter")

#: 預設計量視窗（秒）＝每筆 UsageRecord 涵蓋一小時（「每 app 每小時」）；
#: job 每 5 分鐘跑一輪、upsert 当前小時的桶（見 jobs/usage_meter.py）。
DEFAULT_WINDOW_SECONDS = 3600

#: 展示用牌價（cents，env 可調）——非正式計費依據，正式費率見
#: docs/COST-ESTIMATE-CURRENT.md 與 OPEN-QUESTIONS #23（待定）。
#: CPU $0.05/core-hr（5 cents）、memory $0.01/GB-hr（1 cent）——
#: 量級对齐 EKS on-demand 常見牌價，僅供 /usage／/billing 展示。
DEFAULT_RATE_CPU_CORE_HOUR_CENTS = 5.0
DEFAULT_RATE_MEMORY_GB_HOUR_CENTS = 1.0

#: 只有這些狀態的 app 才計量（DELETING／已刪除不计；STOPPED 無 pod 不計；
#: CREATING／ERROR／RUNNING 有 pod 就可能吃資源）。
_METERED_STATUSES = (AppStatus.CREATING, AppStatus.RUNNING, AppStatus.ERROR)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _aligned_window(
    now: datetime, window_seconds: int
) -> tuple[datetime, datetime]:
    """把 ``now`` 對齊到 window 邊界：回傳 ``(period_start, period_end)``。

    同一 window 內重跑得到相同邊界 → upsert 冪等。
    """
    bucket = int(now.timestamp()) // window_seconds
    start = datetime.fromtimestamp(bucket * window_seconds, tz=timezone.utc)
    end = datetime.fromtimestamp((bucket + 1) * window_seconds, tz=timezone.utc)
    return start, end


def collect_pod_usage(runner: Callable[..., str] | None = None) -> dict[str, dict]:
    """cluster-wide pod metrics → ``{app_id: {cpu_millicores, memory_mib}}``。

    只收有 ``hwyuan.uk/app-id`` label 的 pod（tenant app pod 慣例，見
    ``k8s_exec.py``）；system namespace 的 pod 無此 label，自然排除。
    metrics-server 不可用時抛例外（呼叫端負責降级）。
    """
    runner = runner or _default_runner
    doc = runner(
        [
            "kubectl",
            "get",
            "--raw",
            "/apis/metrics.k8s.io/v1beta1/pods",
        ],
        timeout_s=DEFAULT_TIMEOUT_S,
    )
    items = (json.loads(doc) or {}).get("items") or []
    usage: dict[str, dict] = {}
    for item in items:
        meta = item.get("metadata") or {}
        app_id = (meta.get("labels") or {}).get("hwyuan.uk/app-id")
        if not app_id:
            continue
        entry = usage.setdefault(app_id, {"cpu_millicores": 0, "memory_mib": 0})
        for container in item.get("containers") or []:
            cont_usage = container.get("usage") or {}
            entry["cpu_millicores"] += parse_cpu_millicores(cont_usage.get("cpu"))
            entry["memory_mib"] += parse_memory_mb(cont_usage.get("memory"))
    return usage


def _estimate(app: App) -> dict:
    """request × replicas 估算（metrics 缺資料時的降级；**非實測**）。"""
    return {
        "cpu_millicores": int(app.cpu_millicores or 0) * int(app.replicas or 0),
        "memory_mib": int(app.memory_mb or 0) * int(app.replicas or 0),
    }


def meter_once(
    db: Session,
    runner: Callable[..., str] | None = None,
    now: datetime | None = None,
    window_seconds: int | None = None,
) -> dict:
    """單輪計量：metrics（或估算）→ upsert ``UsageRecord``。

    ``now``／``window_seconds`` 可注入供測試；預設現在時間＋env 視窗。
    """
    now = now or datetime.now(timezone.utc)
    window = window_seconds or _env_int(
        "USAGE_METERING_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS
    )
    rate_cpu = _env_float(
        "USAGE_RATE_CPU_CORE_HOUR_CENTS", DEFAULT_RATE_CPU_CORE_HOUR_CENTS
    )
    rate_mem = _env_float(
        "USAGE_RATE_MEMORY_GB_HOUR_CENTS", DEFAULT_RATE_MEMORY_GB_HOUR_CENTS
    )
    period_start, period_end = _aligned_window(now, window)
    hours = window / 3600.0

    summary: dict = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "apps_checked": 0,
        "measured": 0,
        "estimated": 0,
        "records_created": 0,
        "records_updated": 0,
        "errors": [],
    }

    apps = (
        db.query(App)
        .filter(App.deleted_at.is_(None), App.status.in_(_METERED_STATUSES))
        .all()
    )
    summary["apps_checked"] = len(apps)

    try:
        pod_usage = collect_pod_usage(runner)
    except Exception as exc:  # noqa: BLE001 — metrics 故障降级為估算
        logger.warning("usage meter：pod metrics 取得失敗，本輪全用估算：%s", exc)
        summary["errors"].append(f"pod metrics: {str(exc)[:200]}")
        pod_usage = {}

    for app in apps:
        measured = pod_usage.get(app.id)
        if measured is not None:
            source = "measured"
            cpu_millicores = measured["cpu_millicores"]
            memory_mib = measured["memory_mib"]
        elif app.status == AppStatus.RUNNING:
            # metrics 無此 app（故障或 pod 未就绪）→ request×replicas 估算
            source = "estimated"
            est = _estimate(app)
            cpu_millicores = est["cpu_millicores"]
            memory_mib = est["memory_mib"]
        else:
            continue  # CREATING／ERROR 且無metrics：不猜，跳過

        if cpu_millicores <= 0 and memory_mib <= 0:
            continue  # 零用量不寫（避免洗資料表）

        cpu_core_hours = round(cpu_millicores / 1000.0 * hours, 6)
        memory_gb_hours = round(memory_mib / 1024.0 * hours, 6)
        cost_cents = int(round(cpu_core_hours * rate_cpu + memory_gb_hours * rate_mem))

        record = (
            db.query(UsageRecord)
            .filter(
                UsageRecord.tenant_id == app.tenant_id,
                UsageRecord.app_id == app.id,
                UsageRecord.period_start == period_start,
            )
            .one_or_none()
        )
        if record is None:
            db.add(
                UsageRecord(
                    tenant_id=app.tenant_id,
                    app_id=app.id,
                    period_start=period_start,
                    period_end=period_end,
                    cpu_core_hours=cpu_core_hours,
                    memory_gb_hours=memory_gb_hours,
                    storage_gb_hours=0.0,
                    network_gb=0.0,
                    cost_cents=cost_cents,
                )
            )
            summary["records_created"] += 1
        else:
            record.period_end = period_end
            record.cpu_core_hours = cpu_core_hours
            record.memory_gb_hours = memory_gb_hours
            record.cost_cents = cost_cents
            summary["records_updated"] += 1
        summary[source] += 1

    db.commit()
    logger.info(
        "usage meter run_once: checked=%s measured=%s estimated=%s "
        "created=%s updated=%s errors=%s",
        summary["apps_checked"], summary["measured"], summary["estimated"],
        summary["records_created"], summary["records_updated"], summary["errors"],
    )
    return summary