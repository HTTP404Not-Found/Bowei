"""工作包 DF1：部署流程系統性缺口修復的回歸測試（2026-12-18）。

覆蓋：
1. DC1：``_summarize_buildkit_failure`` —
   a. DC1 實務情境（build log 前端＋尾端 push denied）：舊 ``[:300]`` 切掉真錯誤，
      新實作摘要必須含 ``failed to push``／``denied``／``token has expired``。
   b. 無錯誤行 → 保留尾端（buildkit 總結在最後）。
   c. 錯誤行去重＋上限（≤5 行、≤limit 字元）。
   d. 空輸出 → 明確提示。
2. DC1：``_mirror_via_buildkit`` rc!=0 → ``ImageUnavailableError`` 訊息含 push 錯誤行；
   rc=0 成功路徑仍正確解析 digest（確認 helper 不影響正常流程）。
3. DD1（VAP tenant-image-source）：政策檔同時含 ns 物件名與 label username 兩個
   tenants/ 分支（純文字斷言；集群行為見 hwyuan-gitops/tests/vap/run-vap-tests.sh
   S5b/S5c，10/10 通過）。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services import image_mirror
from app.services.image_mirror import (
    ImageUnavailableError,
    _summarize_buildkit_failure,
)

# DC1 實務 stderr 形状：前端是無聊的 build log，真錯誤（denied）在最後一行。
# 舊 [:300] 只切到前端中段（#3 [internal] load .dockerignore），真錯誤全被切掉。
_DC1_PUSH_LINE = (
    "rpc error: code = Unknown desc = failed to push "
    "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nextcloud:latest: "
    "denied: Your authorization token has expired. Reauthenticate and try again."
)


def _dc1_style_stderr() -> str:
    lines = [f"#0 preparing buildkit session step {i}" for i in range(30)]
    lines += [
        "#3 [internal] load .dockerignore",
        "#4 [internal] load metadata for docker.io/library/nextcloud:latest",
        "#5 [1/1] FROM docker.io/library/nextcloud:latest",
        "#6 exporting manifest to registry",
        _DC1_PUSH_LINE,
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- DC1 摘要 helper


def test_summarize_dc1_push_error_survives():
    """DC1 回歸：摘要必須含真錯誤行，而不是 build log 中段。"""
    summary = _summarize_buildkit_failure(_dc1_style_stderr(), "")
    assert "failed to push" in summary
    assert "denied" in summary
    assert "token has expired" in summary
    assert len(summary) <= 600
    # 舊實作 [:300] 的反面驗證：前端噪音不該是摘要主體
    assert "#0 preparing buildkit session" not in summary


def test_summarize_no_error_lines_keeps_tail():
    """無錯誤行 → 保留尾端（buildkit 的總結在最後）。"""
    text = "\n".join(f"padding line number {i}" for i in range(80))
    summary = _summarize_buildkit_failure("", text)
    assert summary.endswith("padding line number 79")
    assert len(summary) <= 600


def test_summarize_dedup_and_line_cap():
    """錯誤行去重＋最多 5 行。"""
    err = "\n".join(["ERROR: same failure"] * 10 + ["failed to push x: denied: boom"])
    summary = _summarize_buildkit_failure(err, "")
    assert summary.count("same failure") == 1
    assert summary.count(" | ") == 1  # 去重後共 2 行
    assert "denied" in summary


def test_summarize_empty():
    assert _summarize_buildkit_failure(None, None) == "（buildctl 無輸出）"
    assert _summarize_buildkit_failure("", "   ") == "（buildctl 無輸出）"


def test_summarize_limit_respected():
    """limit 參數生效（digest 解析路徑用 limit=300）。"""
    err = "\n".join([f"ERROR: unique failure line {i}" for i in range(20)])
    summary = _summarize_buildkit_failure(err, "", limit=120)
    assert len(summary) <= 120


# ------------------------------------------------- DC1 _mirror_via_buildkit 整合


def _fake_runner(build_rc: int, build_err: str, build_out: str = ""):
    """模拟 kubectl exec buildkitd：get pods 回 pod 名；exec 回指定 rc/out/err。"""

    def runner(cmd, env, timeout):
        if "get" in cmd:  # kubectl get pods → _find_buildkit_pod
            return 0, "buildkitd-0", ""
        return build_rc, build_out, build_err

    return runner


def test_mirror_via_buildkit_error_message_contains_push_error():
    """rc!=0 → 錯誤訊息含 push 錯誤行（DC1 audit 可診斷性回歸）。"""
    with pytest.raises(ImageUnavailableError) as ei:
        image_mirror._mirror_via_buildkit(
            "docker.io/library/nextcloud@sha256:" + "a" * 64,
            "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nextcloud:latest",
            runner=_fake_runner(1, _dc1_style_stderr()),
        )
    msg = str(ei.value)
    assert "buildkit 鏡像失敗" in msg
    assert "failed to push" in msg
    assert "denied" in msg


def test_mirror_via_buildkit_success_still_parses_digest():
    """成功路徑不受 helper 影響：仍解析 meta.json digest。"""
    digest = "sha256:" + "b" * 64
    out = f'{{"containerimage.digest":"{digest}"}}\n'
    result = image_mirror._mirror_via_buildkit(
        "docker.io/library/nginx@sha256:" + "a" * 64,
        "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx:latest",
        runner=_fake_runner(0, "", out),
    )
    assert result == digest


def test_mirror_via_buildkit_no_digest_falls_back_to_tail():
    """rc=0 但無 digest → 摘要保留尾端而非前端。"""
    with pytest.raises(ImageUnavailableError) as ei:
        image_mirror._mirror_via_buildkit(
            "docker.io/library/nginx@sha256:" + "a" * 64,
            "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx:latest",
            runner=_fake_runner(0, "", "no digest here, but a long trailing message " * 10),
        )
    assert "無法從 buildctl 輸出解析" in str(ei.value)
    assert "trailing message" in str(ei.value)


# ------------------------------------------------------- DD1 VAP 政策文字斷言


def test_vap_accepts_namespace_object_name_and_label():
    """DD1：VAP 政策檔必須同時含兩個 tenants/ 分支（ns 物件名＋label username）。"""
    vap_path = Path("/home/ubuntu/hwyuan/hwyuan-gitops/policies/vap/tenant-image-source.yaml")
    if not vap_path.exists():
        pytest.skip("hwyuan-gitops 不在本機")
    src = vap_path.read_text(encoding="utf-8")
    assert "variables.tenantNs" in src, "缺 tenantNs（ns 物件名）分支"
    assert "namespaceObject.metadata.name" in src
    assert "variables.tenant" in src, "缺 label username 分支（前向兼容）"
    # build 實際落點（tenants/t-<username>/）必須被允許：tenantNs 分支存在即可達
    assert src.count("/tenants/") >= 2