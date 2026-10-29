"""위험 판정: 라벨 regex(누르기 전) + 관측된 non-GET 요청/확인 다이얼로그(누른 뒤).

빌더는 regex에 걸린 요소를 절대 누르지 않는다. 걸리지 않았는데 눌러 보니 non-GET이 나가면(브라우저 라우트에서 막음)
그 행동은 irreversible=yes, 같은 role+이름 요소는 그 뒤로 안 누른다.
"""
from __future__ import annotations

import re
from typing import Iterable

from ._paths import models

M = models

# 기본 파괴/비가역 패턴 (한국어 + 영어). --block-regex로 더할 수 있다. 일부러 넓게 잡았다(오탐 = 안 누름 = 안전).
DEFAULT_PATTERNS = [
    r"삭제", r"제거", r"탈퇴", r"취소\s*확정", r"주문\s*취소", r"예약\s*취소", r"결제", r"주문하기", r"구매", r"로그아웃",
    r"제출", r"송금", r"이체", r"해지", r"환불", r"전송", r"보내기", r"확인", r"초기화", r"비우기", r"구독\s*취소",
    r"\bdelete\b", r"\bremove\b", r"\bcancel\s+(?:order|subscription|booking|account|reservation)\b",
    r"\bconfirm\b", r"\bpay(?:ment)?\b", r"\bpurchase\b", r"\bbuy\b", r"\bplace\s+order\b", r"\bcheck\s*out\b",
    r"\bsign\s*out\b", r"\blog\s*out\b", r"\blogout\b", r"\bsubmit\b", r"\bunsubscribe\b", r"\bdeactivate\b",
    r"\bdestroy\b", r"\berase\b", r"\bsend\b", r"\btransfer\b", r"\bclose\s+account\b", r"\breset\b",
    r"\bempty\s+(?:cart|trash)\b",
]
HREF_PATTERN = re.compile(r"(log-?out|sign-?out|logoff|delete|remove|destroy|unsubscribe|cancel|clear|reset)", re.I)  # 주소(경로+쿼리)


class RiskRules:
    def __init__(self, extra: Iterable[str] = ()):
        self.patterns = DEFAULT_PATTERNS + [p for p in extra if p]
        self.rx = re.compile("|".join(f"(?:{p})" for p in self.patterns), re.I)

    def match(self, name: str | None, href: str | None = None) -> str | None:
        """위험 패턴에 걸리면 근거 문자열, 아니면 None."""
        m = self.rx.search(M.norm_ws(name))
        if m:
            return f"regex:/{m.re.pattern[:40]}…/ matched {m.group(0)!r} in name {M.norm_ws(name)[:60]!r}"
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
