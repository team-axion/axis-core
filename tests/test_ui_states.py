#!/usr/bin/env python3
"""
UI 상태 판정 검증 — 같은 화면의 콘텐츠만 바뀐 경우는 same, 모달·메뉴·폴더·로그인·빈 목록은 different.
(legacy/tests/run_tests.py를 axis.normalize.locate.compare_states로 이관)

    python -m tests.test_ui_states       (AXIS 폴더에서)
"""
from __future__ import annotations

import asyncio
import http.server
import os
import sys
import tempfile
import threading
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from playwright.async_api import async_playwright  # noqa: E402

from axis.crawl.capture import dump_page, new_context  # noqa: E402
from axis.normalize.locate import compare_states  # noqa: E402
from axis.normalize.page import normalize_page  # noqa: E402
from tests.fixtures.ui_pages import generate  # noqa: E402

EXPECT = [  # (a, b, 기대 판정, 설명)
    ("inbox_a", "inbox_b", "same", "메일 내용·개수·시각·광고만 다름"),
    ("inbox_a", "inbox_c", "same", "메일 2개뿐인 받은메일함"),
    ("home_a", "home_b", "same", "추천 영상 목록만 다름"),
    ("watch_a", "watch_b", "same", "다른 영상의 시청 페이지"),
    ("inbox_a", "inbox_modal", "different", "환경설정 모달 열림"),
    ("inbox_a", "inbox_menu", "different", "계정 메뉴 펼침"),
    ("inbox_a", "sent", "different", "보낸메일함으로 이동"),
    ("inbox_a", "login", "different", "로그아웃 상태 로그인 페이지"),
    ("inbox_a", "inbox_empty", "different", "빈 받은메일함"),
    ("home_a", "watch_a", "different", "홈 vs 시청 페이지"),
]


def main():
    with tempfile.TemporaryDirectory() as td:
        names = [n[:-5] for n in generate(td)]

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=td))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{srv.server_address[1]}"

        async def grab():
            async with async_playwright() as pw:
                br = await pw.chromium.launch()
                ctx = await new_context(br, block=True)
                res = {}
                for n in names:
                    res[n] = normalize_page(await dump_page(ctx, f"{origin}/{n}.html", 0.1, 15000, 1.0))
                await br.close()
                return res
        norms = asyncio.run(grab())
        srv.shutdown()

    ok = 0
    for a, b, exp, why in EXPECT:
        r = compare_states(norms[a], norms[b])
        passed = r["verdict"] == exp
        ok += passed
        extra = f"score={r['score']}" if "score" in r else "; ".join(r.get("detail", []))[:90]
        print(f"[{'PASS' if passed else 'FAIL'}] {a} vs {b}: {r['verdict']} (기대 {exp}) — {why} | {r['by']} {extra}")
    print(f"\n{ok}/{len(EXPECT)} passed")
    return 0 if ok == len(EXPECT) else 1


if __name__ == "__main__":
    sys.exit(main())
