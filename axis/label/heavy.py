"""무거운 라벨러 v1 (빌드 때 LLM을 많이 써서 상태마다 여러 관점으로 라벨, 오프라인 전용). 기획자 원안: 빌드 때 노드를
풍부하게 라벨링 → 실행 때는 빠른 검색(LLM 0회) + 최단 경로.

    python -m axis.label.heavy <버전 디렉터리> --label-set ls-heavy-v1 [--variant full|noinputs] [--facts-set fs-html-v1]
                               [--no-verify] [--cache .cache/llm] [--dry-run]

1. 입력(결정적): 짧은 제목, URL 패턴, 열린 UI, (있으면) facts/의 경로·제목들·본문 발췌·폼 칸(axis.label.facts),
   구역(본문/메뉴/머리글/바닥글)별 요소 role:name → 도착 화면 제목, 제자리 상태(메뉴/대화상자/탭)면 그 상태에서 새로 보이는 요소.
   variant=noinputs는 v0과 같은 입력(제목, URL, UI, 요소 목록)만 = 입력 절제.
2. 관점(상태당 LLM 1회 + 핵심 행동이 있으면 1회):
   (a) summary 1-2문장 (capability, view=summary)
   (b) 사용자 요청 6-10개, 말투 섞기 (capability, view=request) = doc2query
   (c) 핵심 행동(위험/제출/입력/목록 항목/안 가 본 링크/hover 펼치기/메뉴 항목)마다 요청 2-3개(view=action) + 안내 1줄(action_hint)
   (d) 이 화면이 못 하는 요청 2-3개 (kind=negative) — 검색 문서로는 안 쓰고 거절/rerank 신호로만
   + en 1-2개(view=en)
3. 검증(결정적, 정답 없이): 만든 요청마다 그 지도 전체 BM25(서버와 같은 검색, 자기 문장만 빼고)로 자기 목표가 3위 안이면 남긴다.
   못 찾은 상태 요청은 LLM에 "다른 화면과 헷갈림"을 알려 다시 만들게 하고(최대 2회), 끝까지 못 찾은 것은 버린다. 행동 요청은 버리기만.
   처음 만든 요청의 자기 검색률이 0.5 미만인 상태는 weak(메타 notes + labels/<set>.report.json).
   상태 안에서 거의 같은 문장(글자 bigram Jaccard ≥ 0.8)은 하나만, 상한(summary 2, request 8, en 2, 행동당 3)으로 한 상태가 BM25 길이 정규화를 독차지하지 않게.
- 서버 기본 경로는 그대로 LLM 0회(이 라벨은 지도에 들어가는 문장일 뿐). 수동 라벨은 안 건드린다(새 세트로 추가만).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import dataclasses
import hashlib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from axis.build._paths import ROOT, models as M
from axis.label import llm as L
from axis.label.heuristic import short_title
from axis.label.write import make_label, write_label_set
from axis.llmclient import DEFAULT_MODEL, DEFAULT_URL, LLM, LLMError, parse_json

PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_ID = "heavy-v1"
FACTS_VERSION = "hfacts-v1"
CAP = {"summary": 2, "request": 8, "en": 2, "action": 3, "negative": 3}
REGION_CAP = {"본문": 20, "메뉴": 10, "머리글": 5, "바닥글": 5}
WEAK_BELOW = 0.5


@dataclass(frozen=True)
class HVariant:
    name: str = "full"
    rich: bool = True           # facts + 구역 + 제자리 상태 차이 (False = v0 입력)
    n_req: str = "6-10"


VARIANTS = {v.name: v for v in [HVariant(), HVariant("noinputs", rich=False)]}


def _prompt(name: str, v: HVariant) -> str:
    return (PROMPTS / f"heavy-{name}-v1.system.txt").read_text(encoding="utf-8").replace("{n_req}", v.n_req)


def prompt_sha(v: HVariant) -> str:
    blob = json.dumps({"p": [_prompt(n, v) for n in ("state", "action", "regen")], "v": dataclasses.asdict(v),
                       "facts": FACTS_VERSION}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


# ───────────── 입력(사실) ─────────────
def region_name(a: M.Action) -> str:
    top = (a.region or "page").split(">")[0]
    return {"contentinfo": "바닥글", "banner": "머리글"}.get(top, "메뉴" if top.startswith("navigation") else "본문")


def base_state(gv: M.GraphVersion, s: M.State) -> Optional[M.State]:
    """제자리 상태(메뉴/대화상자/탭이 열림)의 바탕 화면: 같은 url_template에서 열린 것이 가장 적은 상태."""
    if not (s.ui.overlays or s.ui.expanded):
        return None
    same = [t for t in gv.state_list if t.url_template == s.url_template and t.state_id != s.state_id
            and len(t.ui.overlays) + len(t.ui.expanded) < len(s.ui.overlays) + len(s.ui.expanded)]
    return min(same, key=lambda t: (len(t.ui.overlays) + len(t.ui.expanded), t.state_id)) if same else None


def _names(gv: M.GraphVersion, sid: str) -> set[tuple]:
    return {(a.locator.role, a.locator.name) for a in gv.action_list if a.src_state == sid and a.locator and a.locator.name}


def state_facts(gv: M.GraphVersion, s: M.State, pf: Optional[M.PageFacts], v: HVariant) -> str:
    if not v.rich:
        return L.facts(gv, s, [], L.Variant()).replace("\n핵심 행동: 없음 (actions는 빈 목록 [])", "")
    lines = [f"화면: {short_title(s.title)[:80]}", f"URL 패턴: {s.url_template}", f"열린 UI: {L._ui_line(s.ui)}"]
    if pf:
        if pf.breadcrumb:
            lines.append("경로: " + " > ".join(pf.breadcrumb[:6]))
        if pf.headings:
            lines.append("제목들: " + " | ".join(h[:60] for h in pf.headings[:8]))
        if pf.form_labels:
            lines.append("폼 칸: " + ", ".join(pf.form_labels[:10]))
        if pf.text:
            lines.append("본문 발췌: " + pf.text[:450])
    b = base_state(gv, s)
    new = _names(gv, s.state_id) - _names(gv, b.state_id) if b else set()
    if new:
        lines.append("이 상태에서 새로 보이는 요소: " + ", ".join(f"{r}:{n[:40]}" for r, n in sorted(new)[:15]))
    by_reg: dict[str, list[str]] = {}
    seen = set()
    for a in sorted((a for a in gv.action_list if a.src_state == s.state_id and a.locator),
                    key=lambda a: (a.dst_state is None, a.action_id)):
        if not (a.locator.name or a.param_slot):
            continue
        line = f"- {L._elem_name(a)} → {L._dst_text(gv, a)}"
        if line in seen:
            continue
        seen.add(line)
        by_reg.setdefault(region_name(a), []).append(line)
    for reg in ("본문", "메뉴", "머리글", "바닥글"):
        if by_reg.get(reg):
            lines.append(f"[{reg}] 요소(역할:이름 → 도착 화면):")
            lines += by_reg[reg][:REGION_CAP[reg]]
    return "\n".join(lines)


def key_kind(a: M.Action) -> Optional[str]:
    k = L.key_kind(a)
    if k:
        return k
    if a.kind == "hover" and a.locator and a.locator.name:
        return "hover"
    if a.kind == "click" and a.locator and a.locator.name and region_name(a) == "메뉴" and a.dst_state and not a.in_place:
        return "menu"
    return None


_ORDER = {"risky": 0, "submit": 1, "input": 2, "collection": 3, "hover": 4, "unexplored": 5, "menu": 6}
_TAG = {**L._KEY_TAG, "hover": "[메뉴 펼치기]", "menu": "[메뉴 항목]"}


def assign_key_actions(gv: M.GraphVersion) -> dict[str, list[M.Action]]:
    """llm.assign_key_actions와 같은 규칙(사이트 전체에서 (role, name, kind) 한 번, entry에 가까운 상태가 가져감, 상태당 12개)에
    hover 펼치기와 메뉴 항목을 더함."""
    taken, out, by_src = set(), {}, {}
    for a in gv.action_list:
        by_src.setdefault(a.src_state, []).append(a)
    for s in L._bfs_order(gv):
        acts = [(key_kind(a), a) for a in sorted(by_src.get(s.state_id, []), key=lambda a: a.action_id)]
        acts = sorted([(k, a) for k, a in acts if k], key=lambda ka: (_ORDER[ka[0]], L._region_rank(ka[1].region)))
        mine = []
        for k, a in acts:
            if len(mine) >= L.MAX_KEY:
                break
            sig = (a.locator.role, a.locator.name, a.kind, a.param_slot.source if a.param_slot else None)
            if sig in taken:
                continue
            taken.add(sig)
            mine.append(a)
        out[s.state_id] = mine
    return out


def action_facts(gv: M.GraphVersion, s: M.State, keys: list[M.Action]) -> str:
    lines = [f"화면: {short_title(s.title)[:80]}", f"URL 패턴: {s.url_template}", "핵심 행동:"]
    for i, a in enumerate(keys):
        k = key_kind(a)
        tags = _TAG[k] + ("[되돌릴 수 없음]" if a.risk.irreversible == "yes" else "") + \
            ("[안내]" if k not in ("unexplored", "menu") else "")
        slot = f" (값: {a.param_slot.value_kind})" if a.param_slot and a.param_slot.source == "user_text" else ""
        dst = f" → {L._dst_text(gv, a)}" if a.dst_state else ""
        lines.append(f"A{i + 1} {tags} {L._elem_name(a)}{slot}{dst}")
    return "\n".join(lines)


# ───────────── 출력 검사 ─────────────
@dataclass(frozen=True)
class Inst:
    nums: frozenset          # sample_url에는 있고 url_template에는 없는 숫자(주문 번호 등)
    known: str               # 제목 + URL 패턴 + 그 상태 요소 이름(소문자). 여기 없는 숫자/따옴표 값은 지어낸 예시로 봄


def instance_numbers(s: M.State, gv: Optional[M.GraphVersion] = None) -> Inst:
    nums = set(re.findall(r"\d{2,}", s.sample_urls[0])) - set(re.findall(r"\d{2,}", s.url_template)) if s.sample_urls else set()
    names = [a.locator.name for a in (gv.action_list if gv else []) if a.src_state == s.state_id and a.locator and a.locator.name]
    return Inst(frozenset(nums), " ".join([s.title, s.url_template, *names]).lower())


_quoted = re.compile(r"['\"‘’“”]([^'\"‘’“”]{1,40})['\"‘’“”]")


def _drop_instance(xs: list[str], inst: Inst) -> list[str]:
    """인스턴스/지어낸 예시 값이 든 문장을 버린다: sample_url 인스턴스 숫자, 화면에 없는 2자리 이상 숫자('주문 123', '30일'),
    화면 요소 이름에 없는 따옴표 값('Bracket'). 2026-11-06 라이브 1상태 손 확인(dev 지도 mini-admin)에서 추가."""
    out = []
    for x in xs:
        if any(n in x for n in inst.nums):
            continue
        if any(n not in inst.known for n in re.findall(r"\d{2,}", x)):
            continue
        if any(q.strip().lower() not in inst.known for q in _quoted.findall(x)):
            continue
        out.append(x)
    return out


@dataclass
class StateOut:
    summary: list[str]
    requests: list[str]
    en: list[str]
    negatives: list[str]


def check_state(text: str, nums: Inst) -> StateOut:
    d = parse_json(text)
    if not isinstance(d, dict):
        raise ValueError("최상위가 객체가 아님")
    summ = d.get("summary")
    summ = [summ] if isinstance(summ, str) else summ
    out = StateOut(_drop_instance(L._clean(summ, True), nums)[:CAP["summary"]],
                   _drop_instance(L._clean(d.get("requests"), True), nums),
                   _drop_instance(L._clean(d.get("en"), False), nums)[:CAP["en"]],
                   L._clean(d.get("negatives"), True)[:CAP["negative"]])
    if not out.requests:
        raise ValueError("requests가 없음(한글 2-80자 문장 목록이어야 함)")
    return out


def check_actions(text: str, keys: list[M.Action], nums: Inst) -> dict[int, dict]:
    d = parse_json(text)
    acts = d.get("actions") if isinstance(d, dict) else d
    if not isinstance(acts, list):
        raise ValueError("actions 목록이 없음")
    out = {}
    for it in acts:
        if not isinstance(it, dict):
            continue
        m = re.fullmatch(r"A?(\d+)", str(it.get("id", "")).strip())
        i = int(m.group(1)) - 1 if m else -1
        if not 0 <= i < len(keys):
            continue
        a, k = keys[i], key_kind(keys[i])
        goals = _drop_instance(L._clean(it.get("goals"), None), nums)[:CAP["action"]]
        hint = None
        if k not in ("unexplored", "menu"):
            h = L._clean([it.get("hint")], True)
            hint = h[0] if h else None
            if hint and L._irrev.search(hint) and a.risk.irreversible != "yes":
                hint = None
            if hint and k == "risky" and L._reassure.search(hint):
                hint = None
        out[i] = {"goals": goals, "hint": hint}
    return out


# ───────────── LLM 호출 ─────────────
@dataclass
class Cost:
    calls: int = 0
    retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    ms: float = 0.0
    cached: int = 0
    errors: int = 0

    def add(self, rep):
        self.calls += 1
        self.tokens_in += rep.tokens_in
        self.tokens_out += rep.tokens_out
        self.ms += rep.latency_ms
        self.cached += rep.cached


def ask(llm: LLM, system: str, user: str, parse, cost: Cost, max_tokens: int, max_retries: int = 2):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for _ in range(max_retries + 1):
        try:
            rep = llm.chat(msgs, max_tokens=max_tokens)
        except LLMError:
            cost.errors += 1
            return None
        cost.add(rep)
        try:
            return parse(rep.text)
        except (ValueError, TypeError, AttributeError) as e:
            cost.retries += 1
            msgs = msgs + [{"role": "assistant", "content": rep.text[:1500]},
                           {"role": "user", "content": f"형식 오류: {e}. 규칙대로 JSON 하나만 다시 출력해."}]
    return None


# ───────────── 라벨 조립 / 검증 ─────────────
def _bigrams(t: str) -> set[str]:
    t = re.sub(r"\s+", "", t.lower())
    return {t[i:i + 2] for i in range(len(t) - 1)} or {t}


def dedupe(xs: list[str], thr: float = 0.8) -> list[str]:
    out: list[str] = []
    for x in xs:
        bx = _bigrams(x)
        if all(len(bx & _bigrams(y)) / len(bx | _bigrams(y)) < thr for y in out):
            out.append(x)
    return out


def _lb(label_set: str, sid: str, text: str, view: Optional[str], **kw) -> M.Label:
    lb = make_label(label_set, sid, text, **kw)
    return lb.model_copy(update={"view": view}) if view else lb


def assemble(label_set: str, gv: M.GraphVersion, keys: dict, st: dict[str, StateOut], acts: dict[str, dict]) -> list[M.Label]:
    """관점별 출력 -> 라벨(상태 안 중복 제거 + 상한). 같은 문장이 둘이면(label_id 같음) 뒤의 것."""
    out: list[M.Label] = []
    for sid, so in st.items():
        out += [_lb(label_set, sid, t, "summary") for t in so.summary]
        out += [_lb(label_set, sid, t, "request") for t in dedupe(so.requests)[:CAP["request"]]]
        out += [_lb(label_set, sid, t, "en", lang="en") for t in so.en]
        out += [_lb(label_set, sid, t, None, kind="negative") for t in so.negatives]
    for sid, d in acts.items():
        for i, it in sorted(d.items()):
            a = keys[sid][i]
            out += [_lb(label_set, a.src_state, g, "action", lang="ko" if L._hangul.search(g) else "en", action_id=a.action_id)
                    for g in dedupe(it["goals"])[:CAP["action"]]]
            if it["hint"]:
                out.append(make_label(label_set, a.src_state, it["hint"], kind="action_hint", action_id=a.action_id))
    return list({lb.label_id: lb for lb in out}.values())


def self_ranks(gv: M.GraphVersion, labels: list[M.Label], meta: M.LabelSetMeta, k: int = 3) -> dict[str, Optional[int]]:
    """요청(view=request/action) 라벨마다, 지도 전체 BM25(이 세트 + 제목 + 행동 이름)에서 자기 문장 문서만 빼고 검색했을 때
    자기 목표의 순위(1부터, k위 밖이면 None). 서버 검색(store.search_goals)과 같은 문서/점수/최저 점수 규칙."""
    from axis.serve import store
    gv2 = dataclasses.replace(gv, labels=labels, label_sets={meta.label_set: meta})
    docs, _, _ = store.build_docs(gv2)
    bm = store.BM25([d.text for d in docs])
    idx = {id(d.label): i for i, d in enumerate(docs) if d.label is not None}
    out = {}
    for lb in labels:
        if lb.view not in ("request", "action") or id(lb) not in idx:
            continue
        own = store._goal_of(gv, lb.action_id) if lb.action_id else (lb.state_id, None)
        sc = bm.scores(lb.text)
        sc[idx[id(lb)]] = 0.0
        best: dict[tuple, float] = {}
        for i in sc.argsort()[::-1][:200]:
            if sc[i] < store.MIN_SCORE:
                break
            key = (docs[i].goal_state, docs[i].goal_action)
            best[key] = max(best.get(key, 0.0), float(sc[i]))
        ranked = [kk for kk, _ in sorted(best.items(), key=lambda kv: -kv[1])][:k]
        out[lb.label_id] = ranked.index(own) + 1 if own in ranked else None
    return out


def _winner_title(gv: M.GraphVersion, labels, meta, text: str, own: tuple) -> str:
    from axis.serve import store
    gv2 = dataclasses.replace(gv, labels=labels, label_sets={meta.label_set: meta})
    sm = store.site_from_gv("x", gv2)
    for c in store.search_goals(sm, text, k=3):
        if (c["goal"]["state_id"], c["goal"]["action_id"]) != own:
            return c["state_title"]
    return "(아무 화면도 안 나옴)"


# ───────────── 실행 ─────────────
def run(gv: M.GraphVersion, label_set: str, llm: LLM, v: HVariant = HVariant(), facts_set: Optional[str] = "fs-html-v1",
        verify: bool = True, rounds: int = 2, workers: int = 3) -> tuple[list[M.Label], M.LabelSetMeta, dict]:
    """반환 (최종 라벨, 메타, 통계). 통계 'round0_labels' = 검증 전 라벨(절제용, 상한/중복 제거는 같음)."""
    t0 = time.perf_counter()
    pf = {f.state_id: f for f in gv.facts.get(facts_set or "", [])} if v.rich else {}
    keys = assign_key_actions(gv)
    states = L._bfs_order(gv)
    cost = Cost()
    sys_state, sys_act, sys_regen = _prompt("state", v), _prompt("action", v), _prompt("regen", v)

    def one(s: M.State):
        nums = instance_numbers(s, gv)
        facts = state_facts(gv, s, pf.get(s.state_id), v)
        so = ask(llm, sys_state, facts, lambda t: check_state(t, nums), cost, 700)
        ac = None
        if keys[s.state_id]:
            ac = ask(llm, sys_act, action_facts(gv, s, keys[s.state_id]),
                     lambda t: check_actions(t, keys[s.state_id], nums), cost, 120 + 110 * len(keys[s.state_id]))
        return s.state_id, so, ac, facts

    with cf.ThreadPoolExecutor(max_workers=min(workers, 3)) as ex:
        res = list(ex.map(one, states))
    st = {sid: so for sid, so, _, _ in res if so}
    acts = {sid: ac for sid, _, ac, _ in res if ac}
    facts_by = {sid: f for sid, _, _, f in res}
    meta = M.LabelSetMeta(label_set=label_set, producer="llm", model=llm.model, prompt_id=f"{PROMPT_ID}+{v.name}",
                          prompt_sha=prompt_sha(v), created_at=M.utcnow(), langs=["ko", "en"])
    labels0 = assemble(label_set, gv, keys, st, acts)
    stats = {"states": len(states), "ok": len(st), "failed": [s.state_id for s in states if s.state_id not in st],
             "key_actions": sum(len(x) for x in keys.values()), "round0_labels": labels0, "rounds": []}
    r0 = self_ranks(gv, labels0, meta)
    per_state: dict[str, list] = {}
    for lb in labels0:
        if lb.label_id in r0 and lb.view == "request":
            per_state.setdefault(lb.state_id, []).append(r0[lb.label_id] is not None)
    stats["self_top3_round0"] = round(sum(r is not None for r in r0.values()) / max(len(r0), 1), 3)
    stats["self_top3_round0_n"] = len(r0)
    weak = sorted(sid for sid, xs in per_state.items() if sum(xs) / len(xs) < WEAK_BELOW)
    stats["weak_states"] = weak
    labels = labels0
    if verify:
        for rnd in range(1, rounds + 1):
            ranks = self_ranks(gv, labels, meta)
            bad = {lid for lid, r in ranks.items() if r is None}
            stats["rounds"].append({"round": rnd, "checked": len(ranks), "failed": len(bad)})
            if not bad:
                break
            by_lid = {lb.label_id: lb for lb in labels}
            fails: dict[str, list[str]] = {}
            for lid in bad:
                lb = by_lid[lid]
                if lb.view == "request":
                    fails.setdefault(lb.state_id, []).append(lb.text)

            def regen(sid: str):
                own = (sid, None)
                lines = [f"- {t} (→ '{_winner_title(gv, labels, meta, t, own)}' 화면으로 검색됨)" for t in sorted(fails[sid])]
                nums = instance_numbers(gv.states[sid], gv)
                user = facts_by[sid] + "\n\n헷갈린 요청:\n" + "\n".join(lines) + f"\n새 요청 {len(lines)}개를 만들어."
                return sid, ask(llm, sys_regen, user, lambda t: parse_regen(t, nums), cost, 60 + 40 * len(lines))
            with cf.ThreadPoolExecutor(max_workers=min(workers, 3)) as ex:
                new = dict(ex.map(regen, sorted(fails)))
            for sid, so in st.items():
                keep = [t for t in so.requests if not any(lb.state_id == sid and lb.text == t and lb.label_id in bad
                                                         for lb in labels)]
                st[sid] = dataclasses.replace(so, requests=keep + (new.get(sid) or []))
            acts = {sid: {i: {**it, "goals": [g for g in it["goals"]
                                               if not any(lb.label_id in bad and lb.text == g and lb.action_id == keys[sid][i].action_id
                                                          for lb in labels)]}
                          for i, it in d.items()} for sid, d in acts.items()}
            labels = assemble(label_set, gv, keys, st, acts)
        ranks = self_ranks(gv, labels, meta)
        bad = {lid for lid, r in ranks.items() if r is None}
        stats["final_dropped"] = len(bad)
        labels = [lb for lb in labels if lb.label_id not in bad]
    stats.update({"replies": cost.calls, "retries": cost.retries, "errors": cost.errors, "cache_hits": cost.cached,
                  "tokens_in": cost.tokens_in, "tokens_out": cost.tokens_out, "llm_ms": round(cost.ms),
                  "wall_s": round(time.perf_counter() - t0, 1), "labels": len(labels), "by_view": {}})
    for lb in labels:
        kk = f"{lb.kind}/{lb.view or '-'}"
        stats["by_view"][kk] = stats["by_view"].get(kk, 0) + 1
    meta.cost = M.LabelCost(llm_calls=cost.calls, tokens_in=cost.tokens_in, tokens_out=cost.tokens_out)
    meta.notes = (f"axis.label.heavy variant={v.name} facts={facts_set if v.rich else None} verify={verify} rounds={len(stats['rounds'])}, "
                  f"상태 {len(st)}/{len(states)} 성공, 재요청 {cost.retries}, 캐시 hit {cost.cached}, "
                  f"자기 검색 top3(처음) {stats['self_top3_round0']}, 끝까지 못 찾아 버림 {stats.get('final_dropped', 0)}, "
                  f"weak {len(weak)}: {','.join(weak)[:300]}")
    return labels, meta, stats


def parse_regen(text: str, nums: Inst) -> list[str]:
    d = parse_json(text)
    xs = _drop_instance(L._clean(d.get("requests") if isinstance(d, dict) else d, True), nums)
    if not xs:
        raise ValueError("requests 없음")
    return xs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="무거운 라벨러 v1 (학교 서버, 오프라인)")
    ap.add_argument("version_dir")
    ap.add_argument("--label-set", default="ls-heavy-v1")
    ap.add_argument("--variant", default="full", choices=sorted(VARIANTS))
    ap.add_argument("--facts-set", default="fs-html-v1")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--cache", default=str(ROOT / ".cache" / "llm"), help="디스크 캐시 폴더('' = 끔)")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    gv = M.load_version(a.version_dir)
    llm = LLM(a.url, a.model, Path(a.cache) if a.cache else None, timeout=120)
    labels, meta, st = run(gv, a.label_set, llm, VARIANTS[a.variant], a.facts_set, verify=not a.no_verify)
    print(json.dumps({k: v for k, v in st.items() if k != "round0_labels"}, ensure_ascii=False))
    if st["ok"] == 0:
        print("라벨 0개(LLM 서버 확인: curl -s localhost:18001/v1/models)")
        return 1
    if a.dry_run:
        for lb in labels:
            print(lb.state_id, lb.action_id or "-", lb.kind, lb.view, lb.lang, lb.text)
        return 0
    p = write_label_set(Path(a.version_dir), meta, labels)
    rep = p.with_name(f"{meta.label_set}.report.json")
    rep.write_text(json.dumps({k: v for k, v in st.items() if k != "round0_labels"}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"wrote {len(labels)} labels -> {p} (+ {rep.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
