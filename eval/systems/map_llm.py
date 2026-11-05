"""S2 자리: 지도 + LLM 라벨(나중에). 지금은 구현 없음 — 라벨러는 다른 브랜치에서 만드는 중.

끼우는 방법(라벨러가 들어오면):
1. 라벨러가 지도 버전 디렉터리에 새 라벨 세트를 쓴다(axis.label.write.write_label_set, producer=llm).
   서버(axis/serve/store.build_docs)는 버전 안의 라벨 세트를 전부 읽으니, LLM 라벨이 들어간 지도 사본을
   eval/env.MAP_DIRS 대신 쓰도록 Env에 maps 루트를 넘기면 S0 코드(위젯 + 서버) 그대로 S2가 된다.
   예: MapLLM = MapWidget을 상속하고 setup에서 다른 서버 URL(LLM 라벨 지도로 띄운 Env)을 쓰기.
2. 목표 선택에도 LLM을 쓰면(BM25 후보 -> LLM 1회 선택) 서버 응답의 llm_calls/latency_ms.llm_ms를 채우고,
   여기서 Turn.llm_calls에 옮겨 적는다. 실행기/채점/요약은 바꿀 것 없음.
3. 비교는 `python -m eval.run --systems S0,S2` (S0와 같은 과제, 같은 시드).
"""
from __future__ import annotations


class MapLLM:
    name = "S2"
    uses_llm = True

    def __init__(self, env, llm, **kw):
        raise NotImplementedError("S2(map + LLM labels)는 라벨러 브랜치가 들어온 뒤 구현. 위 docstring 참고")
