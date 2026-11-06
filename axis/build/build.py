"""build_graph(): 브라우저 띄우기 → 클릭 BFS → 스키마 모델 → 버전 디렉터리 → 검증(오류 0 확인) → 지표."""
from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import version as pkg_version
from pathlib import Path
from urllib.parse import urlparse

from . import forms as F
from ..crawl import robots as RB
from ._paths import ROOT, models
from .browser import Browser
from .explore import Config, Explorer
from .risk import RiskRules
from .writer import to_models, write_version

M = models
TOOL_VERSION = "axis-builder/0.1.1"   # v0.1 = builder-v01.md (settle, prefetch, hover, scroll, iframe, rev3)
UA_NAME = "AXIS-builder"


class Robots:
    """robots.txt (한 번 읽음, axis.crawl.robots로 '*'/'$'/Allow 해석). 꺼져 있거나 못 읽으면(404 등) 전부 허용.
    AXIS-builder 묶음(없으면 '*')과 '*' 묶음 둘 다 허용해야 연다."""

    def __init__(self, start_url: str, enabled: bool, log=print):
        self.enabled, self.rp, self.status = enabled, None, "off"
        if not enabled:
            return
        p = urlparse(start_url)
        url = f"{p.scheme}://{p.netloc}/robots.txt"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA_NAME}), timeout=10) as r:
                text = r.read().decode("utf-8", "replace")
            g = RB.parse(text)
            self.rp = [RB.rules_for(g, UA_NAME), RB.rules_for(g, "*")]
            self.status = f"loaded {url}"
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):          # urllib.robotparser.read()와 같은 해석: 접근 거부면 전부 금지
                self.rp = [[(False, 1, RB._compile("/"))]]
                self.status = f"HTTP {e.code} -> disallow all"
            else:
                self.status = f"HTTP {e.code} -> allow all"
        except Exception as e:  # noqa: BLE001
            self.status = f"unavailable ({type(e).__name__}) -> allow all"
        log(f"[robots] {self.status}")

    def allowed(self, url: str) -> bool:
        return self.rp is None or all(RB.allowed(rules, url) for rules in self.rp)


def git_info() -> tuple[str | None, bool | None]:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
        return sha, dirty
    except Exception:  # noqa: BLE001
        return None, None


@dataclass
class BuildResult:
    version_dir: Path
    metrics: dict
    report: "M.Report"


def default_robots(url: str) -> bool:
    return (urlparse(url).hostname or "") not in ("localhost", "127.0.0.1", "::1")


