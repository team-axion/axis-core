"""스크립트 사용자 규칙 v3: 입력 요소를 사람이 마우스/키보드로 쓰는 방식 그대로 (docs/harness-select.md).

v2(eval/executor.act의 옛 분기)에서 조용히 실패하던 것:
- <select>: 옵션 이름을 page.keyboard.type으로 쳤다. Playwright는 US 자판에 없는 글자(한글)를 키 이벤트가 아니라
  글자 넣기(insertText)로 보내서 select의 타자 선택(type-ahead)이 한글을 못 본다. '저녁' -> 그대로 '오전',
  '11월 21일' -> 키 이벤트로 간 '1','1',' ','2','1'만 보여서 '11월 22일'.
- <input list> (role combobox): select 분기로 들어가 closest('select')가 없어서 아무것도 안 함.
- 체크박스/라디오/파일: tag가 input이라 입력 분기로 들어가 누른 뒤 'test'를 침(체크박스는 이미 켜져 있으면 꺼짐).
- type=date: 'test'나 '2026-11-21'을 그대로 쳐서 빈 값. type=number: 기본값 'test'라 빈 값.

v3 규칙(사람이 하는 일만, 위젯을 건너뛰는 특권 경로 없음: select_option/fill/값 대입/dispatchEvent 안 씀):
- select: 테두리 가운데를 마우스로 눌러 연 뒤, 고를 옵션의 보이는 이름을 키보드로 친다(CDP keyDown, 한 글자씩. 한글은
  IME가 확정한 음절이 들어오는 모양 그대로). 고른 이름을 읽어 보고(사람이 눈으로 확인), 다르면 1.1초 쉬고(타자 선택 버퍼
  1초가 지나 비워짐) 첫 글자를 되풀이해 눌러 같은 글자로 시작하는 옵션을 하나씩 돈다. 그다음 Tab.
  고를 옵션: 과제 inputs 값과 이름이 같은(공백 정리, 대소문자 무시) 켜진 옵션 -> 값으로 시작하는 켜진 옵션이 하나 -> 값을
  품은 켜진 옵션이 하나 -> 없으면 v2와 같은 대체(0번 자리 안내 문구를 건너뛴 첫 켜진 옵션). 꺼진(disabled) 옵션은 사람도 못 고름.
- select multiple / size>1 (목록 상자): 옵션이 페이지에 그려지므로 그 옵션을 마우스로 누른다.
- 체크박스/스위치: 과제 inputs에 켜기/끄기 값이 있으면 상태가 다를 때만 누름, 없으면 테두리를 따라 누름. 라디오/버튼류: 누름.
- 파일 입력: 누르기만 한다(파일 창은 다루지 않음 -> did['file_chooser']='ignored'로 남김. 고칠 수 없는 것으로 문서에 적음).
- type=date: 칸 왼쪽(첫 칸)을 누르고 숫자를 친다(과제 값은 YYYY-MM-DD). 칸 순서는 Intl 순서 -> 월일년 -> 일월년 -> 년월일로 쳐 보고
  값이 맞을 때까지(브라우저 언어가 컨텍스트 locale과 달라서, en-GB 컨텍스트도 월/일/년).
- 글 입력(text/search/email/tel/url/password/textarea/contenteditable/<input list>/number): 누르고 전체 선택 후 치고 Tab.
  number에 숫자가 아닌 값(기본 'test')이면 '1'.
- 입력 뒤 값을 읽어 did['value_ok']로 남긴다(측정만, 행동은 안 바꿈). time/datetime-local/month/week는 키보드 칸 입력이
  안 돼서(오전/오후 칸) 그대로 치고 value_ok=False로 남는다.
"""
from __future__ import annotations

import re

from eval import tasks as T

TYPEAHEAD_RESET_MS = 1100     # Chromium type-ahead 버퍼는 1초 동안 키가 없으면 비워짐

PROBE_JS = """([x, y]) => {
  const e0 = document.elementFromPoint(x, y);
  const e = e0 && e0.closest('a[href],button,input,select,textarea,[role],[contenteditable=""],[contenteditable=true]');
  if (!e) return null;
  return {tag: e.tagName.toLowerCase(), type: (e.getAttribute('type') || '').toLowerCase(), multiple: !!e.multiple,
          size: e.size || 0, checked: e.tagName === 'INPUT' ? !!e.checked : e.getAttribute('aria-checked') === 'true', editable: !!e.isContentEditable};
}"""
HANDLE_JS = """([x, y]) => { const e0 = document.elementFromPoint(x, y);
  return e0 && e0.closest('a[href],button,input,select,textarea,[role],[contenteditable=""],[contenteditable=true]'); }"""
