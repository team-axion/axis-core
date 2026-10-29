"""합성 쇼핑몰 사이트 — 테스트용 로컬 서버.

실제 sauce-demo(Shopify)에서 드러난 경우를 흉내 낸다:
  별칭 URL(canonical 있음·없음), 상품마다 다른 옵션·품절, /pages/* 정적 문서와 폼 페이지,
  /account/login·register(형제 2개), 다른 사이트로 리다이렉트되는 /admin(403), 장바구니 모달.
"""
from __future__ import annotations

import http.server
import os
import threading

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

# (이름, 가격, 옵션, 품절) — 실제 sauce-demo처럼 상품마다 옵션 유무·품절 여부가 다르다
PRODUCTS = {"grey-jacket": ("Grey jacket", 55, ["Size"], False),
            "noir-jacket": ("Noir jacket", 60, ["Color", "Size"], False),
            "striped-top": ("Striped top", 50, [], False),
            "white-sandals": ("White sandals", 35, [], True),
            "brown-shades": ("Brown shades", 20, [], True)}   # brown-shades는 canonical 없음
COLL = {"all": ("All products", list(PRODUCTS)), "sale": ("Sale", ["striped-top", "white-sandals", "brown-shades"])}


def layout(title, body, canonical=None, cart=0, drawer=False):
    can = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    dlg = ('<div role="dialog" aria-modal="true" aria-label="Your cart"><h2>Your cart</h2>'
           '<p>Grey jacket × 1</p><button>Check out</button><button>Close</button></div>') if drawer else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title} – Demo Shop</title>{can}</head>
<body><header>
<form role="search" action="/search"><input type="search" name="q" aria-label="Search"><button>Search</button></form>
<nav aria-label="Account"><a href="/account/login">Log In</a><a href="/account/register">Sign up</a></nav>
<a href="#">My Cart ({cart})</a><a href="/"><h1>Demo Shop</h1></a></header>
<nav aria-label="Main"><ul><li><a href="/">Home</a></li><li><a href="/collections/all">Catalog</a></li>
<li><a href="/blogs/news">Blog</a></li><li><a href="/pages/about-us">About Us</a></li></ul></nav>
<main>{body}</main>{dlg}
<footer><nav aria-label="Footer"><a href="/pages/about-us">About Us</a><a href="/pages/terms">Terms</a></nav>
<p>© 2026 Demo Shop</p><a href="https://example.org/">Powered by Example</a></footer></body></html>"""


def grid(slugs, prefix=""):
    return "<ul>" + "".join(f'<li><a href="{prefix}/products/{s}"><img alt="{PRODUCTS[s][0]}" src="x.png">'
                            f'{PRODUCTS[s][0]} £{PRODUCTS[s][1]}.00</a></li>' for s in slugs) + "</ul>"


def product(slug, origin, coll=None, **kw):
    name, price, opts, sold = PRODUCTS[slug]
    can = None if slug == "brown-shades" else f"{origin}/products/{slug}"
    crumbs = f'<nav aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/collections/{coll}">{COLL[coll][0]}</a></nav>' if coll and slug != "brown-shades" else ""
    body = f"""{crumbs}<h2>{name}</h2><p>£{price}.00</p>
{"".join(f"<label>{o} <select><option>A</option><option>B</option></select></label>" for o in opts)}
{"<button disabled>Sold Out</button><a href='/pages/contact'>Notify me</a>" if sold else
 "<label>Quantity <input type='number' value='1'></label><button>Add to Cart</button>"}
