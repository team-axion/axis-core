"""보정(calibration) 지도 4개에 LLM 라벨(ls-llm-v0)을 만들어 보는 큰 sanity check. 원본은 읽기만 한다.

    python -m eval.label.calib_labels        # 사본: eval/label/scratch/maps/<site>/<버전> (git 무시)

원본 /Users/neuron.bot/gradproject/midterm/research/calibration/<site>/base/maps/<site>/<버전>을 scratch로 복사하고,
사본에 write_label_set(쓰고 나서 스키마 검증)으로 세트를 쓴다. 라벨 전체는 results/calib_labels/<site>.jsonl,
손 검사용 표본 30개(사이트마다 고르게, seed 0)는 results/calib_sample30.jsonl.
"""
from __future__ import annotations

import json
import random
import shutil
import statistics
from pathlib import Path

from axis.build._paths import models as M
from axis.label import llm as L
from axis.label.write import write_label_set
from axis.llmclient import LLM, available
from eval.label.common import HERE

CAL = Path("/Users/neuron.bot/gradproject/midterm/research/calibration")
SITES = ["govuk", "sauce", "dmv", "datago"]
SCRATCH = HERE / "scratch" / "maps"
OUT = HERE / "results"


def copy_version(site: str) -> Path:
    src_root = CAL / site / "base" / "maps" / site
    (ver,) = [p for p in src_root.iterdir() if p.is_dir()]
    dst = SCRATCH / site / ver.name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ver, dst)
    (dst.parent / "ACTIVE").write_text(ver.name, encoding="utf-8")
    return dst


def row(gv: M.GraphVersion, lb: M.Label, site: str) -> dict:
    s = gv.states[lb.state_id]
    a = gv.actions[lb.action_id] if lb.action_id else None
    return {"site": site, "state": f"{s.url_template} {s.ui.key()}", "title": s.title[:70],
            "action": f"{a.locator.role}:{a.locator.name}" if a and a.locator else None,
            "action_dst": (gv.states[a.dst_state].title[:50] if a and a.dst_state else (a.dst_unknown_reason if a else None)),
            "kind": lb.kind, "lang": lb.lang, "text": lb.text, "label_id": lb.label_id}


def main() -> int:
    print("LLM server:", "up" if available() else "DOWN (캐시만)")
    llm = LLM(cache_dir=HERE / "llm_cache")
    summary, rows_all = {}, {}
    for site in SITES:
        vdir = copy_version(site)
        gv = M.load_version(vdir)
        labels, meta, st = L.run(gv, "ls-llm-v0", llm, L.VARIANTS["v0"])
        if st["ok"]:
            write_label_set(vdir, meta, labels)
        gv2 = M.load_version(vdir)
        errs = [e for e in M.validate(gv2).errors if "LABEL" in e]
        lat = st["latency_ms_per_state"]
        summary[site] = {"version": vdir.name, "states": st["states"], "ok": st["ok"], "actions": len(gv.action_list),
                         "key_actions": st["key_actions"], "labels": st["labels"], "by_kind": st["by_kind"],
                         "replies": st["replies"], "retries": st["retries"], "tokens_in": st["tokens_in"],
                         "tokens_out": st["tokens_out"], "latency_ms_per_state_p50": statistics.median(lat) if lat else None,
                         "dropped": st["dropped"], "failed": st["failed"], "label_errors": errs}
        rows_all[site] = [row(gv2, lb, site) for lb in gv2.labels if lb.label_set == "ls-llm-v0"]
        p = OUT / "calib_labels" / f"{site}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_all[site]), encoding="utf-8")
        print(site, json.dumps({k: v for k, v in summary[site].items() if k not in ("dropped",)}, ensure_ascii=False))
    rnd = random.Random(0)
    sample = []
    for i, site in enumerate(SITES):
        n = 8 if i < 2 else 7                     # 8+8+7+7 = 30
        sample += rnd.sample(rows_all[site], min(n, len(rows_all[site])))
    (OUT / "calib_sample30.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sample),
                                              encoding="utf-8")
    (OUT / "calib_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"sample {len(sample)} -> {OUT / 'calib_sample30.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
