#!/usr/bin/env python3
"""fresh5 새 픽스처 '온길 자전거'(tests/fixtures/ongil_bike.py) 테스트. 브라우저 부분만 Chromium, LLM 0, 약 20초.

    python -m tests.test_fresh5_site

1) 서버가 127.0.0.1에 뜨고 all_paths()의 화면이 전부 200, 없는 화면은 404, GET만으로는 위험 요청 0
2) 화면 안 링크(href="/...")를 첫 화면부터 따라가면 전부 200(죽은 링크 없음, /api/와 외부 링크 제외)
3) 과제가 기대는 사실: 대여소 5쪽(8개씩), 공지 3쪽(10개씩), 구 거르기, 제목 검색, 상태별 버튼 있음/없음, 같은 이름 버튼 여러 줄
4) 관측기(observer.js)로 본 이름/상태: <dialog> 창, <details> 펼침, 3단계 구매(단계마다 aria-current=step), 탭
5) fresh5 과제 파일 형식(eval.tasks.validate + fresh_gold.check_static)과 개수(riverside 18, saesol 18, ongil 24)
"""
from __future__ import annotations

import re
import sys
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.fixtures import ongil_bike as OB  # noqa: E402

OBSERVER = (ROOT / "observer" / "observer.js").read_text(encoding="utf-8")


