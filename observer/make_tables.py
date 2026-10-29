"""results/summary.json + results/<id>.json -> results/tables.md (markdown tables pasted into report.md)."""
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import sys
HERE = Path(__file__).resolve().parent
RESD = HERE / (sys.argv[1] if len(sys.argv) > 1 else "results")
S = json.loads((RESD / "summary.json").read_text())
pages = [p for p in S["pages"] if "metrics" in p]
failed = [p for p in S["pages"] if "metrics" not in p]
out = []


def pct(x):
    return "-" if x is None else f"{x * 100:.1f}"


def agg(group_filter):
    ps = [p for p in pages if group_filter(p)]
    tot = Counter()
    for p in ps:
        m = p["metrics"]
        tot["cdp"] += m["n_cdp"]
        tot["obs"] += m["n_obs_ax"]
        tot["matched"] += m["identity_matched"]
        tot["matched_hidden"] += m["identity_matched_but_obs_hidden"]
        P = m["identity_matched"]
        tot["P"] += P
        for k in ("role_agree", "name_exact", "name_norm", "within_agree", "nth_agree", "key_agree_schema_formula"):
            tot[k] += round((m[k] or 0) * P)
        tot["h"] += m["heuristic_matched"]
        n_ax = m["n_obs_ax"]
        tot["uniq"] += round((m["unique_without_nth"] or 0) * n_ax)
        tot["res"] += round((m["resolver_same_element"] or 0) * n_ax)
        tot["pw_ok"] += round((m["playwright_role_count_agree"] or 0) * m["playwright_checked"])
        tot["pw_n"] += m["playwright_checked"]
    r = lambda a, b: (tot[a] / tot[b]) if tot[b] else None
    return {"pages": len(ps), "cdp": tot["cdp"], "obs": tot["obs"],
            "recall": r("matched", "cdp"), "precision": (tot["matched"] - tot["matched_hidden"]) / tot["obs"] if tot["obs"] else None,
            "h_recall": r("h", "cdp"), "h_precision": r("h", "obs"),
            "role": r("role_agree", "P"), "name": r("name_exact", "P"), "name_norm": r("name_norm", "P"),
            "within": r("within_agree", "P"), "nth": r("nth_agree", "P"), "key": r("key_agree_schema_formula", "P"),
            "uniq": r("uniq", "obs"), "resolver": r("res", "obs"), "pw": r("pw_ok", "pw_n"), "pw_n": tot["pw_n"]}


groups = [("local fixtures (spike)", lambda p: p["group"] == "fixture"),
          ("AXIS ui_pages", lambda p: p["group"] == "axis_ui"),
          ("AXIS shop_site", lambda p: p["group"] == "axis_shop"),
          ("sauce-demo", lambda p: p["group"] == "sauce"),
          ("gov.uk / dmv / wikipedia", lambda p: p["group"] in ("govuk", "dmv", "wikipedia")),
          ("external all", lambda p: p["group"] in ("sauce", "govuk", "dmv", "wikipedia")),
          ("ALL", lambda p: True)]
out.append("### Aggregate (element-weighted)\n")
out.append("| group | pages | CDP els | obs els (AX-incl.) | recall (id) | precision (id) | recall (heur.) | precision (heur.) | role | name exact | name norm | within | nth | key (schema formula) | unique w/o nth | resolver hit | PW get_by_role count agree (n) |")
out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for name, f in groups:
    a = agg(f)
    out.append(f"| {name} | {a['pages']} | {a['cdp']} | {a['obs']} | {pct(a['recall'])} | {pct(a['precision'])} | {pct(a['h_recall'])} | {pct(a['h_precision'])} | "
               f"{pct(a['role'])} | {pct(a['name'])} | {pct(a['name_norm'])} | {pct(a['within'])} | {pct(a['nth'])} | {pct(a['key'])} | "
               f"{pct(a['uniq'])} | {pct(a['resolver'])} | {pct(a['pw'])} ({a['pw_n']}) |")

