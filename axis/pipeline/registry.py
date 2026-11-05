"""사이트 디렉터리의 버전 목록, ACTIVE 포인터, 활성화 이력(activations.jsonl), 버전 상태(candidate/active/retired).

maps/<site>/
  ACTIVE                 활성 version_id 한 줄 (서버가 읽음). 원자적으로 바꾼다(임시 파일 + os.replace)
  activations.jsonl      추가만. {ts, action: bootstrap|publish|rollback, version_id, prev, by, reason, forced}
                         (schema.md §5-3의 L 항목 `activations.jsonl {ts, version_id, by, reason}`에 칸을 더함)
  pipeline.json          설정 (config.py)
  pipeline/runs.jsonl    run 한 번 = 한 줄 (추가만)
  pipeline/reports/<run_id>.md|.json   사람용 diff/게이트 보고서
  <version_id>/          불변 버전 (manifest/states/actions + 추가 전용 labels/validation)

상태는 저장하지 않고 이력에서 계산한다(버전 파일은 불변이라 status 칸을 둘 수 없음):
  active  = 지금 ACTIVE
  retired = 예전에 active였다가 내려온 버전
  candidate = 한 번도 active가 된 적 없는 버전 (게이트에서 막혔거나 아직 publish 안 함)
"""
from __future__ import annotations

import contextlib
import fcntl
import getpass
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

from axis.build._paths import models as M


def site_dir(maps_root: Path, site: str) -> Path:
    return Path(maps_root) / site


def versions(sdir: Path) -> list[Path]:
    """manifest.json이 있는 하위 디렉터리 = 버전. created_at 순."""
    out = [d for d in sdir.iterdir() if d.is_dir() and (d / "manifest.json").exists()] if sdir.exists() else []
    return sorted(out, key=lambda d: (manifest(d).created_at, d.name))


def manifest(vdir: Path) -> M.GraphVersionManifest:
    return M.GraphVersionManifest.model_validate_json((Path(vdir) / "manifest.json").read_text(encoding="utf-8"))


_ANY: Any = object()   # expect_prev 안 줌


def read_active(sdir: Path) -> Optional[str]:
    p = sdir / "ACTIVE"
    return p.read_text(encoding="utf-8").strip() or None if p.exists() else None


