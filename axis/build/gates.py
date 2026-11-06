"""관문(gate, 스키마 rev4)과 경계(auth_boundary) 판정. 결정적 규칙만(LLM 0), 근거 문자열을 같이 돌려준다.

- 이동 대상 URL: IdP/SSO 호스트 목록 또는 인증 경로/쿼리 → auth, PG 호스트 → pay  (근거 source = host_list)
- 도착 화면 DOM 사실(browser.EXTRAS_JS `page`): 보이는 비밀번호 칸 → auth, 카드 칸/PG 폼·iframe → pay,
  필수/여러 칸 + 신청·제출류 버튼 폼 → apply  (근거 source = dst_form)
이름 regex는 여기서 안 쓴다(이름은 서버 mark_commit_looking의 보조 근거로만).
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

# 실측/보고서에 나온 것 + 흔한 IdP. 호스트 끝부분 일치(서브도메인 포함)
IDP_HOSTS = ("accounts.google.com", "login.microsoftonline.com", "login.live.com", "appleid.apple.com",
             "kauth.kakao.com", "accounts.kakao.com", "nid.naver.com", "facebook.com/login", "github.com/login",
             "okta.com", "auth0.com", "onelogin.com", "anyid.go.kr", "gov.kr/nlogin", "account.gov.uk",
             "access.service.gov.uk", "signin.service.gov.uk", "sso.konkuk.ac.kr")
# 호스트 첫 칸이 이런 이름이면 인증 서버로 본다 (sso.example.com, login.example.com, idp.example.org)
AUTH_HOST_PREFIX = re.compile(r"^(?:sso|login|signin|auth|idp|accounts?|oauth|cas|member|nid|logon)\d*\.", re.I)
AUTH_PATH = re.compile(r"/(?:log-?in|sign-?in|signon|sso|oauth2?|authorize|saml2?|cas/login|idp|auth/|"
                       r"openid|nlogin|member/login|users?/sign_in)(?:[/?.;#_-]|$)", re.I)
AUTH_QUERY = re.compile(r"(?:^|&)(?:client_id|redirect_uri|SAMLRequest|response_type|returnUrl|return_to|RelayState)=", re.I)
PG_HOSTS = ("inicis.com", "tosspayments.com", "toss.im", "kcp.co.kr", "nicepay.co.kr", "danalpay.com", "payco.com",
            "kakaopay.com", "pay.naver.com", "paypal.com", "checkout.stripe.com", "js.stripe.com", "adyen.com",
            "lgdacom.net", "settlebank.co.kr", "ksnet.co.kr")
APPLY_WORDS = re.compile(r"신청|제출|접수|등록하기|예약|가입|보내기|\b(?:apply|submit|register|book|reserve|send|sign\s*up)\b", re.I)


def _host_hit(url: str, hosts) -> str | None:
    """'host' 또는 'host/경로앞부분'. 호스트는 같거나 그 서브도메인."""
    p = urlparse(url)
    host = (p.hostname or "").lower()
    for h in hosts:
        hh, _, path = h.partition("/")
        if (host == hh or host.endswith("." + hh)) and (p.path or "/").lower().startswith("/" + path):
            return h
    return None


def classify_target(url: str) -> tuple[str | None, str]:
    """이동 대상 URL(다른 출처 링크, 리다이렉트 hop, 새 탭) -> ('auth'|'pay'|None, 근거)."""
    if not url or not url.startswith(("http://", "https://")):
        return None, ""
    p = urlparse(url)
    h = _host_hit(url, PG_HOSTS)
    if h:
        return "pay", f"PG host {h} ({p.hostname})"
    h = _host_hit(url, IDP_HOSTS)
    if h:
        return "auth", f"IdP host {h} ({p.hostname}{p.path[:40]})"
    if AUTH_HOST_PREFIX.match(p.hostname or ""):
        return "auth", f"auth host {p.hostname}"
    if AUTH_PATH.search(p.path or ""):
        return "auth", f"auth path {p.hostname}{p.path[:60]}"
    if AUTH_QUERY.search(p.query or ""):
        return "auth", f"auth query on {p.hostname}{p.path[:40]}"
    return None, ""


def gate_of_page(facts: dict | None) -> tuple[str | None, str]:
    """도착 화면 DOM 사실(EXTRAS_JS page) -> ('auth'|'pay'|'apply'|None, 근거). 우선순위 pay > auth > apply."""
    if not facts:
        return None, ""
    if facts.get("cc"):
        return "pay", f"card input autocomplete={facts['cc'][0]}"
    for u in facts.get("targets") or []:      # 폼 action / iframe src
        g, why = classify_target(u)
        if g == "pay":
            return "pay", f"form/iframe to {why}"
    if facts.get("password"):
        return "auth", f"visible password input x{facts['password']} (outside header/nav/footer)"
    for f in facts.get("forms") or []:
        if f.get("search"):
            continue
        sub = f.get("submit") or ""
        if f.get("fields", 0) >= 2 and (f.get("required", 0) >= 2 or f.get("fields", 0) >= 3) and \
                (APPLY_WORDS.search(sub) or f.get("method") == "post"):
            return "apply", f"form method={f.get('method')} fields={f.get('fields')} required={f.get('required')} submit={sub[:30]!r}"
    return None, ""
