"""python -m axis.serve [--maps maps] [--host 127.0.0.1] [--port 8765] [--db axis.db]
                      [--lex base] [--label-sets a,b] [--llm-rewrite max|concat] [--llm-rerank [--llm-rerank-reject]]"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from axis.build._paths import ROOT
from axis.serve.app import create_app
from axis.serve.search import LEX, SearchConfig


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m axis.serve", description="AXIS 데모 서버 v0 (기본 LLM 0회)")
    ap.add_argument("--maps", default=str(ROOT / "maps"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=str(ROOT / "axis.db"))
    ap.add_argument("--lex", default="base", choices=sorted(LEX), help="어휘 검색 설정(docs/labeler.md 측정)")
    ap.add_argument("--label-sets", help="쉼표로 쓸 라벨 세트만 고름(기본: 지도에 있는 것 전부)")
    ap.add_argument("--llm-rewrite", choices=["max", "concat"], help="LLM 질의 바꿔 쓰기(요청마다 LLM 1회)")
    ap.add_argument("--llm-rerank", action="store_true", help="LLM이 상위 5개 후보 다시 고르기(요청마다 LLM 1회)")
    ap.add_argument("--llm-rerank-reject", action="store_true", help="LLM이 '맞는 후보 없음'이면 후보를 비움")
    ap.add_argument("--llm-url", help="기본 http://localhost:18001/v1 (AXIS_LLM_URL)")
    ap.add_argument("--llm-model", help="기본 qwen35-9b (AXIS_LLM_MODEL)")
    ap.add_argument("--llm-timeout", type=float, default=8.0)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = SearchConfig(lex=LEX[a.lex], rewrite=a.llm_rewrite, rerank=a.llm_rerank or a.llm_rerank_reject,
                       rerank_reject=a.llm_rerank_reject, llm_url=a.llm_url, llm_model=a.llm_model,
                       llm_timeout=a.llm_timeout)
    sets = [x.strip() for x in a.label_sets.split(",") if x.strip()] if a.label_sets else None
    uvicorn.run(create_app(Path(a.maps), Path(a.db), cfg, sets), host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
