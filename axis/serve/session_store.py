"""(선택) 안내 세션을 디스크에 써 두고 재시작 때 되살린다. 번들은 기본으로 켠다(axis/bundle, docs/server-bundle.md §5).

    Sessions(..., store=SessionStore(path))   # 바뀔 때마다 한 행 덮어쓰기(write-through), 끝/만료면 지움
    sessions.restore(lambda site, vid: live_maps.version(site, vid))

왜: 세션 토큰 키를 파일에 두면(AXIS_SESSION_KEY_FILE) 재시작 뒤에도 옛 토큰의 서명은 맞지만, 세션 내용이 메모리에만 있으면
결국 401이다. 그래서 내용도 같이 남긴다. 세션이 쓰던 지도 버전(version_id)도 남겨서 되살린 세션은 같은 버전으로 끝까지 간다.

저장하는 것: Guide의 칸(경로 plan과 locator, 단계/확인 상태, 후보 목록, 요청문 query, 고른 행 이름 picked). 요청문과 고른 행 이름은
위젯이 페이지를 옮긴 뒤 화면에 다시 보여 줘야 해서 뺄 수 없다 — 세션이 끝나거나(/session/end) 유휴 만료되면 행을 지운다.
저장하지 않는 것: 확인 nonce(짧게 사는 1회용. 되살린 세션은 확인 창을 다시 띄우면 새 nonce를 받음), 토큰/키.
파일은 0600으로 만든다. axis.db(기록)와 다른 파일이다(기록 보존 정책과 따로 지우려고).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from axis.serve.session import Guide

DDL = """CREATE TABLE IF NOT EXISTS live_sessions (
  sid TEXT PRIMARY KEY, site TEXT NOT NULL, version_id TEXT, seen_wall REAL NOT NULL, data TEXT NOT NULL)"""


def to_data(g: "Guide") -> dict:
    return {"sid": g.sid, "site": g.site, "query": g.query, "lang": g.lang, "result": g.result, "plan": g.plan,
            "rev": g.rev, "phase": g.phase, "pos": g.pos, "filled": sorted(g.filled), "picked": g.picked,
            "confirmed": sorted([list(x) for x in g.confirmed]), "replans": g.replans, "replan_from": [[k, v] for k, v in g.replan_from.items()],
            "stuck": [[*k, v] for k, v in g.stuck.items()], "looped": g.looped, "checks": g.checks, "live": g.live}


def from_data(d: dict, **extra) -> "Guide":
    from axis.serve.session import Guide
    return Guide(sid=d["sid"], site=d["site"], query=d["query"], lang=d["lang"], result=d["result"], plan=d["plan"],
                 rev=d["rev"], phase=d["phase"], pos=d["pos"], filled=set(d["filled"]), picked=d["picked"],
                 confirmed={tuple(x) for x in d["confirmed"]}, replans=d["replans"], replan_from={k: v for k, v in d["replan_from"]},
                 stuck={tuple(x[:3]): x[3] for x in d["stuck"]}, looped=d["looped"], checks=d["checks"], live=d.get("live") or {}, **extra)


class SessionStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA secure_delete=ON")       # 지운 세션 행(요청문)이 빈 페이지에 남지 않게(리뷰 L2)   # WAL에서는 손상 없이 마지막 쓰기만 잃을 수 있음(세션 한 단계, 괜찮음)
        self.conn.execute(DDL)
        self.conn.commit()
        self.lock = threading.Lock()

    def save(self, g: "Guide", seen_wall: Optional[float] = None) -> None:
        vid = (g.result or {}).get("version_id")
        data = json.dumps(to_data(g), ensure_ascii=False)
        with self.lock, self.conn:
            self.conn.execute("INSERT OR REPLACE INTO live_sessions (sid, site, version_id, seen_wall, data) VALUES (?,?,?,?,?)",
                              (g.sid, g.site, vid, seen_wall or time.time(), data))

    def delete(self, sid: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM live_sessions WHERE sid=?", (sid,))

    def load(self, idle_ttl: float, resolve: Callable[[str, str], object]) -> tuple[list[tuple["Guide", float]], int]:
        """살아 있는 행 -> [(Guide, seen_wall)], 버린 수. 유휴 만료, 지도 버전을 못 찾음, 모양이 깨진 행은 지운다."""
        now = time.time()
        with self.lock:
            rows = self.conn.execute("SELECT sid, site, version_id, seen_wall, data FROM live_sessions").fetchall()
        out, dropped = [], []
        for sid, site, vid, seen_wall, data in rows:
            sm = resolve(site, vid) if vid else None
            if now - seen_wall > idle_ttl or sm is None:
                dropped.append(sid)
                continue
            try:
                out.append((from_data(json.loads(data), sm=sm), seen_wall))
            except Exception:  # noqa: BLE001 - 예전 모양 등
                dropped.append(sid)
        for sid in dropped:
            self.delete(sid)
        return out, len(dropped)

    def prune(self, idle_ttl: float) -> int:
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM live_sessions WHERE seen_wall < ?", (time.time() - idle_ttl,)).rowcount

    def count(self) -> int:
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM live_sessions").fetchone()[0]

    def close(self) -> None:
        self.conn.close()
