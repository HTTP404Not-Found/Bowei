"""WORKPKG-CF1 測試：Docker Hub 別名正規化＋mirror digest 按鍵解析＋短名建議。

覆蓋：
1. ``parse_image_ref``：docker.io／index.docker.io／registry.hub.docker.com →
   registry-1.docker.io；單段 repo 補 library/；ghcr.io／localhost 不受影響。
2. ``_mirror_via_buildkit``：buildctl metadata 中 containerimage.config 排在
   containerimage.digest 之前時，必須回傳 digest（manifest）而非 config blob。
3. ``image_suggest``：同名查詢建議（n8n → n8nio/n8n）、停用／非 Docker Hub／
   搜尋失敗時降級為空。
4. 路由層：404／401 detail 附加「你是不是要找：…」；建議关闭時維持原文案。
5. ``ensure_ecr_image_for``：無法解析錯誤訊息附建議。

全部離線：search client 以 monkeypatch 注入，零真實網路。
"""

from __future__ import annotations

import pytest

from app.services import image_mirror, image_registry, image_suggest

HDRS = {"X-Test-Sub": "test-sub-alice"}

ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
CONFIG_DIGEST = "sha256:" + "a" * 64
MANIFEST_DIGEST = "sha256:" + "b" * 64

# 模擬 Docker Hub search "n8n" 的真實結果（2026-12 實測）
HUB_RESULTS = [
    {"repo": "n8nio/n8n", "star_count": 1396, "pull_count": 301409952,
     "is_official": False},
    {"repo": "mcp/n8n", "star_count": 26, "pull_count": 50000,
     "is_official": False},
    {"repo": "vulhub/n8n", "star_count": 1, "pull_count": 1000,
     "is_official": False},
]


class FakeSearchClient:
    def __init__(self, results, exc=None):
        self._results = results
        self._exc = exc
        self.queries: list[str] = []

    def search(self, query, limit=None, use_cache=True):
        self.queries.append(query)
        if self._exc is not None:
            raise self._exc
        return {"query": query, "results": self._results, "cached": False}


class FakeMirrorRunner:
    """image_mirror runner 協定：回 (rc, out, err) tuple。"""

    def __init__(self, meta_out):
        self.meta_out = meta_out
        self.cmds: list[list[str]] = []

    def __call__(self, argv, stdin=None, timeout=None):
        self.cmds.append(list(argv))
        if "get" in argv and "pods" in argv:
            return 0, "buildkitd-0\n", ""
        return 0, self.meta_out, ""


# ---------- 1. parse_image_ref：Docker Hub 別名正規化 ----------

def test_parse_dockerio_library_normalized():
    assert image_registry.parse_image_ref("docker.io/library/n8n:latest") == (
        "registry-1.docker.io", "library/n8n", "latest", None)


def test_parse_dockerio_single_segment_gets_library_prefix():
    assert image_registry.parse_image_ref("docker.io/n8n") == (
        "registry-1.docker.io", "library/n8n", "latest", None)


def test_parse_index_dockerio_normalized():
    host, repo, tag, digest = image_registry.parse_image_ref(
        "index.docker.io/n8nio/n8n:1.5")
    assert (host, repo, tag, digest) == (
        "registry-1.docker.io", "n8nio/n8n", "1.5", None)


def test_parse_registry_hub_docker_com_normalized():
    host, repo, _, _ = image_registry.parse_image_ref(
        "registry.hub.docker.com/library/nginx")
    assert (host, repo) == ("registry-1.docker.io", "library/nginx")


def test_parse_other_registry_untouched():
    assert image_registry.parse_image_ref("ghcr.io/foo/bar:1.0") == (
        "ghcr.io", "foo/bar", "1.0", None)
    assert image_registry.parse_image_ref("localhost:5000/x") == (
        "localhost:5000", "x", "latest", None)


def test_parse_bare_shortname_unchanged():
    assert image_registry.parse_image_ref("n8n") == (
        "registry-1.docker.io", "library/n8n", "latest", None)


# ---------- 2. _mirror_via_buildkit：digest 按鍵解析 ----------

def test_mirror_prefers_digest_key_over_config_key():
    # 真實 buildctl metadata：config 排在 digest 之前（CF1 根因）
    meta = ('{"containerimage.config":"' + CONFIG_DIGEST +
            '","containerimage.digest":"' + MANIFEST_DIGEST + '"}')
    runner = FakeMirrorRunner(meta)
    out = image_mirror._mirror_via_buildkit(
        f"registry-1.docker.io/library/n8n@{MANIFEST_DIGEST}",
        f"{ECR}/docker-hub/library-n8n:latest",
        runner=runner,
    )
    assert out == MANIFEST_DIGEST  # 旧 code 會抓到 CONFIG_DIGEST


def test_mirror_digest_only_meta():
    meta = '{"containerimage.digest":"' + MANIFEST_DIGEST + '"}'
    out = image_mirror._mirror_via_buildkit(
        f"registry-1.docker.io/library/n8n@{MANIFEST_DIGEST}",
        f"{ECR}/docker-hub/library-n8n:latest",
        runner=FakeMirrorRunner(meta),
    )
    assert out == MANIFEST_DIGEST


