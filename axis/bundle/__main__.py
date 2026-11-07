"""python -m axis.bundle <명령>   (docs/server-bundle.md)

  serve [--data D] [--host H] [--port P] [--maps A,B] [--admin] [--scheduler] [--demo-sites] [--public-url U]
        공개 서버(+ 관리/스케줄러/데모 사이트). 설정은 환경 변수 AXIS_*(config.py), 플래그가 이김. 기본 LLM 0회
  config                설정 출력(비밀 없음)
  prune [--days N]      보존 기간 지난 sessions/step_events/drift_events 행 지우기(서버가 하루 한 번 자동으로도 함)
  rotate-key [--drop-old]   세션 HMAC 키 돌려 쓰기(새 키 맨 위, 옛 키 하나 검증용으로 남김) → 재시작
  check-release         확장 test 플래그/권한, 비밀 파일, .dockerignore 검사(scripts/check_release.py와 같음)
종료 코드: 0 정상, 1 검사 실패/사용법, 2 시작 실패(설정 오류, 같은 DB 인스턴스가 이미 있음, 스케줄러인데 브라우저 없음).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from axis.build._paths import ROOT


def _env_from_args(a) -> dict:
    env = dict(os.environ)
    for flag, key in (("data", "AXIS_DATA_DIR"), ("host", "AXIS_HOST"), ("port", "AXIS_PORT"), ("maps", "AXIS_MAPS"),
                      ("public_url", "AXIS_PUBLIC_URL")):
        v = getattr(a, flag, None)
        if v is not None:
            env[key] = str(v)
    for flag, key in (("admin", "AXIS_ADMIN"), ("scheduler", "AXIS_SCHEDULER"), ("demo_sites", "AXIS_DEMO_SITES")):
        if getattr(a, flag, False):
            env[key] = "1"
    return env


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m axis.bundle", description="AXIS 서버 + 지도 파이프라인 번들")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    for f in ("--data", "--host", "--maps", "--public-url"):
        s.add_argument(f)
    s.add_argument("--port", type=int)
    s.add_argument("--admin", action="store_true")
    s.add_argument("--scheduler", action="store_true")
    s.add_argument("--demo-sites", action="store_true")
    c = sub.add_parser("config")
    c.add_argument("--data")
    p = sub.add_parser("prune")
    p.add_argument("--data")
    p.add_argument("--days", type=float)
    r = sub.add_parser("rotate-key")
    r.add_argument("--data")
    r.add_argument("--file")
    r.add_argument("--drop-old", action="store_true")
    sub.add_parser("check-release")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    if a.cmd == "check-release":
        from axis.bundle.release import check_all
        errs = check_all(ROOT)
        for e in errs:
            print("FAIL", e)
        print("release check:", "OK" if not errs else f"{len(errs)} problem(s)")
        return 1 if errs else 0

    from axis.bundle.config import from_env
    try:
        cfg = from_env(_env_from_args(a))
    except Exception as e:  # noqa: BLE001
        print(f"설정 오류: {e}", file=sys.stderr)
        return 2
    if a.cmd == "config":
        print(json.dumps(cfg.describe(), ensure_ascii=False, indent=1, default=str))
        return 0
    if a.cmd == "prune":
        from axis.bundle.unit import prune_db
        print(json.dumps(prune_db(cfg.db, a.days if a.days is not None else cfg.retention_days)))
        return 0
    if a.cmd == "rotate-key":
        from axis.bundle.keys import rotate
        path = Path(a.file) if a.file else cfg.session_key_file
        keys = rotate(path, drop_old=a.drop_old)
        print(f"{path}: 키 {len(keys)}개 (첫 줄 = 서명 키). 서버를 다시 띄워야 적용")
        return 0
    from axis.bundle.unit import StartError, Unit
    try:
        unit = Unit(cfg, _env_from_args(a)).prepare()
    except (StartError, ValueError, OSError) as e:    # OSError: 토큰/키 파일 권한(리눅스 compose secret 소유자) 등
        print(f"시작 안 함: {e}", file=sys.stderr)
        return 2
    try:
        unit.serve()
    except SystemExit as e:                          # SIGTERM/SIGINT로 정상 종료
        return int(e.code or 0)
    except OSError as e:                             # 포트 사용 중 등
        print(f"시작 실패: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
