"""YAML 安全載入（任務 1.56 compose-normalizer）。

- 只用 yaml.safe_load（不允許任意物件建構）。
- 載入後遍歷展開後的物件圖，節點數超過上限即拒絕
  （抵擋 billion-laughs 這類別名展開炸彈：壓縮態很小、展開態巨大）。
"""

from __future__ import annotations

from typing import Any

import yaml

from .limits import Limits


class YamlUnsafeError(Exception):
    """YAML 內容不安全或展開超過上限時拋出。"""


def safe_load_compose(text: str, limits: Limits) -> dict[str, Any]:
    """安全載入 compose YAML，回傳 dict；不安全時拋 YamlUnsafeError。"""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise YamlUnsafeError(f"YAML 解析失敗：{exc}") from exc
    except RecursionError as exc:
        raise YamlUnsafeError("YAML 巢狀深度過深") from exc

    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise YamlUnsafeError("compose 根節點必須是映射（mapping）")

    _check_expansion(data, limits.max_alias_expansion)
    return data


def _check_expansion(obj: Any, limit: int) -> None:
    """計算展開後節點總數（dict 的鍵與值、list 的元素都算），超過上限即拋錯。"""
    count = 0
    stack: list[Any] = [obj]
    while stack:
        current = stack.pop()
        count += 1
        if count > limit:
            raise YamlUnsafeError(
                f"YAML 別名展開後節點數超過上限 {limit}（已達 {count}）"
            )
        if isinstance(current, dict):
            stack.extend(current.keys())
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
