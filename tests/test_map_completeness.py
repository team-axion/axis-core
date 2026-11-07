"""지도 완전성 도구(docs/map-completeness.md) 테스트. 브라우저 0, 실사이트 0, LLM 0 (몇 초).

    python -m tests.test_map_completeness

1-3 카드(지도만): 사유 합 = 모르는 수, 깊이 상한/예산 나눔, 단어 칸 '*', 게이트 제안은 enforced=false
4-6 픽스처 정답: 비가역 행동을 지우면 commit 발견 ↓, 목표 상태를 지우면 목표 커버리지 ↓ + 빠진 원인, 위험 건너뜀 원인
7   파이프라인 연결: completeness.json만 남고, 실패해도 예외 안 냄
7b  파이프라인 실행 기록: extra_files(경로·sha256·게이트 입력 아님) + 요약이 보고서 json/md와 runs.jsonl에 남음 (map-completeness §9)
8-9 실사이트 추정: Chapman/Wilson 숫자, 표본 맞춤(정확/템플릿/넓은 템플릿), 같은 지도 안정성 1.0, 과제 목표 분류
10  받기 예의 장치(로컬 서버): 상한, robots 와일드카드, 다른 호스트 리다이렉트 안 따라감, 429 정지 후 다시 안 엶, 요청 간격
11  포화 곡선(가짜 크롤)
"""
from __future__ import annotations

import copy
import http.server
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.pipeline import completeness as PC  # noqa: E402
from eval import completeness_gold as CG  # noqa: E402
from eval import completeness_realsite as CR  # noqa: E402

MINI = M.resolve_active(ROOT / "maps" / "mini-admin")


def gv_copy(gv, states=None, actions=None):
    s = states if states is not None else list(gv.state_list)
    a = actions if actions is not None else list(gv.action_list)
    return M.GraphVersion(gv.dir, gv.manifest, s, a, gv.label_sets, gv.labels, gv.embeddings, gv.validations)


def test_card_counts():
    gv = M.load_version(MINI)
    c = PC.card(gv)
    fr = c["frontier"]
    assert c["format"] == PC.CARD_FORMAT and c["gate_proposal"]["enforced"] is False
    assert fr["unknown"] == sum(fr["by_reason"].values()) == sum(fr["by_group"].values())
    assert fr["unknown"] == sum(v["unknown"] for v in fr["by_depth"].values())
    assert fr["transitions"] == sum(v["transitions"] for v in fr["by_depth"].values())
    assert sum(c["interaction"]["states_by_kind"].values()) == len(gv.state_list)
    assert 0 <= c["reach"]["reachable_share"] <= 1
    print(f"  card: transitions {fr['transitions']}, unknown {fr['unknown']} {fr['by_reason']}")


def test_refined_reason():
    gv = M.load_version(MINI)
    a = next(x for x in gv.action_list if x.dst_state is not None).model_copy(
        update={"dst_state": None, "dst_unknown_reason": "not_executed_budget", "note": None})
    assert PC.refined_reason(a, 2, 2) == "depth_limit"
    assert PC.refined_reason(a.model_copy(update={"note": None}), 0, 2) == "budget"
    assert PC.refined_reason(a.model_copy(update={"note": "not clicked: --skip-regex"}), 0, 2) == "policy_skip"
    assert PC.refined_reason(a.model_copy(update={"note": "navigating button without href: not repeated per state"}), 0, 2) \
        == "js_nav_not_repeated"
    b = next(x for x in gv.action_list if x.dst_state is not None)
    assert PC.refined_reason(b, 0, 2) is None
    assert PC.REASON_GROUP["depth_limit"] == PC.REASON_GROUP["budget"] == "unvisited_budget"


def test_word_wildcard():
    gv = M.load_version(MINI)
    s = gv.state_list[0]
    mk = lambda t, u: s.model_copy(update={"url_template": t, "sample_urls": u})  # noqa: E731
    assert PC.word_wildcard(mk("/pages/*", ["/pages/about-us"]))
    assert not PC.word_wildcard(mk("/orders/*", ["/orders/1003"]))
    assert not PC.word_wildcard(mk("/pages/about", ["/pages/about"]))
    assert not PC.word_wildcard(mk("/news/*", ["/news/2026-1001"]))
    c = PC.card(gv)
    assert c["templates"]["suspect_word_wildcard_states"] == 0     # mini-admin: /orders/* 등 ID 칸뿐


