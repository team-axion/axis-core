#!/usr/bin/env python3
"""헤드라인 숫자가 results/numbers.json 하나에서만 오는지 검사(브라우저/LLM/네트워크 없음, 몇 초).

    python -m tests.test_numbers

1. results/numbers.json이 results/**에서 다시 계산한 값과 같다(tools/make_numbers.py를 다시 돌릴 필요가 없음).
2. 렌더 결과(slides/script.md, report/numbers.tex, README/docs 블록)가 최신이다(tools/render_numbers.py --check와 같음).
3. 자리표시({{키}}, \\nm{키}, F("{{키}}"))가 가리키는 키가 모두 있다.
4. 헤드라인 구간의 글자에 numbers.json에서 오지 않은 숫자가 없다: 자리표시를 지운 뒤 남은 숫자 토큰은
   설계 상수(요청 5가지, seed 3개, 상위 5개, 날짜, 발표 시간 …)로 ALLOW에 적힌 것만 허용한다.
   구간 = 대본 템플릿 '## 1.' 이후 전체, README/docs 블록 템플릿 전체, main.tex의 '% numbers:check-begin' ~ '-end',
   slides/build.py의 결과 슬라이드 함수(RESULT_SLIDES) 안 문자열과 차트 값 목록.
5. slides/midterm.pptx(core.xml 설명)와 slides/deck/index.html(meta)이 지금 numbers.json으로 빌드됐다(sha256).
새 숫자를 쓰려면 tools/make_numbers.py에 키를 더하고 자리표시로 쓴다. 설계 상수라면 ALLOW에 이유와 함께 더한다.
"""
from __future__ import annotations

