"""WORKPKG-PR3 測試：ArgoCD Application apply 後主動硬刷新（DF1 §4 缺口 1）。

根因：chart 更新推送後 repo-server 可能以旧 revision 快取算繪新 Application
→ helm template 對旧 schema 失敗 → ComparisonError、app 卡 error（df1-nginx
首測）。DF1 實測設 ``argocd.argoproj.io/refresh=hard`` 立即恢复。修法：
``KubectlArgoCDClient.apply`` 在 apply 成功後发出「先移除再設定」兩次
annotate（同值 overwrite 不產生變更事件，故必须移除重設才会重觸發）。

全部離線（FakeRunner），零集群呼叫、零網路請求。
"""
from __future__ import annotations

import pytest

from app.services.app_reconciler import AppSpec
from app.services.argocd_kubectl import (
    HARD_REFRESH_VALUE,
    REFRESH_ANNOTATION,
    KubectlArgoCDClient,
    KubectlError,
)


class FakeRunner:
    """記錄 (argv, stdin) 並回傳预设 (rc, out, err) 的 kubectl runner。"""

    def __init__(self, rc: int = 0, out: str = "", err: str = ""):
        self.rc = rc
        self.out = out
        self.err = err
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        return self.rc, self.out, self.err


class FailAnnotateRunner(FakeRunner):
    """apply 成功、annotate 失敗（模拟 RBAC/集群例外）。"""

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        if "annotate" in argv:
            return 1, "", "Error from server (Forbidden): applications.argoproj.io is forbidden"
        return 0, "", ""


def _client(runner, **kw) -> KubectlArgoCDClient:
    return KubectlArgoCDClient(
        runner=runner,
        repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
        **kw,
    )


def _spec(name: str = "alice--web") -> AppSpec:
    return AppSpec(name=name, image="nginx:1.27", replicas=1,
                   values={"os": "linux"})


# ---------------------------------------------------------------------------
# apply → 硬刷新链
# ---------------------------------------------------------------------------


def test_apply_issues_hard_refresh_after_apply():
    runner = FakeRunner()
    _client(runner).apply(_spec())
    argvs = [c[0] for c in runner.calls]
    assert len(argvs) == 3  # apply＋移除 annotation＋設定 annotation
    assert argvs[0][1] == "apply"
    # 先移除再設定：annotation 已是同值時直接 overwrite 不会重觸發
    assert argvs[1][1] == "annotate"
    assert f"{REFRESH_ANNOTATION}-" in argvs[1]
    assert argvs[2][1] == "annotate"
    assert f"{REFRESH_ANNOTATION}={HARD_REFRESH_VALUE}" in argvs[2]
    # 两次 annotate 都對正確資源＋namespace，且帶 --overwrite
    for argv in argvs[1:]:
        assert "application.argoproj.io/alice--web" in argv
        assert argv[argv.index("-n") + 1] == "argocd"
        assert "--overwrite" in argv


def test_apply_uses_configured_namespace():
    runner = FakeRunner()
    _client(runner, namespace="argocd-custom").apply(_spec("bob--api"))
    for argv in [c[0] for c in runner.calls][1:]:
        assert argv[argv.index("-n") + 1] == "argocd-custom"
        assert "application.argoproj.io/bob--api" in argv


def test_apply_dry_run_skips_hard_refresh():
    runner = FakeRunner()
    _client(runner, dry_run=True).apply(_spec())
    assert len(runner.calls) == 1  # 仅 apply --dry-run=server，無 annotate
    assert "--dry-run=server" in runner.calls[0][0]


def test_hard_refresh_failure_raises_kubectl_error():
    runner = FailAnnotateRunner()
    with pytest.raises(KubectlError, match="hard-refresh"):
        _client(runner).apply(_spec())
    # apply 本身已发出（失敗點在刷新，非 apply）
    assert runner.calls[0][0][1] == "apply"


def test_delete_does_not_annotate():
    runner = FakeRunner()
    _client(runner).delete("alice--web")
    assert len(runner.calls) == 1
    assert runner.calls[0][0][1] == "delete"
    assert "application.argoproj.io/alice--web" in runner.calls[0][0]


def test_hard_refresh_standalone_is_idempotent_remove_then_add():
    runner = FakeRunner()
    _client(runner).hard_refresh("carol--db")
    argvs = [c[0] for c in runner.calls]
    assert len(argvs) == 2
    assert f"{REFRESH_ANNOTATION}-" in argvs[0]
    assert f"{REFRESH_ANNOTATION}=hard" in argvs[1]
    assert "application.argoproj.io/carol--db" in argvs[0]


def test_constants_match_argocd_convention():
    # ArgoCD 慣例：annotation 鍵／硬刷新值不可改名（controller 认死字面）
    assert REFRESH_ANNOTATION == "argocd.argoproj.io/refresh"
    assert HARD_REFRESH_VALUE == "hard"

import json  # noqa: E402


def test_apply_creates_missing_tenant_namespace():
    """新租戶的第一個應用：namespace 不存在時先建立（帶 tenant／tier 標籤），再 apply。"""
    from app.services.argocd_kubectl import KubectlArgoCDClient
    from app.services.app_reconciler import AppSpec

    calls = []

    def runner(argv, stdin):
        calls.append(argv)
        if argv[1:3] == ["get", "namespace"]:
            return 1, "", "NotFound"
        return 0, "", ""

    c = KubectlArgoCDClient(
        runner=runner, repo_url="ssh://x/y.git", chart_path="charts/generic-app", ensure_namespace=True
    )
    c.apply(AppSpec(name="newuser--cloud", image="nginx", replicas=1, values={"namespace": "t-newuser"}))
    applies = [(a, i) for i, a in enumerate(calls) if a[1] == "apply"]
    assert len(applies) == 2  # 先 Namespace，再 Application
    assert c.calls[applies[0][1]][1] is not None
    ns_manifest = json.loads(c.calls[applies[0][1]][1])
    assert ns_manifest["kind"] == "Namespace" and ns_manifest["metadata"]["name"] == "t-newuser"
    assert ns_manifest["metadata"]["labels"]["platform.hwyuan.uk/tenant"] == "newuser"
    assert json.loads(c.calls[applies[1][1]][1])["kind"] == "Application"
