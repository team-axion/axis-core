"""탐색 결과 → 스키마 모델 → 불변 버전 디렉터리.

1. 템플릿 다시 계산: 탐색 중 템플릿은 그때까지 본 URL 기준이라, 끝에서 전체 URL로 다시 계산하고 같은
   (url_template, ui_key)가 된 상태를 합친다(먼저 본 상태가 대표).
2. ID는 전부 models.py 공식(state_id_of / element_key_of / action_id_of)으로. 같은 action_id가 두 번 나오면
   실제로 실행한 쪽(observed_n 큰 쪽)을 남긴다.
3. in-place 쌍(A→B, B→A, 같은 url_template)은 reverse_action_id로 잇는다.
"""
from __future__ import annotations

from pathlib import Path

from ._paths import models
from .explore import Explorer

M = models


def to_models(ex: Explorer) -> tuple[list, list, dict]:
    final: dict = {}
    for n in sorted(ex.nodes.values(), key=lambda n: n.order):
        final[n.key] = (ex.tm.template(n.url), n.key[1])
    groups: dict = {}
    for n in sorted(ex.nodes.values(), key=lambda n: n.order):
        groups.setdefault(final[n.key], []).append(n)
    sid, states = {}, []
    for (tmpl, uik), ns in groups.items():
        rep = ns[0]
        state_id = M.state_id_of(tmpl, uik, "")
        for n in ns:
            sid[n.key] = state_id
        samples = []
        for n in ns:
            samples += [u for u in n.sample_urls if u not in samples]
        parts = rep.snap.signature.parts
        states.append(M.State(
            state_id=state_id, url_template=tmpl, ui=rep.snap.ui, variant="",
            title=M.norm_ws(rep.snap.obs.get("title")) or tmpl, sample_urls=samples[:5],
            entry=any(n.entry for n in ns), signature=rep.snap.signature,
            observed_n=sum(n.observed_n for n in ns),
            volatile_regions=sorted(v for v in rep.stab.volatile if not parts or v in parts),
            url_reachable=any(n.url_reachable for n in ns), depth=min(n.depth for n in ns)))
    merged = len(ex.nodes) - len(states)

    ids, by_id = [], {}
    for e in ex.edges:
        src = sid[e.src]
        dst = sid[e.dst] if e.dst is not None else None
        ek = M.element_key_of(e.locator, e.slot.name if e.slot else None)
        aid = M.action_id_of(src, e.kind, ek)
        ids.append(aid)
        a = M.Action(action_id=aid, src_state=src, dst_state=dst, dst_unknown_reason=e.reason if dst is None else None,
                     kind=e.kind, locator=e.locator, element_key=ek, param_slot=e.slot, risk=e.risk,
                     observed_n=e.observed_n, region=e.region, stability=e.stability, dst_consistency=e.dst_consistency)
        if aid not in by_id or a.observed_n > by_id[aid][0].observed_n:
            by_id[aid] = (a, e)
    actions = []
    for aid in dict.fromkeys(ids):
        a, e = by_id[aid]
        req = list(dict.fromkeys(ids[i] for i in e.requires))
        actions.append(a.model_copy(update={"requires": req}))
    # reverse 쌍
    st = {s.state_id: s for s in states}
    obs_pairs = {}
    for a in actions:
        if a.dst_state and a.dst_state != a.src_state and a.observed_n > 0 and \
                st[a.src_state].url_template == st[a.dst_state].url_template:
            obs_pairs.setdefault((a.src_state, a.dst_state), a.action_id)
    out = []
    for a in actions:
        pair = (a.src_state, a.dst_state)
        if obs_pairs.get(pair) == a.action_id and pair[::-1] in obs_pairs:
            a = a.model_copy(update={"reverse_action_id": obs_pairs[pair[::-1]]})
        out.append(a)
    info = {"merged_states_on_final_templating": merged, "duplicate_action_ids_merged": len(ids) - len(by_id)}
    return states, out, info


def write_version(maps_root: Path, site: str, version_id: str, manifest_kw: dict, states: list, actions: list) -> Path:
    vdir = Path(maps_root) / site / version_id
    if vdir.exists():
        raise FileExistsError(f"{vdir} already exists (versions are immutable)")
    M.write_jsonl(vdir / "states.jsonl", states)
    M.write_jsonl(vdir / "actions.jsonl", actions)
    man = M.GraphVersionManifest(version_id=version_id, site=site, content_hash=M.content_hash(states, actions),
                                 counts=M.Counts(states=len(states), actions=len(actions)), **manifest_kw)
    M.write_json(vdir / "manifest.json", man)
    return vdir
