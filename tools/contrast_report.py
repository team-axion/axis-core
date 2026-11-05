"""데모 색 조합의 WCAG 2.x 대비 (tests/fixtures/mini_admin.css, widget/axis-widget.js, demo/index.html).

    python tools/contrast_report.py          # AA 미달이 있으면 exit 1

기준: 일반 글자 4.5, 큰 글자(24px 이상 또는 18.66px 이상 굵게) 3.0, UI 경계/포커스/아이콘 3.0(1.4.11).
반투명 배경은 아래 배경에 합성해서 잰다. 쌍은 CSS에서 손으로 옮겨 적은 것이다(파일을 파싱하지 않음).
"""
from __future__ import annotations

import sys

NEED = {"text": 4.5, "large": 3.0, "ui": 3.0}

# (영역, 설명, 글자/전경, 배경, 종류)
PAIRS = [
    # ── mini_admin 픽스처 ──
    ("fixture", "본문 글자 / 페이지 배경", "#17202c", "#f3f5f8", "text"),
    ("fixture", "본문 글자 / 카드", "#17202c", "#ffffff", "text"),
    ("fixture", "보조 글자(muted) / 카드", "#535d6c", "#ffffff", "text"),
    ("fixture", "보조 글자 / 페이지 배경", "#535d6c", "#f3f5f8", "text"),
    ("fixture", "보조 글자 / 줄무늬 행", "#535d6c", "#f9fafb", "text"),
    ("fixture", "링크(accent-ink) / 카드", "#0b5f58", "#ffffff", "text"),
    ("fixture", "링크 / 줄무늬 행", "#0b5f58", "#f9fafb", "text"),
    ("fixture", "링크 / 행 hover(accent-soft)", "#0b5f58", "#e7f5f2", "text"),
    ("fixture", "선택된 탭 / 페이지 배경", "#0b5f58", "#f3f5f8", "text"),
    ("fixture", "선택 안 된 탭 / 페이지 배경", "#535d6c", "#f3f5f8", "text"),
    ("fixture", "상단 메뉴 글자 / 상단 바", "#d0d5dd", "#101828", "text"),
    ("fixture", "브랜드 글자 / 상단 바", "#ffffff", "#101828", "text"),
    ("fixture", "검색 입력 글자 / 입력칸", "#f9fafb", "#1d2939", "text"),
    ("fixture", "검색 placeholder / 입력칸", "#98a2b3", "#1d2939", "text"),
    ("fixture", "Search 버튼 / accent", "#ffffff", "#0f766e", "text"),
    ("fixture", "Account 버튼 글자 / 상단 바 위 6% 흰색", "#ffffff", ("#ffffff", 0.06, "#101828"), "text"),
    ("fixture", "주 버튼(Save, Close) / accent", "#ffffff", "#0f766e", "text"),
    ("fixture", "주 버튼 hover", "#ffffff", "#0c5f58", "text"),
    ("fixture", "보조 버튼 글자 / 흰 버튼", "#17202c", "#ffffff", "text"),
    ("fixture", "위험 외곽 버튼 글자(Delete, Clear notes)", "#b42318", "#ffffff", "text"),
    ("fixture", "위험 버튼(Confirm cancel) 글자", "#ffffff", "#b42318", "text"),
    ("fixture", "위험 버튼 hover", "#ffffff", "#912018", "text"),
    ("fixture", "Log out 메뉴 글자", "#b42318", "#ffffff", "text"),
    ("fixture", "상태 메시지(done) / 초록 배지", "#05603a", "#ecfdf3", "text"),
    ("fixture", "바닥글 링크 / 흰 바닥", "#535d6c", "#ffffff", "text"),
    ("fixture", "대시보드 KPI(30px 굵게)", "#17202c", "#ffffff", "large"),
    ("fixture", "포커스 테두리 accent / 페이지 배경", "#0f766e", "#f3f5f8", "ui"),
    ("fixture", "포커스 테두리 accent / 카드", "#0f766e", "#ffffff", "ui"),
    ("fixture", "상단 바 포커스 테두리", "#5eead4", "#101828", "ui"),
    ("fixture", "입력칸 테두리(설정 폼) / 카드", "#8a94a6", "#ffffff", "ui"),
    ("fixture", "보조 버튼 테두리 / 카드", "#8a94a6", "#ffffff", "ui"),
    ("fixture", "위험 외곽 버튼 테두리 / 카드", "#d1453b", "#ffffff", "ui"),
    ("fixture", "체크박스(accent) / 흰 대화상자", "#0f766e", "#ffffff", "ui"),
    ("fixture", "행 끝 화살표 아이콘 / 카드", "#8a94a6", "#ffffff", "ui"),
    # ── 위젯 ──
    ("widget", "패널 본문 / 흰 패널", "#0f172a", "#ffffff", "text"),
    ("widget", "패널 제목(20px 굵게) / 파란 머리", "#ffffff", "#1d4ed8", "text"),
    ("widget", "닫기 버튼 / 파란 머리 위 14% 흰색", "#ffffff", ("#ffffff", 0.14, "#1d4ed8"), "text"),
    ("widget", "라벨 / 흰 패널", "#334155", "#ffffff", "text"),
    ("widget", "입력 placeholder", "#64748b", "#ffffff", "text"),
    ("widget", "주 버튼(찾기, 안내 시작) / 파랑", "#ffffff", "#1d4ed8", "text"),
    ("widget", "주 버튼 hover", "#ffffff", "#1e40af", "text"),
    ("widget", "보조 버튼 글자", "#0f172a", "#ffffff", "text"),
    ("widget", "후보 보조줄(sub)", "#475569", "#ffffff", "text"),
    ("widget", "후보 카드 테두리 / 흰 패널", "#8492a6", "#ffffff", "ui"),
    ("widget", "선택된 후보 보조줄 / 연파랑", "#475569", "#eff4ff", "text"),
    ("widget", "단계 번호 / 파란 원", "#ffffff", "#1d4ed8", "text"),
    ("widget", "마지막 단계 번호 / 빨간 원", "#ffffff", "#b91c1c", "text"),
    ("widget", "'되돌릴 수 없음' 배지", "#ffffff", "#b91c1c", "text"),
    ("widget", "'확인 필요/결과 모름' 배지", "#78350f", "#fef3c7", "text"),
    ("widget", "마지막 단계 주의 상자", "#7f1d1d", "#fef2f2", "text"),
    ("widget", "무결성 안내(note)", "#713f12", "#fffbeb", "text"),
    ("widget", "막대: 단계 수", "#334155", "#ffffff", "text"),
    ("widget", "막대: 초록 메시지", "#14532d", "#f0fdf4", "text"),
    ("widget", "막대: 노랑 메시지", "#713f12", "#fefce8", "text"),
    ("widget", "막대: 빨강 메시지", "#7f1d1d", "#fef2f2", "text"),
    ("widget", "'시작 화면으로 가기' 링크 버튼", "#1d4ed8", "#ffffff", "text"),
    ("widget", "말풍선 / 남색", "#ffffff", "#0f172a", "text"),
    ("widget", "위험 단계 말풍선 / 진한 빨강", "#ffffff", "#7f1d1d", "text"),
    ("widget", "확인 창 제목 / 흰색", "#991b1b", "#ffffff", "text"),
    ("widget", "확인 창 체크 라벨 / 연빨강", "#7f1d1d", "#fef2f2", "text"),
    ("widget", "확인 창 '버튼 위치 보기' / 빨강", "#ffffff", "#b91c1c", "text"),
    ("widget", "작은 안내(small)", "#475569", "#ffffff", "text"),
    ("widget", "꺼진 버튼 글자(비활성은 1.4.3 예외지만 맞춤)", "#475569", "#eef1f5", "text"),
    ("widget", "도움 FAB 글자 / 파랑", "#ffffff", "#1d4ed8", "text"),
    ("widget", "FAB 파랑 / 밝은 페이지", "#1d4ed8", "#f3f5f8", "ui"),
    ("widget", "도움 FAB hover 글자 / 진한 파랑", "#ffffff", "#1e40af", "text"),
    ("widget", "도움 FAB 열림(aria-expanded) 글자 / 남색", "#ffffff", "#1e3a8a", "text"),
    ("widget", "FAB 파랑 / 흰 페이지", "#1d4ed8", "#ffffff", "ui"),
    ("widget", "FAB 흰 테두리 / 어두운 상단 바", "#ffffff", "#101828", "ui"),
    ("widget", "'길을 모르겠어요'·'입력을 마쳤어요' 보조 버튼 / 흰 막대", "#0f172a", "#ffffff", "text"),
    ("widget", "FAB 흰 테두리 / 어두운 페이지", "#ffffff", "#0b1220", "ui"),
    ("widget", "테두리(ring) 파랑 / 흰 페이지", "#1d4ed8", "#ffffff", "ui"),
    ("widget", "테두리 흰 띠 / 어두운 상단 바", "#ffffff", "#101828", "ui"),
    ("widget", "테두리 바깥 남색 / 흰 페이지", "#1e3a8a", "#ffffff", "ui"),
    ("widget", "위험 테두리 빨강 / 흰 페이지", "#dc2626", "#ffffff", "ui"),
    ("widget", "위험 테두리 바깥 / 흰 페이지", "#7f1d1d", "#ffffff", "ui"),
    ("widget", "포커스 테두리 / 흰 패널", "#c2410c", "#ffffff", "ui"),
    ("widget", "포커스 테두리 / 밝은 페이지(FAB)", "#c2410c", "#f3f5f8", "ui"),
    ("widget", "포커스 테두리 / 어두운 페이지(FAB)", "#c2410c", "#0b1220", "ui"),
    ("widget", "포커스 테두리(파란 머리 안) / 파랑", "#ffffff", "#1d4ed8", "ui"),
    ("widget", "입력칸 테두리 / 흰 패널", "#64748b", "#ffffff", "ui"),
    ("widget", "보조 버튼 테두리 / 흰 패널", "#8492a6", "#ffffff", "ui"),
    ("widget", "신호등 점 초록 / 흰 막대", "#16a34a", "#ffffff", "ui"),
    ("widget", "신호등 점 노랑 / 흰 막대", "#a16207", "#ffffff", "ui"),
    ("widget", "신호등 점 빨강 / 흰 막대", "#dc2626", "#ffffff", "ui"),
    # ── 시작 페이지(어두움) ──
    ("landing", "본문 / 배경", "#eef2f8", "#0b1220", "text"),
    ("landing", "보조 글자 / 배경", "#a9b4c6", "#0b1220", "text"),
    ("landing", "보조 글자 / 카드", "#a9b4c6", "#131d33", "text"),
    ("landing", "링크 / 배경", "#7aa7ff", "#0b1220", "text"),
    ("landing", "주 버튼 / 파랑", "#ffffff", "#2563eb", "text"),
    ("landing", "주의 상자 글자 / 배경 위 8% 주황", "#fde68a", ("#f59e0b", 0.08, "#0b1220"), "text"),
    ("landing", "코드 글자 / 코드 상자", "#dbe6ff", "#070d18", "text"),
    ("landing", "단계 번호 / 파란 원", "#ffffff", "#2563eb", "text"),
    ("landing", "단계 번호 / 빨간 원", "#ffffff", "#dc2626", "text"),
]


def rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def over(spec) -> tuple[float, float, float]:
    if isinstance(spec, str):
        return rgb(spec)
    top, a, under = spec
    t, u = rgb(top), rgb(under)
    return tuple(a * t[i] + (1 - a) * u[i] for i in range(3))


def lum(c) -> float:
    f = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def ratio(a, b) -> float:
    la, lb = sorted((lum(over(a)), lum(over(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def main():
    bad = []
    area = None
    for ar, desc, fg, bg, kind in PAIRS:
        if ar != area:
            print(f"\n[{ar}]")
            area = ar
        r = ratio(fg, bg)
        ok = r >= NEED[kind]
        bgs = bg if isinstance(bg, str) else f"{bg[0]}@{int(bg[1] * 100)}%/{bg[2]}"
        print(f"  {'PASS' if ok else 'FAIL'} {r:5.2f}:1 (≥{NEED[kind]}, {kind:5}) {fg} on {bgs:22} {desc}")
        if not ok:
            bad.append((ar, desc, round(r, 2)))
    print(f"\n{len(PAIRS)}쌍 중 AA 미달 {len(bad)}개", bad if bad else "")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
