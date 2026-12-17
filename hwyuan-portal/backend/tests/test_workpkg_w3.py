"""WORKPKG-W3：admin 後端殘缺 UA10-B1／B2／B4／B5 測試。

不打真集群：node_sync／control_plane 的 runner 可注入（或 monkeypatch
``_default_runner``），此處用 fake runner 餵 kubectl JSON 輸出。端點測試
沿用 test_node_sync.py 的 get_principal override 模式（operators group）。

覆蓋：
- B1：sync 聚合 pod requests → Node.cpu_requested_millicores／memory_requested_mb；
  pods 失败时 graceful（保留旧值）；GET /v1/admin/nodes 回傳新欄位（預設 0）。
- B2：GET /v1/admin/nodes/{node_id}/pods（require_operator；404／502；
  租戶著色：app-id label join apps、namespace join tenants、無属性 null）。
- B4：GET /v1/admin/autoscaling/groups（require_operator；空清單誠實回 []；排序）。
- B5：GET /v1/admin/control-plane（require_operator；ready／api_ok／etcd_ok／
  volume_gb／platform_pods；stats 失败 graceful；無 control-plane 節點回 []）。
"""
from __future__ import annotations

import json

from app.auth import get_principal
from app.models import App, AutoscalingGroup, Node
from app.schemas import Principal
from app.services.cluster_executor import ClusterCommandError
from app.services.node_sync import _pod_requests, list_node_pods, sync_nodes

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


# ---------- fake kubectl runner ----------

def _nodes_json(*specs):
    """specs: (name, zone, cp_labels: dict|None)。"""
    items = []
    for name, zone, labels in specs:
        all_labels = {"topology.kubernetes.io/zone": zone}
        if labels:
            all_labels.update(labels)
        items.append(
            {
                "metadata": {"name": name, "labels": all_labels},
                "spec": {},
                "status": {
                    "capacity": {"cpu": "8", "memory": "16Gi"},
                    "conditions": [
                        {"type": "Ready", "status": "True"},
                        {"type": "MemoryPressure", "status": "False"},
                    ],
                },
            }
        )
    return json.dumps({"items": items})


def _pods_json_with_requests(*specs):
    """specs: (node_name, phase, cpu_req, mem_req)。sync 用（無 metadata）。"""
    items = []
    for node_name, phase, cpu, mem in specs:
        item: dict = {
            "spec": {
                "nodeName": node_name,
                "containers": [
                    {"resources": {"requests": {"cpu": cpu, "memory": mem}}}
                ],
            },
            "status": {"phase": phase},
        }
        items.append(item)
    return json.dumps({"items": items})


def _node_pods_json(*specs):
    """specs: (name, namespace, phase, app_id|None, cpu_req, mem_req)。B2 用。"""
    items = []
    for name, namespace, phase, app_id, cpu, mem in specs:
        labels = {"hwyuan.uk/app-id": app_id} if app_id else {}
        items.append(
            {
                "metadata": {"name": name, "namespace": namespace, "labels": labels},
                "spec": {
                    "containers": [
                        {"resources": {"requests": {"cpu": cpu, "memory": mem}}}
                    ]
                },
                "status": {"phase": phase},
            }
        )
    return json.dumps({"items": items})


def _cp_nodes_json():
    """控制面節點（role labels）＋一台 worker。"""
    return _nodes_json(
        (
            "cp-1",
            "us-west-2c",
            {
                "node-role.kubernetes.io/control-plane": "true",
                "node-role.kubernetes.io/etcd": "true",
            },
        ),
        ("worker-1", "us-west-2a", None),
    )


def _kube_system_pods_json():
    items = [
        {
            "metadata": {"name": "kube-apiserver-cp-1", "namespace": "kube-system"},
            "status": {"phase": "Running"},
        },
        {
            "metadata": {"name": "etcd-cp-1", "namespace": "kube-system"},
            "status": {"phase": "Running"},
        },
        {
            "metadata": {"name": "helmet-agent-xyz", "namespace": "kube-system"},
            "status": {
                "phase": "Running",
                "containerStatuses": [
                    {"ready": True, "restartCount": 2},
                    {"ready": False, "restartCount": 0},
                ],
            },
        },
    ]
    return json.dumps({"items": items})


