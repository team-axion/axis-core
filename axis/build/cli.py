"""python -m axis.build --url <start_url> --site <site_id> --out <maps_root> [...]"""
from __future__ import annotations

import argparse
import sys

from .build import build_graph, summary


def parser() -> argparse.ArgumentParser:
    """빌더 인자 해석기(main과 번들 스케줄러의 외부 수집 규칙 검사가 같이 씀: argparse 줄임말·마지막 값 규칙이 똑같게)."""
    ap = argparse.ArgumentParser(prog="python -m axis.build", description="AXIS click-BFS builder v0 (axis-graph/1)")
    ap.add_argument("--url", required=True, help="start URL (entry state)")
    ap.add_argument("--site", required=True, help="site id (maps/<site>/...)")
    ap.add_argument("--out", required=True, help="maps root directory")
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--max-states", type=int, default=150)
    ap.add_argument("--max-clicks", type=int, default=400)
    ap.add_argument("--max-wall-s", type=float, default=1800, help="wall-clock cap in seconds")
    ap.add_argument("--max-page-loads", type=int, default=1000,
                    help="stop clicking before goto loads + clicks could exceed this (polite cap for real sites)")
    ap.add_argument("--loads", type=int, default=3, help="fresh loads per URL-reachable state for stability")
    ap.add_argument("--stability-threshold", type=float, default=0.8)
    ap.add_argument("--delay-ms", type=int, default=300, help="polite delay before each navigation/click")
    ap.add_argument("--quiet-ms", type=int, default=500, help="wait-for-stability quiet window (DOM + network)")
    ap.add_argument("--max-wait-ms", type=int, default=8000, help="wait-for-stability cap")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--headless", dest="headless", action="store_true", default=True)
    g.add_argument("--headed", dest="headless", action="store_false")
    ap.add_argument("--block-regex", action="append", default=[], help="extra destructive-name regex (repeatable)")
    ap.add_argument("--skip-regex", action="append", default=[],
                    help="never click names matching this regex, without marking them risky (e.g. cookie consent; repeatable)")
    ap.add_argument("--seed", type=int, default=0)
    r = ap.add_mutually_exclusive_group()
    r.add_argument("--respect-robots", dest="robots", action="store_true", default=None,
                   help="honor robots.txt (default: on for non-localhost hosts)")
    r.add_argument("--ignore-robots", dest="robots", action="store_false")
    ap.add_argument("--explore-search", action="store_true", help="type 'test' into GET search forms and submit")
    ap.add_argument("--block-media", action="store_true", help="abort image/media/font requests")
    ap.add_argument("--account-role", default="anon")
    ap.add_argument("--activate", action="store_true", help="write maps/<site>/ACTIVE if validation has 0 errors")
    ap.add_argument("--page-budget-s", type=float, default=120, help="time budget for expanding one state")
    ap.add_argument("--no-hover", dest="hover", action="store_false", help="do not probe hover menus")
    ap.add_argument("--max-hovers", type=int, default=8, help="hover probes per state")
    ap.add_argument("--scroll", type=int, default=3, help="infinite scroll: max scrolls per new state (0 = off)")
    ap.add_argument("--no-frames", dest="frames", action="store_false", help="do not click inside same-origin iframes")
    # v0.2 (끄는 옵션은 v0.1 동작과 비교하는 측정용)
    ap.add_argument("--no-href-first", dest="href_first", action="store_false", help="click same-origin links instead of opening the href")
    ap.add_argument("--no-prioritize", dest="prioritize", action="store_false", help="candidates in DOM order")
    ap.add_argument("--no-split-budget", dest="split_budget", action="store_false", help="in-place states share max_states/page loads")
    ap.add_argument("--max-inplace-states", type=int, default=0, help="cap for in-place (menu/dialog/hover) states (0 = max_states//2)")
    ap.add_argument("--inplace-load-share", type=float, default=0.35, help="share of --max-page-loads in-place exploration may use")
    ap.add_argument("--no-infer-href", dest="infer_href", action="store_false", help="leave budget-skipped GET links as unknown")
    ap.add_argument("--no-hide-banners", dest="hide_banners", action="store_false", help="do not detect/hide cookie banners")
    ap.add_argument("--no-gates", dest="gates", action="store_false", help="no gate/boundary detection")
    ap.add_argument("--safe-forms", action="store_true",
                    help="LOCAL test sites only (loopback host, refused otherwise): fill multi-step forms with fixed dummy "
                         "values, advance next/continue steps and confirm-dialog openers past the depth limit, record final "
                         "buttons as irreversible without pressing them (docs/builder-coverage.md)")
    ap.add_argument("--form-steps", type=int, default=4, help="safe-forms: max chain of form steps / dialog openers")
    ap.add_argument("--word-templates", choices=("merge", "verify", "split", "guard"), default="merge",
                    help="URL sibling generalization for word path segments (not IDs): merge = /pages/about|terms|faq -> "
                         "/pages/* (default), verify = open one more instance per such template and split if its state "
                         "key differs, split = never merge word segments (docs/map-completeness.md §9), guard = keep word "
                         "segments literal until two opened instances have similar main-content structure (Jaccard >= "
                         "--word-guard-tau), then merge that template (docs/builder-templates.md)")
    ap.add_argument("--word-guard-tau", type=float, default=0.5, help="guard: main-content structure Jaccard threshold")
    ap.add_argument("--word-guard-k", type=int, default=8, help="guard: max opened instances of a rejected (split) template")
    ap.add_argument("--harvest-items", type=int, default=0,
                    help="collect up to N collection items per collection action from snapshots already taken (0 = off); "
                         "written to items/ (outside content_hash)")
    ap.add_argument("--title-pattern", action="store_true",
                    help="title of a state seen with several instance titles = common prefix + '…' + common suffix")
    ap.add_argument("--quiet", action="store_true", help="less progress output")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = parser()
    a = ap.parse_args(argv)
    if a.form_steps < 0:
        ap.error("--form-steps must be >= 0")
    if a.harvest_items < 0 or a.word_guard_k < 1 or not 0.0 <= a.word_guard_tau <= 1.0:
        ap.error("--harvest-items >= 0, --word-guard-k >= 1, 0 <= --word-guard-tau <= 1")
    res = build_graph(a.url, a.site, a.out, depth=a.depth, max_states=a.max_states, max_clicks=a.max_clicks,
                      loads=a.loads, stability_threshold=a.stability_threshold, delay_ms=a.delay_ms,
                      headless=a.headless, block_regex=a.block_regex, skip_regex=a.skip_regex, seed=a.seed, respect_robots=a.robots,
                      explore_search=a.explore_search, activate=a.activate, block_media=a.block_media,
                      max_wall_s=a.max_wall_s, max_page_loads=a.max_page_loads, quiet_ms=a.quiet_ms, max_wait_ms=a.max_wait_ms,
                      account_role=a.account_role, page_budget_s=a.page_budget_s, hover=a.hover,
                      max_hovers=a.max_hovers, scroll=a.scroll, frames=a.frames, href_first=a.href_first,
                      prioritize=a.prioritize, split_budget=a.split_budget, max_inplace_states=a.max_inplace_states,
                      inplace_load_share=a.inplace_load_share, infer_href=a.infer_href, hide_banners=a.hide_banners,
                      gates=a.gates, safe_forms=a.safe_forms, form_steps=a.form_steps,
                      word_templates=a.word_templates, word_guard_tau=a.word_guard_tau, word_guard_k=a.word_guard_k,
                      harvest_items=a.harvest_items, title_pattern=a.title_pattern,
                      log=(lambda *_: None) if a.quiet else print)
    print(summary(res))
    for e in res.metrics["validator_errors"]:
        print("ERROR", e)
    return 0 if res.report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
