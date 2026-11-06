"""탐색 결과 → 스키마 모델 → 불변 버전 디렉터리.

1. 템플릿 다시 계산: 탐색 중 템플릿은 그때까지 본 URL 기준이라, 끝에서 전체 URL로 다시 계산하고 같은
   (url_template, ui_key, variant)가 된 상태를 합친다(먼저 본 상태가 대표).
   variant(rev3 §3): 같은 (url_template, ui_key)에 내용 서명(폼 칸)이 2개 이상이면 군집마다 variant = 서명, 아니면 "".
   컬렉션 항목 템플릿(묶음/슬롯 클릭으로 온 URL의 템플릿)은 서명과 상관없이 하나(variant ""). 단 safe-forms 폼 단계
   상태(Node.step)는 서명으로 가른다.
2. ID는 전부 models.py 공식(state_id_of / element_key_of / action_id_of)으로. 같은 action_id가 두 번 나오면
   실제로 실행한 쪽(observed_n 큰 쪽)을 남긴다.
3. in-place 쌍(A→B, B→A, 같은 url_template)은 reverse_action_id로 잇는다.
4. (v0.2, rev4) 관문: 상태의 gate(도착 화면 DOM 사실)를 State.gate로, 그 상태로 가는 행동의 risk.gate + 근거(dst_form)로 붙인다.
"""
from __future__ import annotations

from pathlib import Path

from ._paths import models
from .explore import Explorer

M = models


def to_models(ex: Explorer) -> tuple[list, list, dict]:
    nodes = sorted(ex.nodes.values(), key=lambda n: n.order)
    coll = {ex.tm.template(u) for u in ex.coll_urls}
    sigs: dict = {}
    for n in nodes:
        t = ex.tm.template(n.url)
        sigs.setdefault((t, n.key[1]), set()).add("" if t in coll and not n.step else n.csig)
    final: dict = {}
    for n in nodes:     # safe-forms 폼 단계 상태(step)는 컬렉션 템플릿이어도 서명으로 가른다(1/2/3단계는 다른 화면)
        t = ex.tm.template(n.url)
        final[n.key] = (t, n.key[1], n.csig if (t not in coll or n.step) and len(sigs[(t, n.key[1])]) > 1 else "")
    groups: dict = {}
    for n in nodes:
        groups.setdefault(final[n.key], []).append(n)
    coll_merged = sum(len({n.csig for n in ns}) - 1 for (t, _, _), ns in groups.items() if t in coll)
    sid, states, gates = {}, [], {}
    for (tmpl, uik, variant), ns in groups.items():
        rep = ns[0]
        g = next(((n.gate, n.gate_why) for n in ns if n.gate), None)
        state_id = M.state_id_of(tmpl, uik, variant)
        for n in ns:
            sid[n.key] = state_id
        samples = []
        for n in ns:
            samples += [u for u in n.sample_urls if u not in samples]
        parts = rep.snap.signature.parts
        states.append(M.State(
            state_id=state_id, url_template=tmpl, ui=rep.snap.ui, variant=variant,
            title=M.norm_ws(rep.snap.obs.get("title")) or tmpl, sample_urls=samples[:5],
            entry=any(n.entry for n in ns), signature=rep.snap.signature,
            observed_n=sum(n.observed_n for n in ns),
            volatile_regions=sorted(v for v in rep.stab.volatile if not parts or v in parts),
            url_reachable=any(n.url_reachable for n in ns), depth=min(n.depth for n in ns), gate=g[0] if g else None))
        if g:
            gates[state_id] = g
    merged = len(ex.nodes) - len(states)

    ids, by_id = [], {}
    for e in ex.edges:
        src = sid[e.src]
        dst = sid[e.dst] if e.dst is not None else None
        ek = M.element_key_of(e.locator, e.slot.name if e.slot else None)
        aid = M.action_id_of(src, e.kind, ek)
        ids.append(aid)
        risk = e.risk
        if dst in gates and dst != src and not risk.gate:
            g, why = gates[dst]
            risk = risk.model_copy(update={"gate": g, "evidence": [*risk.evidence, M.Evidence(source="dst_form", detail=why[:300])]})
        a = M.Action(action_id=aid, src_state=src, dst_state=dst, dst_unknown_reason=e.reason if dst is None else None,
                     kind=e.kind, locator=e.locator, element_key=ek, param_slot=e.slot, risk=risk,
                     observed_n=e.observed_n, region=e.region, stability=e.stability, dst_consistency=e.dst_consistency,
                     note=e.note)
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
    info = {"merged_states_on_final_templating": merged, "duplicate_action_ids_merged": len(ids) - len(by_id),
            "variant_split_templates": sorted({t for (t, _, v) in groups if v}),
            "collection_templates": sorted(coll), "collection_signature_merges": coll_merged}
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
