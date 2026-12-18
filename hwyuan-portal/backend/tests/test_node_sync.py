"""WORKPKG-V3：cluster→DB 節點同步測試（服務＋排程器＋admin 端點）。

不打真集群：sync_nodes 的 runner 可注入，此處用 fake runner 餵
kubectl get nodes／top nodes／get pods 的 JSON 输出。端點測試沿用
test_admin_ops.py 的 get_principal override 模式（operators group）。
"""
from __future__ import annotations

import json

from app.auth import get_principal
from app.models import AuditLog, Node
from app.schemas import Principal
from app.services.cluster_executor import ClusterCommandError
from app.services.node_sync import (
    parse_cpu_millicores,
    parse_memory_mb,
    sync_nodes,
)

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


# ---------- fake kubectl runner ----------

def _nodes_json(*specs):
    """specs: (name, unschedulable, zone, instance_type, cpu_cap, mem_cap)。"""
    items = []
    for name, unsched, zone, itype, cpu, mem in specs:
        items.append(
            {
                "metadata": {
                    "name": name,
                    "labels": {
                        "topology.kubernetes.io/zone": zone,
                        "node.kubernetes.io/instance-type": itype,
                    },
                },
                "spec": {"unschedulable": unsched},
                "status": {"capacity": {"cpu": cpu, "memory": mem}},
            }
        )
    return json.dumps({"items": items})


def _top_json(*specs):
    items = [
        {"metadata": {"name": name}, "usage": {"cpu": cpu, "memory": mem}}
        for name, cpu, mem in specs
    ]
    return json.dumps({"items": items})


def _pods_json(*node_names):
    items = [
        {"spec": {"nodeName": name}, "status": {"phase": "Running"}}
        for name in node_names
    ]
    # Succeeded pod 必須被排除（不算 pod_count）
    items.append({"spec": {"nodeName": node_names[0]}, "status": {"phase": "Succeeded"}})
    return json.dumps({"items": items})


def _pods_json_ns(*specs):
    """WORKPKG-QJ1：specs 為 (nodeName, namespace) tuple，測用戶／系統分流。

    另附一根 Succeeded pod（必須被排除，不計入任何分流）。
    """
    items = [
        {
            "metadata": {"namespace": ns},
            "spec": {"nodeName": name},
            "status": {"phase": "Running"},
        }
        for name, ns in specs
    ]
    items.append(
        {
            "metadata": {"namespace": specs[0][1]},
            "spec": {"nodeName": specs[0][0]},
            "status": {"phase": "Succeeded"},
        }
    )
    return json.dumps({"items": items})


def make_runner(nodes_out, top_out=None, pods_out=None):
    """fake runner：依 argv 路由；top／pods 為 None 時抛 ClusterCommandError
    （模拟 metrics.k8s.io 無 RBAC／pods 無权限的 graceful degradation）。"""

    def runner(argv):
        if "--raw" in argv:  # metrics API（kubectl get --raw /apis/metrics.k8s.io/...）
            if top_out is None:
                raise ClusterCommandError(
                    "kubectl 結束碼 1：Forbidden: nodes.metrics.k8s.io"
                )
            return top_out
        if "pods" in argv:
            if pods_out is None:
                raise ClusterCommandError("kubectl 結束碼 1：pods forbidden")
            return pods_out
        if isinstance(nodes_out, Exception):
            raise nodes_out
        return nodes_out

    return runner


# ---------- 單位測試：quantity 解析 ----------

def test_parse_cpu_millicores():
    assert parse_cpu_millicores("8") == 8000
    assert parse_cpu_millicores("500m") == 500
    assert parse_cpu_millicores("2500m") == 2500
    # metrics API 實際回傳 nanocores（如 585123644n ≈ 0.585 cores）
    assert parse_cpu_millicores("585123644n") == 585
    assert parse_cpu_millicores("1000000n") == 1
    assert parse_cpu_millicores("500000u") == 500
    assert parse_cpu_millicores("") == 0
    assert parse_cpu_millicores(None) == 0
    assert parse_cpu_millicores("abc") == 0  # 無法解析→0（不抛）


def test_parse_memory_mb():
    assert parse_memory_mb("16Gi") == 16384
    assert parse_memory_mb("3849Mi") == 3849
    assert parse_memory_mb("1024Ki") == 1
    assert parse_memory_mb("1073741824") == 1024  # 裸 bytes→MiB
    assert parse_memory_mb("") == 0
    assert parse_memory_mb(None) == 0


# ---------- 同步邏輯 ----------

