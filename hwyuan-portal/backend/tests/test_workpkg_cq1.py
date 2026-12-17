"""工作包 CQ1：GitHub subdirectory URL（/tree/<ref>/<path>）支援。

背景：使用者直接貼瀏覽器網址列的
``https://github.com/<org>/<repo>/tree/main/docker`` 會被旧版
``validate_repo_url`` 以 400 拒（只收 repo 根 URL）。本包：

1. ``parse_github_repo_url``：解析 repo 根＋ref＋子目錄（純字串、零網路）。
2. ``validate_repo_url`` 放寬：接受 ``/tree/<ref>[/<path>]`` 型態。
3. ``register_build`` 正規化：repo_url 存 repo 根、ref 取 URL（明確給值優先）、
   context／dockerfile 依子目錄慣例推導（末段 docker → dockerfile=<subpath>/Dockerfile、
   context=repo 根；其他子目錄 → context=子目錄）。
4. buildkit executor 對正規化後的 job 通過 ``_validate`` 且腳本帶對
   ``--opt filename=``／context 路徑。
"""
from __future__ import annotations

import pytest

from app.models import BuildJob
from app.services import builds as build_svc
from app.services.buildkit_executor import BuildkitExecutor

HDRS = {"X-Test-Sub": "test-sub-alice"}

# 使用者实际踩坑的 URL（CQ1 報告來源）。
REAL_URL = "https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io/tree/main/docker"


# ---------- 1. parse_github_repo_url ----------

def test_parse_repo_root():
    p = build_svc.parse_github_repo_url("https://github.com/acme/site")
    assert p == build_svc.ParsedRepoUrl("https://github.com/acme/site", None, None)


def test_parse_repo_root_git_and_trailing_slash():
    for url in ("https://github.com/acme/site.git", "https://github.com/acme/site/",
                "https://github.com/acme/site.git/"):
        p = build_svc.parse_github_repo_url(url)
        assert p is not None
        assert p.repo_url in ("https://github.com/acme/site", "https://github.com/acme/site.git")
        assert p.ref is None and p.subpath is None


def test_parse_tree_url_real_case():
    p = build_svc.parse_github_repo_url(REAL_URL)
    assert p is not None
    assert p.repo_url == "https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io"
    assert p.ref == "main"
    assert p.subpath == "docker"


def test_parse_tree_url_variants():
    p = build_svc.parse_github_repo_url("https://github.com/acme/site/tree/v1.2.3")
    assert (p.repo_url, p.ref, p.subpath) == ("https://github.com/acme/site", "v1.2.3", None)
    p = build_svc.parse_github_repo_url("https://github.com/acme/site/tree/develop/apps/web")
    assert (p.ref, p.subpath) == ("develop", "apps/web")
    p = build_svc.parse_github_repo_url("https://github.com/acme/site.git/tree/main/docker/")
    assert (p.repo_url, p.ref, p.subpath) == ("https://github.com/acme/site.git", "main", "docker")


@pytest.mark.parametrize("bad", [
    "",
    "http://github.com/acme/site",
    "https://gitlab.com/acme/site",
    "https://github.com/acme",
    "git@github.com:acme/site.git",
    "file:///etc/passwd",
    "https://github.com/acme/site/tree/",          # ref 空
    "https://github.com/acme/site/tree",           # 無 ref 段
    "https://github.com/acme/site/tree/main/../etc",  # 路徑 traversal
    "https://github.com/acme/site/tree/../etc",
    "https://github.com/acme/site/tree/main/a b",  # 空白
    "https://github.com/acme/site/tree/main/%2e%2e",
])
def test_parse_rejects_bad(bad):
    assert build_svc.parse_github_repo_url(bad) is None
    assert build_svc.validate_repo_url(bad) is not None


def test_validate_accepts_tree_urls():
    for ok in [
        "https://github.com/acme/site",
        "https://github.com/acme/site.git",
        REAL_URL,
        "https://github.com/acme/site/tree/main",
        "https://github.com/acme/site/tree/feature/x/y",
    ]:
        assert build_svc.validate_repo_url(ok) is None, ok


# ---------- 2. register_build 正規化（走 API） ----------

@pytest.fixture(autouse=True)
def _reset_runner():
    yield
    build_svc.set_build_runner(None)


