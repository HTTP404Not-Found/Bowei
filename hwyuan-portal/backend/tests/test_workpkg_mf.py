"""工作包 MF：1.54 executor 実作（execute 真的搬 pod）＋cordon/drain 接集群。

覆盖：
- ``cluster_executor`` 指令組裝（cordon／uncordon／drain／get nodes，逐字断言）
- ``KubectlClusterExecutor`` 经 fake runner（零真实集群呼叫）
- ``execute_rebalance()`` 選點邏輯（利用率门槛、hot 排序、best-effort 失败）
- API：``POST /v1/admin/rebalance`` action=execute 实际搬移（mock executor
  记录 cordon→drain）、moves/moved_nodes 回应与 audit detail、plan 不动集群、
  暂停时 execute 409
- API：``:cordon``／``:uncordon``／``:drain`` 接 executor；集群失败 502
  且 DB 状态不变
"""
from __future__ import annotations

import pytest

from app.auth import get_principal
from app.models import AuditLog, Node, RebalanceState
from app.schemas import Principal
from app.services import cluster_executor as ce

HDRS = {"X-Test-Sub": "test-sub-alice"}
OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


def _seed_node(db_session, name="node-1", status="active", **usage):
    node = Node(
        name=name,
        instance_type="m5.large",
        status=status,
        cpu_capacity_millicores=8000,
        memory_capacity_mb=16384,
        zone="ap-northeast-1a",
        **usage,
    )
    db_session.add(node)
    db_session.commit()
    return node


class FakeRunner:
    """记录 argv 不打真集群；可注入失败。"""

    def __init__(self, fail_cmds: set[str] | None = None):
        self.calls: list[list[str]] = []
        self._fail = fail_cmds or set()

    def __call__(self, argv, timeout_s: int = 150) -> str:
        key = " ".join(argv[1:])
        if key in self._fail:
            raise ce.ClusterCommandError(f"fake 失敗：{key}")
        self.calls.append(list(argv))
        return "ok\n"


# ---------------------------------------------------------------------------
# 指令組裝（逐字断言）
# ---------------------------------------------------------------------------


def test_build_cordon_command():
    assert ce.build_cordon_command("ip-10-0-1-10") == [
        "kubectl", "cordon", "ip-10-0-1-10"
    ]


def test_build_uncordon_command():
    assert ce.build_uncordon_command("node-a", kubectl_bin="/usr/bin/kubectl") == [
        "/usr/bin/kubectl", "uncordon", "node-a"
    ]


def test_build_drain_command_flags():
    cmd = ce.build_drain_command("node-a", timeout_s=90)
    assert cmd == [
        "kubectl", "drain", "node-a",
        "--ignore-daemonsets", "--delete-emptydir-data", "--timeout=90s",
    ]


def test_build_drain_command_with_pod_selector():
    cmd = ce.build_drain_command("node-a", pod_selector="app=mf-test")
    assert cmd[-2:] == ["--pod-selector", "app=mf-test"]
    assert "--ignore-daemonsets" in cmd


def test_build_nodes_command():
    assert ce.build_nodes_command() == ["kubectl", "get", "nodes", "-o", "wide"]


def test_kubectl_executor_calls_via_fake_runner():
    runner = FakeRunner()
    ex = ce.KubectlClusterExecutor(runner=runner)
    ex.cordon("node-a")
    ex.uncordon("node-a")
    ex.drain("node-a")
    out = ex.nodes()
    assert out == "ok\n"
    assert runner.calls == [
        ["kubectl", "cordon", "node-a"],
        ["kubectl", "uncordon", "node-a"],
        ["kubectl", "drain", "node-a",
         "--ignore-daemonsets", "--delete-emptydir-data", "--timeout=120s"],
        ["kubectl", "get", "nodes", "-o", "wide"],
    ]


def test_subprocess_runner_raises_on_failure():
    # 用不存在的指令触发非零结束（真 subprocess，但不碰集群）
    with pytest.raises(ce.ClusterCommandError):
        ce._subprocess_runner(["/bin/false"])


def test_factory_defaults_to_mock_and_kubectl_switch(monkeypatch):
    monkeypatch.delenv("PORTAL_CLUSTER_BACKEND", raising=False)
    assert isinstance(ce.get_cluster_executor(), ce.RecordingClusterExecutor)
    monkeypatch.setenv("PORTAL_CLUSTER_BACKEND", "kubectl")
    assert isinstance(ce.get_cluster_executor(), ce.KubectlClusterExecutor)
    monkeypatch.setenv("PORTAL_CLUSTER_BACKEND", "MOCK")
    assert isinstance(ce.get_cluster_executor(), ce.RecordingClusterExecutor)


