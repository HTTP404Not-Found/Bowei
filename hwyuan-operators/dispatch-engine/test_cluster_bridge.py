"""cluster_bridge 單元測試（WORKPKG-HX）：決策→manifest 轉換、gap、kubectl 邊界。

純本地邏輯測試：不接觸集群（kubectl 函式不在此測，實測見 WORKPKG-HX.md）。
"""

import pytest

from cluster_bridge import (
    PoolGapError,
    decision_to_manifest,
    dispatch,
)
from engine import (
    POOL_DEDICATED_ARM64,
    POOL_DEDICATED_X86,
    POOL_SHARED,
)

AMD64 = {"os": "linux", "architectures": ["linux/amd64"], "schema_version": 2}
ARM64 = {"os": "linux", "architectures": ["linux/arm64"], "schema_version": 2}
PPC = {"os": "linux", "architectures": ["linux/ppc64le"], "schema_version": 2}
WIN2022 = {
    "os": "windows",
    "os_version": "10.0.20348.1234",
    "architectures": ["windows/amd64"],
    "schema_version": 2,
}


def test_shared_pool_manifest_shape():
    d = dispatch(AMD64, None, image="nginx:1.27-alpine",
                 namespace="ns", name="p", apply=False)
    m = d["manifest"]
    assert m["kind"] == "Pod"
    assert m["spec"]["runtimeClassName"] == "kata"
    assert m["spec"]["nodeSelector"]["node-restriction.kubernetes.io/pool"] == "shared"
    assert m["metadata"]["labels"]["hwyuan.uk/dispatch-pool"] == POOL_SHARED
    assert d["gap"] is None
    assert "apply_result" not in d


def test_rejected_no_manifest():
    d = dispatch(PPC, None, image="x", namespace="ns", name="p")
    assert d["manifest"] is None
    assert d["decision"]["pool"] == "reject"


def test_coming_soon_windows_no_manifest():
    d = dispatch(WIN2022, None, image="x", namespace="ns", name="p")
    assert d["manifest"] is None
    assert d["decision"]["status"] == "coming_soon"


def test_dedicated_arm64_gap():
    """Lab 集群無 arm64 節點池 → PoolGapError（差距而非崩潰）。"""
    with pytest.raises(PoolGapError):
        decision_to_manifest(
            {"pool": POOL_DEDICATED_ARM64, "status": "ok", "reasons": [], "notes": []},
            "x", "ns", "p",
        )


def test_dedicated_x86_via_dispatch_gap():
    d = dispatch(AMD64, {"host_level": True}, image="x",
                 namespace="ns", name="p", apply=False)
    assert d["decision"]["pool"] == POOL_DEDICATED_X86
    assert d["gap"] is not None
    assert "dedicated-x86" in d["gap"]
    assert d["manifest"] is None


def test_manifest_records_reasons_and_notes():
    d = dispatch(AMD64, {"privileged": True}, image="nginx",
                 namespace="ns", name="p")
    m = d["manifest"]
    import json
    reasons = json.loads(m["metadata"]["annotations"]["hwyuan.uk/dispatch-reasons"])
    notes = json.loads(m["metadata"]["annotations"]["hwyuan.uk/dispatch-notes"])
    assert any("共享" in r for r in reasons)
    assert any("privileged" in n for n in notes)


def test_cpu_memory_request_defaults():
    d = dispatch(AMD64, None, image="x", namespace="ns", name="p",
                 cpu_request="250m", memory_request="512Mi")
    res = d["manifest"]["spec"]["containers"][0]["resources"]["requests"]
    assert res == {"cpu": "250m", "memory": "512Mi"}


def test_command_optional():
    d = dispatch(AMD64, None, image="x", namespace="ns", name="p",
                 command=["sh", "-c", "echo hi"])
    assert d["manifest"]["spec"]["containers"][0]["command"] == ["sh", "-c", "echo hi"]
    d2 = dispatch(AMD64, None, image="x", namespace="ns", name="p")
    assert "command" not in d2["manifest"]["spec"]["containers"][0]
