"""axis.build CLI를 그대로 부르되, 상태 합치기 규칙(URL 템플릿의 형제 하한 min_vary)만 바꿔 볼 수 있게 한 감싸개.
axis/build 코드는 안 고친다(실험용 monkeypatch). manifest.builder.config에는 안 남으므로 지도 버전 이름/결과 표에 적는다.

    python -m eval.graphacc_build --min-vary 2 -- --url http://127.0.0.1:8000/ --site x --out /tmp/maps ...
"""
from __future__ import annotations

import argparse
import functools
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 빌더 코드: AXIS_CODE_ROOT(다른 체크아웃, 예: feat/builder-v02 worktree)가 있으면 그쪽 axis/를 먼저 import
CODE_ROOT = Path(os.environ.get("AXIS_CODE_ROOT") or ROOT)
sys.path.insert(0, str(CODE_ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--min-vary", type=int, default=3, help="같은 자리 형제 값이 이만큼 있어야 *로 일반화(기본 3, 빌더 그대로)")
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    from axis.build import cli, templates
    print(f"builder code: {Path(cli.__file__).resolve().parents[2]}", flush=True)
    from axis.crawl.urls import url_templates
    templates.url_templates = functools.partial(url_templates, min_vary=a.min_vary)
    rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
    return cli.main(rest)


if __name__ == "__main__":
    sys.exit(main())
