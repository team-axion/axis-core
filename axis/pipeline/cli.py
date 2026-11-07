"""python -m axis.pipeline <명령> ...   (docs/pipeline.md)

  run --url URL --site SITE [--label heuristic,manual|llm|none] [--label-spec P] [--out maps] [--no-replay] [빌더 옵션...]
  status [--site S]                 list --site S
  diff A B --site S [--json]        publish VERSION --site S [--force] [--reason R]
  rollback --site S [--to V]        drift-report --site S [--db axis.db] [--json]
  cron-line --site S [--launchd]    init-config --site S [--url U]
읽기만 하는 명령: status, list, diff, drift-report, cron-line. 바꾸는 명령: run, publish, rollback, init-config.
종료 코드: 0 = 성공/게시/no-op, 3 = 후보로 남음(게이트 실패) 또는 publish 거부, 2 = 실패, 1 = 사용법 오류,
4 = 같은 사이트 run이 다른 프로세스에서 도는 중(run만, 아무것도 안 바꿈).
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path
from typing import Optional

from axis.build._paths import ROOT, models as M
from axis.pipeline import config as C
from axis.pipeline import gate as GATE
from axis.pipeline import registry as R
from axis.pipeline.diff import diff_versions, to_markdown


def _site(a) -> Path:
    return R.site_dir(Path(a.out), a.site)


EXIT_LOCKED = 4     # 같은 사이트 run이 이미 돌고 있음(다른 프로세스). 아무것도 안 하고 끝냄


def cmd_run(a, extra: list[str]) -> int:
    from axis.pipeline.lock import Locked, run_lock
    from axis.pipeline.run import EXIT, label_spec_for, run
    cfg = C.load_config(Path(a.out), a.site)
    url = a.url or cfg["url"]
    if not url:
        print("--url이 없고 pipeline.json에도 url이 없음", file=sys.stderr)
        return 1
    labels = [x for x in (a.label or ",".join(cfg["labels"])).split(",") if x]
    if a.label is None and "none" not in labels and "manual" not in labels and label_spec_for(a.site, cfg, a.label_spec):
        labels.append("manual")          # 수동 스펙이 있으면 휴리스틱에 더해 붙임 (데모 지도와 같은 구성)
    # 사이트별 프로세스 사이 잠금(cron, 번들 스케줄러, 손 명령이 겹치지 않게, axis/pipeline/lock.py). 죽은 프로세스의 잠금은 커널이 풀어 줌
    try:
        lk = run_lock(_site(a)).acquire()
    except Locked as e:
        print(f"[skip] {e}", file=sys.stderr)
        return EXIT_LOCKED
    import signal
    if threading.current_thread() is threading.main_thread():
        # SIGTERM(번들 종료, 시간 상한 전 정리)에도 아래 finally가 돌아 잠금 파일 내용을 비우게(리뷰 M2). SIGKILL은 커널이 flock만 풂
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if lk.stale:
            print(f"[lock] 앞 run이 잠금을 놓지 않고 끝남(죽은 프로세스): {lk.stale} → 이어서 잡음", file=sys.stderr)
        rep = run(url, a.site, Path(a.out), cfg, list(cfg["builder_args"]) + extra, labels, a.label_spec,
                  replay=False if a.no_replay else None, headless=not a.headed)
    finally:
        lk.release()
    print(f"\n[{rep['outcome']}] {rep.get('why', '')}")
    for c in rep.get("checks", []):
        print(f"  {'PASS' if c['ok'] else 'FAIL'} {c['name']}: {c['detail']}")
    print(f"version={rep.get('version_id')} ACTIVE {rep['active_before']} -> {rep['active_after']}")
    print(f"report: {rep['report']}")
    return EXIT[rep["outcome"]]


def cmd_status(a) -> int:
    root = Path(a.out)
    sites = [a.site] if a.site else sorted(d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))
    for s in sites:
        sdir = R.site_dir(root, s)
        st = R.statuses(sdir)
        if not st:
            continue
        runs = R.runs(sdir)
        act = R.read_active(sdir)
        cands = [v for v, x in st.items() if x == "candidate"]
        print(f"{s}: ACTIVE={act} versions={len(st)} candidates={len(cands)} history={len(R.history(sdir))} "
              f"rollback_to={(R.stack(sdir)[-2:-1] or [None])[0]}")
        if runs:
            r = runs[-1]
            print(f"  last run {r['run_id']}: {r['outcome']} ({r.get('why')})")
    return 0


def cmd_list(a) -> int:
    sdir = _site(a)
    st, gates = R.statuses(sdir), R.last_gate(sdir)
    print(f"{'version_id':40} {'status':9} {'created_at':20} {'states':>6} {'actions':>7} {'build':7} gate")
    for vdir in R.versions(sdir):
        m = R.manifest(vdir)
        g = gates.get(vdir.name)
        gs = "-" if not g else (g["outcome"] if g.get("failed_checks") is None
                                else "pass" if not g["failed_checks"] else "FAIL " + ",".join(g["failed_checks"]))
        print(f"{vdir.name:40} {st[vdir.name]:9} {m.created_at:%Y-%m-%d %H:%M:%S} {m.counts.states:>6} "
              f"{m.counts.actions:>7} {m.build_status:7} {gs}")
    return 0


def cmd_diff(a) -> int:
    sdir = _site(a)
    d = diff_versions(M.load_version(sdir / a.a), M.load_version(sdir / a.b))
    print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else to_markdown(d))
    return 0


def publish_checked(sdir: Path, cfg: dict, version: str, force: bool = False, reason: Optional[str] = None) -> dict:
    """run 밖에서 올리기(CLI publish와 번들 /admin/publish가 같이 씀). 게이트의 정적 검사를 지금 ACTIVE 기준으로 다시 하고,
    replay는 버전 validation/의 마지막 path_replay 결과를 쓴다(없으면 replay 검사 실패). force는 게이트를 넘기지만 검증기 오류는 못 넘김.
    -> {rc: 0|3, already, checks, failed, row}"""
    gv = M.load_version(sdir / version)
    act = R.read_active(sdir)
    if act == version:
        return {"rc": 0, "already": True, "checks": [], "failed": [], "row": None}
    d = diff_versions(M.load_version(sdir / act), gv) if act else None
    last = R.last_gate(sdir).get(version) or {}
    label_errors = (["run에서 라벨 단계 실패 (보고서 " + str(last.get("report")) + ")"]
                    if "labels" in (last.get("failed_checks") or []) else [])
    checks = GATE.static_checks(gv, M.validate(gv), d, cfg["gate"], label_errors)
    checks.append(GATE.replay_check(GATE.stored_replay(gv), cfg["gate"]["replay"]))
    failed = [c for c in checks if not c["ok"]]
    if failed and not force:
        return {"rc": 3, "already": False, "checks": checks, "failed": failed, "row": None}
    row = R.publish(sdir, version, reason=reason or ("forced: " + ",".join(c["name"] for c in failed) if failed
                                                     else "manual publish"), forced=bool(failed))
    return {"rc": 0, "already": False, "checks": checks, "failed": failed, "row": row}


def cmd_publish(a) -> int:
    res = publish_checked(_site(a), C.load_config(Path(a.out), a.site), a.version, a.force, a.reason)
    if res["already"]:
        print(f"{a.version}는 이미 ACTIVE")
        return 0
    for c in res["checks"]:
        print(f"  {'PASS' if c['ok'] else 'FAIL'} {c['name']}: {c['detail']}")
    if res["rc"] == 3:
        print(f"게이트 실패({', '.join(c['name'] for c in res['failed'])}) → 안 올림. 이유를 확인했으면 --force")
        return 3
    row = res["row"]
    print(f"ACTIVE {row['prev']} -> {row['version_id']}" + (" (forced)" if res["failed"] else ""))
    return 0


def cmd_rollback(a) -> int:
    row = R.rollback(_site(a), a.to, a.reason or "rollback")
    print(f"ACTIVE {row['prev']} -> {row['version_id']} (rollback)")
    return 0


def cmd_drift(a) -> int:
    from axis.pipeline import drift_report as D
    sdir = _site(a)
    cfg = C.load_config(Path(a.out), a.site)
    act = R.read_active(sdir)
    gv = M.load_version(sdir / act) if act else None
    r = D.report(a.site, act, cfg["drift"], Path(a.db) if a.db else None, gv)
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else D.to_markdown(r))
    return 0


def cmd_cron(a) -> int:
    from axis.pipeline import schedule as S
    cfg = C.load_config(Path(a.out), a.site)
    print(S.launchd_plist(cfg, Path(a.out)) if a.launchd else S.cron_line(cfg, Path(a.out)))
    return 0


def cmd_init(a) -> int:
    print(C.init_config(Path(a.out), a.site, a.url))
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m axis.pipeline", description="AXIS 지도 파이프라인 (docs/pipeline.md)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, help_, site_required=True):
        p = sub.add_parser(name, help=help_, allow_abbrev=False)
        p.add_argument("--site", required=site_required)
        p.add_argument("--out", default=str(ROOT / "maps"), help="maps 루트")
        return p
    p = add("run", "build -> validate -> label -> diff -> gate -> publish|candidate (모르는 옵션은 빌더로)")
    p.add_argument("--url")
    p.add_argument("--label", help="쉼표로: heuristic,manual,llm,none (기본: pipeline.json labels + 스펙 있으면 manual)")
    p.add_argument("--label-spec")
    p.add_argument("--no-replay", action="store_true", help="replay 게이트 끄기 (보고서에 꺼짐으로 남음)")
    p.add_argument("--headed", action="store_true", help="replay 브라우저 보이기")
    add("status", "사이트별 ACTIVE/후보/마지막 run", site_required=False)
    add("list", "버전 목록과 상태(candidate/active/retired)")
    p = add("diff", "두 버전 diff (markdown, --json)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true")
    p = add("publish", "버전을 ACTIVE로 (게이트 다시 확인, --force)")
    p.add_argument("version")
    p.add_argument("--force", action="store_true")
    p.add_argument("--reason")
    p = add("rollback", "직전 활성 버전으로 (--to V)")
    p.add_argument("--to")
    p.add_argument("--reason")
    p = add("drift-report", "drift 핫스팟 + 재빌드 권고")
    p.add_argument("--db")
    p.add_argument("--json", action="store_true")
    p = add("cron-line", "정기 재생성 crontab 한 줄 (--launchd: plist)")
    p.add_argument("--launchd", action="store_true")
    p = add("init-config", "maps/<site>/pipeline.json을 기본값으로 만들기 (있으면 그대로)")
    p.add_argument("--url")
    return ap


def main(argv: list[str] | None = None) -> int:
    args, extra = parser().parse_known_args(argv)
    if extra and args.cmd != "run":
        print(f"모르는 인자: {extra}", file=sys.stderr)
        return 1
    try:
        if args.cmd == "run":
            return cmd_run(args, extra)
        return {"status": cmd_status, "list": cmd_list, "diff": cmd_diff, "publish": cmd_publish,
                "rollback": cmd_rollback, "drift-report": cmd_drift, "cron-line": cmd_cron,
                "init-config": cmd_init}[args.cmd](args)
    except Exception as e:  # noqa: BLE001 - 사용법 오류(1)와 구별해 실패는 2
        print(f"오류: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