# ---------------------------------------------------------------------------
# 選點與 execute_rebalance 邏輯
# ---------------------------------------------------------------------------


def _mk_node(name, cpu_used=0, mem_used=0):
    return Node(
        name=name, cpu_capacity_millicores=8000, memory_capacity_mb=16384,
        cpu_used_millicores=cpu_used, memory_used_mb=mem_used, status="active",
    )


def test_node_utilization_percent_takes_max():
    # CPU 90%、mem 50% → 90
    assert ce.node_utilization_percent(_mk_node("a", cpu_used=7200, mem_used=8192)) == 90
    # mem 95%、CPU 10% → 95
    assert ce.node_utilization_percent(_mk_node("b", cpu_used=800, mem_used=15565)) == 95
    # 容量 0 → 0（不猜）
    n = _mk_node("c")
    n.cpu_capacity_millicores = 0
    assert ce.node_utilization_percent(n) == 0


def test_select_hot_nodes_threshold_and_order():
    nodes = [
        _mk_node("cold", cpu_used=800),          # 10%
        _mk_node("hot1", cpu_used=7600),         # 95%
        _mk_node("hot2", cpu_used=6800),         # 85%
        _mk_node("edge", cpu_used=6400),         # 80%（>= 门槛）
    ]
    hot = ce.select_hot_nodes(nodes, 80)
    assert [n.name for n in hot] == ["hot1", "hot2", "edge"]


def test_execute_rebalance_cordons_then_drains_hot_nodes():
    rec = ce.RecordingClusterExecutor()
    nodes = [_mk_node("cold", cpu_used=800), _mk_node("hot", cpu_used=7200)]
    result = ce.execute_rebalance(nodes, threshold_percent=80, executor=rec)

    assert rec.calls == [("cordon", "hot"), ("drain", "hot")]
    assert result.moved_nodes == ["hot"]
    assert result.threshold_percent == 80
    move = result.moves[0]
    assert move.node_name == "hot"
    assert move.cordoned and move.drained and move.status == "draining"
    # DB 状态同步更新；cold 不受影响
    assert nodes[0].status == "active"
    assert nodes[1].status == "draining"


def test_execute_rebalance_default_threshold_when_none():
    rec = ce.RecordingClusterExecutor()
    nodes = [_mk_node("mid", cpu_used=6000)]  # 75% < 80 预设门槛
    result = ce.execute_rebalance(nodes, threshold_percent=None, executor=rec)
    assert rec.calls == []
    assert result.threshold_percent == ce.DEFAULT_THRESHOLD_PERCENT
    assert result.moved_nodes == []


def test_execute_rebalance_best_effort_on_failure():
    rec = ce.RecordingClusterExecutor(fail_on={("drain", "hot")})
    nodes = [_mk_node("hot", cpu_used=7200)]
    result = ce.execute_rebalance(nodes, threshold_percent=80, executor=rec)
    move = result.moves[0]
    assert move.cordoned is True
    assert move.drained is False
    assert move.status == "failed"
    assert "fake" in (move.error or "") or "mock" in (move.error or "")
    assert result.moved_nodes == []
    # cordon 成功、drain 失败 → 状态停在 cordoned
    assert nodes[0].status == "cordoned"


# ---------------------------------------------------------------------------
# API：execute 实际搬移
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_executor(monkeypatch):
    """把 router 用的 factory 换成共享的 Recording executor，便于断言 calls。"""
    rec = ce.RecordingClusterExecutor()
    monkeypatch.setattr(
        "app.routers.admin.get_cluster_executor", lambda: rec
    )
    return rec


