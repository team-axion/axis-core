"""위험 판정: 라벨 regex(누르기 전) + 관측된 non-GET 요청/확인 다이얼로그(누른 뒤).

빌더는 regex에 걸린 요소를 절대 누르지 않는다. 걸리지 않았는데 눌러 보니 non-GET이 나가면(브라우저 라우트에서 막음)
그 행동은 irreversible=yes, 같은 role+이름 요소는 그 뒤로 안 누른다.
"""
from __future__ import annotations

import re
from typing import Iterable

from ._paths import models

M = models

# 기본 파괴/비가역 패턴 (한국어 + 영어). --block-regex로 더할 수 있다(더한 패턴은 강한 패턴으로 취급).
# 오탐 = 안 누름 = 안전이지만, 실사이트 보정(2026-10-29, 7개 사이트)에서 약한 단어(확인/pay/submit/결제…)가 안내 링크·
# 홍보 문장·FAQ 질문 속에서 걸려 무해한 이동을 막는 경우가 대부분이었다. 그래서 둘로 나눈다.
#   강한 패턴: 이름 어디에 있든 막음.
#   약한 패턴: 이름이 WEAK_MAX_LEN자 이하(명령형 버튼/링크)일 때만 막음. '확인'은 대화상자 OK와 구별이 안 돼 OK_MAX_LEN자 이하.
# 실제 커밋 지점(폼 POST, XHR POST)은 이름과 상관없이 non-GET 차단이 막는다.
STRONG_PATTERNS = [
    r"삭제", r"제거", r"탈퇴", r"취소\s*확정", r"주문\s*취소", r"예약\s*취소", r"주문하기", r"로그아웃", r"송금", r"이체", r"해지",
    r"환불", r"비우기", r"구독\s*취소",
    r"\bdelete\b", r"\bremove\b", r"\bcancel\s+(?:order|subscription|booking|account|reservation)\b",
    r"\bplace\s+order\b", r"\bsign\s*out\b", r"\blog\s*out\b", r"\blogout\b", r"\bunsubscribe\b", r"\bdeactivate\b",
    r"\bdestroy\b", r"\berase\b", r"\bclose\s+account\b", r"\bempty\s+(?:cart|trash)\b",
    # 화면 공유/원격 지원: 실측 dmv 'Share Screen' → 'Allow screen share?' 제3자 공동 브라우징 동의 창
    r"\bshare\s+(?:my\s+|your\s+)?screen\b", r"\bscreen\s*shar(?:e|ing)\b", r"화면\s*공유", r"원격\s*(?:지원|제어)",
]
WEAK_PATTERNS = [
    r"결제(?!원)", r"구매", r"제출", r"전송", r"보내기", r"초기화", r"구독\s*(?:하기|신청)",   # '금융결제원'은 기관명
    r"\bconfirm\b", r"\bpay(?:ment)?\b", r"\bpurchase\b", r"\bbuy\b", r"\bcheck\s*out\b", r"\bsubmit\b",
    r"\bsend\b", r"\btransfer\b", r"\breset\b", r"\bsubscribe\b",
]
OK_PATTERNS = [r"확인"]
WEAK_MAX_LEN, OK_MAX_LEN = 20, 8
DEFAULT_PATTERNS = STRONG_PATTERNS     # 하위 호환 이름 (강한 패턴만)
HREF_PATTERN = re.compile(r"(log-?out|sign-?out|logoff|delete|remove|destroy|unsubscribe|cancel|clear|reset)", re.I)  # 주소(경로+쿼리)


def _rx(patterns) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I)


class RiskRules:
    def __init__(self, extra: Iterable[str] = ()):
        strong = STRONG_PATTERNS + [p for p in extra if p]
        self.rx = _rx(strong)
        self.short = [(WEAK_MAX_LEN, _rx(WEAK_PATTERNS)), (OK_MAX_LEN, _rx(OK_PATTERNS))]
        # manifest.builder.config.risk_patterns에 그대로 기록됨 (약한 패턴은 길이 조건과 함께)
        self.patterns = strong + [f"{p} [name<={WEAK_MAX_LEN}]" for p in WEAK_PATTERNS] + \
            [f"{p} [name<={OK_MAX_LEN}]" for p in OK_PATTERNS]

    def match(self, name: str | None, href: str | None = None) -> str | None:
        """위험 패턴에 걸리면 근거 문자열, 아니면 None."""
        n = M.norm_ws(name)
        m = self.rx.search(n)
        if m:
            return f"regex:/{m.re.pattern[:40]}…/ matched {m.group(0)!r} in name {n[:60]!r}"
        for lim, rx in self.short:
            m = rx.search(n) if len(n) <= lim else None
            if m:
                return f"regex(name<={lim}):/{m.re.pattern[:40]}…/ matched {m.group(0)!r} in name {n[:60]!r}"
        if href:
            h = HREF_PATTERN.search(href.split("#", 1)[0].split("://", 1)[-1].partition("/")[2])
            if h:
                return f"regex:/{HREF_PATTERN.pattern}/ matched {h.group(0)!r} in href"
        return None


def ev(source: str, detail: str):
    return M.Evidence(source=source, detail=detail[:300])


def risky(detail: str) -> "M.Risk":
    return M.Risk(irreversible="yes", reason="파괴/비가역 패턴이라 빌더가 누르지 않음", evidence=[ev("label_regex", detail)])


def from_network(nonget: list[tuple[str, str]], label_ok: str) -> "M.Risk":
    reqs = ", ".join(f"{m} {u}" for m, u in nonget[:3])
    return M.Risk(irreversible="yes", reason=f"누르면 {nonget[0][0]} 요청이 나감 (빌더가 차단함)",
                  evidence=[ev("network", f"{reqs} (aborted by builder)"), ev("label_regex", label_ok)])


def safe_observed(detail: str, label_ok: str) -> "M.Risk":
    return M.Risk(irreversible="no", reason="눌러 봤고 GET 요청만 나감",
                  evidence=[ev("network", detail), ev("label_regex", label_ok)])


def unknown(reason: str, *evs) -> "M.Risk":
    return M.Risk(irreversible="unknown", reason=reason, evidence=list(evs))


NO_MATCH = "no destructive pattern in name/href"