import ast
import importlib.util
import re
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _tool(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MK = _tool("make_numbers")
RN = _tool("render_numbers")

RESULT_SLIDES = ("s04_summary", "s07_builder", "s08_widget", "s09_design", "s10_rq1", "s11_expected", "s12_reach",
                 "s13_btemplates", "s14_bind", "s15_fresh5", "s16_risk", "s17_rq2", "s18_limits", "s19_demo", "s20_roadmap")
TOKEN = re.compile(r"(?<![A-Za-z0-9_.\\])\d+(?:[.,]\d+)*(?![A-Za-z0-9_])")
UNIT = re.compile(r"(\d)(ms|s)\b")   # 1136ms처럼 단위가 붙은 숫자도 잡게 띄운다
# 결과가 아닌 숫자(지우고 나서 검사). 결과 모양 숫자를 가리지 않게 설계 문구 그대로 적는다. (패턴, 이유)
ALLOW = [
    (r"(?<![\d/])1[12]/\d{1,2}(?=[ –까:]|$)|20\d\d-\d\d-\d\d", "날짜(11/22, 12/12까지, 2026-11-06)"),
    (r"^## \d+\.", "대본 절 번호"),
    (r"약 \d+분( \d+초)?|\(약 \d+초\)|설명 \d+초|데모 \d+분|\(\d+분\)", "발표 시간"),
    (r"(?<![\d:])\d:\d\d(?!\d)|Order 1003|3단계", "데모 대본 시각, 데모에서 고르는 주문"),
    (r"18번 슬라이드|18장", "슬라이드 번호"),
    (r"요청( 변형)? 5가지|3가지로 바꿔|요청 변형 5개|seed 3개|상위 5개|× 5\b", "실험 설계 상수"),
    (r"3번 반복|3번\(매번|3번 모두|\(3번\)", "반복 3번(설계)"),
    (r"DEV 10(개)?|45개|45과제|gov\.uk 5과제|픽스처 2개|1280×900", "과제 설계(과제 파일에 적힌 개수), 브라우저 크기"),
    (r"LLM( 호출)? 0(회)?(?![\d.])|S0 0회|LLM 1회 더하기|1회용|temperature 0", "LLM 0회는 S0의 정의, 1회는 rerank 설계"),
    (r"[12]위", "순위 이름(1위 정답률, 2위 이하)"),
    (r"4팀|axis-graph/1|Wilson 95%", "이름"),
    (r"[\w./+-]+\.(md|json|py|svg|png|pdf)", "파일 이름"),
    (r"2차 계획|깊이 1로|3주|보안 테스트 10개|오류 0|≤ (10|20)%|404", "설계/절차"),
    (r"0은 아", "S0 위험 클릭이 0이 아니라는 말(숫자는 옆 자리표시)"),
    (r"후보 0|클릭 0''|이득은? 0", "분류 이름(후보 0개), 정의(위험 클릭 0인 성공), 이득 0은 make_numbers.claims가 확인"),
    (r"토큰으로는 0|^0$|^0 vs ", "S0의 LLM/토큰 0(정의)"),
    (r"1/⟨N⟩", "비율 1/N의 1"),
    (r"\\S\d+(\.\d+)?|§\d+(-\d+)?(\.\d+)?", "문서 절 번호"),
    (r"^(0|25|50)%$", "RQ2 노이즈 비율 축(설계)"),
    (r"Jaccard[^\n]{0,4}1\.0|재빌드 ID 일치", "결정성 1.0은 '같다'의 뜻"),
    (r"LLM 1회", "S0+G의 정의(요청당 LLM 1회, make_numbers.claims가 fresh.S0+G.llm_per_ep = 1.00을 확인)"),
    (r"대조 예시 2개|이웃 [0-2]칸", "graph-select/graph-stage3 설계(graph-fs 프롬프트 예시 수, 이웃 칸 손잡이 값, docs/graph-stage3.md §1.2)"),
    (r"구간이 0을 품|구간이 0 밖", "구간이 0을 포함하는지(통계 서술). 해당 문장은 make_numbers.claims가 lo <= 0 <= hi 또는 lo > 0 / hi < 0으로 확인"),
]
# build.py 문자열 전체가 이것이면 통과: s07 재빌드 ID 일치 1.0(=완전히 같음), s04·s20 쪽 번호, 차트 숫자 서식, s11 과제 45개·요청 5가지
ALLOW_BUILD_EXACT = {"1.0", "4", "20", "0.00", '0"%"', "45", "5"}


def _strip(text: str) -> str:
    """자리표시는 ⟨N⟩으로(ALLOW에서 '1/⟨N⟩'처럼 쓸 수 있게), 숫자 아닌 LaTeX 참조는 지운다."""
    text = RN.PH.sub("⟨N⟩", text)
    text = re.sub(r"\\nm\{[^}]*\}", "⟨N⟩", text)
    text = re.sub(r"\\(ref|label|input|includegraphics|cite[pt]?|todo)(\[[^]]*\])?\{[^}]*\}", " ", text)
    return text


def _leftovers(text: str, where: str) -> list[str]:
    bad = []
    for ln in UNIT.sub(r"\1 \2", _strip(text)).splitlines():
        s = ln
        for pat, _ in ALLOW:
            s = re.sub(pat, " ", s)
        for m in TOKEN.finditer(s):
            bad.append(f"{where}: {m.group()!r} in {ln.strip()[:100]!r}")
    return bad


def _regions_tex(src: str) -> list[str]:
    return re.findall(r"% numbers:check-begin\n(.*?)% numbers:check-end", src, re.S)


def _build_strings() -> list[tuple[str, str]]:
    tree = ast.parse((ROOT / "slides" / "build.py").read_text(encoding="utf-8"))
    names = {fn.name for fn in tree.body if isinstance(fn, ast.FunctionDef)}
    missing = set(RESULT_SLIDES) - names
    assert not missing, f"RESULT_SLIDES에 있는데 build.py에 없는 슬라이드 함수(이름이 바뀌었으면 목록도 고칠 것): {missing}"
    out = []
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in RESULT_SLIDES:
            for node in ast.walk(fn):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    out.append((fn.name, node.value))
    return out


def _chart_literals(src: str | None = None) -> list[str]:
    """결과 슬라이드에서 차트 값(bars/add_series 값 목록, hbars 행, line_chart 계열)에 숫자를 손으로 적은 곳."""
    tree = ast.parse(src if src is not None else (ROOT / "slides" / "build.py").read_text(encoding="utf-8"))
    bad = []
    for fn in tree.body:
        if not (isinstance(fn, ast.FunctionDef) and fn.name in RESULT_SLIDES):
            continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            # 옛 python-pptx bars(slide, x, y, w, h, cats, vals, ...)/add_series(name, vals), 지금 HTML hbars(rows, ...)/line_chart(cats, series, ...)
            vals = (node.args[6:7] if name == "bars" else node.args[1:2] if name in ("add_series", "line_chart")
                    else node.args[0:1] if name == "hbars" else [])
            for v in vals:
                for c in ast.walk(v):
                    if isinstance(c, ast.Constant) and isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                        bad.append(f"slides/build.py:{fn.name}:{c.lineno} 차트 값 {c.value}")
    return bad


# ───────────── 테스트 ─────────────
def test_numbers_json_is_fresh():
    """results/numbers.json = results/**에서 다시 계산한 값."""
    want = MK.dumps(MK.compute())
    have = (ROOT / "results" / "numbers.json").read_text(encoding="utf-8")
    if want != have:
        import json
        a, b = json.loads(have), json.loads(want)
        diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        raise AssertionError(f"numbers.json이 낡음(python tools/make_numbers.py): {diff[:15]}")


def test_every_entry_has_source():
    nums = RN.load()
    assert nums and all(v.get("source") and "text" in v for v in nums.values())


def test_rendered_files_up_to_date():
    stale = [rel for rel, body in RN.outputs(RN.load()).items()
             if not (ROOT / rel).exists() or (ROOT / rel).read_text(encoding="utf-8") != body]
    assert not stale, f"렌더 결과와 다름(python tools/render_numbers.py): {stale}"


def test_blocks_present():
    """블록 마커가 문서에 있고, 각 블록 템플릿이 쓰인다."""
    used = set()
    for f in RN.BLOCK_FILES:
        names = [m.group(2) for m in RN.BLOCK.finditer((ROOT / f).read_text(encoding="utf-8"))]
        assert names, f"{f}에 numbers 블록이 없음"
        used |= set(names)
    unused = {p.stem for p in RN.BLOCK_DIR.glob("*.md")} - used
    assert not unused, f"안 쓰는 블록 템플릿: {unused}"


def test_placeholder_keys_exist():
    nums = RN.load()
    tex = re.sub(r"(?<!\\)%[^\n]*", "", (ROOT / "report/main.tex").read_text(encoding="utf-8"))   # 주석 빼고
    srcs = {"report/main.tex": re.findall(r"\\nm\{([^}]*)\}", tex),
            "slides/build.py": RN.PH.findall((ROOT / "slides/build.py").read_text(encoding="utf-8"))
            + re.findall(r'\bV\("([A-Za-z0-9_.+\-]+)"\)', (ROOT / "slides/build.py").read_text(encoding="utf-8"))}
    for src, _ in RN.TEMPLATES:
        srcs[src] = RN.PH.findall((ROOT / src).read_text(encoding="utf-8"))
    for p in RN.BLOCK_DIR.glob("*.md"):
        srcs[str(p.relative_to(ROOT))] = RN.PH.findall(p.read_text(encoding="utf-8"))
    # build.py의 f-string 조각("{{{{fresh.{n}.succ.lo}}}}")은 이름 자리가 비어 정규식에 안 걸림 -> 여기서는 완성된 키만 본다
    missing = [(f, k) for f, ks in srcs.items() for k in ks if k not in nums and "{" not in k]
    assert not missing, f"numbers.json에 없는 키: {missing[:10]}"
    assert len(srcs["report/main.tex"]) > 50 and len(srcs["slides/build.py"]) > 40


def test_no_untraceable_numbers():
    bad = []
    tmpl = (ROOT / "slides/script.md.tmpl").read_text(encoding="utf-8")
    bad += _leftovers(tmpl[tmpl.index("## 1."):], "slides/script.md.tmpl")
    for p in sorted(RN.BLOCK_DIR.glob("*.md")):
        bad += _leftovers(p.read_text(encoding="utf-8"), str(p.relative_to(ROOT)))
    regions = [re.sub(r"(?<!\\)%[^\n]*", "", r) for r in _regions_tex((ROOT / "report/main.tex").read_text(encoding="utf-8"))]
    assert len(regions) >= 2, "main.tex에 numbers:check 구간이 없음"
    for r in regions:
        bad += _leftovers(r, "report/main.tex")
    for fn, s in _build_strings():
        if s.strip() in ALLOW_BUILD_EXACT:
            continue
        bad += _leftovers(s, f"slides/build.py:{fn}")
    bad += _chart_literals()
    assert not bad, "numbers.json에서 오지 않은 숫자:\n  " + "\n  ".join(bad)


def test_pptx_built_from_current_numbers():
    """slides/midterm.pptx가 지금 numbers.json으로 빌드됐는지(make_pptx.py가 core.xml 설명에 sha256을 적음)."""
    import hashlib
    import zipfile
    want = hashlib.sha256((ROOT / "results" / "numbers.json").read_bytes()).hexdigest()
    core = zipfile.ZipFile(ROOT / "slides" / "midterm.pptx").read("docProps/core.xml").decode("utf-8")
    assert want in core, "midterm.pptx가 낡음: slides/build.py -> slides/export.py -> slides/make_pptx.py 로 다시 빌드"


def test_deck_built_from_current_numbers():
    """slides/deck/index.html이 지금 numbers.json으로 빌드됐는지(build.py가 meta에 sha256을 적음)."""
    import hashlib
    want = hashlib.sha256((ROOT / "results" / "numbers.json").read_bytes()).hexdigest()
    deck = (ROOT / "slides" / "deck" / "index.html").read_text(encoding="utf-8")
    assert f'name="numbers-sha256" content="{want}"' in deck, "slides/deck/index.html이 낡음: python slides/build.py 로 다시 빌드"


def test_chart_checker_catches_literal():
    """검사기 자체 확인: hbars/line_chart 값 자리에 손으로 적은 숫자는 잡히고, 지금 build.py에는 없다."""
    src = ('def s10_rq1():\n    hbars([("S0", 22, "k-ink")], vmax=100)\n'
           '    line_chart(["0%"], [("a", [52.4], "s-ink", None)], vmax=60, aria="x")\n')
    hits = _chart_literals(src)
    assert len(hits) == 2 and "22" in hits[0] and "52.4" in hits[1], hits
    assert not _chart_literals()


def test_checker_catches_hand_written_number():
    """검사기 자체 확인: 손으로 적은 결과 숫자는 걸리고, 자리표시/설계 상수는 안 걸린다."""
    assert _leftovers("S0는 22%였다.", "x") and _leftovers("첫 안내 1,136 ms", "x") and _leftovers("첫 안내 1136ms", "x")
    assert _leftovers("replay 4/5 경로 통과", "x") and _leftovers("S1은 3번 뒤집혔다", "x") and _leftovers("요청 9가지", "x")
    assert not _leftovers("12/12까지 · 11/22 – 11/28", "x")
    assert not _leftovers("S0는 {{fresh.S0.succ.pct}}%, 요청 5가지, seed 3개, \\nm{fresh.S1.succ.pct}\\%", "x")


def main() -> int:
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok    {name}")
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} ok, {failed} fail")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
