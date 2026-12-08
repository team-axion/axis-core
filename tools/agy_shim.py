"""agy CLI -> OpenAI 호환 /v1/chat/completions 어댑터 (평가용, 로컬 127.0.0.1 전용).

API 키가 없어서 `agy --print`로 Gemini를 부른다. axis/llmclient.py가 AXIS_LLM_URL로 이 서버를 보게 하면 평가 코드는 그대로다.
    python tools/agy_shim.py --port 18101 --model gemini-4-hydrogen-low
    AXIS_LLM_URL=http://127.0.0.1:18101/v1 AXIS_LLM_MODEL=gemini-4-hydrogen-low python -m eval.run ...

알아둘 점(문서 docs/gemini-hydrogen.md에 같은 내용):
- agy는 에이전트 CLI라 호출마다 시스템 프롬프트 약 2.3만 토큰이 붙는다. 호출당 약 7초(그중 모델 약 2.5초), 지연 숫자는 Qwen과 비교하지 않는다.
- temperature, max_tokens, enable_thinking은 못 정한다(무시). 같은 요청도 답이 달라질 수 있어서 결과 캐시는 첫 응답을 고정한다.
- 호출은 빈 작업 폴더(/tmp/agy-shim-cwd)에서 하고 도구를 쓰지 말라는 한 줄을 앞에 붙인다.
- 요청 본문은 디스크에 남기지 않는다(토큰 수와 지연만 jsonl 기록).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import re
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CWD = Path("/tmp/agy-shim-cwd")
PREFIX = ("너는 일반 텍스트 완성 API로 쓰인다. 도구, 파일, 웹을 쓰지 말고 아래 대화에만 답해라. "
          "요청된 출력 형식(숫자 하나, JSON 등)만 그대로 출력해라.\n\n")
LOCK = threading.Lock()
STATS = {"calls": 0, "fail": 0, "tokens": 0}
LOG: Path | None = None
MODEL = "gemini-4-hydrogen-low"
GATE = threading.BoundedSemaphore(5)


QLOCK = threading.Lock()
QSTATE = {"last": 0.0}
FIVE_MIN, WEEK_MIN = 3, 2           # 남은 한도가 이 % 이하면 기다린다(평가 결과에 한도 오류가 섞이지 않게)


def usage_lines() -> dict:
    p = subprocess.run(["agy", "usage"], capture_output=True, text=True, cwd=str(CWD), timeout=60)
    out = {}
    for ln in p.stdout.splitlines():
        m = re.match(r"Gemini Models\t(Weekly|Five Hour) Limit Remaining\t(\d+)%\t(\S+)", ln)
        if m:
            out[m.group(1)] = (int(m.group(2)), m.group(3))
    return out


def quota_wait() -> None:
    """남은 한도가 적으면 초기화 시각까지 잔다. 호출 스레드 전부가 같은 자물쇠에서 기다린다."""
    if time.time() - QSTATE["last"] < 25:
        return
    with QLOCK:
        while True:
            try:
                u = usage_lines()
            except Exception:  # noqa: BLE001
                return
            QSTATE["last"] = time.time()
            five, week = u.get("Five Hour"), u.get("Weekly")
            if week and week[0] <= WEEK_MIN:
                print(f"[quota] 주간 한도 {week[0]}% (초기화 {week[1]}): 10분마다 다시 확인", flush=True)
                time.sleep(600)
                continue
            if five and five[0] <= FIVE_MIN:
                try:
                    reset = datetime.fromisoformat(five[1].replace("Z", "+00:00"))
                    wait = max(60.0, (reset - datetime.now(timezone.utc)).total_seconds() + 60)
                except ValueError:
                    wait = 900.0
                print(f"[quota] 5시간 한도 {five[0]}% (초기화 {five[1]}): {int(wait)}초 대기", flush=True)
                time.sleep(wait)
                continue
            return


def render(messages: list[dict]) -> str:
    parts = []
    for m in messages:
        c = m.get("content", "")
        if isinstance(c, list):
            c = "".join(x.get("text", "") for x in c if isinstance(x, dict))
        parts.append(f"[{m.get('role', 'user')}]\n{c}")
    return PREFIX + "\n\n".join(parts)


def call_agy(prompt: str, model: str, retries: int = 2) -> tuple[str, dict, float]:
    CWD.mkdir(parents=True, exist_ok=True)
    last = ""
    for k in range(retries + 1):
        quota_wait()
        t0 = time.time()
        with GATE:
            p = subprocess.run(["agy", "--model", model, "--disable-slash-commands", "--print", prompt, "--output-format", "json"],
                               capture_output=True, text=True, cwd=str(CWD), timeout=300)
        ms = (time.time() - t0) * 1000
        try:
            j = json.loads(p.stdout.strip().splitlines()[-1])
            if j.get("status") == "SUCCESS":
                return j.get("response", ""), j.get("usage", {}), ms
            last = f"status={j.get('status')}"
        except Exception as e:  # noqa: BLE001
            last = f"parse {type(e).__name__}: {(p.stderr or p.stdout)[:120]}"
        time.sleep(2 + 3 * k)
    raise RuntimeError(last)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):  # noqa: D401
        pass

    def _send(self, code: int, obj: dict):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send(200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        elif self.path.endswith("/stats"):
            self._send(200, STATS)
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        model = body.get("model") or MODEL
        try:
            text, usage, ms = call_agy(render(body.get("messages", [])), model)
        except Exception as e:  # noqa: BLE001
            with LOCK:
                STATS["fail"] += 1
            self._send(502, {"error": str(e)})
            return
        tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
        with LOCK:
            STATS["calls"] += 1
            STATS["tokens"] += int(usage.get("total_tokens", 0))
            if LOG:
                with LOG.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": round(time.time(), 1), "model": model, "ms": round(ms), "in": tin, "out": tout,
                                        "think": usage.get("thinking_tokens", 0), "chars": len(text)}) + "\n")
        self._send(200, {"id": "agy", "object": "chat.completion", "model": model,
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": tin, "completion_tokens": tout, "total_tokens": tin + tout}})


def main() -> None:
    global LOG, MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18101)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--log", default="")
    a = ap.parse_args()
    MODEL = a.model
    LOG = Path(a.log) if a.log else None
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"agy shim on 127.0.0.1:{a.port} model={MODEL}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
