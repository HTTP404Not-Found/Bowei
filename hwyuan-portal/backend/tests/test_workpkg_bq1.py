"""WORKPKG-BQ1 測試：通用主埠選擇＋image config ExposedPorts 動態解析。

原則（使用者指定）：ports 一律由 image config（ExposedPorts）動態取得，
templates.yaml 只是 fallback；主埠選擇規則通用（HTTP 候選優先、不取 SSH），
無任何 per-image 特例。

全部離線（monkeypatch fake inspect／TestClient），零網路請求、零集群呼叫。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.schemas import RunOptions
from app.services import image_registry, template_ports
from app.services.app_reconciler import AppSpec
from app.services.argocd_kubectl import KubectlError, _helm_parameters
from app.services.direct_deploy import DeployError, build_manifests
from app.services.template_ports import (
    HTTP_PRIMARY_CANDIDATES,
    SSH_PORTS,
    enrich_template,
    enrich_templates,
    parse_exposed_ports,
    reset_cache,
    resolve_image_ports,
    resolve_primary_port,
    select_primary_port,
)
from app.services.templates_data import get_catalog

GITEA_EXPOSED = {"22/tcp": {}, "3000/tcp": {}}


@pytest.fixture(autouse=True)
def _fresh_port_cache():
    """template_ports 快取是 module-level；每測試前后清空避免互相污染。"""
    reset_cache()
    yield
    reset_cache()


def _fake_inspect(exposed=GITEA_EXPOSED, exc=None, calls=None):
    def _inspect(ref, **kwargs):
        if calls is not None:
            calls.append(ref)
        if exc is not None:
            raise exc
        return {"exposed_ports": dict(exposed)}
    return _inspect


# ---------------------------------------------------------------------------
# 1) 通用主埠選擇規則（無 per-image 特例）
# ---------------------------------------------------------------------------


def test_select_primary_port_prefers_http_candidates():
    # gitea 情境：[22, 3000] 不得挑 SSH 22，挑 HTTP 候選 3000
    assert select_primary_port([22, 3000]) == 3000
    assert select_primary_port([3000, 22]) == 3000  # 與輸入順序無關
    assert select_primary_port([80, 8080]) == 80  # 候選序优先於清單序
    assert select_primary_port([3000, 8080]) == 8080


def test_select_primary_port_falls_back_to_first_non_ssh():
    # 無 HTTP 候選 → 升序第一個非 SSH 埠
    assert select_primary_port([9092, 5678]) == 5678
    assert select_primary_port([22, 9092]) == 9092


def test_select_primary_port_ssh_only_returns_none():
    # 只剩 SSH → None（呼叫端報錯／提醒，不默默挑 SSH 對外）
    assert select_primary_port([22]) is None
    assert select_primary_port([22, 22]) is None
    assert select_primary_port([]) is None
    assert select_primary_port(None) is None


def test_select_primary_port_accepts_dicts_and_ignores_garbage():
    assert select_primary_port([{"port": 22}, {"port": 3000}]) == 3000
    assert select_primary_port([None, "abc", 80, {"port": "x"}]) == 80


def test_resolve_primary_port_explicit_override():
    # 合法覆寫（在 ports 內且非 SSH）→ 用覆寫值
    assert resolve_primary_port([22, 3000], 3000) == 3000
    assert resolve_primary_port([80, 8080], 8080) == 8080
    # 覆寫值是 SSH／不在清單內／非法 → 忽略，回落通用規則
    assert resolve_primary_port([22, 3000], 22) == 3000
    assert resolve_primary_port([22, 3000], 9999) == 3000
    assert resolve_primary_port([22, 3000], "abc") == 3000
    assert resolve_primary_port([22, 3000], None) == 3000
    assert resolve_primary_port([22, 3000], "3000") == 3000  # 字串数字可轉


# ---------------------------------------------------------------------------
# 2) ExposedPorts 解析＋cache＋fallback 語義
# ---------------------------------------------------------------------------


def test_parse_exposed_ports():
    assert parse_exposed_ports(GITEA_EXPOSED) == [
        {"port": 22, "protocol": "tcp"},
        {"port": 3000, "protocol": "tcp"},
    ]
    # 同埠多協定各自保留；無效 key 忽略；None → []
    assert parse_exposed_ports({"443/udp": {}, "443/tcp": {}, "bad": {}}) == [
        {"port": 443, "protocol": "tcp"},
        {"port": 443, "protocol": "udp"},
    ]
    assert parse_exposed_ports(None) == []


def test_resolve_image_ports_success_uses_image_config(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(image_registry, "inspect_image",
                        _fake_inspect(calls=calls))
    out = resolve_image_ports("gitea/gitea:latest",
                              fallback_ports=[{"port": 222, "protocol": "tcp"}])
    assert out["source"] == "image_config"
    assert out["ports"] == [{"port": 22, "protocol": "tcp"},
                            {"port": 3000, "protocol": "tcp"}]
    assert out["error"] is None
    assert calls == ["gitea/gitea:latest"]
    # 第二次命中快取 → 不再打 registry
    resolve_image_ports("gitea/gitea:latest")
    assert calls == ["gitea/gitea:latest"]


def test_resolve_image_ports_failure_falls_back_with_explicit_error(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(image_registry, "inspect_image",
                        _fake_inspect(exc=RuntimeError("registry 错误 HTTP 404"),
                                      calls=calls))
    fallback = [{"port": 9200, "protocol": "tcp"}]
    out = resolve_image_ports("elasticsearch:8", fallback_ports=fallback)
    assert out["source"] == "template_fallback"
    assert out["ports"] == fallback  # fallback 是 yaml 建議值，不是默默用 80
    assert "404" in out["error"]
    # 失敗负快取：第二次不重試
    resolve_image_ports("elasticsearch:8", fallback_ports=fallback)
    assert calls == ["elasticsearch:8"]
    # reset 後重試
    reset_cache()
    resolve_image_ports("elasticsearch:8", fallback_ports=fallback)
    assert calls == ["elasticsearch:8", "elasticsearch:8"]


def test_resolve_image_ports_empty_image_no_registry_call(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(image_registry, "inspect_image",
                        _fake_inspect(calls=calls))
    out = resolve_image_ports("", fallback_ports=[{"port": 80, "protocol": "tcp"}])
    assert out["source"] == "template_fallback"
    assert out["error"]
    assert calls == []


def test_enrich_template_does_not_mutate_original(monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image", _fake_inspect())
    original = {"id": "gitea", "image": "gitea/gitea:latest",
                "ports": [{"port": 22, "protocol": "tcp", "description": "SSH"},
                          {"port": 3000, "protocol": "tcp"}]}
    snapshot = {k: (list(v) if isinstance(v, list) else v) for k, v in original.items()}
    out = enrich_template(original)
    # 原物件未被污染
    assert original == snapshot
    # 解析欄位齐全，主埠走通用規則（3000 而非 SSH 22）
    assert out["resolved_ports"] == [{"port": 22, "protocol": "tcp"},
                                     {"port": 3000, "protocol": "tcp"}]
    assert out["ports_source"] == "image_config"
    assert out["ports_error"] is None
    assert out["primary_port"] == 3000


def test_enrich_templates_preserves_order(monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image",
                        _fake_inspect(exposed={"80/tcp": {}, "443/tcp": {}}))
    templates = [{"id": f"t{i}", "image": f"img{i}:latest", "ports": []}
                 for i in range(5)]
    out = enrich_templates(templates)
    assert [t["id"] for t in out] == ["t0", "t1", "t2", "t3", "t4"]
    assert all(t["ports_source"] == "image_config" for t in out)
    assert all(t["primary_port"] == 80 for t in out)


# ---------------------------------------------------------------------------
# 3) direct backend：build_manifests 主埠／SSH fail-loud
# ---------------------------------------------------------------------------


def _spec(run_options=None, subdomain="gitea-alice.apps.hwyuan.uk", **extra):
    values = {"namespace": "t-alice", "app_id": "abc123",
              "cpu_millicores": 500, "memory_mb": 512,
              "run_options": run_options or {}}
    if subdomain is not None:
        values["subdomain"] = subdomain
    values.update(extra)
    return AppSpec(name="alice--gitea", image="gitea/gitea:latest",
                   replicas=1, values=values)


def test_direct_manifests_gitea_primary_is_http_not_ssh():
    manifests = build_manifests(_spec(run_options={"ports": [22, 3000]}))
    deployment, service, ingress = manifests
    # Deployment 容器曝露全部真 ports
    assert [p["containerPort"] for p in
            deployment["spec"]["template"]["spec"]["containers"][0]["ports"]] == [22, 3000]
    # Service：主埠 3000 名 http；22 名 port-22（名稱唯一）
    ports = {p["name"]: p["port"] for p in service["spec"]["ports"]}
    assert ports == {"http": 3000, "port-22": 22}
    # IngressRoute 指向名 http 的 Service port → 實際路由到 3000 而非 SSH
    assert ingress["spec"]["routes"][0]["services"][0]["port"] == "http"


def test_direct_manifests_ssh_only_raises():
    with pytest.raises(DeployError, match="SSH"):
        build_manifests(_spec(run_options={"ports": [22]}))


def test_direct_manifests_explicit_primary_port():
    # 合法覆寫生效
    m = build_manifests(_spec(run_options={"ports": [8080, 3000], "primary_port": 8080}))
    assert {p["name"]: p["port"] for p in m[1]["spec"]["ports"]} == {"http": 8080, "port-3000": 3000}
    # 覆寫是 SSH → 忽略，回落通用規則
    m = build_manifests(_spec(run_options={"ports": [22, 3000], "primary_port": 22}))
    assert {p["name"]: p["port"] for p in m[1]["spec"]["ports"]} == {"http": 3000, "port-22": 22}


def test_direct_manifests_defaults_and_dedupe():
    # 無 ports → 預設 [80]（BO1 語義不变）
    m = build_manifests(_spec())
    assert [p["port"] for p in m[1]["spec"]["ports"]] == [80]
    # 重複埠去重（Service port 名需唯一）
    m = build_manifests(_spec(run_options={"ports": [80, 80]}))
    assert len(m[1]["spec"]["ports"]) == 1
    # 無 subdomain → 无 IngressRoute
    m = build_manifests(_spec(run_options={"ports": [3000]}, subdomain=None))
    assert [x["kind"] for x in m] == ["Deployment", "Service"]


# ---------------------------------------------------------------------------
# 4) helm backend：_helm_parameters 主埠 mapping＋BO1 回規
# ---------------------------------------------------------------------------


def _params(spec):
    return {p["name"]: p["value"] for p in _helm_parameters(spec)}


def test_helm_parameters_gitea_primary_http_rest_tcp():
    params = _params(_spec(run_options={"ports": [22, 3000]}))
    # WORKPKG-PA2：int 非主埠名稱＝port-<n>-<proto>（stable，避免同名）
    assert params["ports[0].name"] == "port-22-tcp"
    assert params["ports[0].containerPort"] == "22"
    assert params["ports[0].expose"] == "tcp"  # 非主埠不 expose http
    assert params["ports[1].name"] == "http"
    assert params["ports[1].containerPort"] == "3000"
    assert params["ports[1].expose"] == "http"  # chart IngressRoute 路由到主埠


def test_helm_parameters_ssh_only_service_raises():
    with pytest.raises(KubectlError, match="SSH"):
        _params(_spec(run_options={"ports": [22]}))


def test_helm_parameters_ssh_only_job_mode_ok():
    # job/cronjob 無對外 HTTP 需求 → 不報錯，全部 tcp
    params = _params(_spec(run_options={"ports": [22]}, mode="job"))
    assert params["ports[0].name"] == "port-22-tcp"
    assert params["ports[0].expose"] == "tcp"


def test_helm_parameters_explicit_primary_port():
    params = _params(_spec(run_options={"ports": [3000, 22], "primary_port": 3000}))
    assert params["ports[0].name"] == "http"
    assert params["ports[1].name"] == "port-22-tcp"


def test_helm_parameters_bo1_regressions():
    # dict port 原样透传（BO1：name/expose 依 dict）
    params = _params(_spec(run_options={"ports": [{"name": "n8n", "containerPort": 5678}]}))
    assert params["ports[0].name"] == "n8n"
    assert params["ports[0].expose"] == "http"
    # 空 ports + service → 預設 80/http（BO1 根因修正不变）
    params = _params(_spec(run_options={}))
    assert params["ports[0].containerPort"] == "80"
    assert params["ports[0].expose"] == "http"


# ---------------------------------------------------------------------------
# 5) schema：RunOptions.primary_port
# ---------------------------------------------------------------------------


def test_run_options_primary_port_field():
    assert RunOptions().primary_port is None
    ro = RunOptions(ports=[22, 3000], primary_port=3000)
    assert ro.model_dump()["primary_port"] == 3000
    # 向後兼容：旧 payload 無此欄位仍可解析
    assert RunOptions.model_validate({"ports": [80]}).primary_port is None


# ---------------------------------------------------------------------------
# 6) catalog router：動態解析接線（真实 enrich 路徑）
# ---------------------------------------------------------------------------


def test_catalog_template_endpoint_resolves_image_config(client, monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image", _fake_inspect())
    resp = client.get("/v1/catalog/templates/gitea")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ports_source"] == "image_config"
    assert body["resolved_ports"] == [{"port": 22, "protocol": "tcp"},
                                      {"port": 3000, "protocol": "tcp"}]
    assert body["primary_port"] == 3000  # 通用規則：不取 SSH 22
    assert body["ports_error"] is None
    # 静态 fallback 欄位保留（yaml 已修：222→22）
    assert body["ports"] == [{"port": 22, "protocol": "tcp", "description": "SSH"},
                             {"port": 3000, "protocol": "tcp"}]


def test_catalog_template_endpoint_marks_fallback_on_failure(client, monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image",
                        _fake_inspect(exc=RuntimeError("registry 错误 HTTP 401")))
    resp = client.get("/v1/catalog/templates/gitea")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ports_source"] == "template_fallback"
    assert body["ports_error"] and "401" in body["ports_error"]
    # fallback＝yaml 建議值，不明示原因也不默默用 80
    assert body["resolved_ports"] == body["ports"]


def test_catalog_list_endpoint_resolve_ports_toggle(client, monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image", _fake_inspect())
    # 預設 resolve_ports=true → 有解析欄位
    body = client.get("/v1/catalog/templates", params={"q": "gitea"}).json()
    assert body["count"] >= 1
    assert body["templates"][0]["ports_source"] == "image_config"
    # resolve_ports=false → 只回静态欄位（无 resolved_ports）
    body = client.get("/v1/catalog/templates",
                      params={"q": "gitea", "resolve_ports": "false"}).json()
    assert "resolved_ports" not in body["templates"][0]


def test_catalog_template_404_unchanged(client, monkeypatch):
    monkeypatch.setattr(image_registry, "inspect_image", _fake_inspect())
    assert client.get("/v1/catalog/templates/does-not-exist").status_code == 404


# ---------------------------------------------------------------------------
# 7) templates.yaml fallback 忠實度（BQ1 修訂後）
# ---------------------------------------------------------------------------


def test_templates_yaml_gitea_ports_fixed():
    catalog = get_catalog()
    gitea = catalog.get("gitea")
    assert gitea["image"] == "gitea/gitea:latest"
    # 222（host 端映射）已改为容器内真埠 22；3000 保留
    assert gitea["ports"] == [
        {"port": 22, "protocol": "tcp", "description": "SSH"},
        {"port": 3000, "protocol": "tcp"},
    ]


def test_templates_yaml_dead_references_replaced():
    catalog = get_catalog()
    # 死引用（404/401）已換成实測可解析的映像
    assert catalog.get("elasticsearch")["image"] == "elasticsearch:8.19.26"
    assert catalog.get("kafka")["image"] == "bitnamilegacy/kafka:4.0.0-debian-12-r10"
    assert catalog.get("minio")["image"] == "bitnamilegacy/minio:latest"


def test_templates_yaml_all_ports_valid():
    catalog = get_catalog()
    for t in catalog.search(""):
        assert t["ports"], f"{t['id']} 缺少 ports"
        for p in t["ports"]:
            assert isinstance(p["port"], int) and 1 <= p["port"] <= 65535


# ---------------------------------------------------------------------------
# 8) 前端 ↔ 後端規則 parity（防止 drift）
# ---------------------------------------------------------------------------


def test_frontend_port_policy_parity():
    ts_path = Path(__file__).resolve().parents[2] / "frontend/lib/port-policy.ts"
    assert ts_path.exists(), "前端 port-policy.ts 不存在"
    ts = ts_path.read_text()
    m = re.search(r"HTTP_PRIMARY_CANDIDATES: readonly number\[\] = \[([^\]]*)\]", ts)
    assert m, "找不到 HTTP_PRIMARY_CANDIDATES"
    ts_candidates = tuple(int(x) for x in re.findall(r"\d+", m.group(1)))
    assert ts_candidates == HTTP_PRIMARY_CANDIDATES
    m = re.search(r"SSH_PORTS: readonly number\[\] = \[([^\]]*)\]", ts)
    assert m, "找不到 SSH_PORTS"
    ts_ssh = frozenset(int(x) for x in re.findall(r"\d+", m.group(1)))
    assert ts_ssh == SSH_PORTS
