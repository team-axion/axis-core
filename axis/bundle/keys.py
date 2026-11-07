"""세션 토큰 HMAC 키 파일과 관리 토큰 읽기. docs/server-bundle.md §5.

키 파일(AXIS_SESSION_KEY_FILE, 번들 기본 <data>/session.key): 줄마다 hex 키 하나(64글자 = 32바이트). 첫 줄 = 서명 키, 나머지 = 검증만 하는
옛 키(돌려 쓰기 중). 없으면 처음 시작할 때 0600으로 만든다. 돌려 쓰기:
    python -m axis.bundle rotate-key        # 새 키를 맨 위에 넣고 옛 키 하나만 남김 → 서버 재시작
    (옛 토큰은 옛 키로 계속 맞음. 세션 유휴 만료(30분)가 지난 뒤 한 번 더 rotate-key 하면 가장 옛 키가 빠짐)
키가 새면: rotate-key --drop-old 후 재시작(옛 토큰 전부 무효 = 진행 중 안내도 끊김).
이미지/레포에 키를 넣지 않는다(.dockerignore, scripts/check_release.py가 검사).
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Optional

MAX_KEYS = 2


def _write(p: Path, keys: list[bytes]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(k.hex() + "\n" for k in keys))
    os.replace(tmp, p)


def load_keys(path: str | Path, create: bool = True) -> list[bytes]:
    p = Path(path)
    if not p.exists():
        if not create:
            raise FileNotFoundError(p)
        _write(p, [secrets.token_bytes(32)])
    if p.stat().st_mode & 0o077:
        os.chmod(p, 0o600)                     # 다른 사용자가 읽을 수 있게 만들어졌으면 좁힘
    keys = [bytes.fromhex(x.strip()) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not keys or any(len(k) < 16 for k in keys):
        raise ValueError(f"{p}: 키가 없거나 16바이트보다 짧음")
    return keys


def rotate(path: str | Path, drop_old: bool = False) -> list[bytes]:
    p = Path(path)
    old = load_keys(p) if p.exists() else []
    keys = [secrets.token_bytes(32)] + ([] if drop_old else old[: MAX_KEYS - 1])
    _write(p, keys)
    return keys


def admin_token(env: dict) -> Optional[str]:
    """AXIS_ADMIN_TOKEN_FILE(도커 secret 등) > AXIS_ADMIN_TOKEN. 32글자보다 짧으면 ValueError(추측하기 쉬운 토큰 거부)."""
    tok = None
    if env.get("AXIS_ADMIN_TOKEN_FILE"):
        tok = Path(env["AXIS_ADMIN_TOKEN_FILE"]).read_text(encoding="utf-8").strip()
    elif env.get("AXIS_ADMIN_TOKEN"):
        tok = env["AXIS_ADMIN_TOKEN"].strip()
    if tok is not None and len(tok) < 32:
        raise ValueError("관리 토큰은 32글자 이상(예: python -c 'import secrets; print(secrets.token_urlsafe(32))')")
    return tok
