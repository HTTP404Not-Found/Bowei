"""讓 tests/ 可以 import compose_normalizer（无需安裝套件）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
