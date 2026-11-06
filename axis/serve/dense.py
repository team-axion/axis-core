"""(labeler-v1, 선택) 다국어 문장 임베딩. fastembed(ONNX, CPU)로 Mac CPU에서 돈다. 서버 기본 경로는 안 씀(SearchConfig.dense=None).

모델은 처음 쓸 때 .cache/fastembed/에 받는다(git 무시). 같은 문장은 프로세스 안에서 한 번만 인코딩한다.
e5 계열은 'query: '/'passage: ' 접두어를 붙인다(모델 카드 규칙).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parents[2] / ".cache" / "fastembed"
MODELS = {"minilm": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
          "e5-large": "intfloat/multilingual-e5-large"}
_models: dict = {}
_memo: dict[tuple, np.ndarray] = {}
_lock = threading.Lock()


def _model(name: str):
    from fastembed import TextEmbedding
    with _lock:
        if name not in _models:
            _models[name] = TextEmbedding(MODELS.get(name, name), cache_dir=str(CACHE),
                                          threads=int(os.environ.get("AXIS_DENSE_THREADS", "2")))   # 평가 작업자 여럿이 CPU를 나눠 씀
        return _models[name]


def encode(name: str, texts: list[str], query: bool = False) -> np.ndarray:
    """-> [len(texts), dim] float32, 행마다 L2 정규화."""
    pre = ("query: " if query else "passage: ") if "e5" in MODELS.get(name, name) else ""
    todo = [t for t in dict.fromkeys(texts) if (name, pre, t) not in _memo]
    if todo:
        X = np.array(list(_model(name).embed([pre + t for t in todo])), dtype=np.float32)
        X /= np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-9)
        for t, v in zip(todo, X):
            _memo[(name, pre, t)] = v
    return np.stack([_memo[(name, pre, t)] for t in texts]) if texts else np.zeros((0, 1), np.float32)
