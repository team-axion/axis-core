"""
손으로 만든 예시 지도 maps/demo-shop/v0 생성기.

왜 JSONL을 직접 안 쓰고 스크립트로 만드나: state_id/action_id/label_id는 해시 규칙으로 정해지므로
사람이 손으로 계산하면 틀린다. 이 파일이 '손으로 쓴 원본'이고 JSONL은 산출물이다.
상태 7개, 행동 13개. 포함한 경우:
  - 폼 채우기 + 제출 (type 슬롯 query, submit이 requires로 type을 요구)
  - select 슬롯 (정렬 옵션)
  - 목록 인스턴스 슬롯 (검색 결과 상품 카드, 주문 목록 행) -> 상태 하나로 접힘
  - 모달 상태 (주문 상세 + 취소 확인 다이얼로그: 같은 url_template, 다른 ui)
  - 비가역 제출 (주문 취소 확정, risk yes, 빌드 중 실행 안 함 -> dst unknown)
  - 대안 경로 (홈 -> 내 주문 / 홈 -> 내 계정 -> 내 주문)
  - 사이트 밖 링크 (dst unknown, off_site)
  - (rev2) 로드마다 바뀌는 '추천 상품' 영역: home.volatile_regions + 영역 자리 collection_item 행동 하나,
    signature.parts/part_features(영역별), 몇 개 행동의 stability(5번 로드 중 몇 번 보였나)
실행: python make_demo_shop.py  (같은 폴더의 maps/demo-shop/v0 를 다시 쓴다)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from models import (LOADS_PER_PAGE_DEFAULT, STABILITY_THRESHOLD_DEFAULT, Action, BuilderInfo, BuildCost, Counts,
                    EmbeddingMeta, EnvInfo, Evidence, GraphVersionManifest, Label, LabelSetMeta, LandmarkStep, Locator,
                    ParamSlot, Risk, Signature, Stability, State, UIState, action_id_of, content_hash, element_key_of,
                    label_id_of, short_hash, state_id_of, write_json, write_jsonl)

HERE = Path(__file__).parent
SITE_DIR = HERE / "maps" / "demo-shop"
VID = "v0"
T0 = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)

BANNER = [LandmarkStep(role="banner")]
SEARCH = [LandmarkStep(role="banner"), LandmarkStep(role="search")]
MAIN = [LandmarkStep(role="main")]
SIDENAV = [LandmarkStep(role="complementary"), LandmarkStep(role="navigation", name="My Account")]
RECO = MAIN + [LandmarkStep(role="region", name="Recommended for you")]
RECO_KEY = "main>region:Recommended for you"     # = Locator(within=RECO).region_key()
STABLE5 = Stability(loads=LOADS_PER_PAGE_DEFAULT, seen=LOADS_PER_PAGE_DEFAULT)


def sig(*feats: str) -> Signature:
    fh = [short_hash(f, 8) for f in feats]
    return Signature(skeleton_hash=short_hash("\n".join(sorted(fh)), 16), features=sorted(fh))


def sig_regions(regions: dict[str, tuple[str, ...]]) -> Signature:
    """영역별 특징으로 signature를 만든다 (실제 지도에서는 관측기 signature.parts / regions 값을 그대로 저장)."""
    pf = {k: sorted(short_hash(f"{k}/{f}", 8) for f in fs) for k, fs in regions.items()}
    feats = sorted({f for fs in pf.values() for f in fs})
    return Signature(skeleton_hash=short_hash("\n".join(feats), 16), features=feats,
                     parts={k: short_hash("\n".join(v), 16) for k, v in pf.items()}, part_features=pf)


def mk_state(key, url_t, title, ui=None, entry=False, samples=(), feats=(), signature=None, volatile=()):
    ui = ui or UIState()
    s = State(state_id=state_id_of(url_t, ui.key()), url_template=url_t, ui=ui, title=title,
              sample_urls=list(samples), entry=entry, signature=signature or sig(*(feats or (url_t,))),
              observed_n=1 + entry, volatile_regions=list(volatile))
    return key, s


S = dict([
    mk_state("home", "/", "Home Page", entry=True, samples=["/"],
             signature=sig_regions({
                 "banner": ("link:My Orders", "link:My Account"),
                 "banner>search": ("searchbox:Search entire store here...", "button:Search"),
                 "main": ("heading:Home", "region:Recommended for you"),
                 # 추천 영역: 항목 이름·가격·순서가 로드마다 바뀜 -> 영역 자리만 저장, where_am_i는 이 영역을 무시
                 RECO_KEY: ("list", "list/listitem*", "list/listitem/link*"),
                 "contentinfo": ("link:Help Center",),
             }),
             volatile=[RECO_KEY]),
    mk_state("results", "/catalogsearch/result/?q=*", "Search results",
             samples=["/catalogsearch/result/?q=tea", "/catalogsearch/result/?q=lamp"],
             feats=("main/combobox:Sort By", "main/ITEM[link,button]")),
    mk_state("product", "/*.html", "Product page", samples=["/elmwood-inn-tea.html"],
             feats=("main/button:Add to Cart", "main/spinbutton:Qty")),
    mk_state("account", "/customer/account/", "My Account", samples=["/customer/account/"],
             feats=("complementary/navigation:My Account", "main/heading:Account Information")),
    mk_state("orders", "/sales/order/history/", "My Orders", samples=["/sales/order/history/"],
             feats=("main/table/ITEM[cell,link]",)),
    mk_state("order", "/sales/order/view/order_id/*", "Order # (detail)",
             samples=["/sales/order/view/order_id/000000170/", "/sales/order/view/order_id/000000188/"],
             feats=("main/button:Cancel Order", "main/table:Items Ordered")),
    mk_state("cancel_modal", "/sales/order/view/order_id/*", "Order detail + cancel confirm dialog",
             ui=UIState(overlays=["alertdialog:Cancel this order?"]),
             samples=["/sales/order/view/order_id/000000170/"],
             feats=("alertdialog/button:Yes, cancel", "alertdialog/button:No")),
])
sid = {k: s.state_id for k, s in S.items()}


def mk_action(key, src, kind, dst, loc=None, slot=None, risk=None, requires=(), reason=None, observed_n=1, url=None,
              stability=None):
    ek = element_key_of(loc, slot.name if slot else None) if loc else None
    target = ek if kind != "navigate" else f"url:{url}"
    a = Action(action_id=action_id_of(sid[src], kind, target), src_state=sid[src],
               dst_state=sid[dst] if dst else None, dst_unknown_reason=reason, kind=kind, locator=loc,
               element_key=ek, target_url_template=url, param_slot=slot, requires=list(requires),
               risk=risk or Risk(irreversible="no", reason="navigation only",
                                 evidence=[Evidence(source="network", detail="GET only")]),
               observed_n=observed_n, region=loc.region_key() if loc else None, stability=stability)
    return key, a


A: dict[str, Action] = {}


def add(*args, **kw):
    k, a = mk_action(*args, **kw)
    A[k] = a


# 홈: 검색 폼 (type -> submit requires type)
add("type_query", "home", "type", "home",
    loc=Locator(role="searchbox", name="Search entire store here...", within=SEARCH, css="#search"),
    slot=ParamSlot(name="query", source="user_text", value_kind="search_query",
                   placeholder="Search entire store here..."),
    risk=Risk(irreversible="no", reason="입력만 함", evidence=[Evidence(source="observed", detail="no request on fill")]),
    stability=STABLE5)
add("submit_search", "home", "submit", "results",
    loc=Locator(role="button", name="Search", within=SEARCH, css="button.action.search"),
    requires=[A["type_query"].action_id],
    risk=Risk(irreversible="no", reason="검색은 조회만 함",
              evidence=[Evidence(source="network", detail="GET /catalogsearch/result/?q=…"),
                        Evidence(source="label_regex", detail="name 'Search' not in destructive list")]),
    stability=STABLE5)
# 검색 결과: 정렬 select (in-place), 상품 카드 (collection slot)
add("sort", "results", "select", "results",
    loc=Locator(role="combobox", name="Sort By", within=MAIN, css="#sorter"),
    slot=ParamSlot(name="sort", source="option", value_kind="enum", required=False,
                   options=["Relevance", "Price", "Product Name"]))
add("open_product", "results", "click", "product",
    loc=Locator(role="link", name=None, name_match="slot", within=MAIN, css="a.product-item-link"),
    slot=ParamSlot(name="product_item", source="collection_item", value_kind="item"), observed_n=3)
# 홈 -> 내 주문 (경로 1), 홈 -> 내 계정 -> 내 주문 (경로 2, 대안)
add("orders_from_header", "home", "click", "orders",
    loc=Locator(role="link", name="My Orders", within=BANNER, xpath="/html/body/div[1]/header/div[1]/ul/li[3]/a"),
    stability=STABLE5)
add("account_from_header", "home", "click", "account",
    loc=Locator(role="link", name="My Account", within=BANNER), stability=STABLE5)
# 홈 추천 영역: 5번 로드에서 항목 링크 이름이 매번 달라서(각각 seen 1-2/5) 구체 행동이 아니라 영역 슬롯 하나로 접음.
# stability는 '이 영역에 항목이 하나라도 있었던 로드 수'
add("open_recommended", "home", "click", "product",
    loc=Locator(role="link", name=None, name_match="slot", within=RECO, css="section.reco li a"),
    slot=ParamSlot(name="reco_item", source="collection_item", value_kind="item"), observed_n=2,
    stability=STABLE5)
add("orders_from_sidenav", "account", "click", "orders",
    loc=Locator(role="link", name="My Orders", within=SIDENAV))
# 내 주문 목록 -> 주문 상세 (행 슬롯)
add("view_order", "orders", "click", "order",
    loc=Locator(role="link", name=None, name_match="slot", within=MAIN, css="td.actions a.view"),
    slot=ParamSlot(name="order_row", source="collection_item", value_kind="item", row_pattern="Order # #"),
    observed_n=2)
# 주문 상세 -> 취소 확인 모달 -> (닫기 | 확정)
add("open_cancel", "order", "click", "cancel_modal",
    loc=Locator(role="button", name="Cancel Order", within=MAIN),
    risk=Risk(irreversible="no", reason="확인 다이얼로그만 연다",
              evidence=[Evidence(source="confirm_dialog", detail="alertdialog appeared, no request"),
                        Evidence(source="reverse_edge", detail="'No' returns to order detail")]))
add("close_cancel", "cancel_modal", "click", "order",
    loc=Locator(role="button", name="No", within=[LandmarkStep(role="alertdialog", name="Cancel this order?")]))
add("confirm_cancel", "cancel_modal", "submit", None, reason="not_executed_risky", observed_n=0,
    loc=Locator(role="button", name="Yes, cancel", within=[LandmarkStep(role="alertdialog", name="Cancel this order?")]),
    risk=Risk(irreversible="yes", reason="주문이 취소되며 되돌릴 수 없음",
              evidence=[Evidence(source="label_regex", detail="regex:/cancel|delete|취소|삭제/ on 'Yes, cancel'"),
                        Evidence(source="confirm_dialog", detail="inside alertdialog 'Cancel this order?'")]))
# 홈 -> 사이트 밖 고객센터
add("help_center", "home", "click", None, reason="off_site",
    loc=Locator(role="link", name="Help Center", within=[LandmarkStep(role="contentinfo")]),
    risk=Risk(irreversible="no", reason="외부 링크"))
A["open_cancel"] = A["open_cancel"].model_copy(update={"reverse_action_id": A["close_cancel"].action_id})

# ───── 라벨 (manual 세트) ─────
LS = "ls-manual-0"
LAB = {
    "home": ["상품을 이름으로 검색할 수 있어요", "내 주문 목록으로 갈 수 있어요", "내 계정 정보를 볼 수 있어요",
             "고객센터로 갈 수 있어요", "추천 상품을 눌러 자세히 볼 수 있어요"],
    "results": ["검색한 상품 목록을 볼 수 있어요", "가격순이나 이름순으로 정렬할 수 있어요", "상품을 눌러 자세히 볼 수 있어요"],
    "product": ["상품 상세 정보를 볼 수 있어요", "수량을 정해 장바구니에 담을 수 있어요", "상품 리뷰를 볼 수 있어요"],
    "account": ["내 계정 정보를 확인할 수 있어요", "주소록을 관리할 수 있어요", "내 주문 내역으로 갈 수 있어요"],
    "orders": ["지난 주문 목록을 볼 수 있어요", "주문 상세를 열어볼 수 있어요", "주문을 다시 할 수 있어요"],
    "order": ["주문 상세와 배송 상태를 볼 수 있어요", "주문을 취소할 수 있어요", "주문 내역을 인쇄할 수 있어요"],
    "cancel_modal": ["주문 취소를 확정할 수 있어요", "취소하지 않고 돌아갈 수 있어요", "취소 전에 내용을 다시 확인할 수 있어요"],
}
ACT_OF = {("home", 0): "submit_search", ("home", 1): "orders_from_header", ("home", 2): "account_from_header",
          ("home", 3): "help_center", ("home", 4): "open_recommended", ("results", 1): "sort", ("results", 2): "open_product",
          ("account", 2): "orders_from_sidenav", ("orders", 1): "view_order", ("order", 1): "open_cancel",
          ("cancel_modal", 0): "confirm_cancel", ("cancel_modal", 1): "close_cancel"}
labels = []
for sk, texts in LAB.items():
    for i, t in enumerate(texts):
        ak = ACT_OF.get((sk, i))
        aid = A[ak].action_id if ak else None
        labels.append(Label(label_id=label_id_of(LS, sid[sk], aid, "ko", t), label_set=LS, state_id=sid[sk],
                            action_id=aid, kind="capability", lang="ko", text=t))
for sk, ak, t in [("order", "open_cancel", "'주문 취소' 버튼을 누르세요"),
                  ("cancel_modal", "confirm_cancel", "'Yes, cancel'을 누르면 취소가 확정돼요 (되돌릴 수 없음)")]:
    labels.append(Label(label_id=label_id_of(LS, sid[sk], A[ak].action_id, "ko", t), label_set=LS,
                        state_id=sid[sk], action_id=A[ak].action_id, kind="action_hint", lang="ko", text=t))
labels.append(Label(label_id=label_id_of(LS, sid["order"], A["open_cancel"].action_id, "en", "Cancel this order"),
                    label_set=LS, state_id=sid["order"], action_id=A["open_cancel"].action_id, lang="en",
                    text="Cancel this order"))


def bow_embed(text: str, dim: int = 64) -> np.ndarray:
    """테스트용 가짜 임베딩 (문자 2-gram 해시). 실제 모델 아님: 파일 형식/정렬 검증용."""
    v = np.zeros(dim, dtype=np.float32)
    for i in range(len(text) - 1):
        v[int(short_hash(text[i:i + 2], 6), 16) % dim] += 1
    return v / (np.linalg.norm(v) or 1)


def main():
    vdir = SITE_DIR / VID
    states, actions = list(S.values()), list(A.values())
    write_jsonl(vdir / "states.jsonl", states)
    write_jsonl(vdir / "actions.jsonl", actions)
    write_json(vdir / "labels" / f"{LS}.meta.json",
               LabelSetMeta(label_set=LS, producer="manual", created_at=T0, langs=["ko", "en"],
                            notes="손으로 쓴 예시 라벨"))
    write_jsonl(vdir / "labels" / f"{LS}.jsonl", labels)
    X = np.stack([bow_embed(l.text) for l in labels])
    model = "hash-bow-64"
    (vdir / "emb").mkdir(parents=True, exist_ok=True)
    np.save(vdir / "emb" / f"{LS}__{model}.npy", X)
    (vdir / "emb" / f"{LS}__{model}.ids.json").write_text(json.dumps([l.label_id for l in labels]), encoding="utf-8")
    write_json(vdir / "emb" / f"{LS}__{model}.meta.json",
               EmbeddingMeta(label_set=LS, model=model, dim=64, file=f"emb/{LS}__{model}.npy",
                             ids_file=f"emb/{LS}__{model}.ids.json", created_at=T0))
    man = GraphVersionManifest(
        version_id=VID, site="demo-shop", base_url="http://localhost:7770", parent_id=None, created_at=T0,
        builder=BuilderInfo(method="manual", config={"note": "hand-made example for schema review",
                                                     "stability_threshold": STABILITY_THRESHOLD_DEFAULT,
                                                     "loads_per_page": LOADS_PER_PAGE_DEFAULT},
                            tool_version="make_demo_shop.py"),
        env=EnvInfo(fingerprint="none (hand-made; Magento-like shop)", locale="en-US"),
        account_role="customer", build_cost=BuildCost(), build_status="ok",
        content_hash=content_hash(states, actions), counts=Counts(states=len(states), actions=len(actions)),
        notes="상태 7, 행동 13. 스키마 합의용 손 예시. rev2: 홈 추천 영역 volatile.")
    write_json(vdir / "manifest.json", man)
    (SITE_DIR / "ACTIVE").write_text(VID + "\n", encoding="utf-8")
    # 사람이 읽기 쉬운 키 -> ID 표 (테스트와 문서에서 씀)
    (vdir.parent / "ids.v0.json").write_text(json.dumps(
        {"states": {k: s.state_id for k, s in S.items()}, "actions": {k: a.action_id for k, a in A.items()}},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {vdir}: states={len(states)} actions={len(actions)} labels={len(labels)}")


if __name__ == "__main__":
    main()
