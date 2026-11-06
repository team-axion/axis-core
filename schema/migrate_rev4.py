"""
rev3(또는 그 이전) 지도 → rev4 지도 변환 (schema.md §5-9 "rev4 변환").

    python schema/migrate_rev4.py <version_dir> [--activate] [--dry-run]

rev4는 추가만 했다(Risk.gate, State.gate, 사유 auth_boundary, Evidence source dst_form/host_list). 옛 지도는 변환 없이도
그대로 로드·검증되고 content_hash도 같다. 이 변환은 옛 빌드 기록에서 확실히 나오는 것 하나만 바꾼다:
  - off_site인데 note/근거에 남은 이동 대상(다른 출처 URL/호스트)이 로그인/SSO 대상(axis.build.gates.classify_target) → auth_boundary,
    risk.gate = auth, 근거 host_list 추가
State.gate(도착 화면 DOM 사실)는 옛 지도에 관측이 저장돼 있지 않아 채울 수 없다 → builder.config.gates = false로 남긴다
(서버는 그래서 옛 지도에 '도착 근거' 규칙을 안 쓰고 이름 규칙을 그대로 쓴다). ID는 안 바뀐다.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from models import (Action, BuilderInfo, BuildCost, Counts, Evidence, GraphVersion, GraphVersionManifest,  # noqa: E402
                    content_hash, load_version, utcnow, validate, write_json, write_jsonl)

TOOL_VERSION = "migrate_rev4/1"
TO_REV = 4
_url = re.compile(r"https?://[^\s,;)]+")
_host = re.compile(r"(?:off-site to|navigation to|new tab|off-site href) (https?://[^\s,;)]+|[\w.-]+\.[a-z]{2,})", re.I)


def _targets(a: Action) -> list[str]:
    texts = [a.note or ""] + [e.detail for e in a.risk.evidence]
    out = []
    for t in texts:
        out += _url.findall(t)
        out += [h if h.startswith("http") else f"https://{h}/" for h in _host.findall(t)]
    return out


def migrate_actions(gv: GraphVersion) -> tuple[list[Action], Counter]:
    from axis.build.gates import classify_target
    out, changes = [], Counter()
    for a in gv.action_list:
        if a.dst_unknown_reason == "off_site":
            hit = next(((g, why) for g, why in map(classify_target, _targets(a)) if g == "auth"), None)
            if hit:
                risk = a.risk.model_copy(update={"gate": "auth", "evidence": [*a.risk.evidence,
                                                                               Evidence(source="host_list", detail=hit[1][:300])]})
                out.append(Action.model_validate({**a.model_dump(), "dst_unknown_reason": "auth_boundary",
                                                  "risk": risk.model_dump()}))
                changes["off_site->auth_boundary"] += 1
                continue
        out.append(a)
    return out, changes


def migrate(vdir: str | Path, activate: bool = False, dry_run: bool = False, log=print) -> tuple[Path, Counter]:
    old = load_version(vdir)
    om = old.manifest
    if (om.schema_rev or 2) >= TO_REV:
        raise ValueError(f"{om.version_id}: already schema_rev {om.schema_rev}")
    new_id = f"{om.version_id}-rev4"
    ndir = old.dir.parent / new_id
    if ndir.exists():
        raise FileExistsError(ndir)
    actions, changes = migrate_actions(old)
    log(f"{om.site}/{om.version_id} -> {new_id}: actions {len(actions)}, changes {dict(sorted(changes.items())) or 'none'}")
    if dry_run:
        return ndir, changes
    write_jsonl(ndir / "states.jsonl", old.state_list)
    write_jsonl(ndir / "actions.jsonl", actions)
    for sub in ("labels", "emb"):
        if (old.dir / sub).is_dir():
            shutil.copytree(old.dir / sub, ndir / sub)
    man = GraphVersionManifest(
        schema_version=om.schema_version, version_id=new_id, site=om.site, base_url=om.base_url, parent_id=om.version_id,
        created_at=utcnow(),
        builder=BuilderInfo(method="migrate", tool_version=TOOL_VERSION,
                            config={"from_rev": om.schema_rev or 2, "to_rev": TO_REV, "gates": False,
                                    "changes": dict(sorted(changes.items()))}),
        env=om.env, account_role=om.account_role, build_cost=BuildCost(), build_status=om.build_status,
        content_hash=content_hash(old.state_list, actions), counts=Counts(states=len(old.state_list), actions=len(actions)),
        schema_rev=TO_REV,
        notes=f"rev4 migration of {om.version_id} (IDs unchanged; State.gate not derivable; labels/emb copied)")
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
    ap = argparse.ArgumentParser(description="rev3 -> rev4 map migration")
    ap.add_argument("version_dir")
    ap.add_argument("--activate", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    migrate(a.version_dir, activate=a.activate, dry_run=a.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
