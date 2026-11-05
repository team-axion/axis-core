#!/usr/bin/env python3
"""LLM 라벨러(axis.label.llm) + 검색 설정(axis.serve.search/store) 테스트. 대부분 가짜 LLM/로컬 가짜 서버로 돈다.
진짜 학교 서버가 필요한 항목은 서버가 꺼져 있으면 SKIP(실패 아님).

    python -m tests.test_label_llm          (레포 루트에서, 몇 초. 서버가 켜져 있으면 LLM 1-2회, 캐시 있으면 0회)
"""
from __future__ import annotations

import http.server
import json
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.label import llm as L  # noqa: E402
from axis.label.write import write_label_set  # noqa: E402
from axis.llmclient import LLM, LLMError, Reply, available, parse_json  # noqa: E402
from axis.serve import store  # noqa: E402
from axis.serve.search import BM25, LEX, LLMStats, SearchConfig, parse_rerank, parse_rewrite, tokenize  # noqa: E402

MINI = M.resolve_active(ROOT / "maps" / "mini-admin")
SKIP = "SKIP"


class FakeLLM:
    """chat(messages) -> 정해 둔 응답들을 차례로. 부른 메시지를 기록."""
    model = "fake-llm"

    def __init__(self, replies, fail=False):
        self.replies, self.fail, self.seen = list(replies), fail, []

    def chat(self, messages, max_tokens=400, use_cache=True):
        self.seen.append(messages)
        if self.fail:
            raise LLMError("down")
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        text = r(messages) if callable(r) else r
        return Reply(text, 12.5, 100, 20, False)


def good_reply(messages) -> str:
    """사실 문자열의 핵심 행동 수에 맞춰 올바른 JSON을 만든다."""
    facts = messages[-1]["content"]
    n = sum(1 for ln in facts.splitlines() if ln.startswith("A") and ln[1:2].isdigit())
    acts = [{"id": f"A{i + 1}", "goals": [f"행동 {i + 1} 하기"], "hint": f"이 요소를 누르면 {i + 1}번 일이 돼요"}
            for i in range(n)]
    return json.dumps({"ko": ["화면 보기", "이 화면 열고 싶어", "화면 확인하기"], "en": ["Open screen"], "actions": acts},
                      ensure_ascii=False)


# ───────────── 파싱/검사 ─────────────
def test_parse_json():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('네, 결과입니다: {"ko": ["x"]} 끝') == {"ko": ["x"]}
    try:
        parse_json("JSON 없음")
        raise AssertionError("ValueError 기대")
    except ValueError:
        pass


def test_check_rules():
    gv = M.load_version(MINI)
    keys = L.assign_key_actions(gv)
    sid = next(s for s, ks in keys.items() if any(a.locator.name == "Confirm cancel" for a in ks))
    ks = keys[sid]
    i_cancel = next(i for i, a in enumerate(ks) if a.locator.name == "Confirm cancel")
    safe = [i for i, a in enumerate(ks) if a.risk.irreversible != "yes"]
    out = {"ko": ["[안내] 주문 상세 보기", "x", "a" * 81, "주문 상세 보기", "Order detail"], "en": ["Order detail", "주문"],
           "actions": [{"id": f"A{i_cancel + 1}", "goals": ["주문 취소하기"], "hint": "누르면 주문이 취소되고 되돌릴 수 없어요"},
                       {"id": "A99", "goals": ["없는 행동"]}]}
    if safe:
        out["actions"].append({"id": f"A{safe[0] + 1}", "goals": ["g"], "hint": "누르면 되돌릴 수 없어요"})
    p = L.check(json.dumps(out, ensure_ascii=False), ks, 5)
    assert p.ko == ["주문 상세 보기"], p.ko               # 태그 제거, 너무 짧음/김/한글 없음/중복 버림
    assert p.en == ["Order detail"], p.en
    assert p.actions[i_cancel]["hint"].startswith("누르면 주문이 취소"), p.actions
    assert any("A99" in d for d in p.dropped), p.dropped
    if safe:
        assert p.actions[safe[0]]["hint"] is None and any("되돌릴 수 없음" in d for d in p.dropped), p.dropped
    for bad in ('{"ko": ["English only"]}', '["a"]', "no json"):
        try:
            L.check(bad, ks, 5)
            raise AssertionError(f"ValueError 기대: {bad}")
        except (ValueError, json.JSONDecodeError):
            pass


