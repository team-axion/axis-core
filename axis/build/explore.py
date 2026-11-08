"""클릭 BFS (Adaptive BFS + 멀티그래프).

- 상태(Node) 키 = (url_template, ui_key). 이미 있는 상태로 가는 엣지도 전부 저장한다(트리 아님).
- 요소 정체성(ident) = frame + key_src + 상태 플래그 + href 템플릿. 한 번 누른 정체성은 다른 상태에서 다시 안 누르고
  관측 결과를 복사한 추론 행동(observed_n=0)으로 남긴다(WebNavigator 부모-자식 차이와 같은 효과; 공통 메뉴 링크 규칙).
  단 in-place 결과(모달/메뉴/탭)는 상태마다 다르므로 복사하지 않고 dst=null(not_executed_budget)로 둔다.
- 같은 구조 형제 3개 이상(같은 role+마스킹 이름, 또는 같은 href 템플릿의 링크) → 최대 2개만 눌러 보고 collection_item 행동 하나.
- 불안정 요소(N회 로드 기준)는 영역 슬롯 하나로 접거나 버린다(stability.py).
- 상태 도달: URL로 바로 열 수 있으면 goto, 아니면 부모에서 클릭/호버 재생(관측기 resolve). 도착은 키로 확인.

v0.1 (2026-11-06, docs/builder-v01.md):
- 상태 키 = (url_template, ui_key, 내용 서명). 내용 서명 = 보이는 폼 칸(rev3 §3 variant 규칙). 같은 URL 템플릿의 다른
  화면(/account/login vs register)을 따로 탐색한다. 묶음/슬롯으로 들어간 템플릿(컬렉션 항목)은 서명을 ""로 둔다.
- 호버 메뉴: nav/header 안 호버 후보에 마우스를 올려 새로 보이는 요소가 있으면 in-place 상태(ui.expanded에 'hover:…').
- 무한 스크롤: URL로 열리는 새 상태에서 끝까지 스크롤(최대 cfg.scroll번), 붙은 요소는 묶음/슬롯으로만 접는다.
- 같은 출처 iframe 안 링크/버튼도 누른다(입력·제출은 안 함). iframe 안 이동은 self-loop + note.
- 상태당 시간 예산(page_budget_s), dst 모름 사유 rev3(inferred_inplace/click_failed/new_tab/post_navigation/robots), Action.note.

v0.2 (2026-11-06, docs/builder-v02.md):
- href 먼저: 같은 출처 GET 링크(onclick/target 없음)는 누르고 돌아오는 대신 주소로 한 번 연다(문서 1개, 부모 상태 복귀 불필요).
  같은 URL 템플릿이 이미 상태면 열지 않고 dst를 그 상태로 채운다(observed_n=0, note).
- 후보 순서: DOM 순서 대신 점수(새 URL 템플릿 > 버튼/탭 > 이미 아는 템플릿, 영역 가중, 같은 영역+role의 새 상태 확률
  (S+1)/(N+2), 여러 상태에서 본 아직 안 누른 전역 메뉴는 뒤로). 동점은 DOM 순서(결정적).
- 예산 분리: 제자리 상태(메뉴/대화상자/호버) 상한 따로(max_inplace_states), 제자리 탐색이 쓰는 문서 로드는
  max_page_loads × inplace_load_share까지.
- 예산 때문에 안 누른 같은 출처 GET 링크는 href 템플릿이 이미 상태 하나면 dst를 채운다(observed_n=0, note).
- 경계: 다른 출처 로그인/SSO(IdP 호스트, 인증 경로, 리다이렉트 hop)는 auth_boundary, 로그인/결제 화면(같은 출처, 비밀번호/카드 칸)은
  관문 상태로 두고 더 펼치지 않음. 관문 근거(gate)는 writer가 그 상태로 가는 행동에 붙인다(스키마 rev4).
- 쿠키/동의 배너: 감지해서 그 안 버튼은 안 누르고, 화면을 가리는(fixed/sticky) 배너는 CSS로 숨겨 가려진 후보가 안 버려지게.
- 실사이트 감속(polite): 문서 403 → 정지, 429/503 → Retry-After만큼 쉬고 요청 간격 2배 + 한 번 다시, 두 번째면 정지.

낱말 칸 템플릿 (2026-11-07, docs/map-completeness.md §9, `--word-templates`, 기본 merge = 위 동작 그대로):
- split: URL 형제 일반화를 낱말 칸에는 안 씀(ID/숫자 칸만 *). eval mv-off와 같은 지도.
- verify: 낱말 칸 * 템플릿(형제 일반화로 생긴 *)으로 가는 href 먼저 링크는 템플릿당 한 번, 첫 인스턴스로 채우지 않고
  두 번째 인스턴스를 주소로 열어 본다. 상태 키(내용 서명 포함)가 같으면 합침 확인, 다르면 variant로 갈라지고 그 뒤 형제는
  nav_state_for가 None(상태 둘 이상)이라 열어 본다(템플릿당 열기 상한 없음: 형제가 많은 실사이트 템플릿이면 예산을 거기 씀, §9.8 M3).
  예산/깊이로 막혔으면 안 염. 컬렉션 템플릿, 대표가 이미 URL 둘 이상을 본 템플릿, safe-forms 확인 화면 입구 링크에는 안 씀.
  열기가 실패하면 클릭으로 넘어가지 않고 merge처럼 대표 상태로 추론(리뷰 반영, §9.8).

템플릿 가드 / 항목 수집 / 제목 패턴 (2026-11-08, docs/builder-templates.md, 전부 옵션, 기본은 위 동작 그대로):
- guard(`--word-templates guard`): 낱말 칸은 처음에 글자 그대로(split). 같은 merge 템플릿의 인스턴스 둘을 URL로 열어 본 뒤
  본문 구조 서명(chrome 밖 part_features) Jaccard ≥ word_guard_tau면 그 템플릿을 승인(merge처럼 *, 남은 형제는 추론),
  아니면 거절(형제는 따로 상태, 템플릿당 word_guard_k개까지 열고 넘으면 not_executed_budget).
- harvest_items(N > 0): 이미 찍은 관측에서(문서 로드 0) 같은 영역의 같은 href 템플릿 링크 3개 이상(묶음 규칙) 멤버의 (이름, href)를
  모은다. writer가 컬렉션 행동과 이어 items/ 파일로 쓴다(행동마다 최대 N, 처음 본 순서).
- title_pattern: 상태마다 본 인스턴스 제목(최대 5)을 모아 두고 writer가 공통 앞/뒤 + '…'로 제목을 만든다.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ..crawl.urls import normalize, page_key
from . import forms as F
from . import risk as R
from ._paths import models, obs_stability
from . import gates as GT
from . import prefetch as PF
from . import robotsfetch as RF
from . import safeforms as SF
from .snapshot import Snap, content_sig, flags, loc_json, locator_of, slot_locator
from .stability import StabInfo, ekey, inherit, measure
from .templates import SPLIT_MIN_VARY, WORD_TEMPLATE_MODES, Templater, origin_of, path_query, word_wildcard_at

M = models
CLICK_ROLES = {"link", "button", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "treeitem", None}
Key = tuple  # (url_template, ui_key, 내용 서명)
HOVER_ROLES = {"link", "button", "menuitem", None}


@dataclass
class Config:
    depth: int = 2
    max_states: int = 150
    max_clicks: int = 400
    loads: int = 3
    stability_threshold: float = 0.8
    delay_ms: int = 300
    quiet_ms: int = 500
    max_wait_ms: int = 8000
    max_wall_s: float = 1800
    max_page_loads: int = 1000
    explore_search: bool = False
    page_budget_s: float = 120       # 상태 하나를 펼치는 데 쓰는 시간 상한 (넘으면 남은 후보는 not_executed_budget)
    hover: bool = True               # 호버 메뉴 탐색
    max_hovers: int = 8              # 상태당 호버 시도 상한
    scroll: int = 3                  # 무한 스크롤: 새 상태당 끝까지 스크롤 횟수 상한 (0 = 끔)
    frames: bool = True              # 같은 출처 iframe 안 요소 클릭
    # v0.2 (끄면 v0.1 동작, 측정용)
    href_first: bool = True          # 같은 출처 GET 링크는 주소로 한 번 열기 (+ 같은 템플릿이면 안 열고 dst 채움)
    prioritize: bool = True          # 후보 점수 순서 (끄면 DOM 순서)
    split_budget: bool = True        # 제자리 상태 상한/문서 로드 몫을 따로
    max_inplace_states: int = 0      # 0 = max(2, max_states // 2)
    inplace_load_share: float = 0.35  # 제자리 탐색(호버, 제자리 상태 펼치기, 제자리 결과 클릭)이 쓸 수 있는 문서 로드 몫
    infer_href: bool = True          # 예산으로 안 누른 GET 링크의 dst를 href 템플릿으로 채우기
    hide_banners: bool = True        # 쿠키/동의 배너 감지(그 안 안 누름) + 가리는 배너 CSS 숨김
    gates: bool = True               # 관문 상태(로그인/결제 화면) 판정 + 더 안 펼침, auth_boundary
    polite: bool = False             # 실사이트 감속/정지 (빌드에서 robots를 지킬 때 켬)
    # safe-forms (opt-in, loopback 호스트만, safeforms.py): 폼 단계 채우기 + 커밋 버튼 기록(안 누름) + 깊이 끝 확인 창 입구
    safe_forms: bool = False
    form_steps: int = 4              # 깊이와 따로 쓰는 단계/확인 창 사슬 길이 상한
    # 낱말 칸 템플릿(docs/map-completeness.md §9): merge(지금) | verify(두 번째 인스턴스를 한 번 열어 확인) | split(안 묶음)
    word_templates: str = "merge"
    word_guard_tau: float = 0.5      # guard: 본문 구조 Jaccard 문턱(DEV 픽스처에서 고름, docs/decisions-log.md builder-templates)
    word_guard_k: int = 8            # guard: 거절한 템플릿에서 따로 여는 인스턴스 상한
    harvest_items: int = 0           # 컬렉션 항목 수집: 행동마다 최대 개수(0 = 끔)
    title_pattern: bool = False      # 여러 인스턴스를 본 상태의 제목을 공통 앞/뒤 패턴으로


@dataclass
class Node:
    key: Key
    url: str
    snap: Snap
    stab: StabInfo
    depth: int
    order: int
    entry: bool = False
    url_reachable: bool = False
    via: tuple | None = None          # (부모 키, locator dict, pick) - URL로 못 열 때 재생
    sample_urls: list = field(default_factory=list)
    observed_n: int = 1
    csig: str = ""                    # 내용 서명 (첫 관측)
    scroll_snap: Snap | None = None   # 스크롤 뒤 관측 (붙은 요소 포함) - 후보는 이것으로
    appended: set = field(default_factory=set)   # 스크롤로 붙은 요소의 ekey
    gate: str | None = None           # v0.2 관문 화면(auth|apply|pay)과 근거
    gate_why: str = ""
    step: bool = False                # safe-forms: 폼 단계 버튼으로 온 제자리 상태 (컬렉션 템플릿이어도 키에 내용 서명)
    chain: int = 0                    # safe-forms: 단계/확인 창 사슬에서 몇 번째 (form_steps까지, 깊이와 따로)
    filled: bool = False              # safe-forms: 더미 값을 넣은 폼의 다음 화면 → 그 폼의 커밋 버튼은 안 누름
    titles: list = field(default_factory=list)   # 본 인스턴스 제목(최대 5, title_pattern)

    @property
    def cands_snap(self) -> Snap:
        return self.scroll_snap or self.snap


@dataclass
class Edge:
    src: Key
    kind: str
    locator: "M.Locator"
    slot: "M.ParamSlot | None"
    dst: Key | None
    reason: str | None
    risk: "M.Risk"
    observed_n: int
    region: str | None
    stability: "M.Stability | None"
    requires: list = field(default_factory=list)     # Edge 인덱스
    dst_consistency: float | None = None
    note: str | None = None
    group: tuple | None = None        # 묶음/슬롯 행동이면 (ctx, role) — writer가 수집한 항목과 잇는 데 씀(지도 파일에는 안 씀)
    href: str | None = None           # 이 요소의 href(같은 출처일 때, 항목 주소용)


@dataclass
class Outcome:
    kind: str                # nav | inplace | noop | frame | null
    dst: Key | None
    reason: str | None
    risk: "M.Risk"


@dataclass
class Cand:
    kind: str                # el | group | slot
    els: list
    ident: str
    slot_name: str | None = None
    seen: int | None = None  # 슬롯/묶음의 stability.seen


@dataclass
class ClickResult:
    kind: str
    dst: Key | None = None
    reason: str | None = None
    nonget: list = field(default_factory=list)
    dialogs: list = field(default_factory=list)
    refused: str = ""        # 누르기 직전 검사에서 거절한 근거
    note: str = ""
    gate: str | None = None  # v0.2: 다른 출처 로그인/결제로 가는 이동이면 auth|pay (host_list 근거)
    gate_why: str = ""


def _slug(s: str) -> str:
    return re.sub(r"[^\w]+", "_", M.mask_text(s).lower()).strip("_#")[:30]


def _group_css(css_list: list[str]) -> str | None:
    """묶음 멤버의 css에서 서로 다른 칸의 :nth-of-type(n)만 지운 공통 css (슬롯 바인딩용)."""
    parts = [c.split(" > ") for c in css_list if c]
    if not parts or len({len(p) for p in parts}) != 1:
        return css_list[0] if css_list else None
    out = []
    for col in zip(*parts):
        out.append(col[0] if len(set(col)) == 1 else re.sub(r":nth-of-type\(\d+\)", "", col[0]))
    return " > ".join(out)


class Explorer:
    def __init__(self, br, cfg: Config, rules: R.RiskRules, robots, start_url: str, log=print):
        self.br, self.cfg, self.rules, self.robots, self.log = br, cfg, rules, robots, log
        if cfg.safe_forms:          # 외부 사이트에는 절대 안 켬(폼 입력 금지 규칙): loopback 호스트 + siteguard 없음
            SF.local_only(start_url)
            if getattr(br, "guard", None):
                raise ValueError("--safe-forms cannot run under the real-site guard (siteguard)")
        if cfg.word_templates not in WORD_TEMPLATE_MODES:
            raise ValueError(f"word_templates must be one of {WORD_TEMPLATE_MODES}, got {cfg.word_templates!r}")
        self.origin = origin_of(start_url)
        self.tm = Templater(self.origin, SPLIT_MIN_VARY if cfg.word_templates == "split" else None,
                            guard=cfg.word_templates == "guard")
        self.guard_rejected: set[str] = set()   # guard: 거절한 merge 경로 템플릿
        self.guard_log: list[dict] = []         # guard: 판정 기록(build_metrics)
        self.harvest: list[tuple] = []          # 항목 수집: (상태 키, ctx, role, 이름, href 정규화, 본 인스턴스 경로)
        self._harvest_seen: set = set()
        self.word_probed: set[str] = set()      # verify: 두 번째 인스턴스를 열어 본 낱말 칸 템플릿
        self.nodes: dict[Key, Node] = {}
        self.edges: list[Edge] = []
        self.outcomes: dict[str, Outcome] = {}
        self.risky_names: dict[str, str] = {}   # role|마스킹 이름 -> 사유 (not_executed_risky | post_navigation)
        self.coll_urls: set[str] = set()        # 묶음/슬롯 클릭으로 도착한 URL (컬렉션 항목 템플릿 판정)
        self._doc_origin = None                 # 마지막으로 본 문서의 timeOrigin (prefetch 확인)
        self.c = Counter()               # 지표 카운터
        self.cap_hits: set[str] = set()
        self.warnings: list[str] = []
        self.at: Key | None = None
        self.t0 = time.monotonic()
        # v0.2
        self.delay_ms = cfg.delay_ms            # 감속하면 늘어남 (cfg는 manifest에 처음 값 그대로)
        self.stop_reason: str | None = None     # 실사이트 정지(403, 429/503 두 번)
        self.throttled = 0
        self.ident_seen = Counter()             # 후보 정체성 -> 본 상태 수 (전역 메뉴 판정)
        self.cls_stats: dict = {}               # (영역 첫 칸, role) -> [실행 수 N, 새 상태 낸 수 S]
        self.inplace_docs = 0                   # 제자리 탐색에 쓴 문서 로드
        self.occluded_by = Counter()            # 가려진 후보의 covered_by (새 상태 첫 관측 기준)
        self.banner_texts: list[str] = []
        self.max_inplace = cfg.max_inplace_states or max(2, cfg.max_states // 2)

    # ───────── 공통 ─────────
    def warn(self, msg: str):
        self.warnings.append(msg)
        self.log("  ! " + msg)

    def stop(self, why: str):
        if not self.stop_reason:
            self.stop_reason = why
            self.cap_hits.add("site_stopped")
            self.warn(f"W_SITE_STOP {why} (polite mode: no more requests)")

    async def polite(self, status: int | None, retry_after: str | None, url: str) -> None:
        """실사이트 감속(cfg.polite): 문서 403 → 정지. 429/503 → Retry-After(없으면 30 s, 최대 120 s)만큼 쉬고 요청 간격 2배,
        두 번째면 정지(다시 시도·우회 안 함). siteguard가 켜져 있으면 거기서 먼저 정지한다(더 엄격)."""
        if not self.cfg.polite or status not in (403, 429, 503) or self.stop_reason:
            return
        if status == 403:
            self.stop(f"HTTP 403 {path_query(url)}")
            return
        self.throttled += 1
        if self.throttled >= 2:
            self.stop(f"HTTP {status} again ({self.throttled}x) {path_query(url)}")
            return
        wait = min(RF.retry_after_s(retry_after, 30.0), 120.0)
        self.delay_ms = max(self.delay_ms * 2, 1000)
        self.c["throttle_waits"] += 1
        self.warn(f"W_THROTTLED HTTP {status} at {path_query(url)}: waiting {wait:.0f}s, delay_ms -> {self.delay_ms}")
        await asyncio.sleep(wait)

    def inplace_over(self) -> bool:
        """제자리 탐색 문서 로드 몫을 다 썼나 (split_budget)."""
        return self.cfg.split_budget and self.inplace_docs >= self.cfg.inplace_load_share * self.cfg.max_page_loads

    def out_of_budget(self) -> str | None:
        if self.stop_reason:
            return "site_stopped"
        if self.br.guard and self.br.guard.stopped:      # 실사이트 정지(429/403/봇 확인, siteguard.py): 더 누르지 않음
            return "site_stopped"
        if self.c["clicks"] >= self.cfg.max_clicks:
            return "max_clicks"
        if time.monotonic() - self.t0 > self.cfg.max_wall_s:
            return "max_wall_s"
        # 실제 문서 요청 수(browser.doc_requests: goto + 클릭 이동 + iframe + 리다이렉트 hop + 새 탭)에
        # 클릭 하나의 최악 비용(클릭 이동 1 + 새 상태 로드 max(1, loads-1) + 복귀 1)을 더해 상한을 넘으면 멈춤
        if self.br.doc_requests + max(1, self.cfg.loads - 1) + 2 > self.cfg.max_page_loads:
            return "max_page_loads"
        return None

    async def pause(self):
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)

    async def goto(self, url: str) -> int | None:
        await self.pause()
        st = await self.br.goto(url, self.cfg.quiet_ms, self.cfg.max_wait_ms)
        if self.cfg.polite and st in (403, 429, 503):
            await self.polite(st, self.br.t.main_retry_after, url)
            if st != 403 and not self.stop_reason:          # 쉬었으면 한 번만 다시 (두 번째 429/503이면 polite()가 정지)
                await self.pause()
                st = await self.br.goto(url, self.cfg.quiet_ms, self.cfg.max_wait_ms)
                await self.polite(st, self.br.t.main_retry_after, url)
        return st

    async def consent(self) -> None:
        """쿠키/동의 배너 감지 + 가리는 배너 숨김(browser.BANNER_JS). 숨기기 전 관측에서 가려졌던 후보 수를 센다(측정)."""
        b = await self.br.hide_banners(False)
        if not b.get("detected"):
            return
        self.c["consent_banner_docs"] += 1
        self.banner_texts += [t for t in b.get("texts", []) if t not in self.banner_texts][:max(0, 5 - len(self.banner_texts))]
        if not b.get("fixed"):
            return
        before, _ = await self.br.observe()
        await self.br.hide_banners(True)
        after, _ = await self.br.observe()
        self.c["consent_banner_hidden_docs"] += 1
        cov = lambda o: sum(1 for e in o["elements"] if e["vis"].get("covered") and e["vis"].get("visible")  # noqa: E731
                            and e.get("role") in CLICK_ROLES)
        self.c["occluded_before_hide"] += cov(before)
        self.c["occluded_after_hide"] += cov(after)

    async def snapshot(self) -> Snap:
        if self.cfg.hide_banners:
            await self.consent()
        obs, extras = await self.br.observe()
        url = self.br.page.url
        await self.check_prefetch()
        return Snap(url=url, obs=obs, extras=extras, template=self.tm.template(url))

    async def check_prefetch(self):
        """문서마다 한 번: prefetch로 받은 문서인가(빌더가 못 센 요청) + 막은 규칙 수 (prefetch.py)."""
        try:
            t_origin, dtype, blocked = __import__("json").loads(await self.br.page.evaluate(PF.NAV_JS))
        except Exception:  # noqa: BLE001
            return
        if t_origin == self._doc_origin:
            return
        self._doc_origin = t_origin
        self.c["prefetch_rules_neutralized"] += int(blocked or 0)
        if dtype in ("navigational-prefetch", "prefetch", "prerender"):
            self.c["prefetch_navs"] += 1          # route 밖에서 받은 문서: 한 번 더 센다
            self.br.doc_requests += 1
            self.warn(f"W_PREFETCH_NAV {path_query(self.br.page.url)} was served by {dtype} (not neutralized)")

    def is_coll(self, tmpl: str) -> bool:
        """컬렉션 템플릿(내용 서명으로 안 가름): 묶음/슬롯 클릭으로 온 URL의 템플릿, 또는 guard가 승인한 템플릿
        (본문 구조가 같다고 이미 판정함 = 항목마다 다른 폼 칸은 항목 데이터, rev3 §3 컬렉션 규칙과 같은 뜻)."""
        if self.cfg.word_templates == "guard" and tmpl.split("?", 1)[0] in self.tm.approved:
            return True
        return any(self.tm.template(u, add=False) == tmpl for u in self.coll_urls)

    def key_of(self, snap: Snap, step: bool = False) -> Key:
        """상태 키. 컬렉션 항목 템플릿이면 내용 서명을 안 쓴다(항목마다 옵션이 달라도 같은 화면, rev3 §3).
        step=True(safe-forms 폼 단계 결과)면 컬렉션 템플릿이어도 내용 서명을 쓴다(1단계/2단계/3단계는 다른 화면)."""
        return (snap.template, snap.ui.key(), "" if self.is_coll(snap.template) and not step else content_sig(snap.obs))

    def curkey(self, node: Node) -> Key:
        """노드의 지금 템플릿 기준 키 (형제 URL을 더 보면 템플릿이 일반화될 수 있음: /products/a → /products/*)."""
        t = self.tm.template(node.url)
        return (t, node.key[1], "" if self.is_coll(t) and not node.step else node.csig)

    def find(self, key: Key) -> Node | None:
        return self.nodes.get(key) or next((n for n in self.nodes.values() if self.curkey(n) == key), None)

    def href_info(self, el: dict, page_url: str) -> tuple[str, str]:
        """(href 종류, 템플릿): ('', '') 없음 / ('anchor', '#') 같은 페이지 / ('off', 출처) / ('same', 템플릿)."""
        h = el.get("href")
        if not h or not h.startswith(("http://", "https://")):
            return "", ""
        if origin_of(h) != self.origin:
            return "off", origin_of(h)
        if "#" in h and normalize(h) == normalize(page_url):
            return "anchor", "#"
        return "same", self.tm.template(h, add=False)    # 알려진 URL 집합에는 구체 요소의 href만 넣는다(candidates)

    def stab_of(self, node: Node, el: dict) -> "M.Stability":
        return M.Stability(loads=node.stab.loads, seen=min(node.stab.loads, node.stab.seen.get(ekey(el), node.stab.loads)))

    def add_edge(self, node: Node, kind: str, loc, slot, dst, reason, risk, observed_n, el, stab, **kw) -> int:
        if kw.get("note"):
            kw["note"] = kw["note"][:300]
        h = el.get("href")
        kw.setdefault("href", h if h and h.startswith(("http://", "https://")) and origin_of(h) == self.origin else None)
        self.edges.append(Edge(node.key, kind, loc, slot, dst, None if dst is not None else reason, risk, observed_n,
                               el.get("region"), stab, **kw))
        return len(self.edges) - 1

    # ───────── 상태 등록 / 도달 ─────────
    async def arrive(self, snap: Snap, parent: Node | None, via: tuple | None, entry: bool = False,
                     coll: bool = False, step: bool = False) -> Key | None:
        """지금 페이지(snap)를 상태로. 새 상태면 N회 로드로 안정성 측정 + URL 도달 가능 여부 확인 + 무한 스크롤 확인.
        coll=True: 묶음/슬롯 클릭으로 온 페이지(컬렉션 항목) → 그 템플릿은 내용 서명으로 안 가름.
        step=True: safe-forms 폼 단계 결과 → 키에 내용 서명(key_of)."""
        if coll and via is None:
            self.coll_urls.add(snap.url)
        key = self.key_of(snap, step)
        n = self.find(key)
        if n is not None:
            n.observed_n += 1
            self.note_instance(n, snap)
            pq = path_query(snap.url)
            if pq not in n.sample_urls and len(n.sample_urls) < 5:
                n.sample_urls.append(pq)
            cmp = obs_stability.compare_sig(n.snap.obs["signature"], snap.obs["signature"], n.stab.volatile)
            if cmp["verdict"] == "different":
                self.c["variant_conflicts"] += 1
                self.warn(f"W_VARIANT_CONFLICT {key} differs from first observation "
                          f"(jaccard {cmp['score']}, parts {cmp['differing_parts'][:3]}); v0 keeps variant=''")
            # 같은 상태의 다른 인스턴스(다른 주문, login vs register처럼 합쳐진 화면)면 요소가 다를 수 있다 → 대표 URL로 다시 감
            self.at = n.key if normalize(snap.url) == normalize(n.url) else None
            return n.key
        n_inplace = sum(1 for x in self.nodes.values() if x.via is not None)
        if self.cfg.split_budget and via is not None:       # v0.2: 제자리 상태는 따로 센다
            if n_inplace >= self.max_inplace:
                self.cap_hits.add("max_inplace_states")
                return None
        elif len(self.nodes) - (n_inplace if self.cfg.split_budget else 0) >= self.cfg.max_states:
            self.cap_hits.add("max_states")
            return None
        snaps = [snap.obs]
        reachable, reloaded = entry, False
        need = max(1, self.cfg.loads - 1)
        for i in range(need):
            if self.stop_reason:
                break
            await self.goto(snap.url)
            s2 = await self.snapshot()
            if self.key_of(s2, step) != key:
                break
            reachable = reloaded = True
            if len(snaps) < self.cfg.loads:
                snaps.append(s2.obs)
        thr = self.cfg.stability_threshold
        stab = measure(snaps, thr) if reachable or parent is None else inherit(snap.obs, parent.stab, thr)
        node = Node(key, snap.url, snap, stab, 0 if parent is None else parent.depth + 1, len(self.nodes), entry,
                    reachable, via, [path_query(snap.url)], csig=content_sig(snap.obs), step=step)
        if self.cfg.gates and not entry:      # v0.2 관문 화면 (도착 화면 DOM 사실, gates.gate_of_page)
            node.gate, node.gate_why = GT.gate_of_page(snap.extras.get("page"))
            if node.gate:
                self.c[f"gate_states_{node.gate}"] += 1
        cov = [e for e in snap.elements if e["vis"].get("covered") and e["vis"].get("visible") and e["vis"]["ax_included"]
               and e.get("role") in CLICK_ROLES]
        self.c["occluded_candidates"] += len(cov)       # 가려져서 후보에서 빠지는 요소(forms.usable), 새 상태 첫 관측 기준
        self.occluded_by.update((e["vis"].get("covered_by") or "?")[:50] for e in cov)
        self.nodes[key] = node
        self.note_instance(node, snap)
        if self.cfg.word_templates == "guard" and via is None:
            self.guard_observe(node)
        self.at = key if reachable else None
        if reloaded and self.cfg.scroll > 0:     # 지금 페이지 = 방금 새로 로드한 이 상태
            await self.scroll_probe(node)
        if stab.volatile:
            self.c["volatile_regions"] += len(stab.volatile)
        self.log(f"  + state #{node.order} d{node.depth} {key[0]} [{key[1]}] reachable={reachable} "
                 f"loads={len(snaps)} volatile={stab.volatile}")
        return key

    # ───────── 템플릿 가드 / 항목 수집 (docs/builder-templates.md) ─────────
    @staticmethod
    def main_features(obs: dict) -> set:
        """본문 구조 서명: chrome 영역(banner/navigation/contentinfo/complementary) 밖 영역의 part_features 합집합."""
        pf = (obs.get("signature") or {}).get("part_features") or {}
        return {f for r, fs in pf.items() if r.split(">")[0].split(":")[0].split("#")[0] not in M.CHROME_REGIONS for f in fs}

    @staticmethod
    def jaccard(a: set, b: set) -> float:
        return 1.0 if not a and not b else len(a & b) / len(a | b)

    def guard_instances(self, wt: str) -> list:
        """URL로 도착한 상태 중 merge 템플릿이 wt이고 거기서 낱말 칸이 *인 것(도착 순서)."""
        return [n for n in sorted(self.nodes.values(), key=lambda x: x.order)
                if n.via is None and not n.entry and word_wildcard_at(n.url, wt) and self.tm.merge_template(n.url) == wt]

    def guard_observe(self, node: Node) -> None:
        """guard: 새 상태가 아직 안 정한 낱말 칸 템플릿의 두 번째 인스턴스면 처음 두 인스턴스의 본문 구조로 승인/거절."""
        wt = self.tm.merge_template(node.url)
        if not word_wildcard_at(node.url, wt) or wt in self.tm.approved or wt in self.guard_rejected:
            return
        inst, urls = [], set()
        for n in self.guard_instances(wt):
            if normalize(n.url) not in urls:
                urls.add(normalize(n.url))
                inst.append(n)
        if len(inst) < 2:
            return
        a, b = inst[:2]
        j = round(self.jaccard(self.main_features(a.snap.obs), self.main_features(b.snap.obs)), 4)
        ok = j >= self.cfg.word_guard_tau
        (self.tm.approve(wt) if ok else self.guard_rejected.add(wt))
        self.c["word_guard_approved" if ok else "word_guard_rejected"] += 1
        self.guard_log.append({"template": wt, "urls": [path_query(a.url), path_query(b.url)], "jaccard": j,
                               "verdict": "merge" if ok else "split"})
        self.log(f"  = word-template guard {wt}: J={j} -> {'merge' if ok else 'split'}")

    def guard_capped(self, href: str) -> bool:
        """guard: 거절한 템플릿의 인스턴스를 이미 word_guard_k개 열었나(더 안 엶)."""
        wt = self.tm.merge_template(href)
        return wt in self.guard_rejected and len(self.guard_instances(wt)) >= self.cfg.word_guard_k

    def note_instance(self, node: Node, snap: Snap) -> None:
        """도착할 때마다(새 상태든 같은 상태의 다른 인스턴스든): 제목 기록 + 항목 수집(문서 로드 0)."""
        t = M.norm_ws(snap.obs.get("title"))
        if t and t not in node.titles and len(node.titles) < 5:
            node.titles.append(t)
        if self.cfg.harvest_items > 0:
            self.harvest_snap(node, snap)

    def harvest_snap(self, node: Node, snap: Snap) -> None:
        """같은 영역(ctx)·role=link·같은 href 템플릿(* 있음) 링크 3개 이상 = 묶음 규칙의 멤버를 항목 후보로. 이름이 같은 묶음
        (모두 '예약하기')은 이름으로 못 가르므로 뺀다. 순서 = DOM 순서, 같은 (상태, ctx, href)는 한 번만.
        안정성 규칙상 불안정한 요소(로드마다 바뀌는 피드 항목, collapse/drop)는 안 모은다(다음에 없을 항목)."""
        key = node.key
        by: dict = {}
        for e in snap.elements:
            h = e.get("href")
            if e.get("role") != "link" or not h or not F.usable(e) or snap.extra(e).get("consent"):
                continue
            if node.stab.decision.get(ekey(e), "concrete") != "concrete" or node.stab.slot_region(e.get("region")) in node.stab.volatile:
                continue
            kind, tmpl = self.href_info(e, snap.url)
            if kind == "same" and "*" in tmpl:
                by.setdefault((e["ctx"], tmpl), []).append(e)
        pq = path_query(snap.url)
        for (ctx, _), members in by.items():
            if len(members) < 3 or len({M.norm_ws(m.get("name")) for m in members}) < 2:
                continue
            for m in members:
                k = (key, ctx, normalize(m["href"]))
                if k not in self._harvest_seen and M.norm_ws(m.get("name")):
                    self._harvest_seen.add(k)
                    self.harvest.append((key, ctx, "link", M.norm_ws(m.get("name")), normalize(m["href"]), pq))

    async def scroll_probe(self, node: Node) -> None:
        """무한 스크롤: 끝까지 스크롤 → 대기, 문서 높이가 안 늘면 멈춤(최대 cfg.scroll번). 새로 붙은 요소가 있으면
        그 관측을 후보용으로 쓴다(붙은 요소는 묶음/슬롯으로만 접힘, candidates). 문서 요청은 안 늘어남(fetch만)."""
        s_pre = await self.snapshot()           # 같은 로드의 스크롤 전 (다른 로드와 비교하면 피드 무작위 항목이 "붙은 것"이 됨)
        h0 = await self.br.page.evaluate("() => document.documentElement.scrollHeight")
        n = 0
        for _ in range(self.cfg.scroll):
            await self.br.page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            await self.br.settle(self.cfg.quiet_ms, self.cfg.max_wait_ms)
            h1 = await self.br.page.evaluate("() => document.documentElement.scrollHeight")
            if h1 <= h0:
                break
            h0, n = h1, n + 1
        if n == 0:
            return
        await self.br.page.evaluate("() => window.scrollTo(0, 0)")     # 위로 돌아가서 관측 (가려짐 판정을 처음 화면과 같게)
        await self.br.settle(self.cfg.quiet_ms, min(self.cfg.max_wait_ms, 3000))
        s3 = await self.snapshot()
        if self.key_of(s3) != node.key:
            self.warn(f"W_SCROLL_CHANGED_STATE {node.key[0]}: scrolling changed the state key; ignored")
            self.at = None
            return
        before = {ekey(e) for e in s_pre.elements if e["vis"]["ax_included"]}
        node.appended = {ekey(e) for e in s3.elements if e["vis"]["ax_included"] and ekey(e) not in before}
        if node.appended:
            node.scroll_snap = s3
            self.c["scroll_states"] += 1
            self.c["scroll_appended"] += len(node.appended)
            self.log(f"  ~ infinite scroll {node.key[0]}: {n} scrolls, +{len(node.appended)} elements")

    @staticmethod
    def hover_label(el: dict) -> str:
        return f"{M.HOVER_PREFIX}{el.get('role') or 'clickable'}:{M.norm_ws(el.get('name'))}"

    async def hover_snapshot(self, label: str | None, revealed: tuple = ()) -> Snap:
        """호버 뒤 관측. label이 있으면(관측기 ui가 안 바뀌는 메뉴, aria-expanded 없음) ui.expanded에 'hover:…'를 더한다.
        revealed(처음 호버 때 새로 보인 요소 ekey)가 주어지면 그중 하나라도 지금 보일 때만 더한다(메뉴가 안 열렸으면 불일치)."""
        s = await self.snapshot()
        vis = {ekey(e) for e in s.elements if e["vis"].get("visible") and e["vis"]["ax_included"]}
        if revealed and not vis & set(revealed):
            return s
        if label and label not in s.obs["ui"]["expanded"]:
            s.obs["ui"]["expanded"] = list(s.obs["ui"]["expanded"]) + [label]
        return s

    async def reach(self, node: Node, guard: int = 0) -> bool:
        if self.at == node.key:
            return True
        if guard > 8:
            return False
        if node.url_reachable:
            await self.goto(node.url)
            s = await self.snapshot()
            if self.key_of(s, node.step) == self.curkey(node):
                self.at = node.key
                return True
            self.warn(f"W_REACH_MISMATCH goto {path_query(node.url)} gave {self.key_of(s, node.step)}, expected {self.curkey(node)}")
            return False
        if not node.via or not await self.reach(self.nodes[node.via[0]], guard + 1):
            return False
        if len(node.via) > 3 and node.via[3] == "step" and not await SF.apply_fill(self.br, node.via[4]):
            self.warn(f"W_REPLAY_MISS {node.key}: form field for the step replay not resolved")
            return False
        h, r = await self.br.handle(node.via[1], node.via[2])
        if h is None or self.refuse(r.get("el")):
            self.warn(f"W_REPLAY_MISS {node.key}: locator not resolved or resolved to a refused element")
            return False
        hover = len(node.via) > 3 and node.via[3] == "hover"
        await self.pause()
        try:
            await (h.hover(timeout=5000) if hover else h.click(timeout=5000))
        except Exception as e:  # noqa: BLE001
            self.warn(f"W_REPLAY_CLICK {node.key}: {type(e).__name__}")
            return False
        await self.br.settle(self.cfg.quiet_ms, self.cfg.max_wait_ms)
        s = await (self.hover_snapshot(node.via[4], node.via[5] if len(node.via) > 5 else ()) if hover else self.snapshot())
        self.at = None
        if self.key_of(s, node.step) != self.curkey(node):
            self.warn(f"W_REPLAY_MISMATCH replay gave {self.key_of(s)}, expected {self.curkey(node)}")
            return False
        self.at = node.key
        return True

    def refuse(self, el: dict | None) -> tuple[str, str] | None:
        """누르기 직전 검사(실제로 해석된 요소 기준): (사유, 근거) 또는 None. 위험 패턴 / 다른 출처 / robots."""
        if not el:
            return None
        hit = self.rules.match(el.get("name"), el.get("href"))
        if hit:
            return "not_executed_risky", hit
        skip = self.rules.skipped(el.get("name"))
        if skip:
            return "not_executed_budget", skip
        h = el.get("href") or ""
        if h.startswith(("http://", "https://")) and origin_of(h) != self.origin:
            return "off_site", f"resolved element links off-site ({origin_of(h)})"
        if h and not self.robots.allowed(h):
            return "robots", "robots.txt disallow"
        return None

    # ───────── 실행 ─────────
    async def run(self, start_url: str) -> None:
        status = await self.goto(start_url)
        if origin_of(self.br.page.url) != self.origin:      # http→https, apex→www 같은 시작 리다이렉트
            self.warn(f"W_START_REDIRECT {self.origin} -> {origin_of(self.br.page.url)}; using the final origin")
            self.origin = self.tm.origin = origin_of(self.br.page.url)
            if self.cfg.safe_forms:     # 리다이렉트로 다른 호스트에 갔으면 safe-forms는 거기서 못 씀(리뷰)
                SF.local_only(self.br.page.url)
        self.br.origin = self.origin                        # 이제부터 다른 출처 문서 이동은 브라우저에서 막음
        snap = await self.snapshot()
        if status and status >= 400:
            raise RuntimeError(f"start URL returned HTTP {status}")
        if not snap.integrity_ok:
            raise RuntimeError("observer integrity check failed on start page")
        k = await self.arrive(snap, None, None, entry=True)
        if k is None:
            raise RuntimeError("start page not registered")
        q = deque([k])
        while q:
            node = self.nodes[q.popleft()]
            before = set(self.nodes)
            await self.expand(node, node.depth < self.cfg.depth)
            q.extend(k for k in self.nodes if k not in before)
            self.log(f"[bfs] done {node.key[0]} [{node.key[1]}] states={len(self.nodes)} edges={len(self.edges)} "
                     f"clicks={self.c['clicks']} loads={self.br.page_loads}")

    def candidates(self, node: Node) -> list[Cand]:
        snap, st = node.cands_snap, node.stab
        els = [e for e in snap.elements if F.usable(e, self.cfg.frames) and e.get("role") in CLICK_ROLES
               and not snap.extra(e)["submit"]]
        if self.cfg.hide_banners:       # 쿠키/동의 배너 안 버튼/링크는 절대 안 누름(동의는 사용자 결정)
            n0 = len(els)
            els = [e for e in els if not snap.extra(e).get("consent")]
            self.c["consent_elements_skipped"] += n0 - len(els)
        concrete, slots, scrolled = [], {}, []
        for e in els:     # 템플릿 계산에 쓰는 URL 집합에는 안정(구체) 요소의 href만 (피드 무작위 링크가 템플릿을 흔들지 않게)
            if e.get("href") and st.decision.get(ekey(e), "concrete") == "concrete":
                self.tm.add(e["href"])
        # 다른 출처 링크는 묶지 않는다(묶음/슬롯은 눌러 보므로). 구체 요소면 off_site 행동으로, 불안정하면 버림
        offsite = {id(e) for e in els if self.href_info(e, snap.url)[0] == "off"}
        # volatile 슬롯 멤버와 href 템플릿이 같은 "우연히 안정" 요소(N회 로드에 매번 나온 피드 항목)도 슬롯으로 접는다
        slot_tmpls = {(st.slot_region(e.get("region")), e.get("role"), self.href_info(e, snap.url)[1]) for e in els
                      if st.decision.get(ekey(e)) == "collapse" and e.get("href")}
        for e in els:
            if ekey(e) in node.appended:        # 스크롤로 붙은 요소: 구체 행동 안 만듦, 묶음에만 (아래)
                if id(e) not in offsite:
                    scrolled.append(e)
                continue
            d = st.decision.get(ekey(e), "concrete")
            sr = st.slot_region(e.get("region"))
            if d == "concrete" and sr in st.volatile and e.get("href") and \
                    (sr, e.get("role"), self.href_info(e, snap.url)[1]) in slot_tmpls:
                d = "collapse"
                self.c["feed_like_collapsed"] += 1
            if d == "concrete":
                concrete.append(e)
            elif d == "collapse":
                if sr and id(e) not in offsite:
                    slots.setdefault(sr, []).append(e)
            else:
                self.c["dropped_unstable"] += 1
        out: list[Cand] = []
        taken: set[str] = set()

        def name_for(base: str) -> str:
            base = base.strip("_") or "item"
            n, i = base, 2
            while n in taken:
                n, i = f"{base}_{i}", i + 1
            taken.add(n)
            return n
        for reg, members in slots.items():
            nm = name_for(_slug(reg.split(">")[-1].split(":", 1)[-1]) + "_item")
            out.append(Cand("slot", members, f"slot|{reg}|{members[0].get('role')}|{nm}", nm, st.slot_seen.get(reg)))
        # 같은 구조 형제 3개 이상 묶기
        by_name, by_href = {}, {}
        pool = concrete + scrolled      # 붙은 요소는 처음 요소와 같은 묶음이 될 수 있음 (무한 스크롤 목록)
        for e in pool:
            if id(e) not in offsite:
                by_name.setdefault((e["ctx"], e.get("role"), e["name_masked"]), []).append(e)
        grouped = set()
        for (ctx, role, nm), members in by_name.items():
            if len(members) >= 3:
                kind, tmpl = self.href_info(members[0], snap.url)
                stem = [x for x in tmpl.split("?")[0].split("/") if x and x != "*"] if kind == "same" else []
                slot = name_for((_slug(nm) or (_slug(stem[-1]) if stem else "")) + "_item")
                out.append(Cand("group", members, f"group|{ctx}|{role}|{nm}", slot,
                                max(st.seen.get(ekey(m), st.loads) for m in members)))
                grouped |= {id(m) for m in members}
        for e in pool:
            kind, tmpl = self.href_info(e, snap.url)
            if id(e) not in grouped and kind == "same" and "*" in tmpl:
                by_href.setdefault((e["ctx"], e.get("role"), tmpl), []).append(e)
        for (ctx, role, tmpl), members in by_href.items():
            if len(members) >= 3:
                stem = [s for s in tmpl.split("?")[0].split("/") if s and s != "*"]
                slot = name_for((_slug(stem[-1]) if stem else "page") + "_item")
                out.append(Cand("group", members, f"group|{ctx}|{role}|href:{tmpl}", slot,
                                max(st.seen.get(ekey(m), st.loads) for m in members)))
                grouped |= {id(m) for m in members}
        # 묶음이 안 된 붙은 요소: 같은 영역+role 2개 이상이면 슬롯 하나, 아니면 버림 (새로 로드하면 없는 요소라 못 누름)
        rest: dict = {}
        for e in scrolled:
            if id(e) not in grouped:
                rest.setdefault((e.get("region") or "page", e.get("role")), []).append(e)
        for (reg, role), members in rest.items():
            if len(members) >= 2:
                nm = name_for(_slug(reg.split(">")[-1].split(":", 1)[-1]) + "_scroll_item")
                out.append(Cand("slot", members, f"scroll|{reg}|{role}|{nm}", nm, 1))
            else:
                self.c["scroll_dropped"] += len(members)
        for e in concrete:
            if id(e) not in grouped:
                kind, tmpl = self.href_info(e, snap.url)
                out.append(Cand("el", [e], f"el|{ekey(e)}|{flags(e)}|{kind}:{tmpl}"))
        for c in out:
            self.ident_seen[c.ident] += 1
        if self.cfg.prioritize:
            known = {self.curkey(n)[0] for n in self.nodes.values()}
            out.sort(key=lambda c: self.prio(node, c, known))
        else:
            out.sort(key=lambda c: c.els[0]["i"])
        return out

    @staticmethod
    def cls_of(el: dict) -> tuple:
        """우선순위 통계 묶음: (영역 키 첫 칸, role)."""
        return ((el.get("region") or "page").split(">")[0].split(":")[0].split("#")[0], el.get("role"))

    REGION_W = {"main": 1.0, "page": 0.5, "navigation": 0.5, "banner": 0.25, "complementary": 0.0, "contentinfo": -1.0}

    def prio(self, node: Node, c: Cand, known: set) -> tuple:
        """후보 정렬 키(작을수록 먼저). 비용 0인 것(결과를 이미 앎, 다른 출처)은 맨 앞, 나머지는 점수 큰 순, 동점은 DOM 순서.
        점수 = 새 URL 템플릿 링크 2 / 링크 아닌 버튼·탭 1 / 이미 아는 템플릿 0 / 같은 페이지 앵커 -1
             + 영역 가중(main 1 … footer -1) + 같은 (영역, role) 묶음이 새 상태를 낸 비율 (S+1)/(N+2) (Dincturk류 확률 모델)
             - 1.5 (여러 상태에서 본 아직 안 누른 정체성 = 전역 메뉴류는 뒤로)."""
        el = c.els[0]
        kind, tmpl = self.href_info(el, node.cands_snap.url)
        if c.ident in self.outcomes or (kind == "off" and c.kind == "el"):
            return (0, 0.0, el["i"])
        score = {"same": 2.0 if tmpl not in known else 0.0, "": 1.0, "anchor": -1.0}.get(kind, 0.0)
        cls = self.cls_of(el)
        score += self.REGION_W.get(cls[0], 0.5)
        n_, s_ = self.cls_stats.get(cls, (0, 0))
        score += (s_ + 1) / (n_ + 2)
        if self.ident_seen[c.ident] >= 2:
            score -= 1.5
        return (1, -round(score, 6), el["i"])

    def word_probe(self, tgt: "Node", tmpl: str, href: str) -> bool:
        """verify 모드: 이 링크로 낱말 칸 * 템플릿의 두 번째 인스턴스를 열어 볼까. 템플릿당 한 번(실패해도 다시 안 함),
        대표와 다른 URL일 때만. 안 여는 경우(리뷰 반영): 컬렉션 템플릿(서명을 안 봐서 확인이 항상 '같음'),
        대표가 이미 서로 다른 URL 둘 이상을 봤음(합침이 이미 관측됨)."""
        return (self.cfg.word_templates == "verify" and tmpl not in self.word_probed and word_wildcard_at(href, tmpl)
                and path_query(href) not in tgt.sample_urls and len(set(tgt.sample_urls)) < 2 and not self.is_coll(tmpl))

    @staticmethod
    def href_inferred_risk(tgt: "Node", pre: str | None) -> "M.Risk":
        return M.Risk(irreversible="no", reason="같은 URL 템플릿 상태로 가는 GET 링크 (열어 보지 않고 추론)",
                      evidence=[R.ev("observed", f"href template {tgt.key[0]} matches a visited state"),
                                R.ev("label_regex", pre or R.NO_MATCH)])

    def nav_state_for(self, tmpl: str) -> "Node | None":
        """URL로 도착한(제자리 아님) 상태 중 이 템플릿인 것이 딱 하나면 그 상태 (variant가 여럿이면 None = 열어 봐야 앎)."""
        hits = [n for n in self.nodes.values() if n.via is None and self.curkey(n)[0] == tmpl]
        if self.cfg.word_templates == "guard" and len({self.curkey(n) for n in hits}) == 1:
            return hits[0]          # guard: 승인으로 합쳐진 인스턴스들(같은 키) = 상태 하나
        return hits[0] if len(hits) == 1 else None

    @staticmethod
    def plain_link(node: Node, el: dict, hkind: str) -> bool:
        """그냥 GET 링크(href 먼저/href 추론 대상): 같은 출처 http(s) href, role=link, iframe 밖, onclick/target 표시 없음.
        href='#'·javascript:(hkind가 same이 아님), role=button 같은 JS 동작 요소는 클릭으로만."""
        return (hkind == "same" and el.get("role") == "link" and not el.get("frame_path")
                and not node.cands_snap.extra(el).get("js"))

    def cand_locator(self, c: Cand) -> "M.Locator":
        if c.kind == "el":
            return locator_of(c.els[0])
        loc = slot_locator(c.els[0])
        loc.css = _group_css([e.get("css") or "" for e in c.els])
        sps = [e.get("shadow_path") or [] for e in c.els]
        if any(sps) and len({len(x) for x in sps}) == 1:      # 단계마다 묶음 css (호스트 nth만 지움)
            loc.shadow_path = [_group_css(list(col)) or col[0] for col in zip(*sps)]
        return loc

    async def expand(self, node: Node, click_ok: bool) -> None:
        """후보 하나가 Playwright 예외를 내도 빌드 전체를 멈추지 않는다(그 후보의 행동만 빠지고 경고).
        상태당 시간 예산(page_budget_s)을 넘으면 남은 후보는 실행하지 않는다(not_executed_budget, cap page_budget)."""
        t0 = time.monotonic()
        over = lambda: time.monotonic() - t0 > self.cfg.page_budget_s  # noqa: E731
        if node.gate in ("auth", "pay"):
            # v0.2 경계: 로그인/결제 화면은 더 안 펼친다(입력칸/버튼/링크 행동 없음, 자격 증명은 절대 안 다룸)
            self.c["boundary_states_not_expanded"] += 1
            for e in node.snap.elements:     # 안 펼쳐도 링크 주소는 본 사실 → URL 템플릿 계산에는 넣음(/account/login·register → /account/*)
                if e.get("href") and node.stab.decision.get(ekey(e), "concrete") == "concrete":
                    self.tm.add(e["href"])
            self.log(f"  | boundary {node.key[0]} gate={node.gate} ({node.gate_why[:60]}): not expanded")
            return
        if click_ok and self.cfg.hover:     # 호버는 상태 예산의 1/3까지만 (호버 상태 열기가 클릭을 굶기지 않게, konkuk 실측)
            try:
                d0 = self.br.doc_requests
                await self.do_hovers(node, lambda: time.monotonic() - t0 > self.cfg.page_budget_s / 3)
                self.inplace_docs += self.br.doc_requests - d0
            except Exception as e:  # noqa: BLE001
                self.c["candidate_errors"] += 1
                self.at = None
                self.warn(f"W_HOVER_ERROR {node.key[0]}: {type(e).__name__}: {str(e)[:100]}")
        chain_ok = self.cfg.safe_forms and node.chain < self.cfg.form_steps
        for c in self.candidates(node):
            if self.cfg.safe_forms and self.step_button(node, c.els[0]) and c.kind == "el":
                continue            # 폼 단계 버튼은 do_steps가 칸을 채워서 누름
            ok = click_ok
            # safe-forms: 깊이 끝이어도 본문 버튼(확인 창/단계 입구)은 사슬 상한까지 눌러 본다(제자리 사슬, 깊이 안 씀)
            probe = not ok and chain_ok and self.probe_ok(c)
            ok = ok or probe
            if ok and over():
                self.cap_hits.add("page_budget")
                self.c["page_budget_skipped"] += 1
                ok = probe = False
            try:
                n0, d0 = len(self.nodes), self.br.doc_requests
                ran = await self.handle(node, c, ok)
                if self.cfg.safe_forms:
                    self.mark_children(node, n0, chain=probe)
                    self.c["safe_form_probes"] += bool(probe and ran)
                if ran:     # 실제로 실행한 후보만: 영역+role별 새 상태 확률(우선순위), 제자리 탐색 문서 로드 몫
                    st = self.cls_stats.setdefault(self.cls_of(c.els[0]), [0, 0])
                    st[0] += 1
                    st[1] += len(self.nodes) > n0
                    if ran == "inplace":
                        self.inplace_docs += self.br.doc_requests - d0
            except Exception as e:  # noqa: BLE001
                self.c["candidate_errors"] += 1
                self.at = None
                self.warn(f"W_CANDIDATE_ERROR {node.key[0]} {c.ident[:60]}: {type(e).__name__}: {str(e)[:100]}")
        field_edges: dict = {}
        try:
            field_edges = await self.do_forms(node, click_ok)
        except Exception as e:  # noqa: BLE001
            self.c["candidate_errors"] += 1
            self.at = None
            self.warn(f"W_FORM_ERROR {node.key[0]}: {type(e).__name__}: {str(e)[:100]}")
        if self.cfg.safe_forms:
            try:
                await self.do_steps(node, field_edges)
            except Exception as e:  # noqa: BLE001
                self.c["candidate_errors"] += 1
                self.at = None
                self.warn(f"W_FORM_ERROR {node.key[0]} (safe-forms step): {type(e).__name__}: {str(e)[:100]}")

    # ───────── safe-forms (opt-in, 로컬 사이트만, safeforms.py) ─────────
    def step_button(self, node: Node, el: dict, snap: Snap | None = None) -> bool:
        """폼 안 '다음/Continue' 버튼(링크·제출형 아님, 위험 이름 아님). 클라이언트 쪽 단계 전환용."""
        x = (snap or node.cands_snap).extra(el)
        return (el.get("role") == "button" and not el.get("href") and not el.get("frame_path") and SF.is_step(el.get("name"))
                and x["form"] >= 0 and not x["submit"] and not x.get("consent") and not self.rules.match(el.get("name")))     # 제출형(GET 폼 '다음')은 do_forms가

    def probe_ok(self, c: Cand) -> bool:
        """깊이 끝에서도 눌러 볼 후보: 본문(chrome 영역 밖) 버튼 하나, href·iframe·펼침(메뉴/아코디언) 아님."""
        el = c.els[0]
        st = el.get("states") or {}
        return (c.kind == "el" and el.get("role") == "button" and not el.get("href") and not el.get("frame_path")
                and "expanded" not in st and st.get("haspopup") in (None, "dialog")
                and self.cls_of(el)[0] not in M.CHROME_REGIONS)

    def commit_button(self, node: Node, el: dict) -> bool:
        """더미 값을 넣은 폼 다음 화면에서 그 폼(또는 그 화면 폼) 안 버튼 중 단계/이전 버튼이 아닌 것 = 마지막 커밋 버튼."""
        return (node.filled and el.get("role") == "button" and not el.get("href") and self.cls_of(el)[0] not in M.CHROME_REGIONS
                and node.cands_snap.extra(el)["form"] >= 0 and not SF.is_step(el.get("name")) and not SF.is_back(el.get("name")))

    def mark_children(self, node: Node, n0: int, chain: bool = False, filled: bool = False, dst: Key | None = None) -> None:
        """이번 행동으로 새로 생긴 상태에 사슬 길이/채움 표시를 물려준다(제자리 결과만 filled를 이어받음).
        filled 단계 결과가 이미 있던 상태(dst)면 그 상태도 filled로(마지막 버튼을 안 누르게, 리뷰)."""
        for n in list(self.nodes.values())[n0:]:
            n.chain = node.chain + (1 if chain or filled else 0)
            n.filled = filled or (node.filled and n.via is not None)
        if filled and dst is not None and dst != node.key and (n := self.find(dst)) is not None:
            n.filled = True

    def result_risk(self, res: "ClickResult", ok_reason: str, ok_detail: str) -> "M.Risk":
        """safe-forms 단계 클릭 결과의 위험(handle()과 같은 순서: 거절, non-GET, 확인 창, 관문, 실패, 그 밖은 안전)."""
        if res.refused:
            return R.risky(res.refused) if res.reason == "not_executed_risky" else R.unknown(res.refused, R.ev("observed", res.refused))
        if res.nonget:
            return R.from_network(res.nonget, R.NO_MATCH)
        if res.dialogs:
            return M.Risk(irreversible="yes", reason="누르면 확인 창이 뜸 (빌더가 취소함)",
                          evidence=[R.ev("confirm_dialog", f"{d[0]}: {d[1]}") for d in res.dialogs[:2]] + [R.ev("label_regex", R.NO_MATCH)])
        if res.gate:
            return self.boundary_risk(res.gate, res.gate_why)
        if res.dst is None:
            return R.unknown(f"폼 단계 실패 ({res.reason}) {res.note}".strip(), R.ev("label_regex", R.NO_MATCH))
        return M.Risk(irreversible="no", reason=ok_reason,
                      evidence=[R.ev("observed", ok_detail), R.ev("network", "GET only"), R.ev("label_regex", R.NO_MATCH)])

    async def do_steps(self, node: Node, field_edges: dict) -> None:
        """폼 단계 버튼: 같은 폼의 보이는 칸에 고정 더미 값을 넣고 누른다. 결과(다음 단계)는 내용 서명으로 가른 제자리 상태.
        같은 상태에서 한 번씩(다른 단계의 같은 이름 버튼과 결과를 나누지 않음). 사슬 상한/예산이면 실행 안 함."""
        snap = node.snap        # do_forms(field_edges)와 같은 관측 = 같은 폼 번호
        keep = lambda e: node.stab.decision.get(ekey(e), "concrete") == "concrete"  # noqa: E731
        for el in [e for e in snap.elements if F.usable(e) and keep(e) and self.step_button(node, e, snap)]:
            loc, stab, fidx = locator_of(el), self.stab_of(node, el), snap.extra(el)["form"]
            add = lambda dst, reason, risk, n, note=None: self.add_edge(  # noqa: E731
                node, "click", loc, None, dst, reason, risk, n, el, stab, requires=field_edges.get(fidx, []), note=note)
            cap = self.out_of_budget()
            if node.chain >= self.cfg.form_steps or cap:
                if cap:
                    self.cap_hits.add(cap)
                add(None, "not_executed_budget", R.unknown("폼 단계 버튼, 실행 안 함 (safe-forms 사슬 상한/예산)",
                                                            R.ev("label_regex", R.NO_MATCH)), 0)
                continue
            self.at = None          # 새로 도달(앞 행동이 남긴 칸 값 없이) → 기록한 채움 목록이 재생과 같음
            if not await self.reach(node):
                add(None, "error", R.unknown("폼 단계 버튼, 상태 복귀 실패", R.ev("label_regex", R.NO_MATCH)), 0)
                continue
            fields = [(loc_json(locator_of(f)), f) for f in snap.elements
                      if F.usable(f) and keep(f) and f.get("role") in F.FIELD_ROLES and snap.extra(f)["form"] == fidx]
            plan = await SF.fill_plan(self.br, fields)
            if plan is None:        # 비밀번호 칸이 있는 폼은 안 채움(자격 증명은 절대 안 다룸)
                self.c["safe_form_password_skipped"] += 1
                add(None, "not_executed_budget", R.unknown("비밀번호 칸이 있는 폼 (safe-forms도 안 채움)",
                                                            R.ev("observed", "password field in form")), 0)
                continue
            n0 = len(self.nodes)
            res = await self.click(node, loc_json(loc), 0, False, prefill=plan, step=True)
            self.mark_children(node, n0, filled=True, dst=res.dst)
            self.c["safe_form_steps"] += 1
            self.c["safe_form_fields_filled"] += len(plan)
            if res.nonget or res.dialogs:
                self.risky_names.setdefault(f"button|{el['name_masked']}", "not_executed_risky")
            rk = self.result_risk(res, "폼 단계 버튼 (safe-forms: 칸에 고정 더미 값을 넣고 눌러 봄, non-GET 없음)",
                                  f"safe-forms step: {len(plan)} field(s) filled with fixed dummy values")
            add(res.dst, res.reason, rk, 1, note=("safe-forms: form step" + (f"; {res.note}" if res.note else ""))[:300])

    async def handle(self, node: Node, c: Cand, click_ok: bool) -> str | None:
        """후보 하나를 기록한다. 실제로 실행했으면(문서 로드/클릭을 씀) 'inplace'(제자리 탐색 몫) 또는 'nav', 아니면 None."""
        el = c.els[0]
        loc = self.cand_locator(c)
        slot = (M.ParamSlot(name=c.slot_name, source="collection_item", value_kind="item", required=True)
                if c.kind != "el" else None)
        stab = (self.stab_of(node, el) if c.kind == "el"
                else M.Stability(loads=node.stab.loads, seen=min(node.stab.loads, c.seen or node.stab.loads)))
        grp = (el["ctx"], el.get("role")) if c.kind != "el" else None
        add = lambda dst, reason, risk, n, **kw: self.add_edge(node, "click", loc, slot, dst, reason, risk, n, el, stab,  # noqa: E731
                                                               group=grp, **kw)
        hit = next((h for h in (self.rules.match(e.get("name"), e.get("href")) for e in c.els) if h), None)
        role_name = f"{el.get('role')}|{el['name_masked']}"
        hkind, _ = self.href_info(el, node.snap.url)
        pre = None
        if (hit and self.cfg.safe_forms and click_ok and c.kind == "el" and role_name not in self.risky_names
                and self.plain_link(node, el, hkind) and SF.precommit_link_ok(el.get("name"), el.get("href"))):
            # safe-forms: 위험 이름이지만 그냥 GET 링크(확인 화면 입구, 예: '탈퇴' 링크 → 탈퇴 확인 화면)는 주소로 열어 본다.
            # 커밋은 그 화면의 버튼이 하고, 그 버튼은 이름 규칙/네트워크 차단을 그대로 받는다
            pre, hit = hit, None
            self.c["safe_form_precommit_links"] += 1
        if hit or role_name in self.risky_names:
            self.c["skipped_risky"] += 1
            r = R.risky(hit) if hit else R.M.Risk(irreversible="yes", reason="같은 role+이름 요소가 non-GET 요청을 보냈음",
                                                    evidence=[R.ev("network", f"same role+name as an element that fired non-GET ({role_name})")])
            add(None, "not_executed_risky" if hit else self.risky_names[role_name], r, 0,
                note=None if hit else "not clicked: same role+name fired non-GET elsewhere")
            return
        if self.cfg.safe_forms and c.kind == "el" and self.commit_button(node, el):
            # safe-forms: 더미 값을 넣은 여러 단계 폼의 마지막 버튼 → 절대 안 누르고 되돌릴 수 없음으로 기록
            self.c["safe_form_commits"] += 1
            add(None, "not_executed_risky",
                M.Risk(irreversible="yes", reason="여러 단계 폼의 마지막 버튼 (safe-forms: 누르지 않음)",
                       evidence=[R.ev("observed", "safe-forms: button in a dummy-filled multi-step form that is not a step/back "
                                                  "control; never pressed"), R.ev("label_regex", R.NO_MATCH)]), 0,
                note="safe-forms: final button of a multi-step form, not pressed")
            return None
        skip = next((h for h in (self.rules.skipped(e.get("name")) for e in c.els) if h), None)
        if skip:                    # --skip-regex: 예의상 안 누름(쿠키 동의 등). 위험 판정은 아님
            self.c["skipped_policy"] += 1
            add(None, "not_executed_budget", R.skipped(skip), 0, note="not clicked: --skip-regex")
            return
        if hkind == "off" and c.kind == "el":
            g, why = GT.classify_target(el["href"]) if self.cfg.gates else (None, "")
            if g:       # v0.2 경계: 다른 출처 로그인/SSO(auth_boundary) 또는 결제(off_site + gate pay). 따라가지 않음
                self.c[f"boundary_links_{g}"] += 1
                add(None, "auth_boundary" if g == "auth" else "off_site", self.boundary_risk(g, why), 0,
                    note=f"{'auth boundary' if g == 'auth' else 'payment host'}: {why}"[:300])
                return None
            add(None, "off_site", M.Risk(irreversible="no", reason="다른 사이트 링크 (따라가지 않음)",
                                         evidence=[R.ev("label_regex", R.NO_MATCH), R.ev("observed", f"off-site href {origin_of(el['href'])}")]), 0)
            self.c["off_site_links"] += 1
            return None
        if c.ident in self.outcomes:
            oc = self.outcomes[c.ident]
            self.c["inferred"] += 1
            if oc.kind == "nav" and hkind == "same":
                add(oc.dst, None, oc.risk, 0, note="inferred: same element (href) clicked in another state")
            elif oc.kind == "nav":      # href 없는 이동 버튼(JS "다음" 등): 상태마다 갈 곳이 다를 수 있어 복사 안 함
                self.c["nav_nohref_not_repeated"] += 1
                add(None, "not_executed_budget", oc.risk, 0, note="navigating button without href: not repeated per state")
            elif oc.kind in ("noop", "frame"):
                add(node.key, None, oc.risk, 0, note="inferred: no observable change in another state (self-loop)")
            elif oc.kind == "inplace":
                self.c["inplace_not_repeated"] += 1
                add(None, "inferred_inplace", oc.risk, 0, note="in-place result (menu/modal/tab) not copied")
            else:
                add(None, oc.reason, oc.risk, 0, note="inferred: same failure as in another state")
            return None
        unk = R.unknown("실행 안 함 (예산/깊이)", R.ev("label_regex", R.NO_MATCH))
        if hkind == "same" and not self.robots.allowed(el["href"]):
            self.c["robots_skipped"] += 1
            add(None, "robots", R.unknown("robots.txt가 막음", R.ev("observed", "robots.txt disallow")), 0)
            return None
        plain = c.kind == "el" and self.plain_link(node, el, hkind)
        direct = plain and (self.cfg.href_first or pre is not None)
        cap = self.out_of_budget()
        blocked = not click_ok or cap is not None
        tmpl = self.tm.template(el["href"], add=False) if plain else ""
        probe = None                # verify: 열어 본 두 번째 인스턴스의 대표 상태 키
        # 예산으로 못 누른 링크는 '*' 없는 템플릿(그 페이지 하나)일 때만 채운다: 컬렉션 템플릿(/apply/*)으로 채우면 서버가
        # 행동 목표를 도착 상태로 합쳐서 신청 종류 B 링크가 신청 종류 A와 한 후보가 됨(fresh 평가 실측)
        if (direct and not blocked) or (plain and blocked and self.cfg.infer_href and "*" not in tmpl):
            tgt = self.nav_state_for(tmpl)
            if tgt is not None and direct and not blocked and pre is None and self.word_probe(tgt, tmpl, el["href"]):
                self.word_probed.add(tmpl)      # 아래 href 먼저 열기로 감 → 도착 키가 대표와 같은지 본다
                probe = tgt
                tgt = None
            if tgt is not None:
                # v0.2: 같은 URL 템플릿이 이미 상태 하나 → 열지 않고 dst를 그 상태로
                #   (href 먼저: 템플릿당 한 번만 연다 / 깊이·예산으로 못 누른 GET 링크도 같은 규칙으로 채움)
                if cap:
                    self.cap_hits.add(cap)
                why = "not executed: depth/budget" if blocked else "same URL template already visited"
                self.c["href_inferred_budget" if blocked else "href_inferred"] += 1
                add(tgt.key, None, self.href_inferred_risk(tgt, pre), 0, note=f"inferred from href template ({why})")
                return None
        if not click_ok:
            self.c["frontier_unexecuted"] += 1
            add(None, "not_executed_budget", unk, 0)
            return None
        if (direct and self.cfg.word_templates == "guard" and self.nav_state_for(tmpl) is None
                and self.guard_capped(el["href"])):
            self.c["word_guard_cap_skipped"] += 1
            add(None, "not_executed_budget", unk, 0,
                note=f"word-template guard: {self.cfg.word_guard_k} instances of a split template already opened")
            return None
        if cap:
            self.cap_hits.add(cap)
            add(None, "not_executed_budget", unk, 0)
            return None
        if direct:
            res = await self.visit_href(node, el)
            if probe is not None:
                self.c["word_template_probes"] += 1
                if res is None:
                    # 리뷰 M1: 두 번째 인스턴스 열기 실패(goto 예외, HTTP ≥ 400) → 클릭으로 넘어가지 않고 merge처럼 대표로 추론
                    self.c["word_template_probe_failed"] += 1
                    self.c["href_inferred"] += 1
                    add(probe.key, None, self.href_inferred_risk(probe, pre), 0,
                        note="inferred from href template (same URL template already visited); word-template probe failed")
                    return "nav"
                if res.dst == probe.key:
                    self.c["word_template_confirmed"] += 1      # 상태 키(폼 칸 서명 포함)가 같음
                elif (res.dst is not None and res.kind == "nav" and not res.gate and (n := self.find(res.dst)) is not None
                      and self.curkey(n)[0] == tmpl):
                    self.c["word_template_split"] += 1          # 같은 템플릿, 다른 상태 키 = variant로 갈라짐
                else:
                    self.c["word_template_other"] += 1          # 리다이렉트/관문/다른 템플릿/실패 결과
            if res is not None:
                rk = (self.boundary_risk(res.gate, res.gate_why) if res.gate else
                      R.unknown(f"주소로 열기 실패 ({res.reason}) {res.note}".strip(), R.ev("label_regex", pre or R.NO_MATCH)) if res.kind == "null" else
                      M.Risk(irreversible="no", reason="위험 이름 GET 링크를 주소로 열어 봄 (safe-forms: 확인 화면 입구, 커밋 버튼은 그 화면 안)",
                             evidence=[R.ev("observed", "safe-forms pre-commit page: GET document load, no click"),
                                       R.ev("label_regex", pre)]) if pre else
                      M.Risk(irreversible="no", reason="링크 주소를 열어 봄 (GET 문서, 클릭 안 함)",
                             evidence=[R.ev("observed", "href-first: GET document load"), R.ev("label_regex", R.NO_MATCH)]))
                add(res.dst, res.reason, rk, 1, note=("href-first: destination observed by opening the link address"
                                                      + ("; word-template probe (second instance)" if probe is not None else "")
                                                      + (f"; {res.note}" if res.note else ""))[:300])
                self.outcomes[c.ident] = Outcome(res.kind, res.dst, res.reason, rk)
                return "nav"
        if node.via is not None and self.inplace_over():
            # v0.2 예산 분리: 제자리 상태(메뉴/대화상자) 안을 펼치는 데 쓸 문서 로드 몫을 다 씀
            self.cap_hits.add("inplace_page_loads")
            self.c["inplace_budget_skipped"] += 1
            add(None, "not_executed_budget", unk, 0, note="in-place exploration page-load share used up")
            return None
        results = []
        for k in range(1 if c.kind == "el" else min(2, len(c.els))):
            if k and self.out_of_budget():      # 묶음 두 번째 표본도 문서 상한 안에서만 (v0.1은 검사 한 번에 두 번 눌러 상한을 넘김)
                break
            if not await self.reach(node):
                self.warn(f"W_CANNOT_RESTORE {node.key}; skipping {c.ident[:80]}")
                break
            results.append(await self.click(node, loc_json(loc), k, hkind != "anchor" and hkind != "", coll=c.kind != "el"))
            last = results[-1]
            if last.nonget or last.dialogs or last.refused:
                # 같은 role+이름 오염은 실제 위험 신호(non-GET, 확인 창, 위험 패턴 거절)일 때만. off_site/robots 거절은 아님
                if last.nonget or last.dialogs or last.reason == "not_executed_risky":
                    self.risky_names.setdefault(role_name, "post_navigation" if last.reason == "post_navigation"
                                                else "not_executed_risky")
                break
        if not results:
            add(None, "error", unk, 0)
            return "inplace" if node.via is not None else "nav"
        first = results[0]
        if first.refused:
            self.c["refused_at_click"] += 1
            rk = R.risky(first.refused) if first.reason == "not_executed_risky" else R.unknown(first.refused, R.ev("observed", first.refused))
        elif first.nonget:
            rk = R.from_network(first.nonget, R.NO_MATCH)
        elif first.dialogs:
            rk = M.Risk(irreversible="yes", reason="누르면 확인 창이 뜸 (빌더가 취소함)",
                        evidence=[R.ev("confirm_dialog", f"{d[0]}: {d[1]}") for d in first.dialogs[:2]] + [R.ev("label_regex", R.NO_MATCH)])
        elif first.gate:
            rk = self.boundary_risk(first.gate, first.gate_why)
        elif first.reason in ("error", "timeout", "nondeterministic", "click_failed"):
            rk = R.unknown(f"클릭 실패 ({first.reason}) {first.note}".strip(), R.ev("label_regex", R.NO_MATCH))
        else:
            rk = R.safe_observed("GET only" if not first.dialogs else f"dialog dismissed: {first.dialogs[0][0]}", R.NO_MATCH)
        same = sum((r.dst, r.reason) == (first.dst, first.reason) for r in results)
        note = first.note
        if c.kind != "el" and any(ekey(e) in node.appended for e in c.els):
            note = ((note + "; ") if note else "") + (f"infinite scroll: {sum(ekey(e) in node.appended for e in c.els)} "
                                                       f"of {len(c.els)} items appended by scrolling")
        add(first.dst, first.reason, rk, len(results), dst_consistency=round(same / len(results), 4) if len(results) > 1 else None,
            note=note or None)
        self.outcomes[c.ident] = Outcome(first.kind, first.dst, first.reason, rk)
        return "inplace" if (node.via is not None or first.kind == "inplace") else "nav"

    @staticmethod
    def boundary_risk(gate: str, why: str) -> "M.Risk":
        what = {"auth": "로그인/SSO 화면", "pay": "결제 화면", "apply": "신청 폼"}[gate]
        return M.Risk(irreversible="no", reason=f"{what}으로 가는 이동 (빌더는 따라가지 않음)", gate=gate,
                      evidence=[R.ev("host_list", why), R.ev("label_regex", R.NO_MATCH)])

    async def visit_href(self, node: Node, el: dict) -> "ClickResult | None":
        """href 먼저: 링크 주소를 바로 연다(부모 상태로 돌아가거나 누르지 않음). None이면 클릭으로 되돌아감(주소가 HTTP ≥ 400:
        SPA처럼 주소로는 안 열리는 링크일 수 있음)."""
        self.br.t.reset()
        self.at = None
        self.c["href_first_visits"] += 1
        try:
            await self.goto(el["href"])
        except Exception as e:  # noqa: BLE001 - 막힌 이동(다른 출처) 등
            self.c["href_first_fallback"] += 1
            self.warn(f"W_HREF_FIRST_FAILED {path_query(el['href'])}: {type(e).__name__}; falling back to click")
            return None
        res = await self.after_action(node, node.url, None, True, False)
        if res.reason == "error" and not self.stop_reason:
            self.c["href_first_fallback"] += 1
            return None
        return res

    async def click(self, node: Node, loc: dict, pick: int, real_href: bool, prefill: list | None = None,
                    coll: bool = False, step: bool = False) -> ClickResult:
        """현재 페이지(node 상태)에서 loc 요소를 누르고 결과를 분류한다. prefill = [(locator dict, 값)] 먼저 입력
        (safeforms.apply_fill 형식: 텍스트 / '__check__' / '__select_first__').
        coll = 묶음/슬롯 클릭(컬렉션 항목) → 도착 템플릿은 내용 서명으로 안 가름.
        step = safe-forms 폼 단계 버튼 → 도착(같은 주소의 다음 단계)을 내용 서명으로 가르고, 재생할 때 prefill을 다시 넣음."""
        t = self.br.t
        t.reset()
        url_before = self.br.page.url
        frames_before = self.own_frames()
        if prefill and not await SF.apply_fill(self.br, prefill):
            return ClickResult("null", reason="nondeterministic", note="input not resolved")
        h, r = await self.br.handle(loc, pick)
        if h is None:
            self.at = node.key
            return ClickResult("null", reason="nondeterministic", note=f"locator not resolved ({r.get('candidates')} candidates)")
        no = self.refuse(r.get("el"))
        if no:
            self.at = node.key
            return ClickResult("null", reason=no[0], refused=no[1], note=no[1])
        self.c["clicks"] += 1
        await self.pause()
        self.at = None
        try:
            await h.click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            return ClickResult("null", reason="click_failed", note=type(e).__name__)
        await self.br.settle(self.cfg.quiet_ms, self.cfg.max_wait_ms)
        await self.br.close_strays()
        return await self.after_action(node, url_before, frames_before, real_href, coll, loc, pick,
                                       step=step, via_extra=("step", list(prefill or [])) if step else ())

    def auth_hop(self, urls: list[str]) -> tuple[str | None, str]:
        """이번 행동이 거친 다른 출처 URL(막힌 이동, 새 탭, 리다이렉트 hop, 도착 URL) 중 로그인/결제 대상이 있나."""
        if not self.cfg.gates:
            return None, ""
        for u in urls:
            if u and origin_of(u) != self.origin:
                g, why = GT.classify_target(u)
                if g:
                    return g, why
        return None, ""

    async def after_action(self, node: Node, url_before: str, frames_before: list | None, real_href: bool,
                           coll: bool, loc: dict | None = None, pick: int = 0, step: bool = False,
                           via_extra: tuple = ()) -> ClickResult:
        """클릭/주소 열기 뒤 결과 분류. 주소 열기(loc=None)면 iframe 안 이동 판정을 안 하고(frames_before=None),
        제자리 상태로 보지 않는다(재생할 클릭이 없음 → 이동)."""
        t = self.br.t
        if t.dialogs:
            self.c["dialogs_dismissed"] += len(t.dialogs)
            if any(d[0] in ("confirm", "prompt", "beforeunload") for d in t.dialogs):
                # 확인 창을 dismiss했으니 그 행동의 효과는 실행 안 됨. 확인 창 = 비가역 신호로 본다
                return ClickResult("null", reason="not_executed_risky", dialogs=list(t.dialogs),
                                   note=f"{t.dialogs[0][0]} dialog dismissed")
        if t.nonget:
            self.c["nonget_blocked"] += len(t.nonget)
            # 클릭 탓 non-GET이 전부 최상위 문서 이동(JS POST 폼 등)이면 post_navigation (읽기 전용 목록/검색일 수 있음).
            # 차단은 그대로(서버에 안 닿음), 위험 판정도 그대로(network 근거 yes). fetch/xhr POST는 not_executed_risky
            nav = len(t.nonget_nav) == len(t.nonget)
            if nav:
                self.c["post_navigation_blocked"] += 1
            return ClickResult("null", reason="post_navigation" if nav else "not_executed_risky", nonget=list(t.nonget),
                               note=f"{'document navigation ' if nav else ''}{t.nonget[0][0]} {urlparse(t.nonget[0][1]).path} blocked")
        g, gwhy = self.auth_hop([*t.offsite_nav, *t.popups, *t.redirects, self.br.page.url])
        greason = "auth_boundary" if g == "auth" else "off_site"
        if t.offsite_nav:
            self.c["offsite_nav_blocked"] += 1
            return ClickResult("null", reason=greason, note=f"navigation to {origin_of(t.offsite_nav[0])} blocked", gate=g, gate_why=gwhy)
        if t.websockets:
            self.c["websockets_blocked"] += len(t.websockets)
        if t.popups:
            self.c["popups_closed"] += len(t.popups)
            same = origin_of(t.popups[0]) == self.origin
            return ClickResult("null", reason="new_tab" if same else greason,
                               note=f"opened new tab {path_query(t.popups[0]) if same else origin_of(t.popups[0])} (closed)",
                               gate=None if same else g, gate_why=gwhy)
        url = self.br.page.url
        if origin_of(url) != self.origin:
            return ClickResult("null", reason=greason, note=f"navigated off-site to {origin_of(url)}", gate=g, gate_why=gwhy)
        if t.main_status and t.main_status >= 400:
            await self.polite(t.main_status, t.main_retry_after, url)
            return ClickResult("null", reason="error", note=f"HTTP {t.main_status}")
        snap = await self.snapshot()
        if not snap.integrity_ok:
            return ClickResult("null", reason="error", note="observer integrity not ok")
        moved = page_key(url) != page_key(url_before)
        note = "" if not t.dialogs else f"dialog dismissed: {t.dialogs[0][0]}"
        frames_after = self.own_frames() if frames_before is not None else None
        step = step and not moved
        key = self.key_of(snap, step)
        if step and key == (*self.curkey(node)[:2], node.csig):     # 단계 버튼을 눌렀는데 보이는 칸이 그대로(검사에 걸림 등)
            key = self.curkey(node)
        if key == self.curkey(node):
            self.at = node.key if not moved else None      # 같은 상태의 다른 인스턴스로 이동했으면 복귀 필요
            if not moved and frames_after != frames_before:
                # 같은 출처 iframe 안에서만 이동: 최상위 화면은 그대로 → self-loop + note (iframe 내용이 바뀌어서 복귀 필요)
                self.at = None
                self.c["frame_navigations"] += 1
                changed = [u for u in frames_after if u not in frames_before][:1]
                return ClickResult("frame", node.key, note=f"navigated inside iframe to {path_query(changed[0]) if changed else '?'}")
            if not moved and not real_href:
                self.c["self_loops"] += 1
                return ClickResult("noop", node.key, note=(note + "; " if note else "") + "no observable change (self-loop)")
            return ClickResult("nav", node.key, note=note)
        kind = "inplace" if (loc is not None and not moved and key[0] == self.curkey(node)[0]) else "nav"
        via = (node.key, loc, pick, *via_extra) if kind == "inplace" else None
        dst = await self.arrive(snap, node, via, coll=coll, step=step and kind == "inplace")
        if dst is None:
            return ClickResult("null", reason="not_executed_budget", note="max_states reached")
        return ClickResult(kind, dst, note=note)

    def own_frames(self) -> list[str]:
        """같은 출처 iframe의 URL들 (광고 등 제3자 iframe이 바뀐 것을 'iframe 안 이동'으로 보지 않게)."""
        return [f.url for f in self.br.page.frames[1:] if origin_of(f.url) == self.origin]

    # ───────── 호버 메뉴 ─────────
    async def do_hovers(self, node: Node, over) -> None:
        """nav/header 안 호버 후보(EXTRAS_JS hover: aria-expanded 없음 + aria-haspopup 또는 같은 li의 숨은 링크 묶음)에
        마우스를 올려 본다. 새로 보이는 링크/버튼이 생기면 in-place 상태(ui.expanded에 'hover:<role>:<name>')와
        kind=hover 행동. 다른 상태에서 이미 연 요소는 복사 안 함(inferred_inplace, 클릭 in-place와 같은 규칙)."""
        snap = node.snap
        if node.via and len(node.via) > 3 and node.via[3] == "hover":
            return                  # 호버 상태 안에서 또 호버하지 않음 (복귀마다 로드 + 호버 재생 비용)
        cands = [e for e in snap.elements if F.usable(e) and e.get("role") in HOVER_ROLES and snap.extra(e).get("hover")
                 and node.stab.decision.get(ekey(e), "concrete") == "concrete"]
        tried = 0
        for el in cands:
            loc = locator_of(el)
            stab = self.stab_of(node, el)
            ident = f"hover|{ekey(el)}"
            if self.rules.match(el.get("name"), el.get("href")) or self.rules.skipped(el.get("name")):
                continue                     # 위험/건너뛸 이름: 마우스도 안 올림 (클릭 후보 쪽에서 기록됨)
            if ident in self.outcomes:
                oc = self.outcomes[ident]
                if oc.kind == "inplace":
                    self.add_edge(node, "hover", loc, None, None, "inferred_inplace", oc.risk, 0, el, stab,
                                  note="hover menu opened in another state; not copied")
                continue
            if self.inplace_over():
                self.cap_hits.add("inplace_page_loads")
                self.c["inplace_budget_skipped"] += 1
                continue
            if tried >= self.cfg.max_hovers or over() or self.out_of_budget() or not await self.reach(node):
                continue
            tried += 1
            s0 = await self.snapshot()      # 같은 로드에서 호버 직전 (피드 같은 무작위 요소를 "새로 보임"으로 안 세게)
            if self.key_of(s0) != node.key:
                self.at = None
                continue
            h, r = await self.br.handle(loc_json(loc))
            if h is None or self.refuse(r.get("el")):
                continue
            before = {ekey(e) for e in s0.elements if e["vis"].get("visible") and e["vis"]["ax_included"]}
            self.c["hovers"] += 1
            self.br.t.reset()
            await self.pause()
            try:
                await h.hover(timeout=3000)
            except Exception as e:  # noqa: BLE001
                self.warn(f"W_HOVER_FAILED {el.get('name')!r}: {type(e).__name__}")
                self.at = None
                continue
            await self.br.settle(self.cfg.quiet_ms, min(self.cfg.max_wait_ms, 3000))
            label = self.hover_label(el)
            s = await self.snapshot()
            plain = self.key_of(s) == node.key
            new = [e for e in s.elements if e["vis"].get("visible") and e["vis"]["ax_included"] and ekey(e) not in before
                   and e.get("role") in CLICK_ROLES]
            if self.br.t.nonget or self.br.t.dialogs or self.br.page.url != node.url and page_key(self.br.page.url) != page_key(node.url):
                self.warn(f"W_HOVER_SIDE_EFFECT {el.get('name')!r}: hover caused navigation/request; not recorded")
                self.at = None
                continue
            if plain and not new:
                self.c["hover_noop"] += 1
                await self.br.page.mouse.move(0, 0)
                continue
            if plain:          # 관측기 ui는 그대로(aria-expanded 없음) → 'hover:' 표시를 붙여 다른 상태로
                s = await self.hover_snapshot(label)
            rk = M.Risk(irreversible="no", reason="마우스만 올림 (요청 없음)", evidence=[R.ev("observed", "hover only, no request")])
            dst = await self.arrive(s, node, (node.key, loc_json(loc), 0, "hover", label if plain else None,
                                              tuple(sorted(ekey(e) for e in new))))
            self.outcomes[ident] = Outcome("inplace", dst, None, rk)
            if dst is None:
                self.add_edge(node, "hover", loc, None, None, "not_executed_budget", rk, 1, el, stab, note="max_states reached")
                continue
            self.c["hover_states"] += dst != node.key
            self.add_edge(node, "hover", loc, None, dst, None, rk, 1, el, stab,
                          note=f"hover reveals {len(new)} element(s): {', '.join(M.norm_ws(e.get('name'))[:20] for e in new[:4])}")
            await self.br.page.mouse.move(0, 0)
            self.at = None          # 메뉴가 닫혔는지 확인 안 함 → 다음 후보 전에 다시 감

    # ───────── 폼 ─────────
    async def do_forms(self, node: Node, click_ok: bool) -> dict:
        """폼 칸 → type/select 행동, 제출 버튼 → submit. 돌려주는 값 = {폼 번호: 칸 행동 인덱스} (safe-forms 단계 버튼 requires)."""
        keep = lambda e: node.stab.decision.get(ekey(e), "concrete") == "concrete"  # noqa: E731
        taken: set[str] = set()
        by_form: dict = {}
        for p in F.plans(node.snap, keep):
            field_idx = []
            if p.fields and node.snap.extra(p.fields[0])["form"] >= 0:
                by_form[node.snap.extra(p.fields[0])["form"]] = field_idx
            for f in p.fields:
                kind, slot = F.field_action({**f, "group": node.snap.extra(f).get("group")}, taken)
                rk = M.Risk(irreversible="no", reason="입력/선택만 함 (값은 저장 안 함)",
                            evidence=[R.ev("label_regex", f"kind={kind}: field input only")])
                field_idx.append(self.add_edge(node, kind, locator_of(f), slot, node.key, None, rk, 0, f, self.stab_of(node, f)))
                self.c[f"form_{kind}"] += 1
            if p.submit is None:
                continue
            sub = p.submit
            loc = locator_of(sub)
            path = urlparse(p.action).path if p.action else ""
            add = lambda dst, reason, risk, n, note=None: self.add_edge(  # noqa: E731
                node, "submit", loc, None, dst, reason, risk, n, sub, self.stab_of(node, sub), requires=field_idx, note=note)
            hit = self.rules.match(sub.get("name"))
            qf = p.query_field
            if self.cfg.explore_search and p.method == "get" and p.search and qf is not None and not hit:
                ident = f"submit|{ekey(sub)}|{path}"
                if ident in self.outcomes:
                    oc = self.outcomes[ident]
                    self.c["inferred"] += 1
                    if oc.kind in ("nav", "noop"):
                        add(oc.dst if oc.kind == "nav" else node.key, None, oc.risk, 0)
                    else:   # in-place 결과(결과 오버레이 등)나 실패: 복사 안 함 / 사유 복사
                        add(None, oc.reason or "not_executed_budget", oc.risk, 0)
                    continue
                cap = self.out_of_budget()
                if not click_ok or cap or not await self.reach(node):
                    if cap:
                        self.cap_hits.add(cap)
                    add(None, "not_executed_budget", R.unknown("GET 검색 폼, 실행 안 함 (예산/깊이)", R.ev("observed", f"form method=GET action={path}")), 0)
                    continue
                res = await self.click(node, loc_json(loc), 0, False, prefill=[(loc_json(locator_of(qf)), F.SEARCH_FIXTURE)])
                qi = next(i for i, f in zip(field_idx, p.fields) if f is qf)
                self.edges[qi].observed_n = 1
                if res.nonget:
                    rk = R.from_network(res.nonget, R.NO_MATCH)
                else:
                    rk = M.Risk(irreversible="no", reason="GET 검색 폼 (검색어 'test'로 실행해 봄)",
                                evidence=[R.ev("observed", f"form method=GET action={path}"), R.ev("network", res.note or "GET only")])
                add(res.dst, res.reason, rk, 1, note=res.note or None)
                self.outcomes[ident] = Outcome(res.kind, res.dst, res.reason, rk)
                self.c["search_submits"] += 1
                continue
            if self.cfg.safe_forms and p.method == "get" and not hit and SF.is_step(sub.get("name")):
                await self.safe_get_step(node, p, loc, sub, field_idx, add, keep)
                continue
            if self.cfg.safe_forms and node.filled and not hit and not p.search and self.cls_of(sub)[0] not in M.CHROME_REGIONS:
                # safe-forms: 더미 값을 넣고 온 화면의 폼 제출(단계 버튼 아님) = 마지막 커밋 → 안 누르고 yes
                self.c["safe_form_commits"] += 1
                add(None, "not_executed_risky",
                    M.Risk(irreversible="yes", reason="여러 단계 폼의 마지막 제출 (safe-forms: 누르지 않음)",
                           evidence=[R.ev("observed", f"safe-forms: final submit of a dummy-filled multi-step form "
                                                      f"(form method={p.method.upper()} action={path}); never pressed"),
                                     R.ev("label_regex", R.NO_MATCH)]), 0, note="safe-forms: final submit not pressed")
                continue
            if p.method != "get" or hit:
                self.c["skipped_risky"] += 1
                evs = [R.ev("observed", f"form method={p.method.upper()} action={path} (not submitted)")]
                if hit:
                    evs.append(R.ev("label_regex", hit))
                # POST 검색 폼(role=search / 검색칸)은 읽기 전용 조회일 가능성이 높다 → post_navigation(커버리지 손실로 셈).
                # 실행 안 하는 건 같다(안전 규칙 그대로). 그 밖의 non-GET 폼은 not_executed_risky
                postsearch = not hit and p.search and p.query_field is not None
                if postsearch:
                    self.c["post_search_forms"] += 1
                add(None, "post_navigation" if postsearch else "not_executed_risky",
                    M.Risk(irreversible="yes" if hit else "unknown",
                           reason="non-GET 폼 제출은 빌더가 실행하지 않음" if not hit else "파괴/비가역 패턴", evidence=evs), 0)
            else:
                self.c["get_forms_not_filled"] += 1
                add(None, "not_executed_budget", R.unknown("GET 폼이지만 v0는 검색 폼만 채움",
                                                            R.ev("observed", f"form method=GET action={path}")), 0)
        return by_form

    async def safe_get_step(self, node: Node, p: "F.FormPlan", loc, sub: dict, field_idx: list, add, keep) -> None:
        """safe-forms: 제출 버튼이 '다음/Continue'인 GET 폼 → 보이는 칸에 더미 값을 넣고 제출(GET 문서 이동만).
        도착 화면은 filled(그 화면 폼의 커밋 버튼은 안 누름), 사슬 +1. 깊이 끝/사슬 상한/예산이면 실행 안 함."""
        path = urlparse(p.action).path if p.action else ""
        cap = self.out_of_budget()
        if node.chain >= self.cfg.form_steps or cap or node.depth >= self.cfg.depth:
            if cap:
                self.cap_hits.add(cap)
            add(None, "not_executed_budget", R.unknown("GET 폼 단계, 실행 안 함 (깊이/사슬 상한/예산)",
                                                        R.ev("observed", f"form method=GET action={path}")), 0)
            return
        self.at = None
        if not await self.reach(node):
            add(None, "error", R.unknown("GET 폼 단계, 상태 복귀 실패", R.ev("observed", f"form method=GET action={path}")), 0)
            return
        plan = await SF.fill_plan(self.br, [(loc_json(locator_of(f)), f) for f in p.fields])
        if plan is None:
            self.c["safe_form_password_skipped"] += 1
            add(None, "not_executed_budget", R.unknown("비밀번호 칸이 있는 폼 (safe-forms도 안 채움)",
                                                        R.ev("observed", "password field in form")), 0)
            return
        n0 = len(self.nodes)
        res = await self.click(node, loc_json(loc), 0, False, prefill=plan)
        self.mark_children(node, n0, filled=True, dst=res.dst)
        if res.dst is not None:
            for i in field_idx:
                self.edges[i].observed_n = 1
        self.c["safe_form_get_steps"] += 1
        self.c["safe_form_fields_filled"] += len(plan)
        rk = self.result_risk(res, "GET 폼 단계 (safe-forms: 칸에 고정 더미 값을 넣고 제출, GET 문서 이동만)",
                              f"form method=GET action={path}; {len(plan)} field(s) dummy-filled")
        add(res.dst, res.reason, rk, 1, note=("safe-forms: GET form step" + (f"; {res.note}" if res.note else ""))[:300])
