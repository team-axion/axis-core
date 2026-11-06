"""
rev2 지도 → rev3 지도 변환 (schema.md §5 "rev3 변환").

    python schema/migrate_rev3.py <version_dir> [--activate] [--dry-run]

옛 버전 옆에 `<old_version_id>-rev3/`를 새로 쓴다(이미 있으면 FileExistsError). 옛 디렉터리는 안 건드린다.
빌드 때 남은 데이터(사유, risk 근거 문구, 다른 상태의 실행 결과)에서 확실히 나오는 것만 바꾼다. 추측은 안 한다.
  - off_site + 근거 'opened new tab /...'(같은 출처 경로)          → new_tab, note = 그 근거 문구
  - timeout/error + risk.reason '클릭 실패 (timeout|error) <예외명>' → click_failed, note = 예외명 (HTTP 4xx는 error 그대로)
  - not_executed_budget + 근거 'robots.txt disallow'                → robots
  - not_executed_budget, observed_n=0, 같은 element_key+kind를 다른 상태에서 실행해 보니 제자리 상태(같은
    url_template의 다른 상태)로 갔음                                 → inferred_inplace
  - 근거에 'self-loop'                                              → note = 'no observable change (self-loop)'
ID(state/action/label)는 하나도 안 바뀐다. labels/, emb/는 그대로 복사, validation/과 build_metrics.json은 복사 안 함.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from models import (Action, BuilderInfo, BuildCost, Counts, GraphVersion, GraphVersionManifest,  # noqa: E402
                    content_hash, load_version, utcnow, validate, write_json, write_jsonl)

TOOL_VERSION = "migrate_rev3/1"
TO_REV = 3          # 이 변환이 만드는 rev (models.SCHEMA_REV는 rev4부터 더 큼, rev4 변환은 migrate_rev4.py)
_click_exc = re.compile(r"^클릭 실패 \((?:timeout|error)\) (\w*(?:Error|Exception))$")
SELF_LOOP_NOTE = "no observable change (self-loop)"


def _detail(a: Action, needle: str) -> str | None:
    return next((e.detail for e in a.risk.evidence if needle in e.detail), None)


def migrate_actions(gv: GraphVersion) -> tuple[list[Action], Counter]:
    S = gv.states
    # 실행해서 제자리 상태를 연 행동: (element_key, kind) -> 그 출발 상태들
    inplace_src: dict[tuple, set[str]] = {}
    for a in gv.action_list:
        if (a.observed_n >= 1 and a.dst_state is not None and a.dst_state != a.src_state
                and a.dst_state in S and a.src_state in S
                and S[a.dst_state].url_template == S[a.src_state].url_template):
            inplace_src.setdefault((a.element_key, a.kind), set()).add(a.src_state)
    out, changes = [], Counter()
    for a in gv.action_list:
        upd, r = {}, a.dst_unknown_reason
        if r == "off_site" and _detail(a, "opened new tab /"):
            upd = {"dst_unknown_reason": "new_tab", "note": _detail(a, "opened new tab /")}
        elif r in ("timeout", "error") and _click_exc.match(a.risk.reason):
            upd = {"dst_unknown_reason": "click_failed", "note": _click_exc.match(a.risk.reason).group(1)}
        elif r == "not_executed_budget" and _detail(a, "robots.txt disallow"):
            upd = {"dst_unknown_reason": "robots"}
        elif r == "not_executed_budget" and a.observed_n == 0:
            srcs = sorted(inplace_src.get((a.element_key, a.kind), set()) - {a.src_state})
            if srcs:
                upd = {"dst_unknown_reason": "inferred_inplace",
                       "note": f"in-place result not copied (executed in {srcs[0]})"}
        if upd:
            changes[f"{r}->{upd['dst_unknown_reason']}"] += 1
        if "note" not in upd and a.note is None and _detail(a, "self-loop"):
            upd["note"] = SELF_LOOP_NOTE
            changes["note:self-loop"] += 1
        out.append(Action.model_validate({**a.model_dump(), **upd}) if upd else a)
    return out, changes


def migrate(vdir: str | Path, activate: bool = False, dry_run: bool = False, log=print) -> tuple[Path, Counter]:
    old = load_version(vdir)
    om = old.manifest
    if (om.schema_rev or 2) >= TO_REV:
        raise ValueError(f"{om.version_id}: already schema_rev {om.schema_rev}")
    new_id = f"{om.version_id}-rev3"
    ndir = old.dir.parent / new_id
    if ndir.exists():
        raise FileExistsError(ndir)
    actions, changes = migrate_actions(old)
    log(f"{om.site}/{om.version_id} -> {new_id}: actions {len(actions)}, changes {dict(sorted(changes.items())) or 'none'}")
    if dry_run:
        return ndir, changes
    known_s, known_a = set(old.states), {a.action_id for a in actions}
    for l in old.labels:
        assert l.state_id in known_s and (l.action_id is None or l.action_id in known_a), l.label_id
    write_jsonl(ndir / "states.jsonl", old.state_list)
    write_jsonl(ndir / "actions.jsonl", actions)
    for sub in ("labels", "emb"):
        if (old.dir / sub).is_dir():
            shutil.copytree(old.dir / sub, ndir / sub)
    man = GraphVersionManifest(
        schema_version=om.schema_version, version_id=new_id, site=om.site, base_url=om.base_url, parent_id=om.version_id,
        created_at=utcnow(),
        builder=BuilderInfo(method="migrate", tool_version=TOOL_VERSION,
                            config={"from_rev": om.schema_rev or 2, "to_rev": TO_REV, "changes": dict(sorted(changes.items()))}),
        env=om.env, account_role=om.account_role, build_cost=BuildCost(), build_status=om.build_status,
        content_hash=content_hash(old.state_list, actions), counts=Counts(states=len(old.state_list), actions=len(actions)),
        schema_rev=TO_REV,
        notes=f"rev3 migration of {om.version_id} (IDs unchanged; labels/emb copied; validation/ not copied)")
    write_json(ndir / "manifest.json", man)
    rep = validate(load_version(ndir))
    log(f"wrote {ndir}: errors={rep.errors} warnings={rep.warnings}")
    if activate:
        if rep.errors:
            log("not activated (validation errors)")
        else:
            (ndir.parent / "ACTIVE").write_text(new_id + "\n", encoding="utf-8")
            log(f"ACTIVE -> {new_id}")
    return ndir, changes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="rev2 -> rev3 map migration")
    ap.add_argument("version_dir")
    ap.add_argument("--activate", action="store_true", help="validate()에 오류가 없으면 <site>/ACTIVE를 새 버전으로")
    ap.add_argument("--dry-run", action="store_true", help="바뀔 것만 출력, 안 씀")
    a = ap.parse_args(argv)
    migrate(a.version_dir, activate=a.activate, dry_run=a.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
