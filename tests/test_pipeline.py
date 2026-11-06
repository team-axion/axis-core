#!/usr/bin/env python3
"""지도 파이프라인 테스트 — mini_admin(바뀐 판: tests/fixtures/mini_admin_variants.py) + 임시 maps 루트. LLM 호출 0.

    python -m tests.test_pipeline          # 약 3-4분 (depth 1 빌드 4번 + replay + 위젯 e2e 1개)

 a 첫 run → 게이트 통과 → ACTIVE + activations.jsonl + validation/path_replay
 b 같은 사이트 다시 run → no-op (구조 같음, 새 버전 디렉터리 없음, staging 정리)
 c 대시보드에 FAQ 링크 추가 → diff가 새 상태/행동을 잡음 → 게이트 통과 → 게시, 이전 버전은 retired
 d Orders 페이지 삭제 → 게이트가 막음(removed_states, risky, labels) → candidate, publish(강제 없이) 거부
 e rollback/--to/--force 이력, 읽기 전용 명령이 파일을 안 바꿈, cron-line/launchd
 f /verify: 이름 바뀐 링크 → 대체 요소, 비가역 → lost, 없어진 버튼 → lost, 위험한 닮은꼴 → lost (실제 관측기 스냅샷),
   세션 보호: 토큰 없음 422 / 위조 401 / 지금 단계 아님·확인 전 409 / 지금 단계 200
 g 위젯: 이름 바뀐 메뉴에서 locator 못 찾음 → /verify → 노란 테두리 → 사용자가 눌러 목표 도착, drift 이벤트 1개
 h drift 텔레메트리: 토큰 필요, 사용자 글/지도에 없는 ID 거부, 세션당 상한, 의심 지점 수에 따라 drift-report 재빌드 권고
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
           "gate": {"replay": {"top_n": 5, "delay_ms": 0}}, "drift": {"db": str(DB), "min_sessions_for_rate": 1000},   # 의심 지점 규칙만 (비율 규칙은 h에서 따로)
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


def new_session(query: str = "주문 목록 보기", current: dict | None = None) -> dict:
    code, r = post("/session", {"site": SITE, "query": query, **({"current": current} if current else {})})
    assert code == 200 and r.get("token"), (code, r)
    return r


def action_on(gv, url_template: str, name: str):
    return next(a for a in gv.action_list if gv.states[a.src_state].url_template == url_template
                and a.locator and a.locator.name == name)


ELEMENTS_JS = """() => axisObserve({}).elements.filter(Boolean).map(e => ({i: e.i, role: e.role, name: e.name,
  within: e.within, region: e.region, href: e.href || null, vis: e.vis, frame_path: e.frame_path}))"""
SNAP_JS = "() => { const o = axisObserve({}); return {url: o.url, ui: o.ui, signature: o.signature}; }"


def observe(path: str, mutation) -> tuple[list, dict]:
    from playwright.sync_api import sync_playwright
    CTX["srv"].handler.mutation = mutation
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_page()
            page.goto(CTX["origin"] + path)
            page.add_script_tag(content=OBSERVER_JS)
            els, snap = page.evaluate(ELEMENTS_JS), page.evaluate(SNAP_JS)
            br.close()
    finally:
        CTX["srv"].handler.mutation = None
    return els, snap


def test_f_verify_fallback():
    from axis.serve.verify import verify as verify_action
    gv = M.load_version(SDIR / CTX["v2"])
    els, _ = observe("/orders/1001", "rename")
    cases = {"Orders": "alternative", "Archive": "alternative", "Delete": "lost", "Print": "lost"}
    got = {}
    for name, want in cases.items():                         # 판정 규칙 (순수 함수)
        r = verify_action(gv, action_on(gv, "/orders/*", name).action_id, els)
        got[name] = (r["verdict"], (r["element"] or {}).get("name"), r["reason"])
        assert r["verdict"] == want, (name, r)
    assert got["Orders"][1] == "All orders" and got["Archive"][1] == "Archive order", got
    assert got["Delete"][2].startswith("irreversible"), got
    orders = action_on(gv, "/orders/*", "Orders")
    look = [{"i": 0, "role": "link", "name": "Delete orders", "within": [{"role": "banner"}, {"role": "navigation", "name": "Main"}],
             "region": orders.region, "href": "/orders/delete", "vis": {"visible": True, "ax_included": True}, "frame_path": []}]
    r = verify_action(gv, orders.action_id, look)
    assert r["verdict"] == "lost" and "risk pattern" in r["reason"], r     # 위험한 닮은꼴은 안 냄
    got["Orders->Delete orders"] = (r["verdict"], None, r["reason"])
    junk = [{"name": 5, "within": ["a"], "href": 3}, {"i": 1, "role": "link", "name": "All orders", "within": "x"}]
    assert verify_action(gv, orders.action_id, junk)["verdict"] in ("lost", "alternative")   # 이상한 칸에도 예외 없음

    # 세션 보호 (/verify는 세션의 지금 단계, 확인 끝난 guide 단계만)
    dash_els, dash_snap = observe("/", "rename")
    archive = action_on(gv, "/orders/*", "Archive").action_id
    code, r = post("/verify", {"action_id": archive, "elements": dash_els})
    assert code == 422, (code, r)                            # 토큰 없음
    code, r = post("/verify", {"token": "v1.abc.def", "action_id": archive, "elements": dash_els})
    assert code == 401, (code, r)                            # 위조 토큰
    sess = new_session("주문 목록 보기", dash_snap)
    nav = sess["plan"]["steps"][0]["action_id"]              # 대시보드 상단 'Orders' 링크
    assert gv.actions[nav].locator.name == "Orders", gv.actions[nav]
    code, r = post("/verify", {"token": sess["token"], "action_id": nav, "elements": dash_els})
    assert code == 409, (code, r)                            # 아직 preview (안내 시작 전)
    code, v = post("/session/check", {"token": sess["token"], "snapshot": dash_snap, "reason": "start"})
    assert code == 200 and v["phase"] == "guide" and v["step"]["action_id"] == nav, v
    code, r = post("/verify", {"token": sess["token"], "action_id": archive, "elements": dash_els})
    assert code == 409, (code, r)                            # 지금 단계가 아닌 행동
    code, r = post("/verify", {"token": sess["token"], "action_id": nav, "elements": dash_els})
    assert code == 200 and r["verdict"] == "alternative" and r["element"]["name"] == "All orders" and r["version_match"], r
    code, r = post("/verify", {"token": sess["token"], "action_id": nav, "elements": [None, "x"]})
    assert code == 422, (code, r)
    # 확인 단계: 확인 전에는 대체 요소도 안 줌
    cs = new_session("주문 취소하기", dash_snap)
    cancel = cs["plan"]["steps"][-1]
    assert cancel["confirm"], cancel
    code, v = post("/session/check", {"token": cs["token"], "snapshot": dash_snap, "reason": "start"})
    order_els, order_snap = observe("/orders/1001", None)    # 주문 상세로 와서 지금 단계 = 되돌릴 수 없는 취소
    code, v = post("/session/check", {"token": cs["token"], "snapshot": order_snap, "reason": "url"})
    assert code == 200 and v["phase"] == "confirm" and v["step"]["action_id"] == cancel["action_id"], v
    code, r = post("/verify", {"token": cs["token"], "action_id": cancel["action_id"], "elements": order_els})
    assert code == 409, (code, r)
    got["session"] = ("422/401/409/409/200/409(confirm)", None, "")
    RESULTS["f"] = {k: f"{v[0]} {v[1] or ''} ({v[2]})" for k, v in got.items()}


W = "document.querySelector('axis-help')"


def wait_attr(page, name, value, timeout=10000):
    page.wait_for_function(f"([n, v]) => {{ const h = {W}; return !!h && h.getAttribute(n) === v; }}",
                           arg=[name, value], timeout=timeout)


def test_g_widget_drift_and_fallback():
    from playwright.sync_api import sync_playwright
    srv, origin = V.serve("rename", inject=f'<script src="{CTX["api"]}/widget.js" data-site="{SITE}" data-axis-test async></script>')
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
    # 세션마다 자기 경로 첫 단계에서만 보고할 수 있다. 지점 A/C = '주문 목록 보기' 첫 단계, B = '설정 바꾸기' 첫 단계
    sess = {s: new_session("설정 바꾸기" if s in ("s3", "s4") else "주문 목록 보기") for s in ("s1", "s2", "s3", "s4", "s5", "s6")}
    first = {s: v["plan"]["steps"][0] for s, v in sess.items()}
    assert first["s1"]["action_id"] != first["s3"]["action_id"], first
    tok = {s: v["token"] for s, v in sess.items()}
    base = {"kind": "locator_miss"}
    a0 = first["s1"]
    code, r = post("/telemetry/drift", {**base, "token": tok["s1"], "state_id": a0["src"], "action_id": a0["action_id"]})
    assert code == 409, (code, r)                                  # 미리보기만 한 세션은 drift를 못 남김(리뷰 2 B10)
    _, dash = observe("/", None)
    for s in sess:                                                 # 안내 시작 + 화면 보고 1번(위젯이 하는 것과 같음)
        code, r = post("/session/check", {"token": tok[s], "snapshot": dash, "reason": "start"})
        assert code == 200 and r["phase"] == "guide" and r["pos"] == 0, (s, code, r.get("phase"), r.get("decision"))
    code, r = post("/telemetry/drift", {**base, "action_id": a0["action_id"]})
    assert code == 422, (code, r)                                  # 토큰 없음
    code, r = post("/telemetry/drift", {**base, "token": "v1.x.y", "action_id": a0["action_id"]})
    assert code == 401, (code, r)                                  # 위조 토큰
    code, r = post("/telemetry/drift", {**base, "token": tok["s1"], "action_id": a0["action_id"], "text": "주문 취소하고 싶어"})
    assert code == 422, (code, r)                                  # 사용자 글 칸은 거부
    code, r = post("/telemetry/drift", {**base, "token": tok["s1"], "site": "other", "version_id": "x"})
    assert code == 422, (code, r)                                  # site/버전은 위젯이 못 정함(서버가 세션에서)
    code, r = post("/telemetry/drift", {**base, "token": tok["s1"], "state_id": "not-an-id"})
    assert code == 422, (code, r)
    code, r = post("/telemetry/drift", {**base, "token": tok["s1"], "action_id": first["s3"]["action_id"]})
    assert code == 422, (code, r)                                  # 지도에는 있지만 이 세션 경로가 아닌 행동
    code, r = post("/telemetry/drift", {"kind": "replan_loop", "token": tok["s1"]})
    assert code == 409, (code, r)                                  # 재경로 반복은 서버 rev로만 판단

    def send(kind, sessions):
        for s in sessions:
            st = first[s]
            code, r = post("/telemetry/drift", {"kind": kind, "token": tok[s], "state_id": st["src"], "action_id": st["action_id"]})
            assert code == 200 and r["ok"] and not r.get("duplicate"), r

    def report():
        rc, out = run_cli("drift-report", "--json")
        assert rc == 0, out
        return json.loads(out)
    send("locator_miss", ["s1", "s2"])        # A
    send("locator_miss", ["s3", "s4"])        # B
    send("unexpected_state", ["s5"])          # C
    r1 = report()
    v = r1["versions"][CTX["v2"]]
    assert not r1["rebuild_recommended"] and v["suspects"] == 2, (r1["reasons"], v["suspects"])
    send("unexpected_state", ["s6"])
    r2 = report()
    v = r2["versions"][CTX["v2"]]
    assert r2["rebuild_recommended"] and v["suspects"] == 3, r2
    top = v["spots"][0]
    assert top["sessions"] >= 2 and top["url_template"] and top["element"], top
    rc, md = run_cli("drift-report")
    assert "재빌드 권고: 예" in md, md
    from axis.pipeline import drift_report as D                    # 비율 규칙: drift 난 세션 / 안내 세션
    dcfg = {**C.load_config(MAPS, SITE)["drift"], "min_sessions_for_rate": 5, "rebuild_min_suspects": 99}
    rr = D.report(SITE, CTX["v2"], dcfg, DB)
    vv = rr["versions"][CTX["v2"]]
    assert rr["rebuild_recommended"] and any("비율" in x for x in rr["reasons"]), rr["reasons"]
    assert vv["guide_sessions"] >= 5 and vv["drift_session_rate"] > 0.2, vv
    with urllib.request.urlopen(CTX["api"] + f"/telemetry/drift?site={SITE}") as resp:
        assert json.loads(resp.read())["versions"][CTX["v2"]]["events"] == v["events"]
    dup = post("/telemetry/drift", {**base, "token": tok["s1"], "state_id": a0["src"], "action_id": a0["action_id"]})
    assert dup[0] == 200 and dup[1].get("duplicate"), dup           # 같은 세션·같은 지점은 한 번만
    try:
        urllib.request.urlopen(CTX["api"] + f"/telemetry/drift?site={SITE}&window_days=1e10")
        raise AssertionError("window_days 상한 없음")
    except urllib.error.HTTPError as e:
        assert e.code == 422, e.code
    RESULTS["h"] = {"before": {"suspects": 2, "recommend": False}, "after": {"suspects": 3, "recommend": True},
                    "reasons": r2["reasons"], "events": v["events"], "duplicate_spot": "ok + duplicate (안 씀)",
                    "rate_rule": {"rate": vv["drift_session_rate"], "guide_sessions": vv["guide_sessions"],
                                  "reasons": rr["reasons"]}}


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
