"""로컬 픽스처 전체를 빌더로 두 번씩 빌드해서 before/after 표 재료를 모은다 (외부 사이트 0).

    PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
    git archive main | tar -x -C /tmp/axis-main                       # before = main 코드
    $PY tools/measure_builder.py --code-root /tmp/axis-main --out /tmp/measure/before.json
    $PY tools/measure_builder.py --code-root . --out /tmp/measure/after.json
    $PY tools/measure_builder.py --table /tmp/measure/before.json /tmp/measure/after.json

빌더 코드는 --code-root에서, 픽스처는 이 파일이 있는 레포의 tests/fixtures에서 가져온다(같은 픽스처로 비교).
지표는 버전 디렉터리의 jsonl을 직접 읽어서 계산한다(옛/새 스키마 모듈과 무관하게 같은 공식):
상태 수, 행동 수, unknown_dst_rate, off_site 뺀 unknown 비율, entry에서 도달 가능한 상태 수, wall time,
빌더가 센 page_loads, 서버가 받은 HTML 문서 GET 수(prefetch 포함), 클릭 수, 두 빌드의 state/action ID Jaccard.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")


def load_fixture(name: str):
    spec = importlib.util.spec_from_file_location(f"fx_{name}", HERE / "tests" / "fixtures" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LoggedStatic(http.server.SimpleHTTPRequestHandler):
    hits: list = []

    def do_GET(self):
        self.hits.append(("GET", self.path))
        super().do_GET()

    def log_message(self, *a):
        pass


def serve_ui_pages(td: Path):
    load_fixture("ui_pages").generate(td)
    hits: list = []
    h = type("H", (LoggedStatic,), {"hits": hits})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(h, directory=str(td)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.hits = hits
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def doc_hits(hits: list) -> int:
    """HTML 문서 GET 수 (API, robots, 정적 자원 제외)."""
    n = 0
    for h in hits:
        m, p = h[0], h[1]
        if m != "GET" or "/api" in p or p == "/robots.txt" or p.rsplit(".", 1)[-1] in ("css", "js", "png", "ico", "json"):
            continue
        n += 1
    return n


def read_version(vdir: Path) -> dict:
    rows = lambda f: [json.loads(x) for x in (vdir / f).read_text(encoding="utf-8").splitlines() if x.strip()]  # noqa: E731
    states, actions = rows("states.jsonl"), rows("actions.jsonl")
    bm = json.loads((vdir / "build_metrics.json").read_text(encoding="utf-8"))
    n = len(actions)
    unk = [a for a in actions if a.get("dst_state") is None]
    off = sum(a.get("dst_unknown_reason") == "off_site" for a in unk)
    vm = bm["validator_metrics"]
    return {"states": len(states), "actions": n,
            "unknown_dst_rate": round(len(unk) / n, 4) if n else 0.0,
            "unknown_dst_rate_excl_offsite": round((len(unk) - off) / (n - off), 4) if n - off else 0.0,
            "by_reason": dict(Counter(a.get("dst_unknown_reason") for a in unk)),
            "by_kind": dict(Counter(a["kind"] for a in actions)),
            "reachable": vm["reachable_states"], "wall_s": bm["wall_s"], "page_loads": bm["page_loads"],
            "clicks": bm["clicks"], "validator_errors": len(bm["validator_errors"]),
            "validator_warnings": len(bm["validator_warnings"]),
            "doc_requests_counted": bm.get("counters", {}).get("doc_requests"),
            "state_ids": sorted(s["state_id"] for s in states), "action_ids": sorted(a["action_id"] for a in actions),
            "settle_timeouts": bm.get("counters", {}).get("settle_timeouts")}


def jac(a: list, b: list) -> float:
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 4) if (a or b) else 1.0


FIXTURES = [  # (이름, 픽스처 모듈, 시작 경로, 빌드 옵션)
    ("mini-admin", "mini_admin", "/", dict(depth=2, explore_search=True)),
    ("shop", "shop_site", "/", dict(depth=2, explore_search=True)),
    ("ui-pages", "ui_pages", "/inbox_a.html", dict(depth=1, explore_search=True)),
    *[(f"dyn-{s}", "dyn_site", f"/{s}/", dict(depth=2, explore_search=True))
      for s in ("carousel", "poll", "media", "spec", "hover", "post", "feed", "frame", "shadow")],
]


def measure(code_root: Path, only: list[str] | None, runs: int) -> dict:
    sys.path.insert(0, str(code_root))
    from axis.build import build_graph   # noqa: PLC0415 - code_root에서 가져와야 함
    out = {"code_root": str(code_root), "fixtures": {}}
    tmp = Path(tempfile.mkdtemp(prefix="axis-measure-"))
    for name, mod, path, opts in FIXTURES:
        if only and name not in only:
            continue
        if mod == "ui_pages":
            srv, origin = serve_ui_pages(tmp / "ui_pages_site")
        else:
            srv, origin = load_fixture(mod).serve()
        builds = []
        try:
            for r in range(runs):
                before = len(getattr(srv, "hits", []))
                t0 = time.monotonic()
                res = build_graph(origin + path, name, tmp / f"{name}-{r}", delay_ms=0, loads=3, log=lambda *a: None, **opts)
                m = read_version(res.version_dir)
                m["wall_s_outer"] = round(time.monotonic() - t0, 2)
                hits = list(getattr(srv, "hits", []))[before:]
                m["server_doc_gets"] = doc_hits(hits) if hits else None
                m["server_posts"] = sum(h[0] != "GET" for h in hits)
                m["server_prefetch"] = sum(1 for h in hits if len(h) > 2 and h[2])
                m["version_dir"] = str(res.version_dir)
                builds.append(m)
                print(f"[{name} #{r}] states={m['states']} actions={m['actions']} unk={m['unknown_dst_rate']} "
                      f"unk_excl={m['unknown_dst_rate_excl_offsite']} reach={m['reachable']} wall={m['wall_s']}s "
                      f"loads={m['page_loads']} server_docs={m['server_doc_gets']} clicks={m['clicks']}", flush=True)
        finally:
            srv.shutdown()
        row = {k: v for k, v in builds[0].items() if k not in ("state_ids", "action_ids")}
        if len(builds) > 1:
            row["state_jaccard"] = jac(builds[0]["state_ids"], builds[1]["state_ids"])
            row["action_jaccard"] = jac(builds[0]["action_ids"], builds[1]["action_ids"])
            row["wall_s_2"] = builds[1]["wall_s"]
        out["fixtures"][name] = row
    return out


COLS = [("states", "상태"), ("actions", "행동"), ("unknown_dst_rate", "unk"), ("unknown_dst_rate_excl_offsite", "unk(off_site 제외)"),
        ("reachable", "도달"), ("wall_s", "wall s"), ("page_loads", "page_loads"), ("server_doc_gets", "서버 문서 GET"),
        ("clicks", "클릭"), ("state_jaccard", "state J"), ("action_jaccard", "action J")]


def table(before: dict, after: dict) -> str:
    lines = ["| 픽스처 | " + " | ".join(c for _, c in COLS) + " |", "|---|" + "---|" * len(COLS)]
    for name in after["fixtures"]:
        b, a = before["fixtures"].get(name, {}), after["fixtures"][name]
        cells = [f"{b.get(k, '-')} → {a.get(k, '-')}" for k, _ in COLS]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--code-root", default=str(HERE))
    ap.add_argument("--out")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--table", nargs=2, metavar=("BEFORE", "AFTER"))
    a = ap.parse_args()
    if a.table:
        print(table(*(json.loads(Path(p).read_text(encoding="utf-8")) for p in a.table)))
        return 0
    res = measure(Path(a.code_root).resolve(), a.only, a.runs)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
