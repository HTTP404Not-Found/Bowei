"""2.23 purge 排程器測試（工作包 MN）。

對應 WORKPKG-IN §5.2「purge 排程器未接」：验证 app/jobs/retention_purge.py
之 run_once／run_forever／CLI／lifespan 背景執行緒，以及
hwyuan-gitops/platform/retention-purge/ CronJob manifest 之結構與金鑰安全。
"""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from app.jobs import retention_purge as rp
from app.models import AuditLog, PurgeRun
from app.services.retention import (
    add_legal_hold,
    ensure_default_policies,
    upsert_policy,
)

GITOPS_ROOT = Path(__file__).resolve().parents[3] / "hwyuan-gitops"
PURGE_MANIFEST_DIR = GITOPS_ROOT / "platform" / "retention-purge"


def _old_log(db_session, tenant_id=None, days=400, action="old.action"):
    log = AuditLog(
        tenant_id=tenant_id,
        actor="system",
        action=action,
        created_at=datetime.now(timezone.utc) - timedelta(days=days),
    )
    db_session.add(log)
    db_session.commit()
    return log


def _fresh_log(db_session, tenant_id=None, action="fresh.action"):
    log = AuditLog(tenant_id=tenant_id, actor="system", action=action)
    db_session.add(log)
    db_session.commit()
    return log


def _actions(db_session) -> set[str]:
    return {log.action for log in db_session.query(AuditLog).all()}


# ---------- purgeable_categories ----------
def test_purgeable_categories_default_is_audit_logs_only(db_session):
    assert rp.purgeable_categories(db_session) == ["audit_logs"]


def test_purgeable_categories_includes_extra_purge_job(db_session):
    ensure_default_policies(db_session)
    upsert_policy(
        db_session,
        category="custom_logs",
        operator="op",
        retention_days=30,
        delete_method="purge_job",
    )
    assert rp.purgeable_categories(db_session) == ["audit_logs", "custom_logs"]


# ---------- run_once：實刪 ----------
def test_run_once_real_deletes_expired_keeps_recent(db_session):
    ensure_default_policies(db_session)
    _old_log(db_session, days=400, action="old.a")
    _old_log(db_session, days=366, action="old.b")
    _fresh_log(db_session, action="fresh.a")

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["errors"] == 0
    assert summary["skipped"] == 0
    assert summary["dry_run"] is False
    assert summary["operator"] == rp.SCHEDULER_OPERATOR
    assert summary["total_deleted_rows"] == 2
    result = summary["results"][0]
    assert result["category"] == "audit_logs"
    assert result["status"] == "purged"
    assert result["policy_retention_days"] == 365

    actions = _actions(db_session)
    assert "old.a" not in actions
    assert "old.b" not in actions
    assert "fresh.a" in actions

    # purge_runs 憑證＋稽核紀錄（與手動 API 路徑同源）
    run = db_session.query(PurgeRun).filter(PurgeRun.category == "audit_logs").one()
    assert run.dry_run is False
    assert run.deleted_rows == 2
    purge_audits = (
        db_session.query(AuditLog).filter(AuditLog.action == "retention.purge").all()
    )
    assert len(purge_audits) == 1
    assert purge_audits[0].actor == rp.SCHEDULER_OPERATOR


def test_run_once_dry_run_counts_without_deleting(db_session):
    ensure_default_policies(db_session)
    _old_log(db_session)

    summary = rp.run_once(db_session, dry_run=True)

    assert summary["dry_run"] is True
    assert summary["results"][0]["status"] == "dry_run"
    assert summary["total_deleted_rows"] == 1  # 預估筆數
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1
    run = db_session.query(PurgeRun).one()
    assert run.dry_run is True


def test_run_once_nothing_expired_still_records_run(db_session):
    ensure_default_policies(db_session)
    _fresh_log(db_session)

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["total_deleted_rows"] == 0
    assert summary["errors"] == 0
    assert db_session.query(PurgeRun).count() == 1


# ---------- run_once：legal hold ----------
def test_run_once_platform_hold_skipped_not_failure(db_session):
    ensure_default_policies(db_session)
    _old_log(db_session)
    add_legal_hold(
        db_session, case_number="CASE-MN-1", operator="op", scope_type="platform"
    )

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["errors"] == 0
    assert summary["skipped"] == 1
    result = summary["results"][0]
    assert result["status"] == "skipped"
    assert result["status_code"] == 409
    assert "CASE-MN-1" in result["reason"]
    # 條目未被刪除
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1


