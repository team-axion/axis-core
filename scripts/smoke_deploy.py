#!/usr/bin/env python3
"""배포 스모크 테스트: 번들(`python -m axis.bundle serve`)을 임시 폴더에 진짜 프로세스로 띄우고 배포에서 깨지기 쉬운 것을 차례로 본다.
docs/server-bundle.md §deploy. LLM 0, 실사이트 요청 0(--with-run도 번들 안의 로컬 데모 사이트만 빌드).

    python scripts/smoke_deploy.py                # 약 15초
    python scripts/smoke_deploy.py --with-run     # + 스케줄러: 관리 API run → 데모 사이트 빌드 → 게시 → hot swap (약 1분, chromium 필요)
    python scripts/smoke_deploy.py --url http://127.0.0.1:8765 --admin-url http://127.0.0.1:8766 --token-file secrets/admin_token
                                                  # 이미 떠 있는 번들(예: docker compose)에 대고(지도를 바꾸므로 시험용 배포에만)

차례: health(/healthz, /readyz) → 안내 한 번(/session → 시작 → /session/check) → publish + hot swap(옛 세션은 옛 버전, 새 세션은 새 버전,
drift 이벤트 버전) → rollback → CORS 거부/허용 → Host 거부 → 속도 제한 429 → 관리 인증 실패(없음/틀림/Origin, 5번 뒤 429) → SIGTERM 정상 종료.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

SITE = "mini-admin"
V_A, V_B = "mini-admin-20261029-d00a70-rev3", "mini-admin-20261029-d00a70"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(method: str, url: str, body=None, headers: dict | None = None) -> tuple[int, dict, dict]:
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("content-type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else {}), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), dict(e.headers)
        except ValueError:
            return e.code, {}, dict(e.headers)


def raw_host(port: int, host: str, path: str = "/healthz") -> int:
    """urllib은 Host를 고칠 수 없어서 소켓으로 직접."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        return int(s.recv(64).split()[1])


def snapshot(maps: Path, vid: str) -> dict:
    from axis.build._paths import models as M
    gv = M.load_version(maps / SITE / vid)
    s = next(x for x in gv.state_list if x.entry)
    return {"url": "http://127.0.0.1:8000" + s.sample_urls[0], "ui": s.ui.model_dump(), "signature": s.signature.model_dump()}


class Check:
    def __init__(self):
        self.rows, self.ok = [], True

    def __call__(self, name: str, cond: bool, detail=None):
        self.rows.append({"check": name, "ok": bool(cond), "detail": detail})
        self.ok &= bool(cond)
        print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f"  {detail}" if detail is not None else ""), flush=True)


def wait(fn, timeout=20.0, step=0.2):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = fn()
            if v:
                return v
        except OSError:
            pass
        time.sleep(step)
    return None


def start_unit(tmp: Path, with_run: bool) -> dict:
    maps = tmp / "maps"
    shutil.copytree(ROOT / "maps" / SITE, maps / SITE, ignore=shutil.ignore_patterns("pipeline"))
    port, aport = free_port(), free_port()
    token = secrets.token_urlsafe(32)
    tf = tmp / "admin_token"
    tf.write_text(token)
    tf.chmod(0o600)
    env = {**os.environ, "AXIS_DATA_DIR": str(tmp / "data"), "AXIS_MAPS": str(maps), "AXIS_PORT": str(port),
           "AXIS_PUBLIC_URL": f"http://127.0.0.1:{port}", "AXIS_ADMIN": "1", "AXIS_ADMIN_TOKEN_FILE": str(tf),
           "AXIS_ADMIN_BIND": f"127.0.0.1:{aport}", "AXIS_RATE": "5", "AXIS_BURST": "40", "AXIS_RELOAD_S": "0.5",
           "AXIS_CORS_LOCAL": "0", "AXIS_CORS_ORIGINS": "https://shop.example"}
    env.pop("AXIS_ADMIN_TOKEN", None)
    dport = None
    if with_run:
        dport = free_port()
        while any(free_port() == dport + i for i in range(4)):
            dport = free_port()
        env.update(AXIS_SCHEDULER="1", AXIS_TICK_S="3600", AXIS_DEMO_SITES="1", AXIS_DEMO_PORT=str(dport),
                   AXIS_MAX_RUN_S="300")
        site = maps / "mini-admin-live"
        site.mkdir(parents=True)
        (site / "pipeline.json").write_text(json.dumps({
            "url": f"http://127.0.0.1:{dport}/", "labels": ["heuristic", "none"],
            "builder_args": ["--depth", "1", "--loads", "2", "--delay-ms", "0", "--quiet"],
            "gate": {"replay": {"top_n": 2, "delay_ms": 0}}}))
    log = open(tmp / "serve.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "axis.bundle", "serve"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    return {"proc": p, "log": log, "maps": maps, "api": f"http://127.0.0.1:{port}", "port": port,
            "admin": f"http://127.0.0.1:{aport}", "token": token, "demo_port": dport}


