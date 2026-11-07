#!/usr/bin/env python3
"""배포 전 검사(확장 test 플래그/권한, 비밀 파일, .dockerignore). 실패가 하나라도 있으면 exit 1. 설명: axis/bundle/release.py

    python scripts/check_release.py [--ext extension]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.bundle.release import check_all  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ext", default=str(ROOT / "extension"), help="검사할 확장 폴더")
    a = ap.parse_args(argv)
    errs = check_all(ROOT, Path(a.ext))
    for e in errs:
        print("FAIL", e)
    print("release check:", "OK" if not errs else f"{len(errs)} problem(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
