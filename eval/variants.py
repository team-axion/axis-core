"""평가용 지도 변형 만들기 (RQ1 라벨 변형 + RQ2 노이즈). 원본 지도(maps/, eval/maps/)는 읽기만 한다.

    python -m eval.variants llm-labels                 # 사이트마다 ls-llm-v0 세트를 더한 사본 (LLM, eval/label/llm_cache 캐시)
    python -m eval.variants heavy-labels --sites saesol-gov,riverside-lib   # ls-heavy-v1을 더한 사본 (labeler-v1, docs/labeler-v1.md)
    python -m eval.variants noise --kind edge_drop --rate 0.25 --seed 0 [--sites mini-admin,shop-site] [--base llm]
    python -m eval.variants list

출력: eval/scratch/maps/<변형 이름>/<site>/{ACTIVE, <version_id>/} (git 무시, 같은 명령이면 같은 결과).
변형 이름: llm, <kind>-r<rate>-s<seed> 예 edge_drop-r0.25-s0. 노이즈 버전의 manifest.builder는 method=noise-injected,
config = 원본 config + {"noise": {kind, rate, seed, ...}} (원본 block_regex를 지우지 않게. models.derive_edge_delete는 config를 바꿔 씀).

노이즈 종류 (전부 seed 고정 random.Random, 후보는 정렬해서 뽑음):
  edge_drop   전이 행동(in-place 제외)을 rate만큼 지움 = models.derive_edge_delete 그대로(requires/라벨 참조 정리)
  label_drop  수동 라벨 세트(ls-manual-ko-v0) 라벨을 rate만큼 지움(휴리스틱 라벨, 제목/행동 이름 문서는 남음)
  state_merge entry가 아닌 상태를 rate만큼 골라 BFS 부모 상태에 합침(빌더가 두 화면을 한 상태로 본 경우 흉내).
              합쳐진 상태의 행동은 부모로 옮기고(ID 다시 계산, 겹치면 앞의 것), 부모→자식 행동은 self-loop라 지움.
              상태 라벨은 부모 상태로 옮기고, 지워진 부모→자식 행동에 달린 라벨은 버린다(목표 검색은 맞아도 지도는 부모 화면을
              목표로 안다). ID가 겹치면 행동 목록 순서상 앞의 것을 남긴다(자식 쪽 사본이 남을 수 있음)
"""
from __future__ import annotations

import argparse
import random
import shutil
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from eval.env import MAP_DIRS  # noqa: E402

SCRATCH = ROOT / "eval" / "scratch" / "maps"
LLM_CACHE = ROOT / "eval" / "label" / "llm_cache"
MANUAL = "ls-manual-ko-v0"
LLM_SET = "ls-llm-v0"
SITES = ("mini-admin", "shop-site")
KINDS = ("edge_drop", "label_drop", "state_merge")


def variant_name(kind: str, rate: float, seed: int, base: str | None = None) -> str:
    return f"{base + '+' if base else ''}{kind}-r{rate:g}-s{seed}"


def site_dir(variant: str | None, site: str) -> Path:
    """변형 이름 -> ACTIVE가 있는 사이트 디렉터리. None/'' = 원본."""
    return SCRATCH / variant / site if variant else MAP_DIRS[site]


def _publish(site_out: Path, vdir: Path):
    (site_out / "ACTIVE").write_text(vdir.name + "\n", encoding="utf-8")


def _copy_version(src_site: Path, site_out: Path) -> Path:
    src = M.resolve_active(src_site)
    if site_out.exists():
        shutil.rmtree(site_out)
    dst = site_out / src.name
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("validation"))
    _publish(site_out, dst)
    return dst


# ───────────── RQ1: LLM 라벨 세트를 더한 사본 ─────────────
def make_llm_labels(sites=SITES, out: str = "llm") -> dict:
    from axis.label import llm as L
    from axis.label.write import write_label_set
    from axis.llmclient import LLM
    llm = LLM(cache_dir=LLM_CACHE, timeout=120)
    stats = {}
    for site in sites:
        vdir = _copy_version(MAP_DIRS[site], SCRATCH / out / site)
        gv = M.load_version(vdir)
        labels, meta, st = L.run(gv, LLM_SET, llm, L.VARIANTS["v0"])
        write_label_set(vdir, meta, labels)
        stats[site] = {k: st[k] for k in ("states", "ok", "replies", "retries", "cache_hits", "tokens_in", "tokens_out",
                                          "labels", "by_kind")} | {"failed": st["failed"],
                                                                    "latency_ms_per_state": st["latency_ms_per_state"]}
        print(site, stats[site], flush=True)
    return stats


