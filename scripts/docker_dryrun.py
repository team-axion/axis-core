#!/usr/bin/env python3
"""Dockerfile/compose 검사 + 이미지 안 모양 그대로 띄워 보기 (도커 없이). docs/server-bundle.md §deploy

    python scripts/docker_dryrun.py              # 정적 검사 + 시뮬레이션 실행(약 10초)
    python scripts/docker_dryrun.py --build      # 위에 더해 진짜 docker build(WITH_BROWSER=0) + 컨테이너 /healthz (도커 데몬 필요)

정적 검사
  1. .dockerignore를 도커 규칙(위에서 아래로, 마지막에 맞은 줄이 이김, !는 다시 넣기, 부모 폴더가 맞아도 맞음)으로 적용한 빌드 문맥
  2. COPY 원본이 전부 있고 문맥 안에 있음, 문맥에 비밀/상태/큰 결과물(.env, *.key, secrets/, axis.db, .venv, results/, slides/, report/)이 없음
  3. USER가 root가 아님, HEALTHCHECK 경로가 서버에 있음, ENTRYPOINT 모듈이 문맥 안에 있음
  4. requirements-bundle.txt ⊆ requirements.txt, 복사되는 .py의 import가 표준 라이브러리/문맥 안 모듈/requirements-bundle(+그 의존)로 풀림
     (아니면 함수 안 지연 import이고 기본 경로에서 안 쓰는 선택 기능이어야 함: fastembed)
  5. compose: 포트는 127.0.0.1에만, 비밀 값이 박혀 있지 않음, secret 파일이 git/문맥 밖, 브라우저 기본 끔, 관리 포트 8766은 127.0.0.1
시뮬레이션: 문맥 중 COPY되는 파일만 임시 /app으로 복사, Dockerfile ENV(/app, /data는 임시 경로로)로 `python -m axis.bundle serve`를
  띄운다(cwd = 임시 /app, 레포 코드 import 불가, requirements-bundle 밖 패키지 import 막음). /healthz, /readyz, 데모 사이트 위젯 태그,
  관리 401, 첫 시작 지도 복사(AXIS_SEED_MAPS), 세션 키 0600, SIGTERM 종료를 본다.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = (r"(^|/)\.env$", r"\.key$", r"\.pem$", r"(^|/)secrets/", r"(^|/)axis\.db$", r"(^|/)\.bundle-data/", r"(^|/)\.venv/",
             r"^results/", r"^slides/", r"^report/", r"(^|/)__pycache__/", r"\.lock$")
REQ_DEPS = {"fastapi": {"fastapi", "starlette", "anyio", "typing_extensions"}, "uvicorn": {"uvicorn", "h11", "click"},
            "pydantic": {"pydantic", "pydantic_core", "annotated_types"}, "playwright": {"playwright", "greenlet"},
            "networkx": {"networkx"}, "numpy": {"numpy"}}
OPTIONAL_LAZY = {"fastembed", "onnxruntime", "tools"}   # 선택 임베딩 검색(axis/serve/dense.py), 레포 전용 배포 검사(release.check_sync). 번들 기본 경로 아님


# ───────────── .dockerignore ─────────────
def _pat_re(p: str) -> re.Pattern:
    out, i = "", 0
    while i < len(p):
        if p.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif p[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif p[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(p[i]), i + 1
    return re.compile(out + r"\Z")


def load_ignore(path: Path) -> list[tuple[bool, re.Pattern, str]]:
    rules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        neg = line.startswith("!")
        p = line[1:] if neg else line
        p = os.path.normpath(p.strip("/")) if p not in ("*", "**") else p
        rules.append((neg, _pat_re(p), line))
    return rules


def ignored(rel: str, rules) -> bool:
    """도커 patternmatcher와 같은 뜻: 줄마다 파일 경로나 그 부모 폴더 경로에 맞으면 맞음, 마지막에 맞은 줄이 이김."""
    parts = rel.split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    out = False
    for neg, rx, _ in rules:
        if any(rx.match(x) for x in prefixes):
            out = not neg
    return out


def context_files(rules) -> list[str]:
    out = []
    for dp, dns, fns in os.walk(ROOT):
        rel_d = os.path.relpath(dp, ROOT)
        dns[:] = [d for d in dns if not (rel_d == "." and d == ".git")]
        for f in fns:
            rel = f if rel_d == "." else f"{rel_d}/{f}"
            if not ignored(rel, rules):
                out.append(rel)
    return sorted(out)


# ───────────── Dockerfile ─────────────
def parse_dockerfile(p: Path) -> dict:
    text = re.sub(r"\\\n", " ", p.read_text(encoding="utf-8"))
    d = {"copy": [], "env": {}, "user": None, "health": None, "entry": None, "args": {}, "expose": []}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        ins, _, rest = line.partition(" ")
        ins = ins.upper()
        if ins == "COPY":
            toks = [t for t in rest.split() if not t.startswith("--")]
            d["copy"].append((toks[:-1], toks[-1]))
        elif ins == "ENV":
            for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|\S+)", rest):
                d["env"][k] = v.strip('"')
        elif ins == "ARG":
            k, _, v = rest.partition("=")
            d["args"][k.strip()] = v.strip()
        elif ins == "USER":
            d["user"] = rest.strip()
        elif ins == "HEALTHCHECK":
            d["health"] = rest
        elif ins == "ENTRYPOINT":
            d["entry"] = json.loads(rest)
        elif ins == "EXPOSE":
            d["expose"] += rest.split()
    return d


def stdlib() -> set[str]:
    return set(sys.stdlib_module_names) | {"__future__"}


def import_check(files: list[str]) -> list[str]:
    """복사되는 .py의 최상위 import 이름이 풀리나. 모르는 것은 오류(선택 지연 import는 함수 안일 때만 허용)."""
    allowed = set().union(*REQ_DEPS.values())
    req = {re.split(r"[<>=\s#]", x)[0].strip().lower() for x in (ROOT / "requirements-bundle.txt").read_text().splitlines()
           if x.strip() and not x.startswith("#")}
    local = {"axis", "tests", "models", "stability"}            # schema/models.py, observer/stability.py는 _paths가 sys.path에 넣음
    errs = []
    for rel in files:
        if not rel.endswith(".py"):
            continue
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        nested = set()
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nested |= {id(n) for n in ast.walk(fn) if isinstance(n, (ast.Import, ast.ImportFrom))}
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                names = [a.name.split(".")[0] for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                names = [n.module.split(".")[0]]
            else:
                continue
            for nm in names:
                if nm in stdlib() or nm in local or nm in allowed:
                    continue
                if nm in OPTIONAL_LAZY and id(n) in nested:
                    continue
                errs.append(f"{rel}: import {nm} (requirements-bundle {sorted(req)} 밖)")
    return errs


# ───────────── compose ─────────────
def compose_check(p: Path) -> list[str]:
    import yaml
    c = yaml.safe_load(p.read_text(encoding="utf-8"))
    errs = []
    svc = c["services"]["axis"]
    for port in svc.get("ports", []):
        if not str(port).startswith("127.0.0.1:"):
            errs.append(f"compose 포트가 127.0.0.1에만 묶이지 않음: {port}")
    env = svc.get("environment", {})
    for k, v in env.items():
        if re.search(r"TOKEN|KEY|SECRET|PASSWORD", k) and not k.endswith("_FILE") and v and "${" not in str(v):
            errs.append(f"compose environment {k}에 값이 박혀 있음")
    if str(svc["build"]["args"].get("WITH_BROWSER")) != "${AXIS_WITH_BROWSER:-0}":
        errs.append("WITH_BROWSER 기본이 0이 아님")
    for name, s in (c.get("secrets") or {}).items():
        f = s.get("file", "")
        rel = os.path.normpath(f)
        gi = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT).returncode == 0
        if not gi:
            errs.append(f"secret 파일 {f}가 .gitignore에 안 걸림")
    if env.get("AXIS_DEMO_BIND") != "0.0.0.0" or env.get("AXIS_HOST", "0.0.0.0") != "0.0.0.0":
        errs.append("컨테이너 안 bind가 0.0.0.0이 아님(포트 공개가 안 됨)")
    return errs


# ───────────── 시뮬레이션 ─────────────
def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http(url: str, headers: dict | None = None) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=5) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


BOOT = """import sys, runpy
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in %r:
            raise ImportError('not in requirements-bundle: ' + name)
