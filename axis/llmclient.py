"""학교 서버 LLM(OpenAI 호환, 기본 http://localhost:18001/v1, qwen35-9b) 얇은 클라이언트. 표준 라이브러리만 쓴다.

- temperature 0, thinking 끔(chat_template_kwargs.enable_thinking=false) 고정.
- 동시 요청은 프로세스 전체에서 최대 3개(서버를 여러 에이전트가 같이 씀).
- 디스크 캐시(선택): 키 = sha256(url 빼고 요청 본문 전체). 처음 호출 때 잰 지연/토큰을 같이 저장해서
  캐시로 다시 돌려도 지연 숫자는 실제 첫 호출 값이 남는다. 서버(axis.serve)는 사용자 요청문을 디스크에 남기지 않게
  캐시 없이 쓴다.
- 네트워크 오류/5xx는 짧게 다시 시도한다. JSON 형식 검사/재요청은 부르는 쪽(라벨러) 몫.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DEFAULT_URL = os.environ.get("AXIS_LLM_URL", "http://localhost:18001/v1")
DEFAULT_MODEL = os.environ.get("AXIS_LLM_MODEL", "qwen35-9b")
MAX_CONCURRENT = 3
_sem = threading.BoundedSemaphore(MAX_CONCURRENT)


@dataclass
class Reply:
    text: str
    latency_ms: float          # 첫 호출 때 잰 서버 왕복 시간(캐시 hit이어도 그 값)
    tokens_in: int
    tokens_out: int
    cached: bool


class LLMError(RuntimeError):
    pass


def available(url: str = DEFAULT_URL, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/models", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


class LLM:
    def __init__(self, url: str = DEFAULT_URL, model: str = DEFAULT_MODEL, cache_dir: Optional[Path] = None,
                 timeout: float = 60.0, retries: int = 2):
        self.url, self.model, self.timeout, self.retries = url.rstrip("/"), model, timeout, retries
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.calls = self.hits = self.tokens_in = self.tokens_out = 0
        self._lock = threading.Lock()

    def body(self, messages: list[dict], max_tokens: int) -> dict:
        return {"model": self.model, "temperature": 0, "max_tokens": max_tokens, "messages": messages,
                "chat_template_kwargs": {"enable_thinking": False}}

    def _cache_path(self, body: dict) -> Optional[Path]:
        if not self.cache_dir:
            return None
        key = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return self.cache_dir / key[:2] / f"{key}.json"

    def chat(self, messages: list[dict], max_tokens: int = 400, use_cache: bool = True) -> Reply:
        body = self.body(messages, max_tokens)
        cp = self._cache_path(body) if use_cache else None
        if cp and cp.exists():
            try:
                d = json.loads(cp.read_text(encoding="utf-8"))
                with self._lock:
                    self.hits += 1
                return Reply(d["text"], d["latency_ms"], d["tokens_in"], d["tokens_out"], True)
            except (ValueError, KeyError):
                pass                                  # 깨진 캐시 파일은 없는 셈 치고 다시 부른다
        data = json.dumps(body).encode()
        err: Exception | None = None
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(self.url + "/chat/completions", data, {"Content-Type": "application/json"})
            if not _sem.acquire(timeout=self.timeout):     # 동시 3개가 다 차 있으면 timeout까지만 기다림
                raise LLMError(f"동시 요청 {MAX_CONCURRENT}개가 {self.timeout}초 동안 안 비었음")
            try:
                t0 = time.perf_counter()
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    d = json.load(r)
                ms = (time.perf_counter() - t0) * 1000
                text = d["choices"][0]["message"]["content"] or ""
                u = d.get("usage") or {}
                tin, tout = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
                break
            except urllib.error.HTTPError as e:
                err = e
                if e.code < 500 and e.code != 429:
                    raise LLMError(f"HTTP {e.code}: {e.read()[:200]!r}") from e
            except Exception as e:  # noqa: BLE001  (연결/timeout/잘린 응답/JSON 아님/모양이 다른 본문 전부 LLMError로)
                err = e
            finally:
                _sem.release()
            if attempt < self.retries:
                time.sleep(1.0 * (attempt + 1))
        else:
            raise LLMError(f"LLM 호출 실패({self.retries + 1}회): {err}")
        rep = Reply(str(text), round(ms, 1), tin, tout, False)
        with self._lock:
            self.calls += 1
            self.tokens_in += rep.tokens_in
            self.tokens_out += rep.tokens_out
        if cp:
            cp.parent.mkdir(parents=True, exist_ok=True)
            tmp = cp.with_name(f"{cp.name}.{os.getpid()}.{threading.get_ident()}.tmp")   # 쓰다 죽어도 반쪽 파일이 안 남게
            tmp.write_text(json.dumps({"model": self.model, "messages": messages, "max_tokens": max_tokens,
                                      "text": text, "latency_ms": rep.latency_ms, "tokens_in": rep.tokens_in,
                                      "tokens_out": rep.tokens_out}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, cp)
        return rep


_json_block = re.compile(r"\{.*\}|\[.*\]", re.S)


def parse_json(text: str):
    """모델 출력에서 JSON 하나를 꺼낸다(```json 울타리, 앞뒤 말 허용). 실패하면 ValueError."""
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    m = _json_block.search(t)
    if not m:
        raise ValueError("JSON 없음")
    return json.loads(m.group(0))
