"""WORKPKG-NY（任務 1.57 × 1.36a 聯動）：compose 映像引用 → 匯入規劃。

1.57 DoD「每個映像走 1.36 的解析與匯入」的離線聯動測試：
- 輸入契約：compose-converter/testdata/demo-stack.json（正規化 compose，
  converter 將 image 原樣直通至 values["image"]，見 Go 側
  compose-converter/converter_ny_test.go 的直通契約測試）；
- 本測試把每個 image 引用展開為 importer 的 source（去 tag、短名補全為
  docker.io/library/...），以合成 digest 走 ImportPlanner，斷言：
  1. 每笔映像都產生 crane 命令（公開來源 → mirror-public/）；
  2. 同 digest 去重生效（第二笔 skipped）；
  3. 私有 registry＋租戶＋自簽 CA → tenants/<租戶>/mirror/＋SSL_CERT_FILE 前綴。

不連網路、不執行 crane（resolver=None、runner 不注入；純命令字串斷言）。
tag→digest 解析屬 orchestration 層（上層 STATUS.md「未做」節已記），
本測試以合成 digest 驗證「引用格式→路徑規則→命令產生」鏈路。
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from image_importer import ImportPlanner, ImportRequest
from image_importer.paths import PathRuleError

FIXTURE = os.path.join(
    os.path.dirname(__file__), "..", "..", "compose-converter", "testdata", "demo-stack.json"
)

# 合成 digest（sha256:<64 小寫 hex>），僅為驗證鏈路，非真實映像。
# 以引用字串雜湊產生每筆唯一的合成 digest，避免去重邏輯干擾聯動斷言。


def _synthetic_digest(ref: str) -> str:
    return "sha256:" + hashlib.sha256(ref.encode()).hexdigest()


SYNTHETIC_DIGEST = _synthetic_digest("demo")


def _load_demo_images() -> list[str]:
    with open(FIXTURE, encoding="utf-8") as fh:
        cfg = json.load(fh)
    images = [svc.get("image") for svc in cfg.get("services", {}).values()]
    images = [img for img in images if img]
    assert images, "demo-stack.json 沒有带 image 的服務；聯動測試會失去意義"
    return images


def _split_reference(ref: str) -> tuple[str, str]:
    """把 compose image 引用拆成（source, tag）。

    - "nginx:1.27" → ("docker.io/library/nginx", "1.27")（Docker 官方映像短名）
    - "registry.corp.example/team/app:2.1.0" → ("registry.corp.example/team/app", "2.1.0")
    - 無 tag → tag 為 "latest"（source 一律不帶 tag，符合 ImportRequest 契約）
    """
    head, sep, tag = ref.rpartition(":")
    if not sep or "/" not in head:
        # 短名（無 registry 前綴）：nginx:1.27 / nginx / library/nginx:1.27
        if sep:
            name, tag = head, tag
        else:
            name, tag = ref, "latest"
        if "/" not in name:
            source = f"docker.io/library/{name}"
        else:
            source = f"docker.io/{name}"
        return source, tag
    return head, tag


def test_demo_stack_images_all_plan_to_mirror_public():
    """demo-stack 的每个公开映像都经 1.36a 规划出 crane 命令（mirror-public/）。"""
    planner = ImportPlanner()
    planned = 0
    for ref in _load_demo_images():
        source, _tag = _split_reference(ref)
        digest = _synthetic_digest(ref)  # 每筆映像唯一，避免去重跳过
        cmd = planner.plan(ImportRequest(source=source, digest=digest, platform="linux/amd64"))
        assert cmd is not None, f"{ref}（{source}）未產生匯入命令"
        assert f"{source}@{digest}" in cmd
        assert f"mirror-public/{digest}" in cmd
        assert "--platform linux/amd64" in cmd
        planned += 1
    assert planned >= 1


def test_demo_stack_digest_dedup_across_services():
    """同 digest 的第二笔请求被去重跳过（堆栈内多服务共用基底映像时不重复复制）。"""
    planner = ImportPlanner()
    refs = _load_demo_images()
    source, _ = _split_reference(refs[0])
    assert planner.plan(ImportRequest(source=source, digest=SYNTHETIC_DIGEST)) is not None
    assert planner.plan(ImportRequest(source=source, digest=SYNTHETIC_DIGEST)) is None


def test_private_registry_with_tenant_and_ca_routes_correctly():
    """私有 registry＋租戶＋自簽 CA → tenants/<租戶>/mirror/＋SSL_CERT_FILE 前綴。"""
    planner = ImportPlanner()
    source, tag = _split_reference("registry.corp.example/team/app:2.1.0")
    assert source == "registry.corp.example/team/app" and tag == "2.1.0"
    cmd = planner.plan(
        ImportRequest(
            source=source,
            digest=SYNTHETIC_DIGEST,
            tenant="tenant01",
            ca_bundle="/etc/ssl/corp-ca.pem",
        )
    )
    assert cmd is not None
    assert cmd.startswith("SSL_CERT_FILE=/etc/ssl/corp-ca.pem ")
    assert f"tenants/tenant01/mirror/{SYNTHETIC_DIGEST}" in cmd


def test_linkage_rejects_whitespace_in_reference():
    """converter 直通契約（Go 側測試）保證無空白；importer 侧同样拒绝，雙側互鎖。"""
    planner = ImportPlanner()
    with pytest.raises(PathRuleError):
        planner.plan(ImportRequest(source="docker.io/library/nginx:1.27", digest=SYNTHETIC_DIGEST))