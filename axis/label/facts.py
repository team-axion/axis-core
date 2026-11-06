"""화면 사실(page facts) 뽑기: 상태마다 sample_urls[0]의 HTML에서 결정적으로 제목들, 경로(breadcrumb), 본문 발췌,
폼 칸 이름을 뽑아 버전 디렉터리에 facts/<facts_set>.jsonl(+meta)로 추가한다(labels/처럼 추가만, 지도 해시 밖).

    python -m axis.label.facts <버전 디렉터리> [--facts-set fs-html-v1] [--fixture mini-admin|saesol-gov|riverside-lib]
                                                [--max-loads 30] [--delay 1.5] [--dry-run]

- --fixture를 주면 로컬 픽스처 서버를 띄워서 읽고, 안 주면 manifest.base_url에 익명 GET(robots.txt(axis.crawl.robots)
  지킴, 요청 사이 --delay초, 문서 --max-loads개 상한, 403/429/503/봇 확인 페이지면 바로 멈춤). JS는 실행 안 함(서버가 그린 HTML만).
- 같은 URL에 UI만 다른 상태(메뉴/대화상자/탭)는 같은 사실을 받는다. 그 상태만의 차이는 라벨러가 지도(ui, 새로 보이는 요소)에서 만든다.
- 개인정보/변하는 값: 숫자, 날짜, 이메일, 전화번호는 지운다. 사이트 페이지 절반 이상에 나오는 문단/제목(쿠키 배너, 공통 메뉴)은 뺀다.
- 지도에 빌더가 넣는 것이 원래 자리지만(빌드 때 관측기), 이번 브랜치는 빌더(axis/build)를 안 건드리고 뒤에 채운다(백필 = 변환).
"""
from __future__ import annotations

import argparse
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from axis.build._paths import models as M
from axis.crawl import robots

EXTRACTOR = "facts-v1"
UA = "axis-core-research/0.1 (graduation project; anonymous GET of public pages)"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "select"}
BLOCK = {"p", "li", "div", "section", "article", "td", "th", "dd", "dt", "h1", "h2", "h3", "h4", "h5", "h6", "tr",
         "blockquote", "figcaption", "summary", "caption", "label", "legend", "a", "button"}
CHROME_TAGS = {"header", "nav", "footer", "aside"}
CHROME_ROLES = {"banner", "navigation", "contentinfo", "complementary", "search"}
_email = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_phone = re.compile(r"\+?\d[\d\s().-]{6,}\d")
_num = re.compile(r"\d+(?:[.,:/\-]\d+)*")
_ws = re.compile(r"\s+")
# 개인 정보처럼 보이는 '항목: 값' 문단은 통째로 버린다(로그인 없는 크롤이라 드물지만 픽스처 마이페이지에 있음)
_personal = re.compile(r"(?:(?:이름|성명|주소|생년월일|연락처|전화|휴대폰|계좌|회원번호|name|address|date of birth|phone|account no)\s*[:：])"
                       r"|card ending|카드 끝자리", re.I)


def scrub(t: str) -> str:
    """이메일/전화/숫자/날짜를 지우고 공백을 접는다."""
    t = _phone.sub(" ", _email.sub(" ", M.norm_ws(t)))
    t = _num.sub(" ", t)
    t = re.sub(r"\(\s*\)|\[\s*\]", " ", t)
    return _ws.sub(" ", t).strip(" ,.-|·")


class _P(HTMLParser):
    """한 번 훑으며 (구역, 문단) 조각을 모은다. 숨은 요소(hidden, aria-hidden, display:none)와 script류는 건너뜀."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, dict]] = []
        self.blocks: list[tuple[str, str, str]] = []   # (종류 heading|text|crumb|label, 구역 main|chrome, 글)
        self.cur: list[str] = []
        self.cur_kind = "text"
        self.title = ""
        self._in_title = False

    def _flag(self, name: str) -> bool:
        return any(f.get(name) for _, f in self.stack)

    def _flush(self):
        t = M.norm_ws(" ".join(self.cur))
        if t:
            self.blocks.append((self.cur_kind, "chrome" if self._flag("chrome") else "main", t))
        self.cur, self.cur_kind = [], "text"

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        if tag in VOID:
            if tag == "input" and not self._flag("hide") and a.get("type", "text") not in ("hidden", "submit", "button"):
                lab = a.get("aria-label") or a.get("placeholder")
                if lab:
                    self.blocks.append(("label", "chrome" if self._flag("chrome") else "main", M.norm_ws(lab)))
            return
        if tag in BLOCK:
            self._flush()
        style = a.get("style", "").replace(" ", "").lower()
        cls = a.get("class", "").lower()
        aria = a.get("aria-label", "").lower()
        f = {"hide": tag in SKIP or "hidden" in a or a.get("aria-hidden") == "true" or "display:none" in style,
             "chrome": tag in CHROME_TAGS or a.get("role") in CHROME_ROLES,
             "crumb": "breadcrumb" in cls or "breadcrumb" in aria or "경로" in aria or "현재 위치" in aria or "location" in cls}
        if tag == "textarea" and (a.get("aria-label") or a.get("placeholder")):
            self.blocks.append(("label", "main", M.norm_ws(a.get("aria-label") or a.get("placeholder"))))
        self.stack.append((tag, f))
        if tag in ("h1", "h2", "h3"):
            self.cur_kind = "heading"
        elif tag in ("label", "legend"):
            self.cur_kind = "label"

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in VOID or not any(t == tag for t, _ in self.stack):
            return
        if tag in BLOCK:
            self._flush()
        while self.stack:
            t, _ = self.stack.pop()
            if t == tag:
                break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._flag("hide") or not data.strip():
            return
        if self._flag("crumb") and self.cur_kind == "text":
            self.cur_kind = "crumb"
        self.cur.append(data)

    def close(self):
        super().close()
        self._flush()


def extract(html: str) -> dict:
    """HTML -> {headings, breadcrumb, paras(본문 문단들), form_labels}. 사이트 공통 조각 빼기 전 날것."""
    p = _P()
    p.feed(html)
    p.close()
    out = {"headings": [], "breadcrumb": [], "paras": [], "form_labels": []}
    for kind, zone, t in p.blocks:
        if _personal.search(t):
            continue
        t = scrub(t)
        if len(t) < 2:
            continue
        if kind == "heading":
            out["headings"].append(t)
        elif kind == "crumb":
            out["breadcrumb"].append(t)
        elif kind == "label":
            out["form_labels"].append(t[:60])
        elif zone == "main" and len(t) >= 15:     # 짧은 조각(버튼/링크 이름)은 지도에 이미 있음
            out["paras"].append(t)
    for k in out:
        out[k] = list(dict.fromkeys(out[k]))
    return out


def dechrome(pages: dict[str, dict]) -> dict[str, dict]:
    """페이지 절반 이상에 나오는 제목/문단(쿠키 배너, 공통 안내)을 뺀다(페이지 3개 이상일 때)."""
    n = len(pages)
    if n <= 2:
        return pages
    cnt: dict[str, int] = {}
    for d in pages.values():
        for t in set(d["headings"] + d["paras"]):
            cnt[t] = cnt.get(t, 0) + 1
    common = {t for t, c in cnt.items() if c >= n / 2}
    return {u: {**d, "headings": [t for t in d["headings"] if t not in common],
                "paras": [t for t in d["paras"] if t not in common]} for u, d in pages.items()}


def to_facts(state_id: str, url: str, d: dict, max_text: int = 600) -> M.PageFacts:
    text = ""
    for t in d["paras"]:
        if len(text) + len(t) + 1 > max_text:
            text += (" " + t)[: max(0, max_text - len(text))]
            break
        text += (" " if text else "") + t
    return M.PageFacts(state_id=state_id, url=url, headings=[h[:80] for h in d["headings"][:12]],
                       breadcrumb=[b[:40] for b in d["breadcrumb"][:8]], text=text.strip()[:800],
                       form_labels=d["form_labels"][:20])


class Stop(RuntimeError):
    pass


_BOT = re.compile(r"captcha|are you a robot|access denied|just a moment|attention required", re.I)


CACHE = Path(__file__).resolve().parents[2] / ".cache" / "facts"   # 받은 HTML(git 무시). 추출 규칙만 바꿀 때 다시 안 받음


def _cache_path(base: str, u: str) -> Path:
    import hashlib
    return CACHE / re.sub(r"\W+", "_", base) / (hashlib.sha1(u.encode()).hexdigest()[:16] + ".html")


def fetch_live(base: str, paths: list[str], max_loads: int, delay: float) -> tuple[dict[str, str], int, list[str]]:
    """익명 GET. 반환 (경로 -> html, 문서 로드 수, 메모). 403/429/503/봇 확인이면 Stop. 캐시에 있으면 안 받음(로드 0)."""
    notes, out = [], {}
    for u in paths:
        if _cache_path(base, u).exists():
            out[u] = _cache_path(base, u).read_text(encoding="utf-8")
    paths = [u for u in paths if u not in out]
    if not paths:
        return out, 0, ["전부 캐시"]
    try:
        rtxt = urllib.request.urlopen(urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA}),
                                      timeout=20).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 503):
            raise Stop(f"robots.txt HTTP {e.code}")
        rtxt = ""
    groups = robots.parse(rtxt)
    rules = robots.rules_for(groups, "axis-builder") + robots.rules_for(groups, "*")
    import http.cookiejar
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))  # 세션 쿠키 뒤 302(건국대)
    loads = 1
    for u in paths:
        if loads >= max_loads:
            notes.append(f"상한 {max_loads}: {u} 이후 안 읽음")
            break
        if not robots.allowed(rules, base + u):
            notes.append(f"robots 금지: {u}")
            continue
        time.sleep(delay)
        loads += 1
        try:
            with opener.open(urllib.request.Request(base + u, headers={"User-Agent": UA,
                                                                                   "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.5"}),
                                        timeout=25) as r:
                html = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429, 503) or e.headers.get("Retry-After"):
                raise Stop(f"{u}: HTTP {e.code} -> 멈춤")
            notes.append(f"{u}: HTTP {e.code}")
            continue
        except (urllib.error.URLError, TimeoutError) as e:
            notes.append(f"{u}: {str(e)[:80]}")
            continue
        if _BOT.search(html[:5000]) and len(html) < 20000:
            raise Stop(f"{u}: 봇 확인 페이지로 보임 -> 멈춤")
        out[u] = html
        _cache_path(base, u).parent.mkdir(parents=True, exist_ok=True)
        _cache_path(base, u).write_text(html, encoding="utf-8")
    return out, loads, notes


def fetch_fixture(site: str, paths: list[str]) -> tuple[dict[str, str], int, list[str]]:
    from tests.fixtures import mini_admin, riverside_lib, saesol_gov, shop_site
    fx = {"mini-admin": mini_admin, "saesol-gov": saesol_gov, "riverside-lib": riverside_lib, "shop-site": shop_site}[site]
    srv, origin = fx.serve()
    out, notes = {}, []
    try:
        for u in paths:
            try:
                with urllib.request.urlopen(origin + u, timeout=10) as r:
                    out[u] = r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                notes.append(f"{u}: HTTP {e.code}")
    finally:
        srv.shutdown()
    return out, len(paths), notes


def build(gv: M.GraphVersion, facts_set: str, fixture: str | None = None, max_loads: int = 30,
          delay: float = 1.5) -> tuple[M.FactsMeta, list[M.PageFacts], list[str]]:
    paths = sorted({s.sample_urls[0] for s in gv.state_list if s.sample_urls})
    if fixture:
        htmls, loads, notes = fetch_fixture(fixture, paths)
    else:
        htmls, loads, notes = fetch_live(gv.manifest.base_url.rstrip("/"), paths, max_loads, max(delay, 1.0))
    pages = dechrome({u: extract(h) for u, h in htmls.items()})
    rows = [to_facts(s.state_id, s.sample_urls[0], pages[s.sample_urls[0]])
            for s in gv.state_list if s.sample_urls and s.sample_urls[0] in pages]
    meta = M.FactsMeta(facts_set=facts_set, extractor=EXTRACTOR, source="fixture" if fixture else "live",
                       created_at=M.utcnow(), page_loads=loads,
                       notes=f"axis.label.facts {EXTRACTOR}, 상태 {len(rows)}/{len(gv.state_list)}, " + "; ".join(notes)[:400])
    return meta, rows, notes


def write_facts(vdir: Path, meta: M.FactsMeta, rows: list[M.PageFacts]) -> Path:
    """facts/<set>.meta.json + .jsonl 추가(같은 이름이 있으면 거부), 쓴 뒤 검증. 실패하면 방금 쓴 파일을 지운다."""
    mp = Path(vdir) / "facts" / f"{meta.facts_set}.meta.json"
    jp = mp.with_name(f"{meta.facts_set}.jsonl")
    if mp.exists() or jp.exists():
        raise FileExistsError(f"{mp} 이미 있음 (추가만, 고치려면 새 이름)")
    M.write_json(mp, meta)
    M.write_jsonl(jp, rows)
    try:
        errs = [e for e in M.validate(M.load_version(vdir)).errors if "FACTS" in e]
        if errs:
            raise ValueError(errs[:5])
    except Exception:
        mp.unlink(missing_ok=True)
        jp.unlink(missing_ok=True)
        raise
    return jp


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="화면 사실 뽑기 (labeler-v1 입력)")
    ap.add_argument("version_dir")
    ap.add_argument("--facts-set", default="fs-html-v1")
    ap.add_argument("--fixture", help="로컬 픽스처 이름(mini-admin, saesol-gov, riverside-lib, shop-site)")
    ap.add_argument("--max-loads", type=int, default=30)
    ap.add_argument("--delay", type=float, default=1.5)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    gv = M.load_version(a.version_dir)
    try:
        meta, rows, notes = build(gv, a.facts_set, a.fixture, a.max_loads, a.delay)
    except Stop as e:
        print("멈춤:", e)
        return 2
    print(f"{gv.manifest.version_id}: 상태 {len(rows)}/{len(gv.state_list)}, 문서 로드 {meta.page_loads}, 메모 {notes[:5]}")
    if a.dry_run:
        for r in rows:
            print(r.state_id, r.url, r.headings[:4], r.breadcrumb[:4], r.form_labels[:4], r.text[:160])
        return 0
    print("wrote", write_facts(Path(a.version_dir), meta, rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
