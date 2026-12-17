"""Health check + route inventory (task 1.31 DoD)."""
from app.main import app


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"


def _route_pairs():
    """Collect (path, method) pairs from the OpenAPI schema."""
    schema = app.openapi()
    pairs = set()
    for path, methods in schema.get("paths", {}).items():
        for method in methods:
            if method.lower() in {"get", "post", "put", "patch", "delete"}:
                pairs.add((path, method.upper()))
    return pairs


def test_at_least_ten_routes():
    pairs = _route_pairs()
    assert len(pairs) >= 10, f"only {len(pairs)} routes: {sorted(pairs)}"


def test_expected_api_surface():
    paths = {p for p, _ in _route_pairs()}
    expected = {
        "/health",
        "/v1/tenants",
        "/v1/apps",
        "/v1/catalog/search",
        "/v1/registries",
        "/v1/subdomains/check/{label}",
        "/v1/billing/balance",
        "/v1/abuse/reports",
        "/v1/admin/audit-logs",
    }
    missing = expected - paths
    assert not missing, f"missing routes: {missing}"