def test_key_actions_and_facts():
    gv = M.load_version(MINI)
    keys = L.assign_key_actions(gv)
    sigs = [(a.locator.role, a.locator.name, a.kind) for ks in keys.values() for a in ks]
    assert len(sigs) == len(set(sigs)), "같은 (role, name, kind) 행동은 사이트 전체에서 한 번만"
    names = {a.locator.name for ks in keys.values() for a in ks}
    assert {"Confirm cancel", "Delete", "Save changes", "Log out", "Clear notes"} <= names, names
    s = gv.states[next(iter(keys))]
    f1, f2 = L.facts(gv, s, keys[s.state_id], L.Variant()), L.facts(gv, s, keys[s.state_id], L.Variant())
    assert f1 == f2 and "URL 패턴:" in f1 and "요소(" in f1
    assert "요소(" not in L.facts(gv, s, keys[s.state_id], L.VARIANTS["noelem"])
    assert "제목(headings)" in L.facts(gv, s, keys[s.state_id], L.VARIANTS["head"], ["Dashboard"])
    shas = {vn: L.prompt_sha(v) for vn, v in L.VARIANTS.items()}
    assert len(set(shas.values())) == len(shas) and shas["v0"] == L.prompt_sha(L.Variant()), shas


def test_labels_schema_valid():
    """가짜 LLM으로 전체 실행 -> 임시 사본 버전에 세트를 쓰고 스키마 검증 오류 0, 출처 메타, 수동 라벨 그대로."""
    tmp = Path(tempfile.mkdtemp()) / MINI.name
    shutil.copytree(MINI, tmp)
    try:
        before = (tmp / "labels" / "ls-manual-ko-v0.jsonl").read_bytes()
        gv = M.load_version(tmp)
        fake = FakeLLM([good_reply])
        labels, meta, st = L.run(gv, "ls-llm-test", fake)
        assert st["ok"] == st["states"] == len(gv.state_list) and st["replies"] == len(gv.state_list), st
        assert meta.producer == "llm" and meta.model == "fake-llm" and meta.prompt_id == "state-v0" and meta.prompt_sha
        assert meta.cost.llm_calls == len(gv.state_list) and meta.cost.tokens_in == 100 * len(gv.state_list)
        assert len(fake.seen) == len(gv.state_list)
        write_label_set(tmp, meta, labels)
        gv2 = M.load_version(tmp)
        errs = M.validate(gv2).errors
        assert not errs, errs[:3]
        mine = [l for l in gv2.labels if l.label_set == "ls-llm-test"]
        assert any(l.kind == "action_hint" for l in mine) and any(l.lang == "en" for l in mine)
        assert all(l.action_id is None or gv2.actions[l.action_id].src_state == l.state_id for l in mine)
        assert (tmp / "labels" / "ls-manual-ko-v0.jsonl").read_bytes() == before
        try:
            write_label_set(tmp, meta, labels)
            raise AssertionError("같은 세트 이름 두 번 쓰기는 거부돼야 함")
        except FileExistsError:
            pass
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)


def test_retry_and_failure():
    gv = M.load_version(MINI)
    keys = L.assign_key_actions(gv)
    s = gv.states[next(iter(keys))]
    fake = FakeLLM(["설명만 있고 JSON 없음", good_reply])
    r = L.label_state(fake, gv, s, keys[s.state_id], L.Variant())
    assert r.parsed and r.retries == 1 and r.replies == 2, r
    assert fake.seen[1][-1]["content"].startswith("형식 오류"), fake.seen[1][-1]
    r = L.label_state(FakeLLM(["no json"]), gv, s, keys[s.state_id], L.Variant(), max_retries=2)
    assert r.parsed is None and r.replies == 3 and r.error, r
    r = L.label_state(FakeLLM([good_reply], fail=True), gv, s, keys[s.state_id], L.Variant())
    assert r.parsed is None and r.replies == 0 and "down" in r.error, r


