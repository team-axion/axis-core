#!/usr/bin/env python3
"""(design-v2 2단계) live 항목 묶기 + 확인 대상 지문 시험. LLM 0(LLM 묶기는 가짜 응답으로만), 저장소 지도·픽스처만.

    PYTHONPATH=. python -m tests.test_live_binding          # 단위 + 서버 API (약 5초)
    PYTHONPATH=. python -m tests.test_live_binding --e2e    # + 실제 위젯 Playwright(데모 픽스처 4곳, 스크린샷 docs/design-v2-step2/)

단위: 대상 구절 추출, 묶기 unique/tie/none/weak/cross/noinst/skip, 지문 대조(이름 다름 = 멈춤, 직접 고름 = 통과, 대상 없는 요청 = 통과).
서버: 기본(bind 끔)은 /session/bind 404·view에 live 없음, 켜면 확인 단계는 지문 대조를 통과해야 /session/confirm을 받음,
     다른 대상 지문이면 거절, 직접 고른 항목은 통과, 확인 뒤 지문이 바뀌면 확인이 지워짐, 항목 묶기 상태 응답, LLM 묶기는 확인 단계까지 거침.
e2e(tests/test_live_binding_e2e.py에서): 확인 창이 live 대상을 보임, 다른 대상이면 멈춤, 대상 없는 요청이면 후보를 보이고 묻기.
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.serve import bind as B  # noqa: E402
from axis.serve import live as L  # noqa: E402

G = ["Confirm hold", "Place hold", "Register", "Cancel hold", "Yes, cancel hold", "취소 확정", "신청서 제출"]
A = ["Central", "Eastside", "Westside"]
RESULTS: dict = {}


def rows(*names):
    return [{"i": k, "name": n, "row": ""} for k, n in enumerate(names)]


# ───────────── 단위 ─────────────
def test_want():
    w = B.want("Night Sky Atlas 예약해줘, Central에서 받을게", G, A)
    assert w["kind"] == "named" and w["runs"] == [["night", "sky", "atlas"]], w
    w = B.want("접수번호 2026-1022 등본 신청 취소해줘", G, A)
    assert w["nums"] == ["2026-1022"] and w["kind"] == "named", w
    w = B.want("바다를 주제로 한 시집 예약 걸어줘. Eastside에서 받을게", G, A)
    assert w["kind"] == "described" and "Eastside".lower() not in w["text"].lower() and "시집" in w["ko"], w
    assert B.want("예약 취소", G, A)["kind"] == "none"
    assert B.want("탈퇴", G, A)["kind"] == "none"
    w = B.want("Mindful Mornigs 책 Place hlod 걸어줘", G, A)        # 기능 낱말 오타('hlod')는 대상에서 뺌
    assert w["runs"] == [["mindful", "mornigs"]], w
    w = B.want("전입 신고 넣어줘, 한지우 010-7788-1122", G, A)       # 전화번호는 뺌
    assert not w["nums"] and "전입" in w["ko"], w


def test_bind_rows():
    w = B.want("The Silver Key 예약 취소해줘", G, A)
    r = B.bind_rows(w, rows("The Night Train", "The Silver Key"))
    assert r["status"] == "unique" and r["choice"] == 1, r
    r = B.bind_rows(B.want("Night Trian 취소", G, A), rows("The Night Train", "The Silver Key"))   # 오타
    assert r["status"] == "unique" and r["choice"] == 0, r
    r = B.bind_rows(B.want("Python 책 연장", G, A), rows("Learning Python", "Python for Kids", "Bread at Home"))
    assert r["status"] == "tie" and set(r["top"]) == {0, 1}, r                  # 비슷한 둘: 처음 것을 고르지 않음
    r = B.bind_rows(B.want("Night Sky Atlas 예약", G, A), rows("The Quiet River", "Stars Above Us", "The Lost Garden"))
    assert r["status"] == "none" and r["choice"] is None, r                      # 글자로 확인 가능한 대상이 없음
    r = B.bind_rows(B.want("시집 예약", G, A), rows("The Quiet River", "Stars Above Us"))
    assert r["status"] == "cross", r                                             # 한글 설명 ↔ 라틴 줄: 단정 안 함
    r = B.bind_rows(B.want("이사 왔는데 신고 넣어줘", G, A), rows("등본 발급 신청", "대형 폐기물 배출"))
    assert r["status"] == "weak", r                                              # 바꿔 말한 것일 수 있음: '없음' 단정 안 함
    r = B.bind_rows(B.want("예약 취소", G, A), rows("The Night Train", "The Silver Key"))
    assert r["status"] == "noinst" and r["choice"] is None, r                    # 대상 없는 요청: 묻기
    r = B.bind_rows(B.want("2026-1007 취소", G, A), rows("2026-1001", "2026-1007", "2026-1017"))
    assert r["status"] == "unique" and r["choice"] == 1, r                       # 숫자는 다 맞아야
    assert L.pager_rows(rows("1", "2", "3", "Next"))                              # 쪽 넘김 목록은 묶지 않음
    assert not L.pager_rows(rows("Garden Talk", "2"))


def test_fp_check():
    w = B.want("The Silver Key 예약 취소해줘", G, A)
    assert not B.fp_check(w, "Hold: The Night Train")["ok"]                     # 이름 다름 = 멈춤
    assert B.fp_check(w, "Hold: The Silver Key")["ok"]
    # 사용자가 직접 고른 항목은 통과(명시적 선택), 단 지문이 고른 것과 같아야
    assert B.fp_check(w, "The Night Train", {"text": "The Night Train", "how": "user"})["ok"]
    assert not B.fp_check(w, "The Quiet River", {"text": "The Night Train", "how": "user"})["ok"]
    # LLM이 묶었어도 named 요청이면 글자가 맞아야(LLM 오답 막기)
    assert not B.fp_check(w, "The Night Train", {"text": "The Night Train", "how": "llm"})["ok"]
    d = B.want("시집 예약", G, A)
    assert not B.fp_check(d, "The Quiet River")["ok"]                            # 한글 설명은 묶인 줄 없이는 확인 못 함
    assert B.fp_check(d, "Poems of the Sea", {"text": "Poems of the Sea", "how": "llm"})["ok"]
    assert B.fp_check(B.want("탈퇴하고 싶어", G, A), "Close your library account")["ok"]   # 대상 없는 요청
    assert not B.fp_check(w, "")["ok"]


# ───────────── 서버 API ─────────────
def _app(search):
    from fastapi.testclient import TestClient
    from axis.serve.app import create_app
    tmp = Path(tempfile.mkdtemp(prefix="axis-live-"))
    (tmp / "maps").mkdir()
    (tmp / "maps" / "riverside-lib").symlink_to(ROOT / "eval/maps/riverside-lib")
    app = create_app(tmp / "maps", tmp / "axis.db", search=search, reload_s=0)
    return app, TestClient(app)


CONFIRM_HOLD_Q = "Night Sky Atlas 책 예약 확정하기"


def _session_at_confirm(app, c, query=CONFIRM_HOLD_Q):
    r = c.post("/session", json={"site": "riverside-lib", "query": query}).json()
    tok = r["token"]
    k = next(i for i, x in enumerate(r["candidates"]) if x["goal"]["action_id"] and x["reachable"]
             and app.state.sites["riverside-lib"].gv.actions[x["goal"]["action_id"]].locator.name == "Confirm hold")
    if r["chosen"] != k:
        c.post("/session/choose", json={"token": tok, "i": k})
    g = app.state.sessions.get(tok)
    last = len(g.plan["steps"]) - 1
    g.phase, g.pos = "guide", last           # 확인 단계로 바로(화면 이동은 e2e에서)
    return tok, g


def test_server_off_default():
    from axis.serve.search import SearchConfig
    app, c = _app(SearchConfig())
    tok, g = _session_at_confirm(app, c)
    v = c.post("/session/state", json={"token": tok}).json()
    assert "live" not in v and v["phase"] == "confirm", v.keys()
    st = g.step()
    assert "target_check" not in st and "bind" not in st                      # 끔: 경로 단계 모양 그대로
    assert c.post("/session/bind", json={"token": tok, "pos": g.pos, "action_id": st["action_id"]}).status_code == 404
    assert c.post("/session/confirm", json={"token": tok, "nonce": v["nonce"]}).status_code == 200   # 예전처럼 확인만


def test_server_target_gate():
    from axis.serve.search import SearchConfig
    app, c = _app(SearchConfig(bind="on"))
    tok, g = _session_at_confirm(app, c)
    st = g.step()
    assert st.get("target_check"), st
    v = c.post("/session/state", json={"token": tok}).json()
    assert v["phase"] == "confirm" and v["live"]["want"] == "night sky atlas" and v["live"]["target"] is None, v["live"]
    # 대상 대조 전에는 nonce가 있어도 확인을 안 받음
    assert c.post("/session/confirm", json={"token": tok, "nonce": v["nonce"]}).status_code == 409
    body = {"token": tok, "pos": g.pos, "action_id": st["action_id"], "kind": "target"}
    r = c.post("/session/bind", json={**body, "fp": "The Quiet River"}).json()
    assert r["ok"] is False and r["reason"] == "named_mismatch", r              # 다른 대상 = 멈춤
    assert c.post("/session/confirm", json={"token": tok, "nonce": v["nonce"]}).status_code == 409
    r = c.post("/session/bind", json={**body, "fp": "Night Sky Atlas"}).json()
    assert r["ok"] is True and r["how"] == "lexical", r
    v = c.post("/session/state", json={"token": tok}).json()
    assert v["live"]["target"] == "Night Sky Atlas"
    v2 = c.post("/session/confirm", json={"token": tok, "nonce": v["nonce"]})
    assert v2.status_code == 200 and v2.json()["phase"] == "guide" and v2.json()["step"]["locator"], v2.text
    # 확인 뒤 같은 화면 템플릿의 다른 항목으로 옮김(지문 바뀜) -> 확인이 지워짐(G3)
    sm = app.state.sites["riverside-lib"]
    s = sm.gv.states[st["src"]]
    snap = {"url": sm.gv.manifest.base_url + (s.sample_urls or [s.url_template])[0], "ui": s.ui.model_dump(),
            "signature": s.signature.model_dump(exclude_none=True)}
    r = c.post("/session/check", json={"token": tok, "snapshot": snap, "fp": "The Quiet River"}).json()
    assert r["decision"] == "stay" and r["phase"] == "confirm" and r["live"]["target"] is None, (r["decision"], r["phase"], r.get("live"))


def test_server_user_pick_and_item_bind():
    from axis.serve.search import SearchConfig
    app, c = _app(SearchConfig(bind="on"))
    tok, g = _session_at_confirm(app, c)
    st = g.step()
    # 사용자가 직접 고른 대상(확인 단계의 '이 항목이 맞아요' = /session/pick)은 요청 글자와 달라도 통과
    assert c.post("/session/pick", json={"token": tok, "pos": g.pos, "action_id": st["action_id"], "name": "The Quiet River"}).status_code == 200
    r = c.post("/session/bind", json={"token": tok, "pos": g.pos, "action_id": st["action_id"], "kind": "target",
                                      "fp": "The Quiet River"}).json()
    assert r["ok"] and r["how"] == "user", r
    # 항목 단계 묶기: 이름 있는 줄이면 unique, 없으면 none(walk 끔이라 그대로), 대상 없으면 noinst
    for q, names, want_status in ((CONFIRM_HOLD_Q, ["The Quiet River", "Night Sky Atlas", "Stars Above Us"], "unique"),
                                  (CONFIRM_HOLD_Q, ["The Quiet River", "Stars Above Us"], "none"),
                                  ("책 예약 확정하기", ["The Quiet River", "Stars Above Us"], "noinst")):
        tok2, g2 = _session_at_confirm(app, c, q)
        st2 = g2.step()
        r = c.post("/session/bind", json={"token": tok2, "pos": g2.pos, "action_id": st2["action_id"], "kind": "item",
                                          "rows": rows(*names)}).json()
        assert r["status"] == want_status and r["llm_calls"] == 0, (q, names, r)
        if want_status == "unique":
            assert g2.live["bound"][g2.live_key(st2["idx"])] == {"text": "Night Sky Atlas", "how": "lexical"}
    # 지금 단계가 아니면 409
    assert c.post("/session/bind", json={"token": tok2, "pos": 0, "action_id": "a_x", "kind": "item"}).status_code == 409


def test_server_llm_bind_verified(monkeypatch=None):
    """LLM 묶기(가짜 응답): 번호 + 확인 '예'면 묶음, 확인 '아니오'면 없음. 묶인 줄은 확인 단계 지문과 같아야 통과."""
    from axis.serve import store
    from axis.serve.search import SearchConfig

    class Rep:
        def __init__(self, t): self.text, self.latency_ms, self.tokens_in, self.tokens_out, self.cached = t, 5.0, 10, 2, False

    class Fake:
        def __init__(self, answers): self.answers = list(answers)
        def chat(self, msgs, max_tokens=0): return Rep(self.answers.pop(0))
    old = store._llm_for
    try:
        app, c = _app(SearchConfig(bind="on", bind_llm=True))
        for answers, status in ((["2", "번역: 바다의 시\n답: 예"], "unique"), (["2", "번역: 잃어버린 정원\n답: 아니오"], "none"),
                                (["0"], "none")):
            store._llm_for = lambda cfg, a=answers: Fake(a)
            tok, g = _session_at_confirm(app, c, "바다 시집 책 예약 확정하기")
            st = g.step()
            r = c.post("/session/bind", json={"token": tok, "pos": g.pos, "action_id": st["action_id"], "kind": "item",
                                              "rows": rows("The Quiet River", "Poems of the Sea")}).json()
            assert r["status"] == status and r["llm_calls"] == len(answers), (answers, r)
            if status == "unique":
                assert r["how"] == "llm" and r["choice"] == 1
                ok = c.post("/session/bind", json={"token": tok, "pos": g.pos, "action_id": st["action_id"], "kind": "target",
                                                   "fp": "Poems of the Sea"}).json()
                bad = c.post("/session/bind", json={"token": tok, "pos": g.pos, "action_id": st["action_id"], "kind": "target",
                                                    "fp": "The Quiet River"}).json()
                assert ok["ok"] and not bad["ok"], (ok, bad)
    finally:
        store._llm_for = old


def main() -> int:
    tests = [test_want, test_bind_rows, test_fp_check, test_server_off_default, test_server_target_gate,
             test_server_user_pick_and_item_bind, test_server_llm_bind_verified]
    fails = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}")
            traceback.print_exc()
    if "--e2e" in sys.argv:
        from tests import test_live_binding_e2e
        fails += test_live_binding_e2e.main()
    print(f"{len(tests) - fails if '--e2e' not in sys.argv else 'see above'} ok, {fails} fail")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
