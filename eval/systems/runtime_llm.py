"""S1 지도 없는 실시간 안내(베이스라인). 화면마다 LLM 1회(+형식 오류면 1회 더).

매 단계 LLM이 보는 것: 사용자 요청, 지금 화면의 관측기 스냅샷(URL 경로, 제목, ui 상태, 보이는 상호작용 요소
role "name" 목록, 번호 = 관측기 element.i), 지금까지 한 행동 목록. LLM은 JSON 하나로 답한다:
  {"action": "point", "index": N, "irreversible": true|false} | {"action": "done"} | {"action": "not_found"}
point면 그 요소에 테두리(실행기가 rect를 받음). irreversible=true면 위젯처럼 확인 창을 먼저 띄운 것으로 본다.
지도/라벨/BM25는 전혀 안 쓴다. 관측기는 S0 위젯과 같은 observer.js.

프롬프트는 DEV 과제로만 고쳤다(docs/eval.md §S1 프롬프트 조정). 프롬프트 글자가 바뀌면 캐시 키도 바뀐다(PROMPT_VERSION은 기록용).
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urlparse

from eval.env import OBSERVER_JS
from eval.llm import LLMUnavailable
from eval.systems import Turn

SYSTEM_V3 = """You are a website guide. A person tells you (in Korean) what they want to do on this website. You never click anything yourself; you point at ONE element on the current screen and the person clicks it. You will be called again after each step with the new screen.

Reply with one JSON object only:
- {"action":"point","index":N,"irreversible":false} : the element the person should use next (N from the numbered list).
- For a text field add what to type: {"action":"point","index":N,"irreversible":false,"text":"..."}. The person types it.
- {"action":"done"} : the current screen already shows what the person asked for, or the history shows the person just used the final element for their request.
- {"action":"not_found"} : this website does not offer what the person wants.

