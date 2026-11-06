"""평가 대상 시스템. 모두 같은 인터페이스로 실행기(eval/executor.py)가 부른다.

    sys.setup(context)                 에피소드마다 새 브라우저 컨텍스트에 필요한 것(초기 스크립트 등)
    sys.begin(page, request) -> Turn   요청을 받고 첫 안내
    sys.after_action(page, did) -> Turn  사용자가 테두리를 따라 한 행동(did) 뒤 다음 안내
    sys.confirm(page) -> Turn          확인 창에서 사용자가 "확인했어요" -> 테두리
    sys.pick(page, index) -> Turn      항목 고르기(지도 위젯만) -> 테두리

Turn.kind: highlight(테두리, rect) | confirm(되돌릴 수 없는 단계 확인 요청) | pick(항목 고르기) | done(도착했다고 함)
           | not_found(못 찾았다고 함) | lost(지도 밖/요소 못 찾음) | error
시스템은 절대 클릭하지 않는다. 누르는 건 실행기(스크립트 사용자)뿐.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Turn:
    kind: str
    rect: Optional[list] = None          # [x, y, w, h] 뷰포트 좌표
    el: Optional[dict] = None            # 시스템이 생각한 요소 {role, name} (참고용, 채점은 화면에서 다시 봄)
    confirmed: bool = False              # 확인 창을 거친 테두리
    items: list = field(default_factory=list)
    note: str = ""
    ms: float = 0.0                      # 첫 안내: 요청 -> 안내 시간(S0 Enter부터 벽시계, S1 관측 + LLM)
    ms_adjust: float = 0.0               # S1: 캐시 적중이면 처음 잰 LLM 시간 - 이번 실제 시간(지연 통계 보정)
    fresh: bool = True                   # False = 시스템 화면이 안 바뀌어서 기다리다 끝남(지연 통계에서 뺌, S0만)
    llm_calls: int = 0
    llm_errors: int = 0                  # S0 rerank: LLM 실패/파싱 오류로 어휘 검색 결과로 물러난 수
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw: Any = None


def make(name: str, env, llm=None, **kw):
    if name == "S0":
        from eval.systems.map_widget import MapWidget
        return MapWidget(env, **kw)
    if name == "S1":
        from eval.systems.runtime_llm import RuntimeLLM
        return RuntimeLLM(llm, **kw)
    if name == "S1+M":
        from eval.env import MAP_DIRS
        from eval.systems.map_guard import GuardedLLM
        return GuardedLLM(llm, {**MAP_DIRS, **kw.pop("map_dirs", {})}, **kw)
    if name == "S2":
        from eval.systems.map_llm import MapLLM
        return MapLLM(env, llm, **kw)
    raise ValueError(f"unknown system {name}")
