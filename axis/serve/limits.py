"""요청 제한 (ASGI 미들웨어, 메모리에만): 클라이언트 IP별 토큰 버킷 + 본문 크기 + POST는 JSON만.

- 토큰 버킷: 초당 rate개씩 차고 최대 burst개. 비면 429 + Retry-After.
- 본문: Content-Length가 max_body보다 크면 바로 413, 없거나 거짓이면 읽으면서 세다가 넘는 순간 413.
- POST content-type이 application/json이 아니면 415. JSON은 CORS preflight를 거치므로 다른 사이트 페이지가
  '단순 요청'(text/plain, form)으로 몰래 보내는 길을 막는다.
CORS 미들웨어보다 안쪽에 둬서 429/413/415 응답에도 CORS 헤더가 붙는다(위젯이 오류를 읽을 수 있게).
- 클라이언트 IP: 기본은 소켓 상대 주소(scope.client). 리버스 프록시 뒤면 proxy_hops=N(믿는 프록시 수)과 trusted(프록시 주소 CIDR)를 준다:
  상대 주소가 trusted 안일 때만 X-Forwarded-For를 보고, 오른쪽에서 N번째 값을 쓴다(right-most-N: 왼쪽 값은 클라이언트가 마음대로
  쓸 수 있고, 오른쪽 N개는 믿는 프록시들이 붙인 것). 값이 N개보다 적거나 IP 모양이 아니면 상대 주소(속이기 실패 = 프록시 IP 하나로 셈).
HostAllow: Host 헤더 허용 목록(DNS rebinding 막기, docs/security.md §11). 목록이 없으면 검사 안 함(예전 동작).
"""
from __future__ import annotations

import ipaddress
import json
import threading
import time
from typing import Optional, Sequence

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


LOOPBACK = ("127.0.0.0/8", "::1/128")


def parse_nets(nets: Sequence[str]) -> list:
    return [ipaddress.ip_network(n.strip(), strict=False) for n in nets if n and n.strip()]


def _ip(v: str):
    try:
        return ipaddress.ip_address(v.strip().strip("[]"))
    except ValueError:
        return None


def client_ip(scope, hops: int = 0, trusted: Sequence = ()) -> str:
    """요청한 클라이언트 IP(문자열). hops=0이면 소켓 상대 주소 그대로(X-Forwarded-For 무시, 기본)."""
    peer = (scope.get("client") or ("?",))[0]
    if hops <= 0:
        return peer
    pip = _ip(peer)
    if pip is None or not any(pip in n for n in trusted):
        return peer                         # 믿는 프록시가 아닌 곳에서 바로 온 요청: 헤더를 안 믿음
    xff = [v for k, v in scope.get("headers") or [] if k == b"x-forwarded-for"]
    parts = [p.strip() for p in b",".join(xff).decode("latin-1").split(",") if p.strip()]
    if len(parts) < hops:
        return peer
    cand = _ip(parts[-hops])
    return str(cand) if cand is not None else peer


class Limits:
    def __init__(self, app, max_body: int = 256 * 1024, rate: float = 50.0, burst: int = 200, proxy_hops: int = 0,
                 trusted_proxies: Sequence[str] = LOOPBACK):
        self.app, self.max_body = app, max_body
        self.bucket = TokenBucket(rate, burst)
        self.hops, self.trusted = proxy_hops, parse_nets(trusted_proxies)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ip = client_ip(scope, self.hops, self.trusted)
        scope.setdefault("state", {})["client_ip"] = ip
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


def host_of(raw: str) -> str:
    """Host 헤더 값 -> 소문자 호스트(포트 뗌, IPv6는 [..] 안쪽)."""
    raw = raw.strip().lower()
    if raw.startswith("["):
        return raw[1:raw.find("]")] if "]" in raw else raw
    return raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw


def host_allowed(host: str, allowed: Sequence[str]) -> bool:
    """allowed: 정확한 이름 또는 '*.example.org'(하위 도메인만). '*' 하나는 전부 허용(쓰지 말 것, 검사 끔과 같음)."""
    for a in allowed:
        a = a.strip().lower().strip("[]")
        if a == "*" or host == a or (a.startswith("*.") and host.endswith(a[1:])):
            return True
    return False


class HostAllow:
    """Host 헤더가 목록에 없으면 400(맨 바깥 미들웨어: CORS preflight도 여기서 막힘). Host 없는 HTTP/1.0 요청도 400."""

    def __init__(self, app, allowed: Optional[Sequence[str]] = None):
        self.app, self.allowed = app, [a for a in (allowed or []) if a.strip()]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.allowed:
            return await self.app(scope, receive, send)
        raw = next((v.decode("latin-1") for k, v in scope.get("headers") or [] if k == b"host"), "")
        if not raw or not host_allowed(host_of(raw), self.allowed):
            return await _reply(send, 400, "host not allowed")
        return await self.app(scope, receive, send)
