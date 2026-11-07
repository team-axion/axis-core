"""번들 한 덩어리: 공개 서버 + (선택) 관리 리스너 + (선택) 스케줄러 + (선택) 데모 사이트 4곳 + 정리 작업. docs/server-bundle.md §1.

    u = Unit(cfg); u.prepare(); u.serve()          # python -m axis.bundle serve 가 하는 것(블록, SIGINT/SIGTERM으로 끝)
    u = Unit(cfg); u.prepare(); u.start_background()  # 테스트/스모크: 스레드에서

한 프로세스다. 스케줄러는 스레드 두 개(시계, 작업자)이고 실제 빌드는 자식 프로세스(`python -m axis.pipeline run`)라서 서버 프로세스에는
브라우저가 안 뜬다. 같은 DB에 두 번째 인스턴스를 띄우면 시작하지 않는다(<data>/axis.db.lock, 세션이 메모리/프로세스에 묶여 있어서).
"""
from __future__ import annotations

import logging
import os
import shutil
import signal
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

import uvicorn

from axis.bundle import keys as K
from axis.bundle.config import BundleConfig
from axis.pipeline.lock import FileLock, Locked

log = logging.getLogger("axis.bundle")


class StartError(RuntimeError):
    pass


def browser_available() -> tuple[bool, str]:
    """스케줄러(빌드/replay)에 필요한 Playwright chromium이 있나. 없으면 (False, 이유)."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        return (Path(exe).exists(), exe)
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def prune_db(db: Path, days: float) -> dict:
    from axis.serve.events import prune
    if not Path(db).exists():
        return {}
    conn = sqlite3.connect(db)
    try:
        return prune(conn, days)
    finally:
        conn.close()


class Unit:
    def __init__(self, cfg: BundleConfig, env: Optional[dict] = None, scheduler_extra_args: tuple = ()):
        self.cfg, self.env = cfg, dict(os.environ if env is None else env)
        self.sched_extra = scheduler_extra_args
        self.lock: Optional[FileLock] = None
        self.app = self.admin_app = self.scheduler = None
        self.server: Optional[uvicorn.Server] = None
        self.admin_server: Optional[uvicorn.Server] = None
        self.demo: list[dict] = []
        self._stop = threading.Event()
        self.threads: list[threading.Thread] = []

    # ── 준비(아직 포트 안 엶) ──
    def prepare(self) -> "Unit":
        from axis.bundle.admin import create_admin_app
        from axis.bundle.scheduler import Scheduler
        from axis.serve.app import ORIGINS, create_app
        from axis.serve.search import SearchConfig
        from axis.serve.session import Sessions
        from axis.serve.session_store import SessionStore
        c = self.cfg
        c.data.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(c.data, 0o700)                   # DB, 세션 키/저장소가 있는 곳
        except OSError as e:                          # 바인드 마운트를 다른 사용자가 가진 경우 등: 시작은 하고 알림
            log.warning("데이터 디렉터리 권한을 0700으로 못 바꿈(%s): %s", c.data, e)
        try:
            self.lock = FileLock(c.data / "axis.db.lock", what=f"axis bundle serve :{c.port}").acquire()
        except Locked as e:
            raise StartError(f"같은 데이터 디렉터리(DB)로 이미 떠 있는 인스턴스가 있음 — 하나만 띄운다: {e}") from None
        if self.lock.stale:
            log.warning("앞 인스턴스가 잠금을 놓지 않고 끝남(죽은 프로세스): %s", self.lock.stale)
        root = c.pipeline_root
        if not root.exists() and c.seed_maps:
            shutil.copytree(c.seed_maps, root, ignore=shutil.ignore_patterns(".staging", "*.lock", ".ACTIVE.*.tmp"))
            log.info("지도 루트 %s를 %s에서 처음 만듦", root, c.seed_maps)
        keys = K.load_keys(c.session_key_file) if c.session_key_file else []
        store = SessionStore(c.session_store) if c.session_store else None
        sessions = Sessions(key=keys[0] if keys else None, old_keys=tuple(keys[1:]), store=store)
        search = SearchConfig(rewrite=c.llm_rewrite, rerank=c.llm_rerank, llm_url=c.llm_url) if c.llm_url else SearchConfig()
        self.app = create_app(c.maps, c.db, cors=ORIGINS if c.cors_local else None, cors_origins=c.cors_origins,
                              rate=c.rate, burst=c.burst, max_body=c.max_body, sessions=sessions, search=search,
                              legacy_api=False, allowed_hosts=c.allowed_hosts, proxy_hops=c.proxy_hops,
                              trusted_proxies=tuple(c.trusted_proxies), store_text=c.store_text, reload_s=c.reload_s)
        live = self.app.state.sites
        restored = sessions.restore(live.version)
        log.info("세션 복원: %s", restored)
        if c.scheduler:
            ok, why = browser_available()
            if not ok:
                raise StartError(f"AXIS_SCHEDULER=1인데 Playwright chromium이 없음({why}). 이미지를 WITH_BROWSER=1로 만들거나 "
                                 "스케줄러를 끈다")
            self.scheduler = Scheduler(root, sites=c.schedule_sites, allow_origins=tuple(c.allow_origins),
                                       max_run_s=c.max_run_s, guard_cap=c.guard_cap, tick_s=c.tick_s, on_done=live.refresh,
                                       extra_args=self.sched_extra)
            self.app.state.ready_checks.append(lambda: ("scheduler", self.scheduler.alive(), "worker threads"))
        if c.admin:
            tok = K.admin_token(self.env)
            if not tok:
                raise StartError("AXIS_ADMIN=1인데 AXIS_ADMIN_TOKEN(_FILE)이 없음")
            self.admin_app = create_admin_app(token=tok, maps_root=root, live=live, sessions=sessions, db_path=c.db,
                                              scheduler=self.scheduler, hosts=tuple(c.admin_hosts))
        self.app.state.bundle = {"restored": restored, "scheduler": bool(self.scheduler), "admin": bool(self.admin_app)}
        return self

    # ── 띄우기 ──
    def _housekeeping(self) -> None:
        last_prune = time.time()                      # 시작할 때 한 번은 _start_side가 함
        while not self._stop.wait(60):
            try:
                self.app.state.sessions.gc()          # 유휴 만료 세션 → 옛 지도 버전 참조도 풀림
                if time.time() - last_prune > 24 * 3600:
                    self.prune()
                    last_prune = time.time()
            except Exception:  # noqa: BLE001
                log.exception("정리 작업 실패")

    def prune(self) -> dict:
        out = prune_db(self.cfg.db, self.cfg.retention_days)
        st = self.app.state.sessions.store if self.app else None
        if st is not None:
            out["live_sessions"] = st.prune(self.app.state.sessions.idle_ttl)
        log.info("보존 기간 %s일 정리: %s", self.cfg.retention_days, out)
        return out

    def _start_side(self) -> None:
        c = self.cfg
        self.prune()
        if self.scheduler:
            self.scheduler.start()
        if self.admin_app is not None:
            self.admin_server = uvicorn.Server(uvicorn.Config(self.admin_app, host=c.admin_bind[0], port=c.admin_bind[1],
                                                              log_level="warning", access_log=False, proxy_headers=False,
                                                              server_header=False))
            t = threading.Thread(target=self.admin_server.run, name="axis-admin", daemon=True)
            t.start()
            self.threads.append(t)
        if c.demo_sites:
            from axis.bundle import demo_sites
            self.demo = demo_sites.start(c.public_url, c.demo_bind, c.demo_port)
            log.info("데모 사이트: %s", ", ".join(f"{d['site']} {d['url']}" for d in self.demo))
        t = threading.Thread(target=self._housekeeping, name="axis-housekeeping", daemon=True)
        t.start()
        self.threads.append(t)

    def _main_server(self) -> uvicorn.Server:
        c = self.cfg
        # proxy_headers=False: X-Forwarded-For는 limits.client_ip가 proxy_hops/trusted_proxies 규칙으로만 본다
        return uvicorn.Server(uvicorn.Config(self.app, host=c.host, port=c.port, log_level="warning", access_log=False,
                                             proxy_headers=False, server_header=False))

    def serve(self) -> None:
        """블록(주 스레드, SIGINT/SIGTERM은 uvicorn이 받음)."""
        try:
            self._start_side()
        except Exception:
            self.stop()
            raise
        self.server = self._main_server()

        def graceful(signum, _frame):
            # uvicorn은 SIGINT/SIGTERM을 잡아 정상 종료한 뒤 원래 처리기를 되돌리고 같은 신호를 다시 낸다(uvicorn 0.29+).
            # 원래 처리기를 이것으로 두면 그 신호가 SystemExit(0)이 되어 아래 finally(스케줄러 자식 정리, 잠금 해제)가 돈다
            raise SystemExit(0)
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, graceful)
        log.info("AXIS bundle :%s (admin %s, scheduler %s, demo sites %s)", self.cfg.port,
                 f"{self.cfg.admin_bind[0]}:{self.cfg.admin_bind[1]}" if self.admin_app else "off",
                 "on" if self.scheduler else "off", "on" if self.demo else "off")
        try:
            self.server.run()
        finally:
            self.stop()

    def start_background(self, timeout: float = 15) -> "Unit":
        try:
            self._start_side()
        except Exception:
            self.stop()
            raise
        self.server = self._main_server()
        t = threading.Thread(target=self.server.run, name="axis-main", daemon=True)
        t.start()
        t0 = time.time()
        while not self.server.started or (self.admin_server and not self.admin_server.started):
            if time.time() - t0 > timeout:
                raise StartError("서버가 제때 안 뜸")
            time.sleep(0.05)
        return self

    def stop(self) -> None:
        self._stop.set()
        if self.scheduler:
            self.scheduler.stop()
        for srv in (self.admin_server, self.server):
            if srv is not None:
                srv.should_exit = True
        for d in self.demo:
            d["server"].shutdown()
            d["server"].server_close()
        self.demo = []
        if self.lock:
            self.lock.release()
            self.lock = None
