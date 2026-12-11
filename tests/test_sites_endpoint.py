#!/usr/bin/env python3
"""GET /sites: 범용 확장이 쓰는 '출처 -> 지도' 목록. LLM 0, 브라우저 없음.

    python -m tests.test_sites_endpoint
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from axis.build._paths import ROOT
from axis.serve.app import create_app


def test_sites() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="axis-sites-"))
    app = create_app(ROOT / "maps", tmp / "a.db", reload_s=0)
    with TestClient(app) as c:
        r = c.get("/sites")
        assert r.status_code == 200, r.text
        rows = r.json()["sites"]
        assert rows, "지도가 하나도 없음"
        assert [x["site"] for x in rows] == sorted(x["site"] for x in rows)
        by = {x["site"]: x for x in rows}
        for x in rows:
            u = urlsplit(x["origin"])
            assert u.scheme in ("http", "https") and u.netloc and not u.path, x   # 출처만(경로 없음)
            assert set(x) == {"site", "origin", "version_id"}, x                   # 통계/경로 등은 안 줌
        assert by["datago"]["origin"] == "https://www.data.go.kr", by["datago"]
        assert by["mini-admin"]["origin"] == "http://127.0.0.1:8000", by["mini-admin"]
        # /maps와 같은 ACTIVE 버전
        assert {k: v["version_id"] for k, v in c.get("/maps").json().items()} == {x["site"]: x["version_id"] for x in rows}


if __name__ == "__main__":
    test_sites()
    print("ok")
