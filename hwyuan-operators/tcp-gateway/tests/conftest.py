from __future__ import annotations

import sys
from pathlib import Path

# 讓 tests 可直接 import tcp_gateway（不需安裝）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))