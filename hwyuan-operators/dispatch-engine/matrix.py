"""派送矩陣（任務 1.37）。

以資料驅動的方式把 architecture.md「圖 2：映像取得與派送決策」的決策
規則編碼成矩陣列，並提供方案（plan）CPU／記憶體配額檢查。

- :data:`MATRIX_ROWS`：每一列含輸入（image_info／run_options／config）
  與預期的節點池／狀態；測試會逐列驗證與 ``engine.decide()`` 一致。
- :func:`check_resources`：單容器 requests 超過方案 CPU／記憶體配額時
  回傳違規清單（共享池受 namespace ResourceQuota 限制，超過即不能部署）。

配額數值為【推定】範例值（architecture.md 僅定義「受方案上限」與
「映像超過方案上限 → 專屬節點」，未給 CPU／記憶體數字），
實際數字以 portal-api／方案定義為準。
"""

from __future__ import annotations

from engine import (
    POOL_DEDICATED_ARM64,
    POOL_DEDICATED_GPU,
    POOL_DEDICATED_WINDOWS,
    POOL_DEDICATED_X86,
    POOL_REJECT,
    POOL_SHARED,
    STATUS_COMING_SOON,
    STATUS_OK,
    STATUS_REJECTED,
    decide_dict,
)

__all__ = [
    "PLAN_QUOTAS",
    "MATRIX_ROWS",
    "plan_quota",
    "check_resources",
    "image_over_plan_limit",
]

GiB = 1024**3

# 方案配額【推定】：starter／standard／pro 的 CPU（millicores）、
# 記憶體（MiB）、壓縮映像上限（bytes）、最大副本數。
PLAN_QUOTAS: dict[str, dict[str, int]] = {
    "starter": {
        "cpu_millicores": 500,
        "memory_mib": 512,
        "image_bytes": 5 * GiB,
        "replicas": 1,
    },
    "standard": {
        "cpu_millicores": 2000,
        "memory_mib": 2048,
        "image_bytes": 10 * GiB,
        "replicas": 3,
    },
    "pro": {
        "cpu_millicores": 8000,
        "memory_mib": 8192,
        "image_bytes": 20 * GiB,
        "replicas": 10,
    },
}


def plan_quota(plan: str) -> dict[str, int]:
    """取方案配額；未知方案拋 ``KeyError``。"""
    if plan not in PLAN_QUOTAS:
        raise KeyError(f"未知方案: {plan!r}")
    return dict(PLAN_QUOTAS[plan])


def check_resources(plan: str, cpu_millicores: int = 0,
                    memory_mib: int = 0) -> list[str]:
    """檢查單容器 requests 是否超過方案配額；回傳違規說明清單。"""
    quota = plan_quota(plan)
    violations: list[str] = []
    if cpu_millicores > quota["cpu_millicores"]:
        violations.append(
            f"CPU requests {cpu_millicores}m 超過方案 {plan} 上限 "
            f"{quota['cpu_millicores']}m")
    if memory_mib > quota["memory_mib"]:
        violations.append(
            f"記憶體 requests {memory_mib}Mi 超過方案 {plan} 上限 "
            f"{quota['memory_mib']}Mi")
    return violations


def image_over_plan_limit(plan: str, compressed_bytes: int) -> bool:
    """壓縮映像大小是否超過方案上限（超過者只能用專屬節點）。"""
    return compressed_bytes > plan_quota(plan)["image_bytes"]


# ---------------------------------------------------------------------------
# 派送矩陣（與 engine.decide() 一致的資料驅動版本）
# ---------------------------------------------------------------------------

MATRIX_ROWS: list[dict] = [
    {
        "id": "R1",
        "condition": "Docker Schema 1 映像",
        "pool": POOL_REJECT, "status": STATUS_REJECTED,
        "image_info": {"os": "linux", "schema_version": 1,
                       "architectures": ["linux/amd64"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R2",
        "condition": "Windows Server 2022（Phase 2 前）",
        "pool": POOL_DEDICATED_WINDOWS, "status": STATUS_COMING_SOON,
        "image_info": {"os": "windows", "os_version": "10.0.20348.1",
                       "architectures": ["windows/amd64"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R3",
        "condition": "Windows Server 2022（Phase 2 後）",
        "pool": POOL_DEDICATED_WINDOWS, "status": STATUS_OK,
        "image_info": {"os": "windows", "os_version": "10.0.20348.1",
                       "architectures": ["windows/amd64"]},
        "run_options": {}, "config": {"windows_phase2_ready": True},
    },
    {
        "id": "R4",
        "condition": "其他 Windows 版本",
        "pool": POOL_REJECT, "status": STATUS_REJECTED,
        "image_info": {"os": "windows", "os_version": "10.0.14393.0",
                       "architectures": ["windows/amd64"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R5",
        "condition": "Windows + --privileged",
        "pool": POOL_REJECT, "status": STATUS_REJECTED,
        "image_info": {"os": "windows", "os_version": "10.0.20348.1",
                       "architectures": ["windows/amd64"]},
        "run_options": {"privileged": True}, "config": {},
    },
    {
        "id": "R6",
        "condition": "amd64/386 + GPU（--gpus）",
        "pool": POOL_DEDICATED_GPU, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/amd64"]},
        "run_options": {"gpu_required": True}, "config": {},
    },
    {
        "id": "R7",
        "condition": "amd64/386 + host 層級需求",
        "pool": POOL_DEDICATED_X86, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/amd64"]},
        "run_options": {"host_level": True}, "config": {},
    },
    {
        "id": "R8",
        "condition": "amd64/386 + 映像超過方案上限",
        "pool": POOL_DEDICATED_X86, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/amd64"],
                       "compressed_size": 11 * GiB},
        "run_options": {}, "config": {},
    },
    {
        "id": "R9",
        "condition": "amd64/386 一般映像（無 GPU／host 需求）",
        "pool": POOL_SHARED, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/amd64"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R10",
        "condition": "只有 arm64",
        "pool": POOL_DEDICATED_ARM64, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/arm64"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R11",
        "condition": "只有 arm/v7",
        "pool": POOL_DEDICATED_ARM64, "status": STATUS_OK,
        "image_info": {"os": "linux", "architectures": ["linux/arm/v7"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R12",
        "condition": "ppc64le／s390x 等其他架構",
        "pool": POOL_REJECT, "status": STATUS_REJECTED,
        "image_info": {"os": "linux", "architectures": ["linux/ppc64le"]},
        "run_options": {}, "config": {},
    },
    {
        "id": "R13",
        "condition": "無可用 linux 平台條目",
        "pool": POOL_REJECT, "status": STATUS_REJECTED,
        "image_info": {"os": "linux", "architectures": []},
        "run_options": {}, "config": {},
    },
]