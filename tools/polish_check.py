#!/usr/bin/env python3
"""문장 다듬기(윤문) 전후 비교: 숫자, 인용, 자리표시, 식별자, LaTeX 명령이 그대로인지 검사한다(LLM/네트워크 없음).

    python tools/polish_check.py                 # main 브랜치 판과 지금 작업 파일 비교 (기본 3개 파일)
    python tools/polish_check.py --base HEAD~1   # 비교 기준 커밋 바꾸기
    python tools/polish_check.py --before a.tex --after b.tex   # 파일 두 개 직접 비교

기본 대상: slides/script.md.tmpl, slides/build.py, report/main.tex.
토큰 종류마다 전후 멀티셋(개수까지)이 같아야 통과한다. 하나라도 다르면 종료 코드 1.
- num: 숫자 토큰(단위 %, %p, ms, s, 배 등 붙은 채로). 자리표시/인용/참조 안의 숫자는 빼고 센다.
- ph: {{키}} 자리표시(대본, build.py F("...")),  nm: \\nm{키},  cite: \\cite*{키},  ref: \\ref/\\label 인자
- cmd: LaTeX 명령 이름(\\textbf, \\judg, \\infer, \\todo ...),  id: 라틴 문자 토큰(코드 식별자, 영어 이름, 약어)
- count: 한글 수량 표현(세 가지, 두 번, 한 번 ...)
build.py는 문자열 상수만 비교하고, 문자열을 지운 AST(코드 구조)가 같아야 한다(배치/좌표/색은 못 바꿈).

일부러 바꾼 토큰(슬라이드에 S0/S1 뜻 풀기, 본문 \\textbf 빼기 등)은 --expect JSON에 적는다:
    {"base": "<커밋>", "files": {"report/main.tex": {"cmd": {"textbf": -9}, "why": "..."}}}
값은 (after - before) 개수 차이이고, 실제 차이가 적힌 것과 정확히 같아야 통과한다. base 커밋이 --base와 다르면 안 쓴다.
num, ph, nm, cite, ref는 --expect로도 못 바꾼다(숫자와 키는 언제나 그대로).
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["slides/script.md.tmpl", "slides/build.py", "report/main.tex"]

PH = re.compile(r"\{\{([A-Za-z0-9_.+\-]+)\}\}")
NM = re.compile(r"\\nm\{([^}]*)\}")
CITE = re.compile(r"\\cite[a-z]*\*?(?:\[[^]]*\])*\{([^}]*)\}")
REF = re.compile(r"\\(?:ref|label|eqref)\{([^}]*)\}")
CMD = re.compile(r"\\([A-Za-z]+|[%&_#${}\\])")
NUM = re.compile(r"(?<![A-Za-z0-9_])\d+(?:[.,:]\d+)*\s?(?:%p|\\%p|\\%|%|ms|s\b|배|×)?")
LATIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:[./+\-'][A-Za-z0-9_]+)*")
# 관형 수사 + 띄어 쓴 다음 낱말 첫 글자("세 가지로" -> 세가, "두 시스템에" -> 두시), 또는 홀로 선 수사(+조사)
COUNT = re.compile(r"(?<![가-힣])(?:(한|두|세|네|다섯|여섯|첫) ([가-힣])"
                   r"|(하나|둘|셋|넷|첫째|둘째|셋째|넷째)(?=[은는이가를도만와과의로,.\s]|$))")


def tokens(text: str) -> dict[str, Counter]:
    out = {
        "ph": Counter(PH.findall(text)),
        "nm": Counter(NM.findall(text)),
        "cite": Counter(k.strip() for ks in CITE.findall(text) for k in ks.split(",")),
        "ref": Counter(REF.findall(text)),
        "cmd": Counter(CMD.findall(text)),
    }
    # 숫자/식별자는 자리표시, 참조, 명령 이름을 지운 뒤 센다(키 안의 숫자는 위에서 이미 셈)
    rest = PH.sub(" ", text)
    rest = NM.sub(" ", rest)
    rest = CITE.sub(" ", rest)
    rest = REF.sub(" ", rest)
    rest = re.sub(r"\\(?:input|includegraphics|usepackage|documentclass)(?:\[[^]]*\])?\{[^}]*\}", " ", rest)
    rest = CMD.sub(" ", rest)
    out["num"] = Counter(re.sub(r"\s", "", m.group()) for m in NUM.finditer(rest))
    out["id"] = Counter(LATIN.findall(rest))
    out["count"] = Counter(m.group(3) or m.group(1) + m.group(2) for m in COUNT.finditer(rest))
    return out


def py_strings(src: str) -> tuple[str, str]:
    """(문자열 상수를 줄바꿈으로 이은 것, 문자열을 지운 AST 덤프). docstring도 문자열로 본다."""
    tree = ast.parse(src)
    strs = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            strs.append(node.value)
            node.value = "<S>"
    return "\n".join(strs), ast.dump(tree, include_attributes=False)


STRICT = ("num", "ph", "nm", "cite", "ref")


def compare(name: str, before: str, after: str, expect: dict | None = None) -> list[str]:
    expect = expect or {}
    problems = []
    if name.endswith(".py"):
        before, code_b = py_strings(before)
        after, code_a = py_strings(after)
        if code_b != code_a:
            problems.append("코드 구조(문자열 밖)가 바뀜: build.py는 문자열만 고칠 것")
    tb, ta = tokens(before), tokens(after)
    for kind in ("num", "ph", "nm", "cite", "ref", "cmd", "id", "count"):
        delta = {k: ta[kind][k] - tb[kind][k] for k in set(tb[kind]) | set(ta[kind]) if ta[kind][k] != tb[kind][k]}
        want = {} if kind in STRICT else expect.get(kind, {})
        if delta != want:
            lost, new = tb[kind] - ta[kind], ta[kind] - tb[kind]
            msg = f"{kind}: 사라짐 {dict(lost)} / 새로 생김 {dict(new)}"
            if want:
                msg += f" (--expect에 적힌 차이 {want}와 다름)"
            problems.append(msg)
    # 자리표시 순서: 개수가 같아도 순서가 바뀌면 문장 속 숫자 짝이 바뀌었을 수 있음(같은 줄 안에서만 바꿨는지 확인용)
    for kind, rx in (("ph", PH), ("nm", NM)):
        ob, oa = rx.findall(before), rx.findall(after)
        if Counter(ob) == Counter(oa) and ob != oa:
            problems.append(f"{kind} 순서가 바뀜(의미가 같은지 사람이 확인): 처음 다른 곳 "
                            f"{next((b, a) for b, a in zip(ob, oa) if b != a)}")
    return problems


def change_rate(before: str, after: str) -> float:
    sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return 1 - sm.ratio()


def git_show(rev: str, rel: str) -> str:
    return subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="main", help="비교 기준 git 리비전 (기본 main)")
    ap.add_argument("--before")
    ap.add_argument("--after")
    ap.add_argument("--expect", help="일부러 바꾼 토큰 차이 JSON (모듈 설명 참고)")
    ap.add_argument("files", nargs="*", help=f"저장소 기준 경로 (기본 {' '.join(FILES)})")
    a = ap.parse_args()
    if a.before or a.after:
        pairs = [(a.after, Path(a.before).read_text(encoding="utf-8"), Path(a.after).read_text(encoding="utf-8"))]
    else:
        pairs = [(rel, git_show(a.base, rel), (ROOT / rel).read_text(encoding="utf-8")) for rel in (a.files or FILES)]
    expect = {}
    if a.expect:
        spec = json.loads(Path(a.expect).read_text(encoding="utf-8"))
        rev = lambda r: subprocess.run(["git", "rev-parse", r], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if a.before or rev(spec["base"]) == rev(a.base):
            expect = spec["files"]
        else:
            print(f"--expect의 base {spec['base']}가 --base {a.base}와 달라 무시함")
    bad = 0
    for name, before, after in pairs:
        probs = compare(name, before, after, expect.get(name))
        t = tokens(py_strings(after)[0] if name.endswith(".py") else after)
        counts = " ".join(f"{k}={sum(v.values())}" for k, v in t.items())
        status = "OK  " if not probs else "FAIL"
        print(f"{status} {name}  변경률 {change_rate(before, after):.1%}  ({counts})")
        for p in probs:
            print(f"     - {p}")
        bad += bool(probs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
