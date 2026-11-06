"""실사이트 지도 완전성 추정(정답 없음, LLM 0). docs/map-completeness.md §3.

realsite 평가의 HAR(eval/cache/realsite)는 어디에도 남아 있지 않다(docs/realsite.md §12, graph-accuracy §11). 그래서
  (c)(d)(e)(f)는 커밋된 지도/결과만으로(네트워크 0),
  (a)(b)는 HTML만 새로 조금 받는다(--fetch): 익명 GET, robots.txt(AXIS-builder + '*', data.go.kr은 Googlebot 묶음도, RFC 9309
      와일드카드는 axis.crawl.robots), 요청 사이 2 s, 사이트당 상한 CAP(robots.txt·사이트맵 포함), 리다이렉트는 손으로 따라가며
      한 번씩 셈(다른 호스트면 안 따라감), 403/429/503·Retry-After·cf-mitigated·봇 확인 제목이면 그 사이트 정지(장부에 남김,
      다시 안 엶), JS 실행 없음, 폼 제출 없음. dmv는 빌드 때 403으로 정지된 사이트라 받지 않는다.
  받은 HTML은 eval/cache/completeness/(git 무시), 받은 기록은 results/map-completeness/realsite/<site>/fetch_log.jsonl.

추정치:
  (a) 포화: HTML 링크 BFS(시작 화면부터, 문서 순서)로 받은 쪽 수 대비 새 URL 템플릿/발견 URL 수. 빌더 크롤과 같지 않다(JS 없음).
  (b) 독립 표본: sitemap.xml(robots.txt의 Sitemap: 줄, 없으면 /sitemap.xml)에서 무작위 URL N개, 그리고 BFS가 본 링크에서 무작위 N개
      → 지도 상태에 맞나(정확히 방문한 URL / URL 템플릿 / 첫 칸 '*' 같은 넓은 템플릿 빼고). Wilson 95% 구간.
      템플릿 단위 capture-recapture(Chapman)로 사이트 템플릿 수와 지도 몫 추정(독립 가정이 깨짐 → [추론]).
  (c)(d) 지도 카드(axis/pipeline/completeness.py): 도착 모름 사유, 깊이별 frontier, 상호작용 뒤 상태/행동.
  (e) 빌드 사이 안정성: 같은 크롤 HAR에서 depth 1로 다시 만든 지도(eval/maps/realsite-rq2), gov.uk 같은 설정 8일 간격 두 빌드.
  (f) 실사이트 과제(eval/tasks/realsite): 정답 목표가 지도에 있나(상태/행동, 링크만 있음, 없음), entry에서 plan()으로 가나,
      S0 에피소드(results/realsite/fix1, LLM 0) 실패를 '지도에 없음' vs '지도에 있는데 못 찾음/못 감'으로 나눔.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.crawl import robots as RB  # noqa: E402
from axis.crawl.urls import normalize, url_templates  # noqa: E402
from axis.pipeline import completeness as PC  # noqa: E402
from eval import graph_accuracy as GA  # noqa: E402

CACHE = ROOT / "eval" / "cache" / "completeness"
OUT = ROOT / "results" / "map-completeness" / "realsite"
UA = "AXIS-completeness/0.1 (university capstone research; read-only HTML, 1 request per 2s)"
SITES = {"govuk": {"base": "https://www.gov.uk", "agents": ["AXIS-builder", "*"]},
         "datago": {"base": "https://www.data.go.kr", "agents": ["AXIS-builder", "*", "Googlebot"]},
         "konkuk": {"base": "https://www.konkuk.ac.kr", "agents": ["AXIS-builder", "*"]},
         "sauce": {"base": "https://sauce-demo.myshopify.com", "agents": ["AXIS-builder", "*"]}}
MAP_ONLY = {"dmv": ROOT / "maps" / "dmv" / "dmv-20261106-829ece"}      # 빌드 중 403 정지: 받지 않음, 지도 카드만
CAP, DELAY, N_SAMPLE, MAX_SITEMAPS = 60, 2.0, 60, 2
STOP_TITLE = re.compile(r"just a moment|attention required|captcha|are you a robot|access denied|보안문자", re.I)
SKIP_EXT = re.compile(r"\.(pdf|jpe?g|png|gif|svg|zip|hwp|hwpx|docx?|xlsx?|pptx?|csv|mp4|mp3)(\?|$)", re.I)


# ───────────── 받기(예의 장치) ─────────────
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Fetcher:
    """사이트 하나. 상한/간격/robots/정지를 지키는 GET만. 캐시에 있으면 요청 0."""

    def __init__(self, site: str, cap: int = CAP, offline: bool = False, base: str | None = None,
                 agents: list[str] | None = None, cache: Path | None = None, out: Path | None = None):
        """base/agents/cache/out은 테스트(로컬 서버)용. 실사이트는 SITES 값."""
        self.site, self.cap, self.offline = site, cap, offline
        self.base = base or SITES[site]["base"]
        self.agents = agents or SITES[site]["agents"]
        self.host = urlparse(self.base).hostname
        self.dir = (cache or CACHE) / site
        self.dir.mkdir(parents=True, exist_ok=True)
        self.logp = (out or OUT) / site / "fetch_log.jsonl"
        self.logp.parent.mkdir(parents=True, exist_ok=True)
        old = [json.loads(x) for x in self.logp.open()] if self.logp.exists() else []
        self.n = sum(1 for r in old if r.get("counted"))
        # 이미 요청했는데 본문이 없었던 URL(리다이렉트/오류/robots/다른 호스트): 캐시 재실행에서 다시 요청하지 않고 같은 결과(None)
        self.none = {r["url"] for r in old if (r.get("counted") and r.get("status") != 200) or r.get("skipped")}
        self.final = {r["url"]: r["redirect"] for r in old if r.get("redirect")}
        rb = [r for r in old if r.get("counted") and r["url"].endswith("/robots.txt")]
        self.robots_404 = bool(rb) and 400 <= (rb[-1].get("status") or 0) < 500 and rb[-1].get("status") not in (401, 403, 429)
        ts = [r["at"] for r in old if r.get("at")]
        self.t_prev = time.mktime(time.strptime(ts[-1], "%Y-%m-%dT%H:%M:%S")) + 1 if ts else 0.0
        self.stopped = next((r["stop"] for r in old if r.get("stop")), None)
        self.last = self.t_prev        # 이전 실행의 마지막 요청(초 단위 기록 + 1 s)부터 간격을 잼
        self.opener = urllib.request.build_opener(_NoRedirect)
        self.rules = None
        self.robots_txt = ""

    def _log(self, rec: dict) -> None:
        with self.logp.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def path(self, url: str) -> Path:
        return self.dir / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".body")

    def load_robots(self) -> None:
        txt = self.get(self.base + "/robots.txt", robots=True)
        if txt is None:
            # RFC 9309: 404 등 4xx는 전부 허용, 못 받음(5xx/연결 실패/상한/정지)은 전부 금지
            self.rules = None if self.robots_404 else "deny"
            return
        self.robots_txt = txt
        g = RB.parse(txt)
        self.rules = [RB.rules_for(g, ag) for ag in self.agents + ["AXIS-completeness"]]

    def allowed(self, url: str) -> bool:
        if urlparse(url).hostname != self.host:
            return False
        if self.rules == "deny":
            return False
        return self.rules is None or all(RB.allowed(r, url) for r in self.rules)

    def get(self, url: str, robots: bool = False, hops: int = 0) -> str | None:
        p = self.path(url)
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")
        if url in self.none and not hops:
            return None
        if self.offline or self.stopped or self.n >= self.cap or hops > 3:
            return None
        if not robots and not self.allowed(url):
            self._log({"url": url, "skipped": "robots"})
            return None
        time.sleep(max(0.0, DELAY - (time.time() - self.last)))
        rec = {"url": url, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "counted": True}
        body = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko,en;q=0.8",
                                                       "Accept-Encoding": "gzip"})
            with self.opener.open(req, timeout=25) as r:
                raw = r.read(25_000_000)
                if r.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz"):
                    raw = gzip.decompress(raw)
                body = raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")
                rec |= {"status": r.status, "bytes": len(raw)}
                if r.headers.get("cf-mitigated"):
                    self.stop(rec, "cf-mitigated header")
                    body = None
        except urllib.error.HTTPError as e:
            rec["status"] = e.code
            loc = e.headers.get("Location") if e.headers else None
            if e.code in (301, 302, 303, 307, 308) and loc:
                nxt = urljoin(url, loc)
                rec["redirect"] = nxt
                self.n += 1
                self.last = time.time()
                self._log(rec)
                if urlparse(nxt).hostname != self.host:
                    self._log({"url": nxt, "skipped": "offsite_redirect"})
                    return None
                self.final[url] = nxt
                body = self.get(nxt, robots=robots, hops=hops + 1)
                if body is not None:
                    p.write_text(body, encoding="utf-8")
                return body
            if robots and 400 <= e.code < 500 and e.code not in (401, 403, 429):
                self.robots_404 = True
            if e.code in (403, 429, 503) or (e.headers and e.headers.get("Retry-After")) and e.code >= 400:
                self.stop(rec, f"HTTP {e.code}")
        except Exception as e:  # noqa: BLE001
            rec["error"] = type(e).__name__
        self.last = time.time()
        self.n += 1
        if body is not None and not robots and STOP_TITLE.search((re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
                                                                   or [None, ""])[1] or ""):
            self.stop(rec, "bot-check title")
            body = None
        self._log(rec)
        if body is not None:
            p.write_text(body, encoding="utf-8")
        return body

    def stop(self, rec: dict, why: str) -> None:
        self.stopped = why
        rec["stop"] = why
        print(f"[{self.site}] STOP: {why}", flush=True)


# ───────────── (a) 포화: HTML 링크 BFS ─────────────
def links_of(url: str, html: str, host: str) -> list[str]:
    from eval.graphacc_realsite import parse
    out = []
    for x in parse(url, html).links:
        h = x["href"]
        if not h or urlparse(h).hostname != host or SKIP_EXT.search(h):
            continue
        n = normalize(h)
        if n and n not in out:
            out.append(n)
    return out


def bfs(f: Fetcher, budget: int) -> dict:
    """시작 화면부터 문서 순서 BFS로 budget쪽까지. 받은 순서와 그때까지 발견한 URL을 남긴다."""
    start = normalize(f.base + "/")
    queue, seen, fetched, events = [start], {start}, [], []
    while queue and len(fetched) < budget:
        u = queue.pop(0)
        if not f.allowed(u):
            continue
        html = f.get(u)
        if html is None:
            if f.stopped or (f.n >= f.cap and u not in f.none):
                break
            continue
        fetched.append(u)
        for v in links_of(_final(f, u), html, f.host):
            if v not in seen:
                seen.add(v)
                queue.append(v)
        events.append({"fetched": len(fetched), "discovered": len(seen)})
    return {"fetched": fetched, "discovered": sorted(seen), "events": events,
            "discovered_order": [u for u in _order(fetched, f)]}


def _order(fetched, f):
    seen = []
    for u in fetched:
        if u not in seen:
            seen.append(u)
        html = f.get(u) or ""
        for v in links_of(_final(f, u), html, f.host):
            if v not in seen:
                seen.append(v)
    return seen


def _final(f: Fetcher, u: str) -> str:
    """리다이렉트 끝 URL(상대 링크는 여기 기준으로 풂, 리뷰)."""
    seen = set()
    while u in f.final and u not in seen:
        seen.add(u)
        u = f.final[u]
    return u


def pq(u: str) -> str:
    p = urlparse(u)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def saturation(crawl: dict) -> dict:
    """받은 쪽 k개까지: 받은 쪽의 서로 다른 템플릿 수, 발견한 URL의 템플iate 수(끝 템플릿 기준). 마지막 20% 구간 기울기."""
    allu = sorted(set(crawl["discovered"]) | set(crawl["fetched"]))
    T = url_templates(allu)
    tf, td, curve = set(), set(), []
    order = crawl["discovered_order"]
    disc_at = {}
    for i, e in enumerate(crawl["events"]):
        disc_at[e["fetched"]] = e["discovered"]
    for k, u in enumerate(crawl["fetched"], 1):
        tf.add(T.get(u, u))
        n_disc = disc_at.get(k, 0)
        td = {T.get(x, x) for x in order[:n_disc]}
        curve.append({"fetched": k, "templates_fetched": len(tf), "discovered": n_disc, "templates_discovered": len(td)})
    tail = curve[int(len(curve) * 0.8):] if len(curve) >= 5 else curve

    def slope(key):
        if len(tail) < 2:
            return None
        return round((tail[-1][key] - tail[0][key]) / max(1, tail[-1]["fetched"] - tail[0]["fetched"]), 3)
    return {"pages": len(crawl["fetched"]), "curve": curve, "tail_new_templates_per_page": slope("templates_fetched"),
            "tail_new_discovered_templates_per_page": slope("templates_discovered"),
            "tail_new_urls_per_page": slope("discovered")}


# ───────────── (b) 독립 표본 ─────────────
def sitemap_urls(f: Fetcher, rng: random.Random, max_maps: int = MAX_SITEMAPS) -> tuple[list[str], dict]:
    sm = [ln.split(":", 1)[1].strip() for ln in f.robots_txt.splitlines() if ln.lower().startswith("sitemap:")]
    sm = [u for u in sm if urlparse(u).hostname == f.host] or [f.base + "/sitemap.xml"]
    info = {"declared": sm[:5], "fetched": [], "children": 0}
    urls = []
    todo = list(sm[:1])
    while todo and len(info["fetched"]) < max_maps + 1:
        u = todo.pop(0)
        body = f.get(u)            # robots 검사 포함(사이트맵도 금지 경로면 안 받음)
        info["fetched"].append({"url": u, "ok": body is not None})
        if body is None:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body)
        if "<sitemapindex" in body:
            info["children"] = len(locs)
            kids = [x for x in locs if urlparse(x).hostname == f.host]
            kids = [x.replace("&amp;", "&") for x in kids]
            # 자식이 적으면(Shopify: 종류별 4-6개) 전부, 많으면(gov.uk 36개, 번호 순 묶음) 무작위 max_maps개
            todo += kids if len(kids) <= 6 else rng.sample(kids, min(max_maps, len(kids)))
            max_maps = max(max_maps, len(todo))
        else:
            urls += [normalize(x.replace("&amp;", "&")) or x for x in locs if urlparse(x).hostname == f.host]
    info["urls"] = len(urls)
    return urls, info


def wilson(k: int, n: int, z: float = 1.96) -> list | None:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def broad(t: str) -> bool:
    """첫 경로 칸이 '*'인 템플릿(/*, /*/x): 사이트 대부분의 URL에 맞아서 '지도에 있음'의 근거가 약함."""
    segs = [x for x in t.split("?")[0].split("/") if x]
    return bool(segs) and segs[0] == "*"


def locate(gv, url: str) -> dict:
    p = pq(url)
    exact = any(p in s.sample_urls for s in gv.state_list)
    hits = [s for s in gv.state_list if GA.tmpl_match(p, s.url_template)]   # 대화상자/탭 상태도(첫 화면 설문 등, 리뷰)
    narrow = [s for s in hits if not broad(s.url_template)]
    return {"url": p, "exact": exact, "template": exact or bool(hits), "template_narrow": exact or bool(narrow),
            "word_wildcard": bool(narrow) and all(PC.word_wildcard(s) for s in narrow),
            "states": sorted({s.url_template for s in hits})[:3]}


def coverage(gv, urls: list[str]) -> dict:
    rows = [locate(gv, u) for u in urls]
    n = len(rows)
    out = {"n": n}
    for k in ("exact", "template", "template_narrow"):
        c = sum(r[k] for r in rows)
        out[k] = {"k": c, "rate": round(c / n, 4) if n else None, "ci95": wilson(c, n)}
    out["template_narrow_not_word_wildcard"] = sum(r["template_narrow"] and not r["word_wildcard"] for r in rows)
    out["examples_missing"] = [r["url"] for r in rows if not r["template"]][:8]
    out["examples_hit"] = [(r["url"], r["states"]) for r in rows if r["template"]][:8]
    return out


def chapman(n1: int, n2: int, m: int) -> dict:
    """Chapman 추정량 + 정규 근사 95% 구간(하한은 관측한 서로 다른 수 n1 + n2 - m). 겹침 m < 3이면 불안정(unstable):
    숫자보다 '지도 템플릿과 표본 템플릿이 거의 안 겹친다'는 사실만 쓴다."""
    N = (n1 + 1) * (n2 + 1) / (m + 1) - 1
    var = (n1 + 1) * (n2 + 1) * (n1 - m) * (n2 - m) / ((m + 1) ** 2 * (m + 2))
    lo = max(n1 + n2 - m, N - 1.96 * math.sqrt(var))
    hi = N + 1.96 * math.sqrt(var)
    return {"n1": n1, "n2": n2, "m": m, "unstable": m < 3, "N_hat": round(N, 1), "ci95": [round(lo, 1), round(hi, 1)],
            "map_share": round(n1 / N, 4) if N else None,
            "map_share_ci95": [round(n1 / hi, 4) if hi else None, round(n1 / lo, 4) if lo else None]}


def capture_recapture(gv, base: str, sample: list[str], extra: list[str]) -> dict:
    """템플릿 단위. 모든 URL(지도 방문 URL + 표본 + BFS 발견)에 같은 url_templates를 씌워 지도 쪽/표본 쪽 템플릿 집합을 만든다."""
    mapped = sorted({urljoin(base, u) for s in gv.state_list for u in s.sample_urls})
    allu = sorted(set(mapped) | set(sample) | set(extra))
    T = url_templates(allu)
    A = {T[u] for u in mapped if u in T}
    B = {T[u] for u in sample if u in T}
    return chapman(len(A), len(B), len(A & B))


# ───────────── (e) 안정성 ─────────────
def state_key(s) -> tuple:
    return (s.url_template, s.ui.key())


def action_key(gv, a) -> tuple:
    s = gv.states[a.src_state]
    nm = M.mask_text(a.locator.name) if a.locator and a.locator.name else (a.param_slot.name if a.param_slot else "")
    return (state_key(s), a.kind, a.locator.role if a.locator else None, nm)


def stability(va: Path, vb: Path, note: str) -> dict:
    a, b = M.load_version(va), M.load_version(vb)
    ids = M.compare_versions(a, b)
    sa, sb = {state_key(s) for s in a.state_list}, {state_key(s) for s in b.state_list}
    ka = {action_key(a, x): x for x in a.action_list}
    kb = {action_key(b, x): x for x in b.action_list}
    shared = set(ka) & set(kb)
    dst = lambda gv, x: state_key(gv.states[x.dst_state]) if x.dst_state else None  # noqa: E731
    known = [k for k in shared if ka[k].dst_state and kb[k].dst_state]
    agree = sum(dst(a, ka[k]) == dst(b, kb[k]) for k in known)
    J = lambda x, y: round(len(x & y) / len(x | y), 4) if (x or y) else 1.0  # noqa: E731
    return {"a": a.manifest.version_id, "b": b.manifest.version_id, "note": note,
            "states": [len(sa), len(sb)], "actions": [len(ka), len(kb)],
            "state_key_jaccard": J(sa, sb), "action_key_jaccard": J(set(ka), set(kb)),
            "dst_agreement_known": round(agree / len(known), 4) if known else None, "dst_known_shared": len(known),
            "id_state_jaccard": ids["state_jaccard"], "id_action_jaccard": ids["action_jaccard"],
            "states_only_a": sorted(f"{k[0]} [{k[1]}]" for k in sa - sb)[:8],
            "states_only_b": sorted(f"{k[0]} [{k[1]}]" for k in sb - sa)[:8]}


def stability_pairs() -> list[dict]:
    out = []
    for site in ("govuk", "datago", "konkuk", "sauce"):
        d1 = ROOT / "eval" / "maps" / "realsite-rq2" / f"{site}-d1"
        if (d1 / "ACTIVE").exists():
            out.append({"site": site, **stability(M.resolve_active(ROOT / "maps" / site), M.resolve_active(d1),
                                                  "같은 크롤 HAR, 빌더 depth 2 vs 1(오프라인 재빌드)")})
    a, b = ROOT / "maps/govuk-demo/govuk-20261029-fab69f", ROOT / "maps/govuk-demo/govuk-demo-20261106-69bd4a"
    if a.exists() and b.exists():
        out.append({"site": "govuk-demo", **stability(a, b, "같은 설정(depth 1, 상태 12, 클릭 30, 문서 44), 2026-10-29 vs 11-06 라이브, 빌더 0.1 vs 0.1.1")})
    return out


# ───────────── (f) 과제 목표가 지도에 있나 ─────────────
def task_goal(gv, G, task: dict) -> dict:
    g = task["goal"]
    entry = next(s.state_id for s in gv.state_list if s.entry)
    want = {k: set(v) for k, v in (g.get("ui") or {}).items()}
    src_states = [s for s in gv.state_list if any(re.search(g["url"], u) for u in s.sample_urls)]

    def ui_ok(s):
        return all(set(M.mask_text(x) for x in v) <= set(M.mask_text(x) for x in getattr(s.ui, k, [])) for k, v in want.items())
    plans, where = [], None
    if g["type"] == "state":
        hits = [s for s in src_states if ui_ok(s)]
        if hits:
            where = "state"
            for s in hits:
                plans += M.plan(gv, G, entry, goal_state=s.state_id)
    else:
        hits = [a for a in gv.action_list if a.src_state in {s.state_id for s in src_states} and a.locator
                and a.locator.role == g["role"] and a.locator.name and re.search(g["name"], a.locator.name)]
        if hits:
            where = "action"
            for a in hits:
                plans += M.plan(gv, G, entry, goal_action=a.action_id)
    if where is None:
        # 정답 화면/요소는 없지만 그리로 가는 링크(정답 경로 마지막 단계)가 지도에 있음 = frontier
        last = [r[-1] for r in task.get("routes") or [] if r]
        link = [a for a in gv.action_list if a.locator and a.locator.name and any(
            a.locator.role == st["role"] and re.search(st["name"], a.locator.name) for st in last)]
        where = "link_only" if link else "not_in_map"
        if link:
            for a in link[:5]:
                plans += M.plan(gv, G, entry, goal_action=a.action_id)
    return {"task": task["id"], "expected": task["expected"], "depth": task.get("depth"), "where": where,
            "plan_reachable": bool(plans), "author_map_goal": bool(task.get("map_goal"))}


def realsite_tasks(site: str, gv) -> dict:
    from eval import tasks as T
    tasks = [t for t in T.load_tasks([T.TASK_DIR / "realsite" / f"{site}.jsonl"]) if t["expected"] != "unreachable"]
    G = M.to_networkx(gv)
    rows = [task_goal(gv, G, t) for t in tasks]
    by = {r["task"]: r for r in rows}
    eps = {}
    for run in ("fix1", "main"):
        p = ROOT / "results" / "realsite" / run / site / "S0" / "results.json"
        if p.exists():
            eps[run] = [r for r in json.loads(p.read_text(encoding="utf-8"))["rows"] if r["task"] in by]
    split = {}
    for run, rs in eps.items():
        c = Counter()
        for r in rs:
            w = by[r["task"]]["where"]
            cat = "in_map" if w in ("state", "action") else w
            c[(cat, "success" if r["success"] else "fail")] += 1
            if not r["success"]:
                c[("fail_end", cat, r["end"])] += 1
        split[run] = {"episodes": len(rs),
                      "by_where": {f"{k[0]}/{k[1]}": v for k, v in c.items() if k[0] != "fail_end"},
                      "fail_ends": {f"{k[1]}/{k[2]}": v for k, v in c.items() if k[0] == "fail_end"}}
    agree = sum((r["where"] in ("state", "action")) == r["author_map_goal"] for r in rows)
    return {"tasks": len(rows), "where": dict(Counter(r["where"] for r in rows)),
            "in_map_and_plan": sum(r["where"] in ("state", "action") and r["plan_reachable"] for r in rows),
            "agree_with_author_map_goal": f"{agree}/{len(rows)}", "rows": rows, "s0": split}


# ───────────── 묶음 ─────────────
def site_card(site: str, fetch: bool) -> dict:
    vdir = MAP_ONLY.get(site) or M.resolve_active(ROOT / "maps" / site)
    gv = M.load_version(vdir)
    out = {"site": site, "card": PC.card(gv)}
    if site in MAP_ONLY:
        out["fetch"] = "not fetched (site stopped with HTTP 403 during the realsite build)"
        return out
    out["tasks"] = realsite_tasks(site, gv)
    f = Fetcher(site, offline=not fetch)
    f.load_robots()
    if f.rules == "deny" and not f.robots_txt:
        out["fetch"] = {"note": "robots.txt 없음(캐시 없음/못 받음) → 받지 않음", "loads": f.n, "stopped": f.stopped}
        return out
    rng = random.Random(0)
    sm, sm_info = sitemap_urls(f, rng)
    sm_sample = rng.sample(sm, min(N_SAMPLE, len(sm))) if sm else []
    crawl = bfs(f, budget=CAP)            # 상한은 Fetcher가 셈(robots/사이트맵 포함)
    links = list(crawl["discovered"])          # 받은 쪽 포함(지도가 본 쪽을 빼면 커버리지가 아래로 치우침)
    link_sample = random.Random(1).sample(links, min(N_SAMPLE, len(links))) if links else []
    out["fetch"] = {"loads": f.n, "cap": CAP, "stopped": f.stopped, "sitemap": sm_info}
    out["saturation_html_bfs"] = saturation(crawl)
    out["sample_sitemap"] = coverage(gv, sm_sample) if sm_sample else None
    out["sample_links"] = coverage(gv, link_sample) if link_sample else None
    out["capture_recapture_sitemap"] = capture_recapture(gv, SITES[site]["base"], sm_sample, crawl["discovered"]) if sm_sample else None
    out["capture_recapture_links"] = capture_recapture(gv, SITES[site]["base"], link_sample, crawl["discovered"]) if link_sample else None
    return out


def run_all(fetch: bool = False) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cards = []
    last_site = None
    for site in list(SITES) + list(MAP_ONLY):
        if fetch and last_site and site in SITES:
            time.sleep(60)          # 사이트 사이 60 s(docs/realsite.md §2.1과 같은 규칙)
        r = site_card(site, fetch)
        last_site = site
        (OUT / site).mkdir(parents=True, exist_ok=True)
        (OUT / site / "card.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        cards.append(r)
        print(f"[{site}] loads={(r.get('fetch') or {}).get('loads') if isinstance(r.get('fetch'), dict) else '-'}", flush=True)
    (OUT / "stability.json").write_text(json.dumps(stability_pairs(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--site")
    a = ap.parse_args()
    if a.site:
        print(json.dumps(site_card(a.site, a.fetch), ensure_ascii=False, indent=1, default=str)[:6000])
    else:
        sys.exit(run_all(a.fetch))
