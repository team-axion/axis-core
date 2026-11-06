"""robots.txt 받기 (RFC 9309 §2.3.1). 빌더 Robots와 실사이트 예의 장치(siteguard)가 같이 쓴다.

  2xx                 → 파싱해서 규칙
  401 / 403           → 전부 금지 (RFC는 4xx를 '허용 가능'으로 두지만, 접근 거부는 보수적으로 금지 — 기존 정책 유지)
  그 밖의 4xx (404 등) → 전부 허용 (RFC: MAY access)
  429 / 503           → Retry-After(없으면 RETRY_DEFAULT_S)만큼 쉬고 MAX_TRIES번까지 다시. 그래도 안 되면 전부 금지
  그 밖의 5xx, 연결 실패, 시간 초과 → 전부 금지 (RFC: MUST assume complete disallow). 예전 빌더는 이걸 전부 허용으로 봤다
반환: (규칙 목록 | None(=전부 허용), 상태 문구). 규칙 목록은 묶음마다 하나(axis.crawl.robots rules_for 결과), 전부 통과해야 허용.
"""
from __future__ import annotations

import email.utils
import time
import urllib.error
import urllib.request

from ..crawl import robots as RB

UA_NAME = "AXIS-builder"
MAX_TRIES = 2                  # 처음 + 다시 1번
RETRY_DEFAULT_S = 5.0
RETRY_CAP_S = 60.0             # Retry-After가 이보다 길면 기다리지 않고 금지로 끝냄(빌드 하나를 붙잡지 않게)
DISALLOW_ALL = [[(False, 1, RB._compile("/"))]]


def retry_after_s(value: str | None, default: float = RETRY_DEFAULT_S) -> float:
    """Retry-After: 초(정수) 또는 HTTP 날짜. 못 읽으면 default."""
    if not value:
        return default
    v = value.strip()
    if v.isdigit():
        return float(v)
    try:
        dt = email.utils.parsedate_to_datetime(v)
        return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError):
        return default


def fetch(url: str, agents: list[str], timeout: float = 10, sleep=time.sleep, log=print) -> tuple[list | None, str]:
    for attempt in range(1, MAX_TRIES + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA_NAME}), timeout=timeout) as r:
                g = RB.parse(r.read().decode("utf-8", "replace"))
            return [RB.rules_for(g, ag) for ag in agents], f"loaded {url}"
        except urllib.error.HTTPError as e:
            code = e.code
            if code in (401, 403):
                return DISALLOW_ALL, f"HTTP {code} -> disallow all"
            if code in (429, 503):
                wait = retry_after_s(e.headers.get("Retry-After") if e.headers else None)
                if attempt < MAX_TRIES and wait <= RETRY_CAP_S:
                    log(f"[robots] HTTP {code}, Retry-After {wait:.0f}s -> waiting, then retry {attempt + 1}/{MAX_TRIES}")
                    sleep(wait)
                    continue
                return DISALLOW_ALL, f"HTTP {code} (after {attempt} tries) -> disallow all"
            if 500 <= code:
                return DISALLOW_ALL, f"HTTP {code} -> disallow all (RFC 9309 server error)"
            return None, f"HTTP {code} -> allow all"
        except Exception as e:  # noqa: BLE001 - 연결 실패, 시간 초과, DNS
            return DISALLOW_ALL, f"unreachable ({type(e).__name__}) -> disallow all (RFC 9309)"
    return DISALLOW_ALL, "unreachable -> disallow all"
