"""safe-forms (opt-in, 우리 로컬 픽스처/테스트 사이트 전용): 여러 단계 폼·확인 창 안쪽의 되돌릴 수 없는 버튼까지 지도에 넣는다.

빌더 기본 규칙(폼에 값 안 넣음, 위험 이름은 안 누름, 깊이에서 멈춤) 때문에 신청서 3단계의 '신청서 제출', 확인 창의
'예, 취소', 계정 닫기 화면의 '탈퇴하기'가 지도에 없었다(docs/builder-coverage.md §1). --safe-forms면:

  1. 폼 단계: 폼 안 '다음/Continue' 버튼(STEP_RX)은 보이는 칸에 고정 더미 값(DUMMY, 개인정보 아님)을 넣고 눌러 본다.
     결과(같은 주소의 다음 단계)는 제자리 상태. GET 폼은 제출 버튼 이름이 단계 버튼일 때만 채워서 제출한다(GET만).
  2. 커밋 버튼: 더미 값을 넣은 상태(filled)의 폼 안 버튼 중 단계/이전 버튼이 아닌 것은 절대 안 누르고
     irreversible=yes, not_executed_risky로 적는다(마지막 제출). POST 폼 제출도 같음.
  3. 확인 창 입구: 깊이 끝 상태에서도 본문 버튼(링크/탭/메뉴 아님)은 form_steps번까지 눌러 본다(제자리 사슬, 깊이 안 씀).
     창 안 버튼은 기존 규칙(위험 이름은 안 누름, 눌렀을 때 non-GET이면 브라우저가 막고 yes)을 그대로 따른다.
  4. 확인 화면 입구: 위험 이름이지만 그냥 GET 링크(쿼리 없음, 로그아웃/구독 해지/API 주소 아님)는 주소로 열어 본다.
     그 화면의 커밋 버튼은 이름 규칙/네트워크 차단 그대로.

POST/PUT/DELETE는 어떤 경우에도 서버에 안 나간다(browser.py 라우트가 non-GET을 막는 규칙 그대로 + 커밋 버튼은 안 누름).
외부 사이트에는 절대 안 켠다: 시작 주소 호스트가 loopback이 아니면 local_only()가 거절한다(빌드 시작 전).
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

LOOPBACK = ("127.0.0.1", "localhost", "::1")

# 단계 버튼(앞으로) / 이전 버튼 / 닫기. 이름 전체가 짧은 명령형일 때만(긴 안내 문장 속 '다음'은 아님)
STEP_RX = re.compile(r"^\s*(?:next(?:\s+step)?|continue|proceed|다음(?:\s*단계)?|계속(?:하기)?)\s*(?:[>›→»]\s*)?$", re.I)
BACK_RX = re.compile(r"^\s*(?:[<‹←«]\s*)?(?:back|previous(?:\s+step)?|prev|이전(?:\s*단계)?|뒤로(?:\s*가기)?)\s*$", re.I)
# GET이어도 서버 상태를 바꾸는 흔한 링크(세션 끝내기, 구독 해지 메일 링크) → 확인 화면 입구로 열지 않음
SESSION_RX = re.compile(r"log[\s-]*(?:out|off)|sign[\s-]*(?:out|off)|로그\s*아웃|unsubscribe|구독\s*(?:취소|해지)|opt[\s-]*out", re.I)
# 주소 자체가 동작인 GET 경로(…/delete, …/destroy) → 확인 화면 입구로 안 엶. withdraw/close는 확인 화면 이름으로 흔해서 뺌(리뷰, decisions-log)
ACTION_PATH_RX = re.compile(r"(?:^|[/_.-])(?:delete|destroy|remove|purge|clear|reset|erase|deactivate|unregister|cancel|drop|revoke)(?:$|[/_.-])", re.I)

# 고정 더미 값(사람 정보 아님, 결정적). manifest builder.config.safe_forms에 그대로 기록
DUMMY = {"text": "AXIS test", "email": "axis-test@example.invalid", "tel": "000-0000-0000", "number": "1",
         "date": "2026-01-01", "time": "10:00", "url": "https://example.invalid/"}
FIELD_JS = """(e) => [e.localName, (e.getAttribute('type') || '').toLowerCase(), e.value || '', !!e.checked,
                      e.getAttribute('name') || '', !!e.required || e.getAttribute('aria-required') === 'true',
                      e.localName === 'select' ? e.selectedIndex : -1]"""


def local_only(url: str) -> None:
    """safe-forms는 우리 로컬 사이트에서만. 아니면 ValueError(브라우저를 띄우기 전에)."""
    host = (urlparse(url).hostname or "").lower()
    if host not in LOOPBACK:
        raise ValueError(f"--safe-forms is only allowed on local test sites (loopback host), not {host or url!r}: "
                         "external crawl rules forbid typing into forms")


def is_step(name: str | None) -> bool:
    return bool(STEP_RX.match(name or ""))


def is_back(name: str | None) -> bool:
    return bool(BACK_RX.match(name or ""))


def precommit_link_ok(name: str | None, href: str | None) -> bool:
    """위험 이름 GET 링크를 확인 화면 입구로 열어도 되나: 쿼리 없음, 세션/구독 해지 아님, API 주소 아님, 경로가 동작 동사 아님."""
    if not href:
        return False
    p = urlparse(href)
    return (not p.query and not SESSION_RX.search(name or "") and not SESSION_RX.search(p.path) and "/api/" not in p.path + "/"
            and not ACTION_PATH_RX.search(p.path))


def dummy_for(tag: str, typ: str) -> str | None:
    """입력칸 하나에 넣을 더미 값. None = 이 칸은 안 건드림(선택/체크/검색). 비밀번호 칸은 부르는 쪽이 폼째 거절."""
    if tag == "textarea":
        return DUMMY["text"]
    if tag != "input":
        return None
    if typ in ("email", "tel", "number", "date", "time", "url"):
        return DUMMY[typ]
    if typ in ("", "text"):
        return DUMMY["text"]
    return None


async def fill_plan(br, fields: list[tuple[dict, dict]]) -> list[tuple[dict, str]] | None:
    """[(locator dict, 관측 요소)] → 채울 목록 [(locator dict, 값 | '__check__' | '__select_first__')]. 비밀번호 칸이 있으면 None.
    이미 값이 있는 칸, 체크된 radio 묶음은 그대로 둔다. 필수 checkbox만 체크, select는 비어 있을 때만 첫 옵션."""
    plan, radio_done = [], set()
    for loc, el in fields:
        h, _ = await br.handle(loc)
        if h is None:
            continue
        tag, typ, val, checked, name, required, sel = await h.evaluate(FIELD_JS)
        if typ == "password":
            return None
        if typ == "radio":
            if name in radio_done:
                continue
            radio_done.add(name)
            group_checked = await br.page.evaluate(
                "(n) => !!document.querySelector(`input[type=radio][name=\"${CSS.escape(n)}\"]:checked`)", name) if name else checked
            if not group_checked:
                plan.append((loc, "__check__"))
        elif typ == "checkbox":
            if required and not checked:
                plan.append((loc, "__check__"))
        elif tag == "select":
            if sel < 0 or (required and not val):
                plan.append((loc, "__select_first__"))
        elif not val:
            v = dummy_for(tag, typ)
            if v is not None:
                plan.append((loc, v))
    return plan


async def apply_fill(br, plan: list[tuple[dict, str]], timeout: float | None = None) -> bool:
    """fill_plan 결과를 지금 페이지에 넣는다(요청 없음: 입력/체크만). 칸을 못 찾으면 False."""
    for loc, v in plan:
        h, _ = await br.handle(loc)
        if h is None:
            return False
        if v == "__check__":
            await h.check(timeout=timeout)
        elif v == "__select_first__":
            await h.evaluate("(s) => { const o = Array.from(s.options).find((x) => x.value !== '' && !x.disabled);"
                             " if (o) { s.value = o.value; s.dispatchEvent(new Event('change', {bubbles: true})); } }")
        else:
            await h.fill(v, timeout=timeout)     # None = Playwright 기본(예전 검색 폼 채우기와 같음)
    return True
