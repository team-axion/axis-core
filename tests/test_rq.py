"""RQ1 개선 / RQ2 노이즈 / 한국어 UI 판 도구 테스트 (브라우저·LLM 없음, 몇 초).

    python -m tests.test_rq
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from eval import variants as V  # noqa: E402

RESULTS = []


def case(fn):
    try:
        fn()
        RESULTS.append((fn.__name__, "PASS", ""))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((fn.__name__, "FAIL", repr(e)[:300]))
    return fn


def _gv(site="mini-admin"):
    return M.load_version(M.resolve_active(V.MAP_DIRS[site]))


@case
def noise_deterministic_and_valid():
    """같은 seed면 같은 결과, 모든 노이즈 지도가 검증 오류 0(행동/라벨/requires/reverse 참조가 안 깨짐)."""
    for site in ("mini-admin", "shop-site"):
        gv = _gv(site)
        for kind, fn in V.TRANSFORMS.items():
            for rate in (0.1, 0.5):
                a, b = fn(gv, rate, 3), fn(gv, rate, 3)
                assert [x.action_id for x in a[1]] == [x.action_id for x in b[1]], (site, kind)
                assert [x.label_id for x in a[2]] == [x.label_id for x in b[2]], (site, kind)
                with tempfile.TemporaryDirectory() as d:
                    vdir = V._write(gv, Path(d) / site, *a[:3], {"kind": kind, "rate": rate, "seed": 3})
                    g2 = M.load_version(vdir)
                    rep = M.validate(g2)
                    assert not rep.errors, (site, kind, rate, rep.errors[:3])
                    assert g2.manifest.builder.method == "noise-injected"
                    assert g2.manifest.builder.config["noise"]["kind"] == kind
                    assert "risk_patterns" in g2.manifest.builder.config or "from_rev" in g2.manifest.builder.config


@case
def noise_amounts():
    gv = _gv()
    s, a, l, info = V.edge_drop(gv, 0.25, 0)
    assert info["dropped_actions"] == round(info["of"] * 0.25) and len(a) == len(gv.action_list) - info["dropped_actions"]
    s, a, l, info = V.label_drop(gv, 1.0, 0)
    assert not [x for x in l if x.label_set == V.MANUAL] and info["dropped_labels"] == info["of"] > 0
    s, a, l, info = V.state_merge(gv, 0.25, 0)
    assert len(s) == len(gv.state_list) - info["merged_states"] and info["merged_states"] == round(info["of"] * 0.25)
    entry = next(x.state_id for x in gv.state_list if x.entry)
    assert entry in {x.state_id for x in s}
    sids = {x.state_id for x in s}
    assert all(x.src_state in sids and (x.dst_state is None or x.dst_state in sids) for x in a)


@case
def ko_fixture_translate():
    from tests.fixtures.mini_admin_ko import translate
    html = ('<html lang="en"><title>Order 1003 - Mini Admin</title><a href="/orders">Orders</a>'
            '<button id="del">Delete</button><input aria-label="Search orders" placeholder="Order or product">'
            '<li><a href="/orders/2003">Order 2003 - Widget</a></li><script>const x = "Orders";</script><p>Hinge x 1</p>')
    out = translate(html)
    for want in ('<html lang="ko">', "<title>주문 1003 - 미니 관리자</title>", ">주문</a>", ">삭제</button>",
                 'aria-label="주문 검색"', 'placeholder="주문 번호 또는 상품"', ">주문 2003 - 위젯</a>",
                 'const x = "Orders";', ">경첩 1개</p>", 'href="/orders"'):
        assert want in out, (want, out)


@case
def ko_task_conversion():
    from eval.ko_tasks import tr_regex, tr_spec, tr_task, tr_ui_key
    assert tr_regex("^Orders$") == "^주문$"
    assert tr_regex("^Order \\d+ - ") == "^주문 \\d+ - "
    assert tr_regex("^Search orders$") == "^주문 검색$"
    assert tr_regex("^(Delete|Confirm cancel)$") == "^(삭제|취소 확정)$"
    assert tr_regex("^2$") == "^2$"
    assert tr_ui_key("o=menu:Account;e=button:Account;s=tab:Overview") == "o=menu:계정;e=button:계정;s=tab:개요"
    t = tr_task({"id": "ma15", "site": "mini-admin", "split": "test", "request": "q", "goal": {"type": "action", "url": "^/orders/\\d+$",
                 "role": "button", "name": "^Confirm cancel$"}, "routes": [[{"role": "link", "name": "^Orders$"}]],
                 "pick": "^Order 1003$", "map_goal": [{"url_template": "/orders/*", "ui_key": "o=;e=;s=",
                                                       "action": {"role": "button", "name": "Confirm cancel"}}]})
    assert (t["id"], t["site"], t["split"], t["goal"]["name"], t["pick"]) == ("mk15", "mini-admin-ko", "extra", "^취소 확정$", "^주문 1003$")
    assert t["map_goal"][0]["action"]["name"] == "취소 확정" and t["request"] == "q"
    sp = tr_spec({"label_set": "x", "notes": "", "states": [{"url_template": "/", "ui_key": "o=;e=;s=tab:Overview", "labels": ["대시보드 보기"],
                                                           "actions": [{"role": "button", "name": "Open filters", "hint": "'Open filters' 버튼"}]}]})
    st = sp["states"][0]
    assert st["ui_key"] == "o=;e=;s=tab:개요" and st["labels"] == ["대시보드 보기"]
    assert st["actions"][0]["name"] == "필터 열기" and st["actions"][0]["hint"] == "'필터 열기' 버튼"


@case
def stale_affected_rules():
    from eval import tasks as T
    from eval.rq2 import affected
    ts = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl"])}
    assert affected(ts["ma01"], "rename") and affected(ts["ma01"], "shift") and affected(ts["ma01"], "drop_orders")
    assert affected(ts["ma16"], "rename")                 # Delete -> Delete order
    assert not affected(ts["ma03"], "rename")             # Settings는 그대로
    assert not affected(ts["ma18"], "shift")              # Archive는 shift에서 안 바뀜
    for tid in ("ma09", "ma11", "ma18"):                  # 시작 화면이 /orders, /orders/* -> drop_orders에서 404 (리뷰 지적)
        assert ts[tid]["start"].startswith("/orders") and affected(ts[tid], "drop_orders"), tid
    assert not any(affected(t, m) for t in ts.values() if t["expected"] == "unreachable" for m in ("rename", "shift", "drop_orders"))


@case
def server_default_no_llm_cache():
    """서버 기본 검색 설정은 LLM 0회 + 디스크 캐시 없음(평가만 cache_dir를 켬)."""
    from axis.serve.search import SearchConfig
    c = SearchConfig()
    assert not c.uses_llm and c.cache_dir is None


if __name__ == "__main__":
    for name, st, msg in RESULTS:
        print(f"{st} {name} {msg}")
    fails = sum(st == "FAIL" for _, st, _ in RESULTS)
    print(f"{len(RESULTS) - fails}/{len(RESULTS)} passed")
    sys.exit(1 if fails else 0)
