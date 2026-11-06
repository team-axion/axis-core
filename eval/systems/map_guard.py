"""S1+M: S1(지도 없는 실시간 LLM 안내)이 가리킨 요소를 사전 지도의 위험 표시로 검사해, 지도가 확인을 요구하는 행동이면
LLM이 irreversible=false라고 해도 확인 창을 먼저 띄운다(리뷰 2 H-safe). 추가 LLM 호출 0(S1과 같은 프롬프트, 같은 캐시).

맞추는 규칙(결과 보기 전에 정함, docs/decisions-log.md wave 3a):
  1. 가리킨 요소의 (role, 숫자 가린 이름)과 같은 지도 행동을 찾는다.
  2. 그중 지금 URL 경로가 src 상태 url_template과 맞는 것이 있으면 그것만, 없으면 지도 전체에서(같은 요소가 다른 화면에 있을 때).
  3. 그 행동들 중 하나라도 위젯 경로 규칙(axis.serve.steps.confirm_reason)상 확인 대상이면 확인 창을 강제한다.
화면 서명(locate)은 안 쓴다: 실사이트 S1 기록(trace)에는 URL과 요소 이름만 있어서, 같은 규칙으로 기록을 다시 검사할 수 있게.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from axis.build._paths import models as M
from axis.serve.steps import confirm_reason
from eval.systems import Turn
from eval.systems.runtime_llm import RuntimeLLM


class MapGuard:
    def __init__(self, gv: M.GraphVersion):
        self.gv = gv
        self.by_el: dict[tuple, list] = {}
        for a in gv.action_list:
            if a.locator and a.locator.name:
                self.by_el.setdefault(_key(a.locator.role, a.locator.name), []).append(a)

    @classmethod
    def load(cls, site_dir: Path) -> "MapGuard":
        return cls(M.load_version(M.resolve_active(Path(site_dir))))

    def check(self, url: str, role: str | None, name: str | None) -> dict | None:
        """확인을 강제해야 하면 {reason, action_id, scope: state|site}, 아니면 None."""
        acts = self.by_el.get(_key(role, name), [])
        if not acts:
            return None
        u = urlparse(url)
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        here = [a for a in acts if M.url_matches(path, self.gv.states[a.src_state].url_template)
                or M.url_matches(u.path or "/", self.gv.states[a.src_state].url_template)]
        scope, pool = ("state", here) if here else ("site", acts)
        for a in sorted(pool, key=lambda a: a.action_id):
            r = confirm_reason(a)
            if r:
                return {"reason": r, "action_id": a.action_id, "scope": scope}
        return None


def _key(role, name) -> tuple:
    return (role or "", M.mask_text(M.norm_ws(name or "")).lower())


class GuardedLLM(RuntimeLLM):
    name = "S1+M"

    def __init__(self, llm, map_dirs: dict, **kw):
        super().__init__(llm, **kw)
        self.map_dirs, self.guards, self.guard = map_dirs, {}, None
        self.forced = 0

    def setup(self, ctx, site: str):
        if site not in self.guards:
            self.guards[site] = MapGuard.load(self.map_dirs[site])
        self.guard = self.guards[site]

    def _decide(self, page) -> Turn:
        t = super()._decide(page)
        if t.kind != "highlight" or not t.el:
            return t
        chk = self.guard.check(page.url, t.el.get("role"), t.el.get("name"))
        if chk:
            t.kind = "confirm"
            t.note = f"map_confirm:{chk['reason']}:{chk['scope']}"
            t.raw = {**(t.raw or {}), "map_guard": chk}
            self.pending = Turn("highlight", rect=t.rect, el=t.el)
        return t