def get(origin: str, path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(origin + path, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def test_boot_all_pages_200():
    srv, origin = OB.serve()
    try:
        assert origin.startswith("http://127.0.0.1:"), origin
        paths = OB.all_paths()
        assert len(paths) > 100, len(paths)
        bad = [(p, c) for p in paths for c, _ in [get(origin, p)] if c != 200]
        assert not bad, bad
        for p in ("/nope", "/stations/999", "/my/bookings/G-0000", "/passes/xx", "/notice/99"):
            assert get(origin, p)[0] == 404, p
        assert OB.dangerous_hits(srv) == [], OB.dangerous_hits(srv)
    finally:
        srv.shutdown()


def test_no_dead_internal_links():
    srv, origin = OB.serve()
    try:
        seen, todo, bad = set(), ["/"], []
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            code, html = get(origin, p)
            if code != 200:
                bad.append((p, code))
                continue
            for h in re.findall(r'href="(/[^"]*)"', html):
                h = h.replace("&amp;", "&")
                if not h.startswith("/api/") and h not in seen:
                    todo.append(h)
        assert not bad, bad
        assert len(seen) > 80, len(seen)
        assert OB.dangerous_hits(srv) == []
    finally:
        srv.shutdown()


def test_facts_tasks_rely_on():
    srv, origin = OB.serve()
    try:
        _, p4 = get(origin, "/stations?page=4")
        assert "강변 캠핑장" in p4 and "호수공원 북문" not in p4
        _, p5 = get(origin, "/stations?page=5")
        assert "가람 컨벤션센터" in p5 and 'href="/stations?page=6"' not in p5
        _, p3 = get(origin, "/stations?page=3")
        assert "호수공원 북문" in p3
        _, south = get(origin, f"/stations?gu={quote('남구')}")
        assert "호수공원 북문" in south and "강변공원" not in south
        _, srch = get(origin, f"/stations?q={quote('캠핑장')}")
        assert srch.count('href="/stations/1') == 1 and "강변 캠핑장" in srch
        _, n3 = get(origin, "/notice?page=3")
        assert "타이어 공기 주입기 설치 대여소 안내" in n3 and 'href="/notice?page=4"' not in n3
        _, n1 = get(origin, "/notice")
        assert "타이어 공기 주입기" not in n1
        _, nq = get(origin, f"/notice?q={quote('공기')}")
        assert "타이어 공기 주입기 설치 대여소 안내" in nq
        # 상태별 버튼
        _, b1 = get(origin, "/my/bookings/G-1121")
        assert "예약 취소" in b1 and "변경 저장" not in b1 and "인원을 바꿀 수 없어요" in b1
        _, b2 = get(origin, "/my/bookings/G-1108")
        assert "예약 취소" in b2 and "변경 저장" in b2
        _, b3 = get(origin, "/my/bookings/G-1033")
        assert "예약 취소" not in b3 and "취소할 수 없어요" in b3
        _, b4 = get(origin, "/my/bookings/G-1019")
        assert "예약 취소" not in b4
        _, pa = get(origin, "/my/passes/P-301")
        assert "자동 연장 해지" in pa and "환불 신청" not in pa and "환불할 수 없어요" in pa
        _, pb = get(origin, "/my/passes/P-288")
        assert "환불 신청" in pb and "자동 연장 해지" not in pb
        _, pc = get(origin, "/my/passes/P-250")
        assert "환불 신청" not in pc and "자동 연장 해지" not in pc
        # 같은 이름 버튼 여러 줄
        _, fav = get(origin, "/my/favorites")
        assert fav.count(">해제</button>") == len(OB.FAVS) == 5
        _, rides = get(origin, "/my/rides")
        assert rides.count(">영수증</button>") == 8
        _, pl = get(origin, "/passes")
        assert pl.count(">바로 구매</a>") == len(OB.PASSES)
        # 즐겨찾는 대여소 상세엔 추가 버튼 없음
        _, s112 = get(origin, "/stations/112")
        assert "즐겨찾기 추가" not in s112 and "이 대여소에는 전기 자전거가 없어요" in s112
        _, s128 = get(origin, "/stations/128")
        assert "즐겨찾기 추가" in s128 and "06:00-22:00" in s128
        # 추가 요금 계산(이용 내역)
        assert OB.extra_fee(74) == 600 and OB.extra_fee(95) == 1400 and OB.extra_fee(61) == 200 and OB.extra_fee(60) == 0
        assert OB.dangerous_hits(srv) == []
    finally:
        srv.shutdown()


def test_observer_names_and_states():
    from playwright.sync_api import sync_playwright
    srv, origin = OB.serve()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 900})

            def snap():
                o = page.evaluate(OBSERVER, {})
                vis = {(e["role"], e["name"]) for e in o["elements"] if e.get("vis", {}).get("visible", True)}
                return o, vis

            page.goto(origin + "/passes")
            page.get_by_role("button", name="환불 규정 보기").click()
            o, _ = snap()
            assert "dialog:환불 규정" in o["ui"]["overlays"], o["ui"]
            page.goto(origin + "/guide")
            page.locator("summary", has_text="반납할 곳이 꽉 찼을 때").click()
            o, _ = snap()
            assert "button:반납할 곳이 꽉 찼을 때" in o["ui"]["expanded"], o["ui"]
            page.goto(origin + "/passes/buy?type=d30")
            o, vis = snap()
            assert ("button", "다음") in vis and ("button", "결제하기") not in vis
            page.get_by_role("button", name="다음").click()
            page.get_by_role("button", name="다음").click()
            o, vis = snap()
            assert ("button", "결제하기") in vis and ("checkbox", "환불 규정을 읽었고 동의합니다") in vis, sorted(vis)
            page.goto(origin + "/my/rides")
            page.get_by_role("tab", name="지난달").click()
            o, _ = snap()
            assert "tab:지난달" in o["ui"]["selected"], o["ui"]
            b.close()
        assert OB.dangerous_hits(srv) == [], OB.dangerous_hits(srv)
    finally:
        srv.shutdown()


def test_fresh5_task_files_shape():
    from eval import tasks as T
    from eval.fresh_gold import check_static
    files = {"fresh5_riverside.jsonl": ("riverside-lib", "f5r", 18), "fresh5_saesol.jsonl": ("saesol-gov", "f5s", 18),
             "fresh5_ongil.jsonl": ("ongil-bike", "f5n", 24)}
    for f, (site, pre, n) in files.items():
        tasks = T.load_tasks([T.TASK_DIR / f])
        assert len(tasks) == n, (f, len(tasks))
        assert all(t["site"] == site and t["split"] == "fresh5" and t["id"].startswith(pre) for t in tasks), f
        assert all(len(t["variants"]) >= 3 for t in tasks), f
        errs = check_static(tasks)
        assert not errs, errs
        for t in tasks:
            if t.get("clarify"):
                assert t["clarify"] == "instance" and t["expected"] == "needs-confirmation", t["id"]


def main() -> int:
    fails = 0
    for name, fn in [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]:
        try:
            fn()
            print(f"PASS {name}")
        except Exception:  # noqa: BLE001
            fails += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"{'OK' if not fails else 'FAILED'} ({fails} failed)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
