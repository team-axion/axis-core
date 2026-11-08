"""사이트 지도 적재 + 목표 검색 + 경로 + where_am_i. 지도 파일은 읽기만 한다.

시작할 때 maps/<site>/ACTIVE 버전을 models.load_version으로 읽고 to_networkx 그래프와 projection(상태 쌍마다 가장 싼
행동만 남긴 DiGraph)을 한 번 만들어 둔다. models.plan()은 부를 때마다 projection을 새로 만들기 때문에
models._projection을 그래프 객체 기준 메모로 감싼다(plan 코드는 그대로 씀).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse

from axis.build._paths import models as M
from axis.crawl.urls import TRACKING_PARAMS
from axis.label.heuristic import short_title
from axis.serve.search import (BASE, BM25, LexConfig, LLMStats, SearchConfig, parse_rerank, parse_rewrite,
                               rerank_messages, rewrite_messages)
from axis.serve.hover import annotate_hover
from axis.serve.steps import mark_commit_looking, mark_final_risk, step_payload

log = logging.getLogger("axis.serve")

# ───────────── models.plan()이 쓰는 projection을 그래프마다 한 번만 만든다 ─────────────
# 결과를 그 그래프의 G.graph에 둔다(그래프가 사라지면 같이 사라짐). 지도는 불변이라 무효화할 일이 없다.
_orig_projection = M._projection


def _cached_projection(G):
    H = G.graph.get("_axis_projection")
    if H is None:
        H = G.graph["_axis_projection"] = _orig_projection(G)
    return H


M._projection = _cached_projection


@dataclass
class Doc:
    text: str
    goal_state: Optional[str]
    goal_action: Optional[str]
    source: str                      # label | title | action_name | item
    label: Optional[M.Label] = None
    item: Optional[M.CollectionItem] = None   # (builder-templates) 컬렉션 항목 목표(지도 items/ 파일)


def dkey(d: Doc) -> tuple:
    """목표 키 = (상태, 행동) + 항목이면 (항목 id,). 항목 없는 목표는 예전 두 칸 그대로(eval/테스트가 (상태, 행동)으로 찾음, 리뷰 H1).
    goal_key와 같은 모양."""
    return (d.goal_state, d.goal_action) + ((d.item.item_id,) if d.item else ())


@dataclass
class SiteMap:
    site: str
    gv: M.GraphVersion
    G: Any
    docs: list[Doc]
    bm25: BM25
    hints: dict[str, str] = field(default_factory=dict)   # action_id -> 한국어 action_hint 라벨
    ko_text: dict[tuple, str] = field(default_factory=dict)  # (state_id, action_id) -> 대표 한국어 라벨
    negs: dict[str, list[str]] = field(default_factory=dict)  # (labeler-v1) state_id -> negative 라벨(검색 문서 아님)
    cache: dict = field(default_factory=dict)                 # (labeler-v1) 다필드 색인/임베딩, 처음 쓸 때 만듦
    items: dict = field(default_factory=dict)                 # (builder-templates) item_id -> CollectionItem
    items_by_state: dict = field(default_factory=dict)        # state_id -> [CollectionItem] (지도 순서)

    @property
    def entry(self) -> str:
        return next(s.state_id for s in self.gv.state_list if s.entry)


def _goal_of(gv: M.GraphVersion, action_id: str) -> tuple[Optional[str], Optional[str]]:
    """dst를 아는 행동이 목표면 그 dst 상태를 목표로 본다(같은 검색 폼이 상태마다 있어도 후보 하나로 합침)."""
    a = gv.actions[action_id]
    if a.dst_state is not None and not a.in_place:
        return a.dst_state, None
    return None, action_id


_TEXT_PRI = {"manual": 2, "llm": 1, "static_ax": 0}


def build_docs(gv: M.GraphVersion, label_sets: Optional[list[str]] = None) -> tuple[list[Doc], dict, dict]:
    """label_sets=None이면 버전에 있는 라벨 세트 전부(예전 동작). 이름 목록을 주면 그 세트만."""
    docs, hints, ko, hint_pri = [], {}, {}, {}
    if label_sets is not None and set(label_sets) - set(gv.label_sets):
        log.warning("%s: 지도에 없는 라벨 세트 %s (있는 것: %s)", gv.manifest.version_id,
                    sorted(set(label_sets) - set(gv.label_sets)), sorted(gv.label_sets))
    for lb in gv.labels:
        if label_sets is not None and lb.label_set not in label_sets:
            continue
        if lb.kind == "negative":      # '이 화면이 안 다루는 요청'(labeler-v1): 거절 신호 전용, 검색 문서로 쓰면 안 됨
            continue
        if lb.kind == "action_hint":   # 단계 문구도 manual > llm > static_ax
            pri = _TEXT_PRI.get(gv.label_sets[lb.label_set].producer, 0)
            if lb.lang == "ko" and lb.action_id and pri >= hint_pri.get(lb.action_id, -1):
                hints[lb.action_id], hint_pri[lb.action_id] = lb.text, pri
            continue
        gs, ga = _goal_of(gv, lb.action_id) if lb.action_id else (lb.state_id, None)
        docs.append(Doc(lb.text, gs, ga, "label", lb))
        if lb.lang == "ko":     # 표시 문구: manual > llm > static_ax(휴리스틱), 같은 순위면 먼저 나온 것
            key = (gs, ga)
            pri = _TEXT_PRI.get(gv.label_sets[lb.label_set].producer, 0)
            if key not in ko or pri > ko[key][1]:
                ko[key] = (lb.text, pri)
    for s in gv.state_list:
        docs.append(Doc(short_title(s.title), s.state_id, None, "title"))
    # (builder-templates) 이름 있는 링크 하나로 가는 항목은 그 행동 이름 문서 대신 항목 문서로(같은 글자, 목표가 그 항목)
    item_links = {r[-1].action_id for it in gv.items for r in it.routes if len(r) == 1 and r[-1].value is None}
    for a in gv.action_list:
        nm = a.locator.name if a.locator else None
        if not nm or a.kind in ("type", "select") or a.in_place or a.action_id in item_links:
            continue
        gs, ga = _goal_of(gv, a.action_id)
        docs.append(Doc(nm, gs, ga, "action_name"))
    for it in gv.items:
        docs.append(Doc(it.text, it.state_id, None, "item", item=it))
    return docs, hints, {k: v[0] for k, v in ko.items()}


def site_from_gv(name: str, gv: M.GraphVersion, label_sets: Optional[list[str]] = None,
                 lex: LexConfig = BASE) -> SiteMap:
    G = M.to_networkx(gv)
    _cached_projection(G)
    docs, hints, ko = build_docs(gv, label_sets)
    negs: dict[str, list[str]] = {}
    for lb in gv.labels:
        if lb.kind == "negative" and (label_sets is None or lb.label_set in label_sets):
            negs.setdefault(lb.state_id, []).append(lb.text)
    by_state: dict[str, list] = {}
    for it in gv.items:
        by_state.setdefault(it.state_id, []).append(it)
    return SiteMap(name, gv, G, docs, BM25([d.text for d in docs], lex=lex), hints, ko, negs,
                   items={it.item_id: it for it in gv.items}, items_by_state=by_state)


def load_site(site_dir: Path, label_sets: Optional[list[str]] = None, lex: LexConfig = BASE) -> SiteMap:
    return site_from_gv(site_dir.name, M.load_version(M.resolve_active(site_dir)), label_sets, lex)


def load_all(maps_root, label_sets: Optional[list[str]] = None, lex: LexConfig = BASE) -> dict[str, SiteMap]:
    """maps_root: 지도 루트 하나 또는 여러 개(list). 루트 바로 아래 ACTIVE가 있으면 그 폴더 자체를 사이트 하나로 읽는다
    (데모: `--maps maps eval/maps/hanbit-living`). 같은 site id가 두 번 나오면 ValueError(어느 지도를 쓰는지 헷갈리지 않게)."""
    roots = [maps_root] if isinstance(maps_root, (str, Path)) else list(maps_root)
    out: dict[str, SiteMap] = {}
    for root in map(Path, roots):
        # 루트 자체가 사이트면 이름은 absolute()로('.'도 폴더 이름이 되게, resolve는 안 함: eval/env.py가 심볼릭 링크 이름을 site id로 씀)
        dirs = [root.absolute()] if (root / "ACTIVE").exists() else sorted(root.iterdir())
        n = len(out)
        for d in dirs:
            if (d / "ACTIVE").exists():
                if d.name in out:
                    raise ValueError(f"site id {d.name!r}가 지도 경로 두 곳에 있음: {d}")
                out[d.name] = load_site(d, label_sets, lex)
        if len(out) == n:
            log.warning("지도 경로 %s에서 읽은 사이트가 없음(ACTIVE 없음)", root)
    return out


# ───────────── where_am_i ─────────────
def norm_path(url: str) -> str:
    """관측 URL -> url_template과 비교할 path(+정렬한 쿼리). 빌더(axis.crawl.urls._norm)와 같은 규칙으로
    추적 파라미터(utm_* 등)를 빼고 '//'를 접고 끝 '/'를 뗀다(예전에는 캠페인 링크로 온 사용자가 '모르는 화면', 리뷰 1)."""
    u = urlparse(url)
    path = re.sub(r"/{2,}", "/", u.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    q = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k))
    return path + ("?" + urlencode(q) if q else "")


def check_snapshot(url: str, signature: dict) -> None:
    """요청 모델 검사용: URL을 풀 수 있고 signature가 스키마 Signature 모양인가. 아니면 ValueError(-> 422, 예전엔 500)."""
    urlparse(url).port                                     # 깨진 IPv6/포트면 ValueError
    try:
        M.Signature(**{k: v for k, v in signature.items() if k in ("skeleton_hash", "features", "parts", "part_features")})
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"bad signature: {str(e)[:200]}") from None


TIER = {"same": "green", "uncertain": "yellow", "different": "yellow", "none": "red"}


def form_names(sm: SiteMap, sid: str) -> set:
    """(design-v2 2단계 form_pos) 지도 화면의 본문 폼 칸·버튼 이름(행동 region이 'main>form'으로 시작). 한 URL 다단계 폼의 단계 표지."""
    key = ("form_names", sid)
    if key not in sm.cache:
        sm.cache[key] = {a.locator.name.strip() for a in sm.gv.action_list if a.src_state == sid and a.locator is not None
                         and a.locator.name and (a.region or "").startswith("main>form")}
    return sm.cache[key]


def _form_rerank(sm: SiteMap, cands: list, form: list[str]) -> tuple[list, dict]:
    """같은 URL 템플릿 후보(1위와 같은 템플릿, same/uncertain)를 '지금 보이는 본문 폼 칸 이름'과 지도 화면 폼 이름의 겹침(Jaccard)으로
    다시 줄 세운다. 겹침이 같으면 원래 순서. -> (새 후보 목록, {state_id: 겹침})"""
    if len(cands) < 2 or not form:
        return cands, {}
    seen = {f.strip() for f in form if f and f.strip()}
    tpl = sm.gv.states[cands[0][0]].url_template
    fs = {}
    for sid, cmp in cands:
        if sm.gv.states[sid].url_template == tpl and cmp.verdict in ("same", "uncertain"):
            names = form_names(sm, sid)
            fs[sid] = len(names & seen) / len(names | seen) if names | seen else 0.0
    if len(fs) < 2 or max(fs.values()) == 0:
        return cands, {}
    order = {sid: k for k, (sid, _) in enumerate(cands)}
    grp = sorted([c for c in cands if c[0] in fs], key=lambda c: (-fs[c[0]], order[c[0]]))
    rest = [c for c in cands if c[0] not in fs]
    return grp + rest, fs


def locate(sm: SiteMap, snapshot: dict, expected: Optional[str] = None, form: Optional[list[str]] = None) -> dict:
    """관측(url, ui, signature) -> {state_id, verdict, score, tier, by, on_expected, candidates}.
    verdict는 models.where_am_i 최고 후보의 판정. 기대 상태가 후보 안에 same/uncertain으로 있으면 그쪽을 고른다.
    form(design-v2 2단계 form_pos, 선택): 지금 보이는 본문 폼 칸 이름. 주면 같은 URL 템플릿 후보를 폼 이름 겹침으로 다시 줄 세우고,
    기대 상태는 겹침이 1위와 같을 때만 우선한다(한 URL 다단계 폼에서 앞 단계 기대 상태가 지금 단계를 덮던 것)."""
    ui = M.UIState(**{k: snapshot.get("ui", {}).get(k, []) for k in ("overlays", "expanded", "selected", "current")})
    sig = M.Signature(**{k: v for k, v in snapshot.get("signature", {}).items()
                         if k in ("skeleton_hash", "features", "parts", "part_features")})
    path = norm_path(snapshot.get("url", ""))
    cands = M.where_am_i(sm.gv, path, ui, sig)
    ignored = []
    if not cands and ui.overlays:
        # 지도 어느 화면에도 없는 창(설문, 이벤트 안내처럼 지도를 만든 뒤 생긴 대화상자)이 떠 있으면 그 창을 빼고 다시 맞춘다.
        # 창이 대상을 가리면 위젯이 '먼저 창을 닫으세요'로 안내한다(위젯 v2, docs/widget-v2.md §1)
        known = {o for st in sm.gv.state_list for o in st.ui.overlays}
        ignored = [o for o in ui.overlays if o not in known]
        if ignored:
            ui = M.UIState(overlays=[o for o in ui.overlays if o in known], expanded=ui.expanded, selected=ui.selected, current=ui.current)
            cands = M.where_am_i(sm.gv, path, ui, sig)
    missing = []
    if not cands:
        # 반대 경우: 지도를 만들 때 떠 있던 창(data.go.kr 설문 - 지도의 첫 화면이 '설문 창이 뜬 홈'뿐)을 사용자가 닫음.
        # 이 주소의 지도 화면이 가진 창 묶음을 하나씩 넣어 다시 맞춘다(창 하나 차이만, 처음 맞는 것)
        tried = set()
        for st in sm.gv.state_list:
            extra = tuple(o for o in st.ui.overlays if o not in ui.overlays)
            if not extra or extra in tried or not M.url_matches(path, st.url_template):
                continue
            tried.add(extra)
            ui2 = M.UIState(overlays=list(ui.overlays) + list(extra), expanded=ui.expanded, selected=ui.selected, current=ui.current)
            cands = M.where_am_i(sm.gv, path, ui2, sig)
            if cands:
                missing = list(extra)
                break
    fs = {}
    if form is not None:
        cands, fs = _form_rerank(sm, cands, form)
    pick = cands[0] if cands else None
    if expected and pick:   # 기대 상태는 최고 후보와 판정 등급이 같을 때만 우선(uncertain 기대 < same 다른 상태)
        for sid, cmp in cands:
            if sid == expected and cmp.verdict == pick[1].verdict and (sid not in fs or fs[sid] >= fs.get(pick[0], 0)):
                pick = (sid, cmp)
                break
    if pick is None:
        return {"state_id": None, "verdict": "none", "score": None, "tier": "red", "by": None, "path": path,
                "on_expected": False, "candidates": []}
    sid, cmp = pick
    return {"state_id": sid, "verdict": cmp.verdict, "score": cmp.score, "tier": TIER[cmp.verdict], "by": cmp.by,
            "path": path, "on_expected": sid == expected, "title": sm.gv.states[sid].title,
            "candidates": [{"state_id": s, "verdict": c.verdict, "score": c.score} for s, c in cands[:5]],
            **({"ignored_overlays": ignored} if ignored and cands else {}), **({"missing_overlays": missing} if missing else {})}


# ───────────── 검색 + 경로 ─────────────
def goal_key(g: dict) -> tuple:
    """(상태, 행동). 항목 목표면 (상태, 행동, 항목 id) — 항목 없는 목표는 예전처럼 두 칸(평가 정답 키와 같은 모양)."""
    it = (g.get("item") or {}).get("item_id")
    return (g.get("state_id"), g.get("action_id")) + ((it,) if it else ())


MIN_SCORE = 2.0   # 이보다 낮으면 후보로 안 냄(요청 낱말 하나 정도만 겹친 것). 데모 지도 두 개로만 정한 값


_LLMS: dict = {}


def _llm_for(cfg: SearchConfig):
    """서버용 LLM 클라이언트(디스크 캐시 없음: 사용자 요청문을 파일에 남기지 않음, 재시도 0, 짧은 timeout).
    cfg.cache_dir는 평가 하네스(eval/)만 켠다(같은 질의 재현)."""
    from axis.llmclient import DEFAULT_MODEL, DEFAULT_URL, LLM
    key = (cfg.llm_url or DEFAULT_URL, cfg.llm_model or DEFAULT_MODEL, cfg.llm_timeout, cfg.cache_dir)
    if key not in _LLMS:
        _LLMS[key] = LLM(key[0], key[1], cache_dir=cfg.cache_dir, timeout=cfg.llm_timeout, retries=0)
    return _LLMS[key]


def _ask(llm, msgs: list[dict], parse, st: LLMStats, max_tokens: int):
    """LLM 1회 + 파싱. 실패하면 None(부르는 쪽이 어휘 검색 결과로 물러남). 통계는 st에 더한다."""
    from axis.llmclient import LLMError
    try:
        rep = llm.chat(msgs, max_tokens=max_tokens)
    except LLMError as e:
        st.calls += 1
        st.errors.append(str(e)[:120])
        return None
    st.calls += 1
    st.ms += rep.latency_ms
    st.tokens_in += rep.tokens_in
    st.tokens_out += rep.tokens_out
    st.cached += rep.cached
    try:
        return parse(rep.text)
    except Exception as e:  # noqa: BLE001  (모델 출력이 이상해도 /plan은 어휘 결과로 물러남)
        st.errors.append(f"parse: {e}"[:120])
        return None


def _site_hint(sm: SiteMap) -> str:
    return f"{sm.gv.manifest.site} ({sm.gv.manifest.base_url})"


def search_goals(sm: SiteMap, query: str, k: int = 5, cfg: Optional[SearchConfig] = None,
                 stats: Optional[LLMStats] = None, llm=None, here: Optional[str] = None) -> list[dict]:
    """_search_goals + (design-v2 1단계, 선택) 1위 목표의 닫힌 선택지 대조(LLM 0). 걸리면 stats.opt_check에 근거,
    opt_check="on"이면 후보를 비운다(못 찾음), "shadow"면 기록만. 걸릴 때마다 로그 한 줄."""
    cfg = cfg or SearchConfig()
    st = stats if stats is not None else LLMStats()
    out = _search_goals(sm, query, k, cfg, st, llm, here)
    if cfg.opt_check and out:
        from axis.serve import options
        info = options.check(sm, query, out[0]["goal"], st.opt_args if cfg.opt_args else None)
        if info:
            st.opt_check = {**info, "mode": cfg.opt_check}
            # 요청 글자(값)는 로그에 안 남긴다(store_text와 같은 정책 쪽으로 보수적): 길이만. 값은 응답 options_check에만
            log.info("options_check fired site=%s mode=%s slot=%s kind=%s value=<%d chars> options=%s goal=%s", sm.site,
                     cfg.opt_check, info["slot"], info["kind"], len(info["value"]), info["options"], info["goal"])
            if cfg.opt_check == "on":
                return []
    return out


def _search_goals(sm: SiteMap, query: str, k: int, cfg: SearchConfig, st: LLMStats, llm, here: Optional[str]) -> list[dict]:
    """BM25 문서 점수 -> 목표(상태/행동)별 최고 점수로 모은다. 표시 문구는 한국어 수동 라벨 우선.
    cfg(기본 None = LLM 0회): rewrite면 LLM이 바꾼 질의들도 검색해서 목표별 최고 점수(max) 또는 한 질의로 이어 붙여(concat)
    검색, rerank면 상위 rerank_k 후보 중 LLM이 고른 것을 1위로 올린다. LLM이 실패하면 어휘 검색 결과 그대로.
    stats에 LLM 호출 수/시간을 더한다. llm을 주면 그 클라이언트(평가용 캐시)를 쓴다.
    here = 사용자가 지금 있는 상태 id(계획 출발점). graph_here일 때만 쓴다."""
    if cfg.uses_llm and llm is None:
        llm = _llm_for(cfg)
    queries = [query]
    if cfg.rewrite:
        rw = _ask(llm, rewrite_messages(query, _site_hint(sm)), parse_rewrite, st, 120)
        if rw:
            queries = [query] + rw if cfg.rewrite == "max" else [" ".join([query] + rw)]
    best: dict[tuple, tuple[float, Doc]] = {}
    for q in queries:
        for key, (score, d) in (_lexical_fields(sm, q, cfg.fields) if cfg.fields else _lexical(sm, q, cfg.opt_docs)).items():
            if key not in best or score > best[key][0]:
                best[key] = (score, d)
    if cfg.dense:
        best = _dense_merge(sm, query, best, cfg)
    if cfg.neg_reject and best:
        best = _neg_reject(sm, query, best)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:max(k, cfg.rerank_k if cfg.rerank else 0)]
    out = [_cand(sm, k[0], k[1], score, d) for k, (score, d) in ranked]
    if cfg.global_pick:
        return _global_pick(sm, query, out, k, cfg, st, llm)
    if cfg.graph_pick:
        return _graph_pick(sm, query, out, best, k, cfg, st, llm, here)
    if cfg.rerank and (len(out) >= 2 or cfg.rerank_reject and out):
        top = out[:cfg.rerank_k]
        negs = [sm.negs.get(_cand_state(sm, c), []) for c in top] if cfg.rerank_prompt == "rerank-v1" else None
        pick = _ask(llm, rerank_messages(query, top, cfg.rerank_prompt, negs), lambda t: parse_rerank(t, len(top)), st, 20)
        if pick:
            out.insert(0, out.pop(pick - 1))
            out[0]["reranked"] = True
        elif pick == 0 and cfg.rerank_reject:
            out = []
    return out[:k]


def _opt_index(sm: SiteMap) -> tuple[list[Doc], BM25]:
    """(design-v2 1단계) 지도 문서 + 닫힌 선택지 문서(목표 = 그 칸이 있는 화면) 색인. 처음 쓸 때 한 번."""
    if "opt_index" not in sm.cache:
        from axis.serve.options import option_docs
        docs = sm.docs + [Doc(t, sid, None, "option") for sid, t in option_docs(sm.gv)]
        sm.cache["opt_index"] = (docs, BM25([d.text for d in docs], lex=sm.bm25.lex))
    return sm.cache["opt_index"]


def _lexical(sm: SiteMap, q: str, opt_docs: bool = False) -> dict[tuple, tuple[float, Doc]]:
    """한 색인 BM25(예전 그대로): 목표별 최고 문서 점수, MIN_SCORE 미만은 버림.
    opt_docs면 선택지 문서를 더한 색인(선택지 문서가 이긴 목표는 표시용으로 그 목표의 대표 문서를 씀)."""
    docs, bm = _opt_index(sm) if opt_docs else (sm.docs, sm.bm25)
    best: dict[tuple, tuple[float, Doc]] = {}
    for h in bm.top(q, k=200):
        if h.score < MIN_SCORE:
            break
        d = docs[h.doc]
        key = dkey(d)
        if d.source == "option":
            if "opt_goal_docs" not in sm.cache:
                sm.cache["opt_goal_docs"] = _goal_docs(sm)
            d = sm.cache["opt_goal_docs"].get(key, d)
        if key not in best or h.score > best[key][0]:
            best[key] = (h.score, d)
    return best


def doc_field(d: Doc) -> str:
    return d.source if d.source != "label" else (d.label.view if d.label and d.label.view else "label")


def _field_index(sm: SiteMap) -> dict[str, tuple[list[int], BM25]]:
    if "fields" not in sm.cache:
        by: dict[str, list[int]] = {}
        for i, d in enumerate(sm.docs):
            by.setdefault(doc_field(d), []).append(i)
        sm.cache["fields"] = {f: (ix, BM25([sm.docs[i].text for i in ix], lex=sm.bm25.lex)) for f, ix in by.items()}
    return sm.cache["fields"]


def _lexical_fields(sm: SiteMap, q: str, weights: str) -> dict[tuple, tuple[float, Doc]]:
    """(labeler-v1) 칸(view)마다 따로 BM25(길이 정규화도 칸 안에서) -> 목표 점수 = 칸별 최고 점수의 가중합(mf-max는 최댓값)."""
    from axis.serve.search import FIELD_WEIGHTS
    w = FIELD_WEIGHTS[weights]
    per: dict[tuple, dict[str, tuple[float, Doc]]] = {}
    for f, (ix, bm) in _field_index(sm).items():
        for h in bm.top(q, k=200):
            d = sm.docs[ix[h.doc]]
            key = dkey(d)
            if f not in per.setdefault(key, {}) or h.score > per[key][f][0]:
                per[key][f] = (h.score, d)
    best = {}
    for key, fs in per.items():
        top = max(fs.values(), key=lambda sd: sd[0])
        score = top[0] if not w else sum(w.get(f, 1.0) * sc for f, (sc, _) in fs.items())
        if score >= MIN_SCORE:
            best[key] = (score, top[1])
    return best


def _dense_merge(sm: SiteMap, query: str, best: dict, cfg: SearchConfig) -> dict:
    """(labeler-v1) 임베딩: 목표 점수 = 그 목표 문서들과 질의의 코사인 최댓값. hybrid면 BM25 순위와 RRF(k=60), 아니면 임베딩만.
    임베딩 쪽은 코사인 dense_min 이상만 후보(그래야 '못 찾음'이 나옴)."""
    import numpy as np
    from axis.serve import dense
    key = ("dense", cfg.dense)
    if key not in sm.cache:
        sm.cache[key] = dense.encode(cfg.dense, [d.text for d in sm.docs])
    cos = sm.cache[key] @ dense.encode(cfg.dense, [query], query=True)[0]
    dbest: dict[tuple, tuple[float, Doc]] = {}
    for i in np.argsort(-cos)[:200]:
        if cos[i] < cfg.dense_min:
            break
        d = sm.docs[i]
        kk = dkey(d)
        if kk not in dbest:
            dbest[kk] = (float(cos[i]), d)
    if not cfg.hybrid:
        return dbest
    out: dict[tuple, tuple[float, Doc]] = {}
    for ranking in (best, dbest):
        for r, (kk, (_, d)) in enumerate(sorted(ranking.items(), key=lambda kv: -kv[1][0])):
            prev = out.get(kk, (0.0, d))
            out[kk] = (prev[0] + 1.0 / (60 + r + 1), prev[1])
    return out


def _cand_state(sm: SiteMap, c: dict) -> str:
    return c["goal"]["state_id"] or sm.gv.actions[c["goal"]["action_id"]].src_state


def _neg_reject(sm: SiteMap, query: str, best: dict) -> dict:
    """(labeler-v1, LLM 0) 1위 목표의 화면 negative 라벨 중 하나가 그 목표의 긍정 문서보다 요청과 BM25로 더 맞으면 그 화면 목표를 전부 뺀다.
    negative는 검색 문서가 아니므로 같은 어휘(BM25 idf)로 따로 점수만 낸다."""
    top, (score, d) = max(best.items(), key=lambda kv: kv[1][0])
    gs, ga = top[0], top[1]
    sid = gs or sm.gv.actions[ga].src_state
    negs = sm.negs.get(sid)
    if not negs:
        return best
    pos = [i for i, x in enumerate(sm.docs) if dkey(x) == top]
    bm = BM25([sm.docs[i].text for i in pos] + negs, lex=sm.bm25.lex)
    sc = bm.scores(query)
    if float(sc[len(pos):].max()) > float(sc[:len(pos)].max()):
        return {kk: v for kk, v in best.items() if (kk[0] or sm.gv.actions[kk[1]].src_state) != sid}
    return best


def goal_list(sm: SiteMap, query: str, n: int) -> list[dict]:
    """S0+G 목록: 지도 목표 전체(라벨, 상태 제목, 행동 이름 = S0 검색이 보는 목표와 같은 집합). n개가 넘으면 BM25 점수 순으로 n개
    (점수 0도 포함, 같은 점수는 지도 순서). 목표마다 문서 하나: 라벨 > 제목 > 행동 이름, 표시 문구는 한국어 라벨 우선."""
    first: dict[tuple, Doc] = {}
    for src in ("label", "title", "action_name", "item"):
        for d in sm.docs:
            if d.source == src:
                first.setdefault(dkey(d), d)
    keys = list(first)
    if len(keys) > n:
        sc = sm.bm25.scores(query)
        best: dict[tuple, float] = {}
        for i, d in enumerate(sm.docs):
            key = dkey(d)
            if key in first:
                best[key] = max(best.get(key, 0.0), float(sc[i]))
        keys = sorted(keys, key=lambda kk: -best.get(kk, 0.0))[:n]   # 안정 정렬: 같은 점수는 지도 순서
    return [_cand(sm, k[0], k[1], 0.0, first[k]) for k in keys]


def _goal_docs(sm: SiteMap) -> dict:
    """목표 (상태, 행동) -> 대표 문서(라벨 > 제목 > 행동 이름). goal_list와 같은 규칙."""
    first: dict[tuple, Doc] = {}
    for src in ("label", "title", "action_name", "item"):
        for d in sm.docs:
            if d.source == src:
                first.setdefault(dkey(d), d)
    return first


def _tag(sm: SiteMap, ga: Optional[str]) -> str:
    if ga is None:
        return "화면"
    irr = sm.gv.actions[ga].risk.irreversible
    return {"yes": "되돌릴 수 없는 버튼", "unknown": "결과 모르는 버튼"}.get(irr, "누르기")


def graph_list(sm: SiteMap, best: dict, n_states: int, cap: int, hops: int = 1, here: Optional[str] = None) -> list[dict]:
    """그래프 두 단계 목록. 1단계: 어휘 검색 점수 순 목표에서 서로 다른 화면 n_states개. 2단계: 그 화면의 목표(화면 자신 + 거기서
    나가는 행동 목표), 이어서 그 화면에서 나가는 행동이 가는 한 칸 이웃 화면의 목표. cap개까지, 순서는 화면 순위 -> 화면, 행동 순.
    어휘 검색 결과가 없으면(교차 언어 등) 빈 목록을 돌려주고 호출하는 쪽이 전체 목록으로 되돌린다.
    (graph-stage3) hops = 이웃 칸 수(0/1/2, 칸마다 앞 칸 화면에서 나가는 행동이 가는 화면), here = 현재 화면: entry가 아니고 상위 화면에
    없으면 맨 앞에 끼운다(상위 화면 n_states개는 그대로)."""
    first = _goal_docs(sm)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    states: list[str] = []
    for k, _ in ranked:
        gs, ga = k[0], k[1]
        sid = gs or sm.gv.actions[ga].src_state
        if sid not in states:
            states.append(sid)
        if len(states) >= n_states:
            break
    if not states:
        return []
    if here and here != sm.entry and here in sm.gv.states and here not in states:
        states.insert(0, here)
    by_state: dict[str, list[tuple]] = {}
    item_keys: list[tuple] = []
    for key in first:
        if len(key) == 3:               # (builder-templates) 항목 목표는 아래에서 따로(최대 ITEMS_IN_LIST개)
            item_keys.append(key)
            continue
        gs, ga = key[0], key[1]
        sid = gs or sm.gv.actions[ga].src_state
        by_state.setdefault(sid, []).append(key)
    order: list[tuple] = []
    seen: set = set()

    def add(sid: str) -> None:
        for key in sorted(by_state.get(sid, []), key=lambda kk: (kk[1] is not None, kk[1] or "")):
            if key not in seen:
                seen.add(key)
                order.append(key)

    for sid in states:
        add(sid)
    layer, done = list(states), set(states)
    for _ in range(hops):
        nxt: list[str] = []
        for sid in layer:
            for a in sm.gv.actions.values():
                if a.src_state == sid and a.dst_state and a.dst_state != sid:
                    add(a.dst_state)
                    if a.dst_state not in done:
                        done.add(a.dst_state)
                        nxt.append(a.dst_state)
        layer = nxt
    if item_keys:
        # 목록에 든 화면의 항목 중 어휘 점수 높은 순(같으면 지도 순서) 최대 ITEMS_IN_LIST개를 그 화면 줄 바로 뒤에 끼운다
        listed = {k[0] or sm.gv.actions[k[1]].src_state for k in order}
        pos = {k: i for i, k in enumerate(item_keys)}
        pool = sorted((k for k in item_keys if k[0] in listed), key=lambda k: (-(best.get(k, (0.0,))[0]), pos[k]))
        for k in pool[:ITEMS_IN_LIST]:
            last = max(i for i, o in enumerate(order) if (o[0] or sm.gv.actions[o[1]].src_state) == k[0])
            order.insert(last + 1, k)
    return [{**_cand(sm, k[0], k[1], 0.0, first[k]), "tag": _tag(sm, k[1])} for k in order[:cap]]


ITEMS_IN_LIST = 8     # graph 목록에 넣는 항목 목표 상한(사전 등록 R3)


def lexical_gate(sm: SiteMap, query: str) -> bool:
    """(c) 어휘 관문(사전 등록, docs/decisions-log.md): 요청의 낱말 토큰(w:, 어미 뗀 단어)이 지도 문서(라벨/제목/행동 이름) 어느 것과도
    안 겹치면 True. 교차 언어 예외: 요청 글자(한글/라틴)가 지도 문서에 아예 없는 글자면 False(LLM에 맡김).
    호출하는 쪽은 MIN_SCORE를 넘는 목표가 없을 때만 부른다."""
    from axis.serve.search import tokenize
    if "vocab" not in sm.cache:
        sm.cache["vocab"] = {t for d in sm.docs for t in tokenize(d.text, sm.bm25.lex) if t.startswith("w:")}
        sm.cache["scripts"] = {("ko" if re.search(r"[가-힣]", d.text) else "en") for d in sm.docs}
    script = "ko" if re.search(r"[가-힣]", query) else "en"
    if script not in sm.cache["scripts"]:
        return False
    words = {t for t in tokenize(query, sm.bm25.lex) if t.startswith("w:")}
    return not (words & sm.cache["vocab"])


def anchor_scores(sm: SiteMap, query: str) -> dict[str, float]:
    """(graph-stage3 anchor, review-3 D3의 앵커 부분) 화면마다 '들어오는 행동 이름'(다른 화면에서 이 화면으로 오는 행동의 이름, 중복 제거)
    문서 하나. 지도 문서 + 앵커 문서를 한 BM25(같은 lex)로 매겨 앵커 문서 점수(MIN_SCORE 이상)만 돌려준다. LLM 0."""
    from axis.serve.search import BM25
    if "anchor" not in sm.cache:
        names: dict[str, list[str]] = {}
        for a in sm.gv.actions.values():
            nm = a.locator.name if a.locator else None
            if nm and a.dst_state and a.dst_state != a.src_state and a.kind not in ("type", "select"):
                lst = names.setdefault(a.dst_state, [])
                if nm not in lst:
                    lst.append(nm)
        sids = sorted(names)
        texts = [d.text for d in sm.docs] + [" ".join(names[s]) for s in sids]
        sm.cache["anchor"] = (sids, BM25(texts, lex=sm.bm25.lex), len(sm.docs))
    sids, bm, n0 = sm.cache["anchor"]
    sc = bm.scores(query)
    return {s: float(sc[n0 + i]) for i, s in enumerate(sids) if float(sc[n0 + i]) >= MIN_SCORE}


def _with_anchor(sm: SiteMap, query: str, best: dict) -> dict:
    """화면 순위용 best 사본: 화면 목표 (sid, None) 점수 = max(원래, 앵커 점수). 화면 목표 문서가 없는 화면은 넣지 않는다."""
    out = dict(best)
    first = _goal_docs(sm)
    for sid, s in anchor_scores(sm, query).items():
        key = (sid, None)
        if key not in first:
            continue
        if key not in out or s > out[key][0]:
            out[key] = (s, first[key])
    return out


def _graph_pick(sm: SiteMap, query: str, lexical: list[dict], best: dict, k: int, cfg: SearchConfig, st: LLMStats, llm,
                here: Optional[str] = None) -> list[dict]:
    """LLM 1회: graph_list(상위 화면 + 나가는 행동 + 이웃)에서 하나(0 = 없음). 어휘 결과가 없으면 지도 전체 목록(태그 포함)을 쓴다."""
    from axis.serve.search import graph_messages
    rank = _with_anchor(sm, query, best) if cfg.graph_anchor and best else best   # 어휘 결과 없으면 B0처럼 전체 목록/관문(리뷰 LOW)
    gl = graph_list(sm, rank, cfg.graph_states, cfg.graph_cap, cfg.graph_hops, here if cfg.graph_here else None)
    if not gl:
        if cfg.graph_gate and lexical_gate(sm, query):
            st.gated = True
            return []                     # (c) 어휘 관문: 지도와 겹치는 낱말이 없음 -> LLM 없이 '없음'
        first = _goal_docs(sm)
        gl = [{**_cand(sm, k[0], k[1], 0.0, d), "tag": _tag(sm, k[1])} for k, d in list(first.items())[:cfg.graph_cap]]
    if not gl:
        return lexical[:k]
    if cfg.opt_lines:          # (design-v2 1단계) 화면/위험 버튼 줄에 '고를 수 있는 값'
        from axis.serve.options import line_text
        for c in gl:
            t = line_text(sm, c["goal"], c["tag"])
            if t:
                c["opts"] = t
    n = len(gl) + (1 if cfg.graph_none_item else 0)
    msgs = graph_messages(query, gl, cfg.graph_prompt, cfg.graph_none_item)
    if cfg.opt_args:
        from axis.serve.search import parse_pick_args
        r = _ask(llm, msgs, lambda t: parse_pick_args(t, n), st, 80)
        pick = None if r is None else r[0]
        st.opt_args = (r[1] or None) if r is not None else None
    else:
        pick = _ask(llm, msgs, lambda t: parse_rerank(t, n), st, 20)
    if pick is None:
        return lexical[:k]
    if pick == 0 or pick > len(gl):       # 0 또는 [없음] 줄
        return []
    g = {**gl[pick - 1], "graph_pick": True}
    rest = [c for c in lexical if goal_key(c["goal"]) != goal_key(g["goal"])]
    return ([g] + rest)[:k]


def _global_pick(sm: SiteMap, query: str, lexical: list[dict], k: int, cfg: SearchConfig, st: LLMStats, llm) -> list[dict]:
    """LLM 1회: 지도 목표 목록에서 하나(또는 0 = 없음). 고른 것을 1위로, 나머지는 어휘 검색 순서. LLM이 실패하면 어휘 결과."""
    from axis.serve.search import global_messages
    gl = goal_list(sm, query, cfg.global_k)
    if not gl:
        return lexical[:k]
    pick = _ask(llm, global_messages(query, gl), lambda t: parse_rerank(t, len(gl)), st, 20)
    if pick is None:
        return lexical[:k]
    if pick == 0:
        return []
    g = {**gl[pick - 1], "global_pick": True}
    rest = [c for c in lexical if goal_key(c["goal"]) != goal_key(g["goal"])]
    return ([g] + rest)[:k]


def _cand(sm: SiteMap, gs: Optional[str], ga: Optional[str], score: float, d: Doc) -> dict:
    sid = gs or sm.gv.actions[ga].src_state
    goal = {"state_id": gs, "action_id": ga}
    if d.item is not None:      # 항목 목표: 표시 문구 = 항목 이름(페이지 글자)
        goal["item"] = {"item_id": d.item.item_id, "text": d.item.text}
    return {"goal": goal, "score": round(score, 4),
            "text": d.item.text if d.item is not None else sm.ko_text.get((gs, ga), d.text), "matched": d.text,
            "source": d.source,
            "label_id": d.label.label_id if d.label else None,
            "label_set": d.label.label_set if d.label else None,
            "state_title": short_title(sm.gv.states[sid].title)}


def _item_plan(sm: SiteMap, src: str, goal: dict, item: M.CollectionItem) -> Optional[tuple]:
    """항목 목표: 항목의 대안 묶기 경로마다 그 행동들을 차례로 지나는 경로(구간마다 models.plan(goal_action=묶기 행동)),
    목표에 행동이 있으면 항목 화면에서 그 행동까지 이어 붙임. 가장 싼 것 -> (PlanStep 목록, 비용, {단계 위치: 묶을 값})."""
    best = None
    for route in item.routes:
        steps, cost, binds, cur, ok = [], 0.0, {}, src, True
        for b in route:
            a = sm.gv.actions.get(b.action_id)
            ps = M.plan(sm.gv, sm.G, cur, goal_action=b.action_id, k=1) if a is not None else []
            if not ps or a.dst_state is None:
                ok = False
                break
            steps += ps[0].steps
            cost += ps[0].cost
            if b.value:
                binds[len(steps) - 1] = b.value
            cur = a.dst_state
        if not ok:
            continue
        ga, gs = goal.get("action_id"), goal.get("state_id")
        if ga or (gs and gs != cur):
            ps = M.plan(sm.gv, sm.G, cur, goal_state=None if ga else gs, goal_action=ga, k=1)
            if not ps:
                continue
            steps += ps[0].steps
            cost += ps[0].cost
        if best is None or cost < best[1]:
            best = (steps, cost, binds)
    return best


def make_plan(sm: SiteMap, src: str, goal: dict, lang: str = "ko") -> Optional[dict]:
    item = sm.items.get((goal.get("item") or {}).get("item_id") or "")
    binds: dict = {}
    if item is not None:
        r = _item_plan(sm, src, goal, item)
        if r is None:
            return None
        p = M.Plan(r[0], r[1])
        binds = r[2]
    else:
        plans = M.plan(sm.gv, sm.G, src, goal_state=goal.get("state_id"), goal_action=goal.get("action_id"), k=1)
        if not plans:
            return None
        p = plans[0]
    steps = [step_payload(sm, s, i, lang, slot_value=binds.get(i)) for i, s in enumerate(p.steps)]
    if steps:
        mark_final_risk(steps[-1], lang)          # 마지막 단계 행동 risk가 yes/unknown이면 확인 창(이유 상관없이)
        mark_commit_looking(steps[-1], lang)      # 마지막 단계가 로그인/신청/결제류면 확인 창(steps.COMMIT_LOOKING)
    annotate_hover(sm, steps)                     # hover 단계: 부모 클릭 결과, 메뉴 안 열릴 때 바로 가기 주소(위젯 v2)
    out = {"src": src, "goal": goal, "cost": p.cost, "ends_irreversible": p.ends_irreversible,
           "goal_state": goal.get("state_id") or (p.steps[-1].dst if p.steps else src), "steps": steps}
    if item is not None:     # 확인 창이 항목 이름을 보이게(위젯 renderDialog), 계획에도 남김
        out["item"] = {"item_id": item.item_id, "text": item.text}
        for st in steps:
            if st["confirm"]:
                st["item"] = item.text
    return out


def bind_item(sm: SiteMap, query: str, goal: dict) -> dict:
    """(builder-templates R2, LLM 0) 항목 없는 목표가 항목 있는 화면(또는 그 화면에서 나가는 행동)이면, 요청과 그 화면 항목 이름의
    BM25(같은 토큰화)에서 MIN_SCORE 이상이고 1위가 하나뿐인 항목을 묶는다. 못 묶으면 목표 그대로(사용자가 목록에서 고름)."""
    if goal.get("item") or not sm.items_by_state:
        return goal
    sid = goal.get("state_id") or (sm.gv.actions[goal["action_id"]].src_state if goal.get("action_id") else None)
    its = sm.items_by_state.get(sid) or []
    if not its:
        return goal
    key = ("items_bm25", sid)
    if key not in sm.cache:
        sm.cache[key] = BM25([it.text for it in its], lex=sm.bm25.lex)
    sc = sm.cache[key].scores(query)
    order = sorted(range(len(its)), key=lambda i: -float(sc[i]))
    top = float(sc[order[0]])
    if top < MIN_SCORE or (len(order) > 1 and float(sc[order[1]]) >= top):
        return goal
    it = its[order[0]]
    return {**goal, "item": {"item_id": it.item_id, "text": it.text, "bound": "lexical"}}


def plan_for_query(sm: SiteMap, query: str, src: str, k: int = 5, lang: str = "ko",
                   cfg: Optional[SearchConfig] = None) -> tuple[list[dict], Optional[int], Optional[dict], dict]:
    """반환 마지막 dict = 지연 {search_ms(LLM 포함), plan_ms, llm_ms, llm_calls, llm_errors, llm_tokens, llm_cached}.
    cfg=None이면 LLM 0회 BM25 base(기본)."""
    t0 = time.perf_counter()
    st = LLMStats()
    # here는 graph_here일 때만 넘김(그 밖에는 예전 호출 모양 그대로: 테스트의 가짜 search_goals 등)
    cands = search_goals(sm, query, k, cfg, st, here=src) if cfg is not None and cfg.graph_here else search_goals(sm, query, k, cfg, st)
    t1 = time.perf_counter()
    chosen, plan = None, None
    for i, c in enumerate(cands):
        bound = bind_item(sm, query, c["goal"])
        p = make_plan(sm, src, bound, lang)
        if p is None and bound is not c["goal"]:      # 묶은 항목 경로가 안 나오면 묶기 전 목표로(갈 수 있던 후보를 잃지 않게, 리뷰 M5)
            p = make_plan(sm, src, c["goal"], lang)
        else:
            c["goal"] = bound
        c["reachable"] = p is not None
        c["n_steps"] = len(p["steps"]) if p else None
        c["ends_irreversible"] = bool(p and p["ends_irreversible"])
        if p is not None and plan is None:
            chosen, plan = i, p
    t2 = time.perf_counter()
    return cands, chosen, plan, {"search_ms": round((t1 - t0) * 1000, 2), "plan_ms": round((t2 - t1) * 1000, 2),
                                 "llm_ms": round(st.ms, 1), "llm_calls": st.calls, "llm_errors": st.errors,
                                 "llm_tokens": (st.tokens_in, st.tokens_out), "llm_cached": st.cached,
                                 **({"opt_check": st.opt_check} if st.opt_check else {})}


def plan_src(sm: SiteMap, loc: Optional[dict]) -> tuple[str, bool]:
    """현재 상태를 알면 거기서, 모르면(지도 밖/관측 없음) entry에서. 두 번째 값 = entry로 바꿨나."""
    if loc and loc["state_id"] and loc["verdict"] != "different":
        return loc["state_id"], False
    return sm.entry, True


def entry_url(sm: SiteMap) -> str:
    s = sm.gv.states[sm.entry]
    return urljoin(sm.gv.manifest.base_url + "/", (s.sample_urls or [s.url_template])[0])