def test_execute_action_moves_pods_via_executor(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        hot = _seed_node(
            db_session, "node-hot",
            cpu_used_millicores=7600, memory_used_mb=4096,  # 95%
        )
        _seed_node(db_session, "node-cold", cpu_used_millicores=800)

        resp = client.post(
            "/v1/admin/rebalance",
            json={"action": "execute", "reason": "now", "threshold_percent": 80},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["action"] == "executed"
        assert body["moved_nodes"] == ["node-hot"]
        assert body["moves"][0]["cordoned"] is True
        assert body["moves"][0]["drained"] is True

        # executor 真的被调用（cordon→drain，顺序正确）
        assert mock_executor.calls == [("cordon", "node-hot"), ("drain", "node-hot")]

        # DB 状态落盘
        db_session.refresh(hot)
        assert hot.status == "draining"

        # audit detail 带 moves
        log = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.rebalance.execute"
        ).one()
        assert log.detail["reason"] == "now"
        assert log.detail["moves"]["moved_nodes"] == ["node-hot"]
    finally:
        _teardown_operator(client)


def test_plan_does_not_touch_cluster(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-hot", cpu_used_millicores=7600)
        resp = client.post(
            "/v1/admin/rebalance",
            json={"action": "plan", "reason": "look", "threshold_percent": 80},
        )
        assert resp.status_code == 200
        assert resp.json()["action"] == "planned"
        assert resp.json()["moves"] == []
        assert resp.json()["moved_nodes"] == []
        assert mock_executor.calls == []  # plan 不动集群
    finally:
        _teardown_operator(client)


def test_execute_paused_returns_409_and_no_moves(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-hot", cpu_used_millicores=7600)
        assert client.post("/v1/admin/rebalance", json={"action": "pause"}).status_code == 200
        blocked = client.post("/v1/admin/rebalance", json={"action": "execute"})
        assert blocked.status_code == 409
        assert mock_executor.calls == []
    finally:
        _teardown_operator(client)


def test_execute_respects_threshold_no_hot_nodes(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-mid", cpu_used_millicores=4000)  # 50%
        resp = client.post(
            "/v1/admin/rebalance",
            json={"action": "execute", "threshold_percent": 80},
        )
        assert resp.status_code == 200
        assert resp.json()["moved_nodes"] == []
        assert mock_executor.calls == []
    finally:
        _teardown_operator(client)


def test_execute_uses_persisted_threshold(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-mid", cpu_used_millicores=4000)  # 50%
        # 先设门槛 40 → execute 应搬移 50% 节点
        client.post(
            "/v1/admin/rebalance",
            json={"action": "plan", "threshold_percent": 40},
        )
        resp = client.post("/v1/admin/rebalance", json={"action": "execute"})
        assert resp.status_code == 200
        assert resp.json()["moved_nodes"] == ["node-mid"]
        assert mock_executor.calls == [("cordon", "node-mid"), ("drain", "node-mid")]
    finally:
        _teardown_operator(client)


# ---------------------------------------------------------------------------
# API：cordon／uncordon／drain 接集群 executor
# ---------------------------------------------------------------------------


def test_cordon_endpoint_invokes_cluster_executor(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        node = _seed_node(db_session, "node-1")
        resp = client.post(f"/v1/admin/nodes/{node.id}:cordon")
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cordoned"
        assert mock_executor.calls == [("cordon", "node-1")]
    finally:
        _teardown_operator(client)


def test_uncordon_endpoint_invokes_cluster_executor(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        node = _seed_node(db_session, "node-1", status="cordoned")
        resp = client.post(f"/v1/admin/nodes/{node.id}:uncordon")
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"
        assert mock_executor.calls == [("uncordon", "node-1")]
    finally:
        _teardown_operator(client)


def test_drain_endpoint_invokes_cluster_executor(client, db_session, tenant, mock_executor):
    _as_operator(client)
    try:
        node = _seed_node(db_session, "node-1")
        resp = client.post(f"/v1/admin/nodes/{node.id}:drain")
        assert resp.status_code == 200
        assert resp.json()["status"] == "draining"
        assert mock_executor.calls == [("drain", "node-1")]
    finally:
        _teardown_operator(client)


def test_cluster_failure_returns_502_and_db_unchanged(client, db_session, tenant, monkeypatch):
    _as_operator(client)
    try:
        failing = ce.RecordingClusterExecutor(fail_on={("cordon", "node-1")})
        monkeypatch.setattr(
            "app.routers.admin.get_cluster_executor", lambda: failing
        )
        node = _seed_node(db_session, "node-1")
        resp = client.post(f"/v1/admin/nodes/{node.id}:cordon")
        assert resp.status_code == 502
        assert "cordon" in resp.json()["detail"]
        db_session.refresh(node)
        assert node.status == "active"  # 集群失败 → DB 不变
        assert db_session.query(AuditLog).filter(
            AuditLog.action == "admin.node.cordon"
        ).count() == 0  # 不写 audit
    finally:
        _teardown_operator(client)


def test_drain_failure_returns_502(client, db_session, tenant, monkeypatch):
    _as_operator(client)
    try:
        failing = ce.RecordingClusterExecutor(fail_on={("drain", "node-2")})
        monkeypatch.setattr(
            "app.routers.admin.get_cluster_executor", lambda: failing
        )
        node = _seed_node(db_session, "node-2")
        resp = client.post(f"/v1/admin/nodes/{node.id}:drain")
        assert resp.status_code == 502
        db_session.refresh(node)
        assert node.status == "active"
    finally:
        _teardown_operator(client)