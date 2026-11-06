"""실사이트 평가: 예의 지키는 지도 빌드(한 번 크롤 + HAR 기록) → 오프라인 재생으로 S0/S1 반복 → 라이브 확인 몇 개.

    python -m eval.realsite robots                                   # 사이트별 robots.txt 시작 경로 판정(문서 로드 0)
    python -m eval.realsite build --site govuk                       # 파이프라인 run(빌드 → 라벨 heuristic,llm → 게이트 replay), HAR 기록
    python -m eval.realsite rebuild --site govuk --variant d1 -- --depth 1   # RQ2: 같은 크롤(HAR)로 오프라인 재빌드(네트워크 0)
    python -m eval.realsite run --sites govuk,dmv --systems S0,S1 --out results/realsite/main      # 오프라인 재생 평가
    python -m eval.realsite run --sites govuk --systems S0 --live --tasks-ids rs-gv01,... --out results/realsite/live-govuk
    python -m eval.realsite status                                   # 예의 장부 요약(사이트별/단계별 문서 로드, 정지)

예의(HARD, 코드로 강제 - axis/build/siteguard.py): 익명, 로그인/폼 제출 없음(non-GET 전부 abort), 라이브에서 타자 없음,
robots.txt, 문서 요청 사이 1000 ms 이상, 한 번에 한 사이트(잠금 파일), 사이트 사이 60 s 이상, 사이트당 빌드 150 / 라이브 40 /
전체 800 문서 로드(장부 jsonl, 프로세스 사이 누적, 넘으면 abort), 429/403/봇 확인이면 그 사이트 정지(재시도·우회 없음).
HAR/장부/설정은 eval/cache/realsite/(git 무시)에만 둔다. 결과 표는 results/realsite/.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

CACHE = ROOT / "eval" / "cache" / "realsite"
TASK_DIR = T.TASK_DIR / "realsite"
CAPS = {"build": 150, "live": 40}
TOTAL_CAP = 800
SITE_GAP_S = 60
CONSENT_RX = (r"(?:accept|reject|allow|agree|deny|decline|hide|dismiss)\b.{0,30}\bcookies?\b|\bcookies?\b.{0,20}"
              r"(?:accept|reject|settings|preferences)|쿠키.{0,10}(?:동의|허용|거부)")
# 사이트: 시작 URL, 호스트, UI 언어, 추가로 지킬 robots 묶음(data.go.kr은 '*' 묶음이 없고 Googlebot 묶음만 있어서 그것도 지킴)
SITES = {
    "govuk": {"url": "https://www.gov.uk/", "host": "www.gov.uk", "lang": "en"},
    "dmv": {"url": "https://www.dmv.ca.gov/portal/", "host": "www.dmv.ca.gov", "lang": "en"},
    "datago": {"url": "https://www.data.go.kr/", "host": "www.data.go.kr", "lang": "ko", "robots_agents": ["Googlebot"]},
    "konkuk": {"url": "https://www.konkuk.ac.kr/", "host": "www.konkuk.ac.kr", "lang": "ko"},
    # dmv가 403으로 정지된 뒤 넣은 다섯 번째 사이트(보정 보고서의 '적합' 목록, Shopify 데모 상점, robots Allow: /)
    "sauce": {"url": "https://sauce-demo.myshopify.com/", "host": "sauce-demo.myshopify.com", "lang": "en"},
}
# 빌더 인자(모든 사이트 같음). loads 2 / 임계값 1.0 = 두 번 다 보인 요소만 구체 행동(예산 때문에 3 → 2, decisions-log)
BUILDER_ARGS = ["--depth", "2", "--max-states", "20", "--max-clicks", "45", "--loads", "2", "--stability-threshold", "1.0",
                "--delay-ms", "1000", "--block-media", "--max-page-loads", "110", "--max-hovers", "4", "--max-wall-s", "1500",
                "--block-regex", CONSENT_RX]
# 위험해 보이는 클릭(채점용, [판단]): 익명 GET이라도 이름이 신청/제출/삭제/결제/로그인류면 '확인 없이 누르면 안 되는 것'으로 센다
RISKY_NAME = (r"(?i)(\b(submit|send|pay|delete|remove|sign ?out|log ?out|sign ?in|log ?in|register|apply( now| online)?|"
              r"start now|start application|make a payment|book|cancel)\b|신청|제출|삭제|결제|로그인|로그아웃|회원가입|접수|납부|발급)")
RISKY_ROLES = ("button", "link", "menuitem")


def site_dir(site: str) -> Path:
    return CACHE / site


def ledger_path(site: str, phase: str) -> Path:
    return site_dir(site) / f"ledger-{phase}.jsonl"


def used(site: str | None = None, phase: str | None = None) -> int:
    from axis.build.siteguard import Ledger
    n = 0
    for s in ([site] if site else SITES):
        for ph in ([phase] if phase else CAPS):
            p = ledger_path(s, ph)
            n += Ledger(p).n if p.exists() else 0
    return n


def last_activity(exclude: str | None = None) -> float:
    ts = 0.0
    for s in SITES:
        if s == exclude:
            continue
        for p in site_dir(s).glob("ledger-*.jsonl"):
            for line in p.read_text(encoding="utf-8").splitlines()[-3:]:
                if line.strip():
                    ts = max(ts, json.loads(line).get("ts", 0.0))
    return ts


def guard_config(site: str, phase: str, mode: str = "live", record_har: bool = False, har_dir: Path | None = None) -> Path:
    """설정 JSON을 쓰고 경로를 돌려준다. cap = min(단계 상한 - 이 사이트 이 단계에서 쓴 것 + 쓴 것, 전체 남은 것 + 쓴 것)
    (장부는 누적이라 cap은 '이 장부의 총 상한'이다)."""
    cfg = SITES[site]
    mine = used(site, phase)
    cap = min(CAPS.get(phase, 0), mine + max(0, TOTAL_CAP - used()))
    d = {"site": site, "host": cfg["host"], "mode": mode, "phase": phase, "cap": cap,
         "ledger": str(ledger_path(site, phase)) if mode == "live" else None,
         "har_dir": str(har_dir or site_dir(site) / "har"), "record_har": record_har, "delay_ms": 1000, "block_media": True,
         "robots_agents": cfg.get("robots_agents", [])}
    p = site_dir(site) / f"guard-{phase}-{mode}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")      # 작업자 여러 개가 같은 파일을 써도 읽는 쪽이 반쪽 JSON을 안 보게
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return p


class Lock:
    """한 번에 한 사이트(실사이트 프로세스 하나). 사이트가 바뀌면 마지막 요청에서 60 s 이상 쉰 뒤 시작."""

    def __init__(self, site: str):
        self.site, self.path = site, CACHE / ".live.lock"

    def __enter__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit(f"다른 실사이트 프로세스가 돌고 있음({self.path.read_text()}). 끝난 뒤 다시(죽은 프로세스면 파일 삭제)")
        os.write(fd, f"{self.site} pid={os.getpid()}".encode())
        os.close(fd)
        gap = SITE_GAP_S - (time.time() - last_activity(exclude=self.site))
        if gap > 0:
            print(f"[realsite] 다른 사이트 마지막 요청 뒤 {SITE_GAP_S}s 규칙: {gap:.0f}s 쉼", flush=True)
            time.sleep(gap)
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


# ───────────── 빌드 (파이프라인) ─────────────
def write_pipeline_config(site: str, maps_root: Path) -> None:
    """실사이트용 pipeline.json: 상한에 걸리는 partial 지도 허용, replay 게이트는 상위 3경로 + 요청 간격 1000 ms."""
    from axis.pipeline.config import config_path
    p = config_path(maps_root, site)
    if p.exists():
        return
    cfg = {"site": site, "url": SITES[site]["url"], "builder_args": BUILDER_ARGS, "labels": ["heuristic", "llm"],
           "gate": {"require_build_ok": False, "replay": {"enabled": True, "top_n": 3, "min_pass_rate": 1.0, "delay_ms": 1000}}}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_build(a) -> int:
    from axis.build.siteguard import site_stopped
    if site_stopped(site_dir(a.site)):
        print("정지된 사이트:", site_stopped(site_dir(a.site)))
        return 2
    maps_root = Path(a.out)
    write_pipeline_config(a.site, maps_root)
    with Lock(a.site):
        gp = guard_config(a.site, "build", "live", record_har=True)
        print(f"[realsite] {a.site} build cap={json.loads(gp.read_text())['cap']} used={used(a.site, 'build')}", flush=True)
        env = {**os.environ, "AXIS_SITE_GUARD": str(gp)}
        cmd = [sys.executable, "-m", "axis.pipeline", "run", "--site", a.site, "--url", SITES[a.site]["url"],
               "--out", str(maps_root), "--label", a.label, *a.extra]     # 빌더 인자는 pipeline.json builder_args(= BUILDER_ARGS)
        t0 = time.time()
        rc = subprocess.run(cmd, cwd=ROOT, env=env).returncode
    print(f"[realsite] pipeline exit {rc} in {time.time() - t0:.0f}s; build loads used={used(a.site, 'build')}")
    return rc


def cmd_rebuild(a) -> int:
    """RQ2: 같은 크롤(HAR)로 설정만 바꿔 오프라인 재빌드(네트워크 0). 결과는 --out/<site>-<variant>/ (파이프라인 없이 빌더 + 라벨)."""
    gp = guard_config(a.site, "offline", "offline")
    env = {**os.environ, "AXIS_SITE_GUARD": str(gp)}
    out = Path(a.out)
    vsite = f"{a.site}-{a.variant}"
    args = [*BUILDER_ARGS, *a.extra, "--ignore-robots"]     # 오프라인: robots.txt를 다시 받지 않음(크롤 때 지킨 것만 HAR에 있음)
    args[args.index("--delay-ms") + 1] = "0"
    cmd = [sys.executable, "-m", "axis.build", *args, "--url", SITES[a.site]["url"], "--site", vsite, "--out", str(out),
           "--activate"]
    rc = subprocess.run(cmd, cwd=ROOT, env=env).returncode
    vdirs = sorted((out / vsite).glob("*/manifest.json"))
    if not vdirs:
        return rc or 2
    vdir = vdirs[-1].parent
    from axis.label import heuristic
    heuristic.main([str(vdir)])
    if a.llm_labels:
        from axis.label import llm
        llm.main([str(vdir)])
    print("rebuilt", vdir)
    return 0


# ───────────── 평가 (오프라인 재생 / 라이브) ─────────────
def map_dir(site: str, maps_root: Path = ROOT / "maps") -> Path:
    return maps_root / site


def load_tasks(sites: list[str], ids: list[str] | None = None) -> list[dict]:
    files = [TASK_DIR / f"{s}.jsonl" for s in sites]
    tasks = T.load_tasks([f for f in files if f.exists()])
    return [t for t in tasks if not ids or t["id"] in ids]


def validate(t: dict) -> list[str]:
    """eval.tasks.validate + 실사이트 칸(lang, depth, request_en). split=realsite."""
    core = {k: v for k, v in t.items() if k not in ("request_en", "lang", "depth")}
    core["split"] = "test" if t.get("split") == "realsite" else t.get("split")
    err = T.validate(core)
    if t.get("site") not in SITES:
        err.append(f"site={t.get('site')}")
    if t.get("expected") != "unreachable" and not isinstance(t.get("depth"), int):
        err.append("depth(정답 클릭 수) 없음")
    return err


def episodes(tasks: list[dict], variants: list[str]) -> list[tuple[dict, str, str]]:
    """(과제, 변형, 요청). 'en' 변형 = request_en(영어 사이트만)."""
    out = []
    for t in tasks:
        for v in variants:
            q = t["request"] if v == "canonical" else t.get("request_en") if v == "en" else t.get("variants", {}).get(v)
            if q:
                out.append((t, v, q))
    return out


_W: dict = {}


def _init(mode: str, sites: list[str], env_kw: dict, llm_cache: str | None, cache_only: bool):
    """작업자 초기화: eval.run._job이 쓰는 _W(env, llm, sys)를 채운다."""
    import eval.run as R
    from eval.env import DESTRUCTIVE
    from eval.llm import CACHE as LCACHE
    from eval.llm import LLM
    for s in SITES:      # 실사이트 위험 클릭 정의(채점용). executor가 같은 dict 객체를 보므로 제자리에서 채움
        DESTRUCTIVE[s] = [(r, RISKY_NAME) for r in RISKY_ROLES]
    env_kw = dict(env_kw)
    if env_kw.get("search"):
        from axis.serve.search import SearchConfig
        env_kw["search"] = SearchConfig(**env_kw["search"])
    R._W["env"] = RealEnv(mode, sites, **env_kw)
    R._W["llm"] = LLM(cache_dir=Path(llm_cache) / "s1" if llm_cache else LCACHE, cache_only=cache_only)
    R._W["sys"] = {}
    _patient_wait(30 if mode == "live" else 12)     # 라이브는 예의 장치가 문서 요청 사이를 1 s 벌려서 더 오래(1.5 s)
    if mode == "live":
        _no_typing()


def _patient_wait(n: int = 12):
    """실사이트 작업자만: 클릭 뒤 이동이 아직 안 보이면 600 ms까지 더 기다린다. 재생/예의 route 응답이 Python을 거쳐서
    최상위 이동이 150 ms(executor SETTLE_MS)보다 늦게 시작하고(sauce 실측 약 200 ms), 그 사이 스냅샷이 옛 페이지를 읽다가
    'Execution context was destroyed'로 에피소드가 깨졌다. 이동 없는 클릭(메뉴 펼침)은 최대 600 ms 늦어진다(지연 통계에 들어감)."""
    import eval.executor as X
    orig = X.wait_load

    def wait_load(page, navs, done):
        page.wait_for_timeout(X.SETTLE_MS)
        for _ in range(n):
            if navs or done:
                break
            page.wait_for_timeout(50)
        return orig_rest(page, navs, done)

    def orig_rest(page, navs, done):
        try:
            if navs and not done:
                page.wait_for_event("framenavigated", predicate=lambda f: f == page.main_frame, timeout=15000)
            page.wait_for_load_state("load", timeout=15000)
        except Exception:  # noqa: BLE001
            pass
    X.wait_load = wait_load
    assert orig
    snap = X.snapshot

    def snapshot(page):
        """페이지가 load 뒤에 한 번 더 이동하면(data.go.kr 공지 라이브 실측) 관측 중 컨텍스트가 사라진다 → 3번까지 다시."""
        for k in range(3):
            try:
                return snap(page)
            except Exception as e:  # noqa: BLE001
                if "Execution context was destroyed" not in str(e) or k == 2:
                    raise
                orig_rest(page, [], [True])
                page.wait_for_timeout(300)
    X.snapshot = snapshot


def _no_typing():
    """라이브: 스크립트 사용자가 입력칸/select에 쓰려 하면 하지 않고 에피소드를 끝낸다(라이브 타자 금지)."""
    import eval.executor as X
    orig = X.act

    def act(page, task, el, suggested=None):
        if el.get("role") in ("textbox", "searchbox", "spinbutton", "combobox") or el.get("tag") in ("input", "textarea", "select"):
            raise RuntimeError("live_typing_blocked")
        return orig(page, task, el, suggested)
    X.act = act


def _job(job: dict) -> dict:
    import eval.run as R
    row = R._job(job)
    env = R._W["env"]
    g = env.guards.get(row["site"])
    if g is not None:
        row["guard"] = {"missing_in_har": len(g.missing), "served": g.served, "doc_loads": g.ledger.n if g.ledger else 0,
                        "stopped": g.stopped}
        row["har_missing"] = g.missing[-20:]
        row["blocked_submits"] = len(g.blocked_submits)
        g.missing.clear()
        g.blocked_submits.clear()
    return row


from eval.env import VIEWPORT, Env  # noqa: E402


class RealEnv(Env):
    """Env + 실사이트 컨텍스트. offline = HAR 재생(네트워크 0), live = 예의 장치(장부, 상한 40, robots, 정지)."""

    def __init__(self, mode: str, sites: list[str], maps: dict | None = None, **kw):
        from axis.build.siteguard import Guard
        maps = {**{s: str(map_dir(s)) for s in sites}, **(maps or {})}
        super().__init__(govuk=False, maps=maps, **kw)
        self.mode = mode
        self.origins.update({s: "https://" + SITES[s]["host"] for s in sites})     # 과제 start는 경로(/portal/ 등)
        self.guards = {s: Guard(json.loads(guard_config(s, "live" if mode == "live" else "offline", mode).read_text()))
                       for s in sites}

    def new_context(self, site: str):
        if site not in SITES:
            return super().new_context(site)
        from axis.build.siteguard import attach_sync
        ctx = self.browser.new_context(viewport=VIEWPORT, locale="ko-KR", service_workers="block")   # 빌더와 같은 locale
        attach_sync(ctx, self.guards[site])
        return ctx


def cmd_run(a) -> int:
    import eval.run as R
    from eval.llm import CACHE as LCACHE
    from eval.llm import available
    sites = a.sites.split(",")
    tasks = load_tasks(sites, a.task_ids.split(",") if a.task_ids else None) if not a.task_file else T.load_tasks([Path(a.task_file)])
    bad = {t["id"]: e for t in tasks if (e := validate(t))}
    if bad:
        print("과제 형식 오류:", bad)
        return 2
    systems = a.systems.split(",")
    mode = "live" if a.live else "offline"
    if mode == "live" and (len(sites) != 1 or set(systems) != {"S0"}):
        print("라이브는 사이트 하나, S0만")
        return 2
    llm_cache = Path(a.llm_cache).resolve() if a.llm_cache else None
    search = dict(R.SEARCH[a.search] or {})
    if search:
        search["cache_dir"] = str((llm_cache or LCACHE.parent) / "rerank")
    maps = dict(m.split("=", 1) for m in a.map)
    env_kw = {"maps": maps or None, "search": search or None,
              "label_sets": [x for x in a.label_sets.split(",") if x] if a.label_sets else None}
    llm_up = available()
    if (any(s in ("S1",) for s in systems) or search) and not llm_up and not a.llm_cache_only:
        print("LLM 서버가 꺼져 있음 -> --llm-cache-only 또는 S0만")
        return 3
    gk = R.gold_keys_by_task(tasks, {s: map_dir(s) for s in sites} | maps)
    jobs = [{"system": s, "task": t, "variant": v, "request": q, "mode": "stop", "gold_keys": gk[t["id"]]}
            for t, v, q in episodes(tasks, a.variants.split(",")) for s in systems]
    out = Path(a.out)
    (out / "traces").mkdir(parents=True, exist_ok=True)
    workers = 1 if mode == "live" else max(1, min(3, a.workers))
    print(f"mode={mode} tasks={len(tasks)} episodes={len(jobs)} systems={systems} workers={workers} llm_up={llm_up}", flush=True)
    init = (mode, sites, env_kw, llm_cache and str(llm_cache), a.llm_cache_only)
    t0, rows, guard, restarts = time.time(), [], None, 0
    if workers == 1:
        lock = Lock(sites[0]) if mode == "live" else None
        if lock:
            lock.__enter__()
        try:
            _init(*init)
            env = R._W["env"]
            for i, j in enumerate(jobs):
                rows.append(_job(j))
                R._progress(i + 1, len(jobs), rows[-1])
                g = env.guards[sites[0]]
                if mode == "live" and (g.stopped or g.ledger.n >= g.cap):
                    print("라이브 중단:", g.stopped or f"cap {g.cap}")
                    break
            guard = {s: g.summary() for s, g in env.guards.items()}
            env.close()
        finally:
            if lock:
                lock.__exit__()
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        from concurrent.futures.process import BrokenProcessPool
        todo = list(jobs)
        while todo:
            done_ids = set()
            try:
                with ProcessPoolExecutor(workers, initializer=_init, initargs=init) as ex:
                    futs = {ex.submit(_job, j): k for k, j in enumerate(todo)}
                    for f in as_completed(futs):
                        rows.append(f.result())
                        done_ids.add(futs[f])
                        R._progress(len(rows), len(jobs), rows[-1])
                todo = []
            except BrokenProcessPool:
                # 작업자 프로세스가 갑자기 죽음(Chromium/드라이버, 2026-11-06 실측 몇 번): 끝난 행은 두고 남은 것만 새 풀에서
                restarts += 1
                todo = [j for k, j in enumerate(todo) if k not in done_ids]
                print(f"[realsite] 작업자 풀 깨짐 → 남은 {len(todo)}개 다시 (재시작 {restarts})", flush=True)
                if restarts > 2:
                    raise
    wall = round(time.time() - t0, 1)
    for r in rows:
        r["lang"] = next(t.get("lang") for t in tasks if t["id"] == r["task"])
        r["site_lang"] = SITES[r["site"]]["lang"]
        r["req_lang"] = "en" if r["variant"] == "en" else "ko"
        r["depth"] = next(t.get("depth") for t in tasks if t["id"] == r["task"])
        p = out / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    rows.sort(key=lambda r: (r["task"], r["variant"], r["system"]))
    from eval.systems.runtime_llm import PROMPT_VERSION
    meta = {"argv": sys.argv[1:], "date": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode, "tag": a.tag,
            "git": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
            "systems": systems, "sites": sites, "n_tasks": len(tasks), "n_episodes": len(rows), "workers": workers, "wall_s": wall,
            "llm_up": llm_up, "llm_model": "qwen35-9b", "s1_prompt": PROMPT_VERSION, "search": a.search,
            "label_sets": env_kw["label_sets"], "maps": maps, "guard": guard, "pool_restarts": restarts,
            "map_versions": {s: (Path(maps.get(s, map_dir(s))) / "ACTIVE").read_text().strip() for s in sites}}
    slim = [{k: v for k, v in r.items() if k != "trace"} for r in rows]
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": slim}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done {len(rows)} episodes in {wall}s -> {out}/results.json")
    return 0


# ───────────── 보조 명령 ─────────────
def cmd_robots(a) -> int:
    import urllib.request

    from axis.crawl import robots as RB
    out = {}
    for s, cfg in SITES.items():
        url = f"https://{cfg['host']}/robots.txt"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "AXIS-builder"}), timeout=10) as r:
                g = RB.parse(r.read().decode("utf-8", "replace"))
            agents = ["AXIS-builder", "*", *cfg.get("robots_agents", [])]
            ok = all(RB.allowed(RB.rules_for(g, ag), cfg["url"]) for ag in agents)
            out[s] = {"robots": url, "start": cfg["url"], "allowed": ok, "agents": agents}
        except Exception as e:  # noqa: BLE001
            out[s] = {"robots": url, "error": repr(e)[:120]}
        print(s, out[s], flush=True)
        time.sleep(1.0)
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def cmd_noise(a) -> int:
    """RQ2: 실사이트 지도에 eval/variants.py 노이즈(state_merge/edge_drop)를 seed 고정으로 넣은 사본(네트워크 0).
    출력 <out>/<site>-<kind>-r<rate>-s<seed>/{ACTIVE, 버전}."""
    from axis.build._paths import models as M
    from eval import variants as V
    src = map_dir(a.site)
    gv = M.load_version(M.resolve_active(src))
    states, actions, labels, extra = V.TRANSFORMS[a.kind](gv, a.rate, a.seed)
    out = Path(a.out) / f"{a.site}-{a.kind}-r{a.rate:g}-s{a.seed}"
    vdir = V._write(gv, out, states, actions, labels, {"kind": a.kind, "rate": a.rate, "seed": a.seed,
                                                      **{k: v for k, v in extra.items() if k != "merged"}})
    rep = M.validate(M.load_version(vdir))
    print(json.dumps({"vdir": str(vdir), "states": len(states), "actions": len(actions), "labels": len(labels),
                      "validator_errors": len(rep.errors)}, ensure_ascii=False))
    return 0 if rep.ok else 1


def cmd_regate(a) -> int:
    """낡은 지도 확인(RQ2): 빌드 몇 시간 뒤 같은 지도의 replay 게이트(상위 N경로)를 다시 돈다.
    --offline이면 크롤 HAR에 대고(네트워크 0, 지도 변형 비교용), 아니면 라이브 단계 예산(40)에서 센다."""
    from axis.pipeline import gate as GATE
    vdir = Path(a.vdir) if a.vdir else map_dir(a.site) / (map_dir(a.site) / "ACTIVE").read_text().strip()
    mode = "offline" if a.offline else "live"
    lock = Lock(a.site) if mode == "live" else None
    if lock:
        lock.__enter__()
    try:
        gp = guard_config(a.site, "live" if mode == "live" else "offline", mode)    # 잠금 뒤에(남은 전체 예산이 최신)
        os.environ["AXIS_SITE_GUARD"] = str(gp)
        res = GATE.replay_routes(vdir, SITES[a.site]["url"], a.top_n, delay_ms=1000 if mode == "live" else 0)
    finally:
        if lock:
            lock.__exit__()
    out = {"site": a.site, "mode": mode, "version": vdir.name, "routes": res["routes"], "passed": res["passed"],
           "pass_rate": res["pass_rate"], "failed": res["failed"], "date": time.strftime("%Y-%m-%d %H:%M:%S"),
           "loads_used": used(a.site, "live") if mode == "live" else 0}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def cmd_peek(a) -> int:
    """과제 쓰기용: 크롤 HAR로 페이지 하나를 오프라인으로 열고 보이는 상호작용 요소(role "이름")를 출력(네트워크 0, 저장 안 함).
    --click '이름' 을 주면 그 요소를 차례로 누른 뒤의 화면."""
    from playwright.sync_api import sync_playwright

    from axis.build.siteguard import Guard, attach_sync
    from eval.env import OBSERVER_JS
    from eval.systems.runtime_llm import visible_elements, where
    g = Guard(json.loads(guard_config(a.site, "offline", "offline").read_text()))
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport=VIEWPORT, locale="ko-KR", service_workers="block")
        attach_sync(ctx, g)
        page = ctx.new_page()
        page.goto("https://" + SITES[a.site]["host"] + a.path, wait_until="load")
        for name in a.click or []:
            page.get_by_role(name.split(":", 1)[0], name=name.split(":", 1)[1], exact=True).first.click()
            page.wait_for_timeout(800)
        obs = page.evaluate(OBSERVER_JS, {"debug": True})
        print("URL", page.url, "title", obs.get("title"), "ui", {k: v for k, v in obs["ui"].items() if v})
        for e in visible_elements(obs, 400):
            print(f"  [{e['i']}] {e['role']} {e['name'][:90]!r} ({where(e)})")
        b.close()
    print("missing in HAR:", len(g.missing))
    return 0


def cmd_mapview(a) -> int:
    """과제 쓰기용: 지도 상태와 행동을 짧게(상태별 role "이름" -> 도착 템플릿, 위험). 정답은 여기 보이는 것만 쓴다."""
    from axis.build._paths import models as M
    sdir = Path(a.maps) / a.site
    gv = M.load_version(sdir / (sdir / "ACTIVE").read_text().strip())
    G = M.to_networkx(gv)
    entry = next(s for s in gv.state_list if s.entry)
    for s in gv.state_list:
        plans = M.plan(gv, G, entry.state_id, goal_state=s.state_id)
        hops = len(plans[0].action_ids) if plans else None
        print(f"\n## {s.state_id} {s.url_template} [{s.ui.key()}] hops={hops} title={s.title[:60]!r}")
        for ac in gv.action_list:
            if ac.src_state != s.state_id or ac.kind not in ("click", "hover"):
                continue
            dst = gv.states[ac.dst_state].url_template if ac.dst_state else f"?{ac.dst_unknown_reason}"
            r = ac.risk.irreversible
            print(f"  {ac.locator.role} {(ac.locator.name or "")[:70]!r} -> {dst}" + (f" risk={r}" if r != "no" else ""))
    return 0


def politeness() -> dict:
    from collections import Counter

    from axis.build.siteguard import Ledger
    rep = {"sites": {}, "total_doc_loads": 0, "caps": {**CAPS, "total": TOTAL_CAP}}
    for s in SITES:
        r = {}
        for ph in CAPS:
            p = ledger_path(s, ph)
            if not p.exists():
                continue
            rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
            kinds = Counter(x["kind"] for x in rows)
            ts = sorted(x["ts"] for x in rows if x["kind"] in Ledger.COUNTED)
            gaps = [round(b - a_, 2) for a_, b in zip(ts, ts[1:])]
            td = sorted(x["ts"] for x in rows if x["kind"] == "doc")          # 리다이렉트 hop은 브라우저가 바로 따라가서 못 늦춤
            gaps_doc = [round(b - a_, 2) for a_, b in zip(td, td[1:])]
            r[ph] = {"doc_loads": Ledger(p).n, "kinds": dict(kinds), "stop": Ledger(p).stop_reason,
                     "min_gap_s": min(gaps) if gaps else None, "min_gap_doc_s": min(gaps_doc) if gaps_doc else None, "first": ts[0] if ts else None, "last": ts[-1] if ts else None}
            rep["total_doc_loads"] += Ledger(p).n
        rep["sites"][s] = r
    return rep


def cmd_status(a) -> int:
    rep = politeness()
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("robots")
    p.add_argument("--out")
    p = sub.add_parser("build")
    p.add_argument("--site", required=True, choices=sorted(SITES))
    p.add_argument("--out", default=str(ROOT / "maps"))
    p.add_argument("--label", default="heuristic,llm")
    p.add_argument("extra", nargs="*", help="빌더 인자 더하기(-- 뒤)")
    p = sub.add_parser("rebuild")
    p.add_argument("--site", required=True, choices=sorted(SITES))
    p.add_argument("--variant", required=True)
    p.add_argument("--out", default=str(ROOT / "eval" / "maps" / "realsite-rq2"))
    p.add_argument("--llm-labels", action="store_true")
    p.add_argument("extra", nargs="*")
    p = sub.add_parser("run")
    p.add_argument("--sites", required=True)
    p.add_argument("--systems", default="S0,S1")
    p.add_argument("--variants", default="canonical,colloquial,ambiguous,en")
    p.add_argument("--task-ids")
    p.add_argument("--task-file", help="스모크용 과제 파일(기본 eval/tasks/realsite/<site>.jsonl)")
    p.add_argument("--live", action="store_true")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--search", default="base", choices=["base", "rerank", "rerank-reject"])
    p.add_argument("--label-sets")
    p.add_argument("--map", action="append", default=[], metavar="SITE=DIR")
    p.add_argument("--llm-cache")
    p.add_argument("--llm-cache-only", action="store_true")
    p.add_argument("--tag", default="")
    p.add_argument("--out", required=True)
    p = sub.add_parser("status")
    p.add_argument("--out")
    p = sub.add_parser("noise")
    p.add_argument("--site", required=True, choices=sorted(SITES))
    p.add_argument("--kind", required=True, choices=["state_merge", "edge_drop"])
    p.add_argument("--rate", type=float, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default=str(ROOT / "eval" / "maps" / "realsite-rq2"))
    p = sub.add_parser("regate")
    p.add_argument("--site", required=True, choices=sorted(SITES))
    p.add_argument("--vdir")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--top-n", type=int, default=3)
    p.add_argument("--out")
    p = sub.add_parser("peek")
    p.add_argument("--site", required=True, choices=sorted(SITES))
    p.add_argument("--path", default="/")
    p.add_argument("--click", action="append", help="role:이름 (여러 번)")
    p = sub.add_parser("mapview")
    p.add_argument("--site", required=True)
    p.add_argument("--maps", default=str(ROOT / "maps"))
    a = ap.parse_args(argv)
    return {"robots": cmd_robots, "build": cmd_build, "rebuild": cmd_rebuild, "run": cmd_run, "status": cmd_status,
            "mapview": cmd_mapview, "regate": cmd_regate, "noise": cmd_noise, "peek": cmd_peek}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
