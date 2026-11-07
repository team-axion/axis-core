"""프로세스 사이 잠금 (flock + 잡은 쪽 정보). 파이프라인 run(사이트별)과 번들 서버(같은 DB에 한 인스턴스)가 같이 쓴다.

    with FileLock(path, what="pipeline run mini-admin") as lk:   # 이미 누가 잡고 있으면 Locked(holder)
        lk.stale  # 앞서 잡은 프로세스가 놓지 않고 죽었으면 그 정보(dict), 아니면 None

- 잠금 자체는 fcntl.flock(LOCK_EX | LOCK_NB)이다. 커널이 프로세스가 죽으면(kill -9 포함) 잠금을 풀어 주므로
  "죽은 프로세스의 잠금이 영원히 남는" 일은 로컬 파일 시스템에서는 없다.
- 파일 내용은 진단용: 잡은 쪽 {pid, host, started_at, what}. 잡을 때 내용이 남아 있으면(정상 해제는 내용을 비움)
  앞 프로세스가 놓지 않고 죽었다는 뜻이라 stale로 알려 주고 덮어쓴다(= stale-lock 처리).
- 오래 도는(멈춘) 프로세스는 잠금 문제가 아니라 작업 시간 문제라서 여기서 빼앗지 않는다. 번들 스케줄러가 시간 상한으로
  자식 프로세스를 죽인다(axis/bundle/scheduler.py).
- 한계: 네트워크 파일 시스템/도커 데스크톱 바인드 마운트에서 호스트와 컨테이너 사이 flock이 공유된다는 보장은 없다.
  잠금이 필요한 명령은 같은 쪽(컨테이너 안이면 `docker compose exec`)에서 돌린다(docs/server-bundle.md).
"""
from __future__ import annotations

import fcntl
import json
import os
import socket
import time
from pathlib import Path
from typing import Optional


class Locked(RuntimeError):
    """다른 살아 있는 프로세스가 잠금을 잡고 있음. .holder = 그쪽 정보(dict, 못 읽으면 {})."""

    def __init__(self, path: Path, holder: dict):
        self.path, self.holder = path, holder
        super().__init__(f"잠금 사용 중: {path} ({_describe(holder)})")


def _describe(h: dict) -> str:
    if not h:
        return "정보 없음"
    return f"pid={h.get('pid')} host={h.get('host')} since={h.get('started_at')} {h.get('what', '')}".strip()


def _read(fd: int) -> dict:
    os.lseek(fd, 0, os.SEEK_SET)
    raw = os.read(fd, 4096).decode("utf-8", "replace").strip()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        return {"raw": raw[:200]}


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class FileLock:
    def __init__(self, path: str | Path, what: str = ""):
        self.path, self.what = Path(path), what
        self.fd: Optional[int] = None
        self.stale: Optional[dict] = None

    def acquire(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = _read(fd)
            os.close(fd)
            raise Locked(self.path, holder) from None
        prev = _read(fd)
        self.stale = prev or None            # 잡혀 있지 않은데 내용이 있음 = 앞 프로세스가 놓지 않고 죽음
        info = {"pid": os.getpid(), "host": socket.gethostname(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "what": self.what}
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, (json.dumps(info) + "\n").encode())
        os.fsync(fd)
        self.fd = fd
        return self

    def release(self) -> None:
        if self.fd is None:
            return
        try:
            os.ftruncate(self.fd, 0)     # 정상 해제 표시(다음에 잡는 쪽이 stale로 보지 않게)
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self.fd = None

    def __enter__(self) -> "FileLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()


def holder(path: str | Path) -> Optional[dict]:
    """상태 표시용: 파일 내용으로 본 지금 잡은 쪽(같은 호스트면 pid가 살아 있을 때만), 없으면 None.
    flock을 시도하지 않는다(잠깐 잡는 것만으로도 다른 프로세스의 LOCK_NB 획득을 실패시킬 수 있어서). 진짜 판정은 acquire()."""
    p = Path(path)
    if not p.exists():
        return None
    fd = os.open(p, os.O_RDONLY)
    try:
        h = _read(fd)
    finally:
        os.close(fd)
    if not h:
        return None
    if h.get("host") == socket.gethostname() and isinstance(h.get("pid"), int) and not pid_alive(h["pid"]):
        return None                       # 놓지 않고 죽은 프로세스(다음 acquire가 stale로 알림)
    return h


def run_lock_path(sdir: Path) -> Path:
    """사이트별 run 잠금: maps/<site>/pipeline/run.lock (ACTIVE 쓰기용 .pipeline.lock과 따로: publish/rollback은 run 중에도 됨)."""
    return Path(sdir) / "pipeline" / "run.lock"


def run_lock(sdir: Path) -> FileLock:
    return FileLock(run_lock_path(sdir), what=f"pipeline run {Path(sdir).name}")
