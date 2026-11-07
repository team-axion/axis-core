#!/usr/bin/env python3
"""서버 + 지도 파이프라인 번들 테스트 (docs/server-bundle.md). 로컬 픽스처만, LLM 0.

    python -m tests.test_server_bundle            # 약 1-2분 (마지막 e2e가 mini_admin depth 1 빌드 한 번)
    python -m tests.test_server_bundle --quick    # e2e 빌드 빼고(약 15초)

 lock      프로세스 사이 run 잠금: 두 번째는 Locked, kill -9 된 프로세스의 잠금은 바로 다시 잡힘(stale 보고), CLI run은 잠겨 있으면 4
 hotswap   안내 중인 세션 A(옛 버전) / publish 뒤 새 세션 B(새 버전) / rollback 뒤 C. A·B는 자기 버전으로 계속, drift 이벤트 version_id가 세션 버전.
           깨진 ACTIVE는 옛 지도 유지 + readyz에 오류 표시
 restore   세션 키 파일 + 세션 저장소: 재시작 뒤 같은 토큰으로 같은 단계·같은 버전, 키 돌려 쓰기(옛 키 유지면 통과, --drop-old면 401)
 admin     기본 꺼짐, 토큰 없음/틀림 401, 실패 5번 429, Origin 403, Host 400, CORS 헤더 없음, JSON 아니면 415, publish(게이트 409 → force),
           rollback, run(스케줄러 없음 409 / 허용 안 된 출처 403 / loopback 202, URL은 요청으로 못 줌), drift
 host      Host 허용 목록(IPv6, 하위 도메인 흉내, preflight도)
 xff       proxy_hops=0이면 XFF 무시, 1이면 오른쪽 값, 왼쪽 위조로 버킷 못 바꿈, 믿지 않는 상대 주소면 무시 (실제 소켓)
 health    /healthz, /readyz(지도 0개 503, DB 못 씀 503)
 notext    store_text=False: DB(sessions/step_events/drift_events)와 로그에 요청문·요소 이름·URL 없음, 세션 저장소는 끝나면 지움
 sched     cron 해석, 허용 목록/외부 수집 규칙, 같은 분 두 번 안 넣음, 시간 상한 kill, 잠금이면 locked
 e2e       번들(관리 + 스케줄러) → POST /admin/run → 자식 `axis.pipeline run` → 게시 → 서버가 재시작 없이 새 버전
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import warnings
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
warnings.filterwarnings("ignore", category=DeprecationWarning)

from fastapi.testclient import TestClient  # noqa: E402

from axis.build._paths import models as M  # noqa: E402
from axis.pipeline import lock as LK  # noqa: E402
from axis.pipeline import registry as R  # noqa: E402
from axis.serve.app import create_app  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-bundle-test-"))
SITE = "mini-admin"
V_A = "mini-admin-20261029-d00a70-rev3"      # 체크인된 ACTIVE
V_B = "mini-admin-20261029-d00a70"           # 같은 사이트의 다른 버전(게시 대상)
TOKEN = "t" * 40
RESULTS: dict = {}
SECRET_Q = "비밀문의 홍길동 01012345678 주문 목록 보기"


def mk_maps(name: str) -> Path:
    root = TMP / name / "maps"
    shutil.copytree(ROOT / "maps" / SITE, root / SITE)
    assert R.read_active(root / SITE) == V_A
    return root


def test_missing_root():
    """리뷰 L6: 없는 지도 루트(경로 오타)는 시작 오류(예전 load_all과 같게)."""
    try:
        create_app(TMP / "no-such-maps", TMP / "x.db", reload_s=0)
        raise AssertionError("없는 루트로 시작함")
    except FileNotFoundError:
        pass


def snap(sm, state_id: str | None = None) -> dict:
    s = sm.gv.states[state_id] if state_id else next(x for x in sm.gv.state_list if x.entry)
    return {"url": "http://127.0.0.1:8000" + s.sample_urls[0], "ui": s.ui.model_dump(), "signature": s.signature.model_dump()}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_guide(c: TestClient, app, query: str = "주문 목록 보기") -> dict:
    sm = app.state.sites[SITE]
    r = c.post("/session", json={"site": SITE, "query": query, "current": snap(sm)})
    assert r.status_code == 200, r.text
    s = r.json()
    v = c.post("/session/check", json={"token": s["token"], "snapshot": snap(sm), "reason": "start"}).json()
    assert v["phase"] == "guide" and v["step"], v
    return {"token": s["token"], "sid": s["session_id"], "version": s["version_id"], "view": v}


def wait_for(fn, timeout=6.0, step=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(step)
    raise AssertionError("시간 안에 안 됨")


# ───────────────────────── lock ─────────────────────────
HOLD = "import sys,time; sys.path.insert(0, sys.argv[2]); from axis.pipeline.lock import FileLock; " \
       "FileLock(sys.argv[1], what='holder').acquire(); print('held', flush=True); time.sleep(60)"


def test_lock():
    p = TMP / "lock" / "run.lock"
    with LK.FileLock(p, what="a") as a:
        assert a.stale is None
        try:
            LK.FileLock(p).acquire()
            raise AssertionError("두 번째 잠금이 잡힘")
        except LK.Locked as e:
            assert e.holder.get("what") == "a" and e.holder.get("pid") == os.getpid(), e.holder
        assert LK.holder(p)["pid"] == os.getpid()
    assert LK.holder(p) is None                     # 정상 해제: 내용 비움
    # 다른 프로세스가 잡고 kill -9
    ch = subprocess.Popen([sys.executable, "-c", HOLD, str(p), str(ROOT)], stdout=subprocess.PIPE, text=True)
    assert ch.stdout.readline().strip() == "held"
    try:
        LK.FileLock(p).acquire()
        raise AssertionError("다른 프로세스 잠금이 안 막음")
    except LK.Locked as e:
        assert e.holder["pid"] == ch.pid
    assert LK.holder(p)["pid"] == ch.pid
    os.kill(ch.pid, signal.SIGKILL)
    ch.wait()
    assert LK.holder(p) is None                     # 죽은 pid는 잡은 것으로 안 봄
    with LK.FileLock(p, what="b") as b:             # 커널이 풀어 줌 → 바로 잡힘, 앞 프로세스 정보는 stale로
        assert b.stale and b.stale["pid"] == ch.pid, b.stale
    # CLI run: 같은 사이트 run이 돌고 있으면 아무것도 안 하고 4
    from axis.pipeline.cli import main as cli
    maps = mk_maps("lockcli")
    with LK.run_lock(maps / SITE):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = cli(["run", "--site", SITE, "--out", str(maps), "--url", "http://127.0.0.1:9/", "--label", "none"])
    assert rc == 4 and "[skip]" in buf.getvalue(), (rc, buf.getvalue())
    assert not (maps / SITE / "pipeline" / "runs.jsonl").exists() and not (maps / ".staging").exists()
    RESULTS["lock"] = {"stale_pid_reported": True, "cli_locked_rc": rc}


# ───────────────────────── hot swap ─────────────────────────
def test_hotswap():
    maps = mk_maps("hotswap")
    sdir = maps / SITE
    db = TMP / "hotswap" / "axis.db"
    app = create_app(maps, db, reload_s=0.2)
    served = lambda c: c.get("/maps").json()[SITE]["version_id"]  # noqa: E731
    with TestClient(app) as c:
        a = start_guide(c, app)
        assert a["version"] == V_A
        R.publish(sdir, V_B, reason="test hot swap")                       # 디스크 ACTIVE만 바꿈(재시작 없음)
        t0 = time.time()
        wait_for(lambda: served(c) == V_B)
        swap_s = round(time.time() - t0, 2)
        b = start_guide(c, app)
        assert b["version"] == V_B, b["version"]
        # A는 옛 버전으로 계속: 상태 조회, 화면 보고, drift
        st = c.post("/session/state", json={"token": a["token"]}).json()
        assert st["result"]["version_id"] == V_A and st["phase"] == "guide", st
        sm_a = app.state.sessions.items[a["sid"]].sm
        assert sm_a.gv.manifest.version_id == V_A and app.state.sites[SITE].gv.manifest.version_id == V_B
        chk = c.post("/session/check", json={"token": a["token"], "snapshot": snap(sm_a), "reason": "dom"}).json()
        assert chk["phase"] in ("guide", "confirm") and chk["decision"] == "stay", chk
        for s in (a, b):
            step = s["view"]["step"]
            r = c.post("/telemetry/drift", json={"token": s["token"], "kind": "locator_miss", "state_id": step["src"],
                                                 "action_id": step["action_id"], "recovered": False})
            assert r.status_code == 200, r.text
        assert app.state.sessions.pinned() == {(SITE, V_A): 1, (SITE, V_B): 1}
        # rollback: 새 세션은 다시 A 버전, B는 B 버전 그대로
        R.rollback(sdir, reason="test rollback")
        wait_for(lambda: served(c) == V_A)
        cc = start_guide(c, app)
        assert cc["version"] == V_A
        st_b = c.post("/session/state", json={"token": b["token"]}).json()
        assert st_b["result"]["version_id"] == V_B
        r = c.post("/telemetry/drift", json={"token": cc["token"], "kind": "locator_miss",
                                             "state_id": cc["view"]["step"]["src"], "action_id": cc["view"]["step"]["action_id"]})
        assert r.status_code == 200
        c.post("/session/end", json={"token": b["token"]})
        assert (SITE, V_B) not in app.state.sessions.pinned()     # B가 끝나면 B 버전 지도 참조가 사라짐
        # 깨진 ACTIVE: 옛 지도 유지, readyz는 오류를 보여 줌
        (sdir / "ACTIVE").write_text("mini-admin-no-such-version\n")
        wait_for(lambda: SITE in c.get("/readyz").json()["map_errors"])
        rz = c.get("/readyz")
        assert rz.status_code == 200 and served(c) == V_A, rz.json()
        R._write_active(sdir, V_A)
        wait_for(lambda: SITE not in c.get("/readyz").json()["map_errors"])
    con = sqlite3.connect(db)
    rows = dict(con.execute("SELECT session_id, version_id FROM drift_events").fetchall())
    sess = dict(con.execute("SELECT session_id, version_id FROM sessions").fetchall())
    con.close()
    assert rows == {a["sid"]: V_A, b["sid"]: V_B, cc["sid"]: V_A}, rows
    assert sess[a["sid"]] == V_A and sess[b["sid"]] == V_B and sess[cc["sid"]] == V_A
    RESULTS["hotswap"] = {"swap_s(reload 0.2s)": swap_s, "drift_versions": sorted(set(rows.values())),
                          "swaps": app.state.sites.swaps[-2:]}


# ───────────────────────── restore + key rotation ─────────────────────────
def test_restore_and_rotation():
    from axis.bundle import keys as K
    from axis.serve.session import Sessions
    from axis.serve.session_store import SessionStore
    maps = mk_maps("restore")
    d = TMP / "restore"
    kf, store = d / "session.key", d / "sessions.db"

    def boot():
        keys = K.load_keys(kf)
        ss = Sessions(key=keys[0], old_keys=tuple(keys[1:]), store=SessionStore(store))
        app = create_app(maps, d / "axis.db", sessions=ss, reload_s=0)
        res = ss.restore(app.state.sites.version)
        return app, res

    app1, _ = boot()
    assert oct(kf.stat().st_mode & 0o777) == "0o600" and oct(store.stat().st_mode & 0o777) == "0o600"
    with TestClient(app1) as c:
        a = start_guide(c, app1)
        R.publish(maps / SITE, V_B, reason="publish before restart")      # 재시작 뒤 ACTIVE는 B, 세션 A는 A 버전
    app2, res = boot()
    assert res == {"restored": 1, "dropped": 0}, res
    with TestClient(app2) as c:
        assert c.get("/maps").json()[SITE]["version_id"] == V_B
        st = c.post("/session/state", json={"token": a["token"]})
        assert st.status_code == 200, st.text
        st = st.json()
        assert st["result"]["version_id"] == V_A and st["pos"] == a["view"]["pos"] and st["phase"] == "guide", st
        g = app2.state.sessions.items[a["sid"]]
        assert g.sm.gv.manifest.version_id == V_A
        chk = c.post("/session/check", json={"token": a["token"], "snapshot": snap(g.sm), "reason": "dom"})
        assert chk.status_code == 200 and chk.json()["decision"] == "stay"
    # 리뷰 L5: 끝난 세션은 늦게 온 save로 되살아나지 않음
    g_end = app2.state.sessions.items[a["sid"]]
    app2.state.sessions.drop(a["sid"])
    app2.state.sessions.save(g_end)
    assert app2.state.sessions.store.count() == 0
    app2.state.sessions.items[a["sid"]] = g_end                        # 아래 키 돌려 쓰기 검사를 위해 다시 넣고 저장
    app2.state.sessions.save(g_end)
    K.rotate(kf)                                                       # 새 키 + 옛 키 하나 유지
    assert len(K.load_keys(kf)) == 2
    app3, res3 = boot()
    with TestClient(app3) as c:
        assert c.post("/session/state", json={"token": a["token"]}).status_code == 200   # 옛 키로 서명된 토큰 그대로
        new = c.post("/session", json={"site": SITE, "query": "설정 바꾸기"}).json()
        assert app3.state.sessions.sid_of(new["token"]) and new["token"].split(".")[2] == app3.state.sessions._mac(new["session_id"], K.load_keys(kf)[0])
    K.rotate(kf, drop_old=True)
    app4, res4 = boot()
    with TestClient(app4) as c:
        assert c.post("/session/state", json={"token": a["token"]}).status_code == 401  # 키가 샌 경우: 옛 토큰 전부 무효
    RESULTS["restore"] = {"after_restart": res, "rotation": "old key kept → 200, --drop-old → 401"}


# ───────────────────────── admin ─────────────────────────
def admin_setup(name: str, scheduler=None):
    from axis.bundle.admin import create_admin_app
    maps = mk_maps(name)
    app = create_app(maps, TMP / name / "axis.db", reload_s=0)
    adm = create_admin_app(token=TOKEN, maps_root=maps, live=app.state.sites, sessions=app.state.sessions,
                           db_path=TMP / name / "axis.db", scheduler=scheduler, hosts=("localhost", "127.0.0.1", "testserver"))
    return maps, app, adm


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_admin():
    from axis.bundle.admin import token_ok
    from axis.bundle.config import from_env
    from axis.bundle.scheduler import Scheduler
    assert from_env({"AXIS_DATA_DIR": str(TMP / "cfg")}).admin is False                # 기본 꺼짐
    pub = create_app(mk_maps("admin-pub"), TMP / "admin-pub" / "axis.db", reload_s=0)
    with TestClient(pub) as c:
        assert c.get("/admin/sites").status_code == 404                                # 공개 앱에는 관리 경로가 없음
    assert token_ok(TOKEN, TOKEN) and not token_ok(TOKEN[:-1], TOKEN) and not token_ok("", TOKEN)
    try:
        from axis.bundle.admin import create_admin_app
        create_admin_app(token="short", maps_root=TMP, live=None, sessions=None, db_path=TMP / "x.db")
        raise AssertionError("짧은 토큰을 받음")
    except ValueError:
        pass
    maps, app, adm = admin_setup("admin")
    out = {}
    with TestClient(adm) as a:
        out["no_token"] = a.get("/admin/sites").status_code
        out["wrong_token"] = a.get("/admin/sites", headers={"Authorization": "Bearer " + "x" * 40}).status_code
        out["origin"] = a.get("/admin/sites", headers={**AUTH, "Origin": "http://127.0.0.1:8000"}).status_code
        out["host"] = a.get("/admin/sites", headers={**AUTH, "Host": "evil.example"}).status_code
        pre = a.options("/admin/sites", headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "GET"})
        out["cors_header"] = pre.headers.get("access-control-allow-origin")
        out["form_post"] = a.post("/admin/rollback", content=b"site=mini-admin", headers={**AUTH, "content-type":
                                                                                            "application/x-www-form-urlencoded"}).status_code
        r = a.get("/admin/sites", headers=AUTH)
        assert r.status_code == 200, r.text
        site = next(s for s in r.json()["sites"] if s["site"] == SITE)
        assert site["active"] == site["served"] == V_A and set(site["versions"]) == {V_A, V_B}, site
        out["bad_version"] = a.post("/admin/publish", json={"site": SITE, "version": "../etc"}, headers=AUTH).status_code
        out["unknown_version"] = a.post("/admin/publish", json={"site": SITE, "version": "mini-admin-x"}, headers=AUTH).status_code
        out["extra_field_url"] = a.post("/admin/publish", json={"site": SITE, "version": V_B, "url": "http://evil/"},
                                        headers=AUTH).status_code
        time.sleep(3)                                              # 관리 리스너 속도 제한(2/s, 버킷 10) 채우기
        r = a.post("/admin/publish", json={"site": SITE, "version": V_B}, headers=AUTH)
        out["publish_gate"] = r.status_code                       # V_B에는 replay 기록이 없음 → 게이트 실패
        assert r.status_code == 409 and any(not ch["ok"] for ch in r.json()["checks"]), r.json()
        r = a.post("/admin/publish", json={"site": SITE, "version": V_B, "force": True, "reason": "test"}, headers=AUTH)
        assert r.status_code == 200 and r.json()["served"][SITE] == V_B, r.json()     # 바로 hot swap(자동 확인 꺼짐)
        assert app.state.sites[SITE].gv.manifest.version_id == V_B and R.history(maps / SITE)[-1]["forced"] is True
    time.sleep(2)                                                  # 관리 리스너 속도 제한(2/s, 버킷 10) 비우기
    with TestClient(adm) as a:
        r = a.post("/admin/rollback", json={"site": SITE}, headers=AUTH)
        assert r.status_code == 200 and r.json()["served"][SITE] == V_A, r.json()
        out["run_no_scheduler"] = a.post("/admin/run?site=mini-admin", json={}, headers=AUTH).status_code
        dr = a.get("/admin/drift?site=mini-admin&window_days=7", headers=AUTH)
        assert dr.status_code == 200 and dr.json()["active"] == V_A, dr.text
        out["drift_unknown_site"] = a.get("/admin/drift?site=nope", headers=AUTH).status_code
        out["unmanaged_rollback"] = a.post("/admin/rollback", json={"site": "nope"}, headers=AUTH).status_code
    # 인증 실패 5번 → 맞는 토큰도 429
    _, _, adm2 = admin_setup("admin2")
    with TestClient(adm2) as a:
        codes = [a.get("/admin/sites", headers={"Authorization": f"Bearer wrong{i}"}).status_code for i in range(5)]
        out["after_5_fails_right_token"] = a.get("/admin/sites", headers=AUTH).status_code
        assert codes == [401] * 5, codes
    # 속도 제한(버킷 10)
    _, _, adm3 = admin_setup("admin3")
    with TestClient(adm3) as a:
        codes = [a.get("/admin/sites", headers=AUTH).status_code for _ in range(14)]
        out["rate_limit"] = codes.count(429)
    # /admin/run: 사이트는 pipeline.json 허용 목록에서만. URL을 넘길 길이 없음
    maps4 = mk_maps("admin4")
    (maps4 / SITE / "pipeline.json").write_text(json.dumps({"url": "http://127.0.0.1:9/"}))
    shutil.copytree(maps4 / SITE, maps4 / "realsite")
    (maps4 / "realsite" / "pipeline.json").write_text(json.dumps({"url": "https://www.example.com/",
                                                                  "builder_args": ["--delay-ms", "1000", "--max-page-loads", "50"],
                                                                  "gate": {"replay": {"delay_ms": 1000}}}))
    sch = Scheduler(maps4, tick_s=3600)                            # 시작 안 함(큐만)
    app4 = create_app(maps4, TMP / "admin4" / "axis.db", reload_s=0)
    from axis.bundle.admin import create_admin_app
    adm4 = create_admin_app(token=TOKEN, maps_root=maps4, live=app4.state.sites, sessions=app4.state.sessions,
                            db_path=TMP / "admin4" / "axis.db", scheduler=sch, hosts=("testserver",))
    with TestClient(adm4) as a:
        out["run_real_not_allowlisted"] = a.post("/admin/run?site=realsite", json={}, headers=AUTH).status_code
        out["run_unknown"] = a.post("/admin/run?site=nope", json={}, headers=AUTH).status_code
        out["run_bad_name"] = a.post("/admin/run?site=../x", json={}, headers=AUTH).status_code
        r = a.post("/admin/run?site=mini-admin&url=https://evil.example/", json={"url": "https://evil.example/"}, headers=AUTH)
        out["run_loopback"] = r.status_code
        out["run_again"] = a.post("/admin/run?site=mini-admin", json={}, headers=AUTH).status_code
        sites = a.get("/admin/sites", headers=AUTH).json()
    assert sch.q.qsize() == 1 and sch.q.queue[0] == (SITE, "admin")
    real = next(s for s in sites["sites"] if s["site"] == "realsite")["scheduler"]
    assert real["allowed"] is False and "허용 목록" in real["why_not"], real
    expect = {"no_token": 401, "wrong_token": 401, "origin": 403, "host": 400, "cors_header": None, "form_post": 415,
              "bad_version": 422, "unknown_version": 404, "extra_field_url": 422, "publish_gate": 409,
              "run_no_scheduler": 409, "drift_unknown_site": 404, "unmanaged_rollback": 404, "after_5_fails_right_token": 429,
              "run_real_not_allowlisted": 403, "run_unknown": 403, "run_bad_name": 422, "run_loopback": 202, "run_again": 409}
    bad = {k: (out.get(k), v) for k, v in expect.items() if out.get(k) != v}
    assert not bad, bad
    assert out["rate_limit"] >= 3, out
    RESULTS["admin"] = out


# ───────────────────────── host / xff / health ─────────────────────────
def test_host_allowlist():
    app = create_app(mk_maps("host"), TMP / "host" / "axis.db", reload_s=0, allowed_hosts=["127.0.0.1", "localhost", "::1"])
    out = {}
    with TestClient(app, base_url="http://localhost:8765") as c:
        for h in ("localhost:8765", "127.0.0.1", "[::1]:8765", "LOCALHOST", "evil.example", "localhost.evil.example",
                  "127.0.0.1.nip.io:8765", "", "evil.example:8765"):
            out[h or "(empty)"] = c.get("/healthz", headers={"host": h}).status_code
        pre = c.options("/session", headers={"host": "evil.example", "origin": "http://127.0.0.1:8000",
                                             "access-control-request-method": "POST"})
        out["preflight_evil_host"] = pre.status_code
    expect = {"localhost:8765": 200, "127.0.0.1": 200, "[::1]:8765": 200, "LOCALHOST": 200, "evil.example": 400,
              "localhost.evil.example": 400, "127.0.0.1.nip.io:8765": 400, "(empty)": 400, "evil.example:8765": 400,
              "preflight_evil_host": 400}
    assert out == expect, out
    # 목록 없음 = 예전 동작(검사 안 함)
    with TestClient(create_app(mk_maps("host2"), TMP / "host2" / "axis.db", reload_s=0)) as c:
        assert c.get("/healthz", headers={"host": "evil.example"}).status_code == 200
    RESULTS["host"] = out


def serve_thread(app):
    import uvicorn
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", proxy_headers=False))   # 번들과 같게(unit.py)
    threading.Thread(target=srv.run, daemon=True).start()
    wait_for(lambda: srv.started, 10, 0.05)
    return srv, port


def get(port: int, path: str, headers: dict | None = None) -> int:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_xff():
    from axis.serve.limits import client_ip, parse_nets
    T = parse_nets(["127.0.0.1/32"])
    sc = lambda peer, *xff: {"client": (peer, 1), "headers": [(b"x-forwarded-for", x.encode()) for x in xff]}  # noqa: E731
    units = {"hops0": client_ip(sc("127.0.0.1", "1.1.1.1"), 0, T), "hops1": client_ip(sc("127.0.0.1", "6.6.6.6, 1.1.1.1"), 1, T),
             "hops2": client_ip(sc("127.0.0.1", "6.6.6.6, 1.1.1.1, 10.0.0.2"), 2, T),
             "two_headers": client_ip(sc("127.0.0.1", "6.6.6.6", "1.1.1.1"), 1, T),
             "short": client_ip(sc("127.0.0.1", "1.1.1.1"), 2, T), "garbage": client_ip(sc("127.0.0.1", "nope"), 1, T),
             "untrusted_peer": client_ip(sc("9.9.9.9", "1.1.1.1"), 1, T), "ipv6": client_ip(sc("127.0.0.1", "::ffff:1.2.3.4"), 1, T)}
    assert units == {"hops0": "127.0.0.1", "hops1": "1.1.1.1", "hops2": "1.1.1.1", "two_headers": "1.1.1.1",
                     "short": "127.0.0.1", "garbage": "127.0.0.1", "untrusted_peer": "9.9.9.9", "ipv6": "::ffff:1.2.3.4"}, units
    out = {}
    maps = mk_maps("xff")
    # (1) hops=0: XFF를 바꿔도 같은 버킷(소켓 주소 127.0.0.1)
    srv, port = serve_thread(create_app(maps, TMP / "xff" / "a.db", rate=0.001, burst=3, reload_s=0))
    out["hops0_rotating_xff"] = [get(port, "/healthz", {"X-Forwarded-For": f"10.0.0.{i}"}) for i in range(5)]
    srv.should_exit = True
    # (2) hops=1, 프록시 = 127.0.0.1: 오른쪽 값이 클라이언트. 왼쪽을 바꾸는 위조로는 새 버킷을 못 받음
    srv, port = serve_thread(create_app(maps, TMP / "xff" / "b.db", rate=0.001, burst=3, reload_s=0, proxy_hops=1,
                                        trusted_proxies=("127.0.0.1/32",)))
    out["hops1_spoof_left"] = [get(port, "/healthz", {"X-Forwarded-For": f"6.6.6.{i}, 1.1.1.1"}) for i in range(5)]
    out["hops1_other_client"] = get(port, "/healthz", {"X-Forwarded-For": "2.2.2.2"})
    srv.should_exit = True
    # (3) hops=1인데 상대 주소가 믿는 프록시가 아님: 헤더 무시
    srv, port = serve_thread(create_app(maps, TMP / "xff" / "c.db", rate=0.001, burst=3, reload_s=0, proxy_hops=1,
                                        trusted_proxies=("10.0.0.0/8",)))
    out["untrusted_rotating_right"] = [get(port, "/healthz", {"X-Forwarded-For": f"5.5.5.{i}"}) for i in range(5)]
    srv.should_exit = True
    assert out["hops0_rotating_xff"] == [200, 200, 200, 429, 429], out
    assert out["hops1_spoof_left"] == [200, 200, 200, 429, 429] and out["hops1_other_client"] == 200, out
    assert out["untrusted_rotating_right"] == [200, 200, 200, 429, 429], out
    RESULTS["xff"] = {**out, "units": "ok"}


def test_health():
    maps = mk_maps("health")
    db = TMP / "health" / "axis.db"
    app = create_app(maps, db, reload_s=0)
    app.state.ready_ttl_s = 0                                      # DB 검사 캐시(기본 5초) 끄고 바로 보기
    with TestClient(app) as c:
        assert c.get("/healthz").json() == {"ok": True}
        r = c.get("/readyz")
        assert r.status_code == 200 and r.json()["checks"]["db"]["ok"], r.json()
        os.chmod(db, 0o444)
        os.chmod(db.parent, 0o555)
        try:
            app.state.events.conn.close()                         # 열린 쓰기 연결 대신 읽기 전용 파일로 다시 연결
            app.state.events.conn = sqlite3.connect(db, check_same_thread=False)
            r2 = c.get("/readyz")
        finally:
            os.chmod(db.parent, 0o755)
            os.chmod(db, 0o644)
        assert r2.status_code == 503 and not r2.json()["checks"]["db"]["ok"], r2.json()
        assert c.get("/healthz").status_code == 200                # 살아 있음은 그대로
    empty = TMP / "health-empty" / "maps"
    empty.mkdir(parents=True)
    with TestClient(create_app(empty, TMP / "health-empty" / "axis.db", reload_s=0)) as c:
        r3 = c.get("/readyz")
        assert r3.status_code == 503 and not r3.json()["checks"]["maps"]["ok"]
    RESULTS["health"] = {"ready": 200, "db_readonly": r2.status_code, "no_maps": r3.status_code}


# ───────────────────────── no text logging ─────────────────────────
def test_no_text_logging():
    from axis.serve.session import Sessions
    from axis.serve.session_store import SessionStore
    maps = mk_maps("notext")
    db, store = TMP / "notext" / "axis.db", TMP / "notext" / "sessions.db"
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    lg = logging.getLogger("axis.serve")
    lg.addHandler(h)
    lg.setLevel(logging.INFO)
    secrets_ = ["홍길동", "01012345678", "Delete order 홍", "secret-token-in-url", "비밀문의"]
    try:
        app = create_app(maps, db, reload_s=0, store_text=False, sessions=Sessions(store=SessionStore(store)))
        with TestClient(app) as c:
            a = start_guide(c, app, SECRET_Q)
            step = a["view"]["step"]
            ev = c.post("/session/event", json={"token": a["token"], "step": {"action_id": step["action_id"], "user_did": "followed"},
                                                "note": {"plan_step": 0, "decision": "stay", "reason": "dom",
                                                         "name": "Delete order 홍길동", "url": "http://x/?q=secret-token-in-url",
                                                         "decision2": "홍길동"}})
            assert ev.status_code == 200
            c.post("/session/event", json={"token": a["token"], "step": {}, "note": {"reason": "홍길동 01012345678"}})
            assert c.post("/telemetry/drift", json={"token": a["token"], "kind": "locator_miss", "state_id": step["src"],
                                                    "action_id": step["action_id"]}).status_code == 200
            live_has_query = SECRET_Q.encode() in (store.read_bytes() + (store.parent / "sessions.db-wal").read_bytes()
                                                    if (store.parent / "sessions.db-wal").exists() else store.read_bytes())
            c.post("/session/end", json={"token": a["token"]})
            left = app.state.sessions.store.count()
    finally:
        lg.removeHandler(h)
    con = sqlite3.connect(db)
    q = con.execute("SELECT query FROM sessions").fetchall()
    notes = [json.loads(n) if n else {} for (n,) in con.execute("SELECT note FROM step_events").fetchall()]
    dump = "\n".join(con.iterdump())
    con.close()
    logs = buf.getvalue()
    assert q == [("",)], q
    allowed = {"event", "plan_step", "n_steps", "reason", "decision", "n_candidates", "chosen", "from_entry"}
    assert all(set(n) <= allowed for n in notes), notes
    leaks = [s for s in secrets_ if s in dump or s in logs or s in json.dumps(notes, ensure_ascii=False)]
    assert not leaks, leaks
    assert "plan site=mini-admin q=<" in logs, logs[-500:]
    assert live_has_query and left == 0                     # 세션 저장소는 살아 있는 동안만(끝나면 지움, 문서화한 대로)
    # 기본(store_text=True)은 예전 그대로(평가/데모 서버)
    app2 = create_app(maps, TMP / "notext" / "b.db", reload_s=0)
    with TestClient(app2) as c:
        start_guide(c, app2, SECRET_Q)
    con = sqlite3.connect(TMP / "notext" / "b.db")
    assert con.execute("SELECT query FROM sessions").fetchone()[0] == SECRET_Q
    con.close()
    # prune: 보존 기간 지난 행만
    from axis.serve.events import prune
    con = sqlite3.connect(db)
    con.execute("UPDATE sessions SET started_at='2020-01-01T00:00:00Z'")
    con.execute("UPDATE drift_events SET ts='2020-01-01T00:00:00+00:00'")
    con.commit()
    n = prune(con, 30)
    con.close()
    assert n["sessions"] == 1 and n["step_events"] >= 3 and n["drift_events"] == 1, n
    RESULTS["notext"] = {"sessions.query": "", "note_keys": sorted({k for x in notes for k in x}), "leaks": leaks,
                         "prune": n}


# ───────────────────────── scheduler ─────────────────────────
def test_scheduler_rules():
    from axis.bundle.scheduler import Scheduler, check_site, cron_match
    D = datetime
    cron = {("0 4 * * 1", D(2026, 11, 9, 4, 0)): True, ("0 4 * * 1", D(2026, 11, 9, 4, 1)): False,
            ("0 4 * * 1", D(2026, 11, 8, 4, 0)): False, ("*/15 * * * *", D(2026, 11, 8, 3, 45)): True,
            ("*/15 * * * *", D(2026, 11, 8, 3, 46)): False, ("0 0 * * 0", D(2026, 11, 8, 0, 0)): True,
            ("0 0 * * 7", D(2026, 11, 8, 0, 0)): True, ("0 0 1 * 1", D(2026, 11, 9, 0, 0)): True,
            ("0 0 1 * 1", D(2026, 11, 1, 0, 0)): True, ("0 0 1 * 1", D(2026, 11, 3, 0, 0)): False,
            ("30 2-4 * * 1-5", D(2026, 11, 10, 3, 30)): True, ("30 2-4 * * 1-5", D(2026, 11, 14, 3, 30)): False}
    bad = {k: v for k, v in cron.items() if cron_match(*k) != v}
    assert not bad, bad
    root = TMP / "sched" / "maps"

    def site(name, cfg):
        (root / name).mkdir(parents=True, exist_ok=True)
        (root / name / "pipeline.json").write_text(json.dumps(cfg))
    good_real = {"url": "https://www.gov.uk/", "builder_args": ["--depth", "1", "--delay-ms", "1000", "--max-page-loads", "80"],
                 "gate": {"replay": {"delay_ms": 1000}}}
    site("local", {"url": "http://127.0.0.1:8000/", "builder_args": ["--safe-forms", "--delay-ms", "0"]})
    site("real-ok", good_real)
    site("real-slow", {**good_real, "builder_args": ["--delay-ms", "300", "--max-page-loads", "80"]})
    site("real-forms", {**good_real, "builder_args": good_real["builder_args"] + ["--explore-search"]})
    site("real-abbrev", {**good_real, "builder_args": good_real["builder_args"] + ["--ignore"]})
    site("real-robots", {**good_real, "builder_args": good_real["builder_args"] + ["--ignore-robots"]})
    site("real-noload", {**good_real, "builder_args": ["--delay-ms", "1000"]})
    site("real-replay", {**good_real, "gate": {"replay": {"delay_ms": 0}}})
    site("real-login", {**good_real, "builder_args": good_real["builder_args"] + ["--account-role", "member"]})
    site("ftp", {"url": "file:///etc/passwd"})
    # 리뷰 M1: 빌더 argparse 줄임말/마지막 값으로 규칙 피하기(빌더 자신의 해석기로 막음)
    for i, extra in enumerate((["--delay", "0"], ["--max-page", "99999"], ["--account", "admin"], ["--ig"], ["--sa"], ["--ex"],
                               ["--head"], ["--no-such-flag"])):
        site(f"abbr{i}", {**good_real, "builder_args": good_real["builder_args"] + extra})
    site("stopped", good_real)
    gd = root / "stopped" / "pipeline" / "guard"
    gd.mkdir(parents=True)
    (gd / "ledger-sched-x.jsonl").write_text(json.dumps({"ts": 1, "kind": "stop", "reason": "HTTP 429"}) + "\n")
    allow = ["https://www.gov.uk"]
    res = {s: check_site(root, s, allow, 150) for s in ("local", "real-ok", "real-slow", "real-forms", "real-abbrev",
                                                         "real-robots", "real-noload", "real-replay", "real-login", "ftp",
                                                         "stopped", "missing")}
    abbr = {i: check_site(root, f"abbr{i}", allow, 150) for i in range(8)}
    assert not any(r["ok"] for r in abbr.values()), {i: r["why"] for i, r in abbr.items()}
    oks = {s: r["ok"] for s, r in res.items()}
    assert oks == {"local": True, "real-ok": True, "real-slow": False, "real-forms": False, "real-abbrev": False,
                   "real-robots": False, "real-noload": False, "real-replay": False, "real-login": False, "ftp": False,
                   "stopped": False, "missing": False}, {s: (r["ok"], r["why"]) for s, r in res.items()}
    assert check_site(root, "real-ok", [], 150)["ok"] is False          # 허용 목록에 없으면(기본) 실사이트 안 됨
    assert "429" in res["stopped"]["why"]
    # tick: 같은 분 한 번만, enqueue 중복 거부
    sch = Scheduler(root, sites=["local"], tick_s=3600)
    (root / "local" / "pipeline.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/",
                                                              "schedule": {"cadence": "cron", "cron": "* * * * *"}}))
    now = datetime.now()
    assert sch.tick(now) == ["local"] and sch.tick(now) == [] and sch.q.qsize() == 1
    assert sch.enqueue("local", "admin") == (False, "이미 큐에 있거나 실행 중")
    assert sch.enqueue("real-ok", "admin")[0] is False                 # sites 목록 밖
    # 실사이트 작업 환경: siteguard live 설정(상한, 1초)
    from axis.bundle.scheduler import guard_config
    g = json.loads(guard_config(root, "real-ok", "https://www.gov.uk/", 80, "t1").read_text())
    assert g["mode"] == "live" and g["cap"] == 80 and g["delay_ms"] >= 1000 and g["host"] == "www.gov.uk"
    # 시간 상한: 가짜 python(잠만 잠) → 프로세스 묶음 kill
    fake = TMP / "sched" / "fakepy"
    fake.write_text("#!/bin/sh\nsleep 30\n")
    fake.chmod(0o755)
    sch2 = Scheduler(root, sites=["local"], max_run_s=1, python=str(fake))
    t0 = time.time()
    row = sch2.run_job("local", "test")
    assert row["outcome"] == "timeout_killed" and time.time() - t0 < 10, row
    # 잠금: 다른 프로세스가 run 중이면 enqueue 거부, 자식은 4(locked)
    sch3 = Scheduler(root, sites=["local"])
    with LK.run_lock(root / "local"):
        ok, why = sch3.enqueue("local", "admin")
        assert not ok and "run 중" in why, why
        row = sch3.run_job("local", "test")
    assert row["outcome"] == "locked" and row["rc"] == 4, row
    # 리뷰 M2: 다른 호스트(옛 컨테이너)가 놓지 않고 죽은 잠금 기록은 flock이 비어 있으면 막지 않음
    lp = LK.run_lock_path(root / "local")
    lp.write_text(json.dumps({"pid": 4242, "host": "old-container", "what": "pipeline run local"}))
    sch4 = Scheduler(root, sites=["local"])
    assert sch4.enqueue("local", "admin") == (True, "queued")
    jl = [json.loads(x) for x in (root / "local" / "pipeline" / "scheduler.jsonl").read_text().splitlines()]
    assert [r["outcome"] for r in jl] == ["timeout_killed", "locked"], jl
    RESULTS["sched"] = {"cron_cases": len(cron), "allow": {s: r["why"] or "ok" for s, r in res.items()},
                        "abbrev_refused": {i: r["why"] for i, r in abbr.items()},
                        "timeout_kill_s": round(time.time() - t0, 1)}


# ───────────────────────── e2e: 관리 → 스케줄러 → 파이프라인 → hot swap ─────────────────────────
def test_e2e_admin_run_publishes():
    from axis.bundle.config import from_env
    from axis.bundle.unit import Unit, browser_available
    from tests.fixtures import mini_admin
    ok, why = browser_available()
    assert ok, why
    srv, origin = mini_admin.serve(0)
    d = TMP / "e2e"
    maps = d / "maps"
    (maps / SITE).mkdir(parents=True)
    (maps / SITE / "pipeline.json").write_text(json.dumps({
        "url": origin + "/", "labels": ["heuristic", "none"],   # none: axis/label/specs/mini-admin.json(depth 2 상태) 자동 추가 안 함
        "builder_args": ["--depth", "1", "--loads", "2", "--delay-ms", "0", "--quiet"],
        "gate": {"replay": {"top_n": 2, "delay_ms": 0}}}))
    port, aport = free_port(), free_port()
    env = {"AXIS_DATA_DIR": str(d / "data"), "AXIS_MAPS": str(maps), "AXIS_PORT": str(port),
           "AXIS_ADMIN": "1", "AXIS_ADMIN_TOKEN": TOKEN, "AXIS_ADMIN_BIND": f"127.0.0.1:{aport}", "AXIS_SCHEDULER": "1",
           "AXIS_TICK_S": "3600", "AXIS_RELOAD_S": "60", "AXIS_MAX_RUN_S": "300"}
    unit = Unit(from_env(env), env).prepare().start_background()
    try:
        assert len(unit.app.state.sites) == 0
        assert get(port, "/readyz") == 503                       # 지도가 아직 없음
        req = urllib.request.Request(f"http://127.0.0.1:{aport}/admin/run?site={SITE}", data=b"{}", method="POST",
                                     headers={**AUTH, "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 202
        t0 = time.time()
        row = wait_for(lambda: unit.scheduler.last.get(SITE), timeout=280, step=1)
        wall = round(time.time() - t0, 1)
        assert row["outcome"] == "published", row
        vid = R.read_active(maps / SITE)
        assert unit.app.state.sites[SITE].gv.manifest.version_id == vid            # on_done refresh(60초 주기를 안 기다림)
        assert get(port, "/readyz") == 200
        assert mini_admin.dangerous_hits(srv) == []
        jl = (maps / SITE / "pipeline" / "scheduler.jsonl").read_text().splitlines()
        assert json.loads(jl[-1])["outcome"] == "published"
        assert R.history(maps / SITE)[-1]["by"].startswith("bundle-scheduler:admin")
        RESULTS["e2e"] = {"admin_run_to_served_s": wall, "version": vid, "states": len(unit.app.state.sites[SITE].gv.state_list)}
    finally:
        unit.stop()
        srv.shutdown()


def main() -> int:
    quick = "--quick" in sys.argv
    tests = [test_missing_root, test_lock, test_hotswap, test_restore_and_rotation, test_admin, test_host_allowlist, test_xff, test_health,
             test_no_text_logging, test_scheduler_rules] + ([] if quick else [test_e2e_admin_run_publishes])
    passed = 0
    for t in tests:
        print(f"- {t.__name__}", flush=True)
        t0 = time.time()
        try:
            t()
            passed += 1
            print(f"    ok ({time.time() - t0:.1f}s)", flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED", flush=True)
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
    print(f"\n{passed}/{len(tests)} passed (tmp: {TMP})")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
