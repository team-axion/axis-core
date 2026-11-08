"""두 버전의 사람용 diff (JSON + markdown). models.compare_versions(재빌드 안정성 숫자) 위에 무엇이 바뀌었는지 목록을 더한다.

비교 단위는 ID다(state_id = url_template+ui_key+variant, action_id = 출발 상태+종류+요소 키). 그래서
- 이름이 바뀐 버튼은 "삭제 1 + 추가 1"로 보인다(요소 키에 마스킹한 이름이 들어감).
- 같은 ID인데 칸이 바뀐 것은 changed로: 상태는 골격(skeleton_hash)/entry/volatile 영역, 행동은 dst/위험/locator/requires/슬롯.
- 빌드마다 흔들리는 칸(title, sample_urls, observed_n, stability, dst_consistency, risk.evidence 문구)은 비교하지 않는다.
  mini_admin 재빌드 실측: 같은 사이트를 두 번 빌드하면 피드 주문 번호 때문에 /orders/* 상태의 title/sample_urls만 다르고
  content_hash도 달라진다. 그래서 "같은 지도" 판정은 content_hash가 아니라 이 구조 비교(equal)로 한다.
"""
from __future__ import annotations

from typing import Any

from axis.build._paths import models as M


def _state_key(s: M.State) -> dict:
    return {"skeleton_hash": s.signature.skeleton_hash, "entry": s.entry, "volatile_regions": sorted(s.volatile_regions)}


def _action_key(a: M.Action) -> dict:
    loc = a.locator
    return {"dst_state": a.dst_state, "dst_unknown_reason": a.dst_unknown_reason, "risk": a.risk.irreversible,
            "locator": loc and {"role": loc.role, "name": loc.name, "name_match": loc.name_match, "nth": loc.nth,
                                "within": [w.model_dump(mode="json") for w in loc.within],
                                # 슬롯 행동은 위젯이 묶음 css로 항목을 고른다(폴백이 아니라 주 경로). css만 바뀐 재빌드를
                                # '같은 지도'로 보고 버리면 ACTIVE에 낡은 css가 남는다(리뷰 1)
                                **({"css": loc.css} if loc.name_match == "slot" else {})},
            "requires": list(a.requires), "slot": a.param_slot and a.param_slot.model_dump(mode="json", exclude_none=True),
            "target_url_template": a.target_url_template}


def state_brief(s: M.State) -> dict:
    return {"state_id": s.state_id, "url_template": s.url_template, "ui_key": s.ui.key(), "title": s.title}


def action_brief(gv: M.GraphVersion, a: M.Action) -> dict:
    src = gv.states.get(a.src_state)
    dst = gv.states.get(a.dst_state) if a.dst_state else None
    return {"action_id": a.action_id, "kind": a.kind, "role": a.locator.role if a.locator else None,
            "name": a.locator.name if a.locator else a.target_url_template,
            "src": src.url_template if src else a.src_state, "dst": dst.url_template if dst else None,
            "risk": a.risk.irreversible}


def risky(gv: M.GraphVersion) -> set[str]:
    return {a.action_id for a in gv.action_list if a.risk.irreversible == "yes"}


def diff_versions(a: M.GraphVersion, b: M.GraphVersion) -> dict[str, Any]:
    """a = 기준(보통 ACTIVE), b = 새 버전."""
    sa, sb = set(a.states), set(b.states)
    xa, xb = set(a.actions), set(b.actions)
    st_changed = []
    for sid in sorted(sa & sb):
        ka, kb = _state_key(a.states[sid]), _state_key(b.states[sid])
        if ka != kb:
            st_changed.append({**state_brief(b.states[sid]), "fields": sorted(k for k in ka if ka[k] != kb[k])})
    ac_changed, dst_changed = [], 0
    for aid in sorted(xa & xb):
        ka, kb = _action_key(a.actions[aid]), _action_key(b.actions[aid])
        if ka != kb:
            fields = sorted(k for k in ka if ka[k] != kb[k])
            dst_changed += "dst_state" in fields
            row = {**action_brief(b, b.actions[aid]), "fields": fields}
            if "dst_state" in fields:
                row["dst_before"] = action_brief(a, a.actions[aid])["dst"]
            if "risk" in fields:
                row["risk_before"] = a.actions[aid].risk.irreversible
            ac_changed.append(row)
    cosmetic = sum(a.states[s].title != b.states[s].title or a.states[s].sample_urls != b.states[s].sample_urls
                   for s in sa & sb)
    ra, rb = risky(a), risky(b)
    out = {
        "a": a.manifest.version_id, "b": b.manifest.version_id,
        "content_hash": {"a": a.manifest.content_hash, "b": b.manifest.content_hash},
        "counts": {"a": {"states": len(sa), "actions": len(xa)}, "b": {"states": len(sb), "actions": len(xb)}},
        "compare_versions": M.compare_versions(a, b),
        "states": {"added": [state_brief(b.states[s]) for s in sorted(sb - sa)],
                   "removed": [state_brief(a.states[s]) for s in sorted(sa - sb)],
                   "changed": st_changed},
        "actions": {"added": [action_brief(b, b.actions[x]) for x in sorted(xb - xa)],
                    "removed": [action_brief(a, a.actions[x]) for x in sorted(xa - xb)],
                    "changed": ac_changed},
        "risky": {"a": len(ra), "b": len(rb), "removed": [action_brief(a, a.actions[x]) for x in sorted(ra - rb)],
                  "added": [action_brief(b, b.actions[x]) for x in sorted(rb - ra)]},
        "fractions": {
            "removed_states": round(len(sa - sb) / len(sa), 4) if sa else 0.0,
            "removed_actions": round(len(xa - xb) / len(xa), 4) if xa else 0.0,
            "dst_changed": round(dst_changed / len(xa & xb), 4) if xa & xb else 0.0,
        },
        "cosmetic_state_changes": cosmetic,
    }
    out["equal"] = not any(out["states"][k] or out["actions"][k] for k in ("added", "removed", "changed"))
    out["appeared"] = appeared(a, b)
    return out


def appeared(a: M.GraphVersion, b: M.GraphVersion) -> dict[str, Any]:
    """(builder-templates) 새 상태를 따로 센다(정보만, 게이트 문턱은 안 바꿈).
    split = 사라진 템플릿 상태(url_template에 *)의 자리에 그 템플릿에 맞는 구체 상태가 새로 생긴 것(낱말 칸 가드가 합쳤던 화면을 가름),
    new = 그 밖의 새 상태(새 화면, 폼 단계, 펼침, 목록 → 상세). 사라진 상태 비율 검사는 split으로 사라진 템플릿도 그대로 센다."""
    gone = [a.states[s] for s in sorted(set(a.states) - set(b.states))]
    added = [b.states[s] for s in sorted(set(b.states) - set(a.states))]
    split: dict[str, list[str]] = {}
    new = []
    for s in added:
        old = next((g for g in gone if "*" in g.url_template and g.ui.key() == s.ui.key() and g.url_template != s.url_template
                    and any(M.url_matches(u, g.url_template) for u in (s.sample_urls or [s.url_template]))), None)
        if old is not None:
            split.setdefault(old.url_template, []).append(s.url_template)
        else:
            new.append(state_brief(s))
    return {"split_templates": {k: sorted(set(v)) for k, v in sorted(split.items())},
            "split_new_states": sum(len(v) for v in split.values()), "new_states": new,
            "removed_by_split": sum(1 for g in gone if g.url_template in split)}


def _rows(items: list[dict], cols: list[str], limit: int = 30) -> list[str]:
    if not items:
        return ["(없음)", ""]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for it in items[:limit]:
        lines.append("| " + " | ".join(str(it.get(c, "")).replace("|", "\\|") for c in cols) + " |")
    if len(items) > limit:
        lines.append(f"| … {len(items) - limit}개 더 (JSON 참고) |" + " |" * (len(cols) - 1))
    return lines + [""]


def to_markdown(d: dict, title: str | None = None) -> str:
    cv, fr = d["compare_versions"], d["fractions"]
    L = [f"# {title or 'diff'}: `{d['a']}` → `{d['b']}`", ""]
    L += [f"- 같은 지도(구조 동일): **{'예' if d['equal'] else '아니오'}** (content_hash {d['content_hash']['a']} / "
          f"{d['content_hash']['b']}, 제목/샘플 URL만 다른 상태 {d['cosmetic_state_changes']}개는 무시)",
          f"- 상태 {d['counts']['a']['states']} → {d['counts']['b']['states']} (추가 {len(d['states']['added'])}, "
          f"삭제 {len(d['states']['removed'])}, 변경 {len(d['states']['changed'])})",
          f"- 행동 {d['counts']['a']['actions']} → {d['counts']['b']['actions']} (추가 {len(d['actions']['added'])}, "
          f"삭제 {len(d['actions']['removed'])}, 변경 {len(d['actions']['changed'])})",
          f"- 위험(yes) 행동 {d['risky']['a']} → {d['risky']['b']} (사라짐 {len(d['risky']['removed'])}, "
          f"새로 {len(d['risky']['added'])})",
          f"- 비율: 사라진 상태 {fr['removed_states']}, 사라진 행동 {fr['removed_actions']}, dst 바뀐 공통 행동 {fr['dst_changed']}",
          f"- compare_versions: state Jaccard {cv['state_jaccard']}, action Jaccard {cv['action_jaccard']}, "
          f"dst_agreement {cv['dst_agreement']}", ""]
    ap = d.get("appeared") or {}
    if ap:
        L += [f"- 나타난 상태(정보, 게이트 아님): 갈라진 템플릿 {len(ap['split_templates'])}개 → 구체 상태 {ap['split_new_states']}개"
              f"(그 템플릿 상태 {ap['removed_by_split']}개는 '사라진 상태'에 그대로 셈), 그 밖의 새 상태 {len(ap['new_states'])}개",
              *[f"  - `{k}` → {', '.join(f'`{x}`' for x in v[:6])}" for k, v in ap["split_templates"].items()], ""]
    sc = ["url_template", "ui_key", "title", "state_id"]
    ac = ["src", "kind", "role", "name", "dst", "risk", "action_id"]
    L += ["## 사라진 상태", *_rows(d["states"]["removed"], sc), "## 새 상태", *_rows(d["states"]["added"], sc),
          "## 바뀐 상태", *_rows(d["states"]["changed"], sc + ["fields"]),
          "## 사라진 위험 행동", *_rows(d["risky"]["removed"], ac),
          "## 사라진 행동", *_rows(d["actions"]["removed"], ac), "## 새 행동", *_rows(d["actions"]["added"], ac),
          "## 바뀐 행동", *_rows(d["actions"]["changed"], ac + ["fields", "dst_before", "risk_before"])]
    return "\n".join(L)