def test_run_once_category_hold_skipped(db_session):
    ensure_default_policies(db_session)
    upsert_policy(
        db_session,
        category="audit_logs",
        operator="op",
        legal_hold=True,
        hold_case="CASE-MN-2",
    )
    _old_log(db_session)

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["skipped"] == 1
    assert summary["errors"] == 0
    assert summary["results"][0]["status_code"] == 409
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1


def test_run_once_tenant_hold_excludes_only_held_tenant(db_session, tenant):
    from app.services.tenants import create_tenant

    other = create_tenant(db_session, "bobmn", cognito_sub="test-sub-bobmn")
    ensure_default_policies(db_session)
    _old_log(db_session, tenant_id=tenant.id, action="alice.old")
    _old_log(db_session, tenant_id=other.id, action="bob.old")
    _old_log(db_session, tenant_id=None, action="platform.old")
    add_legal_hold(
        db_session,
        case_number="CASE-MN-3",
        operator="op",
        scope_type="tenant",
        tenant_id=tenant.id,
    )

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["errors"] == 0
    assert summary["total_deleted_rows"] == 2  # bob＋平台條目；alice 被 hold 排除
    actions = _actions(db_session)
    assert "alice.old" in actions
    assert "bob.old" not in actions
    assert "platform.old" not in actions


# ---------- run_once：錯誤隔離 ----------
def test_run_once_isolates_unexpected_errors(db_session, monkeypatch):
    ensure_default_policies(db_session)
    upsert_policy(
        db_session,
        category="custom_logs",
        operator="op",
        retention_days=30,
        delete_method="purge_job",
    )
    real_purge = rp.svc.purge

    def flaky(db, *, category, dry_run=True, operator="system"):
        if category == "custom_logs":
            raise RuntimeError("boom")
        return real_purge(db, category=category, dry_run=dry_run, operator=operator)

    monkeypatch.setattr(rp.svc, "purge", flaky)
    _old_log(db_session)

    summary = rp.run_once(db_session, dry_run=False)

    assert summary["errors"] == 1
    by_cat = {r["category"]: r for r in summary["results"]}
    assert by_cat["audit_logs"]["status"] == "purged"  # 另一類別仍正常執行
    assert by_cat["custom_logs"]["status"] == "error"
    assert "boom" in by_cat["custom_logs"]["reason"]


def test_run_once_explicit_categories_only(db_session):
    ensure_default_policies(db_session)
    upsert_policy(
        db_session,
        category="custom_logs",
        operator="op",
        retention_days=30,
        delete_method="purge_job",
    )
    _old_log(db_session)

    summary = rp.run_once(db_session, categories=["custom_logs"], dry_run=False)

    assert [r["category"] for r in summary["results"]] == ["custom_logs"]


def test_run_once_env_dry_run_default(monkeypatch, db_session):
    ensure_default_policies(db_session)
    _old_log(db_session)
    monkeypatch.delenv("RETENTION_PURGE_DRY_RUN", raising=False)

    summary = rp.run_once(db_session)  # dry_run=None → 環境變數預設 false

    assert summary["dry_run"] is False
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 0


def test_run_once_env_dry_run_true(monkeypatch, db_session):
    ensure_default_policies(db_session)
    _old_log(db_session)
    monkeypatch.setenv("RETENTION_PURGE_DRY_RUN", "true")

    summary = rp.run_once(db_session)

    assert summary["dry_run"] is True
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1


# ---------- run_forever（worker 回圈） ----------
def _fake_summary():
    return {
        "started_at": "",
        "finished_at": "",
        "dry_run": True,
        "operator": rp.SCHEDULER_OPERATOR,
        "results": [],
        "total_deleted_rows": 0,
        "skipped": 0,
        "errors": 0,
    }


def test_run_forever_stops_at_max_iterations(db_session, monkeypatch):
    calls = []

    def fake_run_once(db, *, categories=None, dry_run=None, operator=rp.SCHEDULER_OPERATOR):
        calls.append(categories)
        return _fake_summary()

    monkeypatch.setattr(rp, "run_once", fake_run_once)
    runs = rp.run_forever(
        session_factory=lambda: db_session, interval_s=0.01, max_iterations=3
    )
    assert len(runs) == 3
    assert len(calls) == 3