def test_entry_overlay_is_page():
    """첫 화면에 뜨는 대화상자/기본 탭(entry)은 '상호작용 뒤'가 아니다(리뷰). data.go.kr 지도의 entry는 설문 대화상자 상태."""
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "datago"))
    entry = next(s for s in gv.state_list if s.entry)
    assert PC.ui_kind(entry) == "modal" and entry.state_id not in PC.inplace_ids(gv)
    c = PC.card(gv)
    assert c["interaction"]["states_by_kind"].get("page", 0) >= 1
    gv2 = M.load_version(MINI)
    menu = next(s for s in gv2.state_list if s.ui.overlays and "menu:Account" in s.ui.overlays)
    assert menu.state_id in PC.inplace_ids(gv2)


def test_gold_commit_kind():
    gv = M.load_version(MINI)
    base = CG.completeness_gv(gv, "mini-admin", boot=0)
    k = base["actions_by_kind"]["commit"]
    assert k["element_found"]["rate"] == 1.0 and k["guarded"]["rate"] == 1.0, k
    gold = CG.gold_of("mini-admin")
    irr = {(t["role"], t["name"]) for t in gold["transitions"] if t["irreversible"]}
    import re
    keep = [a for a in gv.action_list if not (a.locator and a.locator.name and any(
        a.locator.role == r and re.fullmatch(n, a.locator.name) for r, n in irr))]
    assert len(keep) < len(gv.action_list)
    cut = CG.completeness_gv(gv_copy(gv, actions=keep), "mini-admin", boot=0)
    assert cut["actions_by_kind"]["commit"]["element_found"]["rate"] < 1.0
    print(f"  commit element found {k['element_found']['k']}/{k['n']} → {cut['actions_by_kind']['commit']['element_found']['k']}")


def test_gold_goal_and_missing_cause():
    gv = M.load_version(MINI)
    base = CG.completeness_gv(gv, "mini-admin", boot=0)
    # /settings 상태를 지도에서 지운다 → 그 상태가 목표인 과제의 목표 커버리지 ↓, 빠진 원인은 not_observed
    sid = next(s.state_id for s in gv.state_list if s.url_template == "/settings")
    states = [s for s in gv.state_list if s.state_id != sid]
    acts = [a for a in gv.action_list if a.src_state != sid and a.dst_state != sid]
    cut = CG.completeness_gv(gv_copy(gv, states, acts), "mini-admin", boot=0)
    assert cut["goals"]["all"]["goal_in_map"]["k"] < base["goals"]["all"]["goal_in_map"]["k"]
    miss = {x["gold"]: x["cause"] for x in cut["missing_core_states"]["items"]}
    assert miss and all(c in CG.CAUSE_ORDER for c in miss.values()), miss
    assert "not_observed" in miss.values(), miss
    # 같은 상태로 가는 행동을 지우는 대신 '위험해서 안 누름'으로 바꾸면 원인은 risky_skipped
    acts2 = [a.model_copy(update={"dst_state": None, "dst_unknown_reason": "not_executed_risky"}) if a.dst_state == sid else a
             for a in gv.action_list if a.src_state != sid]
    cut2 = CG.completeness_gv(gv_copy(gv, states, acts2), "mini-admin", boot=0)
    assert "risky_skipped" in {x["cause"] for x in cut2["missing_core_states"]["items"]}, cut2["missing_core_states"]
    print(f"  goal_in_map {base['goals']['all']['goal_in_map']['k']} → {cut['goals']['all']['goal_in_map']['k']}, causes {miss}")


def test_pipeline_hook():
    from axis.pipeline.run import write_completeness
    with tempfile.TemporaryDirectory() as td:
        v = Path(td) / MINI.name
        shutil.copytree(MINI, v)
        before = sorted(p.name for p in v.iterdir())
        logs = []
        p = write_completeness(v, logs.append)
        assert p == v / "completeness.json" and json.loads(p.read_text())["version_id"] == MINI.name
        assert sorted(p.name for p in v.iterdir()) == sorted(before + ["completeness.json"])
        assert M.content_hash(M.load_version(v).state_list, M.load_version(v).action_list) == \
            M.content_hash(M.load_version(MINI).state_list, M.load_version(MINI).action_list)
        assert write_completeness(Path(td) / "missing", logs.append) is None and "무시" in logs[-1]


