"""휴리스틱 라벨러 v0 (LLM 0회, 결정적). 상태 제목/UI/행동 이름 -> ko/en 문장 몇 개.

    python -m axis.label.heuristic <버전 디렉터리> [--label-set ls-heuristic-v0]

- 상태마다: 제목 기반 ko capability 2개 + en 1개, 열린 오버레이/펼친 메뉴/선택된 탭이 있으면 ko 1개 더.
- 행동마다(그 상태에서 출발, 이름 있는 것): 위험해서 안 누른 행동(not_executed_risky, rev3 post_navigation)은 "'<이름>' 하기" ko 문장에
  action_id를 단다(목표 = 행동, 예 'Confirm cancel'). 검색(submit + requires)은 "<칸 이름> 검색하기".
  예산 때문에 안 누른 링크(not_executed_budget)는 넣지 않는다(gov.uk에서 상태당 30개 넘게 생겨 검색을 흐림).
- 영어 이름을 한국어로 옮기지는 못한다(번역 없음). 한국어 요청이 맞으려면 수동 라벨(axis.label.manual)이 필요하다.

스키마 구멍: LabelSetMeta.producer에 'heuristic'이 없어서 producer='static_ax', model='heuristic-v0'으로 쓴다.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from axis.build._paths import models as M
from axis.label.write import make_label, write_label_set

_suffix = re.compile(r"\s+[-–|]\s+[^-–|]+$")


def short_title(title: str) -> str:
    """'Orders - Mini Admin' -> 'Orders', 'Benefits - GOV.UK' -> 'Benefits'. 사이트 꼬리만 뗀다."""
    t = M.norm_ws(title)
    s = _suffix.sub("", t)
    return s or t


def _ui_text(x: str) -> str:
    role, _, name = x.partition(":")
    return name or role


def _clip(s: str, n: int = 70) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def labels_for(gv: M.GraphVersion, label_set: str) -> list[M.Label]:
    out: list[M.Label] = []
    by_src: dict[str, list[M.Action]] = {}
    for a in gv.action_list:
        by_src.setdefault(a.src_state, []).append(a)
    for s in sorted(gv.state_list, key=lambda s: s.state_id):
        t = _clip(short_title(s.title))
        out += [make_label(label_set, s.state_id, f"{t} 화면 열기"),
                make_label(label_set, s.state_id, f"{t} 보기"),
                make_label(label_set, s.state_id, f"Open {t}", lang="en")]
        extra = [_ui_text(x) for x in s.ui.overlays + s.ui.expanded + s.ui.selected]
        if extra:
            out.append(make_label(label_set, s.state_id, _clip(f"{t}에서 {', '.join(extra)} 열기")))
        for a in sorted(by_src.get(s.state_id, []), key=lambda a: a.action_id):
            name = a.locator.name if a.locator else None
            if not name:
                continue
            first = gv.actions[a.requires[0]] if a.kind == "submit" and a.requires else None
            if first and first.param_slot and first.param_slot.value_kind == "search_query":
                fname = first.locator.name if first.locator and first.locator.name else name
                out.append(make_label(label_set, s.state_id, _clip(f"{fname} 검색하기"), action_id=a.action_id))
            elif a.dst_state is None and a.dst_unknown_reason in ("not_executed_risky", "post_navigation"):
                out.append(make_label(label_set, s.state_id, _clip(f"'{name}' 하기"), action_id=a.action_id))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("version_dir")
    ap.add_argument("--label-set", default="ls-heuristic-v0")
    a = ap.parse_args(argv)
    gv = M.load_version(a.version_dir)
    labels = labels_for(gv, a.label_set)
    meta = M.LabelSetMeta(label_set=a.label_set, producer="static_ax", model="heuristic-v0", prompt_id=None,
                          created_at=M.utcnow(), langs=["ko", "en"],
                          notes="axis.label.heuristic: 상태 제목/UI/행동 이름 템플릿 문장. LLM 0회. "
                                "producer=static_ax는 스키마에 'heuristic' 값이 없어서(스키마 구멍)")
    p = write_label_set(Path(a.version_dir), meta, labels)
    print(f"wrote {len(labels)} labels -> {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
