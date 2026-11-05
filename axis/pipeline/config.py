"""maps/<site>/pipeline.json 읽기. 파일이 없거나 칸이 빠지면 DEFAULTS로 채운다(깊은 병합).

이 파일은 사람이 고치는 설정이고 버전 디렉터리 밖에 있다(불변 규칙과 무관). 파이프라인은 이 파일을 쓰지 않는다
(`init-config`로 처음 한 번 만들 때만).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULTS: dict = {
    "site": None,
    "url": None,                      # run --url이 없을 때 쓰는 시작 URL (replay도 이 출처로)
    "builder_args": ["--depth", "2", "--explore-search"],   # python -m axis.build에 그대로 넘김 (run 뒤 인자가 덧붙음)
    "labels": ["heuristic"],          # heuristic | manual | llm | none. manual 스펙이 있으면 run이 manual을 더함
    "label_spec": None,               # 수동 라벨 스펙 경로 (없으면 axis/label/specs/<site>.json이 있으면 그것)
    "gate": {
        "require_build_ok": True,          # build_status=partial/failed(상한 걸림)이면 막음
        "allow_validator_warnings": True,  # False면 경고 하나라도 있으면 막음 (오류는 항상 막음)
        "require_labels_ok": True,         # 라벨 단계 실패(수동 스펙의 상태/행동이 지도에서 사라짐 등)면 막음
        "max_removed_states_frac": 0.10,   # ACTIVE 상태 중 사라진 비율 상한
        "max_removed_actions_frac": 0.20,  # ACTIVE 행동 중 사라진 비율 상한
        "max_dst_changed_frac": 0.10,      # 공통 행동 중 dst가 바뀐 비율 상한
        "block_risky_decrease": True,      # 위험(yes) 행동 수가 줄면 막음 (위험 표시가 조용히 사라지는 것 방지)
        "replay": {"enabled": True, "top_n": 5, "min_pass_rate": 1.0, "delay_ms": 300},
    },
    "drift": {
        "db": None,                        # 기본 <repo>/axis.db
        "window_days": 14,                 # 이 기간 이벤트만 봄
        "suspect_min_sessions": 2,         # 같은 (상태, 행동, 종류)가 서로 다른 세션 N개 이상에서 나면 의심 지점
        "rebuild_min_suspects": 3,         # ACTIVE 버전에 의심 지점이 이만큼 있으면 재빌드 권고
        "rebuild_max_event_rate": 0.2,     # ACTIVE 버전의 (drift 이벤트가 난 세션 / 안내 세션)이 이보다 크면 재빌드 권고
        "min_sessions_for_rate": 5,        # 세션이 이보다 적으면 비율 기준은 안 씀(작은 표본)
    },
    "schedule": {
        "cadence": "weekly",               # hourly | daily | weekly | cron
        "cron": "0 4 * * 1",               # cadence=cron일 때, 또는 직접 정한 시각 (분 시 일 월 요일)
        "command": None,                   # 없으면 run --site <site> --url <url>
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def config_path(maps_root: Path, site: str) -> Path:
    return Path(maps_root) / site / "pipeline.json"


def load_config(maps_root: Path, site: str) -> dict:
    p = config_path(maps_root, site)
    raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"{p}: 모르는 칸 {unknown} (오타?) 알려진 칸: {sorted(DEFAULTS)}")
    cfg = _merge(DEFAULTS, raw)
    cfg["site"] = cfg["site"] or site
    return cfg


def init_config(maps_root: Path, site: str, url: str | None) -> Path:
    """처음 한 번: 기본값으로 pipeline.json을 만든다. 이미 있으면 그대로 둔다."""
    p = config_path(maps_root, site)
    if not p.exists():
        cfg = _merge(DEFAULTS, {"site": site, "url": url})
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p
