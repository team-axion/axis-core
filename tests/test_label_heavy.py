"""무거운 라벨러(labeler-v1) 테스트. LLM 서버 없이 가짜 LLM으로 코드 경로를 확인하고, 서버가 켜져 있으면 1개 상태만 실제로.

    python -m tests.test_label_heavy
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import tempfile
from pathlib import Path

from axis.build._paths import ROOT, models as M
from axis.label import facts as F
from axis.label import heavy as H
from axis.llmclient import Reply, available
from axis.serve import store

MINI = ROOT / "maps" / "mini-admin" / "mini-admin-20261029-d00a70"


class FakeLLM:
    """상태 프롬프트에는 화면 제목으로 만든 요청, 행동 프롬프트에는 행동 이름 요청, 다시 만들기에는 '<제목> 화면 열기'."""
    model = "fake"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, max_tokens=400):
        self.calls += 1
        sysm, user = messages[0]["content"], messages[-1]["content"]
        title = user.splitlines()[0].replace("화면: ", "")
        if "핵심 행동(버튼" in sysm:
            ids = [ln.split()[0] for ln in user.splitlines() if ln[:1] == "A" and ln.split()[0][1:].isdigit()]
            body = {"actions": [{"id": i, "goals": [f"{title} {i} 하기", f"{i} 해줘"], "hint": "버튼을 누르세요"} for i in ids]}
        elif "헷갈려서" in sysm:
            body = {"requests": [f"{title} 화면 열기"]}
        else:
            body = {"summary": [f"{title} 화면입니다"], "requests": [f"{title} 보여줘", f"{title} 보고 싶습니다", "주문 2021 보기",
                                                                  f"{title} 보여줘요", "아무거나"],
                    "en": [f"open {title}"], "negatives": ["비밀번호 재설정"]}
        return Reply(json.dumps(body, ensure_ascii=False), 1.0, 10, 10, False)


def test_extract_scrubs():
    html = ("<html><head><title>T</title></head><body><header><nav>Menu text that is long enough</nav></header>"
            "<nav aria-label='breadcrumb'><a>Home</a><a>Tax</a></nav><main><h1>Pay tax 2026</h1>"
            "<p>Call 010-1234-5678 or mail a@b.com before 12/31/2026 to pay your tax online.</p>"
            "<p>이름: 홍길동 주소: 서울</p><div hidden><p>secret hidden paragraph text here</p></div>"
            "<label>Email address</label><input placeholder='Search here'></main><footer><p>Footer text long enough here</p></footer></body></html>")
    d = F.extract(html)
    assert d["headings"] == ["Pay tax"], d
    assert d["breadcrumb"] == ["Home", "Tax"], d
    assert all("010" not in p and "@" not in p and "2026" not in p for p in d["paras"]), d
    assert not any("홍길동" in p for p in d["paras"]), d
    assert not any("hidden" in p or "Footer" in p or "Menu" in p for p in d["paras"]), d
    assert "Email address" in d["form_labels"] and "Search here" in d["form_labels"], d
    print("PASS test_extract_scrubs")


def test_facts_roundtrip_and_validate():
    gv = M.load_version(MINI)
    assert "fs-html-v1" in gv.facts_sets and len(gv.facts["fs-html-v1"]) == len(gv.state_list)
    assert not [e for e in M.validate(gv).errors if "FACTS" in e]
    print("PASS test_facts_roundtrip_and_validate")


def test_heavy_fake_llm():
    gv = M.load_version(MINI)
    llm = FakeLLM()
    labels, meta, st = H.run(gv, "ls-heavy-test", llm)
    assert st["ok"] == len(gv.state_list), st["failed"]
    assert not any("2021" in lb.text for lb in labels), "인스턴스 번호가 라벨에 남음"
    views = {lb.view for lb in labels if lb.kind == "capability"}
    assert {"summary", "request", "en", "action"} <= views, views
    assert any(lb.kind == "negative" for lb in labels)
    # 같은 상태 안 거의 같은 문장('보여줘'/'보여줘요')은 하나만
    for sid in gv.states:
        reqs = [lb.text for lb in labels if lb.state_id == sid and lb.view == "request"]
        assert len(reqs) <= H.CAP["request"]
        assert not ({t for t in reqs if t.endswith("보여줘")} and {t for t in reqs if t.endswith("보여줘요")}), reqs
    # 검증 뒤 남은 요청은 전부 자기 목표 3위 안
    ranks = H.self_ranks(gv, labels, meta)
    assert all(r is not None for r in ranks.values()), [lid for lid, r in ranks.items() if r is None][:5]
    assert len(st["round0_labels"]) >= len(labels)
    # 부정 라벨은 검색 문서가 아님
    gv2 = dataclasses.replace(gv, labels=labels, label_sets={meta.label_set: meta})
    docs, _, _ = store.build_docs(gv2)
    assert not any(d.label is not None and d.label.kind == "negative" for d in docs)
    # 쓰기 + 스키마 검증(임시 사본)
    tmp = Path(tempfile.mkdtemp())
    try:
        dst = tmp / MINI.name
        shutil.copytree(MINI, dst)
        from axis.label.write import write_label_set
        write_label_set(dst, meta, labels)
        gv3 = M.load_version(dst)
        assert not M.validate(gv3).errors
        assert sum(lb.label_set == "ls-heavy-test" for lb in gv3.labels) == len(labels)
    finally:
        shutil.rmtree(tmp)
    print(f"PASS test_heavy_fake_llm (labels {len(labels)}, calls {llm.calls}, rounds {st['rounds']})")


def test_heavy_live_one_state():
    if not available():
        print("SKIP test_heavy_live_one_state (LLM 서버 꺼짐)")
        return
    from axis.llmclient import LLM
    gv = M.load_version(MINI)
    s0 = gv.state_list[0].state_id     # 상태 1개짜리 사본: 그 상태에서 나가 다른 상태로 가는 행동은 뺌(BFS가 없는 상태를 찾지 않게)
    one = dataclasses.replace(gv, state_list=[gv.state_list[0]], action_list=[a for a in gv.action_list if a.src_state == s0
                                                                             and a.dst_state in (None, s0)])
    labels, meta, st = H.run(one, "ls-heavy-live", LLM(cache_dir=ROOT / ".cache" / "llm", timeout=120), verify=False)
    assert st["ok"] == 1 and any(lb.view == "request" for lb in labels), st
    print(f"PASS test_heavy_live_one_state (labels {len(labels)})")


def test_search_options():
    """labeler-v1 검색 옵션: 기본값은 예전 그대로, 다필드/negative 거절/rerank-v1 문구가 동작."""
    from axis.serve.search import SearchConfig, rerank_messages
    assert SearchConfig().describe() == {"lex": "base", "rewrite": None, "rerank": False, "rerank_reject": False, "llm": False}
    gv = M.load_version(MINI)
    lab = [lb for lb in gv.labels if lb.label_set == "ls-manual-ko-v0"]
    sid = next(s.state_id for s in gv.state_list if s.url_template == "/settings")
    meta = M.LabelSetMeta(label_set="ls-t", producer="llm", created_at=M.utcnow())
    extra = [H._lb("ls-t", sid, "이메일 주소 바꾸기", "request"), H._lb("ls-t", sid, "비밀번호 재설정", None, kind="negative")]
    gv2 = dataclasses.replace(gv, labels=lab + extra, label_sets={**{"ls-manual-ko-v0": gv.label_sets["ls-manual-ko-v0"]}, "ls-t": meta})
    sm = store.site_from_gv("mini-admin", gv2)
    assert sm.negs == {sid: ["비밀번호 재설정"]}
    base = store.search_goals(sm, "이메일 주소 바꾸기")
    mf = store.search_goals(sm, "이메일 주소 바꾸기", cfg=SearchConfig(fields="mf-sum"))
    assert base and mf and mf[0]["goal"]["state_id"] == sid
    assert store.search_goals(sm, "비밀번호 재설정")            # 어휘로는 Settings 쪽 후보가 나옴('설정' bigram)
    got = store.search_goals(sm, "비밀번호 재설정", cfg=SearchConfig(neg_reject=True))
    assert all(store._cand_state(sm, c) != sid for c in got), got   # negative가 더 맞으면 그 화면 후보를 뺌
    msgs = rerank_messages("q", [{"text": "t", "state_title": "S", "matched": "m"}], "rerank-v1", [["비밀번호 재설정"]])
    assert "이 화면에 없는 것: 비밀번호 재설정" in msgs[1]["content"] and "이 화면에 없는 것" in msgs[0]["content"]
    print("PASS test_search_options")


if __name__ == "__main__":
    test_extract_scrubs()
    test_facts_roundtrip_and_validate()
    test_heavy_fake_llm()
    test_search_options()
    test_heavy_live_one_state()