def test_sync_creates_nodes_with_usage(db_session):
    runner = make_runner(
        _nodes_json(
            ("node-a", False, "us-west-2a", "m5.large", "8", "16Gi"),
            ("node-b", True, "us-west-2b", "m5.xlarge", "16", "32Gi"),
        ),
        _top_json(("node-a", "1500m", "4Gi"), ("node-b", "100m", "512Mi")),
        _pods_json("node-a", "node-a", "node-b"),
    )
    summary = sync_nodes(db_session, runner=runner)
    assert summary["created"] == 2
    assert summary["updated"] == 0
    assert summary["removed"] == 0
    assert summary["usage_available"] is True
    assert summary["pod_counts_available"] is True
    assert summary["errors"] == []
    assert summary["node_count"] == 2

    a = db_session.query(Node).filter(Node.name == "node-a").one()
    assert a.status == "active"
    assert a.instance_type == "m5.large"
    assert a.zone == "us-west-2a"
    assert a.cpu_capacity_millicores == 8000
    assert a.memory_capacity_mb == 16384
    assert a.cpu_used_millicores == 1500
    assert a.memory_used_mb == 4096
    assert a.pod_count == 2  # Succeeded pod 被排除

    b = db_session.query(Node).filter(Node.name == "node-b").one()
    assert b.status == "cordoned"  # unschedulable=True
    assert b.pod_count == 1


def test_sync_splits_user_and_system_pods(db_session):
    """WORKPKG-QJ1：namespace 開頭 ``t-`` 計用戶 pod，其余計系統 pod；
    總數＝pod_count（Succeeded 排除、分流亦排除）。"""
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "1500m", "4Gi")),
        _pods_json_ns(
            ("node-a", "t-alice"),
            ("node-a", "t-alice"),
            ("node-a", "t-bob"),
            ("node-a", "kube-system"),
            ("node-a", "hwyuan-portal"),
            ("node-a", "traefik"),
        ),
    )
    summary = sync_nodes(db_session, runner=runner)
    assert summary["pod_counts_available"] is True
    node = db_session.query(Node).filter(Node.name == "node-a").one()
    # fixture：6 根 Running pod（t-alice×2、t-bob×1、kube-system×1、
    # hwyuan-portal×1、traefik×1）＋1 根 Succeeded（排除）
    assert node.pod_count == 6
    assert node.pod_count_user == 3  # t-alice ×2＋t-bob ×1
    assert node.pod_count_system == 3  # kube-system＋hwyuan-portal＋traefik
    assert node.pod_count_user + node.pod_count_system == node.pod_count


def test_sync_pod_split_defaults_zero_on_missing_namespace(db_session):
    """WORKPKG-QJ1：pod 無 metadata.namespace（如舊資料）→ 計系統，不丢计数。"""
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "100m", "512Mi")),
        _pods_json_ns(("node-a", "")),
    )
    sync_nodes(db_session, runner=runner)
    node = db_session.query(Node).filter(Node.name == "node-a").one()
    assert node.pod_count == 1
    assert node.pod_count_user == 0
    assert node.pod_count_system == 1


def test_ensure_schema_adds_node_pod_split_columns():
    """WORKPKG-QJ1：舊 nodes 表冪等補 pod_count_user／pod_count_system。"""
    from sqlalchemy import create_engine, inspect, text

    from app.db import ensure_schema

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE nodes (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), pod_count INTEGER DEFAULT 0)")
        )
    ensure_schema(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("nodes")}
    assert {"pod_count_user", "pod_count_system"} <= cols
    ensure_schema(engine)  # 冪等（第二次不报错）


def test_sync_idempotent_updates(db_session):
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "1500m", "4Gi")),
        _pods_json("node-a"),
    )
    first = sync_nodes(db_session, runner=runner)
    assert first["created"] == 1
    second = sync_nodes(db_session, runner=runner)
    assert second["created"] == 0
    assert second["updated"] == 1
    assert db_session.query(Node).count() == 1


def test_sync_preserves_draining_status(db_session):
    node = Node(name="node-a", status="draining", cpu_capacity_millicores=8000,
                memory_capacity_mb=16384)
    db_session.add(node)
    db_session.commit()
    runner = make_runner(
        _nodes_json(("node-a", True, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "100m", "512Mi")),
        _pods_json("node-a"),
    )
    summary = sync_nodes(db_session, runner=runner)
    assert summary["updated"] == 1
    db_session.refresh(node)
    # draining 是 operator 动作（drain 端點），同步不覆盖
    assert node.status == "draining"


def test_sync_marks_missing_nodes_removed(db_session):
    stale = Node(name="node-gone", status="active", cpu_capacity_millicores=8000,
                 memory_capacity_mb=16384)
    db_session.add(stale)
    db_session.commit()
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "100m", "512Mi")),
        _pods_json("node-a"),
    )
    summary = sync_nodes(db_session, runner=runner)
    assert summary["removed"] == 1
    db_session.refresh(stale)
    assert stale.status == "removed"


def test_sync_top_failure_keeps_old_usage(db_session):
    node = Node(name="node-a", status="active", cpu_capacity_millicores=8000,
                memory_capacity_mb=16384, cpu_used_millicores=3000,
                memory_used_mb=8192, pod_count=5)
    db_session.add(node)
    db_session.commit()
    # top 失敗（metrics.k8s.io 無 RBAC）→ 用量保留舊值、不归零
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        top_out=None,
        pods_out=_pods_json("node-a"),
    )
    summary = sync_nodes(db_session, runner=runner)
    assert summary["usage_available"] is False
    assert any(e.startswith("top nodes") for e in summary["errors"])
    assert summary["pod_counts_available"] is True
    db_session.refresh(node)
    assert node.cpu_used_millicores == 3000
    assert node.memory_used_mb == 8192
    assert node.pod_count == 1  # pods 成功→照樣更新


