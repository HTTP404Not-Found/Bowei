"""dispatch-engine 單元測試（任務 1.37 DoD）。

涵蓋：Windows 2022、其他 Windows 拒絕、amd64、386、arm64-only、arm/v7、
ppc64le 拒絕、GPU、hostNetwork、privileged、超大映像、Schema 1 拒絕、
Phase 2 前 Windows 2022「即將支援」。
"""

import pytest

from engine import (
    Decision,
    POOL_DEDICATED_ARM64,
    POOL_DEDICATED_GPU,
    POOL_DEDICATED_WINDOWS,
    POOL_DEDICATED_X86,
    POOL_REJECT,
    POOL_SHARED,
    STATUS_COMING_SOON,
    STATUS_OK,
    STATUS_REJECTED,
    decide,
)


def img(os="linux", arch="amd64", variant="", os_version="", size=None, schema=2, **extra):
    info = {
        "os": os,
        "os_version": os_version,
        "architectures": [{"os": os, "architecture": arch, "variant": variant}],
        "schema_version": schema,
        "compressed_size": size,
    }
    info.update(extra)
    return info


def run(**kw):
    return kw


# --- Windows ---

def test_windows_2022_coming_soon_before_phase2():
    """DoD：Phase 2 前 Windows 2022 顯示「即將支援」。"""
    d = decide(img(os="windows", os_version="10.0.20348.2400", arch="amd64"))
    assert d.pool == POOL_DEDICATED_WINDOWS
    assert d.status == STATUS_COMING_SOON
    assert any("即將支援" in n for n in d.notes)


def test_windows_2022_ok_after_phase2():
    d = decide(
        img(os="windows", os_version="10.0.20348.2400", arch="amd64"),
        config={"windows_phase2_ready": True},
    )
    assert d.pool == POOL_DEDICATED_WINDOWS
    assert d.status == STATUS_OK


def test_windows_other_version_rejected():
    """DoD：其他 Windows 拒絕。"""
    for v in ("10.0.17763.1", "6.3.9600", "10.0.26100.1"):
        d = decide(img(os="windows", os_version=v, arch="amd64"))
        assert d.pool == POOL_REJECT
        assert d.status == STATUS_REJECTED
        assert "Windows Server 2022" in d.reasons[0] or "10.0.20348" in d.reasons[0]


def test_windows_privileged_rejected():
    """介面定義 4：Windows 不支援 privileged。"""
    d = decide(
        img(os="windows", os_version="10.0.20348.2400", arch="amd64"),
        run(privileged=True),
    )
    assert d.pool == POOL_REJECT
    assert any("privileged" in r for r in d.reasons)


def test_windows_docker_socket_rejected():
    d = decide(
        img(os="windows", os_version="10.0.20348.2400", arch="amd64"),
        run(docker_socket=True),
    )
    assert d.pool == POOL_REJECT


# --- Linux 架構 ---

def test_amd64_plain_goes_shared():
    d = decide(img(arch="amd64"))
    assert d.pool == POOL_SHARED
    assert d.status == STATUS_OK
    assert "Kata" in d.reasons[0]


def test_386_goes_shared():
    """DoD：386 走 amd64/386 分支 → 共享池。"""
    d = decide(img(arch="386"))
    assert d.pool == POOL_SHARED


def test_arm64_only_goes_dedicated_arm64():
    """DoD：arm64-only → 專屬 Graviton 節點。"""
    d = decide(img(arch="arm64"))
    assert d.pool == POOL_DEDICATED_ARM64
    assert d.status == STATUS_OK


def test_arm_v7_only_goes_dedicated_arm64():
    """DoD：arm/v7 → 專屬 Graviton 節點。"""
    d = decide(img(arch="arm", variant="v7"))
    assert d.pool == POOL_DEDICATED_ARM64


def test_mixed_amd64_arm64_prefers_x86_branch():
    """多架構含 amd64 時走共享/專屬 x86 分支（ amd64 優先，arm 為次要平台）。"""
    info = {
        "os": "linux",
        "architectures": [
            {"os": "linux", "architecture": "amd64"},
            {"os": "linux", "architecture": "arm64"},
        ],
        "schema_version": 2,
    }
    d = decide(info)
    assert d.pool == POOL_SHARED


def test_ppc64le_rejected():
    """DoD：ppc64le 拒絕。"""
    d = decide(img(arch="ppc64le"))
    assert d.pool == POOL_REJECT
    assert d.status == STATUS_REJECTED


def test_s390x_rejected():
    d = decide(img(arch="s390x"))
    assert d.pool == POOL_REJECT


def test_schema1_rejected():
    """DoD/圖 2：Schema 1 拒絕。"""
    d = decide(img(arch="amd64", schema=1))
    assert d.pool == POOL_REJECT
    assert any("Schema 1" in r for r in d.reasons)


def test_no_platform_entries_rejected():
    info = {"os": "linux", "architectures": [], "schema_version": 2}
    d = decide(info)
    assert d.pool == POOL_REJECT


def test_string_platform_entries_parsed():
    """字串形式平台條目（linux/arm/v7）也能解析。"""
    info = {"os": "linux", "architectures": ["linux/arm/v7"], "schema_version": 2}
    d = decide(info)
    assert d.pool == POOL_DEDICATED_ARM64


# --- GPU / host 層級 / privileged / 超大映像 ---

def test_gpu_goes_dedicated_gpu():
    """DoD：GPU → 專屬 GPU 節點。"""
    d = decide(img(arch="amd64"), run(gpu_required=True))
    assert d.pool == POOL_DEDICATED_GPU
    assert d.status == STATUS_OK


def test_gpu_flag_from_gpus_option():
    d = decide(img(arch="amd64"), run(gpus="all"))
    assert d.pool == POOL_DEDICATED_GPU


def test_host_network_goes_dedicated_x86():
    """DoD：hostNetwork → 專屬 x86 節點。"""
    d = decide(img(arch="amd64"), run(network="host", host_level=True))
    assert d.pool == POOL_DEDICATED_X86
    assert any("network" in r or "host" in r for r in d.reasons + [])


def test_host_path_bind_mount_goes_dedicated_x86():
    """parser 標註的 host_level（宿主路徑 bind mount）→ 專屬 x86。"""
    d = decide(
        img(arch="amd64"),
        run(host_level=True, dedicated_reasons=["宿主路徑 bind mount：/data → /data"]),
    )
    assert d.pool == POOL_DEDICATED_X86


def test_device_goes_dedicated_x86():
    d = decide(
        img(arch="amd64"),
        run(host_level=True, dedicated_reasons=["--device 宿主裝置：/dev/fuse"]),
    )
    assert d.pool == POOL_DEDICATED_X86


def test_kernel_modules_goes_dedicated_x86():
    d = decide(img(arch="amd64"), run(requires_kernel_modules=True))
    assert d.pool == POOL_DEDICATED_X86
    assert any("核心模組" in r for r in d.reasons)


def test_privileged_alone_stays_shared():
    """DoD：privileged 在共享池 Kata VM 內生效（介面定義 4），不改派。"""
    d = decide(img(arch="amd64"), run(privileged=True))
    assert d.pool == POOL_SHARED
    assert any("privileged" in n for n in d.notes)


def test_privileged_with_docker_socket_goes_dedicated():
    """privileged + docker.sock 疊加 → 共享池 dind 不支援，改派專屬。"""
    d = decide(img(arch="amd64"), run(privileged=True, docker_socket=True))
    assert d.pool == POOL_DEDICATED_X86


def test_oversized_image_goes_dedicated_x86():
    """DoD：超大映像（超過方案上限）→ 專屬 x86 節點。"""
    big = img(arch="amd64", size=20 * 1024**3)
    d = decide(big, config={"plan_max_image_bytes": 10 * 1024**3})
    assert d.pool == POOL_DEDICATED_X86
    assert any("超過方案上限" in r for r in d.reasons)


def test_oversized_image_within_limit_stays_shared():
    small = img(arch="amd64", size=1024)
    d = decide(small, config={"plan_max_image_bytes": 10 * 1024**3})
    assert d.pool == POOL_SHARED


def test_oversized_image_custom_limit():
    d = decide(img(arch="amd64", size=5 * 1024**3), config={"plan_max_image_bytes": 1 * 1024**3})
    assert d.pool == POOL_DEDICATED_X86


def test_gpu_beats_oversized():
    """GPU 優先於 NeedHost 判斷（圖 2 順序）。"""
    d = decide(
        img(arch="amd64", size=50 * 1024**3),
        run(gpu_required=True),
        config={"plan_max_image_bytes": 10 * 1024**3},
    )
    assert d.pool == POOL_DEDICATED_GPU


def test_to_dict_roundtrip():
    d = decide(img(arch="arm64"))
    out = d.to_dict()
    assert out["pool"] == POOL_DEDICATED_ARM64
    assert isinstance(out["reasons"], list)


def test_decide_accepts_object_with_attributes():
    class Info:
        os = "linux"
        os_version = ""
        architectures = [{"os": "linux", "architecture": "amd64"}]
        schema_version = 2
        compressed_size = None

    assert decide(Info()).pool == POOL_SHARED


def test_empty_run_options_defaults_to_shared():
    assert decide(img(arch="amd64")).pool == POOL_SHARED
    assert decide(img(arch="amd64"), None).pool == POOL_SHARED