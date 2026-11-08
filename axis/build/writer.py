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
5. (builder-templates, 옵션) title_pattern: 인스턴스 제목을 둘 이상 본 상태는 공통 앞 + '…' + 공통 뒤. harvest_items: 수집한 링크
   항목을 컬렉션 행동(묶음 슬롯)·템플릿 상태로 가는 이름 있는 링크와 이어 items/ 파일(그래프 밖)로 쓴다(items()).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from ..crawl.urls import normalize
from ._paths import models
from .explore import Explorer

M = models


def to_models(ex: Explorer) -> tuple[list, list, dict]:
    nodes = sorted(ex.nodes.values(), key=lambda n: n.order)
    coll = {ex.tm.template(u) for u in ex.coll_urls}
    coll |= {ex.tm.template(n.url) for n in nodes if ex.is_coll(ex.tm.template(n.url))}     # guard 승인 템플릿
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
        titles = []
        for n in ns:
            titles += [t for t in n.titles if t not in titles]
        title = M.norm_ws(rep.snap.obs.get("title")) or tmpl
        if ex.cfg.title_pattern and len(titles) >= 2:
            title = title_pattern(titles[:5])
        states.append(M.State(
            state_id=state_id, url_template=tmpl, ui=rep.snap.ui, variant=variant,
            title=title, sample_urls=samples[:5],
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
    info = {"merged_states_on_final_templating": merged,
            "_sid": sid, "_by_edge": [(e, by_id.get(aid, (None,))[0]) for e, aid in zip(ex.edges, ids)], "duplicate_action_ids_merged": len(ids) - len(by_id),
            "variant_split_templates": sorted({t for (t, _, v) in groups if v}),
            "collection_templates": sorted(coll), "collection_signature_merges": coll_merged}
    return states, out, info


def title_pattern(titles: list[str]) -> str:
    """공통 앞 + '…' + 공통 뒤(낱말 경계로 자름). 'Item: Red cup · X', 'Item: Blue mug · X' -> 'Item: … · X'.
    공통 부분이 없으면 '…'만 남지 않게 첫 제목을 그대로 쓴다(이전 동작)."""
    import os
    pre = os.path.commonprefix(titles)
    suf = os.path.commonprefix([t[::-1] for t in titles])[::-1]
    shortest = min(len(t) for t in titles)
    if len(pre) + len(suf) >= shortest:          # 한 제목이 다른 제목의 앞/뒤에 다 들어감: 겹치지 않게 뒤를 버림
        suf = ""
    pre = re.sub(r"\S+$", "", pre) if pre and not titles[0][len(pre):len(pre) + 1].isspace() else pre
    suf = re.sub(r"^\S+", "", suf) if suf and not titles[0][-len(suf) - 1:-len(suf)].isspace() else suf
    out = (pre + "…" + suf).strip()
    return out if _letters(out) >= 2 else titles[0]


EMAIL_PHONE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s().-]{7,}\d")
HARVEST_RULE = "harvest-v1"


def _letters(s: str) -> int:
    return sum(ch.isalpha() for ch in s)


def items(ex: Explorer, states: list, actions: list, info: dict) -> list:
    """컬렉션 항목(CollectionItem). 두 출처:
    (a) 묶음 슬롯 행동(collection_item): 출발 상태의 관측에서 수집한 같은 (ctx, role) 링크 중 href가 도착 상태 템플릿에 맞는 것.
        행동마다 처음 본 순서로 최대 N. 항목을 본 인스턴스가 출발 상태의 첫 표본이 아니면, 그 인스턴스 주소로 가는 다른 묶음 행동의
        항목 이름(쪽 번호 '2')을 앞 단계 묶기로 붙인다(못 찾으면 마지막 단계만).
    (b) 템플릿 상태(url_template에 *)로 가는 이름 있는 링크 행동(묶음 아님): 그 이름이 항목, 묶기 = 그 행동.
    같은 (도착 상태, 이름, 주소)는 한 항목으로 합치고 경로는 대안으로(최대 3). 이름 글자 2개 미만/이메일·전화 꼴은 뺀다."""
    N = ex.cfg.harvest_items
    sid, by_edge = info["_sid"], info["_by_edge"]
    st = {s.state_id: s for s in states}
    kept = {a.action_id for a in actions}

    def path(u: str) -> str:
        from .templates import path_query
        return path_query(u)

    harvested: dict = {}       # (state_id, ctx, role) -> [(이름, 주소, 본 인스턴스)]
    for key, ctx, role, name, href, seen in ex.harvest:
        if key in sid:
            harvested.setdefault((sid[key], ctx, role), []).append((name, path(href), seen))
    coll = []                  # (행동, 출발, 도착, [(이름, 주소, 본 인스턴스)])
    for e, a in by_edge:
        if a is None or a.action_id not in kept or e.group is None or a.dst_state is None or not a.param_slot:
            continue
        if a.param_slot.source != "collection_item":
            continue
        dst = st[a.dst_state]
        rows, seen_urls = [], set()
        for name, u, inst in harvested.get((a.src_state, *e.group), []):
            if u not in seen_urls and M.url_matches(u, dst.url_template):
                seen_urls.add(u)
                rows.append((name, u, inst))
        if rows:
            coll.append((a, rows[:N]))
    # 인스턴스 주소 -> 그리로 가는 묶음 행동 항목 (앞 단계 묶기)
    to_inst = {}
    for a, rows in coll:
        for name, u, _ in rows:
            to_inst.setdefault((a.dst_state, u), (a.action_id, name))
    out: dict = {}

    def ok(text: str) -> bool:
        """항목 이름/묶기 값으로 써도 되나(ItemBind를 만들기 전에 거름: 120자 넘는 링크 이름이 빌드를 깨지 않게, 리뷰 H2)."""
        return 2 <= _letters(text) and not EMAIL_PHONE.search(text) and len(text) <= 120

    def put(state_id: str, text: str, url, route: list) -> None:
        text = M.norm_ws(text)
        if not ok(text):
            return
        k = (state_id, text, url)
        if k not in out:
            out[k] = M.CollectionItem(item_id=M.item_id_of(state_id, text, url), state_id=state_id, text=text, url=url,
                                      routes=[route])
        elif len(out[k].routes) < 3 and route not in out[k].routes:
            out[k].routes.append(route)

    for a, rows in coll:
        first = (st[a.src_state].sample_urls or [None])[0]
        for name, u, inst in rows:
            if not ok(M.norm_ws(name)):
                continue
            route = [M.ItemBind(action_id=a.action_id, value=name)]
            if inst != first:
                # 첫 표본이 아닌 인스턴스(목록 2쪽)에서 본 항목: 그 인스턴스로 가는 묶음 항목(쪽 번호)을 앞 단계로. 못 찾으면 이 항목은
                # 안 씀(경로가 첫 인스턴스로 가서 목록에 없는 항목을 고르라고 하게 됨, 리뷰 M3). 쪽 번호 '2'는 글자 규칙과 달리
                # 묶기 값으로는 쓰되 120자/이메일·전화 꼴은 거름
                pv = to_inst.get((a.src_state, inst))
                if pv is None or len(pv[1]) > 120 or EMAIL_PHONE.search(pv[1]):
                    continue
                route = [M.ItemBind(action_id=pv[0], value=pv[1])] + route
            put(a.dst_state, name, u, route)
    for e, a in by_edge:       # (b) 이름 있는 링크 -> 템플릿 상태
        if (a is None or a.action_id not in kept or a.param_slot or not a.locator or not a.locator.name
                or a.kind != "click" or a.dst_state is None or a.dst_state == a.src_state or a.in_place
                or "*" not in st[a.dst_state].url_template or (a.locator.role or "link") != "link"):
            continue
        u = path(e.href) if e.href and normalize(e.href) else None
        if u and not M.url_matches(u, st[a.dst_state].url_template):
            continue
        put(a.dst_state, a.locator.name, u, [M.ItemBind(action_id=a.action_id)])
    return list(out.values())


def write_items(vdir: Path, rows: list, max_per_action: int, set_name: str = "items-harvest-v1") -> None:
    """items/<set>.meta.json + .jsonl (추가 파일, content_hash 밖)."""
    meta = M.ItemsMeta(items_set=set_name, rule=HARVEST_RULE, max_per_action=max_per_action,
                       created_at=datetime.now(timezone.utc),
                       notes="builder harvest: link collections (>=3 same-template links in one region) + named links into "
                             "template states; page text only, 0 extra document loads")
    M.write_json(vdir / "items" / f"{set_name}.meta.json", meta)
    M.write_jsonl(vdir / "items" / f"{set_name}.jsonl", rows)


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
