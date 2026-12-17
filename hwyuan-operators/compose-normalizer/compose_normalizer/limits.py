"""大小與資源上限（任務 1.56 compose-normalizer）。

DoD 明訂的上限：
- compose 檔案 ≤ 256 KiB
- 專案壓縮檔 ≤ 10 MiB

其餘為【推定】值（DoD 未明訂，取保守預設，可由 Limits 覆寫）。
"""

from __future__ import annotations

from dataclasses import dataclass

KIB = 1024
MIB = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    # --- DoD 明訂 ---
    compose_max_bytes: int = 256 * KIB          # compose ≤ 256 KiB
    project_archive_max_bytes: int = 10 * MIB   # 專案壓縮檔 ≤ 10 MiB

    # --- 以下皆為【推定】 ---
    env_file_max_bytes: int = 256 * KIB         # .env 上限（DoD 未明訂）
    max_extract_files: int = 256                # 解壓檔案數上限
    max_uncompressed_bytes: int = 64 * MIB      # 解壓後總大小上限（防 zip bomb）
    max_member_bytes: int = 10 * MIB            # 單一解壓檔案大小上限
    max_alias_expansion: int = 100_000          # YAML 別名展開後節點數上限
    compose_config_timeout_seconds: float = 30.0  # docker compose config 執行時間上限

    def check_size(self, label: str, data: bytes | str, limit: int) -> None:
        """檢查資料大小，超過上限即拋 ValueError。"""
        size = len(data) if isinstance(data, bytes) else len(data.encode("utf-8"))
        if size > limit:
            raise ValueError(f"{label} 超過大小上限 {limit} 位元組（實際 {size}）")
