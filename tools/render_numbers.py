"""results/numbers.json(tools/make_numbers.py)을 대본/보고서/docs에 채운다(README는 손으로 쓴 문서라 채우지 않는다). 숫자를 손으로 옮겨 적지 않으려고.

    python tools/make_numbers.py && python tools/render_numbers.py

채우는 곳(모두 자리표시 {{키}} = numbers.json의 text):
1. 템플릿 파일 X.tmpl -> X 전체 (TEMPLATES). 예: slides/script.md.tmpl -> slides/script.md. X는 손으로 고치지 말 것.
2. 마크다운 블록(BLOCK_FILES): 문서 안의
       <!-- numbers:이름 ... -->
       (생성된 내용)
       <!-- /numbers -->
   사이를 tools/numbers_blocks/이름.md를 채운 것으로 바꾼다. 블록 밖 글은 그대로라 다른 사람이 같은 문서를 고쳐도 된다.
3. LaTeX: report/numbers.tex에 키마다 매크로. main.tex에서 \\nm{fresh.S0.succ.pct}\\%처럼 쓴다(없는 키면 컴파일 오류).

검사(--check): 다시 렌더했을 때 파일이 바뀌면 종료 코드 1. tests/test_numbers.py가 같은 함수를 쓴다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUMBERS = ROOT / "results" / "numbers.json"
TEMPLATES = [("slides/script.md.tmpl", "slides/script.md")]
BLOCK_FILES = ["docs/eval.md", "docs/realsite.md"]
BLOCK_DIR = ROOT / "tools" / "numbers_blocks"
TEX = "report/numbers.tex"

PH = re.compile(r"\{\{([A-Za-z0-9_.+\-]+)\}\}")
# 본문에 다른 블록의 여는 표시가 끼면 안 맞음(닫는 표시를 빠뜨려도 다음 블록까지 먹지 않게)
BLOCK = re.compile(r"(<!-- numbers:([\w-]+)[^\n]*-->\n)((?:(?!<!-- numbers:).)*?)(<!-- /numbers -->)", re.S)
OPEN, CLOSE = re.compile(r"<!-- numbers:[\w-]+"), re.compile(r"<!-- /numbers -->")


def load(path: Path = NUMBERS) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def fill(src: str, nums: dict, where: str = "") -> str:
    def sub(m):
        k = m.group(1)
        if k not in nums:
            raise KeyError(f"{where}: numbers.json에 없는 키 {k!r}")
        return nums[k]["text"]
    out = PH.sub(sub, src)
    left = re.findall(r"\{\{[^}]*\}\}", out)
    if left:
        raise ValueError(f"{where}: 키 이름에 못 쓰는 글자가 있는 자리표시 {left[:3]} (허용: 영문 숫자 _ . + -)")
    return out


def render_blocks(text: str, nums: dict, where: str = "") -> str:
    n_open, n_close, n_ok = len(OPEN.findall(text)), len(CLOSE.findall(text)), len(BLOCK.findall(text))
    if not n_open == n_close == n_ok:
        raise ValueError(f"{where}: numbers 블록 표시가 안 맞음(여는 {n_open}, 닫는 {n_close}, 짝 {n_ok})")
    def sub(m):
        tmpl = (BLOCK_DIR / f"{m.group(2)}.md").read_text(encoding="utf-8")
        body = fill(tmpl, nums, f"{where} 블록 {m.group(2)}")
        return m.group(1) + body.rstrip("\n") + "\n" + m.group(4)
    return BLOCK.sub(sub, text)


def tex_value(text: str) -> str:
    m = re.fullmatch(r"p ([=<]) ([\d.]+)", text)
    if m:                                                # p 값은 수식
        return f"$p{m.group(1)}{m.group(2)}$"
    t = re.sub(r"([\\{}$&#%_~^])", lambda c: {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}",
                                               "^": r"\textasciicircum{}"}.get(c.group(1), "\\" + c.group(1)), text)
    return re.sub(r"(?<=\d)-(?=\d)", "--", t)          # 범위 1,134-1,336 -> en dash


def render_tex(nums: dict) -> str:
    lines = ["% 자동 생성: python tools/render_numbers.py (results/numbers.json). 손으로 고치지 말 것.",
             "% 쓰기: \\nm{키}. 키와 출처는 results/numbers.json.",
             "\\makeatletter"]
    lines += [f"\\@namedef{{axn@{k}}}{{{tex_value(v['text'])}}}" for k, v in nums.items()]
    lines += ["\\makeatother",
              "\\newcommand{\\nm}[1]{\\ifcsname axn@#1\\endcsname\\csname axn@#1\\endcsname"
              "\\else\\errmessage{numbers.tex: no key #1}\\fi}", ""]
    return "\n".join(lines)


def outputs(nums: dict) -> dict[str, str]:
    """{상대 경로: 렌더된 전체 내용}."""
    out = {}
    for src, dst in TEMPLATES:
        out[dst] = fill((ROOT / src).read_text(encoding="utf-8"), nums, src)
    for f in BLOCK_FILES:
        out[f] = render_blocks((ROOT / f).read_text(encoding="utf-8"), nums, f)
    out[TEX] = render_tex(nums)
    return out


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    for rel, body in outputs(load()).items():
        p = ROOT / rel
        if p.exists() and p.read_text(encoding="utf-8") == body:
            continue
        stale.append(rel)
        if not check:
            p.write_text(body, encoding="utf-8")
            print(f"wrote {rel}")
    if check and stale:
        print("렌더 결과와 다름(python tools/render_numbers.py로 다시 만들 것): " + ", ".join(stale))
        return 1
    if not stale:
        print("모두 최신")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
