# AXIS 번들 이미지: 공개 서버 + (선택) 관리 API + (선택) 지도 파이프라인 스케줄러 + 데모 사이트 4곳. docs/server-bundle.md §deploy
#   docker compose up --build                                   # 서버 + 데모 사이트(브라우저 없음, 스케줄러 꺼짐)
#   AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1 docker compose up --build   # 작업자(스케줄러) 켬: chromium 포함 이미지
# 비밀(관리 토큰, 세션 키)은 이미지에 넣지 않는다: 토큰은 compose secret 파일, 세션 키는 /data 볼륨에 처음 시작할 때 만든다.
FROM python:3.12-slim

ARG WITH_BROWSER=0
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    AXIS_WITH_BROWSER=${WITH_BROWSER} \
    AXIS_DATA_DIR=/data \
    AXIS_HOST=0.0.0.0 \
    AXIS_SEED_MAPS=/app/maps \
    AXIS_MAPS=/data/maps,/app/eval/maps/hanbit-living,/app/eval/maps/riverside-lib,/app/eval/maps/saesol-gov

WORKDIR /app
COPY requirements-bundle.txt ./
RUN pip install -r requirements-bundle.txt \
 && if [ "$WITH_BROWSER" = "1" ]; then python -m playwright install --with-deps chromium; fi \
 && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin axis \
 && mkdir -p /data && chown axis:axis /data

# 코드(읽기만): 서버/파이프라인/빌더, 스키마, 관측기, 위젯, 데모 시작 페이지, 데모 사이트 픽스처(tests/fixtures만).
# 확장/배포 검사(scripts/, extension/)는 이미지 밖(레포)에서 돈다
COPY axis/ axis/
COPY schema/models.py schema/models.py
COPY observer/observer.js observer/stability.py observer/
COPY widget/ widget/
COPY demo/ demo/
COPY tests/__init__.py tests/__init__.py
COPY tests/fixtures/ tests/fixtures/
# 지도: maps/는 첫 시작 때 /data/maps로 복사(AXIS_SEED_MAPS), 데모 픽스처 지도 3곳은 이미지에서 읽기만
COPY maps/ maps/
COPY eval/maps/hanbit-living/ eval/maps/hanbit-living/
COPY eval/maps/riverside-lib/ eval/maps/riverside-lib/
COPY eval/maps/saesol-gov/ eval/maps/saesol-gov/

USER axis
VOLUME ["/data"]
EXPOSE 8765 8766 8000 8001 8002 8003
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2).status == 200 else 1)"]
ENTRYPOINT ["python", "-m", "axis.bundle"]
CMD ["serve"]