def test_sync_get_nodes_failure_touches_nothing(db_session):
    node = Node(name="node-a", status="active", cpu_capacity_millicores=8000,
                memory_capacity_mb=16384)
    db_session.add(node)
    db_session.commit()
    runner = make_runner(ClusterCommandError("kubectl 不存在：no such file"))
    summary = sync_nodes(db_session, runner=runner)
    assert summary["created"] == 0
    assert summary["updated"] == 0
    assert summary["removed"] == 0  # 清單未取得→絕不誤標 removed
    assert any(e.startswith("get nodes") for e in summary["errors"])
    db_session.refresh(node)
    assert node.status == "active"


# ---------- 排程器 run_once ----------

def test_run_once_with_injected_runner(db_session, monkeypatch):
    from app.jobs import node_sync as job

    calls = []

    def fake_sync(db, runner=None):
        calls.append(runner)
        return {"created": 1, "updated": 0, "removed": 0, "usage_available": True,
                "pod_counts_available": True, "node_count": 1, "errors": []}

    monkeypatch.setattr(job, "sync_nodes", fake_sync)
    sentinel = object()
    summary = job.run_once(db=db_session, runner=sentinel)
    assert summary["node_count"] == 1
    assert calls == [sentinel]


# ---------- 端點 ----------

def test_nodes_sync_endpoint_requires_operator(client):
    _teardown_operator(client)
    resp = client.post("/v1/admin/nodes:sync", headers={"X-Test-Sub": "test-sub-alice"})
    assert resp.status_code == 403  # X-Test-Sub fallback 無 groups
    assert "營運者" in resp.json()["detail"]


def test_nodes_sync_endpoint_operator_writes_audit(client, db_session, monkeypatch):
    from app.routers import admin as admin_router

    fake_summary = {"created": 2, "updated": 0, "removed": 0,
                    "usage_available": True, "pod_counts_available": True,
                    "node_count": 2, "errors": []}
    monkeypatch.setattr(admin_router, "sync_nodes", lambda db: fake_summary)
    _as_operator(client)
    try:
        resp = client.post("/v1/admin/nodes:sync")
        assert resp.status_code == 200
        assert resp.json() == fake_summary
    finally:
        _teardown_operator(client)
    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "admin.node_sync")
        .one()
    )
    assert log.actor == OPERATOR.sub
    assert log.detail == fake_summary


def test_list_nodes_returns_synced_data(client, db_session):
    runner = make_runner(
        _nodes_json(("node-a", False, "us-west-2a", "m5.large", "8", "16Gi")),
        _top_json(("node-a", "1500m", "4Gi")),
        _pods_json("node-a"),
    )
    sync_nodes(db_session, runner=runner)
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/nodes")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["name"] == "node-a"
        assert data[0]["cpu_used_millicores"] == 1500
        assert data[0]["memory_used_mb"] == 4096
        assert data[0]["pod_count"] == 1
        # WORKPKG-QJ1：分流欄位隨 NodeOut 回傳（無 namespace 的 fake pod→系統）
        assert data[0]["pod_count_user"] == 0
        assert data[0]["pod_count_system"] == 1
        assert data[0]["zone"] == "us-west-2a"
    finally:
        _teardown_operator(client)


def test_tenants_list_endpoint(client, db_session, tenant):
    # 無營運者身分→403
    _teardown_operator(client)
    resp = client.get("/v1/admin/tenants", headers={"X-Test-Sub": "test-sub-alice"})
    assert resp.status_code == 403

    _as_operator(client)
    try:
        resp = client.get("/v1/admin/tenants")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert any(t["id"] == tenant.id for t in data)
        row = next(t for t in data if t["id"] == tenant.id)
        for field in ("username", "namespace", "trust_level",
                      "quota_apps", "quota_cpu", "quota_memory_mb", "created_at"):
            assert field in row
    finally:
        _teardown_operator(client)

def test_sync_sets_kvm_flag_from_node_labels(db_session):
    """有 KVM label 的節點 kvm=True，其餘 False（只有 KVM 節點能跑租戶容器）。"""
    nodes = json.dumps(
        {
            "items": [
                {
                    "metadata": {"name": "kvm-node", "labels": {"node-restriction.kubernetes.io/kvm": "true"}},
                    "spec": {},
                    "status": {"capacity": {"cpu": "2", "memory": "8Gi"}},
                },
                {
                    "metadata": {"name": "plain-node", "labels": {}},
                    "spec": {},
                    "status": {"capacity": {"cpu": "2", "memory": "8Gi"}},
                },
            ]
        }
    )

    def runner(argv, *a, **k):
        if argv[:3] == ["kubectl", "get", "nodes"]:
            return nodes
        raise ClusterCommandError("skip")

    sync_nodes(db_session, runner=runner)
    flags = {n.name: n.kvm for n in db_session.query(Node).all()}
    assert flags == {"kvm-node": True, "plain-node": False}