class _FakeOpenAI(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.hits.append(body)
        out = {"choices": [{"message": {"content": '{"pick": 2}'}}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data": []}')

    def log_message(self, *a):
        pass


def test_client_cache_and_body():
    """로컬 가짜 OpenAI 서버: 본문(temperature 0, thinking 끔), 디스크 캐시 hit이면 서버를 다시 안 부름."""
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAI)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cache = Path(tempfile.mkdtemp())
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        assert available(url)
        llm = LLM(url, "m", cache_dir=cache, retries=0)
        msgs = [{"role": "user", "content": "안녕"}]
        r1, r2 = llm.chat(msgs, 10), llm.chat(msgs, 10)
        assert len(_FakeOpenAI.hits) == 1 and not r1.cached and r2.cached and r2.text == r1.text
        assert r2.latency_ms == r1.latency_ms and r2.tokens_in == 7
        b = _FakeOpenAI.hits[0]
        assert b["temperature"] == 0 and b["chat_template_kwargs"] == {"enable_thinking": False} and b["model"] == "m"
        assert llm.calls == 1 and llm.hits == 1 and len(list(cache.rglob("*.json"))) == 1
        llm.chat(msgs, 11)                                   # max_tokens가 다르면 다른 키
        assert len(_FakeOpenAI.hits) == 2
        assert not available("http://127.0.0.1:9/v1", timeout=0.5)
    finally:
        srv.shutdown()
        shutil.rmtree(cache, ignore_errors=True)


class _BadOpenAI(_FakeOpenAI):
    """200인데 본문이 OpenAI 모양이 아님(프록시 오류 페이지 흉내)."""
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        data = b"<html>gateway error</html>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def test_client_bad_body_is_llmerror():
    """리뷰 지적: JSON 아닌 200 응답이 LLMError가 아닌 예외로 새면 /plan이 500이 됨."""
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _BadOpenAI)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        llm = LLM(f"http://127.0.0.1:{srv.server_address[1]}/v1", "m", retries=0)
        try:
            llm.chat([{"role": "user", "content": "x"}], 5)
            raise AssertionError("LLMError 기대")
        except LLMError:
            pass
        sm = store.load_site(ROOT / "maps" / "mini-admin")
        st = LLMStats()
        out = store.search_goals(sm, "주문 취소하고 싶어", 5, SearchConfig(rerank=True), st, llm)
        assert out and out[0]["text"] == "주문 취소하기" and st.errors, (out[:1], st)
    finally:
        srv.shutdown()


def test_key_action_cap_does_not_hide():
    """리뷰 지적: 상태당 상한(MAX_KEY) 밖으로 밀린 행동은 다음 상태에서 라벨을 받을 수 있어야 함."""
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "govuk-demo"))
    keys = L.assign_key_actions(gv)
    assert all(len(k) <= L.MAX_KEY for k in keys.values())
    labeled = {(a.locator.role, a.locator.name, a.kind) for ks in keys.values() for a in ks}
    for s in gv.state_list:          # 상한에 안 걸린 상태의 핵심 행동은 어딘가에서 전부 라벨 대상
        cand = [a for a in gv.action_list if a.src_state == s.state_id and L.key_kind(a)]
        if len(keys[s.state_id]) < L.MAX_KEY:
            assert all((a.locator.role, a.locator.name, a.kind) in labeled for a in cand), s.state_id


# ───────────── 검색 설정 ─────────────
def test_search_default_unchanged_and_lex():
    docs = ["주문 취소하기", "주문 목록 보기", "상품 검색하기", "Confirm cancel"]
    a, b = BM25(docs), BM25(docs, lex=LEX["base"])
    for q in ("주문 취소하고 싶어", "검색", "cancel"):
        assert list(a.scores(q)) == list(b.scores(q))
    assert tokenize("주문 취소하고 싶어") == ["w:주문", "b:주문", "w:취소하고", "b:취소", "b:소하"]   # 기본 = 예전 그대로
    assert "w:취소" in tokenize("취소하고", LEX["strip"]) and "w:나이" in tokenize("나이", LEX["strip"])
    assert any(t.startswith("t:") for t in tokenize("대시보드", LEX["tri"]))


