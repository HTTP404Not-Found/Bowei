"""安全解壓 ZIP（任務 1.56 compose-normalizer）。

拒絕項目：
- 絕對路徑（POSIX `/...`、Windows `C:\\...`、UNC `\\\\...`）
- 路徑遍歷（任何一段為 `..`）
- 符號連結（ZIP external_attr 的 mode bits 為 S_IFLNK）
- 檔案數、單一檔案大小、解壓後總大小上限（防 zip bomb）

備註：ZIP 格式本身無法表達「硬連結」（hardlink）；硬連結是 tar 的概念。
本模組處理 ZIP，符號連結可偵測並拒絕；若將來來源改為 tar，需另行檢查
tarfile 的 type（SYMTYPE/LNKTYPE）。解壓目標路徑亦以 realpath 包含性
double-check，防 zip-slip。
"""

from __future__ import annotations

import io
import os
import re
import stat
import zipfile
from pathlib import Path

from .limits import Limits


class UnsafeArchiveError(Exception):
    """壓縮檔含有不安全內容時拋出。"""


_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _is_unsafe_name(name: str) -> str | None:
    """回傳不安全原因；安全時回傳 None。"""
    if not name or name.endswith("/"):
        # 目錄項（以 / 結尾）另行處理，此处只擋空字串
        if not name:
            return "空檔名"
    if name.startswith("/") or name.startswith("\\"):
        return f"絕對路徑：{name}"
    if _DRIVE_RE.match(name):
        return f"Windows 磁碟路徑：{name}"
    if name.startswith("\\\\"):
        return f"UNC 路徑：{name}"
    parts = name.replace("\\", "/").split("/")
    if any(p == ".." for p in parts):
        return f"路徑遍歷（..）：{name}"
    return None


def safe_extract(archive_bytes: bytes, dest: Path, limits: Limits) -> list[Path]:
    """將 ZIP 內容安全解壓到 dest，回傳解出的檔案路徑清單。

    任何不安全內容或多餘上限超過時拋 UnsafeArchiveError，
    且不會寫入任何檔案（先全部檢查完再寫）。
    """
    dest = Path(dest).resolve()
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes))
    except zipfile.BadZipFile as exc:
        raise UnsafeArchiveError(f"不是有效的 ZIP 檔：{exc}") from exc

    with zf:
        infos = zf.infolist()
        file_infos = [i for i in infos if not i.is_dir()]

        # 上限檢查（解壓前，避免寫入一半才失敗）
        if len(file_infos) > limits.max_extract_files:
            raise UnsafeArchiveError(
                f"檔案數超過上限 {limits.max_extract_files}（實際 {len(file_infos)}）"
            )
        total = sum(i.file_size for i in file_infos)
        if total > limits.max_uncompressed_bytes:
            raise UnsafeArchiveError(
                f"解壓後總大小超過上限 {limits.max_uncompressed_bytes}（宣稱 {total}）"
            )

        planned: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in infos:
            name = info.filename
            reason = _is_unsafe_name(name)
            if reason is not None:
                raise UnsafeArchiveError(reason)

            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise UnsafeArchiveError(f"符號連結：{name}")

            if info.is_dir():
                continue

            if info.file_size > limits.max_member_bytes:
                raise UnsafeArchiveError(
                    f"單一檔案超過上限 {limits.max_member_bytes}：{name}"
                )

            target = dest / name
            # zip-slip double-check：解析後必須仍在 dest 內
            try:
                resolved = Path(os.path.realpath(target))
            except OSError as exc:
                raise UnsafeArchiveError(f"無法解析路徑 {name}：{exc}") from exc
            if resolved != dest and dest not in resolved.parents:
                raise UnsafeArchiveError(f"解壓路徑逸出目標目錄：{name}")

            planned.append((info, target))

        # 全部檢查通過後才寫入
        written: list[Path] = []
        for info, target in planned:
            target.parent.mkdir(parents=True, exist_ok=True)
            # 分段讀取，實際寫入時再擋一次大小（防宣告大小不實）
            written_size = 0
            with zf.open(info) as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written_size += len(chunk)
                    if written_size > limits.max_member_bytes:
                        raise UnsafeArchiveError(
                            f"實際寫入大小超過上限 {limits.max_member_bytes}：{info.filename}"
                        )
                    dst.write(chunk)
            written.append(target)
        return written
