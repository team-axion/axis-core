"""배포 전 검사: 확장 테스트 훅(test: true)이 배포본에 못 들어가게, 비밀이 레포/이미지에 못 들어가게. docs/server-bundle.md §8.

    python scripts/check_release.py [--ext extension] [--root .]      # 실패가 하나라도 있으면 exit 1
    python scripts/pack_extension.py                                   # 검사 통과할 때만 dist/에 zip

확장 검사:
  - config.js의 AXIS_EXT_CONFIG에 `test` 칸이 아예 없어야 함(주석 빼고). test: true면 위젯 shadow root가 열린다(자동 테스트 전용).
  - config.js server가 loopback이 아니면 https만. manifest host_permissions = 그 서버 출처만, <all_urls>/와일드카드 호스트 없음,
    permissions ⊆ {storage, activeTab, scripting}, optional_host_permissions는 http/https 전체 두 패턴만(사이트별 사용자 허용 때만 켜짐), externally_connectable 없음, content_scripts all_frames=false.
  - extension/의 위젯/관측기 사본이 원본과 같음(tools/sync_extension.py).
비밀 검사(레포 루트):
  - git이 추적하는 파일 중 *.key, *.pem, .env, secrets/ 아래 파일, session.key, admin_token 없음.
  - Dockerfile/compose에 AXIS_ADMIN_TOKEN=값, AXIS_SESSION_KEY=값 같은 비밀 값이 박혀 있지 않음(변수 치환 ${...}만 허용).
  - .dockerignore가 .env, *.key, secrets/, axis.db, .bundle-data, .venv를 뺌.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_PERMS = {"storage", "activeTab", "scripting"}
OPTIONAL_HOSTS = {"http://*/*", "https://*/*"}     # 사용자가 사이트별로 허용할 때만 생기는 권한(서버 목록 기반 주입)
DOCKERIGNORE_MUST = (".env", "*.key", "secrets", "axis.db", ".bundle-data", ".venv")
SECRET_ENV = ("AXIS_ADMIN_TOKEN", "AXIS_SESSION_KEY")


def _strip_js_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in src.splitlines())


def _js_str(src: str, key: str):
    m = re.search(rf"\b{key}\s*:\s*['\"]([^'\"]*)['\"]", src)
    return m.group(1) if m else None


def _loopback(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1")


def check_extension(ext: Path) -> list[str]:
    errs = []
    cfg = _strip_js_comments((ext / "config.js").read_text(encoding="utf-8"))
    # 칸 이름을 쓰는 모든 길(키, 대입, defineProperty, 문자열)을 막으려고 주석 밖 'test' 낱말 자체와 이름을 숨기는 수단(\\u/\\x 이스케이프,
    # 계산된 이름, defineProperty/Reflect/assign/eval)을 금지한다(리뷰 L1). config.js는 주소·사이트 목록만 있는 파일이라 걸릴 일이 없다
    if re.search(r"\btest\b", cfg, re.I):
        errs.append("extension/config.js에 test 칸/낱말이 있음(배포 금지: 위젯 shadow root가 열림)")
    if re.search(r"\\[ux]|defineProperty|Reflect\.|Object\.assign|\beval\b|\bFunction\s*\(|\[[^\]]*\+", cfg):
        errs.append("extension/config.js에 이름을 숨길 수 있는 코드(이스케이프, defineProperty, eval, 계산된 이름)가 있음")
    server = _js_str(cfg, "server") or ""
    su = urlparse(server)
    if not su.scheme or not su.hostname:
        errs.append(f"config.js server가 주소가 아님: {server!r}")
    elif su.scheme != "https" and not _loopback(su.hostname):
        errs.append(f"config.js server가 loopback이 아닌데 https가 아님: {server}")
    man = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    hp = man.get("host_permissions", [])
    for h in hp:
        hu = urlparse(h.replace("*", "x"))
        if h in ("<all_urls>",) or "*." in h or hu.hostname in (None, "x"):
            errs.append(f"host_permissions에 와일드카드 호스트: {h}")
        elif su.hostname and hu.hostname != su.hostname and not (_loopback(hu.hostname) and _loopback(su.hostname)):
            errs.append(f"host_permissions가 서버({su.hostname}) 말고 다른 곳: {h}")
    oh = set(man.get("optional_host_permissions", [])) - OPTIONAL_HOSTS
    if oh:
        errs.append(f"optional_host_permissions가 정해진 두 패턴 밖: {sorted(oh)}")
    if re.search(r"\bsites\s*:\s*\[\s*[^\s\]]", cfg):
        errs.append("extension/config.js sites(개발용 추가 출처)가 비어 있지 않음: 배포본은 서버 /sites 목록만 쓴다")
    extra = set(man.get("permissions", [])) - ALLOWED_PERMS
    if extra:
        errs.append(f"permissions가 너무 넓음: {sorted(extra)} (허용 {sorted(ALLOWED_PERMS)})")
    if "externally_connectable" in man:
        errs.append("externally_connectable 있음(페이지가 백그라운드에 메시지를 보낼 수 있게 됨)")
    for cs in man.get("content_scripts", []):
        if cs.get("all_frames"):
            errs.append("content_scripts all_frames=true")
        if "<all_urls>" in cs.get("matches", []):
            errs.append("content_scripts matches <all_urls>")
    return errs


def check_sync(root: Path) -> list[str]:
    try:
        import sys
        sys.path.insert(0, str(root))
        from tools.sync_extension import stale
        s = stale()
        return [f"extension 사본이 원본과 다름: {s} (python tools/sync_extension.py)"] if s else []
    except Exception as e:  # noqa: BLE001
        return [f"tools/sync_extension 검사 못 함: {type(e).__name__}: {e}"]


def tracked_files(root: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
        return out.splitlines()
    except Exception:  # noqa: BLE001 - git 없는 곳(이미지 안): 파일 시스템으로
        return [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def check_secrets(root: Path) -> list[str]:
    errs = []
    for f in tracked_files(root):
        name = Path(f).name
        if (name.endswith((".key", ".pem")) or name in (".env", "session.key", "admin_token")
                or f.startswith("secrets/") or "/secrets/" in f) and not name.endswith(".example"):
            errs.append(f"비밀처럼 보이는 파일이 레포에 있음: {f}")
    for name in ("Dockerfile", "compose.yaml", "docker-compose.yml"):
        p = root / name
        if not p.exists():
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            for k in SECRET_ENV:
                m = re.search(rf"\b{k}\s*[:=]\s*[\"']?([^\s\"'#]+)", line)
                if m and not m.group(1).startswith("$") and not line.lstrip().startswith("#"):
                    errs.append(f"{name}:{i} {k}에 값이 박혀 있음(환경 변수/secret 파일로)")
    di = root / ".dockerignore"
    if (root / "Dockerfile").exists():
        if not di.exists():
            errs.append(".dockerignore 없음")
        else:
            pats = {x.strip().rstrip("/").lstrip("/") for x in di.read_text(encoding="utf-8").splitlines()
                    if x.strip() and not x.startswith("#")}
            miss = [m for m in DOCKERIGNORE_MUST if m not in pats and f"**/{m}" not in pats]
            if miss:
                errs.append(f".dockerignore가 안 뺌: {miss}")
    return errs


def check_all(root: Path, ext: Path | None = None) -> list[str]:
    ext = ext or root / "extension"
    return check_extension(ext) + check_sync(root) + check_secrets(root)
