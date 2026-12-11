"""extension/에 observer.js, axis-widget.js 사본을 맞춘다(압축 안 한 확장은 폴더 밖 파일을 못 읽음).

    python tools/sync_extension.py           # 복사
    python tools/sync_extension.py --check   # 다르면 exit 1 (테스트가 씀)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [(ROOT / "observer" / "observer.js", ROOT / "extension" / "observer.js"),
         (ROOT / "widget" / "axis-widget.js", ROOT / "extension" / "axis-widget.js")]


def stale() -> list[str]:
    import build_widget
    bad = ["axis-widget.js(build)"] if build_widget.stale() else []      # css/src를 고치고 빌드를 안 한 경우
    return bad + [d.name for s, d in PAIRS if not d.exists() or d.read_bytes() != s.read_bytes()]


def sync() -> None:
    for s, d in PAIRS:
        shutil.copyfile(s, d)


if __name__ == "__main__":
    if "--check" in sys.argv:
        bad = stale()
        print("extension copies stale:" if bad else "extension copies up to date", *bad)
        sys.exit(1 if bad else 0)
    sync()
    print("synced", [d.name for _, d in PAIRS])
