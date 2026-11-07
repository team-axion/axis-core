"""번들 설정: 환경 변수(AXIS_*) → BundleConfig. CLI 인자가 있으면 그게 이긴다(__main__.py). 표는 docs/server-bundle.md §7.

기본값은 "같은 맥에서 데모"다: 127.0.0.1에만 묶고, 관리 API·스케줄러·LLM은 꺼짐, 요청문/요소 이름은 DB에 안 남김.
비밀(관리 토큰, 세션 키)은 환경 변수/파일로만 받고 설정 출력(describe)에는 가린다.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from axis.build._paths import ROOT

DEMO_MAPS = ("eval/maps/hanbit-living", "eval/maps/riverside-lib", "eval/maps/saesol-gov")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def _list(v: Optional[str]) -> list[str]:
    return [x.strip() for x in (v or "").replace(";", ",").split(",") if x.strip()]


def _bool(v: Optional[str], default: bool) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _hostport(v: str, default_port: int) -> tuple[str, int]:
    h, _, p = v.rpartition(":")
    return (h.strip("[]") or "127.0.0.1", int(p)) if p.isdigit() else (v, default_port)


@dataclass
class BundleConfig:
    data: Path                                   # 쓰는 것 전부 여기(지도 루트 기본, axis.db, 세션 키/저장소, 잠금)
    maps: list[Path]                             # 첫 번째 = 파이프라인 지도 루트(관리/스케줄 대상). 나머지는 읽기만
    seed_maps: Optional[Path] = None             # 첫 지도 루트가 없으면 여기서 복사(도커 첫 시작)
    host: str = "127.0.0.1"
    port: int = 8765
    public_url: str = "http://127.0.0.1:8765"    # 브라우저가 보는 서버 주소(데모 사이트의 위젯 태그)
    allowed_hosts: list[str] = field(default_factory=list)
    cors_origins: list[str] = field(default_factory=list)
    cors_local: bool = True                      # 127.0.0.1/localhost 아무 포트 + chrome-extension:// 정규식
    rate: float = 20.0
    burst: int = 100
    max_body: int = 256 * 1024
    proxy_hops: int = 0
    trusted_proxies: list[str] = field(default_factory=lambda: ["127.0.0.1/32", "::1/128"])
    store_text: bool = False
    retention_days: float = 30.0
    reload_s: float = 2.0
    session_key_file: Optional[Path] = None
    session_store: Optional[Path] = None
    admin: bool = False
    admin_bind: tuple = ("127.0.0.1", 8766)
    admin_hosts: list[str] = field(default_factory=lambda: list(LOOPBACK_HOSTS))
    admin_bind_any: bool = False                 # 관리 리스너를 loopback 밖에 묶어도 됨(도커: 호스트 공개는 compose ports가 127.0.0.1로 막음)
    scheduler: bool = False
    schedule_sites: Optional[list[str]] = None   # None = 자동(pipeline.json 있고 허용되는 것)
    allow_origins: list[str] = field(default_factory=list)
    max_run_s: float = 3600.0
    guard_cap: int = 150
    tick_s: float = 30.0
    demo_sites: bool = False
    demo_bind: str = "127.0.0.1"
    demo_port: int = 8000
    llm_url: Optional[str] = None
    llm_rerank: bool = False
    llm_rewrite: Optional[str] = None

    @property
    def db(self) -> Path:
        return self.data / "axis.db"

    @property
    def pipeline_root(self) -> Path:
        return self.maps[0]

    def describe(self) -> dict:
        """설정 출력(비밀 없음: 관리 토큰은 안 들고 있고 키 파일은 경로만)."""
        d = asdict(self)
        return {k: (str(v) if isinstance(v, Path) else [str(x) for x in v] if isinstance(v, list) and v and isinstance(v[0], Path)
                    else v) for k, v in d.items()}


def from_env(env: Optional[dict] = None) -> BundleConfig:
    e = dict(os.environ if env is None else env)
    data = Path(e.get("AXIS_DATA_DIR") or ROOT / ".bundle-data").absolute()
    maps = [Path(x) for x in _list(e.get("AXIS_MAPS"))] or [ROOT / "maps", *(ROOT / m for m in DEMO_MAPS)]
    maps = [m if m.is_absolute() else (ROOT / m) for m in maps]
    port = int(e.get("AXIS_PORT") or 8765)
    public = e.get("AXIS_PUBLIC_URL") or f"http://127.0.0.1:{port}"
    pub_host = (urlparse(public).hostname or "").lower()
    hosts = _list(e.get("AXIS_ALLOWED_HOSTS")) or [*LOOPBACK_HOSTS, *([pub_host] if pub_host not in LOOPBACK_HOSTS else [])]
    store = e.get("AXIS_SESSION_STORE")
    rewrite = e.get("AXIS_LLM_REWRITE") or None
    cfg = BundleConfig(
        data=data, maps=maps, seed_maps=Path(e["AXIS_SEED_MAPS"]) if e.get("AXIS_SEED_MAPS") else None,
        host=e.get("AXIS_HOST") or "127.0.0.1", port=port, public_url=public.rstrip("/"), allowed_hosts=hosts,
        cors_origins=_list(e.get("AXIS_CORS_ORIGINS")), cors_local=_bool(e.get("AXIS_CORS_LOCAL"), True),
        rate=float(e.get("AXIS_RATE") or 20), burst=int(e.get("AXIS_BURST") or 100),
        max_body=int(e.get("AXIS_MAX_BODY") or 256 * 1024), proxy_hops=int(e.get("AXIS_PROXY_HOPS") or 0),
        trusted_proxies=_list(e.get("AXIS_TRUSTED_PROXIES")) or ["127.0.0.1/32", "::1/128"],
        store_text=_bool(e.get("AXIS_STORE_TEXT"), False), retention_days=float(e.get("AXIS_RETENTION_DAYS") or 30),
        reload_s=float(e.get("AXIS_RELOAD_S") or 2),
        session_key_file=Path(e.get("AXIS_SESSION_KEY_FILE") or data / "session.key"),
        session_store=None if (store or "").lower() == "off" else Path(store or data / "sessions.db"),
        admin=_bool(e.get("AXIS_ADMIN"), False), admin_bind=_hostport(e.get("AXIS_ADMIN_BIND") or "127.0.0.1:8766", 8766),
        admin_hosts=_list(e.get("AXIS_ADMIN_HOSTS")) or list(LOOPBACK_HOSTS),
        admin_bind_any=_bool(e.get("AXIS_ADMIN_BIND_ANY"), False),
        scheduler=_bool(e.get("AXIS_SCHEDULER"), False),
        schedule_sites=_list(e.get("AXIS_SCHEDULE_SITES")) or None, allow_origins=_list(e.get("AXIS_ALLOW_ORIGINS")),
        max_run_s=float(e.get("AXIS_MAX_RUN_S") or 3600), guard_cap=int(e.get("AXIS_GUARD_CAP") or 150),
        tick_s=float(e.get("AXIS_TICK_S") or 30),
        demo_sites=_bool(e.get("AXIS_DEMO_SITES"), False), demo_bind=e.get("AXIS_DEMO_BIND") or "127.0.0.1",
        demo_port=int(e.get("AXIS_DEMO_PORT") or 8000),
        llm_url=e.get("AXIS_LLM_URL") or None, llm_rerank=_bool(e.get("AXIS_LLM_RERANK"), False),
        llm_rewrite=rewrite if rewrite in ("max", "concat") else None)
    validate(cfg)
    return cfg


def validate(c: BundleConfig) -> None:
    """위험한 설정은 시작 전에 거부."""
    for o in c.cors_origins:
        u = urlparse(o)
        if "*" in o or u.scheme not in ("http", "https", "chrome-extension") or not u.netloc or u.path not in ("", "/"):
            raise ValueError(f"AXIS_CORS_ORIGINS는 정확한 출처만(scheme://host[:port], 와일드카드/경로 없음): {o!r}")
    if "*" in c.allowed_hosts:
        raise ValueError("AXIS_ALLOWED_HOSTS에 '*'는 안 됨(Host 검사를 끄는 것과 같음)")
    if c.admin_bind[0] not in ("127.0.0.1", "::1", "localhost") and not c.admin_bind_any:
        raise ValueError(f"AXIS_ADMIN_BIND {c.admin_bind[0]}는 loopback이 아님. 정말이면 AXIS_ADMIN_BIND_ANY=1 "
                         "(토큰이 평문 HTTP로 다님, 관리 포트는 프록시/인터넷에 내보내지 말 것)")
    if c.proxy_hops < 0 or c.proxy_hops > 5:
        raise ValueError("AXIS_PROXY_HOPS는 0-5")
    if c.rate <= 0 or c.burst < 1:
        raise ValueError("AXIS_RATE > 0, AXIS_BURST >= 1")
    if (c.llm_rerank or c.llm_rewrite) and not c.llm_url:
        raise ValueError("LLM 옵션(AXIS_LLM_RERANK/AXIS_LLM_REWRITE)은 AXIS_LLM_URL을 줬을 때만")
