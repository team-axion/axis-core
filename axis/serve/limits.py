"""요청 제한 (ASGI 미들웨어, 메모리에만): 클라이언트 IP별 토큰 버킷 + 본문 크기 + POST는 JSON만.

- 토큰 버킷: 초당 rate개씩 차고 최대 burst개. 비면 429 + Retry-After.
- 본문: Content-Length가 max_body보다 크면 바로 413, 없거나 거짓이면 읽으면서 세다가 넘는 순간 413.
- POST content-type이 application/json이 아니면 415. JSON은 CORS preflight를 거치므로 다른 사이트 페이지가
  '단순 요청'(text/plain, form)으로 몰래 보내는 길을 막는다.
CORS 미들웨어보다 안쪽에 둬서 429/413/415 응답에도 CORS 헤더가 붙는다(위젯이 오류를 읽을 수 있게).
"""
from __future__ import annotations

import json
import threading
import time

from starlette.exceptions import HTTPException


class TokenBucket:
    def __init__(self, rate: float, burst: int, clock=time.monotonic, max_keys: int = 10000):
        self.rate, self.burst, self.clock, self.max_keys = rate, burst, clock, max_keys
        self.b: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def take(self, key: str) -> bool:
        now = self.clock()
        with self.lock:
            tokens, last = self.b.get(key, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - last) * self.rate)
            ok = tokens >= 1
            self.b[key] = (tokens - 1 if ok else tokens, now)
            if len(self.b) > self.max_keys:   # 오래 안 온 키(가득 찼을 것)부터 버림
                for k in sorted(self.b, key=lambda k: self.b[k][1])[: len(self.b) // 2]:
                    del self.b[k]
            return ok


class TooLarge(HTTPException):
    """FastAPI 본문 파서는 일반 예외를 400으로 바꾸지만 HTTPException은 그대로 413으로 내보낸다."""
    def __init__(self, limit: int):
        super().__init__(413, f"body over {limit} bytes")


async def _reply(send, status: int, detail: str, headers: list = ()) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *headers]})
    await send({"type": "http.response.body", "body": body})


class Limits:
    def __init__(self, app, max_body: int = 256 * 1024, rate: float = 50.0, burst: int = 200):
        self.app, self.max_body = app, max_body
        self.bucket = TokenBucket(rate, burst)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ip = (scope.get("client") or ("?",))[0]
        if not self.bucket.take(ip):
            return await _reply(send, 429, "too many requests", [(b"retry-after", b"1")])
        h = dict(scope.get("headers") or [])
        try:
            length = int(h.get(b"content-length", b"0"))
        except ValueError:
            return await _reply(send, 400, "bad content-length")
        if length > self.max_body:
            return await _reply(send, 413, f"body over {self.max_body} bytes")
        if scope["method"] == "POST" and not h.get(b"content-type", b"").split(b";")[0].strip().lower() == b"application/json":
            return await _reply(send, 415, "POST body must be application/json")
        seen = 0

        async def counted():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.max_body:
                    raise TooLarge(self.max_body)
            return msg

        started = False

        async def tracked_send(msg):
            nonlocal started
            started = started or msg["type"] == "http.response.start"
            await send(msg)

        try:
            await self.app(scope, counted, tracked_send)
        except TooLarge:
            if not started:
                await _reply(send, 413, f"body over {self.max_body} bytes")
