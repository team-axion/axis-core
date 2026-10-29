"""AXIS — 웹사이트를 Interaction Graph(Neo4j)로 변환.

crawl/      1단계: 크롤 + raw AX tree 수집
normalize/  2단계: 페이지·사이트 정규화, 실행 중 위치 판정
graph/      3단계: Neo4j 적재
"""
__version__ = "0.2"
