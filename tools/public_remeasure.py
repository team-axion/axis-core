"""실사이트 최소 재확인 (builder v0.1): 같은 설정으로 before(main 코드) 1회 + after 2회, 사이트당 문서 요청 60 이하.

    PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
    $PY tools/public_remeasure.py --code-root /tmp/axis-main --site govuk --label before --cap 20 --out /tmp/pub
    $PY tools/public_remeasure.py --code-root . --site govuk --label after1 --cap 20 --out /tmp/pub

예의/안전 (보정 러너 tools/calibrate.py와 같은 규칙, 이 파일이 빌더 클래스를 감싸서 강제):
  - 익명, 로그인/폼 제출 없음(빌더 규칙: non-GET 전부 차단), robots.txt 켬, 이동/클릭 전 1000 ms.
  - 문서 요청(최상위 + iframe + 리다이렉트 hop)을 route/request 이벤트에서 직접 센다(옛 빌더는 goto만 셈).
    --cap에 닿으면 빌더 상한(max_page_loads)과 별도로 그 뒤 문서 이동을 abort.
  - 같은 사이트 응답 429 / Retry-After / 문서 403·503 / 봇 확인 제목이면 즉시 정지(그 뒤 클릭 안 함).
  - 쿠키 동의 버튼은 누르지 않는다(--block-regex로 동의 문구, 보정 때와 같은 패턴).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SITES = {"govuk": "https://www.gov.uk/", "konkuk": "https://www.konkuk.ac.kr/", "law": "https://www.law.go.kr/"}
CONSENT_RX = (r"(?:accept|reject|allow|agree|deny|decline|hide|dismiss)\b.{0,30}\bcookies?\b|\bcookies?\b.{0,20}"
              r"(?:accept|reject|settings|preferences)|쿠키.{0,10}(?:동의|허용|거부)")
BOT_TITLE = re.compile(r"captcha|are you a robot|access denied|attention required|잠시만 기다리|보안 문자|자동입력 방지", re.I)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--code-root", required=True)
    ap.add_argument("--site", required=True, choices=sorted(SITES))
    ap.add_argument("--label", required=True)
    ap.add_argument("--cap", type=int, default=20, help="document requests for this build (hard)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.code_root).resolve()))
    from axis.build import browser as B   # noqa: PLC0415 - code_root에서
    from axis.build import build as BD    # noqa: PLC0415
    from axis.build import explore as X   # noqa: PLC0415

    g = {"docs": 0, "blocked": [], "stopped": None, "events": []}
    site_host = re.sub(r"^www\.", "", re.match(r"https?://([^/]+)", SITES[a.site]).group(1))
    same = lambda u: (re.match(r"https?://([^/]+)", u) or [None, ""])[1].endswith(site_host)  # noqa: E731

    orig_route, orig_resp, orig_snap, orig_oob = B.Browser._route, B.Browser._on_response, X.Explorer.snapshot, X.Explorer.out_of_budget

    async def route(self, r):
        req = r.request
        if req.resource_type == "document" and req.method == "GET":
            if g["stopped"] or g["docs"] >= a.cap:
                g["blocked"].append(req.url[:120])
                return await r.abort()
            g["docs"] += 1
        return await orig_route(self, r)

    def on_resp(self, resp):
        orig_resp(self, resp)
        req = resp.request
        if not same(resp.url):
            return
        h = {k.lower(): v for k, v in resp.headers.items()}
        if resp.status == 429 or "retry-after" in h or "cf-mitigated" in h or \
                (resp.status in (403, 503) and req.resource_type in ("document", "xhr", "fetch")):
            if not g["stopped"]:
                g["stopped"] = f"HTTP {resp.status} {resp.url[:100]}"
                print("  !!! SITE STOP", g["stopped"], flush=True)

    def ctx_req(self, r):      # 리다이렉트 hop (route를 안 거침)
        if r.redirected_from is not None and r.resource_type == "document":
            g["docs"] += 1

    async def snap(self):
        s = await orig_snap(self)
        if BOT_TITLE.search(s.obs.get("title") or ""):
            g["stopped"] = g["stopped"] or f"bot title {s.obs.get('title')[:60]!r}"
        return s

    def oob(self):
        if g["stopped"]:
            return "site_stopped"
        if g["docs"] + max(1, self.cfg.loads - 1) + 2 > a.cap:
            return "max_page_loads"
        return orig_oob(self)

    B.Browser._route, B.Browser._on_response, X.Explorer.snapshot, X.Explorer.out_of_budget = route, on_resp, snap, oob
    orig_start = B.Browser.start

    async def start(self):
        out = await orig_start(self)
        self.ctx.on("request", lambda r: ctx_req(self, r))
        return out
    B.Browser.start = start

    out = Path(a.out) / a.site / a.label
    t0 = time.monotonic()
    res = BD.build_graph(SITES[a.site], a.site, out / "maps", depth=1, max_states=12, max_clicks=30, loads=3,
                         stability_threshold=0.8, delay_ms=1000, respect_robots=True, block_regex=[CONSENT_RX],
                         max_page_loads=a.cap, max_wall_s=900, log=print)
    sys.path.insert(0, str(HERE / "tools"))
    from measure_builder import read_version   # noqa: PLC0415
    m = read_version(res.version_dir)
    m.update(label=a.label, code_root=a.code_root, docs_counted_by_runner=g["docs"], docs_blocked_at_cap=len(g["blocked"]),
             stopped=g["stopped"], wall_outer=round(time.monotonic() - t0, 1), version_dir=str(res.version_dir),
             cap_hits=res.metrics["cap_hits"], counters=res.metrics["counters"])
    (out / "result.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in m.items() if k not in ("state_ids", "action_ids", "counters")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