def test_run_forever_stop_event_ends_loop_immediately(db_session, monkeypatch):
    stop = threading.Event()

    def fake_run_once(db, *, categories=None, dry_run=None, operator=rp.SCHEDULER_OPERATOR):
        stop.set()  # 第一輪後要求停機
        return _fake_summary()

    monkeypatch.setattr(rp, "run_once", fake_run_once)
    runs = rp.run_forever(
        session_factory=lambda: db_session, interval_s=3600, stop_event=stop
    )
    assert len(runs) == 1  # 未實際等待 3600 秒


def test_run_forever_iteration_failure_does_not_kill_loop(db_session, monkeypatch):
    state = {"n": 0}

    def flaky_run_once(db, *, categories=None, dry_run=None, operator=rp.SCHEDULER_OPERATOR):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("db down")
        return _fake_summary()

    monkeypatch.setattr(rp, "run_once", flaky_run_once)
    runs = rp.run_forever(
        session_factory=lambda: db_session, interval_s=0.01, max_iterations=2
    )
    assert state["n"] == 2  # 第一輪例外後第二輪仍執行
    assert len(runs) == 1  # 失敗輪不計入摘要


def test_run_forever_rejects_nonpositive_interval(db_session):
    with pytest.raises(ValueError):
        rp.run_forever(session_factory=lambda: db_session, interval_s=0)


# ---------- CLI ----------
def test_cli_once_success_exit_zero(monkeypatch, db_session, capsys):
    ensure_default_policies(db_session)
    _old_log(db_session)
    monkeypatch.setattr(rp, "SessionLocal", lambda: db_session)
    monkeypatch.setenv("RETENTION_PURGE_DRY_RUN", "true")

    code = rp.main(["--once"])

    assert code == 0
    payload = json_loads_last_line(capsys)
    assert payload["dry_run"] is True
    assert payload["total_deleted_rows"] == 1
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1


def test_cli_once_error_exit_one(monkeypatch, db_session):
    ensure_default_policies(db_session)
    monkeypatch.setattr(rp, "SessionLocal", lambda: db_session)

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(rp.svc, "purge", boom)

    assert rp.main(["--once"]) == 1


def test_cli_once_categories_filter(monkeypatch, db_session, capsys):
    ensure_default_policies(db_session)
    upsert_policy(
        db_session,
        category="custom_logs",
        operator="op",
        retention_days=30,
        delete_method="purge_job",
    )
    monkeypatch.setattr(rp, "SessionLocal", lambda: db_session)
    monkeypatch.setenv("RETENTION_PURGE_DRY_RUN", "true")

    code = rp.main(["--once", "--categories", "custom_logs"])

    assert code == 0
    payload = json_loads_last_line(capsys)
    assert [r["category"] for r in payload["results"]] == ["custom_logs"]


def test_cli_default_mode_is_once(monkeypatch, db_session, capsys):
    """無旗標＝單輪（最安全預設），不進入常駐回圈。"""
    ensure_default_policies(db_session)
    monkeypatch.setattr(rp, "SessionLocal", lambda: db_session)
    monkeypatch.setenv("RETENTION_PURGE_DRY_RUN", "true")

    def no_loop(**kwargs):
        raise AssertionError("無旗標時不得進入回圈模式")

    monkeypatch.setattr(rp, "run_forever", no_loop)

    assert rp.main([]) == 0
    assert json_loads_last_line(capsys)["errors"] == 0


# ---------- lifespan 背景排程器 ----------
def test_background_scheduler_disabled_by_default(monkeypatch):
    monkeypatch.delenv("RETENTION_PURGE_ENABLED", raising=False)
    assert rp.start_background_scheduler() is None


def test_background_scheduler_enabled_starts_daemon_thread(monkeypatch):
    monkeypatch.setenv("RETENTION_PURGE_ENABLED", "true")
    started = threading.Event()

    def fake_forever(*, stop_event=None, **kwargs):
        started.set()
        stop_event.wait(10)
        return []

    monkeypatch.setattr(rp, "run_forever", fake_forever)
    stop_event = rp.start_background_scheduler()
    try:
        assert stop_event is not None
        assert started.wait(5)
        thread = next(
            t for t in threading.enumerate() if t.name == "retention-purge"
        )
        assert thread.daemon is True
    finally:
        stop_event.set()