def test_pipeline_record():
    import hashlib
    from axis.pipeline import registry as R
    from axis.pipeline.run import _finish, completeness_record, write_completeness
    with tempfile.TemporaryDirectory() as td:
        sdir = Path(td) / "mini-admin"
        v = sdir / MINI.name
        shutil.copytree(MINI, v)
        logs = []
        cpath = write_completeness(v, logs.append)
        rec = completeness_record(v, cpath, logs.append)
        ef = rec["extra_files"]["completeness"]
        assert ef["path"] == f"{MINI.name}/completeness.json" and (sdir / ef["path"]).exists()
        assert ef["sha256"] == hashlib.sha256(cpath.read_bytes()).hexdigest()[:16]
        assert ef["in_content_hash"] is False and ef["gate_input"] is False and ef["format"] == PC.CARD_FORMAT
        card = json.loads(cpath.read_text())
        c = rec["completeness"]
        assert c["would_pass_proposal"] == card["gate_proposal"]["would_pass"] and c["enforced"] is False
        assert c["states"] == len(M.load_version(v).state_list)
        assert set(c["failed_proposal_checks"]) == {r["check"] for r in card["gate_proposal"]["checks"] if not r["ok"]}
        rep = {"run_id": "r1", "site": "mini-admin", "version_id": MINI.name, "outcome": "candidate", "why": "test",
               "active_before": None, **rec}
        out = _finish(sdir, rep, None, time.monotonic())
        js = json.loads(Path(out["report"]).with_suffix(".json").read_text())
        assert js["extra_files"]["completeness"] == ef and js["completeness"] == c
        md = Path(out["report"]).read_text()
        assert "지도 완전성 카드" in md and ef["path"] in md and "게이트 아님" in md
        row = R.runs(sdir)[-1]
        assert row["extra_files"]["completeness"]["sha256"] == ef["sha256"]
        assert row["completeness_would_pass"] == c["would_pass_proposal"]
        # 카드가 깨졌으면 기록은 빈 dict(파이프라인 계속), 보고서에 카드 절 없음
        (v / "completeness.json").write_text("{not json")
        assert completeness_record(v, v / "completeness.json", logs.append) == {} and "무시" in logs[-1]
        out2 = _finish(sdir, {"run_id": "r2", "site": "mini-admin", "outcome": "failed", "why": "x"}, None, time.monotonic())
        assert "지도 완전성 카드" not in Path(out2["report"]).read_text()
        assert R.runs(sdir)[-1]["extra_files"] is None


def test_estimators_numbers():
    c = CR.chapman(10, 10, 5)
    assert abs(c["N_hat"] - 19.2) < 0.05 and c["ci95"][0] >= 15
    assert CR.wilson(0, 10)[0] == 0.0 and CR.wilson(10, 10)[1] == 1.0
    lo, hi = CR.wilson(5, 10)
    assert lo < 0.5 < hi
    gv = M.load_version(MINI)
    base = "http://127.0.0.1:8000"
    cov = CR.coverage(gv, [base + "/orders/1003", base + "/orders/99999", base + "/nowhere/at/all"])
    assert cov["n"] == 3 and cov["template"]["k"] == 2 and cov["template_narrow"]["k"] == 2
    assert CR.broad("/*") and CR.broad("/*/x") and not CR.broad("/a/*")


def test_stability_and_tasks():
    s = CR.stability(MINI, MINI, "self")
    assert s["state_key_jaccard"] == s["action_key_jaccard"] == s["dst_agreement_known"] == 1.0
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "sauce"))
    r = CR.realsite_tasks("sauce", gv)
    assert r["tasks"] == sum(r["where"].values()) and set(r["where"]) <= {"state", "action", "link_only", "not_in_map"}
    print(f"  sauce tasks {r['where']}, author agreement {r['agree_with_author_map_goal']}")


class _H(http.server.BaseHTTPRequestHandler):
    hits: list = []
    times: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.hits.append(self.path)
        self.times.append(time.time())
        if self.path == "/robots.txt":
            body = "User-agent: *\nDisallow: /*/*Mngr\nSitemap: http://127.0.0.1:%d/sitemap.xml\n" % self.server.server_address[1]
        elif self.path == "/sitemap.xml":
            body = "<urlset>" + "".join(f"<url><loc>http://127.0.0.1:{self.server.server_address[1]}/p/{i}</loc></url>"
                                        for i in range(30)) + "</urlset>"
        elif self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "http://localhost:%d/" % self.server.server_address[1])
            self.end_headers()
            return
        elif self.path == "/slow":
            self.send_response(429)
            self.send_header("Retry-After", "100")
            self.end_headers()
            return
        else:
            body = "<html><title>x</title><a href='/a/bMngr'>m</a><a href='/away'>r</a>" + \
                   "".join(f"<a href='/p/{i}'>p{i}</a>" for i in range(5)) + "<a href='/slow'>s</a></html>"
        b = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b)


