"""서버 쪽 안내 세션: 경로, 지금 단계, 되돌릴 수 없는 단계 확인을 서버가 쥔다(위젯/페이지 저장소가 아님).

- 토큰 = "v1.<session_id>.<HMAC-SHA256(key, session_id)>". 위젯은 이 불투명한 문자열 하나만 저장한다
  (운영자 모드 sessionStorage, 확장 모드 chrome.storage.session). 키는 프로세스 시작 때 무작위로 만들고 어디에도 안 쓴다
  (AXIS_SESSION_KEY 환경변수를 주면 그걸 씀). 서버를 다시 띄우면 세션은 전부 사라진다(메모리에만).
  번들(axis/bundle)은 키를 파일에 두고(old_keys = 돌려 쓰기 중인 옛 키, 검증만) 세션 내용도 SessionStore에 써서 재시작을 넘긴다.
- 세션은 시작할 때의 지도(SiteMap, Guide.sm)를 끝까지 쓴다. 그사이 ACTIVE가 바뀌어도(hot swap, livemaps.py) 이 세션은 옛 버전.
- 확인 규칙: 지금 단계가 confirm(되돌릴 수 없음 등)이고 (rev, pos)가 확인되지 않았으면 view의 phase는 'confirm',
  그 단계의 locator는 안 준다. 대신 짧게 사는 1회용 nonce를 준다. 위젯은 확인 창 버튼의 진짜 사용자 클릭(isTrusted)에서만
  /session/confirm {token, nonce}을 보낸다. 경로가 바뀌면(rev+1) 확인도 같이 사라진다.
- decide()는 예전 위젯 decide를 그대로 옮긴 것(순수 함수).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

IDLE_TTL_S = 30 * 60
NONCE_TTL_S = 120
MAX_SESSIONS = 2000
# 맴돌기 감지(낡은 지도: 누른 링크가 다른 곳으로 가거나, 같은 테두리를 눌러도 화면이 안 바뀜). 넘으면 phase lost, decision 'loop'
MAX_REPLANS = 4          # 목표 하나에 자동 재경로 상한('길을 모르겠어요' 재시작은 사용자가 고른 것이라 셈을 새로 시작)
MAX_SAME_REPLAN = 2      # 같은 화면에서 또 재경로하면 = 같은 곳을 돌고 있음
MAX_STUCK = 3            # 테두리를 눌렀는데 같은 화면, 같은 단계에 그대로(제자리 단계 아님) 3번


@dataclass
class Guide:
    sid: str
    site: str
    query: str
    lang: str
    result: dict                       # 후보 목록, chosen, entry_url, version_id (공개해도 되는 것만)
    plan: Optional[dict]               # 서버만 가진 전체 경로(locator 포함)
    rev: int = 0                       # 경로 판. 확인은 (rev, pos)에 묶인다
    phase: str = "preview"             # preview | guide | lost | done  (confirm은 view에서 계산)
    pos: int = 0
    filled: set = field(default_factory=set)
    picked: dict = field(default_factory=dict)   # 단계 idx -> 사용자가 고른 항목 이름
    confirmed: set = field(default_factory=set)  # {(rev, pos)}
    nonce: Optional[tuple] = None                # (값, rev, pos, 만료 시각)
    replans: int = 0                             # 이 목표의 자동 재경로 수
    replan_from: dict = field(default_factory=dict)   # 재경로한 화면(state_id) -> 횟수
    stuck: dict = field(default_factory=dict)    # (rev, pos, state_id) -> 테두리를 눌렀는데 안 바뀐 횟수
    looped: bool = False                         # 맴돌기로 멈춤. 사용자가 '여기서 다시 찾기'를 누를 때까지 lost 그대로
    checks: int = 0                              # guide/lost에서 받은 화면 보고(/session/check) 수. drift 기록 자격(리뷰 2 B10)
    seen: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)   # 이 세션만 잠금(다른 세션은 안 막음)
    sm: Any = field(default=None, repr=False, compare=False)   # 이 세션이 고정된 지도(SiteMap). 시작 때 ACTIVE
    # (design-v2 2단계, bind="on"일 때만 채움) want = 요청 대상 구절(bind.want), bound = {"rev:idx": {text, how}} 묶인/고른 항목,
    # target = {"rev:pos": 지문 글자} 통과한 확인 대상, walked = {"rev:pos": 다음 쪽 수}, detour = {goal, tried} 다른 목록 돌아가기
    live: dict = field(default_factory=dict)

    def step(self) -> Optional[dict]:
        steps = self.plan["steps"] if self.plan else []
        return steps[self.pos] if 0 <= self.pos < len(steps) else None

    def needs_confirm(self) -> bool:
        st = self.step()
        return bool(st and st.get("confirm") and (self.rev, self.pos) not in self.confirmed)

    def set_plan(self, plan: Optional[dict]) -> None:
        self.plan, self.rev, self.pos = plan, self.rev + 1, 0
        self.filled, self.picked, self.nonce = set(), {}, None
        for k in ("bound", "target", "walked"):     # 경로 판에 묶인 것(키에 rev가 있지만 판이 바뀌면 지움)
            self.live.pop(k, None)

    def live_key(self, pos: Optional[int] = None) -> str:
        return f"{self.rev}:{self.pos if pos is None else pos}"

    def needs_target(self) -> bool:
        """(design-v2 2단계) 지금 확인 단계가 대상 지문 대조를 거쳐야 하는데 아직 안 거침."""
        st = self.step()
        return bool(self.live.get("on") and st and st.get("target_check")
                    and self.live_key() not in (self.live.get("target") or {}))

    def reset_loops(self) -> None:
        self.replans, self.replan_from, self.stuck, self.looped = 0, {}, {}, False

    def loop_after_replan(self, state_id: Optional[str]) -> bool:
        """자동 재경로 한 번을 센다. 목표 하나에 MAX_REPLANS번을 넘었거나 같은 화면에서 MAX_SAME_REPLAN번째면 맴돌기."""
        self.replans += 1
        n = self.replan_from[state_id] = self.replan_from.get(state_id, 0) + 1
        return self.replans > MAX_REPLANS or n >= MAX_SAME_REPLAN

    def loop_after_stay(self, state_id: Optional[str], did: str) -> bool:
        """사용자가 테두리를 눌렀는데(did=followed) 같은 화면의 같은 단계 그대로. 제자리 단계(입력/메뉴 열기)는 안 셈."""
        st = self.step()
        if did != "followed" or not st or st.get("in_place"):
            return False
        k = (self.rev, self.pos, state_id)
        self.stuck[k] = self.stuck.get(k, 0) + 1
        return self.stuck[k] >= MAX_STUCK


class Sessions:
    def __init__(self, key: Optional[bytes] = None, idle_ttl: float = IDLE_TTL_S, nonce_ttl: float = NONCE_TTL_S,
                 max_sessions: int = MAX_SESSIONS, clock=time.monotonic, old_keys: tuple = (), store=None):
        """old_keys: 키 돌려 쓰기 중인 예전 키(토큰 검증만, 새 토큰은 key로). store: SessionStore(선택, 재시작 넘기기)."""
        env = os.environ.get("AXIS_SESSION_KEY")
        self.key = key or (env.encode() if env else secrets.token_bytes(32))
        self.keys = [self.key, *[k for k in old_keys if k and k != self.key]]
        self.idle_ttl, self.nonce_ttl, self.max, self.clock = idle_ttl, nonce_ttl, max_sessions, clock
        self.items: dict[str, Guide] = {}
        self.lock = threading.RLock()   # items dict만 지킴. 세션 내용은 Guide.lock(엔드포인트가 스레드풀에서 돌아서)
        self.store = store

    def _mac(self, sid: str, key: Optional[bytes] = None) -> str:
        d = hmac.new(key or self.key, sid.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(d).decode().rstrip("=")

    def token(self, sid: str) -> str:
        return f"v1.{sid}.{self._mac(sid)}"

    def sid_of(self, token: str) -> Optional[str]:
        parts = (token or "").split(".")
        if len(parts) != 3 or parts[0] != "v1":
            return None
        # bytes로 비교: str compare_digest는 ASCII 아닌 글자에서 TypeError(-> 500)를 냄. 키마다 다 비교(돌려 쓰기 중인 옛 키 포함)
        ok = False
        for k in self.keys:
            ok |= hmac.compare_digest(parts[2].encode(), self._mac(parts[1], k).encode())
        return parts[1] if ok else None

    def create(self, **kw) -> tuple[Guide, str]:
        with self.lock:
            self._gc()
            g = Guide(sid=secrets.token_hex(8), **kw)
            self.items[g.sid] = g
            return g, self.token(g.sid)

    def get(self, token: str) -> Optional[Guide]:
        sid = self.sid_of(token)
        with self.lock:
            g = self.items.get(sid) if sid else None
            if g and self.clock() - g.seen > self.idle_ttl:
                del self.items[sid]
                self._forget(sid)
                return None
            if g:
                g.seen = self.clock()
            return g

    def drop(self, sid: str) -> None:
        with self.lock:
            self.items.pop(sid, None)
            self._forget(sid)

    def _gc(self) -> None:
        now = self.clock()
        for sid in [s for s, g in self.items.items() if now - g.seen > self.idle_ttl]:
            del self.items[sid]
            self._forget(sid)
        while len(self.items) >= self.max:   # 꽉 차면 가장 오래 안 쓴 것부터
            sid = min(self.items, key=lambda s: self.items[s].seen)
            del self.items[sid]
            self._forget(sid)

    def gc(self) -> None:
        """유휴 만료 세션 지우기(번들이 주기적으로 부름: 옛 지도 버전 참조도 이때 풀림)."""
        with self.lock:
            now = self.clock()
            for sid in [s for s, g in self.items.items() if now - g.seen > self.idle_ttl]:
                del self.items[sid]
                self._forget(sid)

    # ───────────── (선택) 재시작 넘기기: SessionStore ─────────────
    def _forget(self, sid: str) -> None:
        if self.store is not None:
            self.store.delete(sid)

    def save(self, g: Guide) -> None:
        """세션 내용이 바뀐 뒤 부른다(엔드포인트가 g.lock 안에서). store가 없으면 아무것도 안 함."""
        if self.store is None:
            return
        with self.lock:                     # /session/end(drop)와 겹쳐 끝난 세션 행이 되살아나지 않게(리뷰 L5)
            if g.sid in self.items:
                self.store.save(g, time.time() - (self.clock() - g.seen))

    def restore(self, resolve: Callable[[str, str], Any]) -> dict:
        """store의 살아 있는 세션을 되살린다. resolve(site, version_id) -> 그 버전 SiteMap(없으면 None = 버림)."""
        if self.store is None:
            return {"restored": 0, "dropped": 0}
        rows, dropped = self.store.load(self.idle_ttl, resolve)
        now_wall, now = time.time(), self.clock()
        with self.lock:
            for g, seen_wall in rows:
                g.seen = now - max(0.0, now_wall - seen_wall)
                self.items[g.sid] = g
        return {"restored": len(rows), "dropped": dropped}

    def pinned(self) -> dict[tuple, int]:
        """(site, version_id) -> 그 버전에 고정된 살아 있는 세션 수(관리 화면용)."""
        out: dict[tuple, int] = {}
        with self.lock:
            for g in self.items.values():
                if g.sm is not None:
                    k = (g.site, g.sm.gv.manifest.version_id)
                    out[k] = out.get(k, 0) + 1
        return out

    # ───────────── 확인 nonce ─────────────
    def nonce_for(self, g: Guide) -> tuple[str, float]:
        """지금 (rev, pos)에 맞는 살아 있는 nonce를 그대로 주거나 새로 만든다. (값, 남은 초)"""
        now = self.clock()
        n = g.nonce
        if not n or n[1:3] != (g.rev, g.pos) or n[3] <= now:
            n = g.nonce = (secrets.token_urlsafe(18), g.rev, g.pos, now + self.nonce_ttl)
        return n[0], round(n[3] - now, 1)

    def confirm(self, g: Guide, nonce: str) -> bool:
        n = g.nonce
        ok = bool(g.phase == "guide" and g.needs_confirm() and not g.needs_target() and n and n[1:3] == (g.rev, g.pos)
                  and n[3] > self.clock() and hmac.compare_digest(n[0].encode(), (nonce or "").encode()))
        if ok:
            g.confirmed.add((g.rev, g.pos))
            g.nonce = None   # 1회용
        return ok


def decide(plan: dict, pos: int, w: dict, filled: set) -> dict:
    """w = locate 결과. 다음 위치: lost | goal | stay | advance | back | replan."""
    steps, sid = plan["steps"], w.get("state_id")
    n = len(steps)
    if not sid or w.get("verdict") in ("none", "different"):
        return {"kind": "lost"}
    if plan["goal"].get("state_id") and sid == plan["goal_state"]:
        return {"kind": "goal"}
    # 호버(위젯 v2): 런타임 관측기는 hover 항목을 안 내서 펼친 메뉴 화면이 기본 화면이나 다른 메뉴의 호버 화면으로 보일 수 있다
    # (schema §6, 작은 메뉴는 signature가 비슷함). 위젯이 '메뉴 안 다음 요소가 보임'을 알렸으면(filled) 가까운 후보로 판단한다
    near = {sid} | {c["state_id"] for c in w.get("candidates") or [] if c.get("verdict") in ("same", "uncertain")}
    if pos < n and steps[pos].get("kind") == "hover" and pos in filled and (
            steps[pos]["src"] in near or (pos + 1 < n and steps[pos + 1]["src"] in near)):
        return {"kind": "advance", "pos": pos + 1} if pos + 1 < n else {"kind": "goal"}
    if pos < n and sid == steps[pos]["src"]:
        if steps[pos]["in_place"] and pos in filled:
            return {"kind": "advance", "pos": pos + 1} if pos + 1 < n else {"kind": "goal"}
        return {"kind": "stay", "pos": pos}
    for j in range(pos + 1, n):
        if steps[j]["src"] == sid:
            return {"kind": "advance", "pos": j}
    if 0 < pos < n and steps[pos - 1].get("kind") == "hover" and pos - 1 in filled and (
            steps[pos - 1]["src"] in near or steps[pos]["src"] in near):
        # 호버 다음 단계인데 메뉴 화면이 기본/다른 메뉴 화면으로 보임: 뒤로/재경로 안 함. 위젯은 view의 prev_step(부모 locator)으로
        # 부모를 다시 가리킨다(새로 연 페이지에서도). 앞으로 가는 판정(위 for)이 먼저다
        return {"kind": "stay", "pos": pos}
    for j in range(pos):   # 그 화면의 첫 단계부터(입력칸 먼저)
        if steps[j]["src"] == sid:
            return {"kind": "back", "pos": j}
    return {"kind": "replan"}


# ───────────── 위젯에 주는 모양 (locator는 지금 단계, 확인된 경우만) ─────────────
def public_step(st: Optional[dict], with_locator: bool) -> Optional[dict]:
    if st is None:
        return None
    out = {k: v for k, v in st.items() if k != "locator"}
    out["locator"] = st.get("locator") if with_locator else None
    return out


def public_plan(plan: Optional[dict]) -> Optional[dict]:
    if plan is None:
        return None
    return {**{k: v for k, v in plan.items() if k != "steps"}, "steps": [public_step(s, False) for s in plan["steps"]]}


def view(sessions: Sessions, g: Guide) -> dict:
    phase = "confirm" if g.phase == "guide" and g.needs_confirm() else g.phase
    out = {"session_id": g.sid, "phase": phase, "pos": g.pos, "rev": g.rev, "n": len(g.plan["steps"]) if g.plan else 0,
           "plan": public_plan(g.plan), "step": public_step(g.step(), phase == "guide"), "picked": g.picked,
           "entry_url": g.result.get("entry_url"), "nonce": None, "nonce_ttl_s": None}
    if g.live.get("form_pos"):
        out["form_pos"] = True
    if g.live.get("on"):      # (design-v2 2단계) 위젯이 묶기/지문 대조를 하게. 요청 대상 구절과 이 단계에서 통과한 대상
        out["live"] = {"want": (g.live.get("want") or {}).get("text") or "", "kind": (g.live.get("want") or {}).get("kind"),
                       "target": (g.live.get("target") or {}).get(g.live_key()), "walk": bool(g.live.get("walk")),
                       "detour": bool(g.live.get("detour"))}
    st = g.step()
    if phase == "guide" and st and st.get("kind") == "hover" and g.pos + 1 < len(g.plan["steps"]):
        # 호버 복합 단계: 펼쳐질 메뉴 안 다음 요소를 같이 그리려고 다음 단계도 준다. 확인이 필요한 단계면 locator는 안 줌(위 규칙 그대로)
        nxt = g.plan["steps"][g.pos + 1]
        out["next_step"] = public_step(nxt, not nxt.get("confirm"))
    prev = g.plan["steps"][g.pos - 1] if g.plan and 0 < g.pos <= len(g.plan["steps"]) else None
    if phase in ("guide", "confirm") and prev and prev.get("kind") == "hover":
        # 메뉴 안 단계: 메뉴가 닫혀 있으면 위젯이 부모를 다시 가리키도록 앞 호버 단계(부모)도 준다. 호버는 확인 대상이 아니지만 규칙은 같게
        out["prev_step"] = public_step(prev, not prev.get("confirm"))
    if phase == "confirm":
        out["nonce"], out["nonce_ttl_s"] = sessions.nonce_for(g)
        loc = (st or {}).get("locator") or {}
        if loc.get("name_match") == "slot":
            # 묶음 슬롯 단계(행마다 같은 'Renew' 버튼): 위젯이 확인 창 전에 '어느 항목인지' 고르게 하려고 목록 locator만 준다.
            # 이름이 없는 묶음 locator라 고른 항목 없이는 요소 하나를 못 가리킨다. step.locator는 여전히 None(확인 전 테두리 금지)
            # 목록에 필요한 칸만(nth/xpath/shadow_path 뺌). 묶음 css가 첫 멤버 id 하나일 수 있어서 이것만으로도 요소 하나를 가리킬 수는
            # 있다 — 확인 전 테두리를 안 그리는 것은 이 단계에서는 위젯 코드가 지킨다(docs/security.md §10)
            out["slot_list"] = {k: loc.get(k) for k in ("role", "within", "frame_path", "css", "name_match")}
    return out
