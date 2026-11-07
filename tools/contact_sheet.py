#!/usr/bin/env python3
"""화면 묶음 한 장(contact sheet). 전/후 비교면 같은 이름의 그림을 왼쪽(전) 오른쪽(후)으로 놓는다.

    python tools/contact_sheet.py docs/ui-audit/before --out docs/ui-audit/sheet-desktop.png --match desktop
    python tools/contact_sheet.py docs/ui-audit/before docs/ui-redesign/after --out docs/ui-redesign/compare-w.png --match "w-*-desktop"
"""
from __future__ import annotations

import argparse
import fnmatch
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = ["/System/Library/Fonts/AppleSDGothicNeo.ttc", "/Library/Fonts/Pretendard-Regular.otf",
        str(Path.home() / "Library/Fonts/Pretendard-Regular.otf")]


def font(size):
    for f in FONT:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def thumb(path: Path, w: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    return im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--match", default="*")
    ap.add_argument("--width", type=int, default=480, help="그림 한 칸 너비(px)")
    ap.add_argument("--cols", type=int, default=0, help="한 줄 칸 수(비교면 짝수, 기본 2)")
    ap.add_argument("--skip", default="", help="이름에 이 글자가 든 그림은 뺌(쉼표로 여러 개)")
    a = ap.parse_args()
    dirs = [Path(d) for d in a.dirs]
    pat = a.match if a.match.endswith(".png") else a.match + "*.png" if "*" not in a.match else a.match + ".png"
    names = sorted({p.name for p in dirs[0].glob("*.png") if fnmatch.fnmatch(p.name, pat) or a.match in p.name})
    names = [n for n in names if not any(x and x in n for x in a.skip.split(","))]
    cells = []
    for n in names:
        row = [d / n for d in dirs]
        cells.append((n, row))
    cols = (a.cols or len(dirs)) if len(dirs) > 1 else (a.cols or 4)   # 비교면 전·후 짝이 한 줄에 cols/2개
    f, pad, lab = font(18), 16, 30
    tiles = []
    for n, row in cells:
        for i, p in enumerate(row):
            t = thumb(p, a.width) if p.exists() else Image.new("RGB", (a.width, round(a.width * 0.6)), (230, 232, 236))
            cap = n.replace(".png", "") + ("" if len(dirs) == 1 else ("  전" if i == 0 else "  후"))
            if not p.exists():
                cap += " (없음)"
            tiles.append((cap, t))
    rows = [tiles[i:i + cols] for i in range(0, len(tiles), cols)]
    hs = [max(t.height for _, t in r) + lab + pad for r in rows]
    W = cols * (a.width + pad) + pad
    H = sum(hs) + pad
    sheet = Image.new("RGB", (W, H), (214, 219, 226))
    d = ImageDraw.Draw(sheet)
    y = pad
    for r, h in zip(rows, hs):
        x = pad
        for cap, t in r:
            d.text((x, y), cap, fill=(20, 28, 40), font=f)
            sheet.paste(t, (x, y + lab))
            d.rectangle([x - 1, y + lab - 1, x + t.width, y + lab + t.height], outline=(60, 70, 85))
            x += a.width + pad
        y += h
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(a.out, optimize=True)
    print(f"{len(cells)} 장 -> {a.out} ({W}x{H})")


if __name__ == "__main__":
    main()
