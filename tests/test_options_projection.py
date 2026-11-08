#!/usr/bin/env python3
"""design-v2 1단계: 닫힌 선택지 투영 + 대조(axis/serve/options.py). LLM 0(가짜 LLM), 브라우저 없음. docs/design-v2-step1.md

    PYTHONPATH=. /Users/neuron.bot/gradproject/AXIS/.venv/bin/python -m tests.test_options_projection

시험
  1 값 읽기: 날짜/시각/때/인원/이름 추출기가 요청과 선택지 모양을 맞게 읽고, 헷갈리는 글자(접수번호 2026-1014, 3층, 화요일,
    'The Night Train', 3시간, 시청)는 값으로 안 읽는다.
  2 지도 -> 닫힌 칸: eval/maps의 riverside-lib/saesol-gov에서 select/radio만(체크박스·항목·입력 빼고), radio group은 한 칸, 종류 판정,
    한 URL 다단계 폼(/rooms 1-3단계) 체인, 사이트 공통 틀 select는 뺌.
  3 대조: 목록 밖 값(Northside 지점, 10명, 25일, 새벽, 7시)이면 걸리고, 목록 안 값(Westside, 2명, 11월 18일, 저녁 6시)·다른 글자 체계
    (웨스트사이드)·값 없는 요청·사이트 이름이면 절대 안 건다. LLM args는 칸 이름이 맞고 글자 체계가 같을 때만.
  4 기본값 그대로: SearchConfig 기본이면 목록 메시지·검색 문서·결과가 예전과 같다(opt 손잡이 꺼짐 = 바이트 같음).
  5 서버 경로: 가짜 LLM으로 graph-fs + opt_check="on"이면 후보가 비고 근거가 stats/plan_for_query에 남고, "shadow"면 후보는 그대로.
    투영이 켜지면 위험 버튼 줄에 '고를 수 있는 값'이 붙고, args 판은 {"pick", "args"}를 읽는다(추가 호출 0).
  6 위젯: 근거 문구(ko/en)가 있고 extension 사본과 같다.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.llmclient import Reply  # noqa: E402
from axis.serve import options as O  # noqa: E402
from axis.serve import store  # noqa: E402
from axis.serve.search import LLMStats, SearchConfig, graph_messages, parse_pick_args  # noqa: E402

RIV, SAE = ROOT / "eval" / "maps" / "riverside-lib", ROOT / "eval" / "maps" / "saesol-gov"
_SM: dict = {}


def sm(p: Path):
    if p not in _SM:
        _SM[p] = store.load_site(p)
    return _SM[p]


def slot_state(m, label: str) -> str:
    return next(sid for sid, sls in O.closed_slots(m.gv).items() for s in sls if s.label == label)


class FakeLLM:
    def __init__(self, text_fn):
        self.text_fn, self.calls, self.seen = text_fn, 0, []

    def chat(self, msgs, max_tokens=20):
        self.calls += 1
        self.seen.append((msgs, max_tokens))
        return Reply(text=self.text_fn(msgs), latency_ms=0.0, tokens_in=0, tokens_out=0, cached=False)


def test_extractors():
    assert O.dates("11월 25일 오후") == [(11, 25)]
    assert O.dates("25일 체육관 예약") == [(None, 25)]
    assert O.dates("11월25일") == [(11, 25)]
    assert O.dates("Mon 17 Nov") == [(11, 17)] and O.dates("Nov 3") == [(11, 3)] and O.dates("2026-11-20") == [(11, 20)]
    for s in ("접수번호 2026-1014 철회", "시청 3층 소회의실", "화요일 저녁", "일요일에도 여는 지점", "3시간 이용"):
        assert O.dates(s) == [], s
    assert O.clocks("저녁 6시") == [{18}] and O.clocks("오후 2시로") == [{14}] and O.clocks("2시에") == [{2, 14}]
    assert O.clocks("18시에") == [{18}] and O.clocks("10:00") == [{10}]
    for s in ("3시간 이용", "시청 5층", "2026-1014"):
        assert O.clocks(s) == [], s
    assert O.counts("동아리 10명이") == [10] and O.counts("10인 이용") == [10] and O.counts("2인용") == [2]
    assert O.counts("다섯 명이서") == [5] and O.counts("다섯명이서") == [5] and O.counts("for 8 people") == [8]
    for s in ("3층 회의실", "2026-1014", "설명해줘", "인터넷 신청"):
        assert O.counts(s) == [], s
    assert O.dayparts("11월 22일 저녁으로") == ["eve"] and O.dayparts("The Night Train 예약") == []
    assert O.named_values("받는 곳은 Northside 지점으로 해줘") == ["Northside"]
    assert O.named_values("Northside 수령 예약") == ["Northside"]
    assert O.named_values("Westside에서 수령") == ["Westside"]
    for s in ("Westside에서 받을래", "웨스트사이드 수령", "The Night Train 예약한 거", "Ocean Tides 예약"):
        assert O.named_values(s) == [], s
    assert O.kind_of(["Room A (2 people)", "Room B (6 people)"]) == "count"
    assert O.kind_of(["11월 20일", "11월 21일"]) == "date" and O.kind_of(["Mon 17 Nov", "Tue 18 Nov"]) == "date"
    assert O.kind_of(["10:00", "14:00"]) == "clock" and O.kind_of(["오전", "오후", "저녁"]) == "daypart"
    assert O.kind_of(["Central", "Eastside"]) == "named" and O.kind_of(["우편", "방문 수령"]) == "other"


def test_closed_slots():
    r, s = sm(RIV), sm(SAE)
    cr = O.closed_slots(r.gv)
    kinds = sorted((sl.kind, sl.label, tuple(sl.options)) for sls in cr.values() for sl in sls)
    assert kinds == [("clock", "Time", ("10:00", "14:00", "18:00")), ("count", "room", ("Room A (2 people)", "Room B (6 people)")),
                     ("date", "Date", ("Mon 17 Nov", "Tue 18 Nov")), ("named", "Pickup branch", ("Central", "Eastside", "Westside"))], kinds
    cs = O.closed_slots(s.gv)
    assert sorted(sl.kind for sls in cs.values() for sl in sls) == ["date", "daypart"]   # 알림 체크박스는 뺌
    # 한 URL 다단계 폼: 날짜 화면(2단계)의 체인에 1단계 방 고르기가 들어 있다
    d_sid = slot_state(r, "Date")
    labels = [sl.label for sl in O.chain_slots(r, d_sid)]
    assert "room" in labels and "Date" in labels, labels
    assert all(r.gv.states[x].url_template == r.gv.states[d_sid].url_template for x in O.chain(r.gv, d_sid))
    assert O.closed_slots(store.load_site(ROOT / "maps" / "konkuk").gv) == {}    # 바닥글 '관련 사이트' select(7화면)는 공통 틀


def test_check_fires_and_not():
    r, s = sm(RIV), sm(SAE)
    pick = {"state_id": slot_state(r, "Pickup branch"), "action_id": None}
    room = {"state_id": slot_state(r, "room"), "action_id": None}
    date = {"state_id": slot_state(r, "Date"), "action_id": None}
    fac = {"state_id": slot_state(s, "이용 날짜"), "action_id": None}
    fire = [(r, pick, "Ocean Tides 예약하는데 받는 곳은 Northside 지점으로 해줘", "named"),
            (r, pick, "Northside 수령 예약", "named"),
            (r, date, "동아리 10명이 같이 쓸 스터디룸 예약해줘", "count"),
            (r, date, "11월 25일 10시에 방 잡아줘", "date"),
            (r, date, "11월 18일 7시에 방 잡아줘", "clock"),
            (s, fac, "새솔 체육관 대강당 11월 25일 오후로 예약해줘", "date"),
            (s, fac, "25일 체육관 예약", "date"),
            (s, fac, "11월 21일 새벽에 체육관", "daypart")]
    for m, g, q, kind in fire:
        info = O.check(m, q, g)
        assert info and info["kind"] == kind, (q, info)
        assert info["options"] and info["slot"] and info["value"]
        assert info["volatile"] == (kind in ("date", "clock")), info
        assert O.message(info) and O.message(info, "en")
    quiet = [(r, pick, "Mindful Mornings 책 Place hold 걸어줘. 찾아갈 지점은 Westside로."),
             (r, pick, "수채화 입문책 예약해줘, 웨스트사이드 수령"),          # 다른 글자 체계는 못 견줌 -> 안 건다
             (r, pick, "수채화 입문 도서를 예약하고 Westside 지점에서 수령하고자 합니다."),
             (r, pick, "Night Sky Atlas 예약해줘, 센트럴에서 받을게"),
             (r, pick, "Riverside 지점에서 받을래"),                          # 사이트 이름
             (r, pick, "책 예약"),                                            # 값 없음
             (r, date, "11월 18일 화요일 저녁 6시, 2명이 쓸 방"),
             (r, date, "5명 회의할 방 화요일 2시에 잡아줘, Jamie Cole 555-0177"),
             (r, date, "다섯 명이서 팀 과제 회의할 방이 필요해. 11월 18일 화요일 오후 2시로"),
             (r, date, "큰 스터디룸"),
             (s, fac, "시청 3층 소회의실 11월 22일 저녁으로 예약 신청해줘"),
             (s, fac, "체육관 소강당 20일 저녁에 잡아줘, 윤서진"),
             (s, fac, "접수번호 2026-1014 철회")]
    for m, g, q in quiet:
        assert O.check(m, q, g) is None, (q, O.check(m, q, g))
    # 독립 리뷰가 찾은 잘못 걸림(기간 'N일', 시각 범위의 끝, 약어) -> 안 건다
    for m, g, q in [(s, fac, "11월 20일에 체육관 3일 동안 빌리고 싶어요"), (s, fac, "1일 이용료 얼마"),
                    (s, fac, "11월 22일 저녁, 7일 전 취소 가능?"), (s, fac, "3박 4일 예약"), (s, fac, "매월 15일 예약"),
                    (s, fac, "5일간 예약"), (r, date, "17일 10시부터 12시까지 스터디룸"), (r, date, "Mon 17 Nov 14:00-16:00 room"),
                    (r, date, "Room B 6명 17일 18시~20시"), (r, pick, "PDF로 수령"), (r, pick, "Central 지점에서 수령, SMS로 수령 알림"),
                    (r, date, "27인치 모니터 있는 방"), (r, date, "1인칭 게임 2시즌 10시")]:
        assert O.check(m, q, g) is None, (q, O.check(m, q, g))
    assert O.check(r, "17일 11시부터 12시까지", date)["value"] == "11시"     # 시작 값은 그대로 대조, 글자 그대로 보임
    assert O.clocks("밤 12시") == [{0}]
    # 닫힌 칸 없는 화면은 절대 안 건다
    entry = {"state_id": r.entry, "action_id": None}
    assert O.check(r, "Northside 지점 10명 25일", entry) is None
    # LLM args: 칸 이름이 맞고 같은 글자 체계일 때만
    assert O.check(r, "노스사이드에서 받게 예약", pick, {"Pickup branch": "Northside"})["from_args"] is True
    assert O.check(r, "노스사이드에서 받게 예약", pick, {"Pickup branch": "노스사이드"}) is None
    assert O.check(r, "센트럴", pick, {"Pickup branch": "Central"}) is None
    assert O.check(r, "x", pick, {"Other slot": "Northside"}) is None
    # 값 모양이 있는 칸은 args 값도 같은 읽기 규칙으로(개발 split에서 LLM이 '11 월 22 일'로 띄어 써서 글자 비교가 잘못 걸렸음)
    assert O.check(s, "소회의실 예약", fac, {"이용 날짜": "11 월 22 일"}) is None
    assert O.check(s, "소회의실 예약", fac, {"이용_날짜": "11월 25일"})["from_args"] is True
    assert O.check(s, "소회의실 예약", fac, {"이용 시간": "저녁"}) is None
    assert O.check(s, "소회의실 예약", fac, {"이용 날짜": "다음 주"}) is None          # 읽히는 값이 없으면 안 건다
    assert O.check(r, "방", date, {"room": "Room B (6 people)"}) is None
    assert O.check(r, "방", date, {"room": "10명"})["from_args"] is True
    assert O.check(r, "x", pick, {"Pickup branch": "west side"}) is None            # 공백 무시


def test_defaults_unchanged():
    r = sm(RIV)
    items = [{"text": "책 예약 확정하기", "state_title": "Hold", "tag": "되돌릴 수 없는 버튼"}]
    m = graph_messages("q", items, "graph-v0fs")
    assert m[1]["content"].endswith("1. [되돌릴 수 없는 버튼] 책 예약 확정하기 (화면: Hold)")
    m2 = graph_messages("q", [{**items[0], "opts": "Pickup branch: Central/Eastside/Westside"}], "graph-v0fs-opt")
    assert m2[1]["content"].endswith("(화면: Hold; 고를 수 있는 값: Pickup branch: Central/Eastside/Westside)")
    assert "고를 수 있는 값" in m2[0]["content"] and "고를 수 있는 값" not in m[0]["content"]
    d = SearchConfig()
    assert not (d.opt_lines or d.opt_docs or d.opt_check or d.opt_args) and "opt_check" not in d.describe()
    for q in ("Westside 지점 예약", "스터디룸 예약", "운영 시간"):
        assert store._lexical(r, q) == store._lexical(r, q, False)
        a = store.search_goals(r, q, 5)
        b = store.search_goals(r, q, 5, SearchConfig())
        assert a == b
    # opt_docs: 선택지 문서가 그 화면을 올린다('Eastside'는 원래 문서에 없음)
    assert not any(k[0] == slot_state(r, "Pickup branch") for k in store._lexical(r, "Eastside"))
    assert any(k[0] == slot_state(r, "Pickup branch") for k in store._lexical(r, "Eastside", True))


def _pick_line(substr):
    def f(msgs):
        lines = msgs[1]["content"].splitlines()
        for ln in lines:
            if substr in ln and ln[:1].isdigit():
                return '{"pick": %s}' % ln.split(".")[0]
        return '{"pick": 0}'
    return f


def test_server_path():
    r = sm(RIV)
    q = "Ocean Tides 예약하는데 받는 곳은 Northside 지점으로 해줘"
    base = dict(graph_pick=True, graph_prompt="graph-v0fs")
    # 고른 줄 = 수령 지점 칸이 있는 화면 줄(가짜 LLM이 그 화면 제목을 가진 첫 줄을 고름)
    title = r.gv.states[slot_state(r, "Pickup branch")].title.split(" · ")[0][:20]
    for mode, empty in (("on", True), ("shadow", False)):
        llm, st = FakeLLM(_pick_line(title)), LLMStats()
        out = store.search_goals(r, q, 5, SearchConfig(**base, opt_check=mode), st, llm=llm)
        assert llm.calls == 1
        if st.opt_check is None:      # 고른 줄이 다른 화면이면(목록 순서) 이 시험은 근거 없음 -> 실패로 봄
            raise AssertionError(f"대조 안 걸림: {llm.seen[-1][0][1]['content'][-400:]}")
        assert st.opt_check["mode"] == mode and st.opt_check["kind"] == "named"
        assert (out == []) == empty
    # 같은 요청, 대조 끔 = 기준과 같은 후보
    llm0, llm1 = FakeLLM(_pick_line(title)), FakeLLM(_pick_line(title))
    a = store.search_goals(r, q, 5, SearchConfig(**base), LLMStats(), llm=llm0)
    b = store.search_goals(r, q, 5, SearchConfig(**base, opt_check="shadow"), LLMStats(), llm=llm1)
    assert a == b and llm0.seen[0][0] == llm1.seen[0][0]
    # 투영: 위험 버튼/화면 줄에만 '고를 수 있는 값', 일반 링크 줄에는 없음
    llm = FakeLLM(lambda m: '{"pick": 0}')
    store.search_goals(r, "책 예약 Westside 지점", 5, SearchConfig(**{**base, "graph_prompt": "graph-v0fs-opt"}, opt_lines=True), LLMStats(), llm=llm)
    lines = [ln for ln in llm.seen[0][0][1]["content"].splitlines() if "고를 수 있는 값" in ln]
    assert lines and all("[누르기]" not in ln for ln in lines), lines
    assert not any("Subscribe" in ln for ln in lines), lines          # 바닥글(contentinfo) 버튼에는 본문 폼 선택지를 안 붙임
    sub = next(a for a in r.gv.action_list if a.src_state == slot_state(r, "Pickup branch") and a.locator and a.locator.name == "Subscribe")
    assert O.check(r, "Northside 지점", {"state_id": None, "action_id": sub.action_id}) is None
    # args 판: 같은 호출 1회, max_tokens 80, args를 대조에 씀
    llm = FakeLLM(lambda m: _pick_line(title)(m)[:-1] + ', "args": {"Pickup branch": "Northside"}}')
    st = LLMStats()
    out = store.search_goals(r, "오션 타이즈 노스사이드에서 받게 예약", 5,
                             SearchConfig(**{**base, "graph_prompt": "graph-v0fs-args"}, opt_lines=True, opt_check="on", opt_args=True), st, llm=llm)
    assert llm.calls == 1 and llm.seen[0][1] == 80
    assert st.opt_args == {"Pickup branch": "Northside"} and out == [] and st.opt_check["from_args"], (st.opt_args, st.opt_check)
    # plan_for_query가 근거를 돌려줌
    llm = FakeLLM(_pick_line(title))
    store._LLMS.clear()
    cfg = SearchConfig(**base, opt_check="on")
    orig = store._llm_for
    store._llm_for = lambda c: llm
    try:
        cands, chosen, plan, lat = store.plan_for_query(r, q, r.entry, 5, cfg=cfg)
    finally:
        store._llm_for = orig
    assert cands == [] and plan is None and lat["opt_check"]["kind"] == "named"


def test_parse_args():
    assert parse_pick_args('{"pick": 3, "args": {"Pickup branch": "Northside"}}', 5) == (3, {"Pickup branch": "Northside"})
    assert parse_pick_args('{"pick": 2}', 5) == (2, {})
    assert parse_pick_args('{"pick": 2, "args": "x"}', 5) == (2, {})
    assert parse_pick_args('{"pick": 1, "args": {"a": 3, "b": " "}}', 5) == (1, {})
    try:
        parse_pick_args('{"pick": 9}', 5)
        raise AssertionError("범위 밖인데 통과")
    except ValueError:
        pass


def test_widget():
    w = (ROOT / "widget" / "axis-widget.js").read_text(encoding="utf-8")
    assert w.count("optMissing:") == 2 and "options_check" in w
    assert w == (ROOT / "extension" / "axis-widget.js").read_text(encoding="utf-8")


TESTS = [test_extractors, test_closed_slots, test_check_fires_and_not, test_defaults_unchanged, test_server_path, test_parse_args,
         test_widget]


def main() -> int:
    bad = 0
    for t in TESTS:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception:  # noqa: BLE001
            bad += 1
            print(f"FAIL {t.__name__}")
            traceback.print_exc()
    print(f"{len(TESTS) - bad}/{len(TESTS)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
