"""LLM 라벨러 v0 (학교 서버 qwen35-9b, 오프라인 전용). 상태마다 LLM 1회 -> 한국어 목표 문장 + 영어 + 핵심 행동 목표/안내.

    python -m axis.label.llm <버전 디렉터리> --label-set ls-llm-v0 [--variant v0] [--headings f.json] [--dry-run]

입력은 관측기/빌더가 남긴 사실만: 짧은 제목, url_template, 열린 UI(ui key), (있으면) headings, 나가는 행동의
role:name과 도착 화면 제목. 화면 글자 본문은 안 넣는다(지도에 없음).

- 상태 라벨: ko {n_ko}개 + en 1-2개 (capability, 목표 = 상태).
- 핵심 행동 라벨: type/select, submit, 위험(not_executed_risky 또는 irreversible=yes), 목록 항목(collection_item),
  안 가 본 링크(dst 모름: 예산/사이트 밖). 목표 문장(capability + action_id), 앞의 넷은 단계 안내(action_hint) 1줄.
  같은 (role, name, kind) 행동은 사이트 전체에서 한 번만(entry에서 가장 가까운 상태의 것) 라벨을 단다.
  안 그러면 'Account' 버튼처럼 상태마다 있는 행동이 후보 여러 개로 갈라진다.
- 검사: JSON 형식, 문장 길이 2-80, ko는 한글 포함, 행동 id는 준 것만, 위험 표시 없는 행동에 '되돌릴 수 없' 안내는 버림.
  형식이 틀리면 오류를 알려 주고 최대 2번 다시 묻는다.
- 출처: LabelSetMeta(producer=llm, model, prompt_id=state-v0[+변형], prompt_sha=프롬프트 파일+변형 해시, cost).
- 캐시: 같은 요청(모델+메시지+max_tokens)은 디스크 캐시(기본 .cache/llm)에서 읽는다. 수동 라벨은 안 건드린다
  (새 세트 이름으로 추가만, axis.label.write).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import re
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from axis.build._paths import ROOT, models as M
from axis.label.heuristic import short_title
from axis.label.write import make_label, write_label_set
from axis.llmclient import LLM, DEFAULT_MODEL, DEFAULT_URL, LLMError, parse_json

PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_ID = "state-v0"
MAX_ELEMS = 25
MAX_KEY = 12
_hangul = re.compile(r"[가-힣]")
_irrev = re.compile(r"되돌릴 수 없|되돌릴수없|복구할 수 없|취소할 수 없")
# 위험 행동에 '안전/되돌릴 수 있음'류 안내는 버린다: 확인 창 문구에 그대로 들어가서 경고를 흐린다(페이지 글이 프롬프트에 들어가므로
# 유도될 수 있음, 리뷰 1)
_reassure = re.compile(r"되돌릴 ?수 ?있|복구할 ?수 ?있|취소할 ?수 ?있|안전|걱정\s*(?:없|마)|바로 누르|undo|safe", re.I)


@dataclass(frozen=True)
class Variant:
    """프롬프트 변형(절제 실험용). 기본값 = v0."""
    name: str = "v0"
    elements: bool = True      # 요소 목록(role:name → 도착 화면) 넣기
    headings: bool = False     # headings 넣기(사이드카 파일이 있을 때만 의미)
    fewshot: bool = False      # 가상 사이트 예시 1개
    n_ko: str = "3-5"          # 상태당 한국어 문장 수

    @property
    def prompt_id(self) -> str:
        return PROMPT_ID if self.name == "v0" else f"{PROMPT_ID}+{self.name}"


VARIANTS = {v.name: v for v in [
    Variant(), Variant("noelem", elements=False), Variant("head", headings=True), Variant("fewshot", fewshot=True),
    Variant("n3", n_ko="3"), Variant("n6", n_ko="6")]}


def prompt_texts(v: Variant) -> tuple[str, list[dict]]:
    system = (PROMPTS / f"{PROMPT_ID}.system.txt").read_text(encoding="utf-8").replace("{n_ko}", v.n_ko)
    shots = json.loads((PROMPTS / f"{PROMPT_ID}.fewshot.json").read_text(encoding="utf-8")) if v.fewshot else []
    return system, shots


def prompt_sha(v: Variant) -> str:
    system, shots = prompt_texts(v)
    blob = json.dumps({"system": system, "shots": shots, "variant": asdict(v), "facts": FACTS_VERSION},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


# ───────────── 사실(facts) 만들기 ─────────────
FACTS_VERSION = "facts-v1"   # facts 문자열 형식을 바꾸면 올린다(prompt_sha에 들어감). v1: 핵심 행동 없음을 명시


def _ui_line(ui: M.UIState) -> str:
    parts = [f"열린 창 {', '.join(ui.overlays)}" if ui.overlays else "",
             f"펼친 것 {', '.join(ui.expanded)}" if ui.expanded else "",
             f"선택된 탭 {', '.join(ui.selected)}" if ui.selected else ""]
    return "; ".join(p for p in parts if p) or "없음"


def _dst_text(gv: M.GraphVersion, a: M.Action) -> str:
    if a.dst_state is None:
        return {"not_executed_risky": "(안 눌러 봄: 위험)", "post_navigation": "(안 눌러 봄: POST 이동)", "not_executed_budget": "(안 가 봄)",
                "off_site": "(사이트 밖)", "auth_boundary": "(로그인 화면, 사이트 밖)"}.get(a.dst_unknown_reason or "", "(모름)")
    if a.dst_state == a.src_state:
        return "(같은 화면)"
    d, s = gv.states[a.dst_state], gv.states[a.src_state]
    t = short_title(d.title)
    if d.url_template == s.url_template and d.ui.key() != s.ui.key():
        return f"{t} ({_ui_line(d.ui)})"
    return t


def _elem_name(a: M.Action) -> str:
    loc = a.locator
    if a.param_slot and a.param_slot.source == "collection_item":
        return f"{loc.role or 'clickable'}:<목록 항목{' ' + a.param_slot.row_pattern if a.param_slot.row_pattern else ''}>"
    return f"{loc.role or 'clickable'}:{(loc.name or '')[:60]}"


def key_kind(a: M.Action) -> Optional[str]:
    """핵심 행동 종류. None = 핵심 아님."""
    if a.kind == "navigate" or a.locator is None:
        return None
    if a.dst_unknown_reason in ("not_executed_risky", "post_navigation") or a.risk.irreversible == "yes":
        return "risky"
    if a.kind in ("type", "select"):
        return "input"
    if a.kind == "submit":
        return "submit"
    if a.param_slot and a.param_slot.source == "collection_item":
        return "collection"
    if a.dst_state is None and a.locator.name:
        return "unexplored"
    return None


_KEY_ORDER = {"risky": 0, "submit": 1, "input": 2, "collection": 3, "unexplored": 4}
_KEY_TAG = {"risky": "[위험]", "submit": "[제출]", "input": "[입력]", "collection": "[목록 항목]", "unexplored": "[안 가 본 링크]"}


def _region_rank(region: Optional[str]) -> int:
    """본문 먼저, 바닥글(contentinfo) 마지막. 안 가 본 링크가 상태당 MAX_KEY개를 넘을 때 무엇을 남길지 정한다."""
    top = (region or "page").split(">")[0]
    return 3 if top == "contentinfo" else 2 if top == "banner" else 1 if top.startswith("navigation") else 0


def _bfs_order(gv: M.GraphVersion) -> list[M.State]:
    out, seen = [], set()
    out_edges: dict[str, list[str]] = {}
    for a in gv.action_list:
        if a.dst_state:
            out_edges.setdefault(a.src_state, []).append(a.dst_state)
    q = deque(sorted(s.state_id for s in gv.state_list if s.entry))
    seen.update(q)
    while q:
        sid = q.popleft()
        out.append(gv.states[sid])
        for d in sorted(set(out_edges.get(sid, []))):
            if d not in seen:
                seen.add(d)
                q.append(d)
    out += sorted((s for s in gv.state_list if s.state_id not in seen), key=lambda s: s.state_id)
    return out


def assign_key_actions(gv: M.GraphVersion) -> dict[str, list[M.Action]]:
    """상태 -> 그 상태에서 라벨을 달 핵심 행동(사이트 전체에서 (role, name, kind) 중복 제거, 상태당 MAX_KEY개)."""
    taken, out = set(), {}
    by_src: dict[str, list[M.Action]] = {}
    for a in gv.action_list:
        by_src.setdefault(a.src_state, []).append(a)
    for s in _bfs_order(gv):
        acts = [(key_kind(a), a) for a in sorted(by_src.get(s.state_id, []), key=lambda a: a.action_id)]
        acts = sorted([(k, a) for k, a in acts if k], key=lambda ka: (_KEY_ORDER[ka[0]], _region_rank(ka[1].region)))
        mine = []
        for k, a in acts:
            if len(mine) >= MAX_KEY:       # 상한 밖 행동은 taken에 안 넣어서 다음 상태가 라벨을 달 수 있게
                break
            sig = (a.locator.role, a.locator.name, a.kind, a.param_slot.source if a.param_slot else None)
            if sig in taken:
                continue
            taken.add(sig)
            mine.append(a)
        out[s.state_id] = mine
    return out


def facts(gv: M.GraphVersion, s: M.State, keys: list[M.Action], v: Variant,
          headings: Optional[list[str]] = None) -> str:
    lines = [f"화면: {short_title(s.title)[:80]}", f"URL 패턴: {s.url_template}", f"열린 UI: {_ui_line(s.ui)}"]
    if v.headings and headings:
        lines.append("제목(headings): " + " | ".join(h[:60] for h in headings[:8]))
    if v.elements:
        seen, el = set(), []
        acts = sorted((a for a in gv.action_list if a.src_state == s.state_id and a.locator),
                      key=lambda a: (a.dst_state is None, a.action_id))
        for a in acts:
            if not (a.locator.name or a.param_slot):
                continue
            line = f"- {_elem_name(a)} → {_dst_text(gv, a)}"
            if line not in seen:
                seen.add(line)
                el.append(line)
        if el:
            lines.append("요소(역할:이름 → 도착 화면):")
            lines += el[:MAX_ELEMS]
    if keys:
        lines.append("핵심 행동:")
        for i, a in enumerate(keys):
            k = key_kind(a)
            tags = _KEY_TAG[k] + ("[되돌릴 수 없음]" if a.risk.irreversible == "yes" else "") + \
                ("[안내]" if k != "unexplored" else "")
            slot = f" (값: {a.param_slot.value_kind})" if a.param_slot and a.param_slot.source == "user_text" else ""
            dst = f" → {_dst_text(gv, a)}" if a.dst_state else ""
            lines.append(f"A{i + 1} {tags} {_elem_name(a)}{slot}{dst}")
    else:   # 안 쓰면 모델이 행동을 지어내다가 max_tokens에서 잘린다(2026-11-06 측정: mini-admin 13개 중 1-2개 형식 오류)
        lines.append('핵심 행동: 없음 (actions는 빈 목록 [])')
    return "\n".join(lines)


# ───────────── 출력 검사 ─────────────
def _clean(xs, need_hangul: Optional[bool]) -> list[str]:
    out = []
    for x in xs if isinstance(xs, list) else []:
        if not isinstance(x, str):
            continue
        t = re.sub(r"^(\[[^\]]*\]\s*)+", "", M.norm_ws(x)).strip(" \"'")   # 앞에 붙은 [안내] 같은 태그 제거
        if not 2 <= len(t) <= 80:
            continue
        if need_hangul is True and not _hangul.search(t) or need_hangul is False and _hangul.search(t):
            continue
        if t not in out:
            out.append(t)
    return out


@dataclass
class Parsed:
    ko: list[str]
    en: list[str]
    actions: dict[int, dict]          # 키 행동 인덱스 -> {"goals": [...], "hint": str|None}
    dropped: list[str] = field(default_factory=list)


def check(text: str, keys: list[M.Action], max_ko: int) -> Parsed:
    """모델 출력 -> Parsed. 형식이 쓸 수 없으면 ValueError(다시 묻기)."""
    d = parse_json(text)
    if not isinstance(d, dict):
        raise ValueError("최상위가 객체가 아님")
    ko = _clean(d.get("ko"), True)
    if not ko:
        raise ValueError("ko 문장이 없음(한글 2-80자 문장 목록이어야 함)")
    out = Parsed(ko[:max_ko], _clean(d.get("en"), False)[:2], {})
    acts = d.get("actions") or []
    for it in acts if isinstance(acts, list) else []:
        if not isinstance(it, dict):
            continue
        m = re.fullmatch(r"A?(\d+)", str(it.get("id", "")).strip())
        i = int(m.group(1)) - 1 if m else -1
        if not 0 <= i < len(keys):
            out.dropped.append(f"없는 행동 id {it.get('id')!r}")
            continue
        a = keys[i]
        goals = _clean(it.get("goals"), None)[:2]
        hint = None
        if key_kind(a) != "unexplored":
            h = _clean([it.get("hint")], True)
            hint = h[0] if h else None
            if hint and _irrev.search(hint) and a.risk.irreversible != "yes":
                out.dropped.append(f"{a.action_id} 위험 표시 없는데 '되돌릴 수 없음' 안내: {hint}")
                hint = None
            if hint and key_kind(a) == "risky" and _reassure.search(hint):
                out.dropped.append(f"{a.action_id} 위험 행동에 안심시키는 안내: {hint}")
                hint = None
        out.actions[i] = {"goals": goals, "hint": hint}
    return out


def _max_ko(v: Variant) -> int:
    return int(v.n_ko.split("-")[-1])


# ───────────── 라벨 만들기 ─────────────
@dataclass
class StateResult:
    state_id: str
    parsed: Optional[Parsed]
    replies: int
    retries: int
    tokens_in: int
    tokens_out: int
    latency_ms: float
    cached: int
    error: Optional[str] = None


def label_state(llm: LLM, gv: M.GraphVersion, s: M.State, keys: list[M.Action], v: Variant,
                headings: Optional[list[str]] = None, max_retries: int = 2) -> StateResult:
    system, shots = prompt_texts(v)
    msgs = [{"role": "system", "content": system}, *shots,
            {"role": "user", "content": facts(gv, s, keys, v, headings)}]
    res = StateResult(s.state_id, None, 0, 0, 0, 0, 0.0, 0)
    max_tokens = 300 + 70 * max(len(keys), 1)
    for attempt in range(max_retries + 1):
        try:
            rep = llm.chat(msgs, max_tokens=max_tokens)
        except LLMError as e:
            res.error = str(e)[:200]
            return res
        res.replies += 1
        res.tokens_in += rep.tokens_in
        res.tokens_out += rep.tokens_out
        res.latency_ms += rep.latency_ms
        res.cached += rep.cached
        try:
            res.parsed = check(rep.text, keys, _max_ko(v))
            return res
        except (ValueError, TypeError, AttributeError) as e:
            res.retries += 1
            res.error = f"형식 오류: {e}"
            msgs = msgs + [{"role": "assistant", "content": rep.text[:1500]},
                           {"role": "user", "content": f"형식 오류: {e}. 규칙대로 JSON 하나만 다시 출력해."}]
    return res


def labels_from(gv: M.GraphVersion, label_set: str, keys: dict[str, list[M.Action]],
                results: list[StateResult]) -> list[M.Label]:
    out: list[M.Label] = []
    for r in results:
        if not r.parsed:
            continue
        out += [make_label(label_set, r.state_id, t) for t in r.parsed.ko]
        out += [make_label(label_set, r.state_id, t, lang="en") for t in r.parsed.en]
        for i, it in sorted(r.parsed.actions.items()):
            a = keys[r.state_id][i]
            for g in it["goals"]:
                out.append(make_label(label_set, a.src_state, g, lang="ko" if _hangul.search(g) else "en",
                                      action_id=a.action_id))
            if it["hint"]:
                out.append(make_label(label_set, a.src_state, it["hint"], kind="action_hint", action_id=a.action_id))
    return out


def run(gv: M.GraphVersion, label_set: str, llm: LLM, v: Variant = Variant(),
        headings: Optional[dict[str, list[str]]] = None, workers: int = 3) -> tuple[list[M.Label], M.LabelSetMeta, dict]:
    """버전 하나 라벨링. 반환 (라벨, 메타, 통계). 파일은 안 쓴다(쓰기는 write_label_set)."""
    keys = assign_key_actions(gv)
    states = _bfs_order(gv)
    with cf.ThreadPoolExecutor(max_workers=min(workers, 3)) as ex:
        results = list(ex.map(lambda s: label_state(llm, gv, s, keys[s.state_id], v, (headings or {}).get(s.state_id)),
                              states))
    labels = list({lb.label_id: lb for lb in labels_from(gv, label_set, keys, results)}.values())  # 같은 문장 두 번(write와 같은 규칙)
    stats = {"states": len(states), "ok": sum(r.parsed is not None for r in results),
             "failed": [(r.state_id, r.error) for r in results if r.parsed is None],
             "replies": sum(r.replies for r in results), "retries": sum(r.retries for r in results),
             "cache_hits": sum(r.cached for r in results),
             "tokens_in": sum(r.tokens_in for r in results), "tokens_out": sum(r.tokens_out for r in results),
             "latency_ms_per_state": sorted(round(r.latency_ms, 1) for r in results if r.replies),
             "key_actions": sum(len(k) for k in keys.values()),
             "dropped": [d for r in results if r.parsed for d in r.parsed.dropped],
             "labels": len(labels), "by_kind": {}}
    for lb in labels:
        k = f"{lb.kind}/{lb.lang}/{'action' if lb.action_id else 'state'}"
        stats["by_kind"][k] = stats["by_kind"].get(k, 0) + 1
    meta = M.LabelSetMeta(
        label_set=label_set, producer="llm", model=llm.model, prompt_id=v.prompt_id, prompt_sha=prompt_sha(v),
        created_at=M.utcnow(), langs=["ko", "en"],
        cost=M.LabelCost(llm_calls=stats["replies"], tokens_in=stats["tokens_in"], tokens_out=stats["tokens_out"]),
        notes=(f"axis.label.llm variant={v.name} ({asdict(v)}), temperature 0, thinking off, "
               f"상태 {stats['ok']}/{stats['states']} 성공, 재요청 {stats['retries']}, 캐시 hit {stats['cache_hits']}, "
               f"버린 항목 {len(stats['dropped'])}. cost는 캐시 hit 포함 이 세트를 만든 응답 전부의 토큰"))
    return labels, meta, stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="LLM 라벨러 v0 (학교 서버, 오프라인)")
    ap.add_argument("version_dir")
    ap.add_argument("--label-set", default="ls-llm-v0")
    ap.add_argument("--variant", default="v0", choices=sorted(VARIANTS))
    ap.add_argument("--headings", help="{state_id: [heading, ...]} JSON (선택)")
    ap.add_argument("--cache", default=str(ROOT / ".cache" / "llm"), help="디스크 캐시 폴더('' = 끔)")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--dry-run", action="store_true", help="파일은 안 쓰고 라벨만 출력")
    a = ap.parse_args(argv)
    gv = M.load_version(a.version_dir)
    heads = json.loads(Path(a.headings).read_text(encoding="utf-8")) if a.headings else None
    llm = LLM(a.url, a.model, Path(a.cache) if a.cache else None)
    labels, meta, stats = run(gv, a.label_set, llm, VARIANTS[a.variant], heads)
    print(json.dumps({k: v for k, v in stats.items() if k != "latency_ms_per_state"}, ensure_ascii=False))
    if stats["ok"] == 0:
        print("라벨 0개(LLM 서버 확인: curl -s localhost:18001/v1/models)")
        return 1
    if a.dry_run:
        for lb in labels:
            print(lb.state_id, lb.action_id or "-", lb.kind, lb.lang, lb.text)
        return 0
    p = write_label_set(Path(a.version_dir), meta, labels)
    print(f"wrote {len(labels)} labels -> {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
