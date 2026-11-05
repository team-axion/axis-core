"""axis.db (SQLite): sessions + step_events. DDL과 insert는 models 것을 그대로 쓴다.

step_idx는 세션 안 이벤트 순번(검증/하이라이트 한 번 = 한 행)이다. 경로상 몇 번째 단계인지는 note JSON의 plan_step.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from axis.build._paths import models as M


class EventLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.executescript(M.STEP_EVENTS_DDL)
        self.lock = threading.Lock()

    def has_session(self, sid: str) -> bool:
        with self.lock:
            return self.conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (sid,)).fetchone() is not None

    def session(self, s: M.GuideSession) -> None:
        with self.lock, self.conn:
            if not self.conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (s.session_id,)).fetchone():
                M.insert_session(self.conn, s)

    def update_goal(self, sid: str, label_id, state_id, action_id, rank: int) -> None:
        """후보를 바꿔 고르면(/session/choose) 세션 행의 목표/순위도 바꾼다(예전엔 처음 자동 선택값이 남았음)."""
        with self.lock, self.conn:
            self.conn.execute("UPDATE sessions SET goal_label_id=?, goal_state_id=?, goal_action_id=?, goal_rank=? "
                              "WHERE session_id=?", (label_id, state_id, action_id, rank, sid))

    def step(self, sid: str, fields: dict, note: Optional[dict] = None) -> int:
        with self.lock, self.conn:
            idx = self.conn.execute("SELECT COALESCE(MAX(step_idx)+1, 0) FROM step_events WHERE session_id=?",
                                    (sid,)).fetchone()[0]
            ev = M.StepEvent(session_id=sid, step_idx=idx, ts=M.utcnow(),
                             note=json.dumps(note, ensure_ascii=False) if note else "", **fields)
            M.insert_step_event(self.conn, ev)
            return idx

    def close(self) -> None:
        self.conn.close()
