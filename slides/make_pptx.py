"""slides/render/slide-NN.png(slides/export.py가 만든 1920x1080) -> slides/midterm.pptx (그림 기반, 발표자 노트 포함)

    slides/.venv/bin/python slides/make_pptx.py

슬라이드마다 렌더 그림 한 장을 꽉 채워 넣고(글자는 그림이라 PowerPoint에서 못 고침, 고칠 곳은 build.py),
발표자 노트는 slides/script.md의 '## N.' 절, 그림 대체 글자는 index.html의 슬라이드 제목을 쓴다.
core.xml 설명에 numbers.json sha256을 적는다(tests/test_numbers.py가 지금 파일과 비교).
"""
import hashlib
import html
import re
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu, Inches

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RENDER = HERE / "render"
OUT = HERE / "midterm.pptx"
N = 20


def notes_from_script():
    src = (HERE / "script.md").read_text(encoding="utf-8")
    parts = re.split(r"^## (\d+)\. .*$", src, flags=re.M)
    notes = {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts), 2)}
    assert sorted(notes) == list(range(1, N + 1)), sorted(notes)
    return notes


def titles_from_deck():
    doc = (HERE / "deck" / "index.html").read_text(encoding="utf-8")
    titles = [html.unescape(t) for t in re.findall(r'<section class="slide[^"]*" id="s\d+" aria-label="([^"]*)"', doc)]
    assert len(titles) == N, len(titles)
    return titles


def main():
    sha = hashlib.sha256((ROOT / "results" / "numbers.json").read_bytes()).hexdigest()
    deck_html = (HERE / "deck" / "index.html").read_text(encoding="utf-8")
    assert sha in deck_html, "deck/index.html이 지금 numbers.json으로 빌드되지 않음: python slides/build.py && python slides/export.py 먼저"
    shots = [RENDER / f"slide-{i:02d}.png" for i in range(1, N + 1)]
    missing = [p.name for p in shots if not p.exists()]
    assert not missing, f"렌더 그림 없음 {missing}: python slides/export.py 먼저"
    newest_input = max((HERE / "deck" / "index.html").stat().st_mtime, (HERE / "deck" / "deck.css").stat().st_mtime)
    assert min(p.stat().st_mtime for p in shots) >= newest_input, "렌더 그림이 index.html/deck.css보다 오래됨: python slides/export.py 다시"

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.core_properties.title = "AXIS 중간보고"
    prs.core_properties.author = "AXIS 4팀"
    prs.core_properties.comments = "numbers.json sha256 " + sha + " (그림 기반, slides/deck/index.html에서 렌더)"
    notes, titles = notes_from_script(), titles_from_deck()
    for i, (png, title) in enumerate(zip(shots, titles), start=1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        pic = slide.shapes.add_picture(str(png), Emu(0), Emu(0), width=prs.slide_width, height=prs.slide_height)
        pic.name = f"slide {i}"
        pic._element.nvPicPr.cNvPr.set("descr", title)
        slide.notes_slide.notes_text_frame.text = notes[i]
    prs.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(prs.slides)} slides, image-based, notes from script.md)")


if __name__ == "__main__":
    main()