def _stats_json(capacity_bytes):
    return json.dumps({"node": {"fs": {"capacityBytes": capacity_bytes, "usedBytes": 1}}})


def make_cp_runner(stats_out=None, pods_out=None, nodes_out=None):
    """control_plane 用 fake runner：依 argv 路由。

    stats_out／pods_out 為 None 時抛 ClusterCommandError（模拟無 RBAC 的
    graceful degradation）。
    """

    def runner(argv):
        if "--raw" in argv:
            if stats_out is None:
                raise ClusterCommandError(
                    "kubectl 結束碼 1：Forbidden: nodes/proxy"
                )
            return stats_out
        if "kube-system" in argv:
            if pods_out is None:
                raise ClusterCommandError("kubectl 結束碼 1：pods forbidden")
            return pods_out
        if nodes_out is None:
            raise ClusterCommandError("kubectl 結束碼 1：nodes forbidden")
        return nodes_out

    return runner


# ---------- B1：sync 聚合 requests ----------

def test_pod_requests_helper():
    pod = {
        "spec": {
            "containers": [
                {"resources": {"requests": {"cpu": "250m", "memory": "128Mi"}}},
                {"resources": {"requests": {"cpu": "500m", "memory": "256Mi"}}},
            ],
            # init containers 不計入（與排程器語意近似）
            "initContainers": [
                {"resources": {"requests": {"cpu": "1", "memory": "1Gi"}}}
            ],
        }
    }
    assert _pod_requests(pod) == (750, 384)
    assert _pod_requests({"spec": {}}) == (0, 0)  # 未声明→0


def test_sync_aggregates_requests(db_session):
    nodes_out = _nodes_json(("node-a", "us-west-2a", None))
    pods_out = _pods_json_with_requests(
        ("node-a", "Running", "250m", "128Mi"),
        ("node-a", "Running", "500m", "256Mi"),
        ("node-a", "Succeeded", "9", "9Gi"),  # 排除（與 pod_count 同語意）
    )

    def runner(argv):
        if "--raw" in argv:
            raise ClusterCommandError("metrics forbidden")
        if "pods" in argv:
            return pods_out
        return nodes_out

    summary = sync_nodes(db_session, runner=runner)
    assert summary["requests_available"] is True
    assert summary["pod_counts_available"] is True
    node = db_session.query(Node).filter(Node.name == "node-a").one()
    assert node.cpu_requested_millicores == 750
    assert node.memory_requested_mb == 384
    assert node.pod_count == 2  # Succeeded 排除


def test_sync_requests_graceful_when_pods_fail(db_session):
    node = Node(
        name="node-a",
        status="active",
        cpu_requested_millicores=1234,
        memory_requested_mb=567,
    )
    db_session.add(node)
    db_session.commit()

    def runner(argv):
        if "pods" in argv:
            raise ClusterCommandError("kubectl 結束碼 1：pods forbidden")
        if "--raw" in argv:
            raise ClusterCommandError("metrics forbidden")
        return _nodes_json(("node-a", "us-west-2a", None))

    summary = sync_nodes(db_session, runner=runner)
    assert summary["requests_available"] is False
    assert summary["pod_counts_available"] is False
    db_session.refresh(node)
    # pods 失败→requests 保留旧值（不把真資料归零）
    assert node.cpu_requested_millicores == 1234
    assert node.memory_requested_mb == 567


def test_nodes_list_includes_requests_fields(client, db_session):
    """NodeOut 新欄位向後相容：無同步資料時預設 0（不 500）。"""
    db_session.add(Node(name="node-a", status="active"))
    db_session.commit()
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/nodes")
        assert resp.status_code == 200
        data = resp.json()
        assert data[0]["cpu_requested_millicores"] == 0
        assert data[0]["memory_requested_mb"] == 0
    finally:
        _teardown_operator(client)


# ---------- B2：per-node pods 清單 ----------

def test_node_pods_requires_operator(client, db_session):
    db_session.add(Node(name="node-a", status="active"))
    db_session.commit()
    _teardown_operator(client)
    resp = client.get(
        "/v1/admin/nodes/x/pods", headers={"X-Test-Sub": "test-sub-alice"}
    )
    assert resp.status_code in (403, 404)  # 403（require_operator 先擋）


def test_node_pods_unknown_node_404(client, db_session):
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/nodes/no-such-node/pods")
        assert resp.status_code == 404
    finally:
        _teardown_operator(client)


