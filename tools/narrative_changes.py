"""narrative-v3/v4: 기준 커밋과 지금의 문장/숫자 차이(LLM 0). python tools/narrative_changes.py <base> <out_dir>

- 슬라이드: build.py 문자열 상수(F 채움 전 원문 -> 각 시점 numbers.json으로 채움)
- 대본: script.md.tmpl 문장(.!? 기준), 채움
- 보고서: main.tex 문장(주석 빼고), \nm 채움
difflib으로 맞춰 '전 -> 후' 표, 그리고 파일별로 인용한 numbers.json 키의 추가/삭제 목록과 값.
build.py는 글자 상수의 {{키}}에 더해, 슬라이드 함수를 그 시점 numbers.json으로 실제로 불러 F()/V()가 읽은 키도 센다(f-string으로 만든 표 행 키).
"""
import ast
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
base, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)


def show(rev, path):
    if rev is None:
        return (ROOT / path).read_text(encoding="utf-8")
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:{path}"], capture_output=True, text=True, check=True).stdout


NB = json.loads(show(base, "results/numbers.json"))
NA = json.loads(show(None, "results/numbers.json"))
PH = re.compile(r"\{\{([A-Za-z0-9_.+\-]+)\}\}")
NM = re.compile(r"\\nm\{([^}]*)\}")


def fill(s, nums):
    s = PH.sub(lambda m: nums.get(m.group(1), {"text": "?" + m.group(1)})["text"], s)
    return NM.sub(lambda m: nums.get(m.group(1), {"text": "?" + m.group(1)})["text"], s)


def build_strings(src):
    tree = ast.parse(src)
    out_ = []
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("s") and fn.name[1:3].isdigit():
            n = int(fn.name[1:3])
            for node in ast.walk(fn):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[가-힣]", node.value):
                    for part in node.value.split("\n"):
                        if part.strip():
                            out_.append((n, part.strip()))
            # f-string 조각은 생략(표 행 틀)
    return out_


def sentences(text):
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?다요])\s+(?=[^\s])", text)
    return [p.strip() for p in parts if re.search(r"[가-힣]", p)]


def script_sents(src):
    body = src[src.index("## 1."):]
    res = []
    for sec in re.split(r"\n(?=## \d+\.)", body):
        m = re.match(r"## (\d+)\.", sec)
        n = int(m.group(1)) if m else 0
        for s in sentences(re.sub(r"^## .*\n", "", sec)):
            res.append((n, s))
    return res


def tex_sents(src):
    src = re.sub(r"(?<!\\)%[^\n]*", "", src)
    src = src[src.index("\\begin{abstract}"):src.index("\\bibliography")]
    return [(0, s) for s in sentences(src)]


def table(a, b, nb, na, where):
    rows = []
    A, B = [x[1] for x in a], [x[1] for x in b]
    sm = difflib.SequenceMatcher(a=A, b=B, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        loc = f"{where} {b[j1][0] if j1 < len(b) and where != '보고서' else (a[i1][0] if i1 < len(a) and where != '보고서' else '')}".strip()
        before = " / ".join(fill(x, nb) for x in A[i1:i2]) or "(없음)"
        after = " / ".join(fill(x, na) for x in B[j1:j2]) or "(뺌)"
        rows.append((loc, before, after))
    return rows


def esc(s):
    return s.replace("|", "\\|").replace("\n", " ")


allrows = []
allrows += table(build_strings(show(base, "slides/build.py")), build_strings(show(None, "slides/build.py")), NB, NA, "슬라이드")
allrows += table(script_sents(show(base, "slides/script.md.tmpl")), script_sents(show(None, "slides/script.md.tmpl")), NB, NA, "대본 §")
allrows += table(tex_sents(show(base, "report/main.tex")), tex_sents(show(None, "report/main.tex")), NB, NA, "보고서")
md = ["| 위치 | 전 | 후 |", "|---|---|---|"] + [f"| {esc(l)} | {esc(b)} | {esc(a)} |" for l, b, a in allrows]
(out / "changes.md").write_text(f"<!-- 자동 생성: python tools/narrative_changes.py {base} {out}, {len(allrows)}줄. 숫자는 각 시점 numbers.json 값 -->\n" + "\n".join(md) + "\n", encoding="utf-8")

# 인용한 키
def build_keys(src, nums):
    """build.py를 그 시점 numbers.json으로 실행해 슬라이드 함수마다 F()/V()가 읽은 키를 모은다."""
    used = set()
    g = {"__file__": str(ROOT / "slides" / "build.py"), "__name__": "nc_build"}
    src = src.replace('NUMBERS_JSON = (ROOT / "results" / "numbers.json").read_bytes()', "NUMBERS_JSON = __NB__")
    g["__NB__"] = json.dumps(nums).encode()
    exec(compile(src, "slides/build.py", "exec"), g)
    real_f, real_v = g["F"], g["V"]
    def F(x):
        used.update(PH.findall(x))
        return real_f(x)
    def V(k):
        used.add(k)
        return real_v(k)
    g["F"], g["V"] = F, V
    for fn in g["SLIDES"]:
        fn()
    return used


keys = {}
for path, rx in (("slides/build.py", PH), ("slides/script.md.tmpl", PH), ("report/main.tex", NM)):
    for tag, rev in (("before", base), ("after", None)):
        src = show(rev, path)
        if path.endswith(".tex"):
            src = re.sub(r"(?<!\\)%[^\n]*", "", src)
        keys[(path, tag)] = set(rx.findall(src)) | (set(re.findall(r'\bV\("([A-Za-z0-9_.+\-]+)"\)', src)) if path.endswith(".py") else set())
        if path.endswith(".py"):
            keys[(path, tag)] |= build_keys(src, NB if rev else NA)
lines = ["| 파일 | 새로 인용한 키 (값) | 더 이상 인용하지 않는 키 (값) |", "|---|---|---|"]
for path in ("slides/build.py", "slides/script.md.tmpl", "report/main.tex"):
    add = sorted(k for k in keys[(path, "after")] - keys[(path, "before")] if "{" not in k)
    rem = sorted(k for k in keys[(path, "before")] - keys[(path, "after")] if "{" not in k)
    fa = ", ".join(f"`{k}` {NA[k]['text']}" for k in add)
    fr = ", ".join(f"`{k}` {NB[k]['text']}" for k in rem)
    lines.append(f"| {path} ({len(add)} / {len(rem)}) | {fa} | {fr} |")
changed_vals = sorted(k for k in NB if k in NA and (NB[k]["value"], NB[k]["text"]) != (NA[k]["value"], NA[k]["text"]))
src_only = sorted(k for k in NB if k in NA and k not in changed_vals and NB[k]["source"] != NA[k]["source"])
new = sorted(set(NA) - set(NB))
fam = {}
for k in new:
    fam.setdefault(k.split(".")[0], 0)
    fam[k.split(".")[0]] += 1
(out / "keys.md").write_text(
    f"numbers.json: 기준 {len(NB)}키 -> 지금 {len(NA)}키, 값이 바뀐 기존 키 {len(changed_vals)}개 "
    f"({', '.join(f'`{k}` {NB[k]["text"]} -> {NA[k]["text"]}' for k in changed_vals[:30])}), "
    f"출처 글만 바뀐 키 {len(src_only)}개 {src_only[:20]}, 사라진 키 {len(set(NB) - set(NA))}개, "
    f"새 키 {len(new)}개 ({', '.join(f'{f} {n}' for f, n in sorted(fam.items()))})\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
print(f"rows {len(allrows)}, new keys {len(new)}, changed {len(changed_vals)}")