out.append("\n### Per page\n")
out.append("| page | CDP | obs AX / all | recall | precision | role | name exact | within | nth | unique w/o nth | PW agree | CDP capture ms | obs in-page ms (cold) | obs wall ms (cold/warm) | raw AX KB | obs JSON KB (gzip) |")
out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for p in pages:
    m, t, b = p["metrics"], p["timing_ms"], p["payload_bytes"]
    out.append(f"| {p['id']} | {m['n_cdp']} | {m['n_obs_ax']} / {m['n_obs_all']} | {pct(m['identity_recall'])} | {pct(m['identity_precision'])} | "
               f"{pct(m['role_agree'])} | {pct(m['name_exact'])} | {pct(m['within_agree'])} | {pct(m['nth_agree'])} | {pct(m['unique_without_nth'])} | "
               f"{pct(m['playwright_role_count_agree'])} | {t['cdp_capture']} | {t['observer_inpage']['total']} | {t['observer_wall_cold']}/{t['observer_wall_warm']} | "
               f"{b['cdp_raw_ax'] // 1024} | {b['observer'] // 1024} ({b['observer_gzip'] // 1024}) |")
if failed:
    out.append("\nFailed / skipped: " + "; ".join(f"{p['id']}: {p.get('error')}" for p in failed))

out.append("\n### Disagreement categories (count over all pages, pages)\n")
cat, cat_pages, ex = Counter(), defaultdict(set), {}
for p in pages:
    for k, v in p["disagreements"].items():
        cat[k] += v["count"]
        cat_pages[k].add(p["id"])
        ex.setdefault(k, (p["id"], v["examples"][0]))
out.append("| category | count | pages | example |")
out.append("|---|---|---|---|")
for k, n in cat.most_common():
    pid, e = ex[k]
    es = json.dumps(e, ensure_ascii=False)
    es = re.sub(r"\s+", " ", es)[:260].replace("|", "\\|")
    out.append(f"| `{k}` | {n} | {', '.join(sorted(cat_pages[k]))[:120]} | {pid}: {es} |")

out.append("\n### Playwright get_by_role mismatches\n")
for p in pages:
    for m in p.get("playwright_mismatch_examples") or []:
        out.append(f"- {p['id']}: {m}")

out.append("\n### Skeleton / UI pairs\n")
out.append("| a | b | expect | obs skeleton equal | obs feature Jaccard | obs ui equal | obs verdict ok | CDP compare_states | CDP ok | differing parts |")
out.append("|---|---|---|---|---|---|---|---|---|---|")
for r in S["pairs"]:
    if "error" in r:
        out.append(f"| {r['a']} | {r['b']} | {r['expect']} | {r['error']} | | | | | | |")
        continue
    out.append(f"| {r['a']} | {r['b']} | {r['expect']} | {r['obs_skeleton_equal']} | {r['obs_feature_jaccard']} | {r['obs_ui_equal']} | "
               f"{r['obs_ok']} | {r['cdp_compare_states']} ({r['cdp_by']}) | {r['cdp_ok']} | {', '.join(r['diff_parts'])[:100]} |")

out.append("\n### Timing summary (ms)\n")
cdp_t = [p["timing_ms"]["cdp_capture"] for p in pages]
obs_t = [p["timing_ms"]["observer_inpage"]["total"] for p in pages]
obs_w = [p["timing_ms"]["observer_wall_cold"] for p in pages]
ext = [p for p in pages if p["group"] in ("sauce", "govuk", "dmv", "wikipedia")]
out.append(f"- all pages (n={len(pages)}): CDP capture median {statistics.median(cdp_t):.1f} / max {max(cdp_t):.1f}; "
           f"observer in-page median {statistics.median(obs_t):.1f} / max {max(obs_t):.1f}; observer wall (incl. JSON transfer) median {statistics.median(obs_w):.1f} / max {max(obs_w):.1f}")
if ext:
    out.append(f"- external (n={len(ext)}): CDP capture median {statistics.median([p['timing_ms']['cdp_capture'] for p in ext]):.1f}; "
               f"observer in-page median {statistics.median([p['timing_ms']['observer_inpage']['total'] for p in ext]):.1f}; "
               f"wall median {statistics.median([p['timing_ms']['observer_wall_cold'] for p in ext]):.1f}")
for p in ext:
    t = p["timing_ms"]["observer_inpage"]
    out.append(f"  - {p['id']}: in-page {t} | nodes visited {p['stats']['obs_nodes_visited']}")
out.append(f"\nexternal page loads in this run: {S['external_page_loads']}")
(RESD / "tables.md").write_text("\n".join(out), encoding="utf-8")
print("\n".join(out))