def run(u: dict, with_run: bool, external: bool) -> Check:
    ck = Check()
    api, adm = u["api"], u["admin"]
    A = {"Authorization": f"Bearer {u['token']}"}
    up = wait(lambda: call("GET", api + "/healthz")[0] == 200, 40)
    ck("health: /healthz 200", bool(up))
    code, body, _ = call("GET", api + "/readyz")
    ck("health: /readyz 200 (지도 + DB)", code == 200, body.get("checks"))
    served = lambda: call("GET", api + "/maps")[1][SITE]["version_id"]  # noqa: E731
    v0 = served()
    other = V_B if v0 == V_A else V_A
    maps = u["maps"] if u["maps"] else ROOT / "maps"
    sn = snapshot(maps, v0)
    # 안내 한 번
    code, s1, _ = call("POST", api + "/session", {"site": SITE, "query": "주문 목록 보기", "current": sn})
    ck("guide: POST /session", code == 200 and s1.get("plan"), {"version": s1.get("version_id"), "steps": len((s1.get("plan") or {}).get("steps", []))})
    code, v1, _ = call("POST", api + "/session/check", {"token": s1["token"], "snapshot": sn, "reason": "start"})
    ck("guide: 시작 → phase guide, 첫 단계 locator", code == 200 and v1.get("phase") == "guide" and v1["step"]["locator"],
       {"decision": v1.get("decision"), "step": v1.get("step", {}).get("action_id")})
    # publish + hot swap
    code, pb, _ = call("POST", adm + "/admin/publish", {"site": SITE, "version": other, "force": True, "reason": "smoke"}, A)
    ck("publish: /admin/publish → 서버가 바로 새 버전", code == 200 and pb.get("served", {}).get(SITE) == other,
       {"code": code, "served": pb.get("served", {}).get(SITE)})
    code, s2, _ = call("POST", api + "/session", {"site": SITE, "query": "주문 목록 보기", "current": sn})
    ck("hot swap: 새 세션 = 새 버전", s2.get("version_id") == other, s2.get("version_id"))
    code, st1, _ = call("POST", api + "/session/state", {"token": s1["token"]})
    ck("hot swap: 안내 중이던 세션 = 옛 버전 그대로", code == 200 and st1["result"]["version_id"] == v0 and st1["phase"] == "guide",
       st1.get("result", {}).get("version_id"))
    code, c1, _ = call("POST", api + "/session/check", {"token": s1["token"], "snapshot": sn, "reason": "dom"})
    ck("hot swap: 옛 세션 화면 보고 계속 됨", code == 200 and c1.get("decision") == "stay", c1.get("decision"))
    step = v1["step"]
    code, _, _ = call("POST", api + "/telemetry/drift", {"token": s1["token"], "kind": "locator_miss", "state_id": step["src"],
                                                       "action_id": step["action_id"]})
    code_d, dr, _ = call("GET", adm + f"/admin/drift?site={SITE}&window_days=1", headers=A)
    ck("hot swap: drift 이벤트가 옛 세션 버전으로 기록", code == 200 and v0 in (dr.get("versions") or {}),
       sorted((dr.get("versions") or {}).keys()))
    # rollback
    code, rb, _ = call("POST", adm + "/admin/rollback", {"site": SITE}, A)
    ck("rollback: /admin/rollback → 서버가 바로 옛 버전", code == 200 and rb.get("served", {}).get(SITE) == v0,
       rb.get("served", {}).get(SITE))
    code, s3, _ = call("POST", api + "/session", {"site": SITE, "query": "설정 바꾸기"})
    ck("rollback: 새 세션 = 되돌린 버전", s3.get("version_id") == v0, s3.get("version_id"))
    code, st2, _ = call("POST", api + "/session/state", {"token": s2["token"]})
    ck("rollback: 그사이 세션은 자기 버전 그대로", st2.get("result", {}).get("version_id") == other)
    # CORS
    _, _, h = call("OPTIONS", api + "/session", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
                                                         "Access-Control-Request-Headers": "content-type"})
    ck("CORS: 목록 밖 출처는 허용 헤더 없음", "access-control-allow-origin" not in {k.lower() for k in h})
    if not external:
        _, _, h = call("OPTIONS", api + "/session", headers={"Origin": "https://shop.example", "Access-Control-Request-Method": "POST",
                                                             "Access-Control-Request-Headers": "content-type"})
        ck("CORS: 목록 안 출처는 허용", {k.lower(): v for k, v in h.items()}.get("access-control-allow-origin") == "https://shop.example")
    # Host
    ck("Host: 목록 밖 Host 400 (DNS rebinding)", raw_host(u["port"], "evil.example:8765") == 400)
    ck("Host: 127.0.0.1 200", raw_host(u["port"], f"127.0.0.1:{u['port']}") == 200)
    # 관리 인증 실패
    ck("admin: 토큰 없음 401", call("GET", adm + "/admin/sites")[0] == 401)
    ck("admin: Origin 붙은 요청(브라우저) 403", call("GET", adm + "/admin/sites", headers={**A, "Origin": "https://evil.example"})[0] == 403)
    ck("admin: URL을 줄 칸 없음(run은 사이트만, 모르는 사이트 거부)",
       call("POST", adm + "/admin/run?site=evil&url=https://evil.example/", {}, A)[0] in (403, 409))
    # 스케줄러(선택)
    if with_run:
        code, _, _ = call("POST", adm + "/admin/run?site=mini-admin-live", {}, A)
        ck("run: /admin/run 202", code == 202, code)
        t0 = time.time()
        got = wait(lambda: (call("GET", adm + "/admin/sites", headers=A)[1].get("scheduler") or {}).get("last", {}).get("mini-admin-live"),
                   300, 2)
        ck("run: 스케줄러 → pipeline run → published", bool(got) and got.get("outcome") == "published",
           {"outcome": (got or {}).get("outcome"), "wall_s": round(time.time() - t0, 1)})
        code, mp, _ = call("GET", api + "/maps")
        ck("run: 재시작 없이 새 사이트 지도를 씀", "mini-admin-live" in mp, (mp.get("mini-admin-live") or {}).get("version_id"))
    codes = [call("GET", adm + "/admin/sites", headers={"Authorization": f"Bearer wrong-{i}"})[0] for i in range(5)]
    # 앞의 '토큰 없음'도 실패 1번으로 센다 → 틀린 토큰 4번째(합계 5번)까지 401, 그다음부터 429
    ck("admin: 틀린 토큰 401, 실패 합계 5번째부터 429", codes[:4] == [401] * 4 and codes[4] == 429, codes)
    ck("admin: 실패 5번 뒤에는 맞는 토큰도 429", call("GET", adm + "/admin/sites", headers=A)[0] == 429)
    # 속도 제한(마지막: 이 IP 버킷을 비움)
    # 429가 나올 때까지 50개씩 동시에 보냄(최대 1000번, 30초). 떠 있는 배포(--url)는 버킷이 더 크고(기본 AXIS_BURST 100,
    # 이 스크립트가 띄울 때는 40) 한 번에 하나씩 보내면 원격 왕복 시간 동안 버킷이 다시 차서 429가 안 날 수 있다
    def one(_):
        try:
            return call("GET", api + "/maps")[0]
        except Exception:  # noqa: BLE001 연결 끊김 등은 0으로 센다
            return 0
    codes, t_end = [], time.time() + 30
    with ThreadPoolExecutor(max_workers=50) as pool:
        while len(codes) < 1000 and 429 not in codes and time.time() < t_end:
            codes += list(pool.map(one, range(50)))
    ck("rate limit: 같은 IP 폭주 → 429", 429 in codes, {"200": codes.count(200), "429": codes.count(429)})
    return ck


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--with-run", action="store_true")
    ap.add_argument("--url")
    ap.add_argument("--admin-url")
    ap.add_argument("--token-file")
    ap.add_argument("--keep", action="store_true", help="임시 폴더 남기기")
    a = ap.parse_args(argv)
    if a.url:
        u = {"api": a.url.rstrip("/"), "admin": a.admin_url.rstrip("/"), "token": Path(a.token_file).read_text().strip(),
             "port": int(a.url.rsplit(":", 1)[1].split("/")[0]), "maps": None}
        ck = run(u, False, True)
        print(json.dumps({"ok": ck.ok, "checks": ck.rows}, ensure_ascii=False, indent=1))
        return 0 if ck.ok else 1
    tmp = Path(tempfile.mkdtemp(prefix="axis-smoke-"))
    u = start_unit(tmp, a.with_run)
    t0 = time.time()
    try:
        ck = run(u, a.with_run, False)
    finally:
        u["proc"].send_signal(signal.SIGTERM)
        try:
            rc = u["proc"].wait(timeout=20)
        except subprocess.TimeoutExpired:
            u["proc"].kill()
            rc = "killed"
        u["log"].close()
    ck("SIGTERM → 정상 종료(rc 0)", rc == 0, rc)
    print(json.dumps({"ok": ck.ok, "wall_s": round(time.time() - t0, 1), "tmp": str(tmp), "checks": ck.rows},
                     ensure_ascii=False, indent=1))
    if ck.ok and not a.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("log:", tmp / "serve.log")
    return 0 if ck.ok else 1


if __name__ == "__main__":
    sys.exit(main())
