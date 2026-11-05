"""python -m axis.serve [--maps maps] [--host 127.0.0.1] [--port 8765] [--db axis.db]
                       [--cors REGEX] [--rate 50 --burst 200] [--max-body 262144]"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from axis.build._paths import ROOT
from axis.serve.app import ORIGINS, create_app


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m axis.serve", description="AXIS 데모 서버 v0 (LLM 0회)")
    ap.add_argument("--maps", default=str(ROOT / "maps"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=str(ROOT / "axis.db"))
    ap.add_argument("--cors", default=ORIGINS, help="허용할 Origin 정규식 (기본: 127.0.0.1/localhost 아무 포트 + 확장)")
    ap.add_argument("--rate", type=float, default=50.0, help="IP별 초당 요청 수(토큰 버킷 채우는 속도)")
    ap.add_argument("--burst", type=int, default=200, help="IP별 버킷 크기")
    ap.add_argument("--max-body", type=int, default=256 * 1024, help="요청 본문 최대 바이트")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    uvicorn.run(create_app(Path(a.maps), Path(a.db), cors=a.cors, rate=a.rate, burst=a.burst,
                           max_body=a.max_body), host=a.host, port=a.port, log_level="warning",
                proxy_headers=False)   # X-Forwarded-For로 client IP를 바꾸면 IP별 속도 제한이 무력해짐


if __name__ == "__main__":
    main()
