"""slides/deck/index.html -> slides/midterm.pdf + slides/render/slide-NN.png (1920x1080), 넘침 검사 포함.

    python slides/export.py            # PDF + PNG + 검사 (프로젝트 venv: playwright)
    python slides/check.py             # 검사만

헤드리스 Chromium(playwright)으로 print 미디어(1920x1080 한 장 = 한 쪽)를 그대로 쓴다.
검사: 슬라이드마다 (1) 슬라이드 밖으로 나간 요소, (2) 글자가 상자를 넘친 요소(scroll > client),
(3) 본문(.slide-body)이 머리/꼬리 줄과 겹치는지, (4) 못 읽은 그림, (5) Pretendard가 실제로 쓰였는지.
문제 수를 찍고 0이 아니면 종료 코드 1.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
DECK = HERE / "deck" / "index.html"
PDF = HERE / "midterm.pdf"
RENDER = HERE / "render"
W, H = 1920, 1080

CHECK_JS = """
() => {
  const out = [];
  const slides = [...document.querySelectorAll('section.slide')];
  slides.forEach((s, i) => {
    const n = i + 1, sr = s.getBoundingClientRect();
    if (Math.round(sr.width) !== 1920 || Math.round(sr.height) !== 1080) out.push(`${n}: 슬라이드 크기 ${sr.width}x${sr.height}`);
    const body = s.querySelector('.slide-body').getBoundingClientRect();
    const foot = s.querySelector('.slide-foot').getBoundingClientRect();
    for (const el of s.querySelectorAll('.slide-body *')) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const tag = el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : '');
      const txt = (el.textContent || '').trim().slice(0, 40);
      if (r.right > sr.right + 1 || r.bottom > sr.bottom + 1 || r.left < sr.left - 1) out.push(`${n}: 슬라이드 밖 ${tag} "${txt}"`);
      else if (r.bottom > foot.top + 1 && !el.closest('.slide-foot')) out.push(`${n}: 꼬리 줄과 겹침 ${tag} bottom ${Math.round(r.bottom - sr.top)} > ${Math.round(foot.top - sr.top)} "${txt}"`);
      const cs = getComputedStyle(el);
      if (el.scrollWidth > el.clientWidth + 2 && cs.overflowX !== 'visible' && el.clientWidth) out.push(`${n}: 가로 넘침 ${tag} "${txt}"`);
      if (el.scrollHeight > el.clientHeight + 2 && cs.overflowY !== 'visible' && el.clientHeight) out.push(`${n}: 세로 넘침 ${tag} "${txt}"`);
    }
    // 상자(.well)가 그 밖의 글자를 덮는지(넘친 목록 글자가 다음 상자 밑으로 들어가는 경우, narrative-v4에서 더함)
    const leaves = [...s.querySelectorAll('.slide-body p, .slide-body td, .slide-body th, .slide-body h3')].filter(e => e.textContent.trim());
    for (const w of s.querySelectorAll('.slide-body .well')) {
      const wr = w.getBoundingClientRect();
      for (const el of leaves) {
        if (w.contains(el) || el.contains(w)) continue;
        const r = el.getBoundingClientRect();
        const ox = Math.min(r.right, wr.right) - Math.max(r.left, wr.left), oy = Math.min(r.bottom, wr.bottom) - Math.max(r.top, wr.top);
        if (ox > 4 && oy > 4) out.push(`${n}: 상자와 겹침 ${el.tagName.toLowerCase()} "${(el.textContent || '').trim().slice(0, 40)}"`);
      }
    }
    for (const img of s.querySelectorAll('img')) if (!img.complete || !img.naturalWidth) out.push(`${n}: 그림 못 읽음 ${img.getAttribute('src')}`);
  });
  if (slides.length !== 20) out.push(`슬라이드 ${slides.length}장 (20장이어야 함)`);
  return out;
}
"""


def open_deck(pw):
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    page.emulate_media(media="print")
    page.goto(DECK.as_uri())
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")
    return browser, page


def check(page):
    problems = page.evaluate(CHECK_JS)
    fonts = page.evaluate("[...document.fonts].filter(f => f.status === 'loaded').map(f => f.family)")
    used = page.evaluate("""() => { const c = document.createElement('canvas').getContext('2d');
        c.font = '30px Pretendard'; const a = c.measureText('가나다라마바사').width;
        c.font = '30px monospace'; const b = c.measureText('가나다라마바사').width; return a !== b; }""")
    if not used:
        problems.append("Pretendard 글꼴을 못 찾음(시스템에 설치 필요, 없으면 Apple SD Gothic Neo로 대체됨)")
    return problems, fonts


def export(page):
    RENDER.mkdir(exist_ok=True)
    for old in RENDER.glob("slide-*.png"):
        old.unlink()
    # 요소 screenshot은 print 미디어에서 위치가 어긋나서, 전체 페이지에서 슬라이드 자리를 잘라 낸다
    tops = page.evaluate("[...document.querySelectorAll('section.slide')].map(s => s.getBoundingClientRect().top + scrollY)")
    for i, top in enumerate(tops, start=1):
        page.screenshot(path=str(RENDER / f"slide-{i:02d}.png"), full_page=True, clip={"x": 0, "y": top, "width": W, "height": H})
    page.pdf(path=str(PDF), width=f"{W}px", height=f"{H}px", print_background=True, prefer_css_page_size=True)


def main(do_export=True):
    with sync_playwright() as pw:
        browser, page = open_deck(pw)
        problems, _ = check(page)
        if do_export:
            export(page)
            print(f"wrote {PDF.relative_to(HERE.parent)} and {len(list(RENDER.glob('slide-*.png')))} PNGs in {RENDER.relative_to(HERE.parent)}/")
        browser.close()
    for p in problems:
        print("  " + p)
    print(f"problems: {len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
