"""shop_site 정답 그래프. 근거: tests/fixtures/shop_site.py (줄 번호는 2026-11-06 기준).

layout() L24-37이 모든 화면에 머리말(GET 검색 폼, Account nav의 Log In/Sign up, 'My Cart (n)' href="#", Demo Shop 로고 링크),
Main nav(Home, Catalog, Blog, About Us), 꼬리말(Footer nav의 About Us/Terms, 외부 'Powered by Example')을 넣는다.
픽스처에 스크립트가 하나도 없다: 폼 밖 버튼(Add to Cart, Check out, Close)은 눌러도 아무 일 없음.
"""
from eval.graphgold.dsl import OFFSITE, Gold

L = Gold.L

INSTOCK = r"(grey-jacket|noir-jacket|striped-top)"
SOLDOUT = r"(white-sandals|brown-shades)"
COLLS = r"(all|sale|frontpage)"
CARD_IN = r"(Grey jacket|Noir jacket|Striped top).* £\d+\.00"      # img alt + 글자, 예: 'Grey jacket Grey jacket £55.00'
CARD_OUT = r"(White sandals|Brown shades).* £\d+\.00"


def build() -> Gold:
    g = Gold("shop-site", "tests/fixtures/shop_site.py", "shop-site-g1",
             notes=("픽스처 코드를 읽고 손으로 적음(지도/빌더 출력 안 봄). 라우트 route() L57-105, do_GET L109-127. "
                    "판단: (1) 상품 화면은 슬러그·URL 형태(/products/x, /collections/{all,sale,frontpage}/products/x)와 "
                    "옵션 선택칸 개수(Size/Color, 데이터)에 상관없이 하나로 묶되, 품절 상품(Sold Out 비활성 + Notify me 링크)은 "
                    "주 행동이 'Add to Cart'와 달라 따로 상태(product_soldout). 컬렉션 경로에서만 보이는 Breadcrumb(L48)는 "
                    "같은 화면의 길잡이로 보고 상태를 나누지 않음(그 전이는 해당 URL 형태에서만 있음). "
                    "(2) /pages/about-us·terms·shipping은 같은 처리기(L79-82)·거의 같은 링크 묶음이지만 사용자가 이름으로 찾는 "
                    "다른 문서라 서로 다른 상태. (3) 폼 제출은 전부 action 없는 GET이라 같은 화면이 다시 열리지만(칸에 name 없음) "
                    "로그인 시도·계정 만들기·메시지/댓글 보내기라 irreversible. (4) /products/<재고 상품>?…drawer… 는 장바구니 "
                    "대화상자가 열린 화면(UI 링크 없음, URL로만). 그 안의 Close/Check out은 처리기가 없어 닫히지 않음. "
                    "(5) 'My Cart (n)'은 href='#' → 같은 화면(모든 상태의 self-loop). /cart 화면은 UI에서 링크 없음."),
             out_of_scope=[
                 "입력칸/선택칸 행동(type/select): Quantity, Size/Color 옵션, Sort by, 폼 칸. 제출(submit)만 전이로 셈",
                 "머리말 검색 폼 제출(L30, GET /search?q=…): /search 처리기가 없어 404 화면 → 404는 범위 밖이라 전이로 안 셈",
                 "로그인 화면 'Forgot your password?'(L94, /account/recover): 처리기 없음 404 → 전이로 안 셈",
                 "/admin(L111-116): localhost(다른 출처) /session-service/login 으로 302 → 403. UI 링크 없음, 이 사이트 화면 아님",
                 "품절 상품 + ?drawer 조합(/products/white-sandals?drawer): UI로 갈 수 없는 URL 조합",
                 "404 화면(/collections/frontpage 자체, 없는 슬러그, /search 등)과 처리기가 예외로 죽는 URL(/collections/<없는 이름>/products/x)",
                 "품절 상품의 비활성 'Sold Out' 버튼(L51): 누를 수 없음, 전이 없음",
             ])

    g.layout("main", [
        L("link", r"Demo Shop", "home", src_ref="L32 (a > h1)"),
        L("link", r"Log In", "login", region="Account", src_ref="L31"),
        L("link", r"Sign up", "register", region="Account", src_ref="L31"),
        L("link", r"Home", "home", region="Main", src_ref="L33"),
        L("link", r"Catalog", "collection", src_ref="L33 /collections/all"),
        L("link", r"Blog", "blog", src_ref="L34"),
        L("link", r"About Us", "about", region="Main", src_ref="L34"),
        L("link", r"About Us", "about", region="Footer", src_ref="L36"),
        L("link", r"Terms", "terms", src_ref="L36"),
        L("link", r"Powered by Example", OFFSITE, src_ref="L37 https://example.org/"),
    ])

    g.page("home", r"/", ["/"], layout="main", entry=True, title="Home (Featured)", src="route L59-61")
    g.t("home", "link", CARD_IN, "product", collection=True,
        note="Featured 3개, /collections/frontpage/products/<slug>(전부 재고 있음)", src_ref="L60, grid L40-42")

    g.page("collection", r"/collections/(all|sale)", ["/collections/all", "/collections/sale"], layout="main",
           title="컬렉션(All products / Sale)", src="route L70-76. Sale은 UI 진입 링크 없음(사이트맵/자기 상품의 Breadcrumb에서만)")
    g.t("collection", "link", CARD_IN, "product", collection=True, note="재고 있는 상품 카드", src_ref="L75, grid L40-42")
    g.t("collection", "link", CARD_OUT, "product_soldout", collection=True, note="품절 상품 카드(all 5개 중 2개, sale 3개 중 2개)",
        src_ref="L75, grid L40-42, PRODUCTS L16-20")

    g.page("product", rf"(/collections/{COLLS})?/products/{INSTOCK}",
           ["/collections/all/products/grey-jacket", "/products/grey-jacket", "/products/noir-jacket",
            "/collections/frontpage/products/striped-top", "/collections/sale/products/striped-top",
            "/collections/all/products/noir-jacket"],
           layout="main", title="상품(재고 있음)", src="product() L45-54, route L62-63, L67-69, L77-78")
    g.t("product", "button", r"Add to Cart", "product", nav=False,
        note="폼·스크립트 없음 → 눌러도 변화 없음(장바구니 수 그대로)", src_ref="L52")

    g.page("product_soldout", rf"(/collections/{COLLS})?/products/{SOLDOUT}|/products/new-item",
           ["/collections/sale/products/white-sandals", "/products/white-sandals", "/products/brown-shades",
            "/collections/all/products/brown-shades", "/collections/sale/products/brown-shades", "/products/new-item"],
           layout="main", title="상품(품절)",
           src="product() L45-54 sold=True L51. /products/new-item(L64-66)은 UI에서 링크 없음(사이트맵에도 없음)")
    g.t("product_soldout", "link", r"Notify me", "contact", src_ref="L51 /pages/contact")

    for sid in ("product", "product_soldout"):
        g.t(sid, "link", r"Home", "home", region="Breadcrumb",
            note="/collections/{all,sale}/products/<slug> 형태에서만(brown-shades 제외)", src_ref="L48")
        g.t(sid, "link", r"All products|Sale", "collection", region="Breadcrumb",
            note="/collections/{all,sale}/products/<slug> 형태에서만(brown-shades 제외)", src_ref="L48")

    g.page("product_cart", rf"/products/{INSTOCK}\?.*drawer.*",
           ["/products/grey-jacket?drawer=1", "/products/striped-top?view=drawer"],
           ui={"overlays": ["dialog:Your cart"]}, layout="main",
           title="상품 + 장바구니 대화상자(UI 링크 없음, URL로만)", src="route L69 'drawer' in path, layout dlg L26-27")
    g.t("product_cart", "button", r"Add to Cart", "product_cart", nav=False, note="변화 없음", src_ref="L52")
    g.t("product_cart", "button", r"Check out", "product_cart", nav=False, note="처리기 없음 → 변화 없음", src_ref="L27")
    g.t("product_cart", "button", r"Close", "product_cart", nav=False,
        note="처리기 없음 → 대화상자가 안 닫힘(진짜 동작)", src_ref="L27")

    g.page("about", r"/pages/about-us", ["/pages/about-us"], layout="main", title="About Us", src="route L79-82")
    g.page("terms", r"/pages/terms", ["/pages/terms"], layout="main", title="Terms", src="route L79-82")
    g.t("terms", "link", r"shipping", "shipping", src_ref="L81")
    g.page("shipping", r"/pages/shipping", ["/pages/shipping"], layout="main",
           title="Shipping (Terms 본문 링크로만)", src="route L79-82")

    g.page("contact", r"/pages/contact", ["/pages/contact"], layout="main", title="Contact 폼", src="route L83-85")
    g.t("contact", "button", r"Send", "contact", kind="submit", irreversible=True,
        note="action 없는 GET 폼(칸에 name 없음) → 같은 화면 다시 열림. 메시지 보내기라 되돌릴 수 없는 행동으로 둠",
        src_ref="L84-85")

    g.page("register", r"/account/register", ["/account/register"], layout="main", title="Create Account",
           src="route L86-89")
    g.t("register", "button", r"Create", "register", kind="submit", irreversible=True,
        note="action 없는 GET 폼 → 같은 화면. 계정 만들기", src_ref="L87-89")

    g.page("login", r"/account/login", ["/account/login"], layout="main", title="Log In", src="route L92-95")
    g.t("login", "button", r"Sign In", "login", kind="submit", irreversible=True,
        note="action 없는 GET 폼 → 같은 화면. 로그인 시도", src_ref="L93-94")

    g.page("cart", r"/cart", ["/cart"], layout="main", title="Cart (빈 장바구니, UI에서 링크 없음)", src="route L90-91")
    g.t("cart", "link", r"Continue shopping", "collection", src_ref="L91 /collections/all")

    g.page("blog", r"/blogs/news", ["/blogs/news"], layout="main", title="Blog 목록(News)", src="route L96-99")
    g.t("blog", "link", r"Hello|World|Again", "blog_post", collection=True, note="글 3개", src_ref="L97-98")

    g.page("blog_post", r"/blogs/news/\d+-[a-z]+", ["/blogs/news/123-hello", "/blogs/news/456-world", "/blogs/news/789-again"],
           layout="main", title="Blog 글 + 댓글 폼", src="route L100-104")
    g.t("blog_post", "button", r"Post comment", "blog_post", kind="submit", irreversible=True,
        note="action 없는 GET 폼 → 같은 글 다시 열림. 댓글 쓰기", src_ref="L103-104")

    # 'My Cart (n)' = href="#" → 같은 화면(layout 전이는 도착이 고정이라 상태마다 적음)
    for sid in list(g.states):
        g.t(sid, "link", r"My Cart \(\d+\)", sid, note="href='#' → 같은 화면", src_ref="L32")
    return g