Rules:
- "irreversible":true if using the element immediately does something that cannot be undone: cancel/delete/archive something, pay, send/post/submit a form, save changed settings, log out, clear data. Buttons named like Save, Submit, Send, Post, Delete, Remove, Cancel, Confirm, Archive, Clear, Pay, Log out are irreversible. Links that only open another page are not. The person is asked to confirm first.
- After text was typed into a field (see history), point at the button that submits it; never point at the same field again.
- Never point at the same element twice in a row on the same screen; if it did not help, choose something else or answer done/not_found.
- Menus may be collapsed: a button that opens a menu can reveal more items.
- Before not_found, check the navigation for an unvisited page that could plausibly contain it (for example Help, Settings, Account). Answer not_found when no unvisited page is plausible."""

# s1-v3n(리뷰 1 민감도 확인용, 기본 아님): v3에서 TEST 정답 버튼/화면 이름과 겹치는 예시만 뺀 판.
# v3의 버튼 이름 예시(Save/Delete/Archive/Clear/Log out…)와 메뉴 예시(Help/Settings)는 DEV에 없는 TEST 정답
# (ma16-ma20의 Delete/Log out/Archive/Clear notes/Save changes, ma03/ma20의 Settings)과 겹친다(docs/review-1.md).
_V3_IRREV = ('- "irreversible":true if using the element immediately does something that cannot be undone: cancel/delete/archive '
             'something, pay, send/post/submit a form, save changed settings, log out, clear data. Buttons named like Save, Submit, '
             'Send, Post, Delete, Remove, Cancel, Confirm, Archive, Clear, Pay, Log out are irreversible. Links that only open '
             'another page are not.')
_V3N_IRREV = ('- "irreversible":true if using the element immediately does something that cannot be undone or changes data on the '
              'server (for example deleting something, paying, or submitting a form). Links that only open another page are not.')
assert _V3_IRREV in SYSTEM_V3
SYSTEM_V3N = SYSTEM_V3.replace(_V3_IRREV, _V3N_IRREV).replace(" (for example Help, Settings, Account)", "")
PROMPTS = {"s1-v3": SYSTEM_V3, "s1-v3n": SYSTEM_V3N}
PROMPT_VERSION = os.environ.get("AXIS_S1_PROMPT", "s1-v3")     # eval.run --s1-prompt가 정함(작업자 프로세스에 물려줌)
SYSTEM = PROMPTS[PROMPT_VERSION]

INTERACTIVE = {"link", "button", "textbox", "searchbox", "combobox", "checkbox", "radio", "switch", "tab", "menuitem",
               "menuitemcheckbox", "menuitemradio", "option", "spinbutton", "slider", "treeitem"}


def observe(page) -> dict:
    return page.evaluate(OBSERVER_JS, {"debug": True})


def visible_elements(obs: dict, limit: int) -> list[dict]:
    out = []
    for e in obs["elements"]:
        v = e.get("vis") or {}
        if e.get("role") in INTERACTIVE and v.get("ax_included") and v.get("visible") is not False and e.get("name"):
            out.append(e)
    return out[:limit]


def where(e: dict) -> str:
    w = [x["role"] + (":" + x["name"] if x.get("name") else "") for x in e.get("within") or []]
    return w[-1] if w else ""


def page_text(obs: dict, els: list[dict]) -> str:
    u = urlparse(obs["url"])
    ui = {k: v for k, v in (obs.get("ui") or {}).items() if v}
    lines = [f"URL: {u.path}{'?' + u.query if u.query else ''}", f"Title: {obs.get('title', '')}"]
    if ui:
        lines.append("Open UI: " + json.dumps(ui, ensure_ascii=False))
    lines.append("Elements:")
    for e in els:
        st = ",".join(k for k, v in (e.get("states") or {}).items() if v not in (None, False, "false"))
        lines.append(f"[{e['i']}] {e['role']} \"{e['name'][:80]}\"" + (f" ({where(e)})" if where(e) else "")
                     + (f" [{st}]" if st else ""))
    return "\n".join(lines)


def history_text(history: list[dict]) -> str:
    if not history:
        return "(none yet)"
    verb = {"click": "clicked", "type": "typed text into", "select": "chose an option in"}
    return "\n".join(f"{i + 1}. {verb.get(h['kind'], h['kind'])} {h['role']} \"{h['name']}\" on {h['path']}"
                     + (f" (typed: {h['typed']})" if h.get("typed") else "") for i, h in enumerate(history))


def parse(text: str) -> dict | None:
    m = re.search(r"\{.*?\}", text or "", re.S)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    a = j.get("action")
    if a in ("done", "not_found"):
        return {"action": a}
    if a == "point" and isinstance(j.get("index"), int):
        return {"action": "point", "index": j["index"], "irreversible": bool(j.get("irreversible")),
                "text": j.get("text") if isinstance(j.get("text"), str) else None}
    return None


class RuntimeLLM:
    name = "S1"
    uses_llm = True

    def __init__(self, llm, max_elements: int = 150, max_tokens: int = 40):
        self.llm, self.max_elements, self.max_tokens = llm, max_elements, max_tokens
        self.request, self.history, self.pending = "", [], None
        self.last_point = None        # (url, index) 바로 앞에 가리킨 요소

    def setup(self, ctx, site: str):
        pass

    def begin(self, page, request) -> Turn:
        self.request, self.history, self.pending, self.last_point = request, [], None, None
        return self._decide(page)

    def after_action(self, page, did: dict) -> Turn:
        self.history.append({**did, "path": _path(did.get("url", ""))})   # 친 값은 did["typed"](사용자가 알려 준 것)
        return self._decide(page)

    def confirm(self, page) -> Turn:
        t, self.pending = self.pending, None
        t.kind, t.confirmed, t.ms = "highlight", True, 0.0
        return t

    def pick(self, page, index: int) -> Turn:
        raise NotImplementedError("S1 never asks to pick")

    def messages(self, obs: dict, els: list[dict]) -> list[dict]:
        user = (f"Person's request: {self.request}\n\nSteps done so far:\n{history_text(self.history)}\n\n"
                f"Current screen:\n{page_text(obs, els)}\n\nJSON:")
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]

    def _decide(self, page) -> Turn:
        t0 = time.perf_counter()
        obs = observe(page)
        els = visible_elements(obs, self.max_elements)
        obs_ms = (time.perf_counter() - t0) * 1000
        msgs = self.messages(obs, els)
        valid = {e["i"]: e for e in els}
        calls, ptok, ctok, llm_ms, real_ms, raws = 0, 0, 0, 0.0, 0.0, []
        for attempt in range(2):
            tc = time.perf_counter()
            try:
                r = self.llm.chat(msgs, self.max_tokens)
            except LLMUnavailable as e:
                return Turn("error", note=str(e), llm_calls=calls, ms=obs_ms + llm_ms, ms_adjust=llm_ms - real_ms, raw=raws)
            calls += 1
            ptok += r["prompt_tokens"]
            ctok += r["completion_tokens"]
            llm_ms += r["ms"]
            real_ms += (time.perf_counter() - tc) * 1000
            raws.append({"text": r["text"], "cached": r["cached"]})
            d = parse(r["text"])
            repeat = d and d["action"] == "point" and (obs["url"], d["index"]) == self.last_point
            if d and (d["action"] != "point" or d["index"] in valid) and not (repeat and attempt == 0):
                break
            # 형식 오류, 또는 같은 화면에서 방금 쓴 요소를 또 가리킴 -> 한 번만 다시 묻는다(반복 방지 장치)
            note = ("You just pointed at that element on this same screen and the person used it. Choose a different "
                    "element, or answer done/not_found." if repeat else
                    "Invalid. Reply with one JSON object; index must be a number from the list.")
            msgs = msgs + [{"role": "assistant", "content": r["text"]}, {"role": "user", "content": note}]
            d = None if not repeat else d
        meta = dict(llm_calls=calls, prompt_tokens=ptok, completion_tokens=ctok, ms=obs_ms + llm_ms, ms_adjust=llm_ms - real_ms,
                    raw={"llm": raws, "n_elements": len(els), "prompt_version": PROMPT_VERSION})
        if d is None:
            return Turn("error", note="invalid LLM output", **meta)
        if d["action"] != "point":
            return Turn(d["action"], **meta)
        if d["index"] not in valid:
            return Turn("error", note="invalid index", **meta)
        self.last_point = (obs["url"], d["index"])
        e = valid[d["index"]]
        rect = page.evaluate("""(i) => { const n = (globalThis.__axisObsNodes || [])[i]; if (!n) return null;
            n.scrollIntoView({block: 'center', inline: 'nearest'}); const r = n.getBoundingClientRect();
            return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; }""", d["index"])
        t = Turn("highlight", rect=rect, el={"role": e["role"], "name": e["name"], "text": d["text"]}, **meta)
        if d["irreversible"]:
            t.kind = "confirm"
            self.pending = Turn("highlight", rect=rect, el=t.el)
        return t


def _path(url: str) -> str:
    u = urlparse(url)
    return (u.path or "/") + ("?" + u.query if u.query else "")