async def abuild_graph(url: str, site: str, out: str | Path, *, depth: int = 2, max_states: int = 150,
                       max_clicks: int = 400, loads: int = 3, stability_threshold: float = 0.8, delay_ms: int = 300,
                       headless: bool = True, block_regex: list[str] | None = None, seed: int = 0,
                       respect_robots: bool | None = None, explore_search: bool = False, activate: bool = False,
                       skip_regex: list[str] | None = None,
                       block_media: bool = False, max_wall_s: float = 1800, max_page_loads: int = 1000, quiet_ms: int = 500,
                       max_wait_ms: int = 8000, account_role: str = "anon", page_budget_s: float = 120,
                       hover: bool = True, max_hovers: int = 8, scroll: int = 3, frames: bool = True,
                       log=print) -> BuildResult:
    from playwright.async_api import async_playwright

    t0 = time.monotonic()
    respect_robots = default_robots(url) if respect_robots is None else respect_robots
    cfg = Config(depth=depth, max_states=max_states, max_clicks=max_clicks, loads=loads,
                 stability_threshold=stability_threshold, delay_ms=delay_ms, quiet_ms=quiet_ms,
                 max_wait_ms=max_wait_ms, max_wall_s=max_wall_s, max_page_loads=max_page_loads,
                 explore_search=explore_search, page_budget_s=page_budget_s, hover=hover, max_hovers=max_hovers,
                 scroll=scroll, frames=frames)
    rules = RiskRules(block_regex or [], skip_regex or [])
    robots = Robots(url, respect_robots, log)
    if not robots.allowed(url):
        raise PermissionError(f"robots.txt disallows the start URL {url}")
    status = "ok"
    async with async_playwright() as pw:
        br = await Browser(pw, headless=headless, block_media=block_media).start()
        ex = Explorer(br, cfg, rules, robots, url, log)
        try:
            await ex.run(url)
        except Exception as e:  # noqa: BLE001 - 지금까지 본 것으로 partial/failed 버전을 쓴다
            ex.warn(f"E_BUILD_ABORTED {type(e).__name__}: {e}")
            status = "failed" if not ex.nodes else "partial"
        finally:
            fp = dict(br.fingerprint)
            page_loads = br.page_loads
            ex.c["doc_requests"] = br.doc_requests
            ex.c["goto_loads"] = br.page_loads
            ex.c["prefetch_requests_blocked"] = br.prefetch_blocked
            if br.offsite_redirects:
                ex.c["offsite_redirect_hops"] = len(br.offsite_redirects)
                ex.warn(f"W_OFFSITE_REDIRECT {len(br.offsite_redirects)} redirect hop(s) left the origin (route cannot block "
                        f"redirects), e.g. {br.offsite_redirects[0][:100]}")
            for k, v in br.settle_stats.items():
                ex.c[f"settle_{k}"] = v
            open_pages = len(br.ctx.pages)      # 1이어야 함 (팝업은 클릭마다 닫음)
            await br.close()
    if ex.cap_hits and status == "ok":
        status = "partial"
    if not ex.nodes:
        raise RuntimeError("no state observed; nothing to write: " + "; ".join(ex.warnings[-3:]))
    states, actions, merge_info = to_models(ex)
    wall = round(time.monotonic() - t0, 2)
    sha, dirty = git_info()
    config = {**asdict(cfg), "url": url, "site": site, "headless": headless, "block_regex": block_regex or [],
              **({"skip_regex": skip_regex} if skip_regex else {}),
              "respect_robots": respect_robots, "robots": robots.status, "block_media": block_media,
              "activate": activate, "loads_per_page": loads, "stability_threshold": stability_threshold,
              "volatile_region_ratio": M.VOLATILE_REGION_RATIO, "slot_fixtures": {"query": F.SEARCH_FIXTURE},
              "risk_patterns": rules.patterns}
    created = datetime.now(timezone.utc)
    ch = M.content_hash(states, actions)
    vid = f"{site}-{created:%Y%m%d}-{hashlib.sha1((ch + created.isoformat()).encode()).hexdigest()[:6]}"
    base = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    man_kw = dict(base_url=base, parent_id=None, created_at=created,
                  builder=M.BuilderInfo(method="click-bfs", config=config, seed=seed, git_sha=sha, git_dirty=dirty,
                                        tool_version=TOOL_VERSION),
                  env=M.EnvInfo(fingerprint=(f"{fp['browser']}; playwright/{pkg_version('playwright')}; "
                                             f"python/{platform.python_version()}; ua={fp['user_agent']}"),
                                browser=fp["browser"], viewport=fp["viewport"], locale=fp["locale"]),
                  account_role=account_role,
                  build_cost=M.BuildCost(wall_s=wall, clicks=ex.c["clicks"], page_loads=ex.c["doc_requests"], llm_calls=0),
                  build_status=status,
                  notes=f"click-BFS v0.1 depth={depth}; warnings={len(ex.warnings)}; caps={sorted(ex.cap_hits)}",
                  schema_rev=M.SCHEMA_REV)
    metrics = {"version_id": vid, "build_status": status, "wall_s": wall, "clicks": ex.c["clicks"],
               "page_loads": ex.c["doc_requests"], "goto_loads": page_loads, "open_pages_at_end": open_pages, "cap_hits": sorted(ex.cap_hits), "counters": dict(ex.c),
               "volatile_regions": {s.state_id: s.volatile_regions for s in states if s.volatile_regions},
               **merge_info, "warnings": ex.warnings}
    vdir = write_version(Path(out), site, vid, man_kw, states, actions)
    gv = M.load_version(vdir)
    rep = M.validate(gv)
    full = {**metrics, "validator_errors": rep.errors, "validator_warnings": rep.warnings, "validator_metrics": rep.metrics,
            "skipped_risky_actions": rep.metrics["unknown_dst_by_reason"].get("not_executed_risky", 0)}
    # build_metrics.json: content_hash 밖의 추가 파일. 빌드 때 한 번만 쓰고 고치지 않는다.
    (vdir / "build_metrics.json").write_text(json.dumps(full, ensure_ascii=False, indent=1, default=str) + "\n",
                                             encoding="utf-8")
    if activate and rep.ok:
        (Path(out) / site / "ACTIVE").write_text(vid + "\n", encoding="utf-8")
    return BuildResult(vdir, full, rep)


def build_graph(url: str, site: str, out: str | Path, **kw) -> BuildResult:
    """동기 래퍼. 인자는 abuild_graph와 같다."""
    return asyncio.run(abuild_graph(url, site, out, **kw))


def summary(res: BuildResult) -> str:
    m, vm = res.metrics, res.metrics["validator_metrics"]
    lines = [
        f"version: {res.version_dir}",
        f"status={m['build_status']} wall={m['wall_s']}s clicks={m['clicks']} page_loads={m['page_loads']} caps={m['cap_hits']}",
        f"states={vm['states']} actions={vm['actions']} by_kind={vm['actions_by_kind']}",
        f"reachable_from_entry={vm['reachable_states']}/{vm['states']} unknown_dst_rate={vm['unknown_dst_rate']} "
        f"(transition {vm['unknown_dst_rate_transition']}) by_reason={vm['unknown_dst_by_reason']}",
        f"skipped_risky={m['skipped_risky_actions']} risk={vm['risk']} inferred={vm['inferred_actions(observed_n=0)']} "
        f"collection_item={vm['collection_item_actions']} volatile_regions={m['volatile_regions']}",
        f"validator: errors={len(m['validator_errors'])} warnings={len(m['validator_warnings'])}",
    ]
    return "\n".join(lines)