def test_lifespan_starts_and_stops_scheduler(monkeypatch):
    """app.main lifespan：RETENTION_PURGE_ENABLED=true 啟動、結束時 stop。"""
    from fastapi.testclient import TestClient

    from app.main import app as fastapi_app

    monkeypatch.setenv("RETENTION_PURGE_ENABLED", "true")
    stopped_events: list[threading.Event] = []

    def fake_forever(*, stop_event=None, **kwargs):
        stopped_events.append(stop_event)
        stop_event.wait(10)
        return []

    monkeypatch.setattr(rp, "run_forever", fake_forever)
    with TestClient(fastapi_app):
        assert stopped_events and not stopped_events[0].is_set()
    # lifespan 結束（TestClient 内容管理器退出）後應已停機
    assert stopped_events and stopped_events[0].is_set()


# ---------- GitOps CronJob manifest ----------
def _load_manifests() -> dict[str, dict]:
    assert PURGE_MANIFEST_DIR.is_dir(), f"缺少 {PURGE_MANIFEST_DIR}"
    docs = list(
        yaml.safe_load_all((PURGE_MANIFEST_DIR / "cronjob.yaml").read_text(encoding="utf-8"))
    )
    return {doc["kind"]: doc for doc in docs}


def test_cronjob_manifest_structure():
    kinds = _load_manifests()
    assert set(kinds) == {"ServiceAccount", "CronJob"}

    sa, cron = kinds["ServiceAccount"], kinds["CronJob"]
    assert sa["metadata"]["name"] == "retention-purge"
    assert sa["metadata"]["namespace"] == "hwyuan-portal"

    spec = cron["spec"]
    assert cron["metadata"]["namespace"] == "hwyuan-portal"
    # 5 欄 cron 表示式
    assert len(spec["schedule"].split()) == 5
    assert spec["concurrencyPolicy"] == "Forbid"

    job_spec = spec["jobTemplate"]["spec"]
    assert job_spec["backoffLimit"] >= 1
    assert job_spec["activeDeadlineSeconds"] > 0
    pod_spec = job_spec["template"]["spec"]
    assert pod_spec["restartPolicy"] == "Never"
    assert pod_spec["serviceAccountName"] == "retention-purge"
    assert {"name": "ecr-pull"} in pod_spec["imagePullSecrets"]

    container = pod_spec["containers"][0]
    assert container["command"][-3:] == [
        "-m",
        "app.jobs.retention_purge",
        "--once",
    ]
    security = container["securityContext"]
    assert security["runAsNonRoot"] is True
    assert security["allowPrivilegeEscalation"] is False


def test_cronjob_manifest_injects_dsn_via_secret_no_plaintext_keys():
    doc = _load_manifests()["CronJob"]
    container = (
        doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]
    )
    env_by_name = {e["name"]: e for e in container.get("env", [])}

    # DATABASE_URL 经 Secret 注入，不是明文 value
    assert "DATABASE_URL" in env_by_name
    assert "value" not in env_by_name["DATABASE_URL"]
    secret_ref = env_by_name["DATABASE_URL"]["valueFrom"]["secretKeyRef"]
    assert secret_ref["name"] == "backend-secrets"
    assert secret_ref["key"] == "database-url"

    # dry-run 開關存在且為字串
    assert env_by_name["RETENTION_PURGE_DRY_RUN"]["value"] in ("true", "false")

    # 全檔不得出現金鑰素材（AKIA／私鑰標頭／password 等）
    text = (PURGE_MANIFEST_DIR / "cronjob.yaml").read_text(encoding="utf-8")
    lowered = text.lower()
    for bad in ("akia", "password", "secretaccesskey", "-----begin", "aws_secret"):
        assert bad not in lowered


def test_kustomization_lists_cronjob():
    k = yaml.safe_load(
        (PURGE_MANIFEST_DIR / "kustomization.yaml").read_text(encoding="utf-8")
    )
    assert k["kind"] == "Kustomization"
    assert k["resources"] == ["cronjob.yaml"]


# ---------- 小工具 ----------
def json_loads_last_line(capsys) -> dict:
    import json

    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    return json.loads(lines[-1])