"""axis.db (SQLite): sessions + step_events. DDL과 insert는 models 것을 그대로 쓴다.

step_idx는 세션 안 이벤트 순번(검증/하이라이트 한 번 = 한 행)이다. 경로상 몇 번째 단계인지는 note JSON의 plan_step.

기록 정책(store_text, docs/server-bundle.md §6): True(기본, 평가/데모 서버 예전 동작)면 그대로 쓴다.
False(번들 기본)면 사람이 쓴 글을 안 남긴다: sessions.query는 빈 문자열, note는 아래 NOTE_KEYS 칸 중 숫자/참거짓/짧은 토큰
(영문 소문자·숫자·_-.: 40자까지)만 남긴다. 요청문, 요소 이름, URL, 오류 문구는 그래서 안 남는다. 세션/이벤트 행은 ID·열거값·숫자뿐.
prune(days): 보존 기간이 지난 sessions/step_events/drift_events 행 지우기.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from axis.build._paths import models as M


# store_text=False일 때 note에 남기는 칸(위젯 note: plan_step, n_steps, reason, decision / 서버 note: event, n_candidates, chosen,
# n_steps, from_entry). 값은 숫자/참거짓/None/짧은 토큰만
NOTE_KEYS = ("event", "plan_step", "n_steps", "reason", "decision", "n_candidates", "chosen", "from_entry")
TOKEN = re.compile(r"^[a-z0-9_.:-]{0,40}$")


def scrub_note(note: Optional[dict]) -> Optional[dict]:
    if not note:
        return note
    out = {}
    for k in NOTE_KEYS:
        v = note.get(k)
        if v is None or isinstance(v, (bool, int, float)) or (isinstance(v, str) and TOKEN.match(v)):
            if k in note:
                out[k] = v
    return out


class EventLog:
    def __init__(self, path: Path, store_text: bool = True):
        self.path = Path(path)
        self.store_text = store_text
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.executescript(M.STEP_EVENTS_DDL)
        self.lock = threading.Lock()

    def has_session(self, sid: str) -> bool:
        with self.lock:
            return self.conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (sid,)).fetchone() is not None

    def session(self, s: M.GuideSession) -> None:
        if not self.store_text:
            s = s.model_copy(update={"query": ""})
        with self.lock, self.conn:
            if not self.conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (s.session_id,)).fetchone():
                M.insert_session(self.conn, s)

    def update_goal(self, sid: str, label_id, state_id, action_id, rank: int) -> None:
        """후보를 바꿔 고르면(/session/choose) 세션 행의 목표/순위도 바꾼다(예전엔 처음 자동 선택값이 남았음)."""
        with self.lock, self.conn:
            self.conn.execute("UPDATE sessions SET goal_label_id=?, goal_state_id=?, goal_action_id=?, goal_rank=? "
                              "WHERE session_id=?", (label_id, state_id, action_id, rank, sid))

    def step(self, sid: str, fields: dict, note: Optional[dict] = None) -> int:
        if not self.store_text:
            note = scrub_note(note)
        with self.lock, self.conn:
            idx = self.conn.execute("SELECT COALESCE(MAX(step_idx)+1, 0) FROM step_events WHERE session_id=?",
                                    (sid,)).fetchone()[0]
            ev = M.StepEvent(session_id=sid, step_idx=idx, ts=M.utcnow(),
                             note=json.dumps(note, ensure_ascii=False) if note else "", **fields)
            M.insert_step_event(self.conn, ev)
            return idx

    def writable(self) -> bool:
        """/readyz용: DB에 실제로 쓸 수 있나(작은 표 한 행 덮어쓰기)."""
        try:
            with self.lock, self.conn:
                self.conn.execute("CREATE TABLE IF NOT EXISTS _ready (k INTEGER PRIMARY KEY, ts TEXT)")
                self.conn.execute("INSERT OR REPLACE INTO _ready (k, ts) VALUES (1, ?)", (M.utcnow().isoformat(),))
            return True
        except sqlite3.Error:
            return False

    def close(self) -> None:
        self.conn.close()


def prune(conn: sqlite3.Connection, days: float) -> dict:
    """보존 기간(days)보다 오래된 행 지우기. sessions는 started_at, step_events는 그 세션을 따라, drift_events는 ts 기준.
    -> 지운 행 수. 표가 없으면 0(만들지 않음)."""
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    out = {"sessions": 0, "step_events": 0, "drift_events": 0}
    with conn:
        if "sessions" in have:
            old = "SELECT session_id FROM sessions WHERE started_at < ?"
            if "step_events" in have:
                out["step_events"] = conn.execute(f"DELETE FROM step_events WHERE session_id IN ({old})", (cut,)).rowcount
            out["sessions"] = conn.execute("DELETE FROM sessions WHERE started_at < ?", (cut,)).rowcount
        if "drift_events" in have:
            out["drift_events"] = conn.execute("DELETE FROM drift_events WHERE ts < ?", (cut,)).rowcount
    return out