def test_node_pods_tenant_join_and_requests(client, db_session, tenant, monkeypatch):
    """租戶著色：app-id label join apps；namespace join tenants；無属性 null。"""
    from app.services import node_sync as node_sync_module

    db_session.add(Node(name="node-a", status="active"))
    db_session.add(
        App(id="app-1", tenant_id=tenant.id, name="demo", image="nginx:latest")
    )
    db_session.commit()

    pods_out = _node_pods_json(
        # 有 app-id label→join apps 表得 tenant_id
        ("demo-abc123", tenant.namespace, "Running", "app-1", "250m", "256Mi"),
        # 無 label 但 ns 是租戶 ns→join tenants 表
        ("some-job-pod", tenant.namespace, "Succeeded", None, "100m", "64Mi"),
        # kube-system→無租戶属性（如實 null）
        ("kube-apiserver-cp-1", "kube-system", "Running", None, "500m", "512Mi"),
    )
    monkeypatch.setattr(node_sync_module, "_default_runner", lambda argv: pods_out)

    _as_operator(client)
    try:
        node = db_session.query(Node).filter(Node.name == "node-a").one()
        resp = client.get(f"/v1/admin/nodes/{node.id}/pods")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 3
        by_name = {p["name"]: p for p in data}
        # app-id label→apps join
        assert by_name["demo-abc123"]["tenant_id"] == tenant.id
        assert by_name["demo-abc123"]["app_id"] == "app-1"
        assert by_name["demo-abc123"]["cpu_millicores"] == 250
        assert by_name["demo-abc123"]["memory_mb"] == 256
        # namespace→tenants join（無 label 的租戶 ns pod）
        assert by_name["some-job-pod"]["tenant_id"] == tenant.id
        assert by_name["some-job-pod"]["app_id"] is None
        # 平台 pod：如實 null，不猜測
        assert by_name["kube-apiserver-cp-1"]["tenant_id"] is None
        # phase 如實（含 Succeeded）
        assert by_name["some-job-pod"]["phase"] == "Succeeded"
        # 排序：namespace、name
        assert [p["namespace"] for p in data] == sorted(p["namespace"] for p in data)
    finally:
        _teardown_operator(client)


def test_node_pods_cluster_error_502(client, db_session, monkeypatch):
    from app.services import node_sync as node_sync_module

    db_session.add(Node(name="node-a", status="active"))
    db_session.commit()

    def boom(argv):
        raise ClusterCommandError("kubectl 結束碼 1：pods forbidden")

    monkeypatch.setattr(node_sync_module, "_default_runner", boom)
    _as_operator(client)
    try:
        node = db_session.query(Node).filter(Node.name == "node-a").one()
        resp = client.get(f"/v1/admin/nodes/{node.id}/pods")
        assert resp.status_code == 502
        assert "集群 pods 查詢失敗" in resp.json()["detail"]
    finally:
        _teardown_operator(client)


def test_list_node_pods_service_direct(db_session):
    """服務層直接呼叫（runner 注入）：field-selector 帶節點名。"""
    seen_argv = []

    def runner(argv):
        seen_argv.append(argv)
        return _node_pods_json(("p1", "kube-system", "Running", None, "1", "1Gi"))

    rows = list_node_pods(db_session, "node-a", runner=runner)
    assert "--field-selector=spec.nodeName=node-a" in seen_argv[0]
    assert rows[0]["name"] == "p1"
    assert rows[0]["cpu_millicores"] == 1000
    assert rows[0]["memory_mb"] == 1024


# ---------- B4：ASG list ----------

def test_asg_list_requires_operator(client, db_session):
    _teardown_operator(client)
    resp = client.get(
        "/v1/admin/autoscaling/groups", headers={"X-Test-Sub": "test-sub-alice"}
    )
    assert resp.status_code == 403


def test_asg_list_empty_honest(client, db_session):
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/autoscaling/groups")
        assert resp.status_code == 200
        assert resp.json() == []  # production 0 筆＝誠實空清單
    finally:
        _teardown_operator(client)


