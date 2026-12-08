"""BM25 검색 (numpy, 외부 API 없음). 한국어는 공백 토큰 + 글자 bigram으로 쪼갠다.

"주문 취소하고 싶어" -> 공백 토큰 [주문, 취소하고] + bigram [주문, 취소, 소하] (불용어 bigram "하고", "싶어" 등은 뺌).
조사/어미가 붙어도 bigram이 겹쳐서 "주문 취소하기" 라벨과 맞는다.

선택(LexConfig, 기본은 위 그대로 = "base"):
- strip: 낱말 끝 조사/어미("을", "으로", "하고", "해줘" ...)를 떼고 나서 낱말/n-gram을 만든다("취소하고" -> "취소").
- tri: 글자 3-gram 가중치(0이면 끔). bi/word: bigram/낱말 가중치.
LLM 쪽(선택, 기본 끔): rewrite_prompt/parse_rewrite(질의 바꿔 쓰기), rerank_prompt/parse_rerank(상위 5개 다시 고르기).
호출과 점수 합치기는 axis.serve.store.search_goals가 한다(SearchConfig).
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

_tok = re.compile(r"[0-9a-z]+|[가-힣]+")
_hangul = re.compile(r"[가-힣]")
# 요청문에 흔한 말(검색 신호가 아님). bigram/토큰 둘 다에서 뺀다
STOP = {"싶어", "싶다", "싶은", "싶습", "하고", "고싶", "해줘", "해요", "어요", "주세", "세요", "하기", "어떻", "떻게",
        "방법", "알려", "려줘", "하는", "는데", "있어", "있나", "나요", "할래", "래요", "좀", "알아", "아보", "보고",
        "보기", "보려", "려고", "는지", "싶네", "할게", "해야", "되나", "되요", "돼요", "궁금", "금해", "the", "a", "an", "to",
        "of", "and", "or", "for", "your", "my", "i", "want", "how", "do", "is", "in", "on", "with", "page"}
# strip=True일 때 낱말 끝에서 떼는 조사/어미(긴 것부터). 떼고 남은 게 2글자 이상일 때만 뗀다("나이" -> 그대로)
ENDINGS = sorted(["하고싶어요", "하고싶어", "하고싶은", "하려면", "하려고", "하는법", "해주세요", "해줘요", "해줘", "할래요",
                  "할래", "하기", "하고", "해요", "하는", "했어", "하면", "해야", "합니다", "할게", "해", "줘", "에서는", "에서",
                  "으로", "로는", "부터", "까지", "한테", "에게", "이랑", "랑", "을", "를", "은", "는", "이", "가", "에", "의",
                  "도", "만", "과", "와", "로"], key=len, reverse=True)


@dataclass(frozen=True)
class LexConfig:
    name: str = "base"
    strip: bool = False
    tri: float = 0.0
    bi: float = 1.0
    word: float = 1.0


LEX = {c.name: c for c in [LexConfig(), LexConfig("strip", strip=True), LexConfig("tri", tri=0.5),
                           LexConfig("strip+tri", strip=True, tri=0.5),
                           LexConfig("strip+tri+word2", strip=True, tri=0.5, word=2.0)]}
BASE = LEX["base"]


def strip_ending(w: str) -> str:
    for e in ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 2:
            return w[: -len(e)]
    return w


def tokenize(text: str, cfg: LexConfig = BASE) -> list[str]:
    s = unicodedata.normalize("NFKC", text or "").lower()
    out = []
    for w in _tok.findall(s):
        if _hangul.match(w):
            if cfg.strip and w not in STOP:
                w = strip_ending(w)
            if w not in STOP and len(w) >= 2:
                out.append("w:" + w)
            if len(w) == 1 and w not in STOP:    # 한 글자 불용어('좀')가 색인되던 것(리뷰 1 L7)
                out.append("w:" + w)
            out += ["b:" + w[i:i + 2] for i in range(len(w) - 1) if w[i:i + 2] not in STOP]
            if cfg.tri:
                out += ["t:" + w[i:i + 3] for i in range(len(w) - 2)]
        elif w not in STOP:
            out.append("w:" + w)
    return out


@dataclass
class Hit:
    doc: int
    score: float


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75, lex: LexConfig = BASE):
        self.k1, self.b, self.lex = k1, b, lex
        toks = [tokenize(d, lex) for d in docs]
        self.vocab: dict[str, int] = {}
        for t in toks:
            for w in t:
                self.vocab.setdefault(w, len(self.vocab))
        n, v = len(docs), max(len(self.vocab), 1)
        self.tf = np.zeros((n, v), dtype=np.float32)
        for i, t in enumerate(toks):
            for w, c in Counter(t).items():
                self.tf[i, self.vocab[w]] = c
        dl = self.tf.sum(axis=1)
        self.norm = k1 * (1 - b + b * dl / max(dl.mean(), 1e-9)) if n else dl
        df = (self.tf > 0).sum(axis=0)
        self.idf = np.log(1 + (n - df + 0.5) / (df + 0.5)).astype(np.float32)
        wt = {"w": lex.word, "b": lex.bi, "t": lex.tri}
        self.weight = np.ones(v, dtype=np.float32)
        for w, i in self.vocab.items():
            self.weight[i] = wt[w[0]]

    def scores(self, query: str) -> np.ndarray:
        q = [self.vocab[w] for w in tokenize(query, self.lex) if w in self.vocab]
        if not q or not len(self.tf):
            return np.zeros(len(self.tf), dtype=np.float32)
        cols = np.array(sorted(set(q)))
        tf = self.tf[:, cols]
        part = self.weight[cols] * self.idf[cols] * tf * (self.k1 + 1) / (tf + self.norm[:, None])
        return part.sum(axis=1)

    def top(self, query: str, k: int = 20) -> list[Hit]:
        s = self.scores(query)
        idx = np.argsort(-s, kind="stable")[:k]
        return [Hit(int(i), float(s[i])) for i in idx if s[i] > 0]


# ───────────── 선택: LLM 질의 바꿔 쓰기 / 상위 후보 다시 고르기 (기본 끔) ─────────────
PROMPTS = Path(__file__).resolve().parents[1] / "label" / "prompts"


@dataclass(frozen=True)
class SearchConfig:
    """검색 설정. 기본값 = LLM 0회, 예전과 같은 BM25(base)."""
    lex: LexConfig = BASE
    rewrite: Optional[str] = None      # None | "max" (질의별 점수의 최댓값) | "concat" (원문+바꾼 말 한 질의로)
    rerank: bool = False               # 상위 rerank_k 후보를 LLM이 다시 고름(고른 것을 1위로)
    rerank_reject: bool = False        # LLM이 '없음'(0)이라고 하면 후보를 비움
    rerank_k: int = 5
    global_pick: bool = False          # S0+G: 지도 목표 전체 목록(최대 global_k)에서 LLM이 한 번 고름, 0이면 후보 비움
    global_k: int = 100
    graph_pick: bool = False           # S0+Gg: 그래프 두 단계. 어휘 검색 상위 화면 + 그 화면에서 나가는 행동 + 한 칸 이웃 화면의 목표만 종류 태그를 달아 LLM이 한 번 고름
    graph_states: int = 5              # 상위 화면 수
    graph_cap: int = 60                # 목록 최대 길이
    graph_prompt: str = "graph-v0"     # graph-v1 = 목록 끝에 [없음] 줄(graph_none_item), graph-v0fs = 다른 사이트 대조 예시 2개
    graph_none_item: bool = False      # 목록 끝에 '[없음] 요청을 이루는 목표가 목록에 없음'을 붙이고 그걸 고르면 0(없음)
    graph_gate: bool = False           # 어휘 관문: MIN_SCORE 넘는 목표가 없고 요청 낱말(w:)이 지도 문서와 하나도 안 겹치면 LLM 없이 없음
    # (graph-stage3 ablation, 사전 등록 docs/graph-stage3.md §1, 전부 기본 = graph-select와 같음)
    graph_hops: int = 1                # 이웃 칸 수: 0 = 상위 화면 목표만, 1 = 한 칸 이웃(예전), 2 = 두 칸 이웃까지
    graph_here: bool = False           # 현재 화면(entry가 아니면)을 상위 화면 맨 앞에 끼움
    graph_anchor: bool = False         # 화면 순위에 '들어오는 행동 이름' 앵커 문서 점수(max)를 씀(review-3 D3의 앵커 부분)
    llm_url: Optional[str] = None      # None이면 axis.llmclient 기본값
    llm_model: Optional[str] = None
    llm_timeout: float = float(os.environ.get("AXIS_LLM_TIMEOUT", "8.0"))   # 기본 8초(그대로). 느린 LLM(agy 어댑터 등)을 평가할 때만 환경변수로 늘림
    cache_dir: Optional[str] = None    # 평가 전용: LLM 응답 디스크 캐시(재현용). 서버 기본은 None(사용자 요청문을 남기지 않음)
    # (labeler-v1, 전부 기본 끔, LLM 0회) docs/labeler-v1.md §4
    fields: Optional[str] = None       # 다필드 BM25: 라벨 view별 색인 + 가중합(FIELD_WEIGHTS 이름). None = 한 색인(예전)
    dense: Optional[str] = None        # 임베딩 모델 이름(axis.serve.dense, fastembed, CPU). None = 끔
    dense_min: float = 0.6             # 임베딩 쪽 후보가 되려면 코사인 이 값 이상(못 찾음을 낼 수 있게)
    hybrid: bool = False               # BM25 목표 순위 + 임베딩 목표 순위를 RRF(k=60)로 합침. False면 dense만
    neg_reject: bool = False           # 1위 화면의 negative 라벨이 그 화면 긍정 문서보다 요청과 더 맞으면 그 화면 후보를 뺌
    rerank_prompt: str = "rerank-v0"   # rerank-v1 = 후보마다 '이 화면에 없는 것'(negative 라벨)을 같이 보여 줌
    # (design-v2 1단계, 전부 기본 끔, LLM 추가 0회) 지도의 닫힌 선택지(param_slot.options) 쓰기. axis/serve/options.py, docs/design-v2-step1.md
    opt_lines: bool = False            # graph 목록 줄에 '고를 수 있는 값'(화면 체인의 select/radio 선택지)
    opt_docs: bool = False             # 같은 글자를 그 화면의 검색 문서(BM25)로 더함
    opt_check: Optional[str] = None    # None | "on"(요청 값이 닫힌 목록 밖이면 못 찾음 + 근거) | "shadow"(기록만, 결과는 그대로)
    opt_args: bool = False             # 같은 LLM 답에 args({칸: 값})를 받아 대조에 더함(graph_prompt가 args를 묻는 판이어야 함)
    # (design-v2 2단계, 전부 기본 끔) 마지막 항목을 live 페이지에서 묶기 + 확인 창 대상 지문. axis/serve/live.py, docs/design-v2-step2.md
    bind: Optional[str] = None         # None | "on": 항목 단계에서 위젯이 보낸 live 후보 줄을 묶음(LLM 0), 확인 단계 지문 대조
    bind_llm: bool = False             # 어휘 묶기가 못 정하면(cross, tie) live 후보 이름 위에서 LLM 1회(S1+M식 live 고르기)
    bind_walk: bool = False            # '목록에 없음'이면 다음 쪽 / 같은 항목으로 가는 다른 목록 화면으로 안내
    form_pos: bool = False             # 한 URL 다단계 폼: 위젯이 보이는 단계(legend/입력칸)를 위치 판정에 씀

    @property
    def uses_llm(self) -> bool:
        return bool(self.rewrite or self.rerank or self.global_pick or self.graph_pick)

    def describe(self) -> dict:
        extra = {k: getattr(self, k) for k in ("fields", "dense", "hybrid", "neg_reject") if getattr(self, k)}
        if self.dense:
            extra["dense_min"] = self.dense_min
        if self.rerank_prompt != "rerank-v0":
            extra["rerank_prompt"] = self.rerank_prompt
        extra.update({k: getattr(self, k) for k in ("opt_lines", "opt_docs", "opt_check", "opt_args", "bind", "bind_llm",
                                                     "bind_walk", "form_pos") if getattr(self, k)})
        return {"lex": self.lex.name, "rewrite": self.rewrite, "rerank": self.rerank,
                "rerank_reject": self.rerank_reject, **({"global_pick": self.global_k} if self.global_pick else {}),
                **({"graph_pick": [self.graph_states, self.graph_cap]} if self.graph_pick else {}),
                **({"graph_prompt": self.graph_prompt} if self.graph_prompt != "graph-v0" else {}),
                **({"graph_none_item": True} if self.graph_none_item else {}),
                **({"graph_gate": True} if self.graph_gate else {}),
                **({"graph_hops": self.graph_hops} if self.graph_pick and self.graph_hops != 1 else {}),
                **({"graph_here": True} if self.graph_here else {}),
                **({"graph_anchor": True} if self.graph_anchor else {}),
                **extra, "llm": self.uses_llm}


# 다필드 BM25 칸 가중치. 칸 = 문서 출처(title, action_name) 또는 라벨 view(summary, request, action, en), view 없는 예전 라벨은 label.
# 목표 점수 = sum_칸 w * (그 칸에서 목표 문서 최고 점수). dev 질의(eval/label/queries.jsonl)로만 골랐다(docs/labeler-v1.md §4).
FIELD_WEIGHTS = {
    "mf-sum": {"title": 1.0, "action_name": 1.0, "label": 1.0, "summary": 1.0, "request": 1.0, "action": 1.0, "en": 1.0},
    "mf-req": {"title": 0.5, "action_name": 0.5, "label": 1.0, "summary": 0.7, "request": 1.0, "action": 1.0, "en": 0.5},
    "mf-max": {},   # 칸마다 따로 정규화한 점수의 최댓값(가중치 1, 합 대신 max)
}


@dataclass
class LLMStats:
    calls: int = 0
    ms: float = 0.0
    errors: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cached: int = 0                    # 캐시 hit 수(ms에는 처음 잰 값이 들어 있음)
    gated: bool = False                # (graph_gate) 어휘 관문이 LLM 없이 '없음'으로 끝냄
    opt_args: Optional[dict] = None    # (design-v2 1단계) LLM 답의 args
    opt_check: Optional[dict] = None   # (design-v2 1단계) 닫힌 선택지 대조가 걸렸으면 근거(options.check)


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


def rewrite_messages(query: str, site_hint: str) -> list[dict]:
    return [{"role": "system", "content": _prompt("rewrite-v0")},
            {"role": "user", "content": f"사이트: {site_hint}\n요청: {query}"}]


def parse_rewrite(text: str) -> list[str]:
    from axis.llmclient import parse_json
    d = parse_json(text)
    out = []
    for k in ("ko", "en"):
        xs = d.get(k) if isinstance(d, dict) else None
        for x in xs if isinstance(xs, list) else []:
            if isinstance(x, str) and 1 <= len(x.strip()) <= 80 and x.strip() not in out:
                out.append(x.strip())
    if not out:
        raise ValueError("바꾼 질의 없음")
    return out[:4]


def rerank_messages(query: str, cands: list[dict], prompt: str = "rerank-v0",
                    negs: Optional[list[list[str]]] = None) -> list[dict]:
    """negs(rerank-v1): 후보마다 그 화면의 negative 라벨(이 화면에 없는 것)."""
    lines = []
    for i, c in enumerate(cands):
        no = f"; 이 화면에 없는 것: {', '.join(negs[i][:3])}" if negs and negs[i] else ""
        lines.append(f"{i + 1}. {c['text']} (화면: {c['state_title']}; 맞은 말: {c['matched']}{no})")
    return [{"role": "system", "content": _prompt(prompt)},
            {"role": "user", "content": f"요청: {query}\n후보:\n" + "\n".join(lines)}]


def global_messages(query: str, cands: list[dict]) -> list[dict]:
    lines = [f"{i + 1}. {c['text']} (화면: {c['state_title']})" for i, c in enumerate(cands)]
    return [{"role": "system", "content": _prompt("global-v0")},
            {"role": "user", "content": f"요청: {query}\n목표 목록:\n" + "\n".join(lines)}]


NONE_ITEM = "[없음] 요청을 이루는 목표가 목록에 없음"


def graph_messages(query: str, items: list[dict], prompt: str = "graph-v0", none_item: bool = False) -> list[dict]:
    """items[i] = {text, state_title, tag}. 태그는 지도에서 읽은 사실(화면 / 누르기 / 되돌릴 수 없는 버튼 / 결과 모르는 버튼).
    none_item이면 마지막 줄(len(items)+1번)에 [없음]을 붙인다(graph-v1)."""
    lines = [f"{i + 1}. [{c['tag']}] {c['text']} (화면: {c['state_title']}"
             + (f"; 고를 수 있는 값: {c['opts']}" if c.get("opts") else "") + ")" for i, c in enumerate(items)]
    if none_item:
        lines.append(f"{len(items) + 1}. {NONE_ITEM}")
    return [{"role": "system", "content": _prompt(prompt)},
            {"role": "user", "content": f"요청: {query}\n목표 목록:\n" + "\n".join(lines)}]


def parse_pick_args(text: str, n: int) -> tuple[int, dict]:
    """(design-v2 1단계) {"pick": N, "args": {칸: 값}} -> (N, args). args가 없거나 모양이 틀리면 {}(고르기는 그대로 씀)."""
    from axis.llmclient import parse_json
    pick = parse_rerank(text, n)
    d = parse_json(text)
    a = d.get("args") if isinstance(d, dict) else None
    args = {str(k)[:60]: v.strip()[:80] for k, v in a.items() if isinstance(v, str) and v.strip()} if isinstance(a, dict) else {}
    return pick, args


def parse_rerank(text: str, n: int) -> int:
    """0 = 맞는 후보 없음, 1..n = 고른 후보. 범위 밖이면 ValueError."""
    from axis.llmclient import parse_json
    d = parse_json(text)
    try:
        v = int(d["pick"] if isinstance(d, dict) else d)
    except (OverflowError, TypeError) as e:
        raise ValueError(f"pick 숫자 아님: {e}") from e
    if not 0 <= v <= n:
        raise ValueError(f"pick 범위 밖: {v}")
    return v


def _demo():
    docs = ["주문 취소하기", "주문 목록 보기", "상품 검색하기", "Confirm cancel"]
    for lex in (BASE, LEX["strip+tri"]):
        bm = BM25(docs, lex=lex)
        for q in ["주문 취소하고 싶어", "검색", "cancel"]:
            print(lex.name, q, [(docs[h.doc], round(h.score, 3)) for h in bm.top(q)])
        print(tokenize("주문 취소하고 싶어", lex))


if __name__ == "__main__":
    _demo()
    print(json.dumps(SearchConfig().describe()))
