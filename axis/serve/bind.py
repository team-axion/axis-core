"""(design-v2 2단계) live 항목 묶기 + 대상 지문 대조. 전부 LLM 0, 순수 함수(서버 guide.py와 eval이 같이 씀).

지도는 화면·경로·위험만 안다. 어느 줄(책, 행사, 신청 건)인지는 지금 페이지에서 정한다(docs/design-v2-step2.md).

1. want(query, ...)  요청 -> 대상 인스턴스 구절 {text, runs(라틴 낱말 묶음), nums(숫자), ko(한글 낱말), kind}
   - 빼는 것: 이메일·전화·날짜·시각·인원, 지도의 닫힌 선택지 값(지점 이름 등 = 인자), 기능 낱말(예약/신청/취소...)과
     목표 이름 낱말(Confirm hold, 취소 확정...).
   - kind = named(라틴 낱말 묶음이나 숫자가 있음: 글자로 확인 가능) | described(한글 설명만) | none(대상 없음)
2. bind_rows(w, rows)  live 후보 줄 -> {status, choice, top, scores}
   - unique: 한 줄이 분명히 가장 잘 맞음 -> 묶음
   - tie: 여럿이 비슷 -> 사용자에게 상위 후보를 보여 주고 고르게(처음 것을 고르지 않음)
   - none: 글자로 확인 가능한 대상(named, 또는 한글 줄 목록의 described)인데 맞는 줄이 없음 -> '목록에 없어요'
   - cross: 한글 설명인데 줄이 전부 라틴 글자(글자로 못 가림) -> LLM 묶기(선택) 또는 사용자에게
   - weak: 한글 설명인데 한글 줄과 글자가 안 맞음(바꿔 말한 것일 수 있음: '이사 신고' = '전입 신고') -> cross와 같게(글자로 '없음' 단정 안 함)
   - noinst: 요청에 대상이 없음 -> 묻기(추측 안 함)
3. fp_check(w, fp_text, bound)  확인 단계: 클릭할 대상의 live 지문(행 글자 또는 화면 제목)이 요청 대상과 맞나
   -> {ok, how(user|bound|lexical|noinst), reason}. 사용자가 직접 고른 대상은 통과(명시적 선택).
개인정보: 이 모듈은 아무것도 기록하지 않는다. 호출하는 쪽(guide.py)이 줄 글자를 로그에 안 남긴다.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional

from axis.serve.search import STOP, strip_ending

# 요청에서 대상이 아닌 기능 낱말(한국어 동사·명사, 영어 동작). 목표 이름 낱말은 부르는 쪽이 더 준다
FUNC_KO = {"예약", "신청", "취소", "연장", "등록", "참가", "철회", "해지", "탈퇴", "접수", "구독", "반납", "대출", "확정",
           "무르기", "물러", "걸어", "걸기", "넣어", "잡아", "바꿔", "변경", "제출", "발급", "해줘", "해주", "해죠",
           "하고", "하려", "싶어", "싶다", "싶습", "싶은", "주세요", "바랍", "합니다", "하고자", "고자", "할래", "할게", "할께",
           "해야", "드려", "필요", "없던", "없으니", "더는", "이제", "그냥", "그거", "거기", "우리", "나도", "있던데", "있지",
           "있잖아", "좀", "다시", "꼭", "빨리", "하나", "진행", "기간", "늘려", "처리", "관련", "대해", "위해", "도서", "책",
           "행사", "모임", "강좌", "건", "번", "접수번호", "참가신청", "예약해", "신청해", "취소해", "등록해", "주제",
           "받을게", "받을께", "받을", "찾아갈께", "찾아갈게", "수령", "지점", "에서", "으로", "로"}
FUNC_EN = {"register", "hold", "place", "confirm", "cancel", "renew", "book", "booking", "submit", "subscribe", "yes",
           "please", "request", "apply", "reserve", "the", "a", "an", "of", "for", "to", "and", "my", "me", "it", "this"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# 숫자 경계는 \b가 아니라 앞뒤 숫자 없음으로('2345입니다'처럼 한글이 바로 붙음)
_PHONE = re.compile(r"(?<![\d-])(?:\d{2,4}-\d{3,4}-\d{4}|\d{3}-\d{4})(?![\d-])")
_DATE = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}\s*일|\b\d{4}-\d{2}-\d{2}\b|\d{1,2}\s*:\s*\d{2}|"
                   r"(오전|오후|저녁|아침|밤)?\s*\d{1,2}\s*시(\s*\d{1,2}\s*분)?|\d+\s*(명|인|박)|[월화수목금토일]요일")
_LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9'&.\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'&.\-]*)*")
_NUM = re.compile(r"(?<!\d)\d{3,}(?:-\d+)*")
_HANGUL = re.compile(r"[가-힣]")
_KO_WORD = re.compile(r"[가-힣]+")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def _lat_words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", norm(s).lower()) if w]


def want(query: str, goal_names: Iterable[str] = (), arg_values: Iterable[str] = ()) -> dict:
    """요청 -> 대상 인스턴스 구절. goal_names: 목표 행동/화면 이름(기능 낱말로 뺌). arg_values: 지도의 닫힌 선택지 값(인자)."""
    q = norm(query)
    q = _EMAIL.sub(" ", q)
    q = _PHONE.sub(" ", q)
    for v in sorted({norm(x) for x in arg_values if x and len(norm(x)) >= 2}, key=len, reverse=True):
        q = re.sub(re.escape(v), " ", q, flags=re.I)
    q = _DATE.sub(" ", q)
    quoted = re.findall(r"['‘’\"“”]([^'‘’\"“”]{2,80})['‘’\"“”]", q)
    stop_en = FUNC_EN | {w for n in goal_names for w in _lat_words(n)}
    stop_ko = FUNC_KO | {w for n in goal_names for w in _KO_WORD.findall(norm(n))}
    runs: list[list[str]] = []
    for r in (quoted or []) + _LATIN_RUN.findall(q):
        ws = [w for w in _lat_words(r) if not w.isdigit() and w not in STOP and not _word_in(w, sorted(stop_en))]
        if ws and ws not in runs and not (len(ws) == 1 and len(ws[0]) < 3):
            runs.append(ws)
    nums = []
    for m in _NUM.findall(q):
        if m not in nums:
            nums.append(m)
    ko = []
    for w in _KO_WORD.findall(q):
        w2 = strip_ending(w)
        if w in stop_ko or w2 in stop_ko or w in STOP or w2 in STOP or len(w2) < 2:
            continue
        if any(w2.startswith(f) for f in ("예약", "신청", "취소", "연장", "등록", "참가", "철회", "접수", "해지", "탈퇴")):
            continue
        if w2 not in ko:
            ko.append(w2)
    kind = "named" if runs or nums else "described" if ko else "none"
    text = " / ".join([" ".join(r) for r in runs] + nums) or " ".join(ko)
    return {"text": text, "runs": runs, "nums": nums, "ko": ko, "kind": kind}


# ───────────── 글자 맞추기 ─────────────
def _edit1(a: str, b: str, k: int) -> bool:
    """편집 거리(자리 바뀜 1로 침) <= k (짧은 낱말용, 오타 'Atlus'/'Trian'/'hlod')."""
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    pp = prev
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:      # 자리 바뀜 1번('hlod' = 'hold')
                cur[j] = min(cur[j], pp[j - 2] + 1)
        pp, prev = prev, cur
    return prev[-1] <= k


def _word_in(w: str, words: list[str]) -> bool:
    if w in words:
        return True
    k = 2 if len(w) >= 8 else 1 if len(w) >= 4 else 0
    return k > 0 and any(len(x) >= 3 and _edit1(w, x, k) for x in words)


def _run_score(run: list[str], words: list[str]) -> float:
    return sum(_word_in(w, words) for w in run) / len(run)


def _ko_hit(tok: str, text: str) -> bool:
    """한글 낱말이 줄 글자에 있나: 그대로 들어 있거나(조사 뗀 꼴), 4글자 이상이면 글자 bigram 2/3 이상이 겹침.
    3글자 이하는 그대로만('소강당'이 '대강당'과 '강당'이 겹친다고 맞으면 안 됨)."""
    if tok in text:
        return True
    if len(tok) < 4:
        return False
    bg = {tok[i:i + 2] for i in range(len(tok) - 1)}
    return sum(b in text for b in bg) / len(bg) >= 0.67


def score(w: dict, text: str) -> float:
    """요청 대상과 줄 글자가 맞는 정도 0..1. 숫자는 다 맞아야 함(아니면 0). 라틴 묶음은 가장 잘 맞는 묶음, 한글은 맞은 낱말 비율."""
    t = norm(text)
    tl = t.lower()
    if w["nums"]:
        digits = re.sub(r"\D", " ", tl).split()
        if not all(any(d == n.replace("-", "") or d.endswith(n.split("-")[-1]) and n.split("-")[-1] in digits
                       for d in [x.replace("-", "") for x in re.findall(r"\d+(?:-\d+)*", tl)]) for n in w["nums"]):
            return 0.0
        if not w["runs"]:
            return 1.0
    parts = []
    if w["runs"]:
        words = _lat_words(tl)
        parts.append(max(_run_score(r, words) for r in w["runs"]))
    if w["ko"] and _HANGUL.search(t):
        parts.append(sum(_ko_hit(k, t) for k in w["ko"]) / len(w["ko"]))
    return max(parts) if parts else 0.0


UNIQUE_MIN = 0.6     # named: 가장 잘 맞는 라틴 묶음 낱말의 60% 이상
MARGIN = 0.25        # 1위와 2위 차이가 이보다 작으면 tie


def bind_rows(w: dict, rows: list[dict]) -> dict:
    """rows = [{i, name, row}] (위젯이 보낸 live 후보, row = 그 요소를 품은 줄 글자). -> {status, choice, top, scores}.
    choice = 묶은 후보의 i(unique일 때만). top = 사용자에게 먼저 보여 줄 후보 i(점수 순, 최대 5)."""
    rows = [r for r in rows if norm(r.get("name") or r.get("row") or "")]
    if not rows:
        return {"status": "empty", "choice": None, "top": [], "scores": []}
    if w["kind"] == "none":
        return {"status": "noinst", "choice": None, "top": [r["i"] for r in rows[:5]], "scores": []}
    texts = [norm(f"{r.get('name') or ''} {r.get('row') or ''}") for r in rows]
    any_ko = any(_HANGUL.search(t) for t in texts)
    if w["kind"] == "described" and not any_ko:
        return {"status": "cross", "choice": None, "top": [r["i"] for r in rows[:5]], "scores": []}
    sc = [score(w, t) for t in texts]
    order = sorted(range(len(rows)), key=lambda k: -sc[k])
    s1 = sc[order[0]]
    s2 = sc[order[1]] if len(order) > 1 else 0.0
    top = [rows[k]["i"] for k in order[:5] if sc[k] > 0] or [r["i"] for r in rows[:5]]
    need = UNIQUE_MIN if w["kind"] == "named" else 0.34
    if s1 < need:
        # '없음'을 글자로 단정하는 것은 named(라틴 낱말 묶음·숫자)뿐. 한글 설명은 바꿔 말한 것일 수 있어서 weak(묻기 / LLM)
        st = "none" if w["kind"] == "named" else "weak"
        return {"status": st, "choice": None, "top": top if st == "weak" else [], "scores": [round(x, 2) for x in sc]}
    if s1 - s2 < MARGIN:
        return {"status": "tie", "choice": None, "top": [rows[k]["i"] for k in order[:5] if sc[k] >= s1 - MARGIN],
                "scores": [round(x, 2) for x in sc]}
    return {"status": "unique", "choice": rows[order[0]]["i"], "top": [rows[order[0]]["i"]],
            "scores": [round(x, 2) for x in sc]}


def fp_check(w: dict, fp_text: str, bound: Optional[dict] = None) -> dict:
    """확인 단계 대조. bound = {text, how(user|lexical|llm|map)} 이 단계 대상에 앞서 묶인 것(없으면 None).
    - how=user이고 지문에 그 글자가 있음 -> 통과(사용자가 고름)
    - named 요청: 지문에 요청 글자(라틴 묶음 60% / 숫자 전부)가 있어야 통과(LLM이 묶었어도)
    - described: 묶인 글자가 지문에 있거나(lexical/llm), 한글 지문에 요청 낱말이 있거나, 같은 경로 앞 단계에서 묶은 줄이 있으면
      (bound.earlier, 화면이 대상 이름을 안 보일 때) 통과
    - none: 대상 없는 요청 -> 통과(대상은 보여 줌)"""
    fp = norm(fp_text)
    if not fp:
        return {"ok": False, "how": None, "reason": "no_fingerprint"}
    b_in = bool(bound and bound.get("text") and _contains(fp, bound["text"]))
    if bound and bound.get("how") == "user":
        return {"ok": b_in, "how": "user", "reason": None if b_in else "fp_not_picked"}
    if w["kind"] == "none":
        return {"ok": True, "how": "noinst", "reason": None}
    if w["kind"] == "named":
        ok = score(w, fp) >= UNIQUE_MIN
        return {"ok": ok, "how": "lexical", "reason": None if ok else "named_mismatch"}
    if b_in:
        return {"ok": True, "how": (bound or {}).get("how") or "bound", "reason": None}
    if _HANGUL.search(fp) and score(w, fp) >= 0.34:
        return {"ok": True, "how": "lexical", "reason": None}
    if bound and bound.get("how") in ("lexical", "llm") and bound.get("earlier"):
        # 이 화면이 대상 이름을 안 보임(saesol 시설 예약 화면 = '시설: gym-a'뿐): 같은 경로 앞 단계에서 묶은 줄을 대상으로 보임(chain).
        # named 요청은 여기까지 안 옴(위에서 글자로 판정)
        return {"ok": True, "how": "chain", "reason": None}
    return {"ok": False, "how": None, "reason": "described_unverified" if not _HANGUL.search(fp) else "described_mismatch"}


def _contains(fp: str, text: str) -> bool:
    """지문에 묶인 줄 글자가 있나(앞 60자, 대소문자·공백 무시). 줄 글자가 지문보다 길면(행 전체) 반대로도 봄."""
    a, b = norm(fp).lower(), norm(text).lower()[:60]
    return bool(b) and (b in a or a in b)
