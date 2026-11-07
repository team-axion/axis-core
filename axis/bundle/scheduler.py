"""번들 스케줄러: pipeline.json 주기(cadence/cron)대로 `python -m axis.pipeline run`을 사이트마다 돌린다. docs/server-bundle.md §2.

- 한 번에 작업 하나(작업자 스레드 1개, 큐). 같은 사이트가 이미 큐/실행 중이면 또 넣지 않는다.
- 작업 = 자식 프로세스 `python -m axis.pipeline run --site S --url <검사한 url> --out <maps>`. 빌드/브라우저는 자식 안에서만 돈다
  (서버 프로세스 메모리와 분리, 끝나면 브라우저까지 정리). 자식이 사이트별 run 잠금(axis/pipeline/lock.py)을 잡으므로 cron·손 명령과도 안 겹친다.
  잠금이 잡혀 있으면 자식은 아무것도 안 하고 4로 끝난다(여기서는 'locked'로 기록). 시간 상한(max_run_s)을 넘으면 프로세스 묶음을 죽인다.
- 끝나면 on_done()(서버의 LiveMaps.refresh)을 불러 새 ACTIVE를 바로 집게 한다(자동 확인 주기를 안 기다림).
- 허용 목록(SSRF/예의): 사이트는 지도 루트의 pipeline.json에 있는 것만, url은 그 파일 값만(요청으로 URL을 받지 않음).
  loopback(127.0.0.0/8, ::1, localhost) 출처 = 로컬 픽스처라 기본 허용. 그 밖의 출처는 allow_origins에 정확히 적었을 때만,
  그리고 외부 수집 규칙을 다 지킬 때만(check_site): 지연 >= 1000 ms(빌더 --delay-ms, replay delay_ms), robots 무시 금지,
  폼 채우기 금지(--safe-forms, --explore-search), 익명(--account-role anon), --headed 금지, 문서 로드 상한(--max-page-loads <= guard_cap),
  siteguard 장부에 정지(429/403/captcha) 기록이 없을 것. 실사이트 작업은 AXIS_SITE_GUARD(live, 상한, 1초 간격, robots)를 켜고 돈다.
- pipeline.json의 schedule.command(임의 명령)는 쓰지 않는다(파일 한 줄로 셸 명령을 돌리게 하지 않으려고).
- 시각은 이 프로세스의 지역 시간(컨테이너는 TZ 기본 UTC). 서버가 꺼져 있던 동안 놓친 시각은 따라잡지 않는다.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from axis.build._paths import ROOT
from axis.pipeline import config as C
from axis.pipeline import lock as LK
from axis.pipeline import schedule as S

log = logging.getLogger("axis.bundle")
SITE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SECRET_ENV = ("AXIS_ADMIN_TOKEN", "AXIS_ADMIN_TOKEN_FILE", "AXIS_SESSION_KEY", "AXIS_SESSION_KEY_FILE")
MIN_DELAY_MS = 1000


# ───────────── cron ─────────────
def _field(spec: str, lo: int, hi: int) -> set[int]:
    out: set[int] = set()
    for part in spec.split(","):
        rng, _, step = part.partition("/")
        st = int(step) if step else 1
        if st < 1:
            raise ValueError(f"cron 걸음 {part!r}")
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            a, b = (int(x) for x in rng.split("-", 1))
        else:
            a = b = int(rng)
            if step:
                b = hi
        if a < lo or b > hi or a > b:
            raise ValueError(f"cron 범위 밖 {part!r} ({lo}-{hi})")
        out.update(range(a, b + 1, st))
    return out


def cron_match(expr: str, t: datetime) -> bool:
    """표준 5칸 cron(분 시 일 월 요일). 요일 0과 7은 일요일. 일/요일이 둘 다 '*'가 아니면 둘 중 하나만 맞아도 됨(표준)."""
    f = expr.split()
    if len(f) != 5:
        raise ValueError(f"cron은 5칸: {expr!r}")
    mi, hr, dom, mon, dow = f
    dows = {d % 7 for d in _field(dow, 0, 7)}
    wd = (t.weekday() + 1) % 7                      # 파이썬 월=0 → cron 일=0
    if t.minute not in _field(mi, 0, 59) or t.hour not in _field(hr, 0, 23) or t.month not in _field(mon, 1, 12):
        return False
    d_ok, w_ok = t.day in _field(dom, 1, 31), wd in dows
    if dom != "*" and dow != "*":
        return d_ok or w_ok
    return d_ok and w_ok


# ───────────── 허용 목록 / 외부 수집 규칙 ─────────────
def origin(url: str) -> str:
    u = urlparse(url)
    port = f":{u.port}" if u.port and (u.scheme, u.port) not in (("http", 80), ("https", 443)) else ""
    return f"{u.scheme}://{(u.hostname or '').lower()}{port}"


def is_loopback(url: str) -> bool:
    h = (urlparse(url).hostname or "").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def builder_namespace(args: list[str]):
    """빌더 argparse로 builder_args를 해석한 Namespace, 실패면 이유 문자열. 파이프라인이 붙이는 --url/--site/--out은 자리만 채움."""
    import contextlib
    import io
    from axis.build.cli import parser
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf):
            return parser().parse_args([*args, "--url", "http://x.invalid/", "--site", "s", "--out", "o"])
    except SystemExit:
        return (buf.getvalue().strip().splitlines() or ["argparse 오류"])[-1][:200]


def guard_dir(maps_root: Path, site: str) -> Path:
    return Path(maps_root) / site / "pipeline" / "guard"


def check_site(maps_root: Path, site: str, allow_origins: list[str], guard_cap: int) -> dict:
    """-> {site, ok, why, url, origin, loopback, cron}. ok=False면 why에 이유(스케줄도 /admin/run도 안 돌림)."""
    out = {"site": site, "ok": False, "why": "", "url": None, "origin": None, "loopback": None, "cron": None}
    if not SITE_RE.match(site or ""):
        out["why"] = "사이트 이름 모양이 아님"
        return out
    p = C.config_path(maps_root, site)
    if not p.exists():
        out["why"] = "pipeline.json 없음"
        return out
    try:
        cfg = C.load_config(maps_root, site)
        out["cron"] = S.cron_expr(cfg["schedule"])
    except Exception as e:  # noqa: BLE001
        out["why"] = f"pipeline.json 오류: {type(e).__name__}: {e}"
        return out
    url = cfg.get("url")
    if not url or urlparse(url).scheme not in ("http", "https") or not urlparse(url).hostname:
        out["why"] = "pipeline.json url이 http(s) 주소가 아님"
        return out
    out.update(url=url, origin=origin(url), loopback=is_loopback(url))
    args = [str(a) for a in cfg["builder_args"]]
    if out["loopback"]:
        out["ok"] = True
        return out
    # 실사이트: 명시 허용 + 외부 수집 규칙 전부. 빌더 인자는 빌더 자신의 argparse로 해석한다(줄임말 '--delay 0', 마지막 값이
    # 이기는 규칙까지 빌더와 똑같이 보려고, 리뷰 M1). 해석이 안 되면(모르는 옵션/모호한 줄임말) 거부
    allowed = {origin(o) for o in allow_origins if o}
    bad = []
    if out["origin"] not in allowed:
        bad.append(f"출처 {out['origin']}가 허용 목록(AXIS_ALLOW_ORIGINS)에 없음")
    ns = builder_namespace(args)
    if isinstance(ns, str):
        bad.append(f"builder_args 해석 실패: {ns}")
    else:
        if ns.delay_ms < MIN_DELAY_MS:
            bad.append(f"builder_args --delay-ms >= {MIN_DELAY_MS} 필요 (지금 {ns.delay_ms})")
        if ns.robots is False:
            bad.append("실사이트에 --ignore-robots 금지")
        if ns.safe_forms:
            bad.append("실사이트에 --safe-forms 금지")
        if ns.explore_search:
            bad.append("실사이트에 --explore-search 금지")
        if not ns.headless:
            bad.append("실사이트에 --headed 금지")
        if ns.account_role != "anon":
            bad.append("익명(--account-role anon)만")
        if ns.max_page_loads > guard_cap:
            bad.append(f"builder_args --max-page-loads <= {guard_cap} 필요 (지금 {ns.max_page_loads})")
    if cfg["gate"]["replay"].get("enabled", True) and int(cfg["gate"]["replay"].get("delay_ms") or 0) < MIN_DELAY_MS:
        bad.append(f"gate.replay.delay_ms >= {MIN_DELAY_MS} 필요")
    from axis.build.siteguard import site_stopped
    stop = site_stopped(guard_dir(maps_root, site))
    if stop:
        bad.append(f"siteguard 정지 기록: {stop} (사람이 확인하고 장부를 치울 때까지 안 돌림)")
    out["ok"], out["why"] = not bad, "; ".join(bad)
    return out


def guard_config(maps_root: Path, site: str, url: str, cap: int, run_tag: str) -> Path:
    """실사이트 작업용 siteguard 설정(live, 이 작업 장부, 상한, 1초 간격, robots). 빌더와 replay 게이트가 같이 쓴다."""
    d = guard_dir(maps_root, site)
    d.mkdir(parents=True, exist_ok=True)
    cfg = {"site": site, "host": urlparse(url).hostname, "mode": "live", "phase": f"sched-{run_tag}", "cap": cap,
           "ledger": str(d / f"ledger-sched-{run_tag}.jsonl"), "har_dir": str(d / "har"), "record_har": False,
           "delay_ms": MIN_DELAY_MS, "block_media": True, "robots_agents": []}
    p = d / f"guard-sched-{run_tag}.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


# ───────────── 스케줄러 ─────────────
class Scheduler:
    def __init__(self, maps_root: Path, *, sites: Optional[list[str]] = None, allow_origins: tuple = (),
                 max_run_s: float = 3600, guard_cap: int = 150, tick_s: float = 30,
                 on_done: Optional[Callable[[], object]] = None, python: str = sys.executable,
                 extra_args: tuple = ()):
        """sites: 스케줄할 사이트(None = 지도 루트에서 pipeline.json이 있고 check_site를 통과하는 것 전부).
        extra_args: 자식 run에 덧붙일 인자(테스트용, 예: --no-replay). 빌더 인자 금지 규칙은 run.py가 그대로 검사."""
        self.root, self.sites, self.allow = Path(maps_root), sites, list(allow_origins)
        self.max_run_s, self.cap, self.tick_s, self.on_done, self.py = max_run_s, guard_cap, tick_s, on_done, python
        self.extra = list(extra_args)
        self.q: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self.pending: set[str] = set()
        self.running: Optional[dict] = None
        self.last: dict[str, dict] = {}             # site -> 마지막 작업 기록
        self.fired: dict[str, str] = {}             # site -> 마지막으로 cron이 넣은 분('%Y%m%d%H%M')
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self.threads: list[threading.Thread] = []
        self.proc: Optional[subprocess.Popen] = None

    # 사이트 목록
    def candidates(self) -> list[str]:
        if self.sites is not None:
            return list(self.sites)
        return sorted(d.name for d in self.root.iterdir() if (d / "pipeline.json").exists()) if self.root.is_dir() else []

    def check(self, site: str) -> dict:
        res = check_site(self.root, site, self.allow, self.cap)
        if res["ok"] and self.sites is not None and site not in self.sites:
            res.update(ok=False, why="AXIS_SCHEDULE_SITES 목록 밖")
        return res

    def enqueue(self, site: str, trigger: str) -> tuple[bool, str]:
        chk = self.check(site)
        if not chk["ok"]:
            return False, chk["why"]
        with self.lock:
            if site in self.pending or (self.running and self.running["site"] == site):
                return False, "이미 큐에 있거나 실행 중"
            try:                                     # 진짜 잠금으로 확인(파일 내용만 보면 다른 호스트/컨테이너의 죽은 기록에 막힘, 리뷰 M2)
                probe = LK.FileLock(LK.run_lock_path(self.root / site), what="scheduler probe").acquire()
                if probe.stale:
                    log.warning("run 잠금에 앞 프로세스 기록이 남아 있었음(놓지 않고 죽음): %s", probe.stale)
                probe.release()
            except LK.Locked as e:
                return False, f"다른 프로세스가 run 중: pid={e.holder.get('pid')} {e.holder.get('what', '')}"
            self.pending.add(site)
        self.q.put((site, trigger))
        return True, "queued"

    def tick(self, now: Optional[datetime] = None) -> list[str]:
        """지금 분에 맞는 사이트를 큐에 넣는다(같은 분에 두 번 안 넣음). 넣은 사이트 목록."""
        now = now or datetime.now()
        stamp = now.strftime("%Y%m%d%H%M")
        out = []
        for site in self.candidates():
            chk = self.check(site)
            if not chk["ok"] or not chk["cron"] or self.fired.get(site) == stamp:
                continue
            try:
                due = cron_match(chk["cron"], now)
            except ValueError as e:
                log.warning("스케줄 %s cron 오류: %s", site, e)
                continue
            if due:
                self.fired[site] = stamp
                ok, why = self.enqueue(site, "cron")
                if ok:
                    out.append(site)
                else:
                    self._record(site, {"trigger": "cron", "outcome": "skipped", "why": why})
        return out

    # 실행
    def _record(self, site: str, row: dict) -> dict:
        row = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "site": site, **row}
        self.last[site] = row
        p = self.root / site / "pipeline" / "scheduler.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def run_job(self, site: str, trigger: str) -> dict:
        chk = self.check(site)                      # 큐에 있는 동안 설정이 바뀌었을 수 있어서 다시
        if not chk["ok"]:
            return self._record(site, {"trigger": trigger, "outcome": "refused", "why": chk["why"]})
        env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
        env["AXIS_PIPELINE_BY"] = f"bundle-scheduler:{trigger}"
        env.pop("AXIS_SITE_GUARD", None)
        tag = time.strftime("%Y%m%dT%H%M%S")
        if not chk["loopback"]:
            env["AXIS_SITE_GUARD"] = str(guard_config(self.root, site, chk["url"], self.cap, tag))
        cmd = [self.py, "-m", "axis.pipeline", "run", "--site", site, "--url", chk["url"], "--out", str(self.root.resolve()),
               *self.extra]
        logp = self.root / site / "pipeline" / "scheduler.log"
        logp.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        with self.lock:
            self.running = {"site": site, "trigger": trigger, "started": time.time()}
        try:
            with logp.open("a", encoding="utf-8") as lf:
                lf.write(f"\n=== {tag} {trigger} {' '.join(cmd[1:])}\n")
                lf.flush()
                self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=lf, stderr=subprocess.STDOUT,
                                             start_new_session=True)
                try:
                    rc = self.proc.wait(timeout=self.max_run_s)
                    killed = False
                except subprocess.TimeoutExpired:
                    os.killpg(self.proc.pid, signal.SIGKILL)   # 빌더/브라우저 자식까지
                    rc, killed = self.proc.wait(), True
        finally:
            self.proc = None
            with self.lock:
                self.running = None
        outcome = {0: "published_or_noop", 3: "candidate", 2: "failed", 1: "usage", 4: "locked"}.get(rc, f"rc{rc}")
        if killed:
            outcome = "timeout_killed"
        last_run = None
        runs = self.root / site / "pipeline" / "runs.jsonl"
        if runs.exists() and rc in (0, 2, 3):
            lines = [x for x in runs.read_text(encoding="utf-8").splitlines() if x.strip()]
            if lines:
                r = json.loads(lines[-1])
                last_run = {k: r.get(k) for k in ("run_id", "outcome", "why", "version_id", "active_before", "active_after")}
                if r.get("outcome") in ("published", "noop"):
                    outcome = r["outcome"]
        row = self._record(site, {"trigger": trigger, "outcome": outcome, "rc": rc, "wall_s": round(time.monotonic() - t0, 1),
                                  "run": last_run, "log": str(logp)})
        if self.on_done:
            try:
                self.on_done()
            except Exception:  # noqa: BLE001
                log.exception("스케줄 작업 뒤 refresh 실패")
        return row

    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                site, trigger = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            with self.lock:
                self.pending.discard(site)
            try:
                row = self.run_job(site, trigger)
                log.info("스케줄 작업 %s (%s): %s", site, trigger, row.get("outcome"))
            except Exception:  # noqa: BLE001
                log.exception("스케줄 작업 %s 실패", site)

    def _ticker(self) -> None:
        while not self._stop.wait(self.tick_s):
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("스케줄 tick 실패")

    def start(self) -> None:
        for fn, name in ((self._worker, "axis-sched-worker"), (self._ticker, "axis-sched-tick")):
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
            self.threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        p = self.proc
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def alive(self) -> bool:
        return bool(self.threads) and all(t.is_alive() for t in self.threads)

    def status(self) -> dict:
        with self.lock:
            return {"running": dict(self.running) if self.running else None, "pending": sorted(self.pending),
                    "alive": self.alive(), "last": dict(self.last), "max_run_s": self.max_run_s, "guard_cap": self.cap,
                    "allow_origins": [origin(o) for o in self.allow]}
