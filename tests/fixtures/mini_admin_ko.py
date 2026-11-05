"""mini_admin의 한국어 UI 판(평가 extra split: "UI가 영어라 LLM에 유리하다"는 위협 확인용). mini_admin.py는 그대로 두고
응답 HTML의 보이는 글자(글자 노드 전체가 사전/규칙에 맞을 때만, <title> 포함)와 aria-label/placeholder만 바꾼다.
URL, id, 스크립트 동작, 위험 요청(POST /api/*, /logout)은 원본과 같다. 스크립트가 쓰는 글자('done', confirm() 문구)와 select 옵션
(UTC 등)은 영어로 남는다.

    python -m tests.fixtures.mini_admin_ko --port 8002
"""
from __future__ import annotations

import http.server
import re
import threading

from tests.fixtures import mini_admin

PRODUCTS = {"Widget": "위젯", "Gadget": "가젯", "Gizmo": "기즈모", "Doohickey": "두히키", "Sprocket": "스프로킷",
            "Bolt": "볼트", "Nut": "너트", "Washer": "와셔", "Bracket": "브래킷", "Hinge": "경첩"}
# 글자 노드(앞뒤 공백 뺀 전체)가 이것과 같을 때만 바꾼다. 평가 과제 변환(eval/ko_tasks.py)도 이 사전을 쓴다
TEXT = {
    "Mini Admin": "미니 관리자", "Dashboard": "대시보드", "Orders": "주문", "Search": "검색", "Settings": "설정",
    "Help": "도움말", "Account": "계정", "Profile": "프로필", "Log out": "로그아웃", "About": "소개", "Docs": "문서",
    "Status page": "상태 페이지", "Overview": "개요", "Activity": "활동", "Find widgets": "위젯 찾기",
    "Open filters": "필터 열기", "Filters": "필터", "Close": "닫기", "Recommended": "추천", "Back to orders": "주문 목록으로",
    "Print": "인쇄", "Archive": "보관", "Delete": "삭제", "Confirm cancel": "취소 확정", "Save changes": "변경 사항 저장",
    "Clear notes": "메모 지우기", "Display name": "표시 이름", "Email": "이메일", "Timezone": "시간대",
    "Only open orders": "열린 주문만", "12 open orders.": "열린 주문 12건.", "No recent activity.": "최근 활동이 없어요.",
    "Ask the admin.": "관리자에게 문의하세요.", "Type an order number or product in the search box.":
    "검색칸에 주문 번호나 상품 이름을 넣으세요.", "Mini Admin test site.": "미니 관리자 테스트 사이트.",
    "Your profile.": "내 프로필.", "All systems normal.": "모든 시스템 정상.", "Status": "상태",
    **PRODUCTS,
}
ATTR = {"Main": "주 메뉴", "Search orders": "주문 검색", "Order or product": "주문 번호 또는 상품", "Account": "계정",
        "Dashboard views": "대시보드 보기", "Filters": "필터", "Recommended": "추천", "Results": "검색 결과",
        "Pagination": "페이지", "Profile settings": "프로필 설정"}
_P = "|".join(PRODUCTS)
RULES = [(re.compile(rf"Order (\d+) - ({_P})"), lambda m: f"주문 {m[1]} - {PRODUCTS[m[2]]}"),
         (re.compile(r"Order (\d+)"), lambda m: f"주문 {m[1]}"),
         (re.compile(rf"({_P}) x 1"), lambda m: f"{PRODUCTS[m[1]]} 1개"),
         (re.compile(r"Results for (.+)"), lambda m: f"{m[1]} 검색 결과")]


def tr_text(s: str) -> str:
    t = s.strip()
    if not t:
        return s
    if " - " in t and t.endswith("Mini Admin"):                      # <title>X - Mini Admin</title>
        head = t[: -len(" - Mini Admin")]
        return s.replace(t, f"{tr_text(head)} - {TEXT['Mini Admin']}")
    if t in TEXT:
        return s.replace(t, TEXT[t])
    for rx, f in RULES:
        m = rx.fullmatch(t)
        if m:
            return s.replace(t, f(m))
    return s


_node = re.compile(r">([^<>]+)<")
_attr = re.compile(r'(aria-label|placeholder)="([^"]*)"')
_script = re.compile(r"(<script.*?</script>|<style.*?</style>)", re.S)


def translate(html: str) -> str:
    parts = _script.split(html)          # 스크립트/스타일 안은 안 건드림
    for i in range(0, len(parts), 2):
        p = _node.sub(lambda m: ">" + tr_text(m[1]) + "<", parts[i])
        parts[i] = _attr.sub(lambda m: f'{m[1]}="{ATTR.get(m[2], m[2])}"', p).replace('<html lang="en">', '<html lang="ko">')
    return "".join(parts)


class Ko(mini_admin.H):
    def _send(self, code, html, headers=None):
        return super()._send(code, translate(html) if html else html, headers)


def serve(port: int = 0, inject: str = ""):
    """mini_admin.serve와 같은 모양: (server, origin), srv.hits."""
    hits: list = []
    handler = type("MiniAdminKo", (Ko,), {"hits": hits, "inject": inject})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.handler, srv.hits = handler, hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    s, o = serve(a.port)
    print(o, flush=True)
    threading.Event().wait()