def make_heavy_labels(sites=SITES, out: str = "heavy", with_v0: bool = False) -> dict:
    """(labeler-v1) 사이트마다 ls-heavy-v1을 더한 사본(원본 지도의 facts/를 입력으로 씀). with_v0면 ls-llm-v0도 같이(L + Lh).
    캐시 eval/label/llm_cache_heavy(무거운 라벨), eval/label/llm_cache(v0) — eval.label.eval_heavy와 같은 캐시."""
    from axis.label import heavy as H
    from axis.label import llm as L
    from axis.label.write import write_label_set
    from axis.llmclient import LLM
    llm = LLM(cache_dir=ROOT / "eval" / "label" / "llm_cache_heavy", timeout=180)
    stats = {}
    for site in sites:
        vdir = _copy_version(MAP_DIRS[site], SCRATCH / out / site)
        gv = M.load_version(vdir)
        labels, meta, st = H.run(gv, "ls-heavy-v1", llm)
        st.pop("round0_labels")
        if not st["ok"]:
            raise RuntimeError(f"{site}: 무거운 라벨 0개(LLM 서버 확인)")
        write_label_set(vdir, meta, labels)
        if with_v0:
            l0, m0, _ = L.run(gv, LLM_SET, LLM(cache_dir=LLM_CACHE, timeout=120), L.VARIANTS["v0"])
            write_label_set(vdir, m0, l0)
        stats[site] = {k: v for k, v in st.items() if k != "weak_states"} | {"weak_states": len(st["weak_states"])}
        print(site, stats[site], flush=True)
    return stats


# ───────────── RQ2: 노이즈 ─────────────
def _write(gv: M.GraphVersion, site_out: Path, states, actions, labels, noise: dict) -> Path:
    if site_out.exists():
        shutil.rmtree(site_out)
    vid = f"{gv.manifest.version_id}-{noise['kind']}-r{noise['rate']:g}-s{noise['seed']}"
    vdir = site_out / vid
    M.write_jsonl(vdir / "states.jsonl", states)
    M.write_jsonl(vdir / "actions.jsonl", actions)
    for ls, meta in gv.label_sets.items():
        M.write_json(vdir / "labels" / f"{ls}.meta.json", meta)
        M.write_jsonl(vdir / "labels" / f"{ls}.jsonl", [lb for lb in labels if lb.label_set == ls])
    man = gv.manifest.model_copy(update={
        "version_id": vid, "parent_id": gv.manifest.version_id, "created_at": M.utcnow(),
        "builder": gv.manifest.builder.model_copy(update={
            "method": "noise-injected", "seed": noise["seed"], "config": {**gv.manifest.builder.config, "noise": noise}}),
        "content_hash": M.content_hash(states, actions), "counts": M.Counts(states=len(states), actions=len(actions)),
        "notes": f"{noise['kind']} rate={noise['rate']} seed={noise['seed']} from {gv.manifest.version_id}"})
    M.write_json(vdir / "manifest.json", man)
    _publish(site_out, vdir)
    return vdir


def edge_drop(gv: M.GraphVersion, rate: float, seed: int):
    """models.derive_edge_delete와 같은 뽑기/정리 + reverse_action_id도 정리(derive_edge_delete는 안 해서
    E_DANGLING_REVERSE 검증 오류가 남음, 2026-11-06 실측)."""
    rng = random.Random(seed)
    cands = sorted(a.action_id for a in gv.action_list if not a.in_place)
    drop = set(rng.sample(cands, round(len(cands) * rate)))
    actions = [a.model_copy(update={"requires": [q for q in a.requires if q not in drop],
                                    "reverse_action_id": None if a.reverse_action_id in drop else a.reverse_action_id})
               for a in gv.action_list if a.action_id not in drop]
    labels = [lb for lb in gv.labels if lb.action_id not in drop]
    return list(gv.state_list), actions, labels, {"dropped_actions": len(drop), "of": len(cands)}


def label_drop(gv: M.GraphVersion, rate: float, seed: int, sets=(MANUAL,)):
    rng = random.Random(seed)
    cands = sorted(lb.label_id for lb in gv.labels if lb.label_set in sets)
    drop = set(rng.sample(cands, round(len(cands) * rate)))
    return list(gv.state_list), list(gv.action_list), [lb for lb in gv.labels if lb.label_id not in drop], \
        {"dropped_labels": len(drop), "of": len(cands), "sets": list(sets)}


