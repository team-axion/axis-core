"""서버가 쓰는 지도 묶음: 재시작 없이 새 ACTIVE를 집는다(hot swap). docs/server-bundle.md §3.

LiveMaps는 예전 `sites` dict(site -> SiteMap) 자리에 그대로 들어가는 읽기 전용 Mapping이다. 값은 언제나 "지금 ACTIVE" 지도.
- refresh(): 지도 루트를 다시 훑어 사이트마다 ACTIVE를 읽고, 바뀐 사이트만 새 버전을 읽어서(잠금 밖) 바꿔 끼운다.
  ACTIVE 파일의 (mtime_ns, size, inode)가 같으면 파일을 열지도 않는다. 새 버전 읽기에 실패하면(깨진 버전, 지운 디렉터리) 옛 지도를
  그대로 쓰고 errors에 남긴다(서버가 지도를 잃지 않게). ACTIVE 파일이 다시 바뀔 때까지 다시 시도하지 않는다. ACTIVE가 사라져도
  마지막 지도를 유지한다. 새 버전 읽기는 refresh끼리만 막는 잠금 안에서 한다(요청 처리는 이 잠금을 안 씀).
  시작할 때 없는 지도 루트는 오류(예전 load_all과 같음, 경로 오타로 지도 0개인 서버가 뜨지 않게).
- 자동: start(interval_s)가 데몬 스레드로 refresh를 돈다. 파이프라인 CLI/cron/번들 스케줄러/관리 API 어느 쪽이 publish·rollback 해도 같은 길.
- 세션 고정: 세션은 시작할 때 받은 SiteMap 객체를 들고 끝까지 쓴다(axis/serve/session.py Guide.sm). 옛 버전 지도는 그 세션이
  끝나거나 유휴 만료될 때까지(파이썬 참조) 메모리에 남고 그 뒤 GC된다. 별도 refcount/TTL 표가 필요 없다.
- version(site, version_id): 디스크에서 특정 버전 읽기(버전 디렉터리는 불변). 재시작 뒤 세션 복원(session_store)에서 쓴다.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Callable, Iterator, Optional

from axis.build._paths import models as M
from axis.serve.store import SiteMap, site_from_gv

log = logging.getLogger("axis.serve")


def _stamp(p: Path) -> Optional[tuple]:
    try:
        st = p.stat()
    except FileNotFoundError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


def _read_active(sdir: Path) -> Optional[str]:
    try:
        return (sdir / "ACTIVE").read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


class LiveMaps(Mapping):
    def __init__(self, roots, label_sets: Optional[list[str]] = None, lex=None,
                 warm: Optional[Callable[[SiteMap], None]] = None):
        from axis.serve.search import BASE
        self.roots = [Path(r) for r in ([roots] if isinstance(roots, (str, Path)) else roots)]
        self.label_sets, self.lex, self.warm = label_sets, lex or BASE, warm
        self.dirs: dict[str, Path] = {}             # site -> 사이트 디렉터리
        self.cur: dict[str, SiteMap] = {}           # site -> 지금 ACTIVE 지도
        self.stamps: dict[str, Optional[tuple]] = {}
        self.cache: dict[tuple, SiteMap] = {}       # (site, version_id) -> 디스크에서 읽은 옛 버전(복원용, 작게)
        self.errors: dict[str, str] = {}            # site -> 마지막 적재 오류
        self.swaps: list[dict] = []                 # 바꿔 끼운 기록(최근 50개): {ts, site, prev, new}
        self.lock = threading.Lock()                # refresh끼리만 막음(읽기는 dict 참조 한 번이라 잠금 없음)
        self.failed: dict[str, tuple] = {}          # site -> 읽기 실패한 ACTIVE stamp(같은 stamp면 다시 안 읽음)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.refresh(initial=True)

    # ── Mapping (예전 dict처럼) ──
    def __getitem__(self, site: str) -> SiteMap:
        return self.cur[site]

    def __iter__(self) -> Iterator[str]:
        return iter(list(self.cur))

    def __len__(self) -> int:
        return len(self.cur)

    def __contains__(self, site) -> bool:
        return site in self.cur

    # ── 훑기 ──
    def _scan(self) -> dict[str, Path]:
        """store.load_all과 같은 규칙: 루트 자체에 ACTIVE가 있으면 그 폴더가 사이트 하나, 아니면 하위 폴더 중 ACTIVE 있는 것.
        같은 site id가 두 곳에 있으면 ValueError(시작할 때와 같음)."""
        out: dict[str, Path] = {}
        for root in self.roots:
            if not root.exists():
                raise FileNotFoundError(f"지도 루트 없음: {root}")
            dirs = [root.absolute()] if (root / "ACTIVE").exists() else (sorted(root.iterdir()) if root.is_dir() else [])
            for d in dirs:
                if d.is_dir() and (d / "ACTIVE").exists():
                    if d.name in out and out[d.name] != d:
                        raise ValueError(f"site id {d.name!r}가 지도 경로 두 곳에 있음: {d}")
                    out[d.name] = d
        return out

    def _load(self, site: str, sdir: Path, vid: str) -> SiteMap:
        sm = site_from_gv(site, M.load_version(sdir / vid), self.label_sets, self.lex)
        if self.warm:
            self.warm(sm)
        return sm

    def refresh(self, initial: bool = False) -> list[dict]:
        """바뀐 사이트를 다시 읽는다. 바꾼 것 목록 [{site, prev, new}]. initial이면 적재 실패를 그대로 올린다(시작 실패)."""
        changed = []
        with self.lock:
            try:
                found = self._scan()
            except Exception as e:  # noqa: BLE001
                if initial:
                    raise
                self.errors["*"] = f"{type(e).__name__}: {e}"
                return []
            self.errors.pop("*", None)
            for site, sdir in found.items():
                stamp = _stamp(sdir / "ACTIVE")
                if site in self.cur and stamp == self.stamps.get(site) and self.dirs.get(site) == sdir:
                    continue
                if stamp is not None and self.failed.get(site) == stamp:
                    continue                          # 이미 실패한 그 ACTIVE: 바뀔 때까지 다시 안 읽음
                vid = _read_active(sdir)
                old = self.cur.get(site)
                if vid is None or (old is not None and old.gv.manifest.version_id == vid and self.dirs.get(site) == sdir):
                    self.stamps[site] = stamp
                    if vid is not None:
                        self.errors.pop(site, None)     # 깨진 ACTIVE를 지금 버전으로 되돌림
                        self.failed.pop(site, None)
                    continue
                try:
                    t = time.perf_counter()
                    sm = self._load(site, sdir, vid)
                except Exception as e:  # noqa: BLE001 - 깨진 새 버전: 옛 지도 유지
                    if initial:
                        raise
                    self.errors[site] = f"{vid}: {type(e).__name__}: {str(e)[:300]}"
                    log.error("지도 %s %s 적재 실패, 옛 버전 %s 유지: %s", site, vid,
                              old.gv.manifest.version_id if old else None, e)
                    self.failed[site] = stamp
                    continue
                self.cur[site], self.dirs[site], self.stamps[site] = sm, sdir, stamp
                self.errors.pop(site, None)
                self.failed.pop(site, None)
                row = {"ts": M.utcnow().isoformat(), "site": site, "prev": old.gv.manifest.version_id if old else None,
                       "new": vid, "load_ms": round((time.perf_counter() - t) * 1000, 1)}
                changed.append(row)
                if not initial:
                    self.swaps = (self.swaps + [row])[-50:]
                    log.info("지도 바꿔 끼움 %s: %s -> %s (%.1f ms)", site, row["prev"], vid, row["load_ms"])
            for site in [s for s in self.cur if s not in found]:
                # ACTIVE가 사라짐(손으로 지움 등): 마지막 지도를 유지하고 알린다(안내 중인 사람을 끊지 않게)
                self.errors[site] = "ACTIVE 없음: 마지막으로 읽은 버전을 계속 씀"
        return changed

    def version(self, site: str, vid: str) -> Optional[SiteMap]:
        """그 사이트의 특정 버전(지금 ACTIVE면 그 객체, 아니면 디스크에서 읽어 작은 캐시에). 없으면 None."""
        cur = self.cur.get(site)
        if cur is not None and cur.gv.manifest.version_id == vid:
            return cur
        sdir = self.dirs.get(site)
        if sdir is None or not vid or vid != Path(vid).name or not (sdir / vid / "manifest.json").exists():
            return None
        key = (site, vid)
        if key not in self.cache:
            if len(self.cache) >= 8:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = self._load(site, sdir, vid)
        return self.cache[key]

    def site_dir(self, site: str) -> Optional[Path]:
        return self.dirs.get(site)

    # ── 자동 refresh ──
    def start(self, interval_s: float) -> None:
        if interval_s <= 0 or self._thread is not None:
            return

        def loop():
            while not self._stop.wait(interval_s):
                try:
                    self.refresh()
                except Exception:  # noqa: BLE001
                    log.exception("지도 refresh 실패")
        self._thread = threading.Thread(target=loop, name="axis-livemaps", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {"sites": {s: sm.gv.manifest.version_id for s, sm in self.cur.items()}, "errors": dict(self.errors),
                "swaps": self.swaps[-10:], "auto_refresh": self._thread is not None and not self._stop.is_set()}