def test_mirror_missing_digest_key_raises():
    meta = '{"containerimage.config":"' + CONFIG_DIGEST + '"}'
    with pytest.raises(image_mirror.ImageUnavailableError,
                       match="containerimage.digest"):
        image_mirror._mirror_via_buildkit(
            f"registry-1.docker.io/library/n8n@{MANIFEST_DIGEST}",
            f"{ECR}/docker-hub/library-n8n:latest",
            runner=FakeMirrorRunner(meta),
        )


# ---------- 3. image_suggest：查詢式建議 ----------

def test_suggest_n8n_recommends_n8nio(monkeypatch):
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    fake = FakeSearchClient(HUB_RESULTS)
    monkeypatch.setattr(image_suggest, "_get_search_client", lambda: fake)
    repos = image_suggest.suggest_for("n8n")
    assert repos[0] == "n8nio/n8n"          # star 最多者排第一
    assert fake.queries == ["n8n"]          # 查詢關鍵字＝短名末段
    hint = image_suggest.suggestion_hint("docker.io/library/n8n:latest")
    assert "你是不是要找：n8nio/n8n" in hint


def test_suggest_disabled_returns_empty(monkeypatch):
    # conftest autouse 預設 0；明確再設一次以凸顯开关
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "0")
    fake = FakeSearchClient(HUB_RESULTS)
    monkeypatch.setattr(image_suggest, "_get_search_client", lambda: fake)
    assert image_suggest.suggest_for("n8n") == []
    assert image_suggest.suggestion_hint("n8n") == ""
    assert fake.queries == []               # 停用時完全不查


def test_suggest_non_dockerhub_skipped(monkeypatch):
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    fake = FakeSearchClient(HUB_RESULTS)
    monkeypatch.setattr(image_suggest, "_get_search_client", lambda: fake)
    assert image_suggest.suggest_for("ghcr.io/foo/bar") == []
    assert fake.queries == []


def test_suggest_search_failure_degrades_empty(monkeypatch):
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    fake = FakeSearchClient([], exc=RuntimeError("hub down"))
    monkeypatch.setattr(image_suggest, "_get_search_client", lambda: fake)
    assert image_suggest.suggest_for("n8n") == []
    assert image_suggest.suggestion_hint("n8n") == ""


def test_suggest_excludes_tried_repo(monkeypatch):
    # 使用者已輸入 n8nio/n8n 但失敗 → 不該「建議」同一個
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    fake = FakeSearchClient(HUB_RESULTS)
    monkeypatch.setattr(image_suggest, "_get_search_client", lambda: fake)
    repos = image_suggest.suggest_for("n8nio/n8n")
    assert "n8nio/n8n" not in repos


# ---------- 4. 路由層：detail 附建議 ----------

def _boom_upstream(status):
    def boom(ref, **kw):
        raise image_registry.RegistryUpstreamError(status, "denied")
    return boom


def test_inspect_401_detail_includes_suggestion(client, monkeypatch):
    from app.routers import images as images_router
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    monkeypatch.setattr(images_router.image_registry, "inspect_image",
                        _boom_upstream(401))
    monkeypatch.setattr(image_suggest, "_get_search_client",
                        lambda: FakeSearchClient(HUB_RESULTS))
    resp = client.post("/v1/images/inspect", json={"image": "n8n"},
                       headers=HDRS)
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert "找不到映像或需登入" in detail       # 原文案保留
    assert "你是不是要找：n8nio/n8n" in detail  # CF1 新增建議


def test_inspect_404_detail_includes_suggestion(client, monkeypatch):
    from app.routers import images as images_router
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    monkeypatch.setattr(images_router.image_registry, "inspect_image",
                        _boom_upstream(404))
    monkeypatch.setattr(image_suggest, "_get_search_client",
                        lambda: FakeSearchClient(HUB_RESULTS))
    resp = client.post("/v1/images/inspect", json={"image": "n8n"},
                       headers=HDRS)
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert "找不到映像" in detail
    assert "你是不是要找：n8nio/n8n" in detail


def test_inspect_detail_unchanged_when_suggest_off(client, monkeypatch):
    # 建议关闭（conftest autouse 預設）→ detail 與 CF1 前完全一致
    from app.routers import images as images_router
    monkeypatch.setattr(images_router.image_registry, "inspect_image",
                        _boom_upstream(401))
    resp = client.post("/v1/images/inspect", json={"image": "n8n"},
                       headers=HDRS)
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert "你是不是要找" not in detail


# ---------- 5. ensure_ecr_image_for：錯誤訊息附建議 ----------

def test_ensure_ecr_image_for_error_includes_hint(monkeypatch):
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "1")
    monkeypatch.setattr(image_registry, "inspect_image", _boom_upstream(401))
    monkeypatch.setattr(image_suggest, "_get_search_client",
                        lambda: FakeSearchClient(HUB_RESULTS))
    with pytest.raises(image_mirror.ImageUnavailableError) as ei:
        image_mirror.ensure_ecr_image_for(None, "t1", "n8n",
                                          audit_target="app1")
    msg = str(ei.value)
    assert "無法解析" in msg
    assert "你是不是要找：n8nio/n8n" in msg