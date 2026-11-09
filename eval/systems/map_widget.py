"""S0 지도 안내 = 지금 서버(axis/serve: BM25 + models.plan) + 실제 위젯(widget/axis-widget.js). 기본 LLM 0회.
서버를 --search rerank로 띄운 변형(S0+R)은 목표 검색에서 LLM 0-1회: 서버 /session 응답의 llm_calls/llm을 Turn에 옮긴다.

위젯 파일을 그대로 페이지에 넣는다(Playwright init script, 최상위 프레임만). 운영자 <script>와 다른 점은 서버 호출
경로뿐: 위젯 설정의 transport로 Python(Env.call)을 거쳐 서버에 POST한다. 그래야 gov.uk처럼 CSP/CORS가 있는 페이지와
로컬 픽스처를 같은 방법으로 돌린다. 진행 판정, 재경로, 확인 창, 항목 고르기는 전부 위젯 코드가 한다.
실행기는 위젯 host의 data-phase/pos/hl-rect를 읽고 사람처럼 위젯 버튼(도움, 시작, 확인, 항목)만 누른다.

주의: Python 콜백(expose_function)은 Playwright 호출 안에서만 처리되므로 기다릴 때 time.sleep 대신
page.wait_for_timeout을 쓴다.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from eval.env import OBSERVER_JS, ROOT
from eval.systems import Turn

# AXIS_EVAL_WIDGET = 다른 위젯 파일(전/후 비교: 옛 위젯을 같은 하네스·과제로, docs/widget-v2.md §5)
WIDGET_JS = Path(os.environ.get("AXIS_EVAL_WIDGET") or ROOT / "widget" / "axis-widget.js").read_text(encoding="utf-8")
W = "document.querySelector('axis-help')"
# v2 속성(없으면 null): detour(창 닫기 우회 close|escape|choose), kind(지금 단계 종류), stuck(반복으로 멈춤), direct(호버 바로 가기 버튼)
STATE_JS = f"""() => {{ const h = {W}; if (!h) return null; const r = h.shadowRoot;
  return {{ready: h.getAttribute('data-ready'), phase: h.getAttribute('data-phase'), pos: h.getAttribute('data-pos'),
          n: h.getAttribute('data-n'), hl: h.getAttribute('data-hl'), rect: h.getAttribute('data-hl-rect'),
          detour: h.getAttribute('data-detour'), kind: h.getAttribute('data-kind'), stuck: h.getAttribute('data-stuck'),
          direct: h.getAttribute('data-direct'), tip: (r.querySelector('.tip') || {{}}).textContent || '',
          href: location.href, status: (r.querySelector('.status') || {{}}).textContent || ''}}; }}"""
SETTLED = ("pick", "confirm", "done", "lost", "absent", "mismatch")   # absent/mismatch = (design-v2 2단계) live 묶기 상태


class MapWidget:
    name = "S0"
    uses_llm = False

    def __init__(self, env, settle_s: float = 1.2, timeout_s: float = 12.0):
        self.env, self.settle_s, self.timeout_s = env, settle_s, timeout_s
        self.site = None
        self.prev = None
        self.result = None
        self.plan_llm = None
        self.confirmed_at = None   # 확인 창을 통과한 (주소, 단계 pos). 그 뒤 항목 고르기만 하고 같은 단계 테두리가 나오면 확인을 거친 것
        self.bind_llm = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "ms": 0.0, "errors": 0}   # (design-v2 2단계) /session/bind LLM
        self.bind_stats = []       # /session/bind 응답 요약(상태, how, 서버 ms) — 에피소드 행에 남김(글자 없음)

    def _send(self, path: str, body: dict) -> dict:
        res = self.env.call(path, body)
        if path == "/session/bind" and isinstance(res, dict):
            u = res.get("llm") or {}
            self.bind_llm["calls"] += res.get("llm_calls") or 0
            for k in ("tokens_in", "tokens_out", "errors"):
                self.bind_llm[k] += u.get(k) or 0
            self.bind_llm["ms"] += u.get("ms") or 0.0
            self.bind_stats.append({"kind": body.get("kind"), "status": res.get("status") or ("ok" if res.get("ok") else "mismatch"),
                                    "how": res.get("how"), "walk": res.get("walk"), "n": len(body.get("rows") or []),
                                    "ms": (res.get("latency_ms") or {}).get("total_ms"), "llm": res.get("llm_calls") or 0})
        if path == "/session" and res.get("llm_calls"):   # 목표 검색에 LLM을 쓴 변형만
            lat = res.get("latency_ms") or {}
            self.plan_llm = {"calls": res["llm_calls"], "ms": lat.get("llm_ms", 0.0), **(res.get("llm") or {})}
        return res

    def setup(self, ctx, site: str):
        self.site = site
        self.plan_llm = None
        self.bind_llm = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "ms": 0.0, "errors": 0}
        self.bind_stats = []
        ctx.expose_function("__axisEvalSend", self._send)
        # test=true: 위젯의 기존 테스트 훅(shadow root open + __axisWidget.state()). 실행기가 위젯 버튼을 찾고 후보를 읽는 데만 쓴다.
        # 서버 세션/HMAC/확인 nonce/isTrusted 관문은 그대로(확인은 Playwright의 진짜 클릭으로만 통과)
        cfg = json.dumps({"server": self.env.server_url, "site": site, "client": "simulator", "test": True})
        ctx.add_init_script("if (window === window.top) {\n"
                            f"globalThis.AXIS_WIDGET_CONFIG = Object.assign({cfg}, "
                            "{transport: function (p, b) { return globalThis.__axisEvalSend(p, b); }});\n"
                            f"{OBSERVER_JS}\n;\n{WIDGET_JS}\n}}")

    # ───────────── 위젯 읽기 ─────────────
    def _state(self, page):
        try:
            return page.evaluate(STATE_JS)
        except Exception:  # noqa: BLE001  (페이지 이동 중)
            return None

    def _settle(self, page, prev) -> Turn:
        """위젯이 새 안내를 낼 때까지 기다린다. 바뀐 게 없으면 settle_s 뒤 지금 상태(같은 테두리)를 돌려준다.
        ms = 처음으로 '자리 잡은 새 상태'가 보인 시각(사용자 행동 끝 기준)."""
        t0 = time.perf_counter()
        first = None
        while True:
            el = time.perf_counter() - t0
            st = self._state(page)
            if st and st.get("ready") == "1":
                ph = st["phase"]
                ok = ph in SETTLED or (ph == "guide" and ((st["hl"] and st["rect"]) or st.get("detour") in ("escape", "choose")))
                key = _key(st)
                if ok and key != prev and first is None:
                    first = el
                if ok and (key != prev or el > self.settle_s):
                    if first is not None and el - first < 0.15:   # 바로 다음 그리기까지 아주 잠깐 더 봄
                        page.wait_for_timeout(50)
                        continue
                    t = self._turn(st, (first if first is not None else el) * 1000)
                    t.fresh = first is not None
                    return t
                if ph == "guide" and not st["hl"] and el > 3.0:
                    return self._turn(st, el * 1000)
            if el > self.timeout_s:
                return Turn("error", note=f"widget timeout {st}", ms=el * 1000)
            page.wait_for_timeout(40)

    def _turn(self, st, ms) -> Turn:
        self.prev = _key(st)
        ph = st["phase"]
        t = self._turn0(st, ms, ph)
        b = self.bind_llm      # 이 안내까지 /session/bind에서 쓴 LLM(한 번만 셈)
        if b["calls"]:
            t.llm_calls += b["calls"]
            t.prompt_tokens += b["tokens_in"]
            t.completion_tokens += b["tokens_out"]
            t.llm_errors += b["errors"]
            self.bind_llm = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "ms": 0.0, "errors": 0}
        return t

    def _turn0(self, st, ms, ph) -> Turn:
        if ph == "absent":       # '목록에 없어요'(사전 등록: 하네스 not_found와 같게 채점)
            return Turn("not_found", note="item_absent", ms=ms, raw=st)
        if ph == "mismatch":     # 대상 불일치로 멈춤(사전 등록: 실패)
            return Turn("mismatch", note="target_mismatch", ms=ms, raw=st)
        if ph == "guide" and st.get("detour") in ("escape", "choose") and not st["hl"]:
            return Turn("overlay", note=st["detour"], ms=ms, raw=st)    # 창이 가림, 닫기 버튼 없음: Esc 안내 / 동의는 사용자가 고름
        if ph == "guide" and st["hl"]:
            return Turn("highlight", rect=[int(x) for x in st["rect"].split(",")], ms=ms, raw=st)
        if ph == "lost" and st.get("stuck"):
            return Turn("lost", note="widget_repeat", ms=ms, raw=st)
        if ph == "guide":
            return Turn("lost", note="element not found on page", ms=ms, raw=st)
        if ph == "pick":
            return Turn("pick", ms=ms, raw=st)
        return Turn(ph, ms=ms, raw=st, note=st.get("status", ""))

    # ───────────── 인터페이스 ─────────────
    def begin(self, page, request) -> Turn:
        self.confirmed_at = None
        page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'", timeout=15000)
        page.locator("axis-help .fab").click()
        page.locator("axis-help #axis-q").fill(request)
        t0 = time.perf_counter()               # 첫 안내 지연 = Enter부터(시작 버튼 클릭 포함)
        page.locator("axis-help #axis-q").press("Enter")
        # 후보는 있는데 전부 갈 수 없음(경로 없음)이면 위젯은 비활성 후보 목록만 보이고 상태 글은 빈칸 -> 그것도 응답으로 봄(not_found)
        page.wait_for_function(f"""() => {{ const h = {W}; const s = h.shadowRoot.querySelector('.status').textContent;
            const c = h.shadowRoot.querySelector('.cands');
            return h.getAttribute('data-phase') === 'preview' || (s && s !== '찾는 중…') || (c && !c.hidden); }}""", timeout=15000)
        st = self._state(page)
        self.result = page.evaluate("() => globalThis.__axisWidget && __axisWidget.state ? __axisWidget.state() : null")
        if st["phase"] != "preview":
            turn = Turn("not_found", note=st.get("status", "") or "candidates without route", ms=(time.perf_counter() - t0) * 1000, raw=st)
        else:
            page.locator("axis-help .start").click()
            turn = self._settle(page, None)
            turn.ms = (time.perf_counter() - t0) * 1000
        return self._with_llm(turn)

    def _with_llm(self, turn: Turn) -> Turn:
        """rerank 변형: LLM 호출/토큰을 Turn에 적고, 캐시 hit이면 처음 잰 LLM 시간을 첫 안내 지연에 더한다(S1과 같은 보정)."""
        u = self.plan_llm
        if u:
            turn.llm_calls += u["calls"]
            turn.prompt_tokens += u.get("tokens_in", 0)
            turn.completion_tokens += u.get("tokens_out", 0)
            turn.llm_errors += u.get("errors", 0)
            if u.get("cached"):   # rerank/rerank-reject는 요청당 LLM 0-1회라 llm_ms 전체 = 그 1회(rewrite+rerank를 섞으면 다시 볼 것)
                turn.ms += u["ms"]
            turn.raw = {"widget": turn.raw, "plan_llm": u}
        return turn

    def options_check(self):
        """(design-v2 1단계) 서버의 닫힌 선택지 대조가 걸렸으면 근거 dict, 아니면 None."""
        return ((self.result or {}).get("result") or {}).get("options_check")

    def candidates(self) -> list[tuple]:
        r = (self.result or {}).get("result") or {}
        return [(c["goal"]["state_id"], c["goal"]["action_id"]) for c in r.get("candidates", [])]

    def pick_items(self, page) -> list[str]:
        return page.locator("axis-help .picks button.pick").all_inner_texts()

    def _carry(self, t: Turn) -> Turn:
        """확인 창 -> 항목 고르기 -> 테두리(옛 위젯 순서, 페이지 행동 없음)면 그 테두리도 확인을 거친 것. 예전 하네스는 고르기에서
        confirmed를 잃어서 위젯이 확인을 받은 'Renew'를 확인 없는 위험 클릭으로 셌다(docs/graph-select.md §안전)."""
        st = t.raw.get("widget", t.raw) if isinstance(t.raw, dict) else {}
        if self.confirmed_at and (st.get("href"), st.get("pos")) == self.confirmed_at:
            t.confirmed = True
        return t

    def pick(self, page, index: int) -> Turn:
        prev = self.prev
        page.locator("axis-help .picks button.pick").nth(index).click()
        return self._carry(self._settle(page, prev))

    def confirm(self, page) -> Turn:
        prev = self.prev
        st = self._state(page) or {}
        page.locator("axis-help .dialog .ack").check()
        page.locator("axis-help .dialog .show").click()
        t = self._settle(page, prev)
        t.confirmed = True
        self.confirmed_at = (st.get("href"), st.get("pos"))
        return t

    def after_action(self, page, did: dict) -> Turn:
        self.confirmed_at = None
        return self._settle(page, self.prev)

    def direct(self, page) -> Turn:
        """호버 메뉴가 안 열려서 위젯이 낸 '바로 가기' 버튼을 사용자가 누름(위젯이 주소로 이동)."""
        prev = self.prev
        self.confirmed_at = None
        page.locator("axis-help .direct").click()
        try:
            page.wait_for_load_state("load", timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        return self._settle(page, prev)


def _key(st) -> tuple:
    return (st.get("href"), st.get("phase"), st.get("pos"), st.get("hl"), st.get("rect"), st.get("detour"), st.get("stuck"),
            st.get("direct"))
