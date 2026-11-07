"""python -m axis.serve [--maps maps [eval/maps/hanbit-living ...]] [--host 127.0.0.1] [--port 8765] [--db axis.db]
                       [--cors REGEX] [--rate 50 --burst 200] [--max-body 262144]
                       [--lex base] [--label-sets a,b] [--llm-rewrite max|concat] [--llm-rerank [--llm-rerank-reject]]
                       [--legacy-api] [--allowed-hosts a,b] [--cors-origins https://x,https://y] [--proxy-hops N --trusted-proxies CIDR,..]
                       [--no-store-text] [--reload-s 2]
배포 묶음(관리 API, 스케줄러, 키 파일, 데모 사이트)은 python -m axis.bundle serve (docs/server-bundle.md)."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from axis.build._paths import ROOT
from axis.serve.app import ORIGINS, create_app
from axis.serve.search import LEX, SearchConfig


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m axis.serve", description="AXIS 데모 서버 v0 (기본 LLM 0회)")
    ap.add_argument("--maps", nargs="+", default=[str(ROOT / "maps")],
                    help="지도 루트(들). 사이트 폴더(ACTIVE 있음)를 바로 줘도 됨. 예: --maps maps eval/maps/hanbit-living")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=str(ROOT / "axis.db"))
    ap.add_argument("--cors", default=ORIGINS, help="허용할 Origin 정규식 (기본: 127.0.0.1/localhost 아무 포트 + 확장)")
    ap.add_argument("--rate", type=float, default=50.0, help="IP별 초당 요청 수(토큰 버킷 채우는 속도)")
    ap.add_argument("--burst", type=int, default=200, help="IP별 버킷 크기")
    ap.add_argument("--max-body", type=int, default=256 * 1024, help="요청 본문 최대 바이트")
    ap.add_argument("--lex", default="base", choices=sorted(LEX), help="어휘 검색 설정(docs/labeler.md 측정)")
    ap.add_argument("--label-sets", help="쉼표로 쓸 라벨 세트만 고름(기본: 지도에 있는 것 전부)")
    ap.add_argument("--llm-rewrite", choices=["max", "concat"], help="LLM 질의 바꿔 쓰기(요청마다 LLM 1회)")
    ap.add_argument("--llm-rerank", action="store_true", help="LLM이 상위 5개 후보 다시 고르기(요청마다 LLM 1회)")
    ap.add_argument("--llm-rerank-reject", action="store_true", help="LLM이 '맞는 후보 없음'이면 후보를 비움")
    ap.add_argument("--llm-url", help="기본 http://localhost:18001/v1 (AXIS_LLM_URL)")
    ap.add_argument("--llm-model", help="기본 qwen35-9b (AXIS_LLM_MODEL)")
    ap.add_argument("--llm-timeout", type=float, default=8.0)
    ap.add_argument("--legacy-api", action="store_true",
                    help="옛 상태 없는 API(/plan, /where, /replan, /event)를 켬. 인증 없음, 확인 단계 locator 포함(기본 끔)")
    ap.add_argument("--allowed-hosts", help="Host 헤더 허용 목록(쉼표). 기본: 검사 안 함")
    ap.add_argument("--cors-origins", help="정확한 출처 목록(쉼표). --cors 정규식과 함께 쓰임")
    ap.add_argument("--proxy-hops", type=int, default=0, help="믿는 리버스 프록시 수(X-Forwarded-For 오른쪽 N번째). 기본 0 = 무시")
    ap.add_argument("--trusted-proxies", default="127.0.0.1/32,::1/128", help="프록시 주소 CIDR(쉼표)")
    ap.add_argument("--no-store-text", action="store_true", help="요청문/요소 이름/자유 note를 DB에 안 남김")
    ap.add_argument("--reload-s", type=float, default=2.0, help="ACTIVE 확인 주기(0 = 끔)")
    a = ap.parse_args(argv)
    split = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()]  # noqa: E731
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = SearchConfig(lex=LEX[a.lex], rewrite=a.llm_rewrite, rerank=a.llm_rerank or a.llm_rerank_reject,
                       rerank_reject=a.llm_rerank_reject, llm_url=a.llm_url, llm_model=a.llm_model,
                       llm_timeout=a.llm_timeout)
    sets = [x.strip() for x in a.label_sets.split(",") if x.strip()] if a.label_sets else None
    uvicorn.run(create_app([Path(m) for m in a.maps], Path(a.db), cors=a.cors, rate=a.rate, burst=a.burst,
                           max_body=a.max_body, search=cfg, label_sets=sets,
                           legacy_api=a.legacy_api, allowed_hosts=split(a.allowed_hosts) or None,
                           cors_origins=split(a.cors_origins), proxy_hops=a.proxy_hops,
                           trusted_proxies=tuple(split(a.trusted_proxies)), store_text=not a.no_store_text,
                           reload_s=a.reload_s), host=a.host, port=a.port,
                log_level="warning",
                proxy_headers=False)   # X-Forwarded-For로 client IP를 바꾸면 IP별 속도 제한이 무력해짐


if __name__ == "__main__":
    main()
