"""BM25 검색 (numpy, 외부 API 없음). 한국어는 공백 토큰 + 글자 bigram으로 쪼갠다.

"주문 취소하고 싶어" -> 공백 토큰 [주문, 취소하고] + bigram [주문, 취소, 소하] (불용어 bigram "하고", "싶어" 등은 뺌).
조사/어미가 붙어도 bigram이 겹쳐서 "주문 취소하기" 라벨과 맞는다.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import numpy as np

_tok = re.compile(r"[0-9a-z]+|[가-힣]+")
_hangul = re.compile(r"[가-힣]")
# 요청문에 흔한 말(검색 신호가 아님). bigram/토큰 둘 다에서 뺀다
STOP = {"싶어", "싶다", "싶은", "싶습", "하고", "고싶", "해줘", "해요", "어요", "주세", "세요", "하기", "어떻", "떻게",
        "방법", "알려", "려줘", "하는", "는데", "있어", "있나", "나요", "할래", "래요", "좀", "알아", "아보", "보고",
        "보기", "보려", "려고", "는지", "싶네", "할게", "해야", "되나", "되요", "돼요", "궁금", "금해", "the", "a", "an", "to",
        "of", "and", "or", "for", "your", "my", "i", "want", "how", "do", "is", "in", "on", "with", "page"}


def tokenize(text: str) -> list[str]:
    s = unicodedata.normalize("NFKC", text or "").lower()
    out = []
    for w in _tok.findall(s):
        if _hangul.match(w):
            if w not in STOP and len(w) >= 2:
                out.append("w:" + w)
            if len(w) == 1:
                out.append("w:" + w)
            out += ["b:" + w[i:i + 2] for i in range(len(w) - 1) if w[i:i + 2] not in STOP]
        elif w not in STOP:
            out.append("w:" + w)
    return out


@dataclass
class Hit:
    doc: int
    score: float


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        toks = [tokenize(d) for d in docs]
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

    def scores(self, query: str) -> np.ndarray:
        q = [self.vocab[w] for w in tokenize(query) if w in self.vocab]
        if not q or not len(self.tf):
            return np.zeros(len(self.tf), dtype=np.float32)
        cols = np.array(sorted(set(q)))
        tf = self.tf[:, cols]
        part = self.idf[cols] * tf * (self.k1 + 1) / (tf + self.norm[:, None])
        return part.sum(axis=1)

    def top(self, query: str, k: int = 20) -> list[Hit]:
        s = self.scores(query)
        idx = np.argsort(-s, kind="stable")[:k]
        return [Hit(int(i), float(s[i])) for i in idx if s[i] > 0]


def _demo():
    docs = ["주문 취소하기", "주문 목록 보기", "상품 검색하기", "Confirm cancel"]
    bm = BM25(docs)
    for q in ["주문 취소하고 싶어", "검색", "cancel"]:
        print(q, [(docs[h.doc], round(h.score, 3)) for h in bm.top(q)])
    print(tokenize("주문 취소하고 싶어"))


if __name__ == "__main__":
    _demo()
