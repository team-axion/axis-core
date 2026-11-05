"""robots.txt 해석(RFC 9309 규칙): user-agent 묶음, Allow/Disallow, '*'(아무 글자), 끝의 '$', 가장 긴 규칙이 이김(같으면 Allow).

urllib.robotparser는 '*'/'$'를 모르고 첫 규칙이 이겨서 gov.uk의 'Disallow: /search/all*'을 못 막았다
(평가 하네스 2026-11-06 실측, 빌더도 같은 구멍 - docs/review-1.md). 빌더(axis/build/build.py)와 평가(eval/env.py)가 같이 쓴다.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

Rule = tuple[bool, int, re.Pattern]          # (allow, 규칙 길이, 정규식)


def _compile(v: str) -> re.Pattern:
    end = v.endswith("$")
    pat = re.escape(v[:-1] if end else v).replace(r"\*", ".*")
    return re.compile("^" + pat + ("$" if end else ""))


def parse(text: str) -> dict[str, list[Rule]]:
    """user-agent(소문자) -> 규칙들. 연달아 나온 user-agent 줄은 한 묶음을 같이 쓴다."""
    groups: dict[str, list[Rule]] = {}
    agents: list[str] = []
    in_rules = False
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(v.lower())
            groups.setdefault(v.lower(), [])
        elif k in ("allow", "disallow"):
            in_rules = True
            if v:                                 # 빈 Disallow = 전부 허용(규칙 없음)
                for a in agents:
                    groups[a].append((k == "allow", len(v), _compile(v)))
        elif agents:
            in_rules = True
    return groups


def rules_for(groups: dict[str, list[Rule]], agent: str = "*") -> list[Rule]:
    """그 user-agent 묶음, 없으면 '*' 묶음."""
    return groups.get(agent.lower(), groups.get("*", []))


def allowed(rules: list[Rule], url: str) -> bool:
    u = urlparse(url)
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    best = None
    for allow, n, rx in rules:
        if rx.match(path) and (best is None or n > best[1] or (n == best[1] and allow)):
            best = (allow, n)
    return best is None or best[0]
