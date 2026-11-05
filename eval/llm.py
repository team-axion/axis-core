"""학교 서버 LLM(OpenAI 호환, qwen35-9b) 클라이언트 + 디스크 캐시.

- temperature 0, enable_thinking=false. 다른 LLM/유료 API는 안 씀.
- 캐시 키 = 요청 본문(model, messages, max_tokens, ...)의 sha256. 같은 프롬프트는 서버에 다시 안 보낸다.
  캐시에는 응답 글자, 토큰 수, 처음 잰 지연(ms)이 있다. 지연 통계는 처음 잰 값을 쓴다(캐시 적중이어도).
- 동시 요청 제한은 호출하는 쪽(작업자 수 <= 3, 작업자마다 순차)이 지킨다.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("AXIS_LLM_URL", "http://localhost:18001/v1")
MODEL = os.environ.get("AXIS_LLM_MODEL", "qwen35-9b")
CACHE = Path(__file__).resolve().parent / "cache" / "llm"


class LLMUnavailable(RuntimeError):
    pass


def available(timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(URL + "/models", timeout=timeout) as r:
            return any(m.get("id") == MODEL for m in json.loads(r.read()).get("data", []))
    except Exception:  # noqa: BLE001
        return False


class LLM:
    def __init__(self, cache_dir: Path = CACHE, cache_only: bool = False, timeout: float = 90.0):
        self.cache_dir, self.cache_only, self.timeout = Path(cache_dir), cache_only, timeout
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def body(self, messages: list[dict], max_tokens: int) -> dict:
        return {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": max_tokens,
                "chat_template_kwargs": {"enable_thinking": False}}

    def chat(self, messages: list[dict], max_tokens: int = 60) -> dict:
        """-> {text, prompt_tokens, completion_tokens, ms, cached}"""
        body = self.body(messages, max_tokens)
        key = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / key[:2] / f"{key}.json"
        if path.exists():
            return {**json.loads(path.read_text(encoding="utf-8")), "cached": True}
        if self.cache_only:
            raise LLMUnavailable("cache miss (cache-only)")
        last = None
        for attempt in range(3):
            t0 = time.perf_counter()
            try:
                req = urllib.request.Request(URL + "/chat/completions", data=json.dumps(body).encode(),
                                             headers={"content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    j = json.loads(r.read())
                ms = round((time.perf_counter() - t0) * 1000, 1)
                u = j.get("usage") or {}
                out = {"text": j["choices"][0]["message"]["content"] or "", "prompt_tokens": u.get("prompt_tokens", 0),
                       "completion_tokens": u.get("completion_tokens", 0), "ms": ms, "key": key}
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
                return {**out, "cached": False}
            except (urllib.error.URLError, TimeoutError, ConnectionError, KeyError) as e:
                last = e
                time.sleep(2 * (attempt + 1))
        raise LLMUnavailable(f"LLM call failed: {last}")