<p>Lovely {name.lower()} made from organic cotton.</p>"""
    return layout(name, body, can, **kw)


def route(path, origin):
    p = path.split("?")[0].rstrip("/") or "/"
    if p == "/":
        return layout("Home", "<h2>Featured</h2>" + grid(["grey-jacket", "noir-jacket", "striped-top"], "/collections/frontpage"),
                      f"{origin}/")
    if p.startswith("/collections/frontpage/products/"):
        return product(p.rsplit("/", 1)[1], origin)
    if p.startswith("/products/new-item"):          # 사이트맵에 없는 새 상품 (locate 테스트)
        PRODUCTS.setdefault("new-item", ("New item", 99, ["Color"], True))   # 옵션+품절 조합은 그래프에 없음
        return product("new-item", origin)
    if p.startswith("/products/"):
        s = p.rsplit("/", 1)[1]
        return product(s, origin, cart=1 if "drawer" in path else 0, drawer="drawer" in path) if s in PRODUCTS else None
    if p.startswith("/collections/"):
        parts = p.split("/")
        if len(parts) == 3 and parts[2] in COLL:
            t, slugs = COLL[parts[2]]
            body = (f'<h2>{t}</h2><label>Sort by <select><option>Featured</option><option>Price</option></select></label>'
                    + grid(slugs, p))
            return layout(t, body, f"{origin}{p}")
        if len(parts) == 5 and parts[3] == "products":
            return product(parts[4], origin, coll=parts[2])
    if p in ("/pages/about-us", "/pages/terms", "/pages/shipping"):
        t = p.rsplit("/", 1)[1].replace("-", " ").title()
        extra = "<p>See <a href='/pages/shipping'>shipping</a>.</p>" if "terms" in p else ""
        return layout(t, f"<h2>{t}</h2><p>{t} text paragraph one.</p><p>Paragraph two for {t}.</p>{extra}", f"{origin}{p}")
    if p == "/pages/contact":
        return layout("Contact", """<h2>Contact</h2><form><label>Name <input></label><label>Email <input type="email"></label>
<label>Message <textarea></textarea></label><button>Send</button></form>""", f"{origin}{p}")
    if p == "/account/register":
        return layout("Create Account", """<h2>Create Account</h2><form><label>First Name <input></label>
<label>Last Name <input></label><label>Email <input type="email"></label><label>Password <input type="password"></label>
<button>Create</button></form>""", f"{origin}/account/register")
    if p == "/cart":
        return layout("Cart", "<h2>Your cart</h2><p>Your cart is empty.</p><a href='/collections/all'>Continue shopping</a>", f"{origin}/cart")
    if p == "/account/login":
        return layout("Log In", """<h2>Log In</h2><form><label>Email <input type="email"></label>
<label>Password <input type="password"></label><button>Sign In</button></form><a href="/account/recover">Forgot your password?</a>""",
                      f"{origin}/account/login")
    if p == "/blogs/news":
        items = "".join(f'<article><h3><a href="/blogs/news/{i}-{t.lower()}">{t}</a></h3><p>Posted {d}</p></article>'
                        for i, t, d in [(123, "Hello", "Jan 3"), (456, "World", "Feb 9"), (789, "Again", "Mar 1")])
        return layout("News", "<h2>News</h2>" + items, f"{origin}/blogs/news")
    if p.startswith("/blogs/news/"):
        t = p.rsplit("-", 1)[1].title()
        return layout(t, f"""<article><h2>{t}</h2><p>Article body about {t}.</p></article>
<form aria-label="Leave a comment"><label>Name <input></label><label>Email <input type="email"></label>
<label>Comment <textarea></textarea></label><button>Post comment</button></form>""", f"{origin}{p}")
    return None


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        origin = f"http://{self.headers['Host']}"
        if self.path == "/admin":            # 다른 사이트(로그인 서비스)로 리다이렉트 → 403
            port = self.headers["Host"].rsplit(":", 1)[1]
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{port}/session-service/login?state=abc")
            self.end_headers()
            return
        if self.path.startswith("/session-service/"):
            self.send_response(403)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<title>잠시만 기다리십시오…</title>blocked".encode())
            return
        html = route(self.path, origin)
        self.send_response(200 if html else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((html or "<title>404</title>not found").encode())

    def log_message(self, *a):
        pass


SITE_PATHS = ["/", "/collections/all", "/collections/sale", "/pages/about-us", "/pages/terms", "/cart",
              "/pages/shipping", "/pages/contact", "/account/register", "/admin",
              "/account/login", "/blogs/news", "/blogs/news/123-hello", "/blogs/news/456-world",
              *[f"/products/{s}" for s in PRODUCTS],
              *[f"/collections/all/products/{s}" for s in PRODUCTS],
              "/collections/sale/products/brown-shades",
              *[f"/collections/frontpage/products/{s}" for s in ["grey-jacket", "noir-jacket", "striped-top"]]]


def serve():
    """서버를 띄우고 (server, origin)을 돌려준다. 끝나면 server.shutdown()."""
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
