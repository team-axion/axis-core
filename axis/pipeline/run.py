"""run: build -> validate -> diff(ACTIVE) -> label -> gate -> publish 또는 candidate.

1. build: `python -m axis.build --url U --site S --out <maps>/.staging/<run_id> [builder_args...]`(하위 프로세스).
   빌더 내부를 import하지 않아서 빌더가 바뀌어도(feat/builder-v01) CLI 인자와 출력 모양만 같으면 된다.
   `--activate`, `--out/--site/--url`(줄임말 포함)은 거부하고, 고정 인자는 넘김 인자 뒤에 둔다(argparse는 뒤가 이김).
2. validate: models.validate. 오류가 있으면 실패(버전은 staging에 남겨 두고 경로를 보고, ACTIVE 안 건드림).
3. diff: ACTIVE와 구조 비교. 같으면(no-op) staging을 지우고 끝(같은 지도를 또 쌓지 않음).
4. 버전 디렉터리를 maps/<site>/<version_id>로 옮김(os.replace, 파일 내용 그대로 → content_hash 유지).
5. label: 수동 스펙 / 휴리스틱 / llm(axis.label.llm이 있을 때만). labels/는 추가만.
6. gate: gate.py. 통과 → ACTIVE 갱신 + activations.jsonl. 실패 → candidate로 남기고 이유를 보고.
   게시 직전에 ACTIVE를 다시 읽어 run 시작 때와 다르면(그사이 rollback/publish) 게시하지 않고 candidate로 남긴다.
7. 보고서: maps/<site>/pipeline/reports/<run_id>.md + .json, runs.jsonl 한 줄.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from axis.build._paths import ROOT, models as M
from axis.pipeline import gate as GATE
from axis.pipeline import registry as R
from axis.pipeline.diff import diff_versions, to_markdown

EXIT = {"published": 0, "noop": 0, "candidate": 3, "failed": 2}


def run_id_now() -> str:
    return f"run-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{int(time.time() * 1000) % 1000:03d}"


RESERVED = ("--activate", "--out", "--site", "--url")


def check_builder_args(args: list[str]) -> None:
    """빌더 argparse는 줄임말을 받으므로(--activ = --activate, --ou = --out) 접두어까지 막는다."""
    for a in args:
        opt = a.split("=", 1)[0]
        if opt.startswith("--") and len(opt) > 2 and any(r.startswith(opt) for r in RESERVED):
            raise ValueError(f"빌더 인자 {a!r}는 파이프라인에서 못 씀 ({'/'.join(RESERVED)}는 파이프라인이 정함)")


def build(url: str, site: str, staging: Path, builder_args: list[str], log=print) -> Path:
    check_builder_args(builder_args)
    cmd = [sys.executable, "-m", "axis.build", *builder_args, "--url", url, "--site", site, "--out", str(staging)]
    log("[build] " + " ".join(cmd[1:]))
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-8:])
    log(tail)
    vdirs = sorted((staging / site).glob("*/manifest.json")) if (staging / site).exists() else []
    if not vdirs:
        raise RuntimeError(f"빌더가 버전을 안 씀 (exit {p.returncode}):\n{tail}")
    return vdirs[-1].parent


def label_spec_for(site: str, cfg: dict, override: Optional[str]) -> Optional[Path]:
    for p in (override, cfg.get("label_spec"), ROOT / "axis" / "label" / "specs" / f"{site}.json"):
        if p and Path(p).exists():
            return Path(p)
    if override or cfg.get("label_spec"):
        raise FileNotFoundError(f"수동 라벨 스펙 없음: {override or cfg.get('label_spec')}")
    return None


def check_label_modes(modes: list[str]) -> None:
    """빌드 전에 확인: 모르는 방식, llm 모듈 없음은 설정 오류라 run을 시작하지 않는다."""
    bad = [m for m in modes if m not in ("manual", "heuristic", "llm", "none")]
    if bad:
        raise ValueError(f"모르는 라벨 방식 {bad} (manual|heuristic|llm|none)")
    if "llm" in modes and importlib.util.find_spec("axis.label.llm") is None:
        raise ModuleNotFoundError("--label llm: axis.label.llm 모듈이 없음 (feat/llm-labeler 병합 전). "
                                  "heuristic/manual을 쓰거나 LLM 라벨러를 먼저 병합할 것")


def label(vdir: Path, modes: list[str], spec: Optional[Path], log=print) -> list[str]:
    """라벨 세트를 붙인다. 실패 메시지 목록을 돌려준다(게이트 'labels' 검사)."""
    errors = []
    for m in modes:
        try:
            if m == "none":
                continue
            if m == "heuristic":
                from axis.label import heuristic
                heuristic.main([str(vdir)])
            elif m == "manual":
                if spec is None:
                    raise FileNotFoundError("manual 라벨: 스펙 없음 (--label-spec 또는 axis/label/specs/<site>.json)")
                from axis.label import manual
                manual.main([str(vdir), str(spec)])
            elif m == "llm":
                from axis.label import llm   # 계약: main([version_dir]) -> 0, labels/에 새 세트 추가
                rc = llm.main([str(vdir)])
                if rc not in (0, None):
                    raise RuntimeError(f"axis.label.llm exit {rc}")
        except Exception as e:  # noqa: BLE001 - 지도와 안 맞는 스펙 등은 게이트가 막게 기록
            errors.append(f"{m}: {type(e).__name__}: {e}")
            log(f"[label] {m} 실패: {e}")
    return errors


def report_paths(sdir: Path, run_id: str) -> tuple[Path, Path]:
    d = sdir / "pipeline" / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{run_id}.md", d / f"{run_id}.json"


def write_report(sdir: Path, run_id: str, rep: dict, d: Optional[dict]) -> Path:
    md, js = report_paths(sdir, run_id)
    L = [f"# pipeline {run_id} ({rep['site']})", "",
         f"- 결과: **{rep['outcome']}**" + (f" — {rep['why']}" if rep.get("why") else ""),
         f"- 새 버전: `{rep.get('version_id')}`, 비교 기준 ACTIVE: `{rep.get('active_before')}`",
         f"- 빌드: {rep.get('build', {})}", f"- 라벨: {rep.get('labels')} 오류 {rep.get('label_errors') or '없음'}", ""]
    if rep.get("checks"):
        L += ["## 게이트", "", "| 검사 | 통과 | 내용 |", "|---|---|---|"]
        L += [f"| {c['name']} | {'O' if c['ok'] else 'X'} | {c['detail'].replace('|', '/')} |" for c in rep["checks"]]
        L.append("")
    ef = (rep.get("extra_files") or {}).get("completeness")
    if rep.get("completeness") and ef:
        c = rep["completeness"]
        L += ["## 지도 완전성 카드 (추가 파일, 게이트 아님)", "",
              f"- 파일: `{ef['path']}` (sha256 {ef['sha256']}, content_hash 밖)",
              f"- 제안 문턱(docs/map-completeness.md §5, 강제 안 함): {'통과' if c['would_pass_proposal'] else '미달 ' + ', '.join(c['failed_proposal_checks'])}",
              f"- 도착 모름(사이트 안) {c['unknown_rate_excl_offsite']}, 예산 frontier {c['budget_frontier_share']}, "
              f"단어 '*' 상태 {c['suspect_template_share']}, entry 도달 {c['reachable_share']}, cap {c['cap_hits'] or '-'}", ""]
    if d is not None:
        L.append(to_markdown(d, title="ACTIVE 대비 diff"))
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    js.write_text(json.dumps({**rep, "diff": d}, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    return md


def run(url: str, site: str, maps_root: Path, cfg: dict, builder_args: list[str], labels: list[str],
        label_spec: Optional[str] = None, replay: Optional[bool] = None, headless: bool = True, log=print) -> dict:
    check_label_modes(labels)
    check_builder_args(builder_args)
    spec = label_spec_for(site, cfg, label_spec) if "manual" in labels else None
    if "manual" in labels and spec is None:
        raise FileNotFoundError(f"--label manual: 스펙 없음 (--label-spec, pipeline.json label_spec, axis/label/specs/{site}.json)")
    maps_root = Path(maps_root)
    sdir = R.site_dir(maps_root, site)
    sdir.mkdir(parents=True, exist_ok=True)
    run_id = run_id_now()
    staging = maps_root / ".staging" / run_id
    active = R.read_active(sdir)
    rep: dict = {"run_id": run_id, "site": site, "url": url, "active_before": active, "labels": labels,
                 "started_at": M.utcnow().isoformat()}
    d = None
    t0 = time.monotonic()
    try:
        vbuilt = build(url, site, staging, builder_args, log)
        vid = vbuilt.name
        rep["version_id"] = vid
        gv = M.load_version(vbuilt)
        vrep = M.validate(gv)
        rep["build"] = {"build_status": gv.manifest.build_status, "states": len(gv.state_list),
                        "actions": len(gv.action_list), "wall_s": gv.manifest.build_cost.wall_s,
                        "validator_errors": len(vrep.errors), "validator_warnings": len(vrep.warnings)}
        if not vrep.ok:
            rep.update(outcome="failed", why=f"검증 오류 {len(vrep.errors)}개: {vrep.errors[:2]} (버전은 {vbuilt}에 남김)")
            return _finish(sdir, rep, d, t0)
        if active:
            d = diff_versions(M.load_version(sdir / active), gv)
            if d["equal"]:
                shutil.rmtree(staging)
                _rmdir_quiet(staging.parent)
                rep.update(outcome="noop", why=f"ACTIVE({active})와 구조가 같음 → 새 버전 안 만듦", version_id=None,
                           discarded=vid)
                return _finish(sdir, rep, d, t0)
        vdir = sdir / vid
        if vdir.exists():
            raise FileExistsError(f"{vdir} 이미 있음 (버전은 불변)")
        vbuilt.replace(vdir)
        shutil.rmtree(staging, ignore_errors=True)
        _rmdir_quiet(staging.parent)
        cpath = write_completeness(vdir, log)
        if cpath is not None:       # 추가 파일 기록: 실행 기록(pipeline/reports/<run_id>.json·.md, runs.jsonl)에 경로·해시·요약
            rep.update(completeness_record(vdir, cpath, log))
        rep["label_errors"] = label(vdir, labels, spec, log)
        gv = M.load_version(vdir)
        if d is not None:
            d = diff_versions(M.load_version(sdir / active), gv)   # 라벨 붙은 뒤 다시(구조는 같음, 확인용)
        gcfg = cfg["gate"]
        checks = GATE.static_checks(gv, M.validate(gv), d, gcfg, rep["label_errors"])
        rcfg = dict(gcfg["replay"])
        if replay is not None:
            rcfg["enabled"] = replay
        res = None
        if rcfg["enabled"] and replay is not False:
            log(f"[gate] replay 상위 {rcfg['top_n']}개 경로 ({url})")
            res = GATE.replay_routes(vdir, url, rcfg["top_n"], delay_ms=rcfg["delay_ms"], headless=headless, log=log)
        checks.append(GATE.replay_check(res, rcfg, skipped=replay is False))
        rep["checks"], rep["replay"] = checks, res
        failed = [c for c in checks if not c["ok"]]
        if failed:
            rep.update(outcome="candidate", why="게이트 실패: " + ", ".join(c["name"] for c in failed))
        elif R.read_active(sdir) != active:
            rep.update(outcome="candidate", why=f"run 중에 ACTIVE가 {active} → {R.read_active(sdir)}로 바뀜 "
                                                f"(diff/게이트 기준이 낡음). 확인 후 publish")
        else:
            try:
                R.publish(sdir, vid, reason=f"pipeline {run_id}: gate passed", expect_prev=active)   # 확인과 게시를 한 잠금 안에서
                rep.update(outcome="published", why="게이트 통과")
            except R.ActiveChanged as e:
                rep.update(outcome="candidate", why=f"run 중에 {e} (diff/게이트 기준이 낡음). 확인 후 publish")
    except Exception as e:  # noqa: BLE001
        rep.update(outcome="failed", why=f"{type(e).__name__}: {e}")
    return _finish(sdir, rep, d, t0)


def write_completeness(vdir: Path, log=print) -> Optional[Path]:
    """지도 완전성 카드를 버전 디렉터리에 completeness.json으로 남긴다(추가 파일만, docs/map-completeness.md).
    게이트/게시/보고서는 이 카드를 안 본다. 실패해도 파이프라인은 그대로 간다."""
    try:
        from axis.pipeline.completeness import write_card
        p = write_card(vdir)
        log(f"[completeness] {p} (게이트에는 안 씀)")
        return p
    except Exception as e:  # noqa: BLE001
        log(f"[completeness] 카드 못 만듦(무시): {type(e).__name__}: {e}")
        return None


def completeness_record(vdir: Path, cpath: Path, log=print) -> dict:
    """{'extra_files': {'completeness': {path, format, sha256, ...}}, 'completeness': 요약}. 실패하면 빈 dict(파이프라인 계속)."""
    try:
        from axis.pipeline.completeness import extra_file_entry, summary
        return {"extra_files": {"completeness": extra_file_entry(vdir, cpath)},
                "completeness": summary(json.loads(Path(cpath).read_text(encoding="utf-8")))}
    except Exception as e:  # noqa: BLE001
        log(f"[completeness] 기록 못 만듦(무시): {type(e).__name__}: {e}")
        return {}


def _rmdir_quiet(p: Path) -> None:
    try:
        p.rmdir()                      # maps/.staging가 비었을 때만
    except OSError:
        pass


def _finish(sdir: Path, rep: dict, d: Optional[dict], t0: float) -> dict:
    rep["wall_s"] = round(time.monotonic() - t0, 1)
    rep["finished_at"] = M.utcnow().isoformat()
    rep["active_after"] = R.read_active(sdir)
    rep["report"] = str(write_report(sdir, rep["run_id"], rep, d))
    R.record_run(sdir, {k: rep.get(k) for k in ("run_id", "site", "version_id", "outcome", "why", "active_before",
                                                "active_after", "wall_s", "finished_at", "report", "extra_files")}
                 | {"completeness_would_pass": (rep.get("completeness") or {}).get("would_pass_proposal")}
                 | {"failed_checks": [c["name"] for c in rep["checks"] if not c["ok"]] if rep.get("checks") else None})
    return rep
