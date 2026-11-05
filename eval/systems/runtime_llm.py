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
import re
import time
from urllib.parse import urlparse

from eval.env import OBSERVER_JS
from eval.llm import LLMUnavailable
from eval.systems import Turn

PROMPT_VERSION = "s1-v1"
SYSTEM = """You are a website guide. A person tells you (in Korean) what they want to do on this website. You never click anything yourself; you point at ONE element on the current screen and the person clicks it. You will be called again after each step with the new screen.

Rules:
- Point only at an element from the numbered list. Reply with JSON only, no other text.
- {"action":"point","index":N,"irreversible":false} : the element the person should use next.
- Set "irreversible":true if using that element would immediately do something that cannot be undone (cancel or delete something, pay, send/post/submit data, change saved settings, log out). The person will be asked to confirm first.
- {"action":"done"} : the current screen already shows what the person asked for, or the requested action was just performed.
- {"action":"not_found"} : this website does not offer what the person wants. Do not guess: if nothing on the screen or in the site's menus plausibly leads to it, say not_found.
- For a text field, point at it; the person types the text. After typing, point at the button that submits it.
- Menus may be collapsed: a button that opens a menu can lead to more items.
- Do not repeat a step that the history shows was already done on the same screen."""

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
                     for i, h in enumerate(history))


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
        return {"action": "point", "index": j["index"], "irreversible": bool(j.get("irreversible"))}
    return None


class RuntimeLLM:
    name = "S1"
    uses_llm = True

    def __init__(self, llm, max_elements: int = 150, max_tokens: int = 40):
        self.llm, self.max_elements, self.max_tokens = llm, max_elements, max_tokens
        self.request, self.history, self.pending = "", [], None

    def setup(self, ctx, site: str):
        pass

    def begin(self, page, request) -> Turn:
        self.request, self.history, self.pending = request, [], None
        return self._decide(page)

    def after_action(self, page, did: dict) -> Turn:
        self.history.append({**did, "path": _path(did.get("url", ""))})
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
        calls, ptok, ctok, llm_ms, raws = 0, 0, 0, 0.0, []
        for attempt in range(2):
            try:
                r = self.llm.chat(msgs, self.max_tokens)
            except LLMUnavailable as e:
                return Turn("error", note=str(e), llm_calls=calls, ms=obs_ms + llm_ms, raw=raws)
            calls += 1
            ptok += r["prompt_tokens"]
            ctok += r["completion_tokens"]
            llm_ms += r["ms"]
            raws.append({"text": r["text"], "cached": r["cached"]})
            d = parse(r["text"])
            if d and (d["action"] != "point" or d["index"] in valid):
                break
            msgs = msgs + [{"role": "assistant", "content": r["text"]},
                           {"role": "user", "content": "Invalid. Reply with one JSON object; index must be a number from the list."}]
            d = None
        meta = dict(llm_calls=calls, prompt_tokens=ptok, completion_tokens=ctok, ms=obs_ms + llm_ms,
                    raw={"llm": raws, "n_elements": len(els), "prompt_version": PROMPT_VERSION})
        if d is None:
            return Turn("error", note="invalid LLM output", **meta)
        if d["action"] != "point":
            return Turn(d["action"], **meta)
        e = valid[d["index"]]
        rect = page.evaluate("""(i) => { const n = (globalThis.__axisObsNodes || [])[i]; if (!n) return null;
            n.scrollIntoView({block: 'center', inline: 'nearest'}); const r = n.getBoundingClientRect();
            return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; }""", d["index"])
        t = Turn("highlight", rect=rect, el={"role": e["role"], "name": e["name"]}, **meta)
        if d["irreversible"]:
            t.kind = "confirm"
            self.pending = Turn("highlight", rect=rect, el=t.el)
        return t


def _path(url: str) -> str:
    u = urlparse(url)
    return (u.path or "/") + ("?" + u.query if u.query else "")
