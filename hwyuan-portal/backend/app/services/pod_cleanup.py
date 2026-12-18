"""WORKPKG-PN1：殭屍／舊 Pod 清理服務（admin 手動按鈕＋CronJob 共用）。

候選規則（只有這四條，不擴大——WORKPKG-PN1 使用者規格）：

1. phase Failed／Succeeded 且 age > 1h 的 Pod（排除系統 ns 白名單）。
2. 孤兒 Pod：ownerReferences 指向不存在的 owner。
3. Terminating 卡超過 10 分鐘的 Pod（deletionTimestamp 早於 600s 前；
   刪除時加 ``--force --grace-period=0``）。
4. 失敗的 Job（``status.failed > 0``）且 age > 1h。

設計（对齐 ``app.services.node_sync`` 的可注入 runner 模式）：

- ``runner(argv) -> str`` 可注入（測試用 fake runner，不打真集群）；
  預設為 subprocess kubectl（错误慣例同 ``cluster_executor``）。
- 孤兒檢查保守：只有 kubectl 明確回 NotFound 才視 owner 不存在；
  Forbidden／逾時等 → 跳過該檢查並記在 ``errors``——絕不誤刪 owner
  實際存在的 Pod（backend SA 可能沒有 owner 資源的 get 權限，見
  WORKPKG-BZ5 的 RBAC 收窄）。
- 本服務不碰 DB；audit 由 router 寫（action=admin.cleanup）。CronJob
  路徑（``app.jobs.pod_cleanup``）不寫 audit。

環境變數：

- ``POD_CLEANUP_SYSTEM_NAMESPACES``：逗号分隔的加值系統 ns 白名單
  （與預設 kube-system／kube-node-lease／kube-public 合併）。
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import datetime, timezone
from typing import Callable

from app.services.cluster_executor import ClusterCommandError

logger = logging.getLogger("hwyuan.pod_cleanup")

#: 規則 1／4：Failed／Succeeded Pod 與失敗 Job 的 age 門檻（秒）。
OLD_OBJECT_MAX_AGE_S = 3600
#: 規則 3：卡 Terminating 的門檻（秒）。
TERMINATING_STUCK_S = 600
#: 預設系統 ns 白名單（可用環境變數加值）。
DEFAULT_SYSTEM_NAMESPACES = frozenset({"kube-system", "kube-node-lease", "kube-public"})
#: 孤兒檢查上限（避免超大集群時 kubectl 呼叫無上限）。
MAX_OWNER_CHECKS = 200

#: ownerReferences.kind → kubectl 資源複數（未知 kind 跳過、不猜）。
OWNER_PLURALS = {
    "ReplicaSet": "replicasets",
    "Job": "jobs",
    "StatefulSet": "statefulsets",
    "DaemonSet": "daemonsets",
    "ReplicationController": "replicationcontrollers",
}


def _default_runner(argv: list[str], timeout_s: int = 60) -> str:
    """預設執行器：subprocess.run（argv list，不经 shell；错误慣例同
    ``cluster_executor._subprocess_runner``）。"""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s)
    except FileNotFoundError as exc:
        raise ClusterCommandError(f"kubectl 不存在：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ClusterCommandError(f"kubectl 逾時（{timeout_s}s）：{' '.join(argv)}") from exc
    if proc.returncode != 0:
        raise ClusterCommandError(
            f"kubectl 結束碼 {proc.returncode}：{(proc.stderr or '').strip()[:500]}"
        )
    return proc.stdout or ""


def system_namespaces() -> frozenset[str]:
    """系統 ns 白名單：預設三件套＋``POD_CLEANUP_SYSTEM_NAMESPACES`` 加值。"""
    extra = os.environ.get("POD_CLEANUP_SYSTEM_NAMESPACES", "")
    names = {n.strip() for n in extra.split(",") if n.strip()}
    return DEFAULT_SYSTEM_NAMESPACES | names


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def _age_seconds(created: str | None, now: datetime) -> int | None:
    ts = _parse_ts(created)
    if ts is None:
        return None
    return max(0, int((now - ts).total_seconds()))


def list_cleanup_candidates(
    runner: Callable[..., str],
    *,
    now: datetime | None = None,
    include_failed_jobs: bool = True,
) -> tuple[list[dict], list[str]]:
    """掃描集群 → （候選清單，errors）。

    - 候選 shape：``{ns, name, kind, reason, age}``（age 為秒；reason ∈
      failed_pod／succeeded_pod／orphan_pod／stuck_terminating／failed_job）。
    - 第一次 ``kubectl get pods -A`` 失敗會直接抛 ``ClusterCommandError``
      （呼叫端轉 502）；jobs 清單等可選項失敗只記 errors、不中斷。
    """
    now = now or datetime.now(timezone.utc)
    errors: list[str] = []
    sys_ns = system_namespaces()

    pods_doc = json.loads(runner(["kubectl", "get", "pods", "-A", "-o", "json"]))
    items = pods_doc.get("items") or []

    candidates: list[dict] = []
    # 規則 2 待查清單：(plural, ns, name) → 該 Pod 的資訊
    pending_orphans: list[tuple[str, str, str, int | None, list[tuple[str, str]]]] = []
    for item in items:
        meta = item.get("metadata") or {}
        ns = meta.get("namespace") or "default"
        name = meta.get("name") or "?"
        if ns in sys_ns:
            continue
        created = meta.get("creationTimestamp")
        age = _age_seconds(created, now)

        deletion_ts = _parse_ts(meta.get("deletionTimestamp"))
        if deletion_ts is not None:
            # 規則 3：卡 Terminating（age 以 deletionTimestamp 起算）
            stuck_s = max(0, int((now - deletion_ts).total_seconds()))
            if stuck_s > TERMINATING_STUCK_S:
                candidates.append(
                    {
                        "ns": ns,
                        "name": name,
                        "kind": "pod",
                        "reason": "stuck_terminating",
                        "age": age if age is not None else stuck_s,
                    }
                )
            continue

        phase = (item.get("status") or {}).get("phase") or ""
        if phase in ("Failed", "Succeeded") and age is not None and age > OLD_OBJECT_MAX_AGE_S:
            candidates.append(
                {
                    "ns": ns,
                    "name": name,
                    "kind": "pod",
                    "reason": "failed_pod" if phase == "Failed" else "succeeded_pod",
                    "age": age,
                }
            )
            continue

        # 規則 2 候選：收集 ownerReferences 稍後統一檢查
        owner_refs = meta.get("ownerReferences") or []
        if owner_refs:
            owners: list[tuple[str, str]] = []
            for owner in owner_refs:
                plural = OWNER_PLURALS.get(owner.get("kind") or "")
                if plural and owner.get("name"):
                    owners.append((plural, owner["name"]))
            if owners:
                pending_orphans.append((ns, name, age, owners[0][0], owners))
                # 保留 (plural, ns, name) 去重按下方重建
                pending_orphans[-1] = (ns, name, age, owners[0][0], owners)  # noqa: F841

    # 規則 2：孤兒檢查（保守；只有明確 NotFound 才算 owner 缺失）
    missing: set[tuple[str, str, str]] = set()
    checked = 0
    seen_keys: set[tuple[str, str, str]] = set()
    for ns, _name, _age, _plural, owners in pending_orphans:
        for plural, oname in owners:
            key = (plural, ns, oname)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            if checked >= MAX_OWNER_CHECKS:
                errors.append(
                    f"孤兒檢查截斷：{len(seen_keys) - MAX_OWNER_CHECKS} 個 owner 未檢查"
                )
                break
            checked += 1
            try:
                runner(["kubectl", "get", plural, oname, "-n", ns, "-o", "name"])
            except ClusterCommandError as exc:
                msg = str(exc).lower()
                if "not found" in msg:
                    missing.add(key)
                else:
                    # Forbidden／逾時等：無法確認 → 保守跳過（不記為孤兒）
                    errors.append(f"孤兒檢查跳過（{plural} {ns}/{oname}）：{exc}")
        if checked >= MAX_OWNER_CHECKS:
            break
    for ns, name, age, _plural, owners in pending_orphans:
        if any((plural, ns, oname) in missing for plural, oname in owners):
            candidates.append(
                {"ns": ns, "name": name, "kind": "pod", "reason": "orphan_pod", "age": age or 0}
            )

    # 規則 4（可選，預設开）：失敗 Job
    if include_failed_jobs:
        try:
            jobs_doc = json.loads(runner(["kubectl", "get", "jobs", "-A", "-o", "json"]))
            for item in jobs_doc.get("items") or []:
                meta = item.get("metadata") or {}
                ns = meta.get("namespace") or "default"
                if ns in sys_ns:
                    continue
                failed = (item.get("status") or {}).get("failed") or 0
                age = _age_seconds(meta.get("creationTimestamp"), now)
                if failed > 0 and age is not None and age > OLD_OBJECT_MAX_AGE_S:
                    candidates.append(
                        {
                            "ns": ns,
                            "name": meta.get("name") or "?",
                            "kind": "job",
                            "reason": "failed_job",
                            "age": age,
                        }
                    )
        except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
            errors.append(f"get jobs: {exc}")

    candidates.sort(key=lambda c: (c["ns"], c["name"], c["reason"]))
    return candidates, errors


def _delete_candidate(runner: Callable[..., str], cand: dict) -> dict:
    """刪除單一候選；個別失敗不中斷（記 status=failed＋error）。"""
    ns, name = cand["ns"], cand["name"]
    reason, kind = cand["reason"], cand.get("kind", "pod")
    entry = {"ns": ns, "name": name, "reason": reason, "kind": kind, "status": "deleted", "error": None}
    if kind == "job":
        argv = ["kubectl", "delete", "job", name, "-n", ns, "--wait=false"]
    elif reason == "stuck_terminating":
        argv = ["kubectl", "delete", "pod", name, "-n", ns, "--force", "--grace-period=0", "--wait=false"]
    else:
        argv = ["kubectl", "delete", "pod", name, "-n", ns, "--wait=false"]
    try:
        runner(argv)
        logger.info("cleanup deleted %s/%s (%s)", ns, name, reason)
    except ClusterCommandError as exc:
        entry["status"] = "failed"
        entry["error"] = str(exc)[:300]
        logger.warning("cleanup delete failed %s/%s: %s", ns, name, exc)
    return entry


def run_cleanup(
    *,
    dry_run: bool = True,
    runner: Callable[..., str] | None = None,
    now: datetime | None = None,
    include_failed_jobs: bool = True,
) -> dict:
    """執行一輪清理；回傳 ``{dry_run, candidates, deleted, errors}``。

    - ``dry_run=True``：只列候選（``deleted`` 為空 list）。
    - ``dry_run=False``：逐項實際刪除；個別失敗不中斷，記在
      ``deleted[].status=failed``＋``error``。
    """
    runner = runner or _default_runner
    candidates, errors = list_cleanup_candidates(
        runner, now=now, include_failed_jobs=include_failed_jobs
    )
    deleted: list[dict] = []
    if not dry_run:
        for cand in candidates:
            deleted.append(_delete_candidate(runner, cand))
    return {"dry_run": dry_run, "candidates": candidates, "deleted": deleted, "errors": errors}