def test_asg_list_sorted_fields(client, db_session):
    db_session.add_all(
        [
            AutoscalingGroup(
                asg_name="zeta-pool", min_size=1, max_size=5, desired_size=2,
                instance_type="m5.large", node_ids=["n1"],
            ),
            AutoscalingGroup(
                asg_name="alpha-pool", min_size=0, max_size=3, desired_size=1,
                instance_type="m5.xlarge", node_ids=[],
            ),
        ]
    )
    db_session.commit()
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/autoscaling/groups")
        assert resp.status_code == 200
        data = resp.json()
        assert [g["asg_name"] for g in data] == ["alpha-pool", "zeta-pool"]
        for field in ("id", "min_size", "max_size", "desired_size",
                      "instance_type", "node_ids"):
            assert field in data[0]
    finally:
        _teardown_operator(client)


# ---------- B5：控制節點狀態 ----------

def test_control_plane_requires_operator(client, db_session):
    _teardown_operator(client)
    resp = client.get(
        "/v1/admin/control-plane", headers={"X-Test-Sub": "test-sub-alice"}
    )
    assert resp.status_code == 403


def test_control_plane_status_full(client, monkeypatch):
    from app.services import control_plane as cp_module

    monkeypatch.setattr(
        cp_module,
        "_default_runner",
        make_cp_runner(
            stats_out=_stats_json(100 * 10**9),
            pods_out=_kube_system_pods_json(),
            nodes_out=_cp_nodes_json(),
        ),
    )
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/control-plane")
        assert resp.status_code == 200
        data = resp.json()
        assert data["errors"] == []
        # 只回 control-plane 節點（worker 不入列）
        assert len(data["nodes"]) == 1
        cp = data["nodes"][0]
        assert cp["name"] == "cp-1"
        assert cp["zone"] == "us-west-2c"
        assert cp["ready"] is True
        assert cp["api_ok"] is True
        assert cp["etcd_ok"] is True
        assert cp["volume_gb"] == 100.0
        assert cp["last_s3_snapshot"] is None  # K8s API 無此資訊，如實 null
        # 平台 pod：ready＝所有容器 ready（helmet-agent 有一个不 ready→False）
        pods_by_name = {p["name"]: p for p in data["platform_pods"]}
        assert pods_by_name["kube-apiserver-cp-1"]["ready"] is False  # 無 containerStatuses
        helmet = pods_by_name["helmet-agent-xyz"]
        assert helmet["ready"] is False
        assert helmet["restarts"] == 2
        assert helmet["phase"] == "Running"
    finally:
        _teardown_operator(client)


def test_control_plane_stats_failure_degrades(client, monkeypatch):
    from app.services import control_plane as cp_module

    monkeypatch.setattr(
        cp_module,
        "_default_runner",
        make_cp_runner(
            stats_out=None,  # nodes/proxy 無 RBAC→volume_gb None＋errors
            pods_out=_kube_system_pods_json(),
            nodes_out=_cp_nodes_json(),
        ),
    )
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/control-plane")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["nodes"]) == 1
        assert data["nodes"][0]["volume_gb"] is None
        assert data["nodes"][0]["api_ok"] is True  # 其他欄位照常
        assert any("stats summary" in e for e in data["errors"])
    finally:
        _teardown_operator(client)


def test_control_plane_no_cp_nodes(client, monkeypatch):
    from app.services import control_plane as cp_module

    monkeypatch.setattr(
        cp_module,
        "_default_runner",
        make_cp_runner(
            stats_out=_stats_json(50 * 10**9),
            pods_out=_kube_system_pods_json(),
            nodes_out=_nodes_json(("worker-1", "us-west-2a", None)),
        ),
    )
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/control-plane")
        assert resp.status_code == 200
        data = resp.json()
        assert data["nodes"] == []  # 無 control-plane 角色節點→誠實空清單
        assert data["errors"] == []
    finally:
        _teardown_operator(client)


def test_control_plane_service_direct(monkeypatch):
    """服務層直接呼叫：nodes 指令失敗→errors、不动其他步。"""
    from app.services import control_plane as cp_module

    monkeypatch.setattr(
        cp_module,
        "_default_runner",
        make_cp_runner(nodes_out=None),  # get nodes 失败
    )
    out = cp_module.get_control_plane_status()
    assert out["nodes"] == []
    assert any(e.startswith("get nodes") for e in out["errors"])
    # kube-system pods 仍尝试取得（独立步）
    assert isinstance(out["platform_pods"], list)