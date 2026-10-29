#!/usr/bin/env python3
"""빌더 v0 실사이트 보정(calibration) 실행기.

    PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
    $PY tools/calibrate.py selftest                       # 로컬 픽스처: 문서 로드 카운터 = 서버 hit 확인, 상한/429 정지 확인
    $PY tools/calibrate.py base [--sites govuk nps ...]   # 기본 빌드 (사이트당 1회)
    $PY tools/calibrate.py stab --sites govuk nps konkuk  # 안정성 실험 (P1 2회, P2 2회)
    $PY tools/calibrate.py status                         # 예산 장부 요약

빌더는 안 고친다. 여기서 Browser/Explorer를 서브클래스로 바꿔 끼우고(build.py 모듈 전역) 다음을 더한다.
- 예산: 최상위 문서 이동(GET, 같은 출처 또는 시작 리다이렉트)을 컨텍스트 route에서 하나씩 센다(팝업 포함).
  상한에 닿으면 그 뒤 문서 이동은 route에서 abort → 서버에 안 닿는다. 리다이렉트 hop은 route를 안 거치므로
  컨텍스트 request 이벤트에서 센다(막지는 못함, 장부에 따로 표시). 센 이동은 전부 <site>/ledger.jsonl에 한 줄씩
  바로 쓴다 → 프로세스가 죽어도 예산이 줄지 않는다. 사이트 사용량 = ledger 줄 수.
- 정지: 같은 사이트 응답에 429, Retry-After, cf-mitigated / 문서·xhr·fetch 403 / 문서 503+CDN 서버 / 화면 제목이
  봇 확인 문구면 그 사이트를 바로 멈춘다(그 뒤 요청 전부 abort, 재시도 없음, 이후 빌드 안 함).
- 기록: 스냅샷마다 integrity/blind_spots/카운트/오버레이, 클릭 후보 요소 목록, 안정성 측정의 다른 설정 반사실값,
  wait-for-stability 대기 시간, 행동별 위험 판정 + href(risk_names.csv).
쿠키 동의 배너 버튼은 자동으로 누르지 않는다(사용자 규칙): --block-regex로 쿠키 동의 문구만 더한다. 기본 위험 목록은 그대로.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import http.server
import json
import math
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import urllib.robotparser
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build as B  # noqa: E402
from axis.build import explore as X  # noqa: E402
from axis.build import forms as F  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.browser import Browser  # noqa: E402
from axis.build.explore import CLICK_ROLES, Explorer  # noqa: E402
from axis.build.risk import RiskRules  # noqa: E402
from axis.build.stability import ekey  # noqa: E402
from axis.build.templates import origin_of, path_query  # noqa: E402

OUT = Path("/Users/neuron.bot/gradproject/midterm/research/calibration")
SITE_CAP, GLOBAL_CAP = 120, 700
SITE_GAP_S, BUILD_GAP_S = 60, 20

SITES = {
    "govuk": "https://www.gov.uk/",
    "nps": "https://www.nps.or.kr/",
    "konkuk": "https://www.konkuk.ac.kr/",
    "law": "https://www.law.go.kr/",
    "nl": "https://www.nl.go.kr/",
    "datago": "https://www.data.go.kr/",
    "dmv": "https://www.dmv.ca.gov/portal/",
    "sauce": "https://sauce-demo.myshopify.com/",
}
STAB_DEFAULT = ("govuk", "nps", "konkuk")
BASE = dict(depth=1, max_states=12, max_clicks=30, loads=3, stability_threshold=0.8, delay_ms=1000)
STAB = dict(depth=1, max_states=6, max_clicks=15, delay_ms=1000)
P = {"P1": dict(loads=3, stability_threshold=0.8), "P2": dict(loads=5, stability_threshold=1.0)}
BASE_ALLOC = {"stab": 44, "other": 70}     # 안정성 실험 사이트는 남은 76을 빌드 4개에 나눈다
# 쿠키 동의/배너 닫기 버튼 (자동으로 안 누름). 위험 연구에서는 이 패턴 적중을 따로 뺀다.
CONSENT_RX = (r"(?:accept|reject|allow|agree|deny|decline|hide|dismiss)\b.{0,30}\bcookies?\b|\bcookies?\b.{0,20}"
              r"\b(?:accept|reject|ok|settings|preferences)\b|쿠키.{0,20}(?:동의|허용|거부|수락|설정)|(?:동의|허용|거부|수락).{0,20}쿠키")
CHALLENGE_TITLE = re.compile(
    r"captcha|just a moment|attention required|access denied|are you a robot|verify you are human|bot detection|"
    r"request rejected|pardon our interruption|incapsula|보안\s*문자|자동\s*입력\s*방지|비정상적인?\s*접근|접근이?\s*(?:차단|제한)|"
    r"요청이?\s*차단", re.I)
CDN_SERVERS = ("cloudflare", "akamai", "incapsula", "imperva", "sucuri", "ddos")
INV_ROLES = CLICK_ROLES | F.FIELD_ROLES


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def site_root(host: str) -> str:
    return (host or "").lower().removeprefix("www.")


# ───────────────────────── 예산 장부 / 정지 ─────────────────────────
class Guard:
    """빌드 하나의 예산 감시. cap = 이 빌드에서 허용하는 최상위 문서 이동 수."""

    def __init__(self, site: str, label: str, cap: int, ledger: Path, start_url: str):
        self.site, self.label, self.cap, self.ledger = site, label, cap, ledger
        self.root = site_root(urlparse(start_url).hostname or "")
        self.count = 0
        self.redirect_hops = 0
        self.blocked: list[str] = []
        self.stopped: str | None = None
        self.counted: set = set()
        self.events: list[dict] = []       # 정지 근거, 403 자원 등
        self.settles: list[tuple[int, bool]] = []

    def same_site(self, url: str) -> bool:
        h = (urlparse(url).hostname or "").lower()
        return h == self.root or h.endswith("." + self.root)

    def _log(self, url: str, how: str, ok: bool):
        with self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": now_iso(), "label": self.label, "how": how, "counted": ok,
                                "url": (origin_of(url) if not self.same_site(url) else "") + path_query(url)[:160]},
                               ensure_ascii=False) + "\n")

    def take(self, req, how: str) -> bool:
        if req in self.counted:
            return True
        if self.stopped or self.count >= self.cap:
            self.blocked.append(path_query(req.url)[:120])
            self._log(req.url, how + ":blocked", False)
            return False
        self.count += 1
        self.counted.add(req)
        self._log(req.url, how, True)
        return True

    def take_hop(self, req):
        """리다이렉트 hop: route를 안 거쳐서 못 막는다. 세기만 한다(상한을 넘기면 표시)."""
        if req in self.counted:
            return
        self.count += 1
        self.redirect_hops += 1
        self.counted.add(req)
        self._log(req.url, "redirect_hop" + (":over_cap" if self.count > self.cap else ""), True)

    def take_prefetch(self, url: str):
        """speculation rules prefetch로 처리된 클릭 이동: 서버에는 prefetch 요청이 갔지만 route/request 이벤트에 안 보인다
        (로컬 재현, Playwright 1.64.1). 막을 수 없으니 세기만 한다. 빌더의 클릭 최악 비용 예약에 이동 1이 이미 들어 있다."""
        self.count += 1
        self._log(url, "prefetch_nav" + (":over_cap" if self.count > self.cap else ""), True)

    def stop(self, why: str):
        if not self.stopped:
            self.stopped = why
            self.events.append({"t": now_iso(), "stop": why})
            print(f"  !!! SITE STOP [{self.site}] {why}", flush=True)


GUARD: Guard | None = None


@dataclass
class Rec:
    """빌드 하나에서 모으는 기록 (구조 데이터만: role/이름/영역/URL 템플릿, 본문 텍스트·스크린샷 없음)."""
    explorer: object = None
    browser: object = None
    edge_meta: dict = field(default_factory=dict)
    snaps: list = field(default_factory=list)
    inventory: dict = field(default_factory=dict)
    stab_pages: list = field(default_factory=list)

    def on_snapshot(self, s, ex):
        o = s.obs
        integ = o.get("integrity") or {}
        cnt = o.get("counts") or {}
        bl = [{"kind": b.get("kind"), "src": origin_of(b["src"]) if (b.get("src") or "").startswith("http") else
               (b.get("tag") or "")} for b in (o.get("blind_spots") or [])]
        title = M.norm_ws(o.get("title"))
        if CHALLENGE_TITLE.search(title) and GUARD:
            GUARD.stop(f"challenge-like title {title[:60]!r} at {path_query(s.url)[:80]}")
        self.snaps.append({"url": path_query(s.url)[:160], "template": s.template, "ui_key": s.key[1],
                           "overlays": o["ui"]["overlays"], "integrity_ok": integ.get("ok", True),
                           "integrity_builder_ok": s.integrity_ok, "clean_realm": integ.get("clean_realm"),
                           "polluted": integ.get("unprotected_polluted") or [], "blind_spots": bl,
                           "counts": {k: cnt.get(k) for k in ("elements", "elements_ax", "elements_visible",
                                                              "elements_covered", "iframes_same_origin",
                                                              "iframes_cross_origin", "shadow_open",
                                                              "closed_shadow_suspects", "pointer_only")},
                           "challenge_title": bool(CHALLENGE_TITLE.search(title))})
        for e in s.elements:
            if e.get("role") not in INV_ROLES or not e["vis"].get("ax_included"):
                continue
            href = e.get("href") or ""
            kind = ("off:" + origin_of(href)) if href.startswith("http") and origin_of(href) != ex.origin else \
                   ("same" if href.startswith("http") else "")
            k = (e.get("role"), e.get("name_masked") or "", e.get("region"), kind)
            if k not in self.inventory:
                self.inventory[k] = {"role": e.get("role"), "name": M.norm_ws(e.get("name"))[:80],
                                     "name_masked": M.norm_ws(e.get("name_masked"))[:80], "region": e.get("region"),
                                     "href": href[:200] if kind == "same" else (origin_of(href) if href else ""),
                                     "href_kind": kind.split(":")[0], "usable": F.usable(e),
                                     "submit": bool(s.extra(e)["submit"]), "page": s.template, "n_pages": 0}
            self.inventory[k]["n_pages"] += 1

    def on_measure(self, snaps, res):
        url = path_query(self.browser.page.url) if self.browser else ""
        cfgs = []
        for k in sorted({min(3, len(snaps)), len(snaps)}):
            for thr in (0.6, 0.8, 1.0):
                cfgs.append((f"n{k}_t{thr}", snaps[:k], thr))
        dec, vol = {}, {}
        for lab, ss, thr in cfgs:
            r = _orig_measure(ss, thr)
            dec[lab], vol[lab] = r.decision, r.volatile
        els = {}
        for i, s in enumerate(snaps):
            for e in s["elements"]:
                if e.get("role") not in INV_ROLES or not e["vis"].get("ax_included"):
                    continue
                k = ekey(e)
                d = els.setdefault(k, {"role": e.get("role"), "name_masked": M.norm_ws(e.get("name_masked"))[:60],
                                       "region": e.get("region"), "loads_seen": []})
                if i not in d["loads_seen"]:
                    d["loads_seen"].append(i)
        for k, d in els.items():
            d["dec"] = {lab: dec[lab].get(k, "absent") for lab, _, _ in cfgs}
        self.stab_pages.append({"url": url[:160], "loads": len(snaps), "volatile": vol,
                                "builder_decision_volatile": res.volatile, "elements": list(els.values())})


REC = Rec()
_orig_measure = X.measure


def _measure_rec(snaps, threshold, *a, **kw):
    res = _orig_measure(snaps, threshold, *a, **kw)
    try:
        REC.on_measure(snaps, res)
    except Exception as e:  # noqa: BLE001 - 기록 실패가 빌드를 멈추면 안 됨
        print("  rec measure error", type(e).__name__, e)
    return res


class BudgetBrowser(Browser):
    async def start(self):
        await super().start()
        REC.browser = self
        self.ctx.on("request", self._g_request)
        self.ctx.on("response", self._g_response)
        return self

    def _g_request(self, req):
        g = GUARD
        try:
            if g and req.redirected_from is not None and req.is_navigation_request() and self._top(req):
                g.take_hop(req)
        except Exception:  # noqa: BLE001
            pass

    def _g_response(self, resp):
        g = GUARD
        if g is None:
            return
        try:
            req, st, h = resp.request, resp.status, resp.headers
            same = g.same_site(resp.url)
            top = req.is_navigation_request() and self._top(req)
            rt = req.resource_type
            if same and st == 429:
                g.stop(f"HTTP 429 {rt} {path_query(resp.url)[:80]}")
            elif same and "retry-after" in h:
                g.stop(f"Retry-After={h['retry-after'][:20]} (HTTP {st}) {rt} {path_query(resp.url)[:80]}")
            elif same and "cf-mitigated" in h:
                g.stop(f"cf-mitigated={h['cf-mitigated'][:20]} {path_query(resp.url)[:80]}")
            elif same and st == 403 and (top or rt in ("document", "xhr", "fetch")):
                g.stop(f"HTTP 403 {rt} {path_query(resp.url)[:80]}")
            elif same and top and st == 503 and any(c in (h.get("server") or "").lower() for c in CDN_SERVERS):
                g.stop(f"HTTP 503 server={h.get('server')} {path_query(resp.url)[:80]}")
            elif same and st == 403:
                g.events.append({"t": now_iso(), "note": f"403 on static {rt} {path_query(resp.url)[:80]} (not a stop)"})
        except Exception:  # noqa: BLE001
            pass

    async def _route(self, route):
        g = GUARD
        req = route.request
        if g and g.stopped:
            await route.abort()          # 정지한 사이트: 그 뒤 요청은 하나도 안 보냄
            return
        if g and req.method in ("GET", "HEAD", "OPTIONS") and req.is_navigation_request() and self._top(req) \
                and not (self.origin and origin_of(req.url) != self.origin):
            if not g.take(req, "route"):
                await route.abort()
                return
        await super()._route(route)

    async def settle(self, quiet_ms: int = 500, max_ms: int = 8000) -> dict:
        r = await super().settle(quiet_ms, max_ms)
        if GUARD:
            GUARD.settles.append((int(r.get("waited_ms") or 0), bool(r.get("timed_out"))))
        return r


# 문서에서 읽는 값은 전부 문자열(페이지가 Map을 바꿔도 되게): navigation 항목의 timeOrigin, deliveryType, speculation rules 원문
NAV_JS = """() => { const n = performance.getEntriesByType('navigation')[0] || {};
  const r = Array.from(document.querySelectorAll('script[type=speculationrules]')).map((s) => s.textContent.slice(0, 4000));
  return JSON.stringify([String(performance.timeOrigin), n.deliveryType || '', r]); }"""


def eager_rules(texts: list[str]) -> list[str]:
    """immediate/eager 규칙(로드만으로 여러 문서를 미리 받음)과 eagerness 없는 list 규칙(기본 immediate)."""
    bad = []
    for t in texts:
        try:
            spec = json.loads(t)
        except Exception:  # noqa: BLE001
            bad.append("unparsable speculationrules")
            continue
        for kind in ("prefetch", "prerender"):
            for rule in spec.get(kind) or []:
                eg = rule.get("eagerness") or ("immediate" if "urls" in rule or rule.get("source") == "list" else "conservative")
                if eg in ("immediate", "eager"):
                    bad.append(f"{kind}:{eg}")
    return bad


class CalExplorer(Explorer):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        REC.explorer = self
        self._cand = None
        self._nav_origin = None

    def out_of_budget(self):
        g = GUARD
        if g and g.stopped:
            return "site_stopped"
        # 실제 센 문서 이동 + 클릭 하나의 최악 비용(이동 1 + 새 상태 로드 loads-1 + 복귀 1)이 상한을 넘으면 멈춤
        if g and g.count + max(1, self.cfg.loads - 1) + 2 > g.cap:
            return "max_page_loads"
        return super().out_of_budget()

    async def handle(self, node, c, click_ok):
        self._cand = c
        try:
            return await super().handle(node, c, click_ok)
        finally:
            self._cand = None

    def add_edge(self, node, kind, loc, slot, dst, reason, risk, observed_n, el, stab, **kw):
        i = super().add_edge(node, kind, loc, slot, dst, reason, risk, observed_n, el, stab, **kw)
        c = self._cand
        members = c.els if (c is not None and c.els and el is c.els[0]) else [el]
        REC.edge_meta[i] = [(m.get("role"), M.norm_ws(m.get("name"))[:80], M.norm_ws(m.get("name_masked"))[:80],
                             m.get("href") or "") for m in members[:30]]
        return i

    async def snapshot(self):
        s = await super().snapshot()
        try:
            t_origin, dtype, rules = json.loads(await self.br.page.evaluate(NAV_JS))
            if GUARD and t_origin != self._nav_origin:
                if dtype == "navigational-prefetch":
                    GUARD.take_prefetch(s.url)
                if rules:
                    GUARD.events.append({"t": now_iso(), "note": f"speculationrules on {path_query(s.url)[:80]}: "
                                                                 f"{[r[:120] for r in rules][:2]}"})
                    bad = eager_rules(rules)
                    if bad:
                        GUARD.stop(f"eager speculation rules {bad[:3]} at {path_query(s.url)[:80]} (prefetch not countable)")
                        # 이미 나갔을 수 있는 prefetch를 장부에 보수적으로 올림: 같은 출처 링크 수 (Chrome immediate 상한 50)
                        n = await self.br.page.evaluate(
                            "() => Array.from(document.links).filter((a) => a.origin === location.origin).length")
                        for _ in range(min(50, int(n or 0))):
                            GUARD.take_prefetch(s.url + "#eager-estimate")
            self._nav_origin = t_origin
        except Exception as e:  # noqa: BLE001
            print("  rec nav error", type(e).__name__, e)
        try:
            REC.on_snapshot(s, self)
        except Exception as e:  # noqa: BLE001
            print("  rec snapshot error", type(e).__name__, e)
        return s


def install():
    B.Browser = BudgetBrowser
    B.Explorer = CalExplorer
    X.measure = _measure_rec


# ───────────────────────── robots 사전 확인 ─────────────────────────
def robots_check(url: str) -> dict:
    """빌더와 같은 해석(urllib.robotparser, UA AXIS-builder) + HTML 대체 응답 표시."""
    p = urlparse(url)
    ru = f"{p.scheme}://{p.netloc}/robots.txt"
    out = {"robots_url": ru}
    try:
        with urllib.request.urlopen(urllib.request.Request(ru, headers={"User-Agent": B.UA_NAME}), timeout=15) as r:
            body = r.read(200_000).decode("utf-8", "replace")
            out.update(status=r.status, content_type=r.headers.get("content-type"), final_url=r.geturl())
        html = body.lstrip()[:200].lower().startswith(("<!doctype", "<html")) or "text/html" in (out["content_type"] or "")
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(body.splitlines())
        out.update(html_fallback=html, lines=len(body.splitlines()),
                   disallow_lines=[ln.strip() for ln in body.splitlines() if ln.strip().lower().startswith("disallow")][:40],
                   start_allowed=rp.can_fetch(B.UA_NAME, url) and rp.can_fetch("*", url))
    except urllib.error.HTTPError as e:
        out.update(status=e.code, start_allowed=e.code not in (401, 403), note=f"HTTP {e.code}")
        if e.code == 429 or e.headers.get("retry-after"):
            out["stop"] = f"robots.txt HTTP {e.code} retry-after={e.headers.get('retry-after')}"
    except Exception as e:  # noqa: BLE001
        out.update(status=None, start_allowed=True, note=f"unavailable {type(e).__name__}: {e}"[:200])
    return out


# ───────────────────────── 장부 ─────────────────────────
def ledger_used(site: str, out: Path = OUT) -> int:
    f = out / site / "ledger.jsonl"
    if not f.exists():
        return 0
    return sum(json.loads(ln).get("counted", False) for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip())


def total_used(out: Path = OUT) -> int:
    return sum(ledger_used(p.name, out) for p in out.iterdir() if p.is_dir() and (p / "ledger.jsonl").exists()) \
        if out.exists() else 0


def site_state(site: str, out: Path = OUT) -> dict:
    f = out / site / "site.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save_site_state(site: str, st: dict, out: Path = OUT):
    (out / site).mkdir(parents=True, exist_ok=True)
    (out / site / "site.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


# ───────────────────────── 빌드 하나 ─────────────────────────
def run_one(site: str, url: str, label: str, params: dict, alloc: int, out: Path = OUT, max_wall_s: float = 1200,
            log_quiet: bool = False) -> dict:
    global GUARD, REC
    rdir = out / site / label
    info_f = rdir / "run_info.json"
    if info_f.exists():
        print(f"[skip] {site}/{label} already done")
        return json.loads(info_f.read_text(encoding="utf-8"))
    rdir.mkdir(parents=True, exist_ok=True)
    used_site, used_all = ledger_used(site, out), total_used(out)
    cap = min(alloc, SITE_CAP - used_site, GLOBAL_CAP - used_all)
    need = params.get("loads", 3) + 1
    info = {"site": site, "label": label, "url": url, "params": params, "alloc": alloc, "cap": cap,
            "site_used_before": used_site, "global_used_before": used_all, "started": now_iso()}
    if cap < need:
        info.update(status="skipped_budget", note=f"cap {cap} < {need}")
        info_f.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[budget] {site}/{label} skipped: cap {cap}")
        return info
    GUARD = Guard(site, label, cap, out / site / "ledger.jsonl", url)
    REC = Rec()
    globals()["REC"] = REC
    print(f"[build] {site}/{label} cap={cap} params={params}", flush=True)
    t0 = time.monotonic()
    res, err = None, None
    try:
        res = B.build_graph(url, site, rdir / "maps", respect_robots=True, explore_search=False,
                            block_regex=[CONSENT_RX], max_page_loads=cap, max_wall_s=max_wall_s,
                            log=(lambda *_: None) if log_quiet else (lambda *a: print(*a, flush=True)), **params)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"[:500]
        traceback.print_exc()
    g = GUARD
    info.update(status="built" if res else "failed", error=err, wall_s=round(time.monotonic() - t0, 1),
                doc_loads_counted=g.count, redirect_hops=g.redirect_hops, blocked_by_cap=len(g.blocked),
                blocked_sample=g.blocked[:5], stopped=g.stopped, guard_events=g.events[:50],
                settle={"n": len(g.settles), "timed_out": sum(t for _, t in g.settles),
                        "mean_ms": round(sum(w for w, _ in g.settles) / len(g.settles)) if g.settles else None,
                        "max_ms": max((w for w, _ in g.settles), default=None)},
                site_used_after=ledger_used(site, out), global_used_after=total_used(out), finished=now_iso())
    ex = REC.explorer
    if res:
        info.update(version_dir=str(res.version_dir), builder_page_loads=res.metrics["page_loads"],
                    builder_clicks=res.metrics["clicks"], build_status=res.metrics["build_status"],
                    cap_hits=res.metrics["cap_hits"], validator_errors=len(res.metrics["validator_errors"]))
        write_risk_rows(rdir, res, ex)
    elif ex is not None:
        info.update(builder_clicks=ex.c["clicks"], builder_page_loads=getattr(REC.browser, "page_loads", None),
                    builder_warnings=ex.warnings[-10:], cap_hits=sorted(ex.cap_hits))
    with (rdir / "snapshots.jsonl").open("w", encoding="utf-8") as f:
        for s in REC.snaps:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    with (rdir / "stability_pages.jsonl").open("w", encoding="utf-8") as f:
        for s in REC.stab_pages:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    write_inventory(rdir, REC.inventory)
    info_f.write_text(json.dumps(info, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"[done] {site}/{label} status={info['status']} doc_loads={g.count} builder_page_loads="
          f"{info.get('builder_page_loads')} clicks={info.get('builder_clicks')} stopped={g.stopped} wall={info['wall_s']}s",
          flush=True)
    return info


def loc_key(kind: str, loc) -> str:
    return kind + "|" + json.dumps(loc.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)


RISK_COLS = ["src_template", "kind", "role", "name", "name_masked", "region", "href_path", "n_members", "member_names",
             "dst_known", "dst_unknown_reason", "irreversible", "evidence_sources", "evidence", "observed_n",
             "slot", "matched_default", "matched_consent"]


def write_risk_rows(rdir: Path, res, ex):
    """행동 하나 = 한 줄. 이름/href는 탐색 때 본 요소(묶음이면 멤버 전부)에서. 쿠키 동의 패턴 적중은 따로 표시."""
    gv = M.load_version(res.version_dir)
    by_loc = {}
    for i, e in enumerate(ex.edges):
        by_loc.setdefault(loc_key(e.kind, e.locator), REC.edge_meta.get(i, []))
    default, consent = RiskRules(), RiskRules()
    consent.rx = re.compile(CONSENT_RX, re.I)
    with (rdir / "risk_names.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(RISK_COLS)
        for a in gv.action_list:
            mem = by_loc.get(loc_key(a.kind, a.locator), []) if a.locator else []
            first = mem[0] if mem else (a.locator.role if a.locator else None, a.locator.name if a.locator else "", "", "")
            href = first[3]
            hp = path_query(href) if href.startswith("http") and origin_of(href) == ex.origin else (origin_of(href) if href else "")
            md = next((h for h in (default.match(m[1], m[3]) for m in mem) if h), None) if mem else None
            mc = any(consent.rx.search(m[1] or "") for m in mem)
            w.writerow([gv.states[a.src_state].url_template, a.kind, first[0], first[1], first[2], a.region or "", hp[:160],
                        len(mem), " ‖ ".join(sorted({m[2] for m in mem}))[:300] if len(mem) > 1 else "",
                        a.dst_state is not None, a.dst_unknown_reason or "", a.risk.irreversible,
                        ";".join(ev.source for ev in a.risk.evidence), " | ".join(ev.detail for ev in a.risk.evidence)[:300],
                        a.observed_n, a.param_slot.name if a.param_slot else "", bool(md), mc])


def write_inventory(rdir: Path, inv: dict):
    cols = ["role", "name", "name_masked", "region", "href", "href_kind", "usable", "submit", "page", "n_pages"]
    with (rdir / "elements.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for v in inv.values():
            w.writerow(v)


# ───────────────────────── 단계 ─────────────────────────
def prepare_site(site: str, url: str, out: Path = OUT) -> dict | None:
    st = site_state(site, out)
    if st.get("stopped"):
        print(f"[stopped] {site}: {st['stopped']}")
        return None
    if "robots" not in st:
        st["robots"] = robots_check(url)
        save_site_state(site, st, out)
        print(f"[robots] {site} {json.dumps(st['robots'], ensure_ascii=False)[:300]}")
    rb = st["robots"]
    if rb.get("stop"):
        st["stopped"] = rb["stop"]
        save_site_state(site, st, out)
        return None
    if not rb.get("start_allowed", True):
        st["stopped"] = "robots.txt disallows start URL"
        save_site_state(site, st, out)
        print(f"[robots] {site} start URL disallowed -> skip")
        return None
    return st


def after_build(site: str, info: dict, out: Path = OUT):
    st = site_state(site, out)
    st.setdefault("builds", {})[info["label"]] = {k: info.get(k) for k in ("status", "doc_loads_counted", "stopped",
                                                                           "build_status", "cap", "wall_s")}
    if info.get("stopped"):
        st["stopped"] = info["stopped"]
    st["used"] = ledger_used(site, out)
    save_site_state(site, st, out)


def site_gap(out: Path = OUT):
    """다른 사이트로 넘어가기 전: 마지막 문서 이동(어느 사이트든) 뒤 SITE_GAP_S가 지날 때까지 잔다 (호출이 나뉘어도 지켜짐)."""
    last = max((f.stat().st_mtime for f in out.glob("*/ledger.jsonl")), default=0)
    left = SITE_GAP_S - (time.time() - last)
    if left > 0:
        print(f"[sleep] {left:.0f}s between sites", flush=True)
        time.sleep(left)


def phase_base(sites: list[str], out: Path = OUT, stab_sites=STAB_DEFAULT, label: str = "base", url: str | None = None):
    """url/label: 조정 실행(예: 게이트 페이지를 건너뛰고 실제 홈에서 시작). robots는 그 URL로 다시 확인."""
    for site in sites:
        if (out / site / label / "run_info.json").exists():
            print(f"[skip] {site}/{label} done")
            continue
        start = url or SITES[site]
        st = prepare_site(site, SITES[site], out)
        if st is None:
            continue
        if url and not robots_check(url).get("start_allowed", True):
            print(f"[robots] {site} {url} disallowed -> skip")
            continue
        site_gap(out)
        alloc = BASE_ALLOC["stab" if site in stab_sites else "other"]
        info = run_one(site, start, label, dict(BASE), alloc, out)
        after_build(site, info, out)


def phase_stab(sites: list[str], out: Path = OUT, url: str | None = None):
    order = ["P1a", "P2a", "P1b", "P2b"]
    for site in sites:
        todo = [lab for lab in order if not (out / site / lab / "run_info.json").exists()]
        if not todo:
            continue
        site_gap(out)
        for j, lab in enumerate(todo):
            st = prepare_site(site, SITES[site], out)
            if st is None:
                break
            left = min(SITE_CAP - ledger_used(site, out), GLOBAL_CAP - total_used(out))
            alloc = left // (len(todo) - j)
            if j:
                time.sleep(BUILD_GAP_S)
            info = run_one(site, url or SITES[site], lab, {**STAB, **P[lab[:2]]}, alloc, out, max_wall_s=900)
            after_build(site, info, out)


def status(out: Path = OUT):
    tot = 0
    for p in sorted(out.iterdir()) if out.exists() else []:
        if (p / "ledger.jsonl").exists():
            st = site_state(p.name, out)
            u = ledger_used(p.name, out)
            tot += u
            print(f"{p.name:8} used={u:4}/{SITE_CAP} stopped={st.get('stopped')} builds="
                  f"{ {k: (v.get('doc_loads_counted'), v.get('build_status')) for k, v in st.get('builds', {}).items()} }")
    print(f"total used={tot}/{GLOBAL_CAP}")


# ───────────────────────── 로컬 자체 시험 ─────────────────────────
def selftest() -> int:
    """(1) mini_admin: 센 문서 이동 수 = 서버가 받은 문서 GET 수, 빌더 page_loads(goto만)와 비교
    (2) 작은 상한 → 서버 문서 hit ≤ 상한  (3) 429 응답 → 사이트 정지, 그 뒤 요청 0."""
    import tempfile

    from tests.fixtures import mini_admin
    tmp = Path(tempfile.mkdtemp(prefix="axis-calib-selftest-"))
    ok = True
    srv, origin = mini_admin.serve()

    def doc_hits():
        return [p for m, p in srv.hits if m == "GET" and not p.startswith(("/api/", "/favicon", "/robots.txt"))]
    try:
        for lab, alloc in (("full", 400), ("capped", 12)):
            before = len(doc_hits())
            info = run_one("mini", origin + "/", lab, dict(depth=1, max_states=12, max_clicks=30, loads=3,
                                                          stability_threshold=0.8, delay_ms=0), alloc, tmp, log_quiet=True)
            hits = len(doc_hits()) - before
            print(f"  [{lab}] cap={info['cap']} counted={info['doc_loads_counted']} server_doc_hits={hits} "
                  f"builder_page_loads(goto)={info.get('builder_page_loads')} builder_clicks={info.get('builder_clicks')} "
                  f"hops={info['redirect_hops']} blocked={info['blocked_by_cap']} status={info.get('build_status')}")
            ok &= info["doc_loads_counted"] == hits and hits <= info["cap"]
            ok &= info.get("builder_page_loads", 0) <= info["doc_loads_counted"] <= \
                info.get("builder_page_loads", 0) + info.get("builder_clicks", 0) + info["redirect_hops"]
            for f in ("risk_names.csv", "elements.csv", "snapshots.jsonl", "stability_pages.jsonl"):
                ok &= (tmp / "mini" / lab / f).exists()
        print("  dangerous hits:", mini_admin.dangerous_hits(srv))
        ok &= mini_admin.dangerous_hits(srv) == []
    finally:
        srv.shutdown()

    hits: list = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/r":
                self.send_response(302)
                self.send_header("Location", "/b")
                self.end_headers()
                return
            if self.path.startswith("/slow"):
                self.send_response(429)
                self.send_header("Retry-After", "120")
                self.end_headers()
                return
            body = ("<!doctype html><title>T</title><main><a href='/a'>A</a> <a href='/r'>R</a> <a href='/slow'>Slow</a> "
                    "<a href='/b'>B</a> <a href='/c'>C</a></main>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    s2 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s2.serve_forever, daemon=True).start()
    try:
        info = run_one("rl", f"http://127.0.0.1:{s2.server_address[1]}/", "r", dict(depth=1, max_states=12, max_clicks=30,
                                                                                    loads=3, delay_ms=0), 100, tmp,
                       log_quiet=True)
        after = hits[hits.index("/slow") + 1:] if "/slow" in hits else hits
        docs = [h for h in hits if h != "/robots.txt"]
        print(f"  [429+302] stopped={info['stopped']!r} hits={hits} hits_after_429={after} counted={info['doc_loads_counted']} "
              f"hops={info['redirect_hops']}")
        ok &= bool(info["stopped"]) and after == [] and info["doc_loads_counted"] == len(docs) and info["redirect_hops"] >= 1
    finally:
        s2.shutdown()
    for eag, expect_stop in (("conservative", False), ("immediate", True)):
        sh: list = []
        spec = ('<script type="speculationrules">{"prefetch":[{"source":"document","where":{"href_matches":"/*"},'
                f'"eagerness":"{eag}"}}]}}</script>')

        class S(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                sh.append((self.path, self.headers.get("Sec-Purpose")))
                body = (f"<!doctype html><title>{self.path}</title>{spec}<main><a href='/x'>X</a> <a href='/y'>Y</a>"
                        "</main>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        s3 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), S)
        threading.Thread(target=s3.serve_forever, daemon=True).start()
        try:
            info = run_one("spec-" + eag, f"http://127.0.0.1:{s3.server_address[1]}/", "r",
                           dict(depth=1, max_states=12, max_clicks=30, loads=3, delay_ms=0), 100, tmp, log_quiet=True)
        finally:
            s3.shutdown()
        docs = [p for p, _ in sh if p != "/robots.txt"]
        pf = sum(1 for _, sp in sh if sp)
        print(f"  [spec {eag}] stopped={info['stopped']!r} server_docs={len(docs)} (prefetch {pf}) counted="
              f"{info['doc_loads_counted']}")
        ok &= bool(info["stopped"]) == expect_stop
        if not expect_stop:
            ok &= info["doc_loads_counted"] == len(docs) and pf >= 1
    print("SELFTEST", "OK" if ok else "FAILED", tmp)
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["selftest", "base", "stab", "status"])
    ap.add_argument("--sites", nargs="*")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--url", help="start URL override (one site; recorded in run_info)")
    ap.add_argument("--label", default="base", help="run label for base (e.g. base_main)")
    a = ap.parse_args(argv)
    install()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "status":
        status(out)
        return 0
    if a.cmd == "base":
        phase_base(a.sites or [s for s in SITES if s != "sauce"], out, label=a.label, url=a.url)
    else:
        phase_stab(a.sites or list(STAB_DEFAULT), out, url=a.url)
    status(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