def test_search_llm_paths():
    sm = store.load_site(ROOT / "maps" / "mini-admin")
    st = LLMStats()
    base = store.search_goals(sm, "주문 취소하고 싶어", 5, None, st)
    assert st.calls == 0 and base and base[0]["text"] == "주문 취소하기"
    # rerank: 가짜 LLM이 2번을 고르면 2번이 1위
    st = LLMStats()
    rr = store.search_goals(sm, "주문 취소하고 싶어", 5, SearchConfig(rerank=True), st, FakeLLM(['{"pick": 2}']))
    assert st.calls == 1 and rr[0]["goal"] == base[1]["goal"] and rr[0].get("reranked"), (rr[:2], base[:2])
    # rerank_reject: 0이면 후보 비움, 그냥 rerank면 순서 그대로
    st = LLMStats()
    assert store.search_goals(sm, "주문 취소하고 싶어", 5, SearchConfig(rerank=True, rerank_reject=True), st,
                              FakeLLM(['{"pick": 0}'])) == []
    same = store.search_goals(sm, "주문 취소하고 싶어", 5, SearchConfig(rerank=True), LLMStats(), FakeLLM(['{"pick": 0}']))
    assert [c["goal"] for c in same] == [c["goal"] for c in base]
    # rewrite: 바꾼 말로도 찾음(원문은 못 찾는 영어 요청)
    st = LLMStats()
    rw = store.search_goals(sm, "zzz qqq", 5, SearchConfig(rewrite="max"), st,
                            FakeLLM(['{"ko": ["주문 취소하기"], "en": ["cancel order"]}']))
    assert st.calls == 1 and rw and rw[0]["text"] == "주문 취소하기", rw[:1]
    # LLM이 죽으면 어휘 검색 결과로 물러남 + 오류 기록
    st = LLMStats()
    down = store.search_goals(sm, "주문 취소하고 싶어", 5, SearchConfig(rewrite="max", rerank=True), st,
                              FakeLLM(["x"], fail=True))
    assert [c["goal"] for c in down] == [c["goal"] for c in base] and st.calls == 2 and len(st.errors) == 2
    # 파서
    assert parse_rewrite('{"ko": ["a b", "a b"], "en": ["x"]}') == ["a b", "x"]
    assert parse_rerank('{"pick": 3}', 5) == 3
    try:
        parse_rewrite('{"ko": "주문 취소하기"}')                # 문자열이면 글자 하나씩 질의가 되면 안 됨
        raise AssertionError("ValueError 기대")
    except ValueError:
        pass
    for bad in ('{"pick": 9}', '{"x": 1}', '{"pick": Infinity}', '{"pick": null}'):
        try:
            parse_rerank(bad, 5)
            raise AssertionError(bad)
        except (ValueError, KeyError):
            pass


def test_plan_reports_llm_calls():
    sm = store.load_site(ROOT / "maps" / "mini-admin")
    cands, chosen, plan, lat = store.plan_for_query(sm, "주문 취소하고 싶어", sm.entry, 5)
    assert lat["llm_calls"] == 0 and lat["llm_ms"] == 0 and plan is not None and chosen == 0


def test_label_set_filter():
    sm_all = store.load_site(ROOT / "maps" / "mini-admin")
    sm_h = store.load_site(ROOT / "maps" / "mini-admin", label_sets=["ls-heuristic-v0"])
    assert all(d.label is None or d.label.label_set == "ls-heuristic-v0" for d in sm_h.docs)
    assert len(sm_h.docs) < len(sm_all.docs)


def test_eval_cache_reproducible():
    """docs/labeler.md 숫자를 잰 지도 + 커밋된 캐시로 v0 라벨이 서버 없이 전부 나와야 한다(리뷰 1: ACTIVE가 rev3로 바뀌어
    캐시가 안 맞던 문제). 죽은 주소로 부르므로 캐시가 하나라도 빠지면 실패한다."""
    from eval.label import common as C
    llm = LLM(url="http://127.0.0.1:9/v1", cache_dir=ROOT / "eval" / "label" / "llm_cache", retries=0, timeout=2)
    for site in C.SITES:
        _, _, st = L.run(C.load_gv(site), "ls-llm-v0", llm, L.VARIANTS["v0"])
        assert st["ok"] == st["states"] == st["cache_hits"] and not st["failed"], (site, st["failed"][:2])


# ───────────── 진짜 학교 서버 (꺼져 있으면 SKIP) ─────────────
def test_real_server_one_state():
    if not available():
        return SKIP
    gv = M.load_version(MINI)
    keys = L.assign_key_actions(gv)
    sid = next(s for s, ks in keys.items() if any(a.locator.name == "Confirm cancel" for a in ks))
    llm = LLM(cache_dir=ROOT / "eval" / "label" / "llm_cache")       # 평가와 같은 캐시(있으면 0회)
    r = L.label_state(llm, gv, gv.states[sid], keys[sid], L.Variant())
    assert r.parsed and len(r.parsed.ko) >= 1, r
    print(f"      real: ko={r.parsed.ko} cached={r.cached} latency={r.latency_ms} ms")


def main() -> int:
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    failed = skipped = 0
    for name, fn in tests:
        try:
            res = fn()
            skipped += res == SKIP
            print(f"{'SKIP' if res == SKIP else 'ok  '}  {name}" + ("  (LLM 서버 꺼짐: curl -s localhost:18001/v1/models)"
                                                                     if res == SKIP else ""))
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"{len(tests) - failed - skipped}/{len(tests)} ok, {skipped} skip, {failed} fail")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
