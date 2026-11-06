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
# 오탐 = 안 누름 = 안전이지만, 실사이트 보정(2026-10-29, 8개 사이트)에서 v0 패턴에 걸린 고유 이름 30개 중 21개가 오탐이었고
# 전부 '확인/pay/payment/submit/결제/제출'이 안내 링크·홍보 문장·FAQ 질문 같은 긴 이름 속에 있는 모양이었다.
# 그래서 오탐 근거가 있는 그 단어들만 약한 패턴으로 내렸다(근거 없는 단어는 강한 패턴 그대로).
#   강한 패턴: 이름 어디에 있든 막음.
#   약한 패턴: 이름이 WEAK_MAX_LEN자 이하(명령형 버튼/링크)일 때만. '확인'은 대화상자 OK와 구별이 안 돼 OK_MAX_LEN자 이하.
# 실제 커밋 지점(폼 POST, XHR POST)은 이름과 상관없이 non-GET 차단이 막는다.
STRONG_PATTERNS = [
    r"삭제", r"제거", r"탈퇴", r"취소\s*확정", r"주문\s*취소", r"예약\s*취소", r"주문하기", r"구매", r"로그아웃",
    r"송금", r"이체", r"해지", r"환불", r"전송", r"보내기", r"초기화", r"비우기", r"구독\s*취소",
    r"\bdelete\b", r"\bremove\b", r"\bcancel\s+(?:(?:my|this|the|your)\s+)?(?:order|subscription|booking|account|reservation)\b",
    r"\bconfirm\b", r"\bpurchase\b", r"\bbuy\b", r"\bplace\s+(?:(?:my|your|the)\s+)?order\b", r"\bcheck[\s-]*out\b",
    r"\bsign[\s-]*(?:out|off)\b", r"\blog[\s-]*(?:out|off)\b", r"\bunsubscribe\b", r"\bdeactivate\b",
    r"\bdestroy\b", r"\berase\b", r"\bsend\b", r"\btransfer\b", r"\bclose\s+(?:(?:my|your)\s+)?account\b", r"\breset\b",
    r"\bempty\s+(?:cart|trash)\b",
    # 리뷰 1: 하이픈/off 변형, my/your 낀 변형, 빠져 있던 비가역 동사
    r"\bwithdraw\b", r"\brevoke\b", r"\bterminate\b", r"\bdiscard\b", r"\bmove\s+to\s+trash\b",
    # 보정에서 추가: 구독(konkuk '구독하기' → POST), 화면 공유(dmv 'Share Screen' → 제3자 공동 브라우징 동의 창)
    r"구독\s*(?:하기|신청)", r"\bsubscribe\b",
    r"\bshare\s+(?:my\s+|your\s+)?screen\b", r"\bscreen\s*shar(?:e|ing)\b", r"화면\s*공유", r"원격\s*(?:지원|제어)",
]
WEAK_PATTERNS = [r"결제(?!원)", r"제출", r"\bpay(?:ment)?\b", r"\bsubmit\b"]      # '금융결제원'은 기관명
OK_PATTERNS = [r"확인"]
WEAK_MAX_LEN, OK_MAX_LEN = 20, 8
DEFAULT_PATTERNS = STRONG_PATTERNS     # 하위 호환 이름 (강한 패턴만)
HREF_PATTERN = re.compile(r"(log-?out|sign-?out|log-?off|sign-?off|delete|remove|destroy|unsubscribe|unregister|withdraw|"
                          r"purge|cancel|clear|reset)", re.I)  # 주소(경로+쿼리)


def _rx(patterns) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I)


class RiskRules:
    """extra(--block-regex): 위험 패턴에 더함(누르지 않음 + irreversible=yes).
    skip(--skip-regex): 누르지만 않는다(예의상, 예: 쿠키 동의 버튼). 위험 판정이 아니라 irreversible=unknown,
    dst 모름(not_executed_budget)으로 남는다. --block-regex로 쿠키 버튼을 막으면 '되돌릴 수 없음'으로 찍혔다(리뷰 2 B5)."""

    def __init__(self, extra: Iterable[str] = (), skip: Iterable[str] = ()):
        strong = STRONG_PATTERNS + [p for p in extra if p]
        self.rx = _rx(strong)
        self.short = [(WEAK_MAX_LEN, _rx(WEAK_PATTERNS)), (OK_MAX_LEN, _rx(OK_PATTERNS))]
        skip = [p for p in skip if p]
        self.skip_rx = _rx(skip) if skip else None
        # manifest.builder.config.risk_patterns에 그대로 기록됨
        self.patterns = {"strong": strong, "weak": {"max_name_len": WEAK_MAX_LEN, "patterns": WEAK_PATTERNS},
                         "ok": {"max_name_len": OK_MAX_LEN, "patterns": OK_PATTERNS}, "href": HREF_PATTERN.pattern,
                         **({"skip": skip} if skip else {})}

    def skipped(self, name: str | None) -> str | None:
        """--skip-regex에 걸리면 근거 문자열(누르지 않음, 위험 판정 아님), 아니면 None."""
        if not self.skip_rx:
            return None
        n = M.norm_ws(name or "")
        m = self.skip_rx.search(n)
        return f"skip_regex matched {m.group(0)!r} in name {n[:60]!r}" if m else None

    def match(self, name: str | None, href: str | None = None) -> str | None:
        """위험 패턴에 걸리면 근거 문자열, 아니면 None."""
        # 한글 사이 공백/폭 없는 문자로 쪼갠 이름('로그 아웃', '탈 퇴', '삭\u200b제')도 같은 말로 본다(리뷰 1)
        n = re.sub(r"(?<=[가-힣])\s+(?=[가-힣])", "", M.norm_ws(re.sub("[\u200b-\u200d\u2060\ufeff]", "", name or "")))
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


def skipped(detail: str) -> "M.Risk":
    return unknown("빌더 설정(--skip-regex)으로 누르지 않음 (예의상, 위험 판정 아님)", ev("observed", detail), ev("label_regex", NO_MATCH))


NO_MATCH = "no destructive pattern in name/href"
