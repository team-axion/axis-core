#!/usr/bin/env python3
"""확장 배포 zip 만들기. 배포 검사(scripts/check_release.py: test 플래그, 권한, 사본 동기화)를 통과할 때만 만든다
= test: true가 든 확장은 이 길로는 나갈 수 없다.

    python scripts/pack_extension.py [--ext extension] [--out dist]     # -> dist/axis-extension-<manifest version>.zip
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.bundle.release import check_extension, check_sync  # noqa: E402

SHIP = (".js", ".json", ".html", ".css", ".png", ".svg")
CS_TEST = "test: c.test === true"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ext", default=str(ROOT / "extension"))
    ap.add_argument("--out", default=str(ROOT / "dist"))
    a = ap.parse_args(argv)
    ext = Path(a.ext)
    errs = check_extension(ext) + (check_sync(ROOT) if ext.resolve() == (ROOT / "extension").resolve() else [])
    if errs:
        for e in errs:
            print("FAIL", e)
        print("zip 안 만듦: 배포 검사 실패")
        return 1
    ver = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))["version"]
    out = Path(a.out) / f"axis-extension-{ver}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in ext.iterdir() if p.is_file() and p.suffix in SHIP)
    cs_src = (ext / "cs.js").read_text(encoding="utf-8")
    if cs_src.count(CS_TEST) != 1:
        print(f"FAIL cs.js에서 '{CS_TEST}'를 정확히 한 번 못 찾음(테스트 훅을 끄는 자리가 바뀜) → zip 안 만듦")
        return 1
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            if p.name == "cs.js":       # 배포본은 설정과 상관없이 테스트 훅을 끔(원본에서 고정, 리뷰 L1)
                z.writestr("cs.js", cs_src.replace(CS_TEST, "test: false"))
            else:
                z.write(p, p.name)
    print(f"{out} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
