#!/usr/bin/env python3
"""위젯 문구표(copy deck): 리디자인 전(--ref) STR과 지금 STR을 키마다 나란히, 바꾼 이유와 함께 마크다운 표로 낸다.

    python tools/ui_copy_deck.py [--ref df97274b] > /tmp/deck.md     # docs/ui-redesign.md §7에 붙인 표

node가 필요하다(위젯 파일의 STR 객체를 그대로 읽음). 이유는 아래 REASONS(손으로 씀), 없으면 '그대로'.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = """const fs = require('fs');
function load(f) { const s = fs.readFileSync(f, 'utf8'); const b = s.slice(s.indexOf('var STR = {'), s.indexOf('var LANG = STR'));
  return new Function(b + '; return STR;')(); }
const o = load(process.argv[2]), n = load(process.argv[3]);
const keys = [...new Set([...Object.keys(o.ko), ...Object.keys(n.ko)])].filter(k => typeof (n.ko[k] ?? o.ko[k]) === 'string');
console.log(JSON.stringify(keys.map(k => ({ k, ko0: o.ko[k] ?? null, ko1: n.ko[k] ?? null, en0: o.en[k] ?? null, en1: n.en[k] ?? null }))));"""

# 바꾼 이유(문체 규칙: docs/ui-redesign.md §6). 테스트·하네스가 비교하는 문구는 docs/ui-audit.md §4
REASONS = {
    "fabAria": "영어만 손봄(guide 앞 관사)", "title": "질문형 제목 → 기능 이름. 패널이 무엇인지 한 낱말로",
    "closeAria": "제목과 같은 이름으로", "askLabel": "긴 지시문 라벨 → 입력칸 이름. Enter 안내는 버튼이 대신",
    "askPh": "예시를 짧게(명사구)", "voiceSoon": "'준비 중' → 사실대로 '아직 없어요'", "voiceAria": "같음",
    "candsH": "비서 1인칭('찾았어요') → 목록 이름. 개수는 오른쪽 숫자로", "previewH": "'미리보기' 뺌. 단계 수는 오른쪽 숫자로",
    "barAria": "제품 이름 뺌(스크린리더가 같은 말을 두 번 읽음)", "dlgTitleUnk": "영어만 다듬음",
    "ack": "'~걸' 구어 축약 → '것을'", "ackUnk": "같음", "show": "영어 'Show me' → 'Show'",
    "dlgSmall": "주어를 사용자로: 누르는 사람이 먼저, 위젯 이야기는 뒤에", "dlgNext": "괄호 덧붙임 → 라벨(굵게) + 단계 문장 한 줄",
    "dlgPicked": "문장 끝 마침표 정리(설명 문장 뒤에 붙음)", "noServer": "콜론 도입 → 문장 + 괄호 원인",
    "expired": "'물어봐 주세요' 뺌, 다시 찾으면 어떻게 되는지", "lostDiff": "영어만 다듬음",
    "loop": "'사이트가 지도와 달라졌을' → 언제 바뀌었는지 분명히", "replanned": "'오셨네요' 수다 뺌, 이유와 결과만",
    "restarted": "영어 1인칭('I found') 뺌", "restartNoRoute": "'눌러 주세요' → 할 일만",
    "back": "'돌아오셨어요/안내할게요' → 상태 + 결과", "onTrack": "매 단계 칭찬 상자 없앰(빈 글이면 상자도 안 보임)",
    "looksDiff": "'확인해 주세요' 두 번(접두어 + 문장) → 무엇을 확인할지", "checkPrefix": "없앰(메시지와 같은 말 반복)",
    "miss": "'눌러 주세요' → '누르세요'", "similar": "문장 둘 → 하나 + 할 일", "doneAction": "존댓말 과잉 '누르셨어요' → '눌렀어요', 끝 문장 통일",
    "doneState": "느낌표 뺌", "confirmAgain": "'눌러 주세요' → 할 일", "polluted": "'주의:' 콜론 도입 뺌(색과 위치가 이미 경고)",
    "neutralized": "'참고:' 콜론 도입 뺌", "notFound": "'이 사이트 지도에서' → '지도에서 맞는 일을'", "routing": "조사 살림",
    "lastWarn": "경고 반복(배지·손 라벨·상자 세 번) → 확인 규칙만 한 줄", "filled": "영어만 짧게",
    "pickQ": "'표시해 드려요' 뺌, 고르면 무엇이 생기는지", "tipPh": "괄호 안 따옴표 → 문장",
    "tipOpts": "괄호 뺌", "noObserver": "'관측기' 내부 용어 → 하는 일로", "fixedCover": "주어를 가리는 것으로, 문장 끝 할 일",
    "detourTipX": "괄호 위치 → 문장", "detourThen": "콜론 도입 → 문장(창이 닫히면 어떻게 되는지)",
    "detourEsc": "'안내할게요' → '안내해요'", "detourConsent": "괄호 긴 문장 → 문장 셋, '할게요' 뺌",
    "hoverTip": "'표시할게요' → 결과(테두리가 생겨요)", "hoverTipX": "같음",
    "hoverNoClick": "괄호 → 문장. 하네스/테스트가 보는 '누르지 말고 올려만'은 그대로", "hoverKeep": "안 쓰던 문구라 뺌",
    "kbHint": "'커서' → '포커스'(키보드 용어)", "kbHintEnter": "금지('누르지 마세요') → 결과", "directNote": "질문 + 지시 → 한 문장",
    "repeatLost": "'골라 주세요' → '고르세요', '3번' → '세 번'", "notSure": "영어를 한국어('길을 잃었어요')와 맞춤",
    "gate_auth": "괄호 → 문장", "screenOf": "새 문구: 후보 부제의 지도 화면 이름을 '… 화면'으로(고르는 주문과 헷갈림, demo.md §10 10번)",
    "moreCands": "새 문구: 후보는 3개만 보이고 나머지는 접음", "lessCands": "새 문구", "goal": "새 문구: 막대의 '왜'(목표)",
    "next": "새 문구: 막대의 '다음'", "nextLast": "새 문구", "goto": "새 문구: 키보드로 테두리 친 요소까지 가는 버튼(포커스만)",
    "gotoAria": "새 문구",
    # 2차(채널톡 원칙 반영, 소유자 피드백 11/7)
    "dlgTitle": "'되돌릴 수 없는 단계예요'가 어색하다는 피드백: 누르면 무슨 일이 생기는지를 제목으로",
    "howH": "새 문구: 라운지 첫 화면의 안내 방식 제목", "how1": "새 문구: 라운지 첫 화면", "how2": "새 문구: 라운지 첫 화면",
    "how3": "새 문구: 라운지 첫 화면(빨간 점)", "recentH": "새 문구: 라운지 최근 찾은 일", "min": "새 문구: 안내 카드 접기",
    "minAria": "새 문구", "resumeAria": "새 문구: 접은 카드를 펴는 런처 이름(단계 n / N 포함)", "toHome": "새 문구: 결과 화면에서 첫 화면으로",
}


def esc(x):
    return "" if x is None else str(x).replace("|", "\\|").replace("\n", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="df97274b", help="리디자인 전 커밋")
    a = ap.parse_args()
    old = subprocess.run(["git", "show", f"{a.ref}:widget/axis-widget.js"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    d = Path(tempfile.mkdtemp())
    (d / "old.js").write_text(old, encoding="utf-8")
    (d / "s.cjs").write_text(JS, encoding="utf-8")
    rows = json.loads(subprocess.run(["node", str(d / "s.cjs"), str(d / "old.js"), str(ROOT / "widget/axis-widget.js")],
                                     check=True, capture_output=True, text=True).stdout)
    changed = [r for r in rows if r["ko0"] != r["ko1"] or r["en0"] != r["en1"]]
    print(f"키 {len(rows)}개, 바뀐 키 {len(changed)}개(새 키 포함). '=' 는 전과 같음.\n")
    print("| 키 | 한국어 전 | 한국어 후 | English before | English after | 이유 |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        same_ko, same_en = r["ko0"] == r["ko1"], r["en0"] == r["en1"]
        why = REASONS.get(r["k"], "그대로" if same_ko and same_en else "")
        print(f"| `{r['k']}` | {esc(r['ko0'])} | {'=' if same_ko else esc(r['ko1'])} | {esc(r['en0'])} | {'=' if same_en else esc(r['en1'])} | {why} |")


if __name__ == "__main__":
    main()
