#!/usr/bin/env python3
"""지도 파이프라인 테스트 — mini_admin(바뀐 판: tests/fixtures/mini_admin_variants.py) + 임시 maps 루트. LLM 호출 0.

    python -m tests.test_pipeline          # 약 3-4분 (depth 1 빌드 4번 + replay + 위젯 e2e 1개)

 a 첫 run → 게이트 통과 → ACTIVE + activations.jsonl + validation/path_replay
 b 같은 사이트 다시 run → no-op (구조 같음, 새 버전 디렉터리 없음, staging 정리)
 c 대시보드에 FAQ 링크 추가 → diff가 새 상태/행동을 잡음 → 게이트 통과 → 게시, 이전 버전은 retired
 d Orders 페이지 삭제 → 게이트가 막음(removed_states, risky, labels) → candidate, publish(강제 없이) 거부
 e rollback/--to/--force 이력, 읽기 전용 명령이 파일을 안 바꿈, cron-line/launchd
 f /verify: 이름 바뀐 링크 → 대체 요소, 비가역 → lost, 없어진 버튼 → lost (실제 관측기 스냅샷)
 g 위젯: 이름 바뀐 메뉴에서 locator 못 찾음 → /verify → 노란 테두리 → 사용자가 눌러 목표 도착, drift 이벤트 기록
 h drift 텔레메트리: 사용자 글/모르는 사이트 거부, 의심 지점 수에 따라 drift-report 재빌드 권고
 u 단위: 설정 기본값/오타, llm 라벨러 없음 오류, 이름 유사도
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build._paths import OBSERVER_JS, models as M  # noqa: E402
from axis.pipeline import config as C  # noqa: E402
from axis.pipeline import registry as R  # noqa: E402
from axis.pipeline.cli import main as cli  # noqa: E402
from axis.serve.verify import name_sim  # noqa: E402
from tests.fixtures import mini_admin, mini_admin_variants as V  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-pipeline-test-"))
MAPS = TMP / "maps"
SITE = "mini-admin"
SDIR = MAPS / SITE
DB = TMP / "axis.db"
CTX: dict = {}
RESULTS: dict = {}
SPEC = {"label_set": "ls-manual-test", "notes": "test_pipeline 전용 (depth 1 지도에 있는 상태만)",
        "states": [{"url_template": "/", "ui_key": "o=;e=;s=tab:Overview", "labels": ["대시보드 보기"]},
                   {"url_template": "/orders", "labels": ["주문 목록 보기", "전체 주문 내역 확인하기"]},
                   {"url_template": "/orders/*", "labels": ["주문 상세 보기"],
                    "actions": [{"role": "button", "name": "Confirm cancel", "goal": ["주문 취소하기"]}]},
                   {"url_template": "/settings", "labels": ["설정 바꾸기"]}]}


def setup_config() -> None:
    (TMP / "spec.json").write_text(json.dumps(SPEC, ensure_ascii=False), encoding="utf-8")
    SDIR.mkdir(parents=True)
    cfg = {"site": SITE, "url": CTX["origin"] + "/", "labels": ["heuristic", "manual"], "label_spec": str(TMP / "spec.json"),
           "builder_args": ["--depth", "1", "--explore-search", "--delay-ms", "0", "--loads", "2", "--quiet"],
           "gate": {"replay": {"top_n": 5, "delay_ms": 0}}, "drift": {"db": str(DB)},
           "schedule": {"cadence": "weekly", "cron": "30 3 * * 0"}}
    (SDIR / "pipeline.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


def run_cli(*args) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = cli([*args, "--site", SITE, "--out", str(MAPS)])
    return rc, buf.getvalue()


def pipeline_run(mutation) -> tuple[int, dict, str]:
    CTX["srv"].handler.mutation = mutation
    rc, out = run_cli("run")
    last = R.runs(SDIR)[-1]
    rep = json.loads(Path(last["report"]).with_suffix(".json").read_text(encoding="utf-8"))
    print(f"    run[{mutation}] rc={rc} outcome={rep['outcome']} version={rep.get('version_id')} wall={rep['wall_s']}s "
          f"why={rep.get('why')}")
    return rc, rep, out


def tree_hash(p: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p.rglob("*")):
        if f.is_file():
            h.update(str(f.relative_to(p)).encode() + f.read_bytes())
    return h.hexdigest()


# ───────────────────────── 파이프라인 ─────────────────────────
def test_a_first_publish():
    rc, rep, out = pipeline_run(None)
    assert rc == 0 and rep["outcome"] == "published", out[-2000:]
    v1 = rep["version_id"]
    CTX["v1"] = v1
    assert R.read_active(SDIR) == v1 and [h["action"] for h in R.history(SDIR)] == ["publish"]
    gv = M.load_version(SDIR / v1)
    assert M.validate(gv).ok
    assert set(gv.label_sets) == {"ls-heuristic-v0", "ls-manual-test"}, gv.label_sets
    pr = [v for v in gv.validations if v.kind == "path_replay"]
    assert len(pr) == 1 and pr[0].pass_rate == 1.0 and pr[0].sample_n == 5, pr
    assert {c["name"]: c["ok"] for c in rep["checks"]} == {"validator": True, "build_status": True, "labels": True,
                                                          "diff": True, "replay": True}, rep["checks"]
    assert not (MAPS / ".staging").exists()
    assert mini_admin.dangerous_hits(CTX["srv"]) == [], mini_admin.dangerous_hits(CTX["srv"])
    RESULTS["a"] = {"version": v1, "states": rep["build"]["states"], "actions": rep["build"]["actions"],
                    "replay": f"{pr[0].passed}/{pr[0].sample_n}", "wall_s": rep["wall_s"]}


def test_b_unchanged_noop():
    before = sorted(d.name for d in R.versions(SDIR))
    rc, rep, out = pipeline_run(None)
    assert rc == 0 and rep["outcome"] == "noop", out[-2000:]
    d = rep["diff"]
    assert d["equal"] and d["compare_versions"]["action_jaccard"] == 1.0 and d["compare_versions"]["dst_agreement"] == 1.0
    assert sorted(d.name for d in R.versions(SDIR)) == before and R.read_active(SDIR) == CTX["v1"]
    assert not (MAPS / ".staging").exists()
    RESULTS["b"] = {"equal": d["equal"], "content_hash_same": d["content_hash"]["a"] == d["content_hash"]["b"],
                    "cosmetic_state_changes": d["cosmetic_state_changes"], "compare_versions": d["compare_versions"]}


def test_c_changed_page_publishes():
    rc, rep, out = pipeline_run("faq")
    assert rc == 0 and rep["outcome"] == "published", out[-2000:]
    d = rep["diff"]
    added = {s["url_template"] for s in d["states"]["added"]}
    assert "/faq" in added and not d["states"]["removed"], d["states"]
    assert any(a["name"] == "FAQ" for a in d["actions"]["added"]), d["actions"]["added"]
    assert d["fractions"]["removed_states"] == 0 and d["risky"]["b"] >= d["risky"]["a"]
    CTX["v2"] = rep["version_id"]
    st = R.statuses(SDIR)
    assert st[CTX["v1"]] == "retired" and st[CTX["v2"]] == "active", st
    md = Path(R.runs(SDIR)[-1]["report"]).read_text(encoding="utf-8")
    assert "/faq" in md and "## 게이트" in md
    RESULTS["c"] = {"states_added": len(d["states"]["added"]), "states_changed": len(d["states"]["changed"]),
                    "actions_added": len(d["actions"]["added"]), "actions_removed": len(d["actions"]["removed"]),
                    "fractions": d["fractions"]}


def test_d_bad_candidate_blocked():
    rc, rep, out = pipeline_run("drop_orders")
    assert rc == 3 and rep["outcome"] == "candidate", out[-2000:]
    failed = {c["name"] for c in rep["checks"] if not c["ok"]}
    assert {"removed_states", "risky", "labels"} <= failed, rep["checks"]
    CTX["v3"] = rep["version_id"]
    assert R.read_active(SDIR) == CTX["v2"] and R.statuses(SDIR)[CTX["v3"]] == "candidate"
    d = rep["diff"]
    assert {"/orders", "/orders/*"} <= {s["url_template"] for s in d["states"]["removed"]}, d["states"]["removed"]
    assert d["risky"]["removed"], d["risky"]
    rc2, out2 = run_cli("publish", CTX["v3"])
    assert rc2 == 3 and R.read_active(SDIR) == CTX["v2"], out2
    assert "FAIL labels" in out2 and "FAIL risky" in out2, out2      # publish도 run의 라벨 실패를 이어받음
    rc3, out3 = run_cli("list")
    assert rc3 == 0 and "candidate" in out3 and "FAIL" in out3, out3
    CTX["srv"].handler.mutation = None
    RESULTS["d"] = {"failed_checks": sorted(failed), "removed_states_frac": d["fractions"]["removed_states"],
                    "risky": f"{d['risky']['a']} -> {d['risky']['b']}", "publish_without_force_rc": rc2}


def test_e_rollback_history_readonly():
    v1, v2, v3 = CTX["v1"], CTX["v2"], CTX["v3"]
    before = tree_hash(SDIR)
    for args in (("status",), ("list",), ("diff", v1, v2), ("diff", v2, v3, "--json"), ("drift-report",), ("cron-line",),
                 ("cron-line", "--launchd")):
        rc, out = run_cli(*args)
        assert rc == 0, (args, out)
        if args == ("cron-line",):
            line = out.strip()
        if args[:2] == ("diff", v2):
            assert json.loads(out)["fractions"]["removed_states"] > 0.1
    assert tree_hash(SDIR) == before, "read-only command changed files"
    assert line.startswith("30 3 * * 0 cd ") and "-m axis.pipeline run --site mini-admin" in line, line
    assert "<key>Weekday</key><integer>0</integer>" in run_cli("cron-line", "--launchd")[1]
    rc, out = run_cli("rollback")
    assert rc == 0 and R.read_active(SDIR) == v1, out
    rc, out = run_cli("rollback")
    assert rc == 2 and R.read_active(SDIR) == v1, out          # 더 내려갈 곳 없음
    rc, out = run_cli("rollback", "--to", v3)
    assert rc == 2 and R.read_active(SDIR) == v1, out          # candidate는 rollback 대상 아님
    rc, out = run_cli("rollback", "--to", v2)
    assert rc == 0 and R.read_active(SDIR) == v2, out
    rc, out = run_cli("publish", v3, "--force", "--reason", "test: forced")
    assert rc == 0 and R.read_active(SDIR) == v3 and R.history(SDIR)[-1]["forced"] is True, out
    rc, out = run_cli("rollback")
    assert rc == 0 and R.read_active(SDIR) == v2, out
    acts = [(h["action"], h["version_id"]) for h in R.history(SDIR)]
    assert acts == [("publish", v1), ("publish", v2), ("rollback", v1), ("rollback", v2), ("publish", v3),
                    ("rollback", v2)], acts
    assert R.statuses(SDIR) == {v1: "retired", v2: "active", v3: "retired"}
    (SDIR / "ACTIVE").write_text(v1 + "\n", encoding="utf-8")     # 이력 밖에서 ACTIVE가 바뀐 경우(손으로 고침)
    assert R.stack(SDIR)[-1] == v1
    rc, out = run_cli("rollback")
    assert rc == 0 and R.read_active(SDIR) == v2, out           # 손으로 올린 v1 바로 전(v2)으로
    rc, out = run_cli("publish", "../x")
    assert rc == 2 and R.read_active(SDIR) == v2, out
    RESULTS["e"] = {"history": [a for a, _ in acts], "final_active": "v2"}


# ───────────────────────── 서버: /verify, 위젯, drift ─────────────────────────
def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_app():
    import uvicorn
    from axis.serve.app import create_app
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(MAPS, DB), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    CTX["app"], CTX["api"] = server, f"http://127.0.0.1:{port}"


def post(path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(CTX["api"] + path, json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def action_on(gv, url_template: str, name: str):
    return next(a for a in gv.action_list if gv.states[a.src_state].url_template == url_template
                and a.locator and a.locator.name == name)


ELEMENTS_JS = """() => axisObserve({}).elements.filter(Boolean).map(e => ({i: e.i, role: e.role, name: e.name,
  within: e.within, region: e.region, href: e.href || null, vis: e.vis, frame_path: e.frame_path}))"""


def test_f_verify_fallback():
    from playwright.sync_api import sync_playwright
    gv = M.load_version(SDIR / CTX["v2"])
    CTX["srv"].handler.mutation = "rename"
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page()
        page.goto(CTX["origin"] + "/orders/1001")
        page.add_script_tag(content=OBSERVER_JS)
        els = page.evaluate(ELEMENTS_JS)
        br.close()
    CTX["srv"].handler.mutation = None
    cases = {"Orders": "alternative", "Archive": "alternative", "Delete": "lost", "Print": "lost"}
    got = {}
    for name, want in cases.items():
        a = action_on(gv, "/orders/*", name)
        code, r = post("/verify", {"site": SITE, "version_id": CTX["v2"], "action_id": a.action_id, "elements": els})
        assert code == 200 and r["llm_calls"] == 0, r
        got[name] = (r["verdict"], (r["element"] or {}).get("name"), r["reason"])
        assert r["verdict"] == want, (name, r)
    assert got["Orders"][1] == "All orders" and got["Archive"][1] == "Archive order", got
    assert got["Delete"][2].startswith("irreversible"), got
    orders = action_on(gv, "/orders/*", "Orders")
    look = [{"i": 0, "role": "link", "name": "Delete orders", "within": [{"role": "banner"}, {"role": "navigation", "name": "Main"}],
             "region": orders.region, "href": "/orders/delete", "vis": {"visible": True, "ax_included": True}, "frame_path": []}]
    code, r = post("/verify", {"site": SITE, "action_id": orders.action_id, "elements": look})
    assert code == 200 and r["verdict"] == "lost" and "risk pattern" in r["reason"], r     # 위험한 닮은꼴은 안 냄
    got["Orders->Delete orders"] = (r["verdict"], None, r["reason"])
    code, r = post("/verify", {"site": SITE, "action_id": orders.action_id, "elements": [None, "x"]})
    assert code == 422, (code, r)                                  # 요소가 객체가 아니면 검증 오류
    junk = [{"name": 5, "within": ["a"], "href": 3}, {"i": 1, "role": "link", "name": "All orders", "within": "x"}]
    code, r = post("/verify", {"site": SITE, "action_id": orders.action_id, "elements": junk})
    assert code == 200, (code, r)                                  # 칸 모양이 이상해도 500 안 남
    RESULTS["f"] = {k: f"{v[0]} {v[1] or ''} ({v[2]})" for k, v in got.items()}


W = "document.querySelector('axis-help')"


def wait_attr(page, name, value, timeout=10000):
    page.wait_for_function(f"([n, v]) => {{ const h = {W}; return !!h && h.getAttribute(n) === v; }}",
                           arg=[name, value], timeout=timeout)


def test_g_widget_drift_and_fallback():
    from playwright.sync_api import sync_playwright
    srv, origin = V.serve("rename", inject=f'<script src="{CTX["api"]}/widget.js" data-site="{SITE}" async></script>')
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_page()
            page.goto(origin + "/")
            wait_attr(page, "data-ready", "1")
            page.locator("axis-help .fab").click()
            page.locator("axis-help #axis-q").fill("주문 목록 보기")
            page.locator("axis-help #axis-q").press("Enter")
            wait_attr(page, "data-phase", "preview")
            page.locator("axis-help .start").click()
            wait_attr(page, "data-tier", "yellow")
            wait_attr(page, "data-hl", "1")
            hl_name = page.evaluate("() => document.elementFromPoint(...(r => [r[0] + r[2] / 2, r[1] + r[3] / 2])("
                                    f"{W}.getAttribute('data-hl-rect').split(',').map(Number))).textContent.trim()")
            assert hl_name == "All orders", hl_name
            r = [int(x) for x in page.evaluate(f"() => {W}.getAttribute('data-hl-rect')").split(",")]
            page.mouse.click(r[0] + r[2] / 2, r[1] + r[3] / 2)      # 사람이 노란 테두리를 누름
            page.wait_for_url("**/orders")
            wait_attr(page, "data-phase", "done")
            br.close()
    finally:
        srv.shutdown()
    time.sleep(0.5)
    con = sqlite3.connect(DB)
    rows = con.execute("SELECT kind, verdict, recovered, version_id FROM drift_events").fetchall()
    con.close()
    assert rows == [("locator_miss", "alternative", 1, CTX["v2"])], rows      # 같은 단계는 한 번만 보고
    assert [m for m, p in srv.hits if m != "GET"] == [], srv.hits
    RESULTS["g"] = {"highlighted": hl_name, "drift_rows": rows}


def test_h_drift_report():
    gv = M.load_version(SDIR / CTX["v2"])
    con = sqlite3.connect(DB)
    seen = {r[0] for r in con.execute("SELECT action_id FROM drift_events")}   # 위젯 테스트(g)가 남긴 것과 안 겹치게
    con.close()
    acts = [a for a in gv.action_list if a.locator and a.dst_state and a.action_id not in seen][:3]
    base = {"site": SITE, "version_id": CTX["v2"], "kind": "locator_miss"}
    code, r = post("/telemetry/drift", {**base, "action_id": acts[0].action_id, "text": "주문 취소하고 싶어"})
    assert code == 422, (code, r)                                  # 사용자 글 칸은 거부
    code, r = post("/telemetry/drift", {**base, "site": "nope"})
    assert code == 404, (code, r)
    code, r = post("/telemetry/drift", {**base, "state_id": "not-an-id"})
    assert code == 422, (code, r)

    def send(a, sessions):
        for s in sessions:
            code, r = post("/telemetry/drift", {**base, "state_id": a.src_state, "action_id": a.action_id, "session_id": s})
            assert code == 200 and r["ok"], r

    def report():
        rc, out = run_cli("drift-report", "--json")
        assert rc == 0, out
        return json.loads(out)
    send(acts[0], ["s1", "s2"])
    send(acts[1], ["s1", "s3"])
    send(acts[2], ["s4"])
    r1 = report()
    v = r1["versions"][CTX["v2"]]
    assert not r1["rebuild_recommended"] and v["suspects"] == 2, (r1["reasons"], v["suspects"])
    send(acts[2], ["s5"])
    r2 = report()
    v = r2["versions"][CTX["v2"]]
    assert r2["rebuild_recommended"] and v["suspects"] == 3, r2
    top = v["spots"][0]
    assert top["sessions"] == 2 and top["url_template"] and top["element"], top
    rc, md = run_cli("drift-report")
    assert "재빌드 권고: 예" in md, md
    with urllib.request.urlopen(CTX["api"] + f"/telemetry/drift?site={SITE}") as resp:
        assert json.loads(resp.read())["versions"][CTX["v2"]]["events"] == v["events"]
    RESULTS["h"] = {"before": {"suspects": 2, "recommend": False}, "after": {"suspects": 3, "recommend": True},
                    "reasons": r2["reasons"], "events": v["events"]}


# ───────────────────────── 단위 ─────────────────────────
def test_u_units():
    cfg = C.load_config(MAPS, SITE)
    assert cfg["gate"]["max_removed_states_frac"] == 0.10 and cfg["gate"]["replay"]["top_n"] == 5   # 기본값 병합
    bad = TMP / "badmaps" / "x"
    bad.mkdir(parents=True)
    (bad / "pipeline.json").write_text('{"gaet": {}}', encoding="utf-8")
    try:
        C.load_config(TMP / "badmaps", "x")
        raise AssertionError("typo accepted")
    except ValueError:
        pass
    from axis.pipeline.run import check_label_modes
    if importlib.util.find_spec("axis.label.llm") is None:
        try:
            check_label_modes(["llm"])
            raise AssertionError("llm accepted without module")
        except ModuleNotFoundError as e:
            assert "axis.label.llm" in str(e)
        rc, out = run_cli("run", "--label", "llm")
        assert rc == 2 and "axis.label.llm" in out, out
    sims = {("Orders", "All orders"): name_sim("Orders", "All orders"), ("Archive", "Archive order"): name_sim("Archive", "Archive order"),
            ("Print", "Delete order"): name_sim("Print", "Delete order"), ("Order 12", "Order 99"): name_sim("Order 12", "Order 99")}
    assert sims[("Orders", "All orders")] >= 0.9 and sims[("Print", "Delete order")] < 0.5 and sims[("Order 12", "Order 99")] == 1.0
    RESULTS["u"] = {f"{a}->{b}": v for (a, b), v in sims.items()}
    from axis.pipeline import gate as GATE
    from axis.pipeline.run import check_builder_args
    rcfg = {"enabled": True, "min_pass_rate": 1.0}
    assert not GATE.replay_check({"routes": 3, "passed": 3, "pass_rate": 1.0, "failed": []}, rcfg, skipped=True)["ok"]
    assert not GATE.replay_check({"routes": 0, "passed": 0, "pass_rate": 0.0, "failed": [], "needs_routes": True}, rcfg)["ok"]
    for bad in (["--activate"], ["--activ"], ["--ou", "x"], ["--out=x"], ["--site", "y"]):
        try:
            check_builder_args(bad)
            raise AssertionError(f"accepted {bad}")
        except ValueError:
            pass
    check_builder_args(["--depth", "1", "--seed", "3", "--quiet"])


def main() -> int:
    srv, origin = V.serve(None)
    CTX.update(srv=srv, origin=origin)
    setup_config()
    tests = [test_a_first_publish, test_b_unchanged_noop, test_c_changed_page_publishes, test_d_bad_candidate_blocked,
             test_e_rollback_history_readonly]
    server_tests = [test_f_verify_fallback, test_g_widget_drift_and_fallback, test_h_drift_report]
    passed = 0
    for t in tests + [None] + server_tests + [test_u_units]:
        if t is None:
            start_app()
            continue
        print(f"- {t.__name__}")
        t0 = time.time()
        try:
            t()
            passed += 1
            print(f"    ok ({time.time() - t0:.1f}s)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    srv.shutdown()
    if "app" in CTX:
        CTX["app"].should_exit = True
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
    total = len(tests) + len(server_tests) + 1
    print(f"\n{passed}/{total} passed (tmp: {TMP})")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
