"""페이지 로드와 raw AX tree 캡처.

raw 형식은 legacy/get_axtree.py와 같다 (CDP Accessibility.getFullAXTree 원본, 프레임별).
여기에 보조 필드를 더한다: childFrameId(Iframe 노드), ariaCurrent(DOM에서 읽은 aria-current),
canonical(<link rel=canonical>), status(HTTP 응답 코드).
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from .urls import site_of

CANONICAL_JS = "() => { const l = document.querySelector('link[rel~=\"canonical\" i]'); return l ? l.href : ''; }"
BLOCK = {"image", "media", "font"}


def collect_frames(frame_tree):
    f = frame_tree["frame"]
    out = [(f["id"], f.get("url", "") + f.get("urlFragment", ""))]
    for child in frame_tree.get("childFrames", []):
        out.extend(collect_frames(child))
    return out


async def link_iframe_owners(session, nodes):
    """role=Iframe 노드에 자식 프레임 id를 'childFrameId'로 (get_axtree.py와 동일)."""
    for n in nodes:
        if n.get("role", {}).get("value") != "Iframe" or "backendDOMNodeId" not in n:
            continue
        try:
            d = await session.send("DOM.describeNode", {"backendNodeId": n["backendDOMNodeId"]})
            if d["node"].get("frameId"):
                n["childFrameId"] = d["node"]["frameId"]
        except Exception:
            pass


async def link_aria_current(session, nodes):
    """CDP AX 속성에 없는 aria-current를 DOM에서 읽어 'ariaCurrent'로 (get_axtree.py와 동일)."""
    try:
        doc = (await session.send("DOM.getDocument", {"depth": -1, "pierce": True}))["root"]
    except Exception:
        return
    cur, stack = {}, [doc]
    while stack:
        d = stack.pop()
        a = d.get("attributes", [])
        for i in range(0, len(a) - 1, 2):
            if a[i] == "aria-current" and a[i + 1] not in ("", "false"):
                cur[d["backendNodeId"]] = a[i + 1]
        stack.extend(d.get("children", []))
        stack.extend(d.get("shadowRoots", []))
        if d.get("contentDocument"):
            stack.append(d["contentDocument"])
    for n in nodes:
        if n.get("backendDOMNodeId") in cur:
            n["ariaCurrent"] = cur[n["backendDOMNodeId"]]


async def load_page(page, url: str, timeout: int = 30000, idle: float = 3.0, wait: float = 0.3,
                    site: str | None = None) -> dict:
    """페이지를 열고 안정될 때까지 기다린다. 다른 사이트로 리다이렉트되면 offSite=True로 바로 반환."""
    resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    info = {"url": url, "finalUrl": page.url, "status": resp.status if resp else None}
    if site and site_of(page.url) != site:
        return {**info, "offSite": True}
    try:
        await page.wait_for_load_state("networkidle", timeout=idle * 1000)
    except Exception:
        pass                                           # 분석·광고 스크립트로 조용해지지 않아도 진행
    if wait:
        await asyncio.sleep(wait)
    info["finalUrl"] = page.url
    return info


async def capture_ax(context, page) -> dict:
    """열려 있는 페이지의 raw AX tree (get_axtree.py 형식 + canonical)."""
    cdp = await context.new_cdp_session(page)
    try:
        await cdp.send("Accessibility.enable")
        frames = []
        for fid, furl in collect_frames((await cdp.send("Page.getFrameTree"))["frameTree"]):
            try:
                nodes = (await cdp.send("Accessibility.getFullAXTree", {"frameId": fid}))["nodes"]
                frames.append({"frameId": fid, "url": furl, "nodes": nodes})
            except Exception:
                pass
        for f in page.frames[1:]:                      # 교차 출처 iframe
            try:
                fs = await context.new_cdp_session(f)
            except Exception:
                continue
            try:
                fid = (await fs.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
                if any(x["frameId"] == fid for x in frames):
                    continue
                await fs.send("Accessibility.enable")
                nodes = (await fs.send("Accessibility.getFullAXTree"))["nodes"]
                frames.append({"frameId": fid, "url": f.url, "oopif": True, "nodes": nodes})
                await link_iframe_owners(fs, nodes)
                await link_aria_current(fs, nodes)
            except Exception as e:
                frames.append({"frameId": f"oopif:{f.url}", "error": str(e)})
        for fr in frames:
            if "nodes" in fr and not fr.get("oopif"):
                await link_iframe_owners(cdp, fr["nodes"])
                await link_aria_current(cdp, fr["nodes"])
    finally:
        try:
            await cdp.detach()
        except Exception:
            pass
    try:
        canonical = await page.evaluate(CANONICAL_JS) or ""
    except Exception:
        canonical = ""
    return {"canonical": canonical, "title": await page.title(),
            "capturedAt": datetime.now(timezone.utc).isoformat(),
            "nodeCount": sum(len(f.get("nodes", [])) for f in frames), "frames": frames}


async def dump_page(context, url: str, wait: float = 0.3, timeout: int = 30000, idle: float = 3.0,
                    site: str | None = None) -> dict:
    page = await context.new_page()
    try:
        info = await load_page(page, url, timeout, idle, wait, site)
        if info.get("offSite"):
            return {**info, "canonical": "", "title": "", "nodeCount": 0, "frames": [],
                    "capturedAt": datetime.now(timezone.utc).isoformat()}
        return {**info, **await capture_ax(context, page)}
    finally:
        await page.close()


async def new_context(browser, block: bool, storage_state=None):
    ctx = await browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR",
                                    storage_state=storage_state)
    if block:
        async def route(r):
            if r.request.resource_type in BLOCK:
                await r.abort()
            else:
                await r.continue_()
        await ctx.route("**/*", route)
    return ctx


def slug(url: str) -> str:
    p = urlparse(url)
    s = (p.path.strip("/") or "index") + (("_" + p.query) if p.query else "")
    return re.sub(r"[^\w.-]+", "_", s)[:120]


def dump_url(url: str, wait: float = 0.3, timeout: int = 30000, idle: float = 3.0, headed: bool = False,
             block: bool = True) -> dict:
    """URL 하나의 raw AX tree (동기 편의 함수)."""
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=not headed)
            ctx = await new_context(browser, block)
            try:
                return await dump_page(ctx, url, wait, timeout, idle)
            finally:
                await browser.close()
    return asyncio.run(go())
