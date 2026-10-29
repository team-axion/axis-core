"""schema/models.py와 observer/는 패키지가 아니라서 sys.path에 넣고 가져온다 (레포 구조는 안 바꿈)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _d in (ROOT / "schema", ROOT / "observer"):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import models  # noqa: E402,F401  (schema/models.py)
import stability as obs_stability  # noqa: E402,F401  (observer/stability.py)

OBSERVER_JS = (ROOT / "observer" / "observer.js").read_text(encoding="utf-8")
