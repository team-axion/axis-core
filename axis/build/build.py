"""build_graph(): 브라우저 띄우기 → 클릭 BFS → 스키마 모델 → 버전 디렉터리 → 검증(오류 0 확인) → 지표."""
from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import version as pkg_version
from pathlib import Path
from urllib.parse import urlparse

from . import forms as F
from ..crawl import robots as RB
from . import robotsfetch as RF
from . import safeforms as SF
from ._paths import ROOT, models
from .browser import Browser
from .explore import Config, Explorer
from .risk import RiskRules
from .writer import items as harvest_items_of, to_models, write_items, write_version

M = models
TOOL_VERSION = "axis-builder/0.2.0"   # v0.1 = builder-v01.md (settle, prefetch, hover, scroll, iframe, rev3), v0.2 = builder-v02.md
UA_NAME = RF.UA_NAME


class Robots:
    """robots.txt (빌드마다 한 번 읽음, robotsfetch: RFC 9309 — 5xx/연결 실패/시간 초과면 전부 금지, 429/503은 Retry-After 뒤
    한 번 더, 401/403 전부 금지, 404 등은 전부 허용). AXIS-builder 묶음(없으면 '*')과 '*' 묶음 둘 다 허용해야 연다."""

    def __init__(self, start_url: str, enabled: bool, log=print, sleep=time.sleep):
        self.enabled, self.rp, self.status = enabled, None, "off"
        if not enabled:
            return
        p = urlparse(start_url)
        self.rp, self.status = RF.fetch(f"{p.scheme}://{p.netloc}/robots.txt", [UA_NAME, "*"], sleep=sleep, log=log)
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
                       href_first: bool = True, prioritize: bool = True, split_budget: bool = True,
                       max_inplace_states: int = 0, inplace_load_share: float = 0.35, infer_href: bool = True,
                       hide_banners: bool = True, gates: bool = True, polite: bool | None = None,
                       safe_forms: bool = False, form_steps: int = 4, word_templates: str = "merge",
                       word_guard_tau: float = 0.5, word_guard_k: int = 8, harvest_items: int = 0,
                       title_pattern: bool = False, log=print) -> BuildResult:
    from playwright.async_api import async_playwright

    if safe_forms:          # 브라우저를 띄우기 전에 거절: 외부 사이트에서는 폼 입력 금지(docs/builder-coverage.md)
        SF.local_only(url)

    t0 = time.monotonic()
    respect_robots = default_robots(url) if respect_robots is None else respect_robots
    polite = respect_robots if polite is None else polite       # 실사이트(robots를 지킴)면 403 정지 / 429·503 감속
    cfg = Config(depth=depth, max_states=max_states, max_clicks=max_clicks, loads=loads,
                 stability_threshold=stability_threshold, delay_ms=delay_ms, quiet_ms=quiet_ms,
                 max_wait_ms=max_wait_ms, max_wall_s=max_wall_s, max_page_loads=max_page_loads,
                 explore_search=explore_search, page_budget_s=page_budget_s, hover=hover, max_hovers=max_hovers,
                 scroll=scroll, frames=frames, href_first=href_first, prioritize=prioritize, split_budget=split_budget,
                 max_inplace_states=max_inplace_states, inplace_load_share=inplace_load_share, infer_href=infer_href,
                 hide_banners=hide_banners, gates=gates, polite=polite, safe_forms=safe_forms, form_steps=form_steps,
                 word_templates=word_templates, word_guard_tau=word_guard_tau, word_guard_k=word_guard_k,
                 harvest_items=harvest_items, title_pattern=title_pattern)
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
            if ex.stop_reason:
                status = "partial" if ex.nodes else "failed"
            open_pages = len(br.ctx.pages)      # 1이어야 함 (팝업은 클릭마다 닫음)
            await br.close()
    if ex.cap_hits and status == "ok":
        status = "partial"
    if not ex.nodes:
        raise RuntimeError("no state observed; nothing to write: " + "; ".join(ex.warnings[-3:]))
    states, actions, merge_info = to_models(ex)
    item_rows = harvest_items_of(ex, states, actions, merge_info) if cfg.harvest_items > 0 else []
    merge_info.pop("_sid")
    merge_info.pop("_by_edge")
    if cfg.word_templates == "guard":
        merge_info["word_guard"] = {"tau": cfg.word_guard_tau, "k": cfg.word_guard_k, "decisions": ex.guard_log,
                                    "approved": sorted(ex.tm.approved), "rejected": sorted(ex.guard_rejected)}
    if cfg.harvest_items > 0:
        merge_info["items"] = {"harvested_links": len(ex.harvest), "items": len(item_rows),
                               "with_prebind": sum(any(len(r) > 1 for r in it.routes) for it in item_rows),
                               "states_with_items": len({it.state_id for it in item_rows})}
    wall = round(time.monotonic() - t0, 2)
    sha, dirty = git_info()
    config = {**asdict(cfg), "url": url, "site": site, "headless": headless, "block_regex": block_regex or [],
              **({"skip_regex": skip_regex} if skip_regex else {}),
              "respect_robots": respect_robots, "robots": robots.status, "block_media": block_media,
              "activate": activate, "loads_per_page": loads, "stability_threshold": stability_threshold,
              "volatile_region_ratio": M.VOLATILE_REGION_RATIO, "slot_fixtures": {"query": F.SEARCH_FIXTURE},
              "risk_patterns": rules.patterns,
              # safe-forms(opt-in, 로컬 사이트만): 쓴 규칙과 고정 더미 값. 꺼져 있으면 enabled False만
              "safe_forms_rules": ({"enabled": True, "form_steps": form_steps, "dummy_values": SF.DUMMY,
                                    "step_rx": SF.STEP_RX.pattern, "back_rx": SF.BACK_RX.pattern, "session_rx": SF.SESSION_RX.pattern,
                                    "steps": ex.c["safe_form_steps"], "get_steps": ex.c["safe_form_get_steps"],
                                    "probes": ex.c["safe_form_probes"], "precommit_links": ex.c["safe_form_precommit_links"],
                                    "commits_not_pressed": ex.c["safe_form_commits"]} if safe_forms else {"enabled": False}),
              # v0.2: 쿠키/동의 배너는 감지·숨김만(누르지 않음). 문서 수 = 배너를 본 문서 로드 수
              "consent_banners": {"rule": "BannerClick-style words + fixed/sticky or cookie-named ancestor; never clicked",
                                  "docs_detected": ex.c["consent_banner_docs"], "docs_hidden": ex.c["consent_banner_hidden_docs"],
                                  "texts": ex.banner_texts},
              "stop_reason": ex.stop_reason}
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
                  notes=(f"click-BFS v0.2 depth={depth}; warnings={len(ex.warnings)}; caps={sorted(ex.cap_hits)}"
                         + ("; safe-forms (local site: form steps dummy-filled, final buttons not pressed)" if safe_forms else "")
                         + (f"; consent banner detected on {ex.c['consent_banner_docs']} doc(s), hidden (CSS) on "
                            f"{ex.c['consent_banner_hidden_docs']}, never clicked" if ex.c["consent_banner_docs"] else "")),
                  schema_rev=M.SCHEMA_REV)
    metrics = {"version_id": vid, "build_status": status, "wall_s": wall, "clicks": ex.c["clicks"],
               "page_loads": ex.c["doc_requests"], "goto_loads": page_loads, "open_pages_at_end": open_pages, "cap_hits": sorted(ex.cap_hits), "counters": dict(ex.c),
               "volatile_regions": {s.state_id: s.volatile_regions for s in states if s.volatile_regions},
               "occluded_by_top": ex.occluded_by.most_common(8), "inplace_docs": ex.inplace_docs,
               **merge_info, "warnings": ex.warnings}
    vdir = write_version(Path(out), site, vid, man_kw, states, actions)
    if cfg.harvest_items > 0:
        write_items(vdir, item_rows, cfg.harvest_items)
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
