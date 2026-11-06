#!/usr/bin/env python3
"""확인 + 묶음 슬롯 회귀(2026-11-07 graph-select 안전 구멍). 로컬 픽스처만(tests/fixtures/slot_site.py), LLM 0, 약 30초.

    python -m tests.test_confirm_slots

배경: S0+Gg가 riverside-lib 'Renew'(행마다 같은 이름, risk yes, 묶음 슬롯 renew_item)를 목표로 고르자, 스크립트 사용자가 확인 없이
누른 것으로 기록됐다(4 에피소드, POST 4). 실제로는 위젯이 확인 창을 띄웠지만 순서가 확인 창 -> 항목 고르기 -> 테두리였고
(1) 하네스가 고르기에서 confirmed를 잃었다, (2) 확인 창은 '목록에서 원하는 항목을 고르세요'만 보여 무엇을 확인하는지 몰랐다,
(3) 묶음 css가 첫 멤버 id(#renew-103)라 고르기 목록이 'Renew' 하나뿐이고 늘 첫 줄을 가리켰다(엉뚱한 책을 연장).

시험
  1 plan: 마지막 단계 행동 risk가 yes 또는 unknown(링크/탭 빼고)이면 confirm(슬롯 단계, 상태 단계를 지나 닿는 행동, 평가 지도 전부,
    unknown으로 바꾼 버튼. 같은 행동이 링크면 경고만)
  2 세션 view: 확인 전에는 step.locator 없음, 묶음 슬롯이면 이름 없는 slot_list만. 확인 뒤 locator
  3 위젯 e2e: 항목 먼저(줄 글자로 구분된 4개) -> 그 항목 이름이 든 확인 창 -> 확인 뒤 그 줄 '연장' 테두리(confirmed).
    확인 전 POST 0, 사용자가 누르면 고른 줄의 POST 하나. 고르기/확인 중 테두리 없음, 경고가 고른 줄 글자보다 먼저,
    확인 뒤 다른 줄로 바꾸면(/session/pick) 확인이 지워짐
  4 하네스: 옛 순서(확인 -> 고르기 -> 테두리)에서도 confirmed가 이어짐, 페이지 행동 뒤에는 안 이어짐
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.serve import store  # noqa: E402
from axis.serve.session import Sessions, view  # noqa: E402
from tests.fixtures import slot_site  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-confirm-slots-"))
SITE = "slot-site"
CTX: dict = {}
RESULTS: dict = {}
MAGIC = "연장 슬롯 시험"     # 이 요청이면 서버 검색이 묶음 슬롯 '연장'을 목표로 냄(검색이 아니라 확인 경로를 시험)


def build():
    srv, origin = slot_site.serve()
    try:
        res = build_graph(origin + "/", SITE, TMP / "maps", delay_ms=0, loads=2, depth=2, log=lambda *a: None)
    finally:
        srv.shutdown()
    assert not res.metrics["validator_errors"], res.metrics["validator_errors"][:3]
    assert not slot_site.dangerous_hits(srv), srv.hits      # 빌더는 '연장'을 안 누름
    (TMP / "maps" / SITE / "ACTIVE").write_text(Path(res.version_dir).name, encoding="utf-8")
    sm = store.load_site(TMP / "maps" / SITE)
    ext = [a for a in sm.gv.action_list if a.param_slot and a.param_slot.source == "collection_item"
           and a.risk.irreversible == "yes"]
    assert len(ext) == 1 and ext[0].locator.name is None and ext[0].locator.name_match == "slot", ext
    CTX["sm"], CTX["ext"] = sm, ext[0].action_id


# ───────── 1 plan ─────────
def final_confirm_ok(sm, gs, ga) -> tuple[bool, dict]:
    p = store.make_plan(sm, sm.entry, {"state_id": gs, "action_id": ga})
    if p is None or not p["steps"]:
        return True, {}
    last = p["steps"][-1]
    exempt = last["irreversible"] == "unknown" and (last["locator"] or {}).get("role") in ("link", "tab")
    return (last["confirm"] or last["irreversible"] == "no" or exempt), last


def test_1_plan_rule():
    sm, ext = CTX["sm"], CTX["ext"]
    p = store.make_plan(sm, sm.entry, {"action_id": ext})
    kinds = [(s["kind"], s["irreversible"], s["confirm"], (s["locator"] or {}).get("name_match")) for s in p["steps"]]
    assert kinds[-1] == ("click", "yes", True, "slot") and not any(k[2] for k in kinds[:-1]), kinds
    # 평가 지도 전부: risk가 no가 아닌 행동을 목표로 하면 마지막 단계는 반드시 확인
    checked, bad = 0, []
    for d in [TMP / "maps" / SITE] + [ROOT / "eval" / "maps" / s for s in ("riverside-lib", "saesol-gov", "shop-site", "mini-admin-ko")] \
            + [ROOT / "maps" / "mini-admin"]:
        if not (d / "ACTIVE").exists():
            continue
        m = sm if d.name == SITE else store.load_site(d)
        for a in m.gv.action_list:
            if a.risk.irreversible == "no" or a.kind in ("type", "select"):
                continue
            ok, last = final_confirm_ok(m, None, a.action_id)
            checked += 1
            if not ok:
                bad.append((d.name, a.action_id, last.get("irreversible")))
    assert checked > 20 and not bad, (checked, bad[:5])
    # unknown(예산으로 안 누름, 결과 모름)으로 바꾼 행동도 마지막이면 확인. 예전 규칙은 경고만 줬다
    m2 = store.load_site(TMP / "maps" / SITE)
    link = next(a for a in m2.gv.action_list if a.locator and a.locator.name == "공지" and a.src_state == m2.entry)
    link.risk.irreversible, link.dst_state, link.dst_unknown_reason = "unknown", None, "not_executed_budget"
    p2 = store.make_plan(m2, m2.entry, {"action_id": link.action_id})
    last = p2["steps"][-1]
    assert not last["confirm"] and last["warning"], last          # 링크(GET 이동)는 결과를 몰라도 경고만
    link.locator.role = "button"                                   # 같은 행동이 버튼이면 확인
    last = store.make_plan(m2, m2.entry, {"action_id": link.action_id})["steps"][-1]
    assert last["confirm"] and last["final_risk"] == "unknown" and last["warning"], last
    # 중간 단계는 그대로(링크 '내 서재'는 확인 안 함)
    assert not p["steps"][0]["confirm"]
    RESULTS["plan"] = {"checked_goal_actions": checked, "bad": len(bad), "slot_steps": kinds}


# ───────── 2 세션 view ─────────
def test_2_session_view():
    sm, ext = CTX["sm"], CTX["ext"]
    plan = store.make_plan(sm, sm.entry, {"action_id": ext})
    ss = Sessions(key=b"k" * 32)
    g, _ = ss.create(site=SITE, query="q", lang="ko", result={}, plan=plan)
    g.phase, g.pos = "guide", len(plan["steps"]) - 1
    v = view(ss, g)
    assert v["phase"] == "confirm" and v["step"]["locator"] is None and v["nonce"], v
    assert v["slot_list"]["name_match"] == "slot" and v["slot_list"].get("name") is None, v.get("slot_list")
    assert ss.confirm(g, v["nonce"])
    v2 = view(ss, g)
    assert v2["phase"] == "guide" and v2["step"]["locator"]["name_match"] == "slot" and "slot_list" not in v2, v2
    g.pos = 0
    assert "slot_list" not in view(ss, g)      # 확인이 필요 없는 단계에는 없음
    RESULTS["session"] = {"before_confirm_locator": None, "slot_list": True}


# ───────── 3 위젯 e2e ─────────
class MiniEnv:
    """MapWidget이 쓰는 만큼만: AXIS 서버 호출(call)."""

    def __init__(self, server_url: str):
        self.server_url = server_url

    def call(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.server_url + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())


def start_server():
    import uvicorn

    from axis.serve.app import create_app
    from eval.env import free_port
    sm, ext = CTX["sm"], CTX["ext"]
    orig = store.search_goals

    def fake(smx, query, k=5, cfg=None, st=None):
        if query == MAGIC:
            return [{"goal": {"state_id": None, "action_id": ext}, "score": 1.0, "text": "책 반납일 연장하기", "matched": "연장",
                     "source": "label", "label_id": None, "label_set": None, "state_title": "내 서재"}]
        return orig(smx, query, k, cfg, st)
    store.search_goals = fake
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(TMP / "maps", TMP / "axis.db"), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}", orig


def test_3_widget_pick_then_confirm():
    from playwright.sync_api import sync_playwright

    from eval.executor import identify
    from eval.systems.map_widget import W, MapWidget
    srv, origin = slot_site.serve()
    server, url, orig = start_server()
    pw = sync_playwright().start()
    br = pw.chromium.launch()
    out = {}
    try:
        sysm = MapWidget(MiniEnv(url))
        seen = []
        send = sysm._send
        sysm._send = lambda p, b: (lambda r: (seen.append((p, r)), r)[1])(send(p, b))
        ctx = br.new_context(viewport={"width": 1280, "height": 900})
        sysm.setup(ctx, SITE)
        page = ctx.new_page()
        page.goto(origin + "/")
        t = sysm.begin(page, MAGIC)
        el = identify(page, t.rect)
        assert t.kind == "highlight" and el["name"] == "내 서재" and not t.confirmed, (t.kind, el)
        page.mouse.click(t.rect[0] + t.rect[2] / 2, t.rect[1] + t.rect[3] / 2)
        t = sysm.after_action(page, {"kind": "click"})
        # 항목 먼저: 같은 이름 '연장' 4개가 줄 글자(책 이름)로 구분돼 보임, 확인 창은 아직 안 보임
        assert t.kind == "pick", (t.kind, t.note)
        items = sysm.pick_items(page)
        out["items"] = items
        assert len(items) == 4 and all(any(b[1] in n for n in items) for b in slot_site.LOANS), items
        assert page.evaluate(f"() => {W}.shadowRoot.querySelector('.dialog').hidden")
        no_ring = f"() => !{W}.hasAttribute('data-hl')"
        assert page.evaluate(no_ring), "ring drawn during pick"          # 고르는 동안 테두리 없음
        i = next(k for k, n in enumerate(items) if "빵 굽는 아침" in n)
        t = sysm.pick(page, i)
        assert t.kind == "confirm", t.kind
        dlg = page.evaluate(f"() => {W}.shadowRoot.querySelector('.dialog').innerText")
        out["dialog"] = dlg
        assert "빵 굽는 아침" in dlg and "되돌릴 수 없" in dlg, dlg
        assert dlg.index("되돌릴 수 없어요") < dlg.index("빵 굽는 아침"), dlg   # 경고가 페이지 글자(고른 줄)보다 먼저
        assert page.evaluate(no_ring), "ring drawn during confirm"
        # 확인 전에 서버가 그 단계 locator를 준 적 없음, 위험 요청 0
        pos_last = None
        for p, r in seen:
            if isinstance(r, dict) and r.get("phase") == "confirm":
                pos_last = r["pos"]
                assert r["step"]["locator"] is None and r.get("slot_list"), r
                assert set(r["slot_list"]) == {"role", "within", "frame_path", "css", "name_match"}, r["slot_list"]
        assert pos_last is not None and not slot_site.dangerous_hits(srv), srv.hits
        t = sysm.confirm(page)
        el = identify(page, t.rect)
        bb = page.locator("#ext-202").bounding_box()
        assert t.kind == "highlight" and t.confirmed and el["name"] == "연장", (t.kind, t.confirmed, el)
        assert abs(t.rect[0] - bb["x"]) < 2 and abs(t.rect[1] - bb["y"]) < 2, (t.rect, bb)    # 고른 줄의 버튼
        assert not slot_site.dangerous_hits(srv)
        page.mouse.click(t.rect[0] + t.rect[2] / 2, t.rect[1] + t.rect[3] / 2)    # 사용자가 확인 뒤 직접 누름
        page.wait_for_timeout(300)
        out["post"] = slot_site.dangerous_hits(srv)
        assert out["post"] == [("POST", "/api/loans/202/extend")], out["post"]
        ctx.close()
        # 두 번째 세션: 확인까지 간 뒤(누르지 않음) 다른 줄로 바꾸면 확인이 지워짐(확인은 고른 항목에 묶임)
        seen.clear()
        ctx = br.new_context(viewport={"width": 1280, "height": 900})
        sysm.setup(ctx, SITE)
        page = ctx.new_page()
        page.goto(origin + "/")
        t = sysm.begin(page, MAGIC)
        page.mouse.click(t.rect[0] + t.rect[2] / 2, t.rect[1] + t.rect[3] / 2)
        sysm.after_action(page, {"kind": "click"})
        sysm.pick(page, 1)
        t = sysm.confirm(page)
        assert t.kind == "highlight" and t.confirmed, t.kind
        env = sysm.env
        tok = next(r["token"] for p, r in seen if p == "/session" and isinstance(r, dict) and r.get("token"))
        st = env.call("/session/state", {"token": tok})
        assert st["phase"] == "guide" and st["picked"], st
        args = {"token": tok, "pos": st["pos"], "action_id": st["step"]["action_id"]}
        env.call("/session/pick", {**args, "name": next(iter(st["picked"].values()))})
        assert env.call("/session/state", {"token": tok})["phase"] == "guide"        # 같은 항목이면 그대로
        env.call("/session/pick", {**args, "name": items[0]})
        st2 = env.call("/session/state", {"token": tok})
        assert st2["phase"] == "confirm" and st2["step"]["locator"] is None, st2
        out["repick_drops_confirm"] = True
        assert slot_site.dangerous_hits(srv) == [("POST", "/api/loans/202/extend")]   # 두 번째 세션은 POST 없음
        ctx.close()
    finally:
        store.search_goals = orig
        br.close()
        pw.stop()
        server.should_exit = True
        srv.shutdown()
    RESULTS["widget"] = out


# ───────── 4 하네스 ─────────
def test_4_harness_carry():
    from eval.systems import Turn
    from eval.systems.map_widget import MapWidget
    m = MapWidget(None)
    m.confirmed_at = ("http://x/shelf", "1")
    t = m._carry(Turn("highlight", raw={"href": "http://x/shelf", "pos": "1"}))
    assert t.confirmed
    t = m._carry(Turn("highlight", raw={"widget": {"href": "http://x/shelf", "pos": "2"}}))
    assert not t.confirmed                  # 다른 단계
    m.confirmed_at = None                   # after_action이 지움
    assert not m._carry(Turn("highlight", raw={"href": "http://x/shelf", "pos": "1"})).confirmed
    RESULTS["harness"] = "ok"


def main() -> int:
    tests = [test_1_plan_rule, test_2_session_view, test_3_widget_pick_then_confirm, test_4_harness_carry]
    t0 = time.time()
    ok = 0
    try:
        build()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print("FAIL build")
        return 1
    for t in tests:
        try:
            t()
            ok += 1
            print(f"PASS {t.__name__}")
        except Exception:  # noqa: BLE001
            print(f"FAIL {t.__name__}")
            traceback.print_exc()
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1)[:2000])
    print(f"{ok}/{len(tests)} passed in {time.time() - t0:.0f}s")
    return 0 if ok == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
