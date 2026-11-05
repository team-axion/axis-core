"""drift 텔레메트리: 위젯이 "지도와 화면이 안 맞음"을 알릴 때 axis.db의 drift_events에 한 줄씩 쌓고, 버전/상태/행동별로 모은다.

종류(kind):
  locator_miss      지도 행동의 locator를 화면에서 못 찾음 (recovered = /verify가 대체 요소를 찾았나)
  unexpected_state  /where가 지도 밖(none) 또는 기대와 많이 다름(different) → 위젯이 lost로 감
  replan_loop       한 안내에서 재경로가 N번(위젯 기준 3번) 쌓임

위젯은 DriftReq(세션 토큰 + 종류 + ID/판정)만 보낸다. site/version_id/session_id는 서버가 세션에서 채운다(axis/serve/runtime.py).
사용자 글은 안 받는다: 칸은 ID와 열거값/숫자뿐이고, 모르는 칸이 오면 422.
step_events(models.STEP_EVENTS_DDL)와 따로 두는 이유: step_events는 세션 PK + 스키마가 정한 칸만 있고, drift는
세션 없이도(확장의 다른 탭 등) 올 수 있으며 집계 질의가 다르다. 스키마 gap으로 docs/pipeline.md에 적음.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

DRIFT_DDL = """
CREATE TABLE IF NOT EXISTS drift_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, site TEXT NOT NULL, version_id TEXT NOT NULL,
  kind TEXT NOT NULL, state_id TEXT, action_id TEXT, session_id TEXT,
  verdict TEXT, score REAL, ground_via TEXT, recovered INTEGER, replans INTEGER
);
CREATE INDEX IF NOT EXISTS drift_events_site ON drift_events(site, version_id, ts);
"""

ID = r"^[A-Za-z0-9._:-]{1,80}$"


class DriftFields(BaseModel):
    """위젯이 정하는 칸 (요청과 저장 행 공통)."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["locator_miss", "unexpected_state", "replan_loop"]
    state_id: Optional[str] = Field(None, pattern=r"^s_[0-9a-f]{10}$")      # 기대한 상태(그 단계의 출발 상태)
    action_id: Optional[str] = Field(None, pattern=r"^a_[0-9a-f]{10}$")
    verdict: Optional[Literal["same", "uncertain", "different", "none", "alternative", "lost"]] = None
    score: Optional[float] = None
    ground_via: Optional[Literal["role_name", "css", "xpath", "slot", "llm"]] = None
    recovered: Optional[bool] = None
    replans: Optional[int] = Field(None, ge=0, le=1000)


class DriftReq(DriftFields):
    """POST /telemetry/drift 본문. 세션 토큰이 있어야 한다."""
    token: str = Field(max_length=200)


class DriftEvent(DriftFields):
    """drift_events 한 행. site/version_id/session_id는 서버가 세션에서 채운다."""
    site: str = Field(pattern=ID)
    version_id: str = Field(pattern=ID)
    session_id: Optional[str] = Field(None, pattern=ID)


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(DRIFT_DDL)


def insert(conn: sqlite3.Connection, ev: DriftEvent, ts: Optional[datetime] = None) -> int:
    d = ev.model_dump()
    d["recovered"] = None if d["recovered"] is None else int(d["recovered"])
    d["ts"] = (ts or datetime.now(timezone.utc)).isoformat()
    cur = conn.execute(f"INSERT INTO drift_events ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))
    return cur.lastrowid


def aggregate(conn: sqlite3.Connection, site: str, window_days: Optional[float] = None) -> dict:
    """버전별: 이벤트 수, 종류별 수, drift가 난 세션 수, 그 버전의 안내 세션 수(sessions 표), 지점(hot spot) 목록.
    지점 = (state_id, action_id, kind)별 이벤트 수와 서로 다른 세션 수."""
    if not conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='drift_events'").fetchone():
        return {}                      # 읽기 전용: 표가 없으면 만들지 않고 빈 결과
    since = ((datetime.now(timezone.utc) - timedelta(days=window_days)).isoformat() if window_days else "")
    q = "SELECT version_id, kind, state_id, action_id, session_id, recovered FROM drift_events WHERE site=? AND ts>=?"
    out: dict = {}
    for vid, kind, sid, aid, sess, rec in conn.execute(q, (site, since)):
        v = out.setdefault(vid, {"events": 0, "by_kind": {}, "drift_sessions": set(), "spots": {}})
        v["events"] += 1
        v["by_kind"][kind] = v["by_kind"].get(kind, 0) + 1
        if sess:
            v["drift_sessions"].add(sess)
        sp = v["spots"].setdefault((sid, aid, kind), {"state_id": sid, "action_id": aid, "kind": kind, "events": 0,
                                                       "sessions": set(), "recovered": 0})
        sp["events"] += 1
        sp["recovered"] += bool(rec)
        sp["sessions"].add(sess or f"anon-{sp['events']}")    # 세션 없는 이벤트는 각각 따로 셈
    has_sessions = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone()
    for vid, v in out.items():
        n = conn.execute("SELECT COUNT(*) FROM sessions WHERE site=? AND version_id=? AND started_at>=?",
                         (site, vid, since)).fetchone()[0] if has_sessions else 0
        v["guide_sessions"] = n
        v["drift_sessions"] = len(v["drift_sessions"])
        spots = [{**s, "sessions": len(s["sessions"])} for s in v["spots"].values()]
        v["spots"] = sorted(spots, key=lambda s: (-s["sessions"], -s["events"], s["state_id"] or "", s["action_id"] or ""))
    return out