def history(sdir: Path) -> list[dict]:
    p = sdir / "activations.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def _append(p: Path, row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _write_active(sdir: Path, vid: str) -> None:
    # 쓰는 쪽마다 다른 임시 파일(예전 고정 이름 .ACTIVE.tmp는 동시에 쓰면 FileNotFoundError/남의 내용 교체, 리뷰 1)
    fd, tmp = tempfile.mkstemp(dir=sdir, prefix=".ACTIVE.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(vid + "\n")
    os.replace(tmp, sdir / "ACTIVE")


class ActiveChanged(RuntimeError):
    """게시 직전(잠금 안)에 ACTIVE가 기대한 값과 다름."""


@contextlib.contextmanager
def _locked(sdir: Path):
    """사이트별 프로세스 간 잠금: ACTIVE 읽기 → 쓰기 → 이력 추가를 한 덩어리로."""
    with open(sdir / ".pipeline.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def stack(sdir: Path) -> list[str]:
    """이력을 다시 돌려 활성 스택을 만든다. publish = push, rollback = pop(또는 --to면 그 버전 push).
    이력이 없는데 ACTIVE가 있으면(파이프라인 전에 손으로 만든 지도) [ACTIVE]로 시작."""
    st: list[str] = []
    for h in history(sdir):
        if h["action"] in ("bootstrap", "publish"):
            st.append(h["version_id"])
        elif h["action"] == "rollback":
            if h.get("to_explicit"):
                st.append(h["version_id"])
            elif st:
                st.pop()
    act = read_active(sdir)
    if act and (not st or st[-1] != act):     # 이력 밖에서 ACTIVE가 바뀜(손으로, 빌더 --activate, 쓰기 중 중단)
        st.append(act)
    return st


def statuses(sdir: Path) -> dict[str, str]:
    active = read_active(sdir)
    ever = {h["version_id"] for h in history(sdir)} | ({active} if active else set())
    return {d.name: "active" if d.name == active else "retired" if d.name in ever else "candidate" for d in versions(sdir)}


def _bootstrap(sdir: Path) -> None:
    """이력 파일이 없고 ACTIVE만 있으면 지금 ACTIVE를 첫 줄로 남긴다(rollback이 돌아갈 곳)."""
    act = read_active(sdir)
    if act and not history(sdir):
        _append(sdir / "activations.jsonl", {"ts": M.utcnow().isoformat(), "action": "bootstrap", "version_id": act,
                                             "prev": None, "by": "pipeline", "reason": "ACTIVE before pipeline history"})


def check_publishable(vdir: Path) -> M.Report:
    """활성화 직전 마지막 확인: 검증기 오류 0 (content_hash 포함 = 불변 파일이 안 바뀜). --force로도 못 넘김."""
    return M.validate(M.load_version(vdir))


def activate(sdir: Path, vid: str, action: str, reason: str, forced: bool = False, to_explicit: bool = False,
             expect_prev: Optional[str] = _ANY) -> dict:
    """expect_prev를 주면 잠금 안에서 ACTIVE가 그 값일 때만 바꾼다(아니면 ActiveChanged)."""
    if not vid or vid != Path(vid).name or vid.startswith("."):
        raise ValueError(f"버전 이름은 사이트 폴더 바로 아래 이름이어야 함: {vid!r}")
    vdir = sdir / vid
    if not (vdir / "manifest.json").exists():
        raise FileNotFoundError(f"버전 없음: {vdir}")
    rep = check_publishable(vdir)
    if not rep.ok:
        raise ValueError(f"{vid} 검증 오류라 활성화 못 함 (--force로도 안 됨): {rep.errors[:3]}")
    with _locked(sdir):
        _bootstrap(sdir)
        prev = read_active(sdir)
        if expect_prev is not _ANY and prev != expect_prev:
            raise ActiveChanged(f"ACTIVE가 {expect_prev} → {prev}로 바뀜")
        row = {"ts": M.utcnow().isoformat(), "action": action, "version_id": vid, "prev": prev,
               "by": os.environ.get("AXIS_PIPELINE_BY") or getpass.getuser(), "reason": reason, "forced": forced}
        if to_explicit:
            row["to_explicit"] = True
        _write_active(sdir, vid)
        _append(sdir / "activations.jsonl", row)
    return row


def publish(sdir: Path, vid: str, reason: str, forced: bool = False, expect_prev: Optional[str] = _ANY) -> dict:
    return activate(sdir, vid, "publish", reason, forced, expect_prev=expect_prev)


def rollback(sdir: Path, to: Optional[str] = None, reason: str = "rollback") -> dict:
    """--to 없으면 스택에서 하나 내려간다(직전 활성 버전). 있으면 그 버전으로(예전에 active였던 것만)."""
    st = stack(sdir)
    if to:
        if to not in {h["version_id"] for h in history(sdir)} | set(st):
            raise ValueError(f"{to}는 active였던 적이 없음. 후보 버전은 publish로 올린다")
        return activate(sdir, to, "rollback", reason, to_explicit=True)
    if len(st) < 2:
        raise ValueError(f"되돌아갈 이전 활성 버전이 없음 (스택 {st})")
    return activate(sdir, st[-2], "rollback", reason)


# ───────────── run 기록 ─────────────
def runs(sdir: Path) -> list[dict]:
    p = sdir / "pipeline" / "runs.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def record_run(sdir: Path, row: dict) -> None:
    _append(sdir / "pipeline" / "runs.jsonl", row)


def last_gate(sdir: Path) -> dict[str, dict]:
    """version_id -> 그 버전의 마지막 run 기록 (게이트 결과)."""
    out = {}
    for r in runs(sdir):
        if r.get("version_id"):
            out[r["version_id"]] = r
    return out
