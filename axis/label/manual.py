"""손으로 쓴 한국어 라벨을 버전 디렉터리에 라벨 세트로 쓴다 (producer=manual).

    python -m axis.label.manual <버전 디렉터리> axis/label/specs/<site>.json

스펙은 상태를 (url_template, ui_key)로, 행동을 (role, name[, region])으로 가리킨다. ID는 쓰는 순간 지도에서 찾는다.
그래서 같은 사이트를 다시 빌드해도 스펙을 그대로 쓸 수 있고, 지도에 없는 상태/행동을 쓰면 바로 오류가 난다.

  {"label_set": "...", "notes": "...",
   "states": [{"url_template": "/orders/*", "ui_key": "o=;e=;s=",
               "labels": ["주문 상세 보기"],                         # capability, 목표 = 상태
               "actions": [{"role": "button", "name": "Confirm cancel",
                            "goal": ["주문 취소하기"],                # capability + action_id, 목표 = 행동
                            "hint": "이 버튼을 누르면 주문이 바로 취소돼요"}]}]}   # action_hint (위젯 단계 문구)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from axis.build._paths import models as M
from axis.label.write import make_label, write_label_set


def find_state(gv: M.GraphVersion, url_template: str, ui_key: str) -> M.State:
    for s in gv.state_list:
        if s.url_template == url_template and s.ui.key() == ui_key:
            return s
    raise KeyError(f"지도에 없는 상태: {url_template} {ui_key}")


def find_action(gv: M.GraphVersion, sid: str, spec: dict) -> M.Action:
    hits = sorted((a for a in gv.action_list if a.src_state == sid and a.locator
                   and a.locator.role == spec["role"] and a.locator.name == spec["name"]
                   and (not spec.get("region") or a.region == spec["region"])), key=lambda a: a.action_id)
    if not hits:
        raise KeyError(f"{sid}에 없는 행동: {spec}")
    return hits[0]


def labels_from_spec(gv: M.GraphVersion, spec: dict, skipped: list | None = None) -> list[M.Label]:
    """skipped에 목록을 주면 지도에 없는 상태/행동은 오류 대신 건너뛰고 거기에 적는다(다시 빌드한 실사이트 지도용)."""
    ls, out = spec["label_set"], []
    for st in spec["states"]:
        try:
            s = find_state(gv, st["url_template"], st.get("ui_key", "o=;e=;s="))
        except KeyError as e:
            if skipped is None:
                raise
            skipped.append(str(e).strip("'\""))
            continue
        out += [make_label(ls, s.state_id, t) for t in st.get("labels", [])]
        for ac in st.get("actions", []):
            try:
                a = find_action(gv, s.state_id, ac)
            except KeyError as e:
                if skipped is None:
                    raise
                skipped.append(str(e).strip("'\""))
                continue
            out += [make_label(ls, s.state_id, t, action_id=a.action_id) for t in ac.get("goal", [])]
            if ac.get("hint"):
                out.append(make_label(ls, s.state_id, ac["hint"], kind="action_hint", action_id=a.action_id))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="수동 한국어 라벨 쓰기")
    ap.add_argument("version_dir")
    ap.add_argument("spec")
    ap.add_argument("--skip-missing", action="store_true", help="지도에 없는 상태/행동은 건너뛰고 meta notes에 적음(기본: 오류)")
    a = ap.parse_args(argv)
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    gv = M.load_version(a.version_dir)
    skipped = [] if a.skip_missing else None
    labels = labels_from_spec(gv, spec, skipped)
    note = f" (spec: {Path(a.spec).name}" + (f"; 지도에 없어 건너뜀 {len(skipped)}: {'; '.join(skipped)}" if skipped else "") + ")"
    meta = M.LabelSetMeta(label_set=spec["label_set"], producer="manual", model=None, created_at=M.utcnow(),
                          langs=["ko"], notes=spec.get("notes", "") + note)
    for x in skipped or []:
        print("skipped:", x)
    p = write_label_set(Path(a.version_dir), meta, labels)
    print(f"wrote {len(labels)} labels -> {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