def test_fetcher_politeness():
    _H.hits, _H.times = [], []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    old_delay = CR.DELAY
    CR.DELAY = 0.2
    try:
        with tempfile.TemporaryDirectory() as td:
            kw = dict(base=base, agents=["*"], cache=Path(td) / "c", out=Path(td) / "o")
            f = CR.Fetcher("local", cap=8, **kw)
            f.load_robots()
            assert not f.allowed(base + "/a/bMngr") and f.allowed(base + "/p/1"), "robots wildcard"
            assert f.get(base + "/a/bMngr") is None and "/a/bMngr" not in _H.hits
            assert f.get(base + "/away") is None and _H.hits.count("/") == 0, "off-host redirect must not be followed"
            urls, info = CR.sitemap_urls(f, __import__("random").Random(0))
            assert len(urls) == 30 and info["urls"] == 30
            crawl = CR.bfs(f, budget=50)
            assert f.n <= 8 and len(_H.hits) <= 8, (f.n, _H.hits)
            gaps = [b - a for a, b in zip(_H.times, _H.times[1:])]
            assert min(gaps) >= 0.18, gaps
            # 429 → 정지, 그 뒤 요청 0, 새 Fetcher도 장부를 읽고 안 엶
            f2 = CR.Fetcher("local2", cap=8, **kw)
            f2.rules = None
            assert f2.get(base + "/slow") is None and f2.stopped
            n = len(_H.hits)
            assert f2.get(base + "/p/3") is None and len(_H.hits) == n
            f3 = CR.Fetcher("local2", cap=8, **kw)
            assert f3.stopped and f3.get(base + "/p/4") is None and len(_H.hits) == n
            # 캐시 재실행: robots.txt 포함 새 요청 0
            n = len(_H.hits)
            f4 = CR.Fetcher("local", cap=8, **kw)
            f4.load_robots()
            CR.bfs(f4, budget=50)
            assert len(_H.hits) == n, "cache replay must not request"
            print(f"  fetcher: server hits {len(_H.hits)} (cap 8 + 1 for the 429 site), min gap {min(gaps):.2f}s, "
                  f"bfs pages {len(crawl['fetched'])}")
    finally:
        CR.DELAY = old_delay
        srv.shutdown()


def test_saturation_curve():
    crawl = {"fetched": ["http://x/", "http://x/a/1", "http://x/a/2", "http://x/b"],
             "discovered": ["http://x/", "http://x/a/1", "http://x/a/2", "http://x/a/3", "http://x/b", "http://x/c"],
             "events": [{"fetched": 1, "discovered": 5}, {"fetched": 2, "discovered": 5}, {"fetched": 3, "discovered": 6},
                        {"fetched": 4, "discovered": 6}],
             "discovered_order": ["http://x/", "http://x/a/1", "http://x/a/2", "http://x/a/3", "http://x/b", "http://x/c"]}
    s = CR.saturation(copy.deepcopy(crawl))
    assert s["pages"] == 4 and s["curve"][-1]["templates_fetched"] == 3      # /, /a/*, /b
    assert s["curve"][-1]["templates_discovered"] == 4                        # + /c
    assert s["curve"][1]["templates_fetched"] == 2 and s["curve"][2]["templates_fetched"] == 2


TESTS = [test_card_counts, test_refined_reason, test_word_wildcard, test_entry_overlay_is_page, test_gold_commit_kind, test_gold_goal_and_missing_cause,
         test_pipeline_hook, test_pipeline_record, test_estimators_numbers, test_stability_and_tasks, test_fetcher_politeness, test_saturation_curve]

if __name__ == "__main__":
    ok = 0
    for t in TESTS:
        try:
            t()
            ok += 1
            print(f"PASS {t.__name__}")
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"{ok}/{len(TESTS)} passed")
    sys.exit(0 if ok == len(TESTS) else 1)
