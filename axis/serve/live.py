"""(design-v2 2단계) 서버 쪽 live 묶기 흐름: 경로 단계 표시, 요청 대상 구절, 묶기 판정(+ 선택 LLM 1회), 다른 목록 찾기.

guide.py(/session/bind, /session/confirm, /session/check)가 SearchConfig.bind == "on"일 때만 부른다. 기본은 안 부름(지금 동작).

단계 표시(annotate):
- step["bind"] = "slot": 묶음 슬롯 단계(locator.name_match == "slot", 행마다 같은 모양 링크/버튼). 줄은 live에서 고른다.
- step["bind"] = "link": 이름 있는 링크인데 같은 화면에서 같은 템플릿 화면(URL에 '*')으로 가는 링크가 둘 이상(지도의 첫 표본 이름,
  예: /account의 'The Night Train'). 다른 줄이 분명히 맞을 때만 그 줄로 바꾼다(나머지는 지도 링크 그대로).
- step["target_check"] = True: 확인 단계인데 인스턴스 화면(출발 화면 URL 템플릿에 '*')이거나, 슬롯 단계거나, 앞에 항목 단계가 있음.
  이 단계는 위젯이 지문(클릭할 대상의 줄 글자 또는 화면 제목)을 보내 통과해야 서버가 확인을 받는다.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from axis.serve import bind as B

log = logging.getLogger("axis.serve")
WALK_PAGES = 4          # 다음 쪽 링크 따라가기 상한(단계 하나에)
WALK_LISTS = 3          # 다른 목록 화면으로 돌아가기 상한(목표 하나에)
LLM_ROWS = 30           # LLM 묶기에 보이는 후보 줄 수 상한


def _tpl(sm, sid: Optional[str]) -> str:
    st = sm.gv.states.get(sid or "")
    return st.url_template if st is not None else ""


def _is_template(sm, sid: Optional[str]) -> bool:
    return "*" in _tpl(sm, sid)


def _link_collection(sm, a) -> bool:
    """이름 있는 링크 a가 '같은 화면 → 같은 템플릿 화면' 링크 둘 이상 중 하나인가."""
    if a.locator is None or a.locator.role != "link" or not a.dst_state or not _is_template(sm, a.dst_state):
        return False
    key = ("live_links", a.src_state, a.dst_state)
    if key not in sm.cache:
        sm.cache[key] = sum(1 for b in sm.gv.action_list if b.src_state == a.src_state and b.dst_state == a.dst_state
                            and b.locator is not None and b.locator.role == "link" and not b.in_place)
    return sm.cache[key] >= 2


def annotate(sm, plan: Optional[dict], lang: str = "ko") -> Optional[dict]:
    if not plan:
        return plan
    seen_item = False
    for st in plan["steps"]:
        a = sm.gv.actions.get(st["action_id"])
        loc = st.get("locator") or {}
        kind = None
        if loc.get("name_match") == "slot":
            kind = "slot"
        elif a is not None and st["kind"] == "click" and _link_collection(sm, a):
            kind = "link"
        if kind:
            st["bind"] = kind
            if kind == "slot" and st.get("slot_hint") and not (plan.get("item") or {}).get("text"):
                # 지도의 첫 표본 이름('The Quiet River · …')을 단계 문구에 안 보임: 줄은 live에서 묶는다(위젯이 묶은 줄로 문구를 바꿈)
                from axis.serve.steps import step_text
                st["slot_hint"] = None
                st["text"] = step_text(sm.gv.actions[st["action_id"]], None, lang)
        if st.get("confirm") and (kind == "slot" or seen_item or _is_template(sm, st["src"])):
            st["target_check"] = True
        seen_item = seen_item or bool(kind)
    # 확인 단계마다 '바로 앞 항목 단계'(그 사이에 다른 항목 단계 없음)를 적어 둔다: 대상 대조의 앞 단계 묶음(chain)은 그 단계 것만 쓴다.
    # 그 단계가 이름 있는 링크면(같은 목록의 다른 줄 = 다른 대상) 대상 없는/비슷한 요청일 때 묻는다(지도 첫 표본 안 따름)
    last = None
    for st in plan["steps"]:
        if st.get("target_check") and last is not None:
            st["item_step"] = last["idx"]
            if last.get("bind") == "link":
                last["bind_ask"] = True
        if st.get("bind"):
            last = st
    # 엄격 묶기(목록에 없음·묻기·walk)는 뒤에 대상 대조 확인 단계가 있는 경로의 항목 단계만. 나머지(정보 요청이 지나는 메뉴 슬롯 등)는
    # 조언만: 한 줄로 묶이면 그 줄, 아니면 예전 길(개발 fr01: 'Visit' 메뉴 슬롯에서 LLM이 '없음' -> 갈 수 있던 정보 화면을 잃음)
    if any(st.get("target_check") for st in plan["steps"]):
        j = max(k for k, st in enumerate(plan["steps"]) if st.get("target_check"))
        for st in plan["steps"][:j + 1]:
            if st.get("bind"):
                st["bind_strict"] = True
    return plan


def goal_names(sm, plan: Optional[dict]) -> list[str]:
    """요청에서 기능 낱말로 뺄 이름: 경로의 버튼/확인 단계 이름 + 목표 화면 제목의 앞부분은 안 씀(인스턴스 이름일 수 있음)."""
    out = []
    for st in (plan or {}).get("steps") or []:
        loc = st.get("locator") or {}
        if loc.get("name") and (st.get("confirm") or loc.get("role") in ("button", "tab", "menuitem")):
            out.append(loc["name"])
    return out


def arg_values(sm) -> list[str]:
    """지도의 닫힌 선택지 값(인자). 요청에서 대상 구절로 안 씀(지점 이름 'Eastside' 등)."""
    if "live_args" not in sm.cache:
        from axis.serve.options import _slots_cache
        vals = []
        for sls in _slots_cache(sm).values():
            for sl in sls:
                vals += [o for o in sl.options if o not in vals]
        sm.cache["live_args"] = vals
    return sm.cache["live_args"]


def want_for(sm, query: str, plan: Optional[dict]) -> dict:
    return B.want(query, goal_names(sm, plan), arg_values(sm))


PAGER = re.compile(r"^(\d+|next|previous|prev|다음|이전|[<>›‹»«]+|more|더 ?보기)$", re.I)


def pager_rows(rows: list[dict]) -> bool:
    """후보 줄이 쪽 번호/다음 링크뿐이면 묶을 항목 목록이 아님(쪽 넘김 슬롯) -> 묶기 안 함(예전 길)."""
    names = [B.norm(r.get("name") or "") for r in rows]
    return bool(names) and sum(bool(PAGER.match(n)) for n in names) >= 0.8 * len(names)


PICK_SYS = ("웹 페이지 목록에서 사용자가 말한 대상 항목을 고른다. 요청이 가리키는 항목이 목록에 분명히 있으면 그 번호, "
            "없거나 확실하지 않으면 0. 요청이 한국어이고 목록이 영어여도 뜻이 같으면 고른다. 숫자 하나만 답한다.")
VERIFY_SYS = ("사용자 요청이 가리키는 대상과 웹 페이지 항목이 같은 것인지 판단한다. 먼저 항목 이름을 한국어로 옮기고, "
              "그 뜻이 요청 대상과 같은 것을 가리키면 '예', 낱말이나 주제가 일부만 겹치고 다른 것이면 '아니오'.\n"
              "형식(두 줄만):\n번역: <항목 이름의 한국어>\n답: 예|아니오")


def _mask(s: str) -> str:
    return re.sub(r"[0-9]", "#", B.norm(s))[:70]


def llm_pick(sm, cfg, query: str, rows: list[dict], st) -> Optional[int]:
    """S1+M식 live 고르기: (1) 요청 + live 후보 이름(숫자 가림, 최대 LLM_ROWS)에서 번호 1회, (2) 번호를 골랐으면 그 한 줄이
    요청 대상과 같은 것인지 확인 1회(항목 이름을 옮겨 보고 예/아니오). 둘 다 통과해야 묶음 -> 후보 i, 아니면 -1(없음), 실패 None.
    개발 split에서 (1)만 쓰면 '채소 키우는 책' -> 'The Lost Garden' 같은 낱말 겹침 오답이 나서 (2)를 더함(docs/design-v2-step2.md)."""
    from axis.serve.store import _ask, _llm_for
    rs = rows[:LLM_ROWS]
    lines = [f"{k + 1}. {_mask(r.get('label') or r.get('name') or '')}" for k, r in enumerate(rs)]
    msgs = [{"role": "system", "content": PICK_SYS},
            {"role": "user", "content": f"요청: {query}\n목록:\n" + "\n".join(lines) + "\n답(번호 또는 0):"}]

    def parse(t: str) -> int:
        m = re.search(r"-?\d+", t or "")
        if not m:
            raise ValueError("번호 없음")
        n = int(m.group(0))
        if n < 0 or n > len(rs):
            raise ValueError("범위 밖")
        return n
    llm = _llm_for(cfg)
    n = _ask(llm, msgs, parse, st, 8)
    if n is None:
        return None
    if n == 0:
        return -1
    item = _mask(rs[n - 1].get("label") or rs[n - 1].get("name") or "")

    def yes(t: str) -> bool:
        tail = (t or "").split("답")[-1]
        return "예" in tail and "아니" not in tail
    ok = _ask(llm, [{"role": "system", "content": VERIFY_SYS}, {"role": "user", "content": f"요청: {query}\n항목: {item}"}],
              yes, st, 40)
    if ok is None:
        return None
    return rs[n - 1]["i"] if ok else -1


def alt_lists(sm, step: dict, here: Optional[str], tried: list[str]) -> list[str]:
    """같은 항목 템플릿(step dst)으로 가는 묶음 슬롯 행동의 다른 출발 화면(목록), 지금 화면·이미 가 본 곳 빼고, here에서 경로 비용 순."""
    from axis.build._paths import models as M
    dst = step.get("dst") or (sm.gv.actions[step["action_id"]].dst_state if step.get("action_id") in sm.gv.actions else None)
    if not dst:
        return []
    srcs = []
    for a in sm.gv.action_list:
        if a.dst_state == dst and a.locator is not None and a.locator.name_match == "slot" and a.src_state not in srcs:
            srcs.append(a.src_state)
    out = []
    for s in srcs:
        if s in tried or s == step.get("src") or s == here:
            continue
        ps = M.plan(sm.gv, sm.G, here or sm.entry, goal_state=s, k=1) if here else []
        if ps:
            out.append((ps[0].cost, s))
    return [s for _, s in sorted(out)][:WALK_LISTS]
