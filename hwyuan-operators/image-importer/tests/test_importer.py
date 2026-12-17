"""image-importer 單元測試（任務 1.36a）。

純本地邏輯測試，無任何網路呼叫。
"""

import pytest

from image_importer import (
    ImportPlanner,
    ImportRequest,
    PathRuleError,
    build_crane_command,
    crane_reference,
    target_path,
)

D1 = "sha256:" + "a" * 64
D2 = "sha256:" + "b" * 64


# ---------------------------------------------------------------------------
# 目標路徑規則
# ---------------------------------------------------------------------------


def test_public_target_path():
    assert target_path(D1) == f"mirror-public/{D1}"


def test_tenant_target_path():
    assert target_path(D2, "acme") == f"tenants/acme/mirror/{D2}"


@pytest.mark.parametrize(
    "tenant",
    ["", "ab", "a" * 21, "AB", "a b", "acme-team", "../etc", "ten_ant", "租戶"],
)
def test_invalid_tenant_rejected(tenant):
    with pytest.raises(PathRuleError):
        target_path(D1, tenant)


@pytest.mark.parametrize(
    "digest",
    ["sha256:abc", "md5:" + "a" * 32, "a" * 64, "", "SHA256:" + "a" * 64, "sha256:" + "A" * 64],
)
def test_invalid_digest_rejected(digest):
    with pytest.raises(PathRuleError):
        target_path(digest)


# ---------------------------------------------------------------------------
# digest 去重
# ---------------------------------------------------------------------------


def test_dedup_within_batch():
    planner = ImportPlanner()
    request = ImportRequest(source="docker.io/library/nginx", digest=D1, platform="linux/amd64")
    plan = planner.plan_many([request, request])
    assert len(plan.commands) == 1
    assert len(plan.skipped) == 1
    assert plan.skipped[0] == request


def test_dedup_against_existing_digests():
    planner = ImportPlanner(existing_digests=[D1])
    request = ImportRequest(source="docker.io/library/nginx", digest=D1)
    plan = planner.plan_many([request])
    assert plan.commands == []
    assert len(plan.skipped) == 1


def test_dedup_state_persists_across_calls():
    planner = ImportPlanner()
    request = ImportRequest(source="docker.io/library/nginx", digest=D1)
    assert planner.plan(request) is not None
    assert planner.plan(request) is None  # 同 digest 不重複複製


# ---------------------------------------------------------------------------
# crane 命令產生
# ---------------------------------------------------------------------------


def test_platform_only_copy_command():
    planner = ImportPlanner()
    request = ImportRequest(source="docker.io/library/nginx", digest=D1, platform="linux/arm64")
    command = planner.plan(request)
    assert command == (
        f"crane pull --platform linux/arm64 docker.io/library/nginx@{D1} mirror-public/{D1}"
    )


def test_no_platform_omits_flag():
    planner = ImportPlanner()
    request = ImportRequest(source="mcr.microsoft.com/dotnet/runtime", digest=D2)
    command = planner.plan(request)
    assert command == f"crane pull mcr.microsoft.com/dotnet/runtime@{D2} mirror-public/{D2}"
    assert "--platform" not in command


def test_crane_reference_format():
    request = ImportRequest(source="nvcr.io/nvidia/pytorch", digest=D1)
    assert crane_reference(request) == f"nvcr.io/nvidia/pytorch@{D1}"


def test_ca_bundle_prefix_for_private_registry():
    request = ImportRequest(
        source="registry.corp.example/team/app",
        digest=D2,
        tenant="acme",
        ca_bundle="/etc/ssl/corp-ca.pem",
    )
    command = build_crane_command(request, target_path(D2, "acme"))
    assert command.startswith("SSL_CERT_FILE=/etc/ssl/corp-ca.pem crane pull ")
    assert f"tenants/acme/mirror/{D2}" in command


def test_ca_bundle_path_with_spaces_is_quoted():
    request = ImportRequest(
        source="registry.corp.example/team/app",
        digest=D2,
        tenant="acme",
        ca_bundle="/etc/ssl/my ca.pem",
    )
    command = build_crane_command(request, target_path(D2, "acme"))
    assert "SSL_CERT_FILE='/etc/ssl/my ca.pem'" in command


def test_mixed_public_and_private_plan():
    planner = ImportPlanner()
    public = ImportRequest(source="ghcr.io/owner/repo", digest=D1)
    private = ImportRequest(source="registry.corp.example/app", digest=D2, tenant="acme")
    plan = planner.plan_many([public, private])
    assert len(plan.commands) == 2
    assert plan.commands[0] == f"crane pull ghcr.io/owner/repo@{D1} mirror-public/{D1}"
    assert plan.commands[1] == (
        f"crane pull registry.corp.example/app@{D2} tenants/acme/mirror/{D2}"
    )


# ---------------------------------------------------------------------------
# 驗證 fail-fast
# ---------------------------------------------------------------------------


def test_invalid_source_rejected():
    planner = ImportPlanner()
    with pytest.raises(PathRuleError):
        planner.plan(ImportRequest(source="not a source!", digest=D1))
    with pytest.raises(PathRuleError):
        planner.plan(ImportRequest(source="singlesegment", digest=D1))


def test_invalid_platform_rejected():
    planner = ImportPlanner()
    with pytest.raises(PathRuleError):
        planner.plan(ImportRequest(source="docker.io/library/nginx", digest=D1, platform="linux"))
    with pytest.raises(PathRuleError):
        planner.plan(ImportRequest(source="docker.io/library/nginx", digest=D1, platform="LINUX/AMD64"))


def test_plan_many_fail_fast_does_not_record_state():
    planner = ImportPlanner()
    with pytest.raises(PathRuleError):
        planner.plan_many(
            [
                ImportRequest(source="docker.io/library/nginx", digest=D1),
                ImportRequest(source="bad source!", digest=D2),
            ]
        )
    # D1 在拋錯前已通過驗證並記錄；D2 從未被規劃
    assert planner.plan(ImportRequest(source="docker.io/library/nginx", digest=D1)) is None