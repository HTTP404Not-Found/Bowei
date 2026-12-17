"""dispatch-engine（任務 1.37）

【工作包 JE 鏡像】本檔為 hwyuan-operators/dispatch-engine/engine.py 的鏡像
（部署邊界：portal backend 不跨 repo import，語意必須保持一致；一致性由
tests/test_docker_run.py 的 parity 測試把關）。修改請兩處同步。

派送決策引擎：實作 architecture.md「圖 2：映像取得與派送決策」的決策流程。

主入口：`decide(image_info, run_options, config=None) -> Decision`

輸入：
- image_info：image-inspector 風格的映像資訊（dict 或具同名屬性的物件）：
  - `os`（linux/windows）、`os_version`（Windows 需比對 10.0.20348.*）
  - `architectures`：平台清單，元素為 dict（`{"architecture": ..., "os": ..., "variant": ...}`）
    或字串（如 `"linux/amd64"`、`"linux/arm/v7"`）
  - `schema_version`（1 = Docker Schema 1，拒絕）
  - `compressed_size`（壓縮後位元組數，用于「超過方案上限」判斷）
- run_options：docker-run-parser 的輸出（`to_dict()`）或簡化 dict：
  - `gpu_required`／`gpus`、`host_level`、`dedicated_reasons`、`privileged`、
    `docker_socket`、`network`（host）、`requires_kernel_modules`

決策規則（圖 2）：
1. Schema 1 → 拒絕。
2. Windows：`os.version` 為 `10.0.20348.*`（Windows Server 2022）→ 專屬 Windows 2022 節點；
   Phase 2 前回傳 `coming_soon`（「即將支援」）。其他 Windows 版本 → 拒絕並說明原因。
   Windows 不支援 `--privileged` 與 docker.sock dind → 拒絕。
3. Linux：
   - 可用架構含 amd64 或 386：需要 GPU → 專屬 GPU 節點；需要 host 層級
     （hostNetwork、hostPID、hostIPC、hostPath、宿主裝置、核心模組）或映像超過方案上限
     → 專屬 x86 節點；否則 → 共享節點池（Kata microVM）。
   - 只有 arm64／arm（v7、v6）→ 專屬 Graviton（arm64）節點。
   - 其他架構（ppc64le、s390x…）或混合不明 → 拒絕。

純本地邏輯，無網路呼叫。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# 節點池代號
POOL_SHARED = "shared"
POOL_DEDICATED_X86 = "dedicated-x86"
POOL_DEDICATED_GPU = "dedicated-gpu"
POOL_DEDICATED_ARM64 = "dedicated-arm64"
POOL_DEDICATED_WINDOWS = "dedicated-windows-2022"
POOL_REJECT = "reject"

# 決策狀態
STATUS_OK = "ok"
STATUS_COMING_SOON = "coming_soon"  # Phase 2 前的 Windows 2022：「即將支援」
STATUS_REJECTED = "rejected"

X86_ARCHES = {"amd64", "386"}
ARM_ARCHES = {"arm64", "arm"}
WINDOWS_2022_BUILD_PREFIX = "10.0.20348"

# 方案預設映像大小上限（壓縮後位元組）。【推定】10 GiB 為範例值，
# 實際上限依方案（plan）定義，可經 config["plan_max_image_bytes"] 覆寫。
DEFAULT_PLAN_MAX_IMAGE_BYTES = 10 * 1024**3

DEFAULT_CONFIG = {
    "windows_phase2_ready": False,  # Phase 2 前 Windows 2022 顯示「即將支援」
    "plan_max_image_bytes": DEFAULT_PLAN_MAX_IMAGE_BYTES,
}


@dataclass
class Decision:
    """決策結果：節點池、狀態、理由與備註。"""

    pool: str
    status: str
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "pool": self.pool,
            "status": self.status,
            "reasons": list(self.reasons),
            "notes": list(self.notes),
        }


def _get(obj, name, default=None):
    """同時支援 dict 與物件屬性的取值。"""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _normalize_arch(entry) -> tuple[str, str, str]:
    """把平台條目轉成 (os, architecture, variant)。"""
    if isinstance(entry, dict):
        return (
            str(entry.get("os", "linux")).lower(),
            str(entry.get("architecture", "")).lower(),
            str(entry.get("variant", "")).lower(),
        )
    # 字串形式："linux/amd64"、"linux/arm/v7"
    parts = str(entry).split("/")
    os_name = parts[0].lower() if len(parts) > 0 else "linux"
    arch = parts[1].lower() if len(parts) > 1 else ""
    variant = parts[2].lower() if len(parts) > 2 else ""
    return (os_name, arch, variant)


def _collect_linux_arches(image_info) -> set[str]:
    """收集 linux 平台條目的架構（含 variant 標記於架構名，如 arm/v7）。"""
    arches = set()
    for entry in _get(image_info, "architectures", None) or []:
        os_name, arch, variant = _normalize_arch(entry)
        if os_name != "linux" or not arch:
            continue
        if arch == "arm" and variant:
            arches.add(f"arm/{variant}")
        else:
            arches.add(arch)
    return arches


def decide(image_info, run_options=None, config=None) -> Decision:
    """依映像資訊與 docker run 參數決定派送節點池。"""
    run_options = run_options or {}
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    reasons: list[str] = []
    notes: list[str] = []

    image_os = str(_get(image_info, "os", "linux") or "linux").lower()
    schema_version = _get(image_info, "schema_version", 2)

    # 1. Schema 1 拒絕（圖 2：其他架構或 Schema 1 → 拒絕）
    if schema_version == 1:
        return Decision(POOL_REJECT, STATUS_REJECTED,
                        ["映像為 Docker Schema 1，平台支援已淘汰，拒絕部署"])

    # 2. Windows 分支
    if image_os == "windows":
        os_version = str(_get(image_info, "os_version", "") or "")
        privileged = bool(_get(run_options, "privileged", False))
        docker_socket = bool(_get(run_options, "docker_socket", False))
        if privileged:
            return Decision(POOL_REJECT, STATUS_REJECTED,
                            ["Windows 不支援 --privileged（介面定義 4），拒絕部署"])
        if docker_socket:
            return Decision(POOL_REJECT, STATUS_REJECTED,
                            ["Windows 不支援 docker.sock dind sidecar（僅 Linux），拒絕部署"])
        if os_version.startswith(WINDOWS_2022_BUILD_PREFIX):
            reasons.append(f"OS 為 Windows 且 os.version {os_version} 符合 Windows Server 2022（10.0.20348.*）")
            if not cfg["windows_phase2_ready"]:
                notes.append("專屬 Windows 2022 節點屬 Phase 2；目前狀態：即將支援")
                return Decision(POOL_DEDICATED_WINDOWS, STATUS_COMING_SOON, reasons, notes)
            notes.append("使用 runtimeClassName: windows-2022；不產生 dind、不允許 privileged")
            return Decision(POOL_DEDICATED_WINDOWS, STATUS_OK, reasons, notes)
        return Decision(POOL_REJECT, STATUS_REJECTED,
                        [f"OS 為 Windows 但 os.version {os_version!r} 非 Windows Server 2022（10.0.20348.*），拒絕部署"])

    # 3. Linux 分支
    arches = _collect_linux_arches(image_info)
    gpu_required = bool(_get(run_options, "gpu_required", False)) or bool(_get(run_options, "gpus", None))
    host_level = bool(_get(run_options, "host_level", False))
    privileged = bool(_get(run_options, "privileged", False))
    docker_socket = bool(_get(run_options, "docker_socket", False))
    requires_kernel_modules = bool(_get(run_options, "requires_kernel_modules", False))
    host_network = _get(run_options, "network", None) == "host"

    # 映像超過方案上限（圖 2 NeedHost 的一部分）
    max_bytes = cfg["plan_max_image_bytes"]
    compressed_size = _get(image_info, "compressed_size", None)
    oversized = compressed_size is not None and max_bytes is not None and compressed_size > max_bytes
    if oversized:
        reasons.append(
            f"映像壓縮後大小 {compressed_size} 位元組超過方案上限 {max_bytes} 位元組"
        )

    host_reasons = list(_get(run_options, "dedicated_reasons", None) or [])
    if host_network and not any("network" in r for r in host_reasons):
        host_reasons.append("--network host（介面定義 4：只限專屬節點）")
    if requires_kernel_modules:
        host_reasons.append("需要宿主核心模組（架構圖 2 NeedHost：核心模組 → 專屬節點）")
    if privileged and docker_socket:
        host_reasons.append("privileged + docker.sock 同時要求：共享池 dind 不支援疊加，改派專屬節點")

    if arches & X86_ARCHES:
        if gpu_required:
            reasons.append("可用架構含 amd64/386 且要求 GPU（--gpus）→ 專屬 GPU 節點")
            return Decision(POOL_DEDICATED_GPU, STATUS_OK, reasons, notes)
        if host_level or host_reasons or oversized:
            reasons.append("可用架構含 amd64/386，但需要 host 層級資源或映像超過方案上限 → 專屬 x86 節點")
            reasons.extend(host_reasons)
            return Decision(POOL_DEDICATED_X86, STATUS_OK, reasons, notes)
        reasons.append("可用架構含 amd64/386 且無 GPU、無 host 層級需求 → 共享節點池（Kata microVM）")
        if privileged:
            notes.append("--privileged：於共享池 Kata VM 內生效（介面定義 4），不影響宿主")
        if docker_socket:
            notes.append("docker.sock：於共享池建立 Pod 內私有 dind sidecar（不開 TCP 埠）")
        return Decision(POOL_SHARED, STATUS_OK, reasons, notes)

    if arches and all(a == "arm64" or a.startswith("arm/") for a in arches):
        arch_list = "、".join(sorted(arches))
        reasons.append(f"映像只有 ARM 架構（{arch_list}），無 amd64/386 → 專屬 Graviton（arm64）節點")
        if gpu_required:
            notes.append("ARM 專屬節點目前不提供 GPU；GPU 需求無法滿足【不確定：待 Graviton GPU 政策定案】")
        return Decision(POOL_DEDICATED_ARM64, STATUS_OK, reasons, notes)

    if not arches:
        return Decision(POOL_REJECT, STATUS_REJECTED,
                        ["映像無可用的 linux 平台條目，無法判定架構，拒絕部署"])

    arch_list = "、".join(sorted(arches))
    return Decision(POOL_REJECT, STATUS_REJECTED,
                    [f"映像架構（{arch_list}）非 amd64/386/arm，平台不提供對應節點池，拒絕部署"])


def decide_dict(image_info: dict, run_options: dict | None = None, config: dict | None = None) -> dict:
    """convenience：直接回傳 dict。"""
    return decide(image_info, run_options, config).to_dict()