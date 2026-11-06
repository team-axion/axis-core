"""실사이트 지도 정확도(작은 표본, 손 라벨). docs/graph-accuracy.md §6.

    python -m eval.graphacc_realsite sample --site govuk        # 표본 정하기 + 필요한 쪽만 예의 있게 받기 + 읽기 카드
    python -m eval.graphacc_realsite score --site govuk         # 손 라벨(pass1/pass2) 채점 + 자기 일치도

realsite 평가의 HAR(eval/cache/realsite, git 무시)는 이 체크아웃과 다른 작업 트리 어디에도 남아 있지 않아서(2026-11-06 확인),
읽기용 HTML만 직접 받는다: 익명 GET, robots.txt(*, data.go.kr은 Googlebot 묶음도), 요청 사이 2 s, 사이트당 60쪽 상한,
429/403이면 그 사이트 멈춤, JS 실행 없음(HTML만), 폼 제출 없음. 받은 HTML은 eval/cache/graphacc/(git 무시), 받은 기록은
results/graph-accuracy/realsite/<site>/fetch_log.jsonl.

표본(seed 0, 지도와 받은 HTML에서 결정적으로):
  쌍(pairs): 화면 인스턴스 = 지도 상태의 sample_urls + 지도 링크 행동의 실제 href(출발 화면 HTML에서 이름으로 찾음)와 그 행동의
    지도 dst. 지도가 '같은 상태'라고 한 쌍 15 + '다른 상태'라고 한 쌍 15(같은 템플릿 묶음 우선).
  행동(actions): 채점 종류(click/submit/hover) 행동 중 무작위 20 → 진짜 도착과 위험을 손으로.
  위험 표시(flagged): 지도가 위험 yes로 단 행동의 (role, 이름) 전부 → 진짜 되돌릴 수 없는지 손으로(정밀도).
  사전 표본 clickable 10: 지도를 보기 전에 시작 화면 HTML의 링크/버튼에서 무작위 → 지도에 있나(발견), 도착이 맞나.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from itertools import combinations
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402

CACHE = ROOT / "eval" / "cache" / "graphacc"
OUT = ROOT / "results" / "graph-accuracy" / "realsite"
UA = "AXIS-graphacc/0.1 (university capstone research; read-only, 1 page per 2s)"
SITES = {"govuk": {"base": "https://www.gov.uk", "agents": ["*"]},
         "datago": {"base": "https://www.data.go.kr", "agents": ["*", "Googlebot"]}}
CAP, DELAY = 60, 2.0
N_SAME, N_DIFF, N_ACT, N_CLICK = 15, 15, 20, 10


# ───────────── 받기 ─────────────
class Fetcher:
    def __init__(self, site: str):
        self.site, self.base = site, SITES[site]["base"]
        self.dir = CACHE / site
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = OUT / site / "fetch_log.jsonl"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.n = sum(1 for _ in self.log.open()) if self.log.exists() else 0
        self.stopped = False
        self.rp = []
        for agent in SITES[site]["agents"]:
            rp = urllib.robotparser.RobotFileParser(self.base + "/robots.txt")
            rp.read()
            self.rp.append((agent, rp))
        self.last = 0.0

    def path(self, url: str) -> Path:
        return self.dir / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".html")

    def allowed(self, url: str) -> bool:
        return all(rp.can_fetch(agent, url) for agent, rp in self.rp)

    def get(self, url: str) -> str | None:
        p = self.path(url)
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")
        if self.stopped or self.n >= CAP or not self.allowed(url):
            return None
        time.sleep(max(0.0, DELAY - (time.time() - self.last)))
        rec = {"url": url, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", errors="replace")
                rec |= {"status": r.status, "final": r.geturl()}
        except urllib.error.HTTPError as e:
            body, rec["status"] = None, e.code
            if e.code in (403, 429):
                self.stopped = True
        except Exception as e:  # noqa: BLE001
            body, rec["error"] = None, type(e).__name__
        self.last = time.time()
        self.n += 1
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if body is not None:
            p.write_text(body, encoding="utf-8")
        return body


# ───────────── 읽기 ─────────────
class Page(HTMLParser):
    """HTML에서 읽기 카드 재료: 제목, h1/h2/h3, 빵부스러기, 폼, 링크(이름, href), 버튼."""

    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.title, self.h, self.links, self.buttons, self.forms, self.crumbs = "", [], [], [], [], []
        self._stack, self._a, self._btn, self._hx, self._in_title, self._crumb = [], None, None, None, False, 0
        self._skip = 0
        self.meta, self.text = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in ("h1", "h2", "h3", "h4"):
            self._hx = [tag, ""]
        if tag == "meta" and (a.get("name") == "description" or a.get("property") == "og:title") and a.get("content"):
            self.meta.append(a["content"][:160])
        if tag == "a" and a.get("href"):
            raw = a["href"].strip()
            js = re.search(r"fn_movePage\([^)]*'(/[^']+)'\)|location\.href\s*=\s*'(/[^']+)'", (a.get("onclick") or "") + raw)
            if js:                                 # data.go.kr: href="#" + onclick 이동(목적지 경로가 인자에 있음)
                raw = js.group(1) or js.group(2)
            elif raw.startswith("#") or raw.lower().startswith("javascript:"):
                raw = ""                           # 목적지를 HTML만으로 모름
            self._a = {"href": urljoin(self.url, raw) if raw else "", "text": a.get("aria-label") or "", "target": a.get("target"),
                       "_aria": bool(a.get("aria-label"))}
        if tag == "button" or a.get("role") == "button":
            self._btn = {"text": a.get("aria-label") or "", "expanded": a.get("aria-expanded"),
                         "type": a.get("type"), "controls": a.get("aria-controls"), "_aria": bool(a.get("aria-label"))}
        if tag == "form":
            self.forms.append({"method": (a.get("method") or "get").lower(), "action": a.get("action") or "", "fields": []})
        if tag in ("input", "select", "textarea") and self.forms and a.get("type") not in ("hidden", "submit"):
            self.forms[-1]["fields"].append(a.get("aria-label") or a.get("name") or a.get("id") or tag)
        if tag in ("nav", "ol", "div") and re.search(r"breadcrumb|location|navi_path", " ".join(
                [a.get("aria-label") or "", a.get("class") or ""]), re.I):
            self._crumb += 1
        self._stack.append(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in ("h1", "h2", "h3", "h4") and self._hx:
            t = " ".join(self._hx[1].split())
            if t:
                self.h.append((self._hx[0], t[:120]))
            self._hx = None
        if tag == "a" and self._a:
            self._a["text"] = " ".join(self._a.pop("_aria") and self._a["text"].split() or self._a["text"].split())
            self.links.append(self._a)
            if self._crumb:
                self.crumbs.append(self._a["text"])
            self._a = None
        if tag == "button" and self._btn:
            self._btn.pop("_aria")
            self._btn["text"] = " ".join(self._btn["text"].split())
            self.buttons.append(self._btn)
            self._btn = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        if self._hx:
            self._hx[1] += data
        t = " ".join(data.split())
        if len(t) > 1:
            self.text.append(t)
        if self._a is not None and not self._a["_aria"]:
            self._a["text"] += data
        if self._btn is not None and not self._btn["_aria"]:
            self._btn["text"] += data


def parse(url: str, html: str) -> Page:
    p = Page(url)
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001
        pass
    p.title = " ".join(p.title.split())
    return p


def card(pq: str, pg: Page | None, base: str, chrome: set = frozenset()) -> str:
    """chrome = 여러 쪽에 다 나오는 제목/글(머리말·메뉴)이라 화면 구분에 안 쓰는 것."""
    if pg is None:
        return f"### {pq}\n(못 받음: robots/상한/오류)\n"
    same = [x for x in pg.links if x["href"].startswith(base)]
    hs = "; ".join(f"{t}:{x}" for t, x in pg.h if x not in chrome)[:400]
    body = " ".join(x for x in pg.text if x not in chrome and len(x) > 3)[:300]
    forms = "; ".join(f"{f['method']} {urlparse(f['action']).path or '(same)'} [{', '.join(f['fields'][:6])}]"
                      for f in pg.forms[:4])
    return (f"### {pq}\n- title: {pg.title[:120]}\n- meta: {' | '.join(pg.meta[:2])}\n- headings: {hs}\n"
            f"- forms: {forms or '-'}\n- text: {body}\n- links: {len(pg.links)} (same-origin {len(same)}), "
            f"buttons: {len(pg.buttons)}\n")


def chrome_of(pages: dict) -> set:
    from collections import Counter
    got = [pg for pg in pages.values() if pg]
    c = Counter(x for pg in got for x in {t for _, t in pg.h} | set(pg.text))
    return {x for x, n in c.items() if n >= max(2, 0.6 * len(got))}


def href_for(pg: Page, name: str, nth: int = 0) -> str | None:
    if pg is None or not name:
        return None
    n = " ".join(name.split())
    hits = [x["href"] for x in pg.links if x["text"] == n]
    h = hits[min(nth, len(hits) - 1)] if hits else None
    return h or None


def pq_of(url: str) -> str:
    u = urlparse(url)
    return (u.path or "/") + (f"?{u.query}" if u.query else "")


# ───────────── 표본 ─────────────
def sample(site: str) -> dict:
    gv = M.load_version(M.resolve_active(ROOT / "maps" / site))
    f = Fetcher(site)
    base = f.base
    rng = random.Random(0)
    out = OUT / site
    # 0) 지도를 보기 전 고정: 시작 화면 HTML의 clickable 10개(Crawljax식 사전 표본). 지도 행동 목록은 안 씀
    home = f.get(base + "/")
    hp = parse(base + "/", home or "")
    cl = [{"role": "link", "name": x["text"], "href": x["href"]} for x in hp.links if x["text"] and len(x["text"]) <= 80]
    cl += [{"role": "button", "name": b["text"], "href": None} for b in hp.buttons if b["text"]]
    seen, uniq = set(), []
    for c in cl:
        if (c["role"], c["name"]) not in seen:
            seen.add((c["role"], c["name"]))
            uniq.append(c)
    clickables = rng.sample(uniq, min(N_CLICK, len(uniq)))
    # 1) 화면 인스턴스: 지도 상태의 sample_urls + 지도 링크 행동의 href
    pages: dict[str, Page | None] = {}

    def page(pq):
        if pq not in pages:
            html = f.get(base + pq)
            pages[pq] = parse(base + pq, html) if html else None
        return pages[pq]

    inst = {}          # (pq, state_id) 인스턴스
    for s in gv.state_list:
        for u in s.sample_urls[:3]:
            inst.setdefault((u, s.state_id), "sample")
    for s in gv.state_list:
        if s.sample_urls and s.url_reachable is not False:
            page(s.sample_urls[0])
    for a in gv.action_list:
        if a.kind == "click" and a.dst_state and a.locator and a.locator.role == "link" and a.locator.name:
            src = gv.states[a.src_state]
            if not src.sample_urls:
                continue
            h = href_for(pages.get(src.sample_urls[0]), a.locator.name, a.locator.nth)
            if h and h.startswith(base) and gv.states[a.dst_state].ui.key() == "o=;e=;s=":
                inst.setdefault((pq_of(h).split("#")[0], a.dst_state), "href:" + a.action_id)
    by_state = {}
    for (pq, sid) in inst:
        by_state.setdefault(sid, set()).add(pq)
    # 2) 쌍: 지도 같음(같은 state_id, 다른 URL) / 지도 다름(다른 state_id, 같은 템플릿 첫 칸 우선)
    same = sorted({tuple(sorted(p)) + (sid,) for sid, ps in by_state.items() for p in combinations(sorted(ps), 2)})
    same = rng.sample(same, min(N_SAME, len(same)))
    allp = sorted(inst)
    diff = [(a, b) for a, b in combinations(allp, 2) if a[1] != b[1] and a[0] != b[0]]
    fam = lambda x: x[0].split("/")[1] if "/" in x[0] else ""  # noqa: E731
    near = [d for d in diff if fam(d[0]) == fam(d[1])]
    rng.shuffle(near)
    rest = [d for d in diff if d not in near]
    rng.shuffle(rest)
    n_diff = N_SAME + N_DIFF - len(same)          # 지도 같음 쌍이 모자라면 다름 쌍으로 채워 사이트당 30
    diff = (near[: n_diff // 2] + rest)[:n_diff]
    pairs = [{"pid": f"p{i:02d}", "a": a, "b": b, "map_same": True, "map_state": sid} for i, (a, b, sid) in enumerate(same)]
    pairs += [{"pid": f"p{len(same) + i:02d}", "a": a[0], "b": b[0], "map_same": False, "map_state": [a[1], b[1]]}
              for i, (a, b) in enumerate(diff)]
    # 3) 행동 무작위 20 + 위험 표시 전부
    scored = sorted([a for a in gv.action_list if a.kind in ("click", "submit", "hover") and a.locator],
                    key=lambda a: a.action_id)
    acts = rng.sample(scored, min(N_ACT, len(scored)))
    flagged = {}
    for a in scored:
        if a.risk.irreversible == "yes":
            flagged.setdefault((a.locator.role, a.locator.name), a)
    for p in pairs:
        page(p["a"]), page(p["b"])
    actions = []
    for a in acts:
        src = gv.states[a.src_state]
        sp = src.sample_urls[0] if src.sample_urls else None
        h = href_for(pages.get(sp) if sp else None, a.locator.name or "", a.locator.nth)
        actions.append({"action_id": a.action_id, "src": sp, "src_ui": src.ui.key(), "kind": a.kind,
                        "role": a.locator.role, "name": a.locator.name, "region": a.region, "href": h,
                        "map_dst": a.dst_state, "map_dst_tmpl": gv.states[a.dst_state].url_template if a.dst_state else None,
                        "map_dst_ui": gv.states[a.dst_state].ui.key() if a.dst_state else None,
                        "map_reason": a.dst_unknown_reason, "map_risk": a.risk.irreversible,
                        "note": a.note})
        if h and h.startswith(base):
            page(pq_of(h).split("#")[0])
    plan = {"site": site, "version_id": gv.manifest.version_id, "clickables": clickables, "pairs": pairs,
            "actions": actions, "flagged": [{"role": r, "name": n, "action_id": a.action_id,
                                             "evidence": [e.detail for e in a.risk.evidence][:2]}
                                            for (r, n), a in sorted(flagged.items(), key=lambda kv: str(kv[0]))],
            "fetched": f.n, "stopped": f.stopped}
    (out / "sample.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    chrome = chrome_of(pages)
    cards = [card(pq, pg, base, chrome) for pq, pg in sorted(pages.items())]
    (out / "cards.md").write_text(f"# {site} 읽기 카드 (HTML만, JS 없음)\n\n" + "\n".join(cards), encoding="utf-8")
    print(f"{site}: pairs {len(pairs)} (same {len(same)}), actions {len(actions)}, flagged {len(flagged)}, "
          f"clickables {len(clickables)}, pages {len(pages)}, fetched total {f.n}, stopped {f.stopped}")
    return plan


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["sample", "score"])
    ap.add_argument("--site", required=True, choices=list(SITES))
    a = ap.parse_args(argv)
    if a.cmd == "sample":
        sample(a.site)
    else:
        from eval.graphacc_realsite_score import score
        score(a.site)
    return 0


if __name__ == "__main__":
    sys.exit(main())