sys.meta_path.insert(0, Block())
sys.argv = ['axis.bundle', 'serve']
runpy.run_module('axis.bundle', run_name='__main__')
"""


def simulate(df: dict, ctx: set[str]) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="axis-dryrun-"))
    app, data = tmp / "app", tmp / "data"
    for srcs, dest in df["copy"]:                 # WORKDIR /app 기준 COPY 규칙(폴더 = 안의 내용, 파일 = dest가 /로 끝나면 그 안으로)
        base = app / dest.strip("/").removeprefix("./").lstrip(".")
        for src in srcs:
            s0 = src.rstrip("/")
            if (ROOT / s0).is_dir():
                pairs = [(f, base / f[len(s0) + 1:]) for f in ctx if f.startswith(s0 + "/")]
            else:
                pairs = [(s0, base / Path(s0).name if dest.endswith("/") or dest in (".", "./") else base)] if s0 in ctx else []
            for f, tgt in pairs:
                tgt.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / f, tgt)
    data.mkdir()
    env = {k: v.replace("/app", str(app)).replace("/data", str(data)) for k, v in df["env"].items() if k.startswith("AXIS_")}
    port, aport, dport = free_port(), free_port(), free_port()
    while any(free_port() == dport + i for i in range(4)):
        dport = free_port()
    token = secrets.token_urlsafe(32)
    env.update(AXIS_HOST="127.0.0.1", AXIS_PORT=str(port), AXIS_DEMO_SITES="1", AXIS_DEMO_BIND="127.0.0.1",
               AXIS_DEMO_PORT=str(dport), AXIS_PUBLIC_URL=f"http://127.0.0.1:{port}", AXIS_ADMIN="1",
               AXIS_ADMIN_BIND=f"127.0.0.1:{aport}", AXIS_ADMIN_TOKEN=token)
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp), "NO_PROXY": "127.0.0.1,localhost", **env}
    blocked = sorted(OPTIONAL_LAZY | {"httpx"})
    log = open(tmp / "serve.log", "w")
    p = subprocess.Popen([sys.executable, "-s", "-c", BOOT % (blocked,)], cwd=app, env=full, stdout=log, stderr=subprocess.STDOUT)
    out = {"app_files": sum(1 for _ in app.rglob("*") if _.is_file()), "tmp": str(tmp)}
    try:
        t0 = time.time()
        while time.time() - t0 < 30:
            if p.poll() is not None:
                raise RuntimeError(f"서버가 바로 끝남 rc={p.returncode}: {(tmp / 'serve.log').read_text()[-1500:]}")
            try:
                if http(f"http://127.0.0.1:{port}/healthz")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.3)
        out["start_s"] = round(time.time() - t0, 1)
        out["healthz"] = http(f"http://127.0.0.1:{port}/healthz")[0]
        code, body = http(f"http://127.0.0.1:{port}/readyz")
        out["readyz"] = code
        out["sites"] = sorted(json.loads(body)["versions"])
        code, body = http(f"http://127.0.0.1:{dport}/")
        out["demo_site_tag"] = f'src="http://127.0.0.1:{port}/widget.js" data-site="mini-admin"' in body
        out["widget_js"] = http(f"http://127.0.0.1:{port}/widget.js")[0]
        out["admin_noauth"] = http(f"http://127.0.0.1:{aport}/admin/sites")[0]
        out["admin_auth"] = http(f"http://127.0.0.1:{aport}/admin/sites", {"Authorization": f"Bearer {token}"})[0]
        out["seeded_maps"] = (data / "maps" / "mini-admin" / "ACTIVE").exists()
        out["session_key_mode"] = oct((data / "session.key").stat().st_mode & 0o777)
    finally:
        p.send_signal(signal.SIGTERM)
        try:
            out["exit_rc"] = p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            p.kill()
            out["exit_rc"] = "killed"
        log.close()
    return out


def docker_build() -> dict:
    out = {}
    v = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True)
    if v.returncode != 0:
        return {"skipped": "docker 데몬 없음: " + v.stderr.strip()[:200]}
    out["server"] = v.stdout.strip()
    t0 = time.time()
    b = subprocess.run(["docker", "build", "--build-arg", "WITH_BROWSER=0", "-t", "axis-bundle:dryrun", "."], cwd=ROOT,
                       capture_output=True, text=True)
    out["build_rc"], out["build_s"] = b.returncode, round(time.time() - t0, 1)
    if b.returncode != 0:
        out["build_tail"] = (b.stdout + b.stderr)[-2000:]
        return out
    port = free_port()
    name = f"axis-dryrun-{os.getpid()}"
    r = subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:8765", "-e", "AXIS_DEMO_SITES=0",
                        "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "axis-bundle:dryrun"], capture_output=True, text=True)
    out["run_rc"] = r.returncode
    try:
        t0 = time.time()
        while time.time() - t0 < 60:
            try:
                code = http(f"http://127.0.0.1:{port}/healthz")[0]
                if code == 200:
                    break
            except OSError:
                pass
            time.sleep(1)
        out["container_healthz"] = http(f"http://127.0.0.1:{port}/healthz")[0]
        out["container_readyz"] = http(f"http://127.0.0.1:{port}/readyz")[0]
        img = subprocess.run(["docker", "image", "inspect", "axis-bundle:dryrun", "--format", "{{.Size}}"], capture_output=True, text=True)
        out["image_mb"] = round(int(img.stdout.strip() or 0) / 1e6, 1)
    finally:
        subprocess.run(["docker", "stop", name], capture_output=True)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="진짜 docker build + run도(데몬 필요, 이미지 내려받기 있음)")
    ap.add_argument("--no-sim", action="store_true")
    a = ap.parse_args(argv)
    errs, info = [], {}
    rules = load_ignore(ROOT / ".dockerignore")
    ctx = context_files(rules)
    ctxs = set(ctx)
    info["context_files"] = len(ctx)
    info["context_mb"] = round(sum((ROOT / f).stat().st_size for f in ctx) / 1e6, 2)
    for f in ctx:
        for rx in FORBIDDEN:
            if re.search(rx, f):
                errs.append(f"빌드 문맥에 들어가면 안 되는 파일: {f}")
    df = parse_dockerfile(ROOT / "Dockerfile")
    copied = set()
    for srcs, dest in df["copy"]:
        for s in srcs:
            s0 = s.rstrip("/")
            if not (ROOT / s0).exists():
                errs.append(f"COPY 원본 없음: {s}")
                continue
            got = [f for f in ctx if f == s0 or f.startswith(s0 + "/")]
            if not got:
                errs.append(f"COPY 원본이 .dockerignore로 전부 빠짐: {s}")
            copied |= set(got)
    info["copied_files"] = len(copied)
    if not df["user"] or df["user"] in ("root", "0"):
        errs.append("USER가 root")
    hp = re.search(r"127\.0\.0\.1:8765(/\w+)", df["health"] or "")
    sys.path.insert(0, str(ROOT))
    from axis.serve.app import create_app
    routes = {getattr(r, "path", None) for r in create_app(ROOT / "maps", Path(tempfile.mkdtemp()) / "x.db", reload_s=0).routes}
    if not hp or hp.group(1) not in routes:
        errs.append(f"HEALTHCHECK 경로가 서버에 없음: {hp and hp.group(1)}")
    if df["entry"][:3] != ["python", "-m", "axis.bundle"] or "axis/bundle/__main__.py" not in copied:
        errs.append(f"ENTRYPOINT가 axis.bundle이 아니거나 문맥에 없음: {df['entry']}")
    if df["args"].get("WITH_BROWSER") != "0":
        errs.append("Dockerfile ARG WITH_BROWSER 기본이 0이 아님")
    req_all = {re.split(r"[<>=\s#]", x)[0].strip().lower() for x in (ROOT / "requirements.txt").read_text().splitlines()
               if x.strip() and not x.startswith("#")}
    req_b = {re.split(r"[<>=\s#]", x)[0].strip().lower() for x in (ROOT / "requirements-bundle.txt").read_text().splitlines()
             if x.strip() and not x.startswith("#")}
    if not req_b <= req_all:
        errs.append(f"requirements-bundle에 requirements.txt 밖 패키지: {sorted(req_b - req_all)}")
    errs += import_check(sorted(copied))
    errs += compose_check(ROOT / "compose.yaml")
    from axis.bundle.release import check_secrets
    errs += check_secrets(ROOT)
    info["static_errors"] = len(errs)
    if not a.no_sim and not errs:
        try:
            sim = simulate(df, ctxs)
            info["simulate"] = sim
            want = {"healthz": 200, "readyz": 200, "demo_site_tag": True, "widget_js": 200, "admin_noauth": 401, "admin_auth": 200,
                    "seeded_maps": True, "session_key_mode": "0o600", "exit_rc": 0}
            bad = {k: (sim.get(k), v) for k, v in want.items() if sim.get(k) != v}
            if bad:
                errs.append(f"시뮬레이션 기대와 다름: {bad}")
        except Exception as e:  # noqa: BLE001
            errs.append(f"시뮬레이션 실패: {type(e).__name__}: {e}")
    if a.build:
        info["docker"] = docker_build()
        if info["docker"].get("build_rc") not in (0, None) or (info["docker"].get("container_healthz") not in (200, None)):
            errs.append(f"docker build/run 실패: {info['docker']}")
    print(json.dumps(info, ensure_ascii=False, indent=1))
    for e in errs:
        print("FAIL", e)
    print("docker dry-run:", "OK" if not errs else f"{len(errs)} problem(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
