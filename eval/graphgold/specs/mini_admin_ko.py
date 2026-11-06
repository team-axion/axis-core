"""mini_admin 한국어 UI 판 정답 그래프. tests/fixtures/mini_admin_ko.py는 원본 HTML의 글자 노드와 aria-label만 바꾸고
URL/동작은 그대로라서(모듈 docstring), 손으로 적은 mini_admin 정답의 이름을 그 픽스처의 번역표(TEXT, ATTR, RULES)로 바꿔 만든다.
"""
from eval.graphgold.specs import mini_admin

REGEX = {r"Order \d+ - \w+": r"주문 \d+ - \S+", r"Order \d+": r"주문 \d+", r"[123]": r"[123]"}


def tr(name: str) -> str:
    from tests.fixtures.mini_admin_ko import ATTR, TEXT
    if name in REGEX:
        return REGEX[name]
    if name in TEXT:
        return TEXT[name]
    if name in ATTR:
        return ATTR[name]
    raise KeyError(name)


def tr_ui(item: str) -> str:
    role, _, nm = item.partition(":")
    return f"{role}:{tr(nm)}"


def build():
    g = mini_admin.build()
    g.site, g.version, g.fixture = "mini-admin-ko", "mini-admin-ko-g1", "tests/fixtures/mini_admin_ko.py"
    g.notes = "mini-admin-g1을 픽스처 번역표(mini_admin_ko.TEXT/ATTR/RULES)로 이름만 바꿈. 구조/도착은 mini-admin-g1과 같음."

    def tt(t):
        return {**t, "name": tr(t["name"]), "region": tr(t["region"]) if t.get("region") else None}

    g.layouts = {k: [tt(t) for t in v] for k, v in g.layouts.items()}
    g.own = {k: [tt(t) for t in v] for k, v in g.own.items()}
    for menus in g.chrome.values():
        for m in menus:
            m["trigger"] = (m["trigger"][0], tr(m["trigger"][1]))
            m["close"] = (m["close"][0], tr(m["close"][1])) if m["close"] else None
            m["items"] = [tt(t) for t in m["items"]]
            m["ui_add"] = {k: [tr_ui(x) for x in v] for k, v in m["ui_add"].items()}
    for s in g.states.values():
        s["ui"] = {k: [tr_ui(x) for x in v] for k, v in s["ui"].items()}
        s["hide"] = [tr(h) for h in s["hide"]]
    return g