def test_register_tree_url_docker_subdir_normalizes(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": REAL_URL, "image_name": "site"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    # repo_url 正規化為 repo 根（git clone 才可吃）
    assert body["repo_url"] == "https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io"
    # ref 自 URL 推導
    assert body["repo_ref"] == "main"
    # 末段 docker → Dockerfile 在 docker/Dockerfile、context 為 repo 根
    assert body["context"] == "."
    assert body["dockerfile"] == "docker/Dockerfile"
    assert body["status"] == "queued"


def test_register_tree_url_other_subdir_becomes_context(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site/tree/develop/apps/web"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["repo_url"] == "https://github.com/acme/site"
    assert body["repo_ref"] == "develop"
    assert body["context"] == "apps/web"
    assert body["dockerfile"] is None


def test_register_tree_url_ref_only(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site/tree/v2.1.0"},
        headers=HDRS,
    )
    body = resp.json()
    assert body["repo_ref"] == "v2.1.0"
    assert body["context"] == "."
    assert body["dockerfile"] is None


def test_register_explicit_fields_win_over_url(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={
            "repo_url": REAL_URL,
            "repo_ref": "release",
            "context": "custom-dir",
            "dockerfile": "custom-dir/Custom.dockerfile",
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["repo_url"] == "https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io"
    assert body["repo_ref"] == "release"
    assert body["context"] == "custom-dir"
    assert body["dockerfile"] == "custom-dir/Custom.dockerfile"


def test_register_plain_url_unchanged(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site.git"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["repo_url"] == "https://github.com/acme/site.git"
    assert body["repo_ref"] == "main"
    assert body["context"] == "."
    assert body["dockerfile"] is None


def test_register_tree_url_empty_ref_rejected(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site/tree/"},
        headers=HDRS,
    )
    assert resp.status_code == 400
    assert "tree" in resp.json()["detail"]


# ---------- 3. executor 對正規化 job 的接線 ----------

def _job(**kw) -> BuildJob:
    base = dict(
        id="a" * 32,
        tenant_id="t1",
        repo_url="https://github.com/acme/site",
        repo_ref="main",
        context=".",
        dockerfile=None,
        image_name="app",
    )
    base.update(kw)
    return BuildJob(**base)


def test_executor_validate_passes_normalized_tree_job():
    ex = BuildkitExecutor()
    # register_build 正規化後的形態：repo 根＋dockerfile 子路徑 → 通過白名單
    ex._validate(_job(repo_url="https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io",
                      dockerfile="docker/Dockerfile"))
    # validate 放寬後 tree URL 也過 _validate；但 build_script 會防御性
    # 正規化 clone URL（見下）——git clone 不吃 /tree/ 路徑。
    ex._validate(_job(repo_url=REAL_URL))


def test_executor_script_normalizes_tree_url_clone():
    ex = BuildkitExecutor()
    # 旧／外來 job：repo_url 仍是 /tree/ URL、repo_ref 空 → clone 用 repo 根、
    # ref 自 URL 推導。
    script = ex.build_script(_job(repo_url=REAL_URL, repo_ref=""), "tenants-x")
    assert "git clone --quiet --depth 1 --branch main https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io " in script
    assert "/tree/" not in script.split("git clone")[1].split("\n")[0]


def test_executor_script_uses_dockerfile_and_root_context():
    ex = BuildkitExecutor()
    script = ex.build_script(
        _job(repo_url="https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io",
             dockerfile="docker/Dockerfile"),
        "tenants-x",
    )
    # clone repo 根（不帶 /tree/）
    assert "git clone --quiet --depth 1 --branch main https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io" in script
    # context＝repo 根、dockerfile 子路徑進 --opt filename
    assert "--local context=$W/src --local dockerfile=$W/src --opt filename=docker/Dockerfile" in script
    # 前測檢查 docker/Dockerfile 存在
    assert "[ ! -f docker/Dockerfile ]" in script


def test_executor_script_subdir_context():
    ex = BuildkitExecutor()
    script = ex.build_script(_job(context="apps/web"), "tenants-x")
    assert "cd $W/src/apps/web" in script
    assert "--local context=$W/src/apps/web" in script
    assert "[ ! -f Dockerfile ]" in script