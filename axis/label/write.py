"""라벨 세트 쓰기 (스키마 §5: labels/는 새 파일 추가만. 같은 세트 이름이 이미 있으면 거부)."""
from __future__ import annotations

from pathlib import Path

from axis.build._paths import models as M


def make_label(label_set: str, state_id: str, text: str, lang: str = "ko", kind: str = "capability",
               action_id: str | None = None) -> M.Label:
    text = M.norm_ws(text)
    return M.Label(label_id=M.label_id_of(label_set, state_id, action_id, lang, text), label_set=label_set,
                   state_id=state_id, action_id=action_id, kind=kind, lang=lang, text=text)


def write_label_set(vdir: Path, meta: M.LabelSetMeta, labels: list[M.Label]) -> Path:
    """labels/<set>.meta.json + .jsonl을 새로 쓰고 버전을 다시 검증한다. 같은 세트가 있으면 거부(추가만).
    검증 오류든 로드 예외든 실패하면 방금 쓴 두 파일을 지운다(기존 파일은 건드린 적 없음)."""
    vdir = Path(vdir)
    mp = vdir / "labels" / f"{meta.label_set}.meta.json"
    jp = mp.with_name(f"{meta.label_set}.jsonl")
    if mp.exists() or jp.exists():
        raise FileExistsError(f"{mp} 이미 있음 (라벨 세트는 추가만, 고치려면 새 세트 이름)")
    seen, uniq = set(), []
    for lb in labels:                       # 같은 문장 두 번(E_DUP_LABEL) 방지
        if lb.label_id not in seen:
            seen.add(lb.label_id)
            uniq.append(lb)
    M.write_json(mp, meta)
    M.write_jsonl(jp, uniq)
    try:
        errs = [e for e in M.validate(M.load_version(vdir)).errors if "LABEL" in e]
        if errs:
            raise ValueError(f"라벨 검증 오류: {errs[:5]}")
    except Exception:
        mp.unlink(missing_ok=True)
        jp.unlink(missing_ok=True)
        raise
    return jp
