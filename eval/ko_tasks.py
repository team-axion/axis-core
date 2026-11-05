"""extra split: mini_admin 한국어 UI 판(tests/fixtures/mini_admin_ko.py) 과제 + 지도 만들기. 기계적 변환만 한다.

    python -m eval.ko_tasks tasks     # eval/tasks/mini_admin.jsonl -> eval/tasks/mini_admin_ko.jsonl (split=extra, id ma -> mk)
    python -m eval.ko_tasks build     # 한국어 판을 빌더로 지도화(mini-admin과 같은 설정) + 휴리스틱 + 번역한 수동 스펙 라벨
                                      #   -> eval/maps/mini-admin-ko/

변환 규칙(결과를 보기 전에 정함): 요청문(한국어)은 그대로. 정답의 UI 이름 정규식, pick, ui 조건, map_goal의 이름/ui_key만
픽스처와 같은 사전(mini_admin_ko.TEXT/RULES)으로 바꾼다. 수동 라벨 스펙도 locator 이름/ui_key와 hint 안 따옴표 이름만 바꾸고
라벨 문장(한국어)은 그대로 쓴다 = 영어 판과 같은 라벨 품질.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.fixtures.mini_admin_ko import ATTR, TEXT, tr_text  # noqa: E402

SRC = ROOT / "eval" / "tasks" / "mini_admin.jsonl"
DST = ROOT / "eval" / "tasks" / "mini_admin_ko.jsonl"
SPEC = ROOT / "axis" / "label" / "specs" / "mini-admin.json"
MAPS = ROOT / "eval" / "maps"
SITE = "mini-admin-ko"
# 정규식 안의 영어 이름(글자 + aria-label) -> 한국어 (긴 것부터, 낱말 경계). "Order 1003"류는 "Order " 접두어로
_WORDS = sorted({**TEXT, **ATTR, "Order ": "주문 "}.items(), key=lambda kv: -len(kv[0]))


def tr_regex(rx: str | None) -> str | None:
    if not rx:
        return rx
    out, i = [], 0
    while i < len(rx):
        for en, ko in _WORDS:
            if rx.startswith(en, i) and (i == 0 or not rx[i - 1].isalnum()) and \
                    (en.endswith(" ") or i + len(en) == len(rx) or not rx[i + len(en)].isalnum()):
                out.append(ko)
                i += len(en)
                break
        else:
            out.append(rx[i])
            i += 1
    return "".join(out)


def tr_ui_item(x: str) -> str:
    """'tab:Overview' -> 'tab:개요' (관측기 ui 항목 = role:이름)."""
    role, _, name = x.partition(":")
    return f"{role}:{tr_text(name)}" if name else x


def tr_ui_key(k: str) -> str:
    """'o=dialog:Filters;e=;s=tab:Overview' -> 각 항목 이름만 번역."""
    parts = []
    for seg in k.split(";"):
        key, _, vals = seg.partition("=")
        parts.append(f"{key}=" + ",".join(tr_ui_item(v) for v in vals.split(",") if v))
    return ";".join(parts)


def tr_task(t: dict) -> dict:
    t = json.loads(json.dumps(t))
    t["id"] = "mk" + t["id"][2:]
    t["site"], t["split"] = SITE, "extra"
    t["notes"] = (t.get("notes") or "") + " [ko UI: eval/ko_tasks.py가 mini_admin 과제를 기계 변환]"
    g = t.get("goal")
    if g:
        g["name"] = tr_regex(g.get("name"))
        for k, v in (g.get("ui") or {}).items():
            g["ui"][k] = [tr_ui_item(x) for x in v]
        if g.get("name") is None:
            g.pop("name")
    for r in t.get("routes") or []:
        for s in r:
            s["name"] = tr_regex(s["name"])
    t["pick"] = tr_regex(t.get("pick"))
    for mg in t.get("map_goal") or []:
        if "ui_key" in mg:
            mg["ui_key"] = tr_ui_key(mg["ui_key"])
        if mg.get("action"):
            mg["action"]["name"] = tr_text(mg["action"]["name"])
    return t


def tr_spec(spec: dict) -> dict:
    spec = json.loads(json.dumps(spec))
    spec["notes"] += " [ko UI 판: eval/ko_tasks.py가 locator 이름/ui_key만 번역, 라벨 문장은 그대로]"
    for st in spec["states"]:
        st["ui_key"] = tr_ui_key(st.get("ui_key", "o=;e=;s="))
        for ac in st.get("actions", []):
            old = ac["name"]
            ac["name"] = tr_text(old)
            if ac.get("hint"):
                ac["hint"] = ac["hint"].replace(f"'{old}'", f"'{ac['name']}'")
    return spec


def write_tasks() -> None:
    rows = [json.loads(line) for line in SRC.read_text(encoding="utf-8").splitlines() if line.strip()]
    DST.write_text("".join(json.dumps(tr_task(t), ensure_ascii=False) + "\n" for t in rows), encoding="utf-8")
    print(f"{len(rows)} tasks -> {DST.relative_to(ROOT)}")


def build() -> None:
    from axis.build._paths import models as M
    from axis.label import heuristic
    from axis.label.manual import labels_from_spec
    from axis.label.write import write_label_set
    from tests.fixtures import mini_admin_ko
    srv, origin = mini_admin_ko.serve()
    try:   # mini-admin 지도와 같은 빌더 설정(manifest.builder.config: depth 2, loads 3, explore_search, delay 0)
        subprocess.run([sys.executable, "-m", "axis.build", "--url", origin + "/", "--site", SITE, "--out", str(MAPS),
                        "--depth", "2", "--loads", "3", "--delay-ms", "0", "--explore-search", "--activate", "--quiet"],
                       cwd=ROOT, check=True)
    finally:
        srv.shutdown()
    vdir = M.resolve_active(MAPS / SITE)
    heuristic.main([str(vdir)])
    spec = tr_spec(json.loads(SPEC.read_text(encoding="utf-8")))
    gv = M.load_version(vdir)
    labels = labels_from_spec(gv, spec)
    meta = M.LabelSetMeta(label_set=spec["label_set"], producer="manual", model=None, created_at=M.utcnow(),
                          langs=["ko"], notes=spec["notes"] + " (spec: mini-admin.json 번역)")
    write_label_set(vdir, meta, labels)
    rep = M.validate(M.load_version(vdir))
    print(f"{vdir.relative_to(ROOT)}: manual labels {len(labels)}, errors {rep.errors}, warnings {len(rep.warnings)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["tasks", "build"])
    a = ap.parse_args(argv)
    write_tasks() if a.cmd == "tasks" else build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