def bfs_parents(gv: M.GraphVersion) -> dict[str, str]:
    entry = next(s.state_id for s in gv.state_list if s.entry)
    out_edges: dict[str, list[M.Action]] = {}
    for a in sorted(gv.action_list, key=lambda a: a.action_id):
        if a.dst_state and not a.in_place:
            out_edges.setdefault(a.src_state, []).append(a)
    parent, q = {entry: None}, deque([entry])
    while q:
        s = q.popleft()
        for a in out_edges.get(s, []):
            if a.dst_state not in parent:
                parent[a.dst_state] = s
                q.append(a.dst_state)
    return parent


def state_merge(gv: M.GraphVersion, rate: float, seed: int):
    rng = random.Random(seed)
    parent = bfs_parents(gv)
    cands = sorted(s for s, p in parent.items() if p is not None)
    picked = set(rng.sample(cands, round(len(cands) * rate)))

    def root(s):
        while s in picked:
            s = parent[s]
        return s
    remap = {s: root(s) for s in picked}
    new_id: dict[str, str | None] = {}
    actions, seen = [], set()
    for a in gv.action_list:
        src = remap.get(a.src_state, a.src_state)
        dst = remap.get(a.dst_state, a.dst_state) if a.dst_state else None
        if dst is not None and dst == src and not a.in_place:      # 부모 -> 합쳐진 자식: 지도에서는 제자리 이동이 됨
            new_id[a.action_id] = None
            continue
        aid = M.action_id_of(src, a.kind, a.target_key())
        if aid in seen:                                            # 부모에 같은 요소(메뉴 등)가 이미 있음
            new_id[a.action_id] = aid
            continue
        seen.add(aid)
        new_id[a.action_id] = aid
        actions.append(a.model_copy(update={"action_id": aid, "src_state": src, "dst_state": dst}))
    actions = [a.model_copy(update={"requires": [new_id[q] for q in a.requires if new_id.get(q)],
                                    "reverse_action_id": new_id.get(a.reverse_action_id) if a.reverse_action_id else None})
               for a in actions]
    labels, lseen = [], set()
    for lb in gv.labels:
        aid = new_id.get(lb.action_id) if lb.action_id else None
        if lb.action_id and aid is None:
            continue
        sid = remap.get(lb.state_id, lb.state_id)
        lid = M.label_id_of(lb.label_set, sid, aid, lb.lang, lb.text)
        if lid in lseen:
            continue
        lseen.add(lid)
        labels.append(lb.model_copy(update={"label_id": lid, "state_id": sid, "action_id": aid}))
    states = [s for s in gv.state_list if s.state_id not in picked]
    return states, actions, labels, {"merged_states": len(picked), "of": len(cands),
                                     "merged": {s: remap[s] for s in sorted(picked)}}


TRANSFORMS = {"edge_drop": edge_drop, "label_drop": label_drop, "state_merge": state_merge}


def make_noise(kind: str, rate: float, seed: int, sites=SITES, base: str | None = None) -> dict:
    name = variant_name(kind, rate, seed, base)
    info = {}
    for site in sites:
        gv = M.load_version(M.resolve_active(site_dir(base, site)))
        states, actions, labels, extra = TRANSFORMS[kind](gv, rate, seed)
        vdir = _write(gv, SCRATCH / name / site, states, actions, labels,
                      {"kind": kind, "rate": rate, "seed": seed, **{k: v for k, v in extra.items() if k != "merged"}})
        rep = M.validate(M.load_version(vdir))
        info[site] = {**extra, "states": len(states), "actions": len(actions), "labels": len(labels),
                      "validator_errors": len(rep.errors), "validator_warnings": len(rep.warnings)}
    return {"variant": name, "sites": info}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["llm-labels", "heavy-labels", "noise", "list"])
    ap.add_argument("--kind", choices=KINDS)
    ap.add_argument("--rate", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--sites", default=",".join(SITES))
    ap.add_argument("--base", help="노이즈를 얹을 변형(기본 원본)")
    a = ap.parse_args(argv)
    sites = a.sites.split(",")
    if a.cmd == "llm-labels":
        make_llm_labels(sites)
    elif a.cmd == "heavy-labels":
        make_heavy_labels(sites)
    elif a.cmd == "noise":
        print(make_noise(a.kind, a.rate, a.seed, sites, a.base))
    else:
        for d in sorted(SCRATCH.glob("*")) if SCRATCH.exists() else []:
            print(d.name, sorted(x.name for x in d.iterdir()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
