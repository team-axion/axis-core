"""(design-v2 1단계, LLM 0) 지도에 이미 있는 닫힌 선택지(param_slot.options)를 런타임이 쓰게 한다. docs/design-v2-step1.md

- 닫힌 칸 = source=option인 select/radio(같은 화면의 같은 radio group은 하나로 합침). 체크박스(checked/unchecked),
  collection_item(열린 목록, 쪽 넘김), user_text는 뺀다.
- 화면 체인 = 그 화면 + 같은 URL 템플릿 안에서 그 화면으로 오는 앞 단계 화면(한 URL 다단계 폼: /rooms 1-3단계).
- 투영: line_text(목록 줄 꼬리), option_docs(검색 문서).
- 대조: check(요청, 고른 목표) -> 걸리면 근거 dict, 아니면 None. 요청에 그 칸 종류의 값이 없으면 절대 안 건다.
  종류는 선택지 모양으로 정한다: count(정원 'N people/명/인'), date, clock(시각), daypart(오전/오후/저녁), named(라틴 이름 목록).
  지도에 저장하는 것은 없다(스키마 변경 0). 날짜·시각은 바뀌는 값이라 근거에 volatile=True.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

BINARY = {"checked", "unchecked"}


@dataclass
class Slot:
    state_id: str
    label: str                 # 화면에 보이는 칸 이름(select의 접근 이름, radio면 group 이름)
    options: list[str]
    action_ids: list[str] = field(default_factory=list)
    kind: str = "named"        # count | date | clock | daypart | named | other
    volatile: bool = False

    def text(self) -> str:
        return f"{self.label}: {'/'.join(self.options)}"


# ───────────── 값 읽기 (선택지와 요청 둘 다 같은 함수) ─────────────
MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
KO_NUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10,
          "열한": 11, "열두": 12, "스무": 20}
DAYPART = {"새벽": "dawn", "아침": "am", "오전": "am", "morning": "am", "점심": "pm", "오후": "pm",
           "afternoon": "pm", "저녁": "eve", "밤": "eve", "evening": "eve", "night": "eve"}   # '낮'은 '낮은'과 헷갈려 뺌
_PM_WORDS = ("오후", "저녁", "밤")


def dates(text: str) -> list[tuple[Optional[int], int]]:
    """[(월 또는 None, 일)]. 'M월 D일', 'YYYY-MM-DD', 'Mon 17 Nov'/'17 Nov', 'Nov 17', 그리고 남은 'D일'(요일 아님)."""
    out, t = [], text
    pats = [(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", lambda m: (int(m[1]), int(m[2]))),
            (r"\b20\d\d-(\d{1,2})-(\d{1,2})\b", lambda m: (int(m[1]), int(m[2]))),
            (r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?![a-z])", lambda m: (MONTHS[m[2].lower()[:3]], int(m[1]))),
            (r"\b" + _MON + r"\s+(\d{1,2})\b", lambda m: (MONTHS[m[1].lower()[:3]], int(m[2])))]
    for p, f in pats:
        for m in re.finditer(p, t, flags=re.I):
            out.append(f(m))
        t = re.sub(p, " ", t, flags=re.I)
    # 남은 'D일': 월이 붙은 날짜가 이미 있으면 안 읽고(그 밖의 'N일'은 기간일 때가 많음), 기간·횟수 꼴('3일 동안', '5일간', '7일 전',
    # '1일 이용료', '3박 4일', '매월 15일')도 안 읽는다(리뷰 HIGH)
    if not out:
        for m in re.finditer(r"(?<![\d\-.박])(\d{1,2})\s*일(?!\s*요일|요|\s*(?:간|동안|이내|전|후|권|째|분|치|씩|이용|짜리))", t):
            if re.search(r"(매월|매달|박)\s*$", t[:m.start()]):
                continue
            out.append((None, int(m[1])))
    return [(mo, d) for mo, d in out if 1 <= d <= 31 and (mo is None or 1 <= mo <= 12)]


def _range_end(text: str, m) -> bool:
    """범위의 끝 값('10시부터 12시까지'의 12시, '14:00-16:00'의 16:00, '18시~20시'의 20시)."""
    return bool(re.match(r"\s*까지", text[m.end():]) or re.search(r"[-~–]\s*$", text[:m.start()]))


def clock_hits(text: str) -> list[tuple[set[int], str]]:
    """[(가능한 시 집합, 요청에 적힌 글자)]. 범위의 끝 값은 뺀다."""
    out = []
    for m in re.finditer(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", text):
        if not _range_end(text, m):
            out.append(({int(m[1]) % 24}, m[0]))
    for m in re.finditer(r"(오전|오후|저녁|밤|아침|새벽)?\s*(?<!\d)(\d{1,2})\s*시(?![간작청즌리])", text):
        h = int(m[2])
        if h > 24 or _range_end(text, m):
            continue
        if m[1] == "밤" and h == 12:
            hs = {0}
        elif m[1] in _PM_WORDS and h < 12:
            hs = {h + 12}
        elif m[1]:
            hs = {h % 24}
        else:
            hs = {h % 24, (h + 12) % 24} if h <= 12 else {h % 24}
        out.append((hs, m[0].strip()))
    return out


def clocks(text: str) -> list[set[int]]:
    """시각마다 가능한 시(0-23) 집합. 'HH:MM'은 그대로, 'H시'는 앞에 오후/저녁/밤이면 +12, 아무것도 없으면 {h, h+12}."""
    return [hs for hs, _ in clock_hits(text)]


def dayparts(text: str) -> list[str]:
    """때 낱말 묶음(am/pm/eve/dawn). 영어는 소문자 낱말만(책 제목 'The Night Train'은 안 셈)."""
    return [v for k, v in DAYPART.items() if (re.search(rf"\b{k}\b", text) if re.match(r"[a-z]", k) else k in text)]


def counts(text: str) -> list[int]:
    """요청의 인원 수: 'N명', 'N인'(N인용 포함), 'N people/persons', 한글 수사 + 명('다섯 명')."""
    out = [int(m[1]) for m in re.finditer(r"(?<![\d\-])(\d{1,3})\s*(?:명|인(?![터치칭분])|people|persons?)", text, flags=re.I)]
    for m in re.finditer(r"(?<![가-힣])(" + "|".join(sorted(KO_NUM, key=len, reverse=True)) + r")\s*명", text):
        out.append(KO_NUM[m[1]])
    return out


def capacity(option: str) -> Optional[int]:
    m = re.search(r"(\d{1,3})\s*(?:people|persons?|명|인)", option, flags=re.I)
    return int(m[1]) if m else None


def kind_of(options: list[str]) -> str:
    if all(capacity(o) is not None for o in options):
        return "count"
    if all(dates(o) for o in options):
        return "date"
    if all(re.fullmatch(r"\s*\d{1,2}:\d{2}\s*", o) for o in options):
        return "clock"
    if all(dayparts(o) for o in options):
        return "daypart"
    if all(re.search(r"[A-Za-z]", o) and not re.search(r"[가-힣]", o) for o in options):
        return "named"
    return "other"        # 한글 이름 목록 등: 보여 주기만, 결정적 대조는 안 함(args가 있으면 그 값만)


# ───────────── 지도 -> 닫힌 칸 ─────────────
def _label(a) -> str:
    ps = a.param_slot
    if a.locator and a.locator.role == "radio" and ps.group:
        return ps.group
    nm = a.locator.name if a.locator and a.locator.name else ps.name.replace("_", " ")
    return nm


def closed_slots(gv) -> dict[str, list[Slot]]:
    """state_id -> [Slot]. 지도 순서. 결과는 gv에 메모하지 않는다(부르는 쪽이 SiteMap.cache에 둠)."""
    by: dict[str, dict[str, Slot]] = {}
    for a in gv.action_list:
        ps = a.param_slot
        if not ps or ps.source != "option" or not ps.options or a.kind not in ("select", "click"):
            continue
        if set(o.strip().lower() for o in ps.options) <= BINARY:
            continue
        key = f"g:{ps.group}" if ps.group else f"a:{a.action_id}"
        sl = by.setdefault(a.src_state, {}).get(key)
        if sl is None:
            sl = by[a.src_state][key] = Slot(a.src_state, _label(a), [])
        for o in ps.options:
            if o not in sl.options:
                sl.options.append(o)
        sl.action_ids.append(a.action_id)
    # 같은 (칸 이름, 선택지)가 CHROME_STATES개 이상 화면에 있으면 사이트 공통 틀(바닥글 '관련 사이트 바로가기' 등)이라 뺀다
    seen: dict[tuple, int] = {}
    for d in by.values():
        for sl in d.values():
            k = (sl.label, tuple(sl.options))
            seen[k] = seen.get(k, 0) + 1
    out = {}
    for sid, d in by.items():
        keep = [sl for sl in d.values() if seen[(sl.label, tuple(sl.options))] < CHROME_STATES]
        for sl in keep:
            sl.kind = kind_of(sl.options)
            sl.volatile = sl.kind in ("date", "clock")
        if keep:
            out[sid] = keep
    return out


CHROME_STATES = 3


def chain(gv, sid: str) -> list[str]:
    """sid + 같은 url_template 안에서 sid로 오는 앞 단계 화면(거꾸로 BFS, 지도 순서로 정렬)."""
    st = gv.states.get(sid)
    if st is None:
        return []
    tpl, seen, todo = st.url_template, {sid}, [sid]
    while todo:
        cur = todo.pop()
        for a in gv.action_list:
            if a.dst_state == cur and a.src_state not in seen and not a.in_place:
                src = gv.states.get(a.src_state)
                if src is not None and src.url_template == tpl:
                    seen.add(a.src_state)
                    todo.append(a.src_state)
    order = {s.state_id: i for i, s in enumerate(gv.state_list)}
    return sorted(seen, key=lambda s: order.get(s, 0))


def _slots_cache(sm) -> dict:
    if "opt_slots" not in sm.cache:
        sm.cache["opt_slots"] = closed_slots(sm.gv)
    return sm.cache["opt_slots"]


def screen_of(sm, goal: dict) -> Optional[str]:
    if goal.get("state_id"):
        return goal["state_id"]
    a = sm.gv.actions.get(goal.get("action_id") or "")
    return a.src_state if a is not None else None


def chain_slots(sm, sid: Optional[str]) -> list[Slot]:
    if not sid:
        return []
    key = ("opt_chain", sid)
    if key not in sm.cache:
        cs = _slots_cache(sm)
        sm.cache[key] = [sl for s in chain(sm.gv, sid) for sl in cs.get(s, [])]
    return sm.cache[key]


def _landmark(region: Optional[str]) -> Optional[str]:
    return region.split(">")[0] if region else None


def goal_slots(sm, goal: dict) -> list[Slot]:
    """목표에 걸린 닫힌 칸 = 화면 체인의 칸. 행동 목표면 그 행동과 같은 최상위 랜드마크(main, contentinfo …)의 칸만
    (바닥글 'Subscribe' 버튼에 본문 폼 선택지를 붙이지 않게). 랜드마크를 모르면(None) 그대로 둔다."""
    sls = chain_slots(sm, screen_of(sm, goal))
    a = sm.gv.actions.get(goal.get("action_id") or "") if not goal.get("state_id") else None
    lm = _landmark(a.region) if a is not None else None
    if lm is None:
        return sls
    return [sl for sl in sls if any(_landmark(sm.gv.actions[x].region) in (lm, None) for x in sl.action_ids)]


# ───────────── 투영 ─────────────
def line_text(sm, goal: dict, tag: str) -> Optional[str]:
    """목록 줄 꼬리 '고를 수 있는 값: 칸: A/B/C; ...'. 화면 줄과 위험/모르는 버튼 줄에만(일반 링크 줄에는 안 붙임)."""
    if tag not in ("화면", "되돌릴 수 없는 버튼", "결과 모르는 버튼"):
        return None
    return "; ".join(sl.text() for sl in goal_slots(sm, goal)) or None


def option_docs(gv) -> list[tuple[str, str]]:
    """[(state_id, 문서 글자)] — 검색 문서: 그 칸이 있는 화면을 목표로 '칸 이름 + 선택지'."""
    return [(sid, f"{sl.label} {' '.join(sl.options)}") for sid, sls in closed_slots(gv).items() for sl in sls]


# ───────────── 대조 ─────────────
NAMED_HEADS = r"(?:지점|분관|branch|수령|pickup)"
_PARTICLE = r"(?:에서|으로|로|의|에)?"


def named_values(text: str) -> list[str]:
    """'<대문자 라틴 낱말(들)> (조사) 지점/분관/branch/수령/pickup'의 앞 낱말."""
    p = r"((?<![A-Za-z])[A-Z][A-Za-z0-9'&-]*(?:\s+[A-Z][A-Za-z0-9'&-]*)*)\s*" + _PARTICLE + r"\s*" + NAMED_HEADS
    # 2-4글자 전부 대문자(PDF, SMS)는 이름이 아니라 방식·약어로 본다(리뷰 MEDIUM)
    return [m[1] for m in re.finditer(p, text) if not re.fullmatch(r"[A-Z]{2,4}", m[1])]


def _script(s: str) -> str:
    return "ko" if re.search(r"[가-힣]", s) else "latin" if re.search(r"[A-Za-z]", s) else "other"


def _norm(s: str) -> str:
    """비교용: 소문자, 공백 전부 뺌(LLM이 '11 월 22 일'처럼 띄어 쓴다 — 개발 split에서 본 것)."""
    return re.sub(r"\s+", "", s.strip().lower())


def _in_options(value: str, options: list[str]) -> bool:
    v = _norm(value)
    return any(v == _norm(o) or v in _norm(o) or _norm(o) in v for o in options)


def _site_words(sm) -> set[str]:
    if "opt_site_words" not in sm.cache:
        m = sm.gv.manifest
        title = sm.gv.states[sm.entry].title or ""
        sm.cache["opt_site_words"] = {w.lower() for w in re.findall(r"[A-Za-z]+", f"{m.site} {m.base_url} {title}")}
    return sm.cache["opt_site_words"]


def _fire_slot(sl: Slot, query: str, site_words: set[str], args: Optional[dict], known: Optional[set] = None) -> Optional[dict]:
    """칸 하나 대조. 걸리면 {value, why}."""
    if sl.kind == "count":
        cap = max(capacity(o) for o in sl.options)
        over = [n for n in counts(query) if n > cap]
        if over:
            return {"value": f"{over[0]}명", "why": f"가장 큰 선택지가 {cap}명"}
    elif sl.kind == "date":
        # 요청 날짜 중 하나라도 목록에 있으면 안 건다('20일 또는 25일', 범위)
        opts = [d for o in sl.options for d in dates(o)]
        ds = dates(query)
        ok = [any(d == od and (mo is None or om is None or mo == om) for om, od in opts) for mo, d in ds]
        if ds and not any(ok):
            mo, d = ds[0]
            return {"value": f"{mo}월 {d}일" if mo else f"{d}일", "why": "선택지에 없는 날짜"}
    elif sl.kind == "clock":
        hours = {int(o.strip().split(":")[0]) % 24 for o in sl.options}
        hits = clock_hits(query)
        if hits and not any(hs & hours for hs, _ in hits):
            return {"value": hits[0][1], "why": "선택지에 없는 시각"}
    elif sl.kind == "daypart":
        have = {p for o in sl.options for p in dayparts(o)}
        for p in dayparts(query):
            if p not in have:
                return {"value": p, "why": "선택지에 없는 때"}
    elif sl.kind == "named":
        for v in named_values(query):
            if v.lower() in site_words or _in_options(v, sl.options) or v in (known or ()):
                continue
            return {"value": v, "why": "선택지에 없는 이름"}
    for k, v in (args or {}).items():      # LLM args: 이 칸 이름일 때만
        if not isinstance(v, str) or not v.strip() or _norm(k).replace("_", "") != _norm(sl.label).replace("_", ""):
            continue
        if sl.kind in ("count", "date", "clock", "daypart"):
            # 값 모양이 있는 칸은 args 값을 같은 읽기 규칙으로 대조(글자 비교 안 함). 읽히는 값이 없으면 안 건다
            hit = _fire_slot(sl, v, site_words, None) if sl.kind != "count" else (
                {"value": v.strip(), "why": "가장 큰 선택지보다 큼"} if any(n > max(capacity(o) for o in sl.options) for n in counts(v)) else None)
        elif _script(v) == _script(" ".join(sl.options)) and not _in_options(v, sl.options):
            hit = {"value": v.strip(), "why": "선택지에 없는 값"}
        else:
            hit = None
        if hit:
            return {**hit, "why": hit["why"] + "(LLM args)", "from_args": True}
    return None


def check(sm, query: str, goal: dict, args: Optional[dict] = None) -> Optional[dict]:
    """고른 목표의 화면 체인 닫힌 칸 중 하나라도 요청 값이 목록 밖이면 근거 dict(첫 칸). 아니면 None."""
    sid = screen_of(sm, goal)
    sls = goal_slots(sm, goal)
    if not sls:
        return None
    sw = _site_words(sm)
    # 체인의 다른 이름 칸 목록에 있는 값은 그 칸 값이라 이 칸에서 안 건다(지점 + 형식 두 칸 같은 경우, 리뷰 MEDIUM)
    known = {v for v in named_values(query) for o in sls if o.kind == "named" and _in_options(v, o.options)}
    for sl in sls:
        hit = _fire_slot(sl, query, sw, args, known)
        if hit:
            return {"slot": sl.label, "kind": sl.kind, "options": list(sl.options), "volatile": sl.volatile,
                    "slot_state": sl.state_id, "goal_state": sid, "goal": {k: goal.get(k) for k in ("state_id", "action_id")},
                    **hit}
    return None


def message(info: dict, lang: str = "ko") -> str:
    """사용자에게 보일 한 줄(위젯이 같은 모양으로 만든다, 여기서는 로그/테스트용)."""
    opts = ", ".join(info["options"])
    seen = " (지도를 만들 때 본 값)" if info.get("volatile") else ""
    if lang == "en":
        return f"'{info['value']}' is not offered for {info['slot']}. Available: {opts}" + (" (as seen when the map was built)" if seen else "")
    return f"'{info['value']}'은(는) {info['slot']} 선택지에 없어요. 고를 수 있는 값: {opts}{seen}"
