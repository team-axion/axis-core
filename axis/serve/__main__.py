"""python -m axis.serve [--maps maps] [--host 127.0.0.1] [--port 8765] [--db axis.db]"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from axis.build._paths import ROOT
from axis.serve.app import create_app


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m axis.serve", description="AXIS 데모 서버 v0 (LLM 0회)")
    ap.add_argument("--maps", default=str(ROOT / "maps"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=str(ROOT / "axis.db"))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    uvicorn.run(create_app(Path(a.maps), Path(a.db)), host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