OPTIONS_JS = "s => Array.from(s.options).map(o => ({label: o.label, disabled: o.disabled || !!(o.parentElement && o.parentElement.disabled)}))"
SELECTED_JS = "s => s.selectedIndex < 0 ? null : s.options[s.selectedIndex].label"
CHECKED_JS = "e => e.tagName === 'INPUT' ? !!e.checked : e.getAttribute('aria-checked') === 'true'"   # 진짜 체크박스 / role=checkbox·switch
TEXTY = {"", "text", "search", "email", "tel", "url", "password", "number"}
CLICKY = {"button", "submit", "reset", "image", "color", "range", "radio"}
ON = re.compile(r"^(on|true|1|yes|check(ed)?|켜기|켬|예|선택|동의)$", re.I)
OFF = re.compile(r"^(off|false|0|no|uncheck(ed)?|끄기|끔|아니오|해제|동의 안 함)$", re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().casefold()


def choose_option(options: list[dict], val: str) -> tuple[int | None, str]:
    """과제 값 -> (고를 옵션 번호, 맞춘 방법). 켜진 옵션만 고른다."""
    on = [i for i, o in enumerate(options) if not o["disabled"]]
    if not on:
        return None, "no_enabled_option"
    v = norm(val)
    if v:
        for how, ok in (("exact", lambda t: t == v), ("prefix", lambda t: t.startswith(v)), ("contains", lambda t: v in t)):
            hit = [i for i in on if ok(norm(options[i]["label"]))]
            if how == "exact" and hit:
                return hit[0], how                     # 이름이 같은 옵션이 여럿이면 사람 눈에도 같으므로 첫 것
            if len(hit) == 1:
                return hit[0], how
        if any(norm(o["label"]) == v for o in options):
            return _fallback(on), "wanted_disabled"
    return _fallback(on), "fallback" if v else "no_value"


def _fallback(on: list[int]) -> int:
    """v2와 같은 대체: 0번(대개 '선택하세요')을 건너뛴 첫 켜진 옵션, 없으면 0번."""
    return next((i for i in on if i >= 1), on[0])


def _keys(page, text: str) -> None:
    """한 글자씩 진짜 키 이벤트(keyDown에 글자 + keyUp). keyboard.type과 달리 한글도 키 이벤트로 감."""
    cdp = page.context.new_cdp_session(page)
    try:
        for ch in text:
            cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": ch, "text": ch, "unmodifiedText": ch})
            cdp.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": ch})
    finally:
        cdp.detach()


def pick_select(page, h, el: dict, val: str) -> dict:
    """닫힌 select(드롭다운): 눌러 열고 -> 이름 치기 -> 확인 -> (틀리면) 첫 글자 돌기 -> Tab.
    타자 선택은 중간 옵션마다 change를 낸다(사람이 키보드로 고를 때와 같음). change에 페이지를 옮기는 select면 그 순간 요소가
    사라지므로 거기서 멈추고 navigated=True로 남긴다(지금 픽스처에는 없음)."""
    try:
        return _pick_select(page, h, el, val)
    except Exception as e:  # noqa: BLE001  (요소가 사라짐: 페이지 이동)
        if "context was destroyed" in str(e) or "not attached" in str(e) or "navigation" in str(e).lower():
            return {"navigated": True, "value_ok": None, "method": "typeahead", "error": str(e)[:120]}
        raise


def _pick_select(page, h, el: dict, val: str) -> dict:
    opts = h.evaluate(OPTIONS_JS)
    i, how = choose_option(opts, val)
    out = {"want": opts[i]["label"] if i is not None else None, "match": how, "method": "typeahead"}
    page.mouse.click(el["x"], el["y"])
    if i is not None:
        want = opts[i]["label"]
        got = h.evaluate(SELECTED_JS)
        if got == want:
            out["method"] = "already"     # 이미 그 옵션: 사람은 열어 보고 그대로 닫음(값이 안 바뀌니 change 없음)
        else:
            _keys(page, want.strip())
            got = h.evaluate(SELECTED_JS)
        if got != want and want.strip():
            out["method"] = "typeahead+cycle"
            page.wait_for_timeout(TYPEAHEAD_RESET_MS)
            for _ in range(len(opts)):
                _keys(page, want.strip()[0])
                got = h.evaluate(SELECTED_JS)
                if got == want:
                    break
        out["got"] = got
        out["value_ok"] = got == want
    page.keyboard.press("Tab")
    return out


def pick_listbox(page, h, val: str) -> dict:
    """펼친 목록 상자(select multiple / size>1): 옵션이 화면에 있으니 그 옵션을 누른다."""
    opts = h.evaluate(OPTIONS_JS)
    i, how = choose_option(opts, val)
    out = {"want": opts[i]["label"] if i is not None else None, "match": how, "method": "click_option"}
    if i is not None:
        o = h.evaluate_handle("(s, i) => s.options[i]", i).as_element()
        o.scroll_into_view_if_needed()
        b = o.bounding_box()
        if b:
            page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        sel = h.evaluate("s => Array.from(s.selectedOptions).map(o => o.label)")
        out["got"] = sel
        out["value_ok"] = opts[i]["label"] in sel
    return out


def fill_date(page, h, el: dict, val: str) -> dict:
    """type=date: 첫 칸을 누르고 칸 순서대로 숫자. 칸 순서는 브라우저 언어를 따라서(컨텍스트 locale/Intl과 다를 수 있음, 측정:
    en-GB 컨텍스트에서도 월/일/년) 사람이 화면의 칸 모양을 보고 고치듯 Intl 순서 -> 월일년 -> 일월년 -> 년월일로 쳐 보고 값을 확인.
    값이 YYYY-MM-DD가 아니면 그대로 친다(value_ok=False로 드러남)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", (val or "").strip())
    b = h.bounding_box()
    first = (b["x"] + 8, b["y"] + b["height"] / 2) if b else (el["x"], el["y"])
    if not m:
        page.mouse.click(*first)
        page.keyboard.type(val or "")
        page.keyboard.press("Tab")
        return {"typed": val, "got": h.evaluate("e => e.value"), "value_ok": False}
    parts = {"year": m.group(1), "month": m.group(2), "day": m.group(3)}
    intl = page.evaluate("() => new Intl.DateTimeFormat(undefined, {year: 'numeric', month: '2-digit', day: '2-digit'})"
                         ".formatToParts(new Date(2026, 10, 21)).map(p => p.type).filter(t => t !== 'literal')")
    orders = [tuple(intl)] + [o for o in (("month", "day", "year"), ("day", "month", "year"), ("year", "month", "day")) if o != tuple(intl)]
    got, tries = None, 0
    for order in orders:
        tries += 1
        page.mouse.click(*first)
        page.keyboard.type("".join(parts[k] for k in order if k in parts))
        got = h.evaluate("e => e.value")
        if got == m.group(0):
            break
    page.keyboard.press("Tab")
    return {"typed": val, "got": got, "value_ok": got == m.group(0), "tries": tries}


def fill_text(page, h, el: dict, value: str, numeric: bool, editable: bool) -> dict:
    if numeric and not re.fullmatch(r"-?\d+(\.\d+)?", value or ""):
        value = "1"
    page.mouse.click(el["x"], el["y"])
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.type(value)
    got = h.evaluate("e => e.isContentEditable ? e.innerText : e.value") if h else None
    page.keyboard.press("Tab")
    ok = None if got is None else (norm(got) == norm(value) if editable else got == value)
    return {"typed": value, "got": got, "value_ok": ok}


def act_v3(page, task: dict, el: dict, suggested: str | None, did: dict) -> dict:
    """did를 채운다(kind + 입력 기록). 탐색 대기는 부르는 쪽(executor.act)."""
    p = page.evaluate(PROBE_JS, [el["x"], el["y"]]) if el.get("x") is not None else None
    h = page.evaluate_handle(HANDLE_JS, [el["x"], el["y"]]).as_element() if p else None
    role, tag = el.get("role"), (p or {}).get("tag") or el.get("tag")
    ty = (p or {}).get("type", "")
    name = el.get("name")
    if tag == "select" and h:
        val = T.input_for(task, name, "")
        listbox = p["multiple"] or p["size"] > 1
        did.update(kind="select", fill=pick_listbox(page, h, val) if listbox else pick_select(page, h, el, val))
    elif tag == "input" and ty == "checkbox" or role in ("checkbox", "switch") and tag != "input":
        want = T.input_for(task, name, "")
        target = True if ON.match(want.strip()) else False if OFF.match(want.strip()) else None
        if target is None or (p or {}).get("checked") != target:
            page.mouse.click(el["x"], el["y"])
            did["kind"] = "click"
        else:
            did["kind"] = "skip_already"          # 이미 원하는 상태: 사람은 안 누름(그래도 행동 1회로 셈, 위젯은 진행 안 함)
        if target is not None:
            did["fill"] = {"want": target, "got": h.evaluate(CHECKED_JS) if h else None}
            did["fill"]["value_ok"] = did["fill"]["got"] == target
    elif tag == "input" and ty == "file":
        page.mouse.click(el["x"], el["y"])
        did.update(kind="click", file_chooser="ignored")
    elif tag == "input" and ty in CLICKY:
        page.mouse.click(el["x"], el["y"])
        did["kind"] = "click"
    elif tag == "input" and ty == "date" and h:
        did.update(kind="type", fill=fill_date(page, h, el, T.input_for(task, name, suggested or "")))
        did["typed"] = did["fill"]["typed"]
    elif (tag == "input" and (ty in TEXTY or ty in ("time", "datetime-local", "month", "week"))) or tag == "textarea" \
            or (p or {}).get("editable") or role in ("textbox", "searchbox", "spinbutton"):
        f = fill_text(page, h, el, T.input_for(task, name, suggested or "test"), ty == "number" or role == "spinbutton",
                      bool((p or {}).get("editable")))
        did.update(kind="type", typed=f["typed"], fill=f)
    else:
        page.mouse.click(el["x"], el["y"])
        did["kind"] = "click"
    return did
