"""AXIS 지도 파이프라인: build -> validate -> label -> diff -> gate -> publish (+ rollback, drift-report). 문서: docs/pipeline.md

    python -m axis.pipeline run --url URL --site SITE [--label heuristic,manual] [--out maps] [빌더 옵션...]
    python -m axis.pipeline status | list | diff A B | publish V [--force] | rollback | drift-report | cron-line

빌더와는 CLI(`python -m axis.build --url --site --out`)와 출력 디렉터리 모양, 그리고 schema/models.py API로만 붙는다.
replay 게이트만 axis.build.replay의 Replayer/Browser를 라이브러리로 쓴다(gate.replay_routes 한 곳).
"""
