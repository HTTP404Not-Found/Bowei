"""确保 pytest 可 import image_importer 套件（把元件根目錄加入 sys.path）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))