"""크롤 + AX 수집 (한 번 방문으로 링크와 AX tree를 함께 얻는다).

robots.txt·sitemap.xml로 시드를 잡고 같은 사이트 링크를 BFS로 따라간다.
페이지마다 DOM의 a[href]로 다음 방문 대상을 찾고(숨겨진 메뉴 링크 포함), raw AX tree를 저장한다.

결과
  out/raw/NNN_<path>.json  : raw AX tree (정상 응답·같은 사이트·최종 URL이 처음인 페이지만)
  out/graph.json           : 사이트맵 (networkx node-link 형식: 노드=페이지, 엣지=링크 role/name)
  out/index.json           : 방문 기록 (저장 파일, 건너뛴 이유)
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET

from .capture import capture_ax, load_page, new_context, slug
from .urls import Scope, crawlable, normalize

# 링크 요소에서 href와 접근성 이름(근사)을 뽑는 스크립트
EXTRACT_LINKS_JS = r"""
() => {
  const nameOf = (el) => {
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const t = by.split(/\s+/).map(id => document.getElementById(id)?.innerText || '').join(' ').trim();
      if (t) return t;
    }
    const al = el.getAttribute('aria-label');
    if (al && al.trim()) return al.trim();
    const txt = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (txt) return txt;
    const img = el.querySelector('img[alt]');
    if (img && img.alt.trim()) return img.alt.trim();
    return (el.getAttribute('title') || '').trim();
  };
  const out = [];
  for (const a of document.querySelectorAll('a[href], area[href]')) {
    const role = a.getAttribute('role') || 'link';
    const visible = a.getClientRects().length > 0 && getComputedStyle(a).visibility !== 'hidden';
    out.push({ href: a.href, name: nameOf(a).slice(0, 200), role, visible });
  }
  return out;
}
"""


@dataclass
class CrawlOptions:
    max_pages: int = 200
    max_depth: int = 3
    concurrency: int = 4
    idle: float = 3.0            # 네트워크가 조용해지길 기다리는 최대 초
    wait: float = 0.3            # 그 뒤 안정화 대기
    timeout: int = 30            # 페이지 로드 제한(초)
    delay: float = 0.0           # 탭별 페이지 사이 휴식
    include_subdomains: bool = False
    no_sitemap: bool = False
    ignore_robots: bool = False
    block: bool = True           # 이미지·폰트·미디어 차단
    storage_state: str | None = None
    headed: bool = False
    verbose: bool = True


# ───────────────────────── robots.txt / sitemap.xml ─────────────────────────
async def fetch_text(request, url: str, timeout_ms=10000) -> str | None:
    try:
        r = await request.get(url, timeout=timeout_ms)
        return await r.text() if r.ok else None
    except Exception:
        return None


async def load_robots(request, origin: str):
    rp = RobotFileParser()
    txt = await fetch_text(request, origin + "/robots.txt")
    rp.parse((txt or "").splitlines())
    return rp, (rp.site_maps() or [])


async def load_sitemap_urls(request, sitemap_urls, limit: int) -> list[str]:
    """sitemap.xml / sitemapindex를 따라가며 URL을 최대 limit개 수집."""
    found, queue, seen = [], list(sitemap_urls), set()
    while queue and len(found) < limit and len(seen) < 50:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        txt = await fetch_text(request, sm)
        if not txt:
            continue
        try:
            root = ET.fromstring(txt.encode())
        except ET.ParseError:
            continue
        tag = root.tag.split("}")[-1]
        locs = [e.text.strip() for e in root.iter() if e.tag.split("}")[-1] == "loc" and e.text]
        if tag == "sitemapindex":
            queue.extend(locs)
        else:
            found.extend(locs[: limit - len(found)])
    return found


# ───────────────────────── 크롤러 ─────────────────────────
class CrawlCollector:
    def __init__(self, start_url: str, out: Path, opt: CrawlOptions | None = None):
        self.o = opt or CrawlOptions()
        self.out = Path(out)
        (self.out / "raw").mkdir(parents=True, exist_ok=True)
        self.start = normalize(start_url if "://" in start_url else "https://" + start_url)
        if not self.start:
            raise ValueError(f"URL을 해석할 수 없습니다: {start_url}")
        self.scope = Scope(self.start, self.o.include_subdomains)
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}
        self.captured: set[str] = set()       # AX를 저장한 최종 URL (리다이렉트 중복 방지)
        self.queue: asyncio.Queue = asyncio.Queue()
        self.robots = None
        self.done = 0
        self.saved = 0
        self.index: list[dict] = []

    def allowed(self, url: str) -> bool:
        return self.o.ignore_robots or self.robots is None or self.robots.can_fetch("*", url)

    def enqueue(self, url, depth, via):
        if url in self.nodes or len(self.nodes) >= self.o.max_pages:
            return
        self.nodes[url] = {"id": url, "url": url, "depth": depth, "discovered_via": via, "visited": False}
        self.queue.put_nowait((url, depth))

    async def visit(self, ctx, url: str, depth: int) -> str:
        node = self.nodes[url]
        page = await ctx.new_page()
        try:
            info = await load_page(page, url, self.o.timeout * 1000, self.o.idle, self.o.wait,
                                   site=None if self.o.include_subdomains else self.scope.base)
            node.update(visited=True, status=info["status"], final_url=normalize(info["finalUrl"]) or info["finalUrl"])
            if info.get("offSite") or not self.scope(info["finalUrl"]):
                node["off_site"] = True
                self.index.append({"file": None, "url": url, "finalUrl": info["finalUrl"],
                                   "status": info["status"], "skipped": "off_site"})
                return f"건너뜀(다른 사이트 → {info['finalUrl'][:50]})"
            node["title"] = (await page.title()).strip()

            links = await page.evaluate(EXTRACT_LINKS_JS)
            out = 0
            for ln in links:
                tgt = normalize(urljoin(page.url, ln["href"]))
                if not tgt or tgt == url or not self.scope(tgt) or not crawlable(tgt):
                    continue
                key = (url, tgt, ln["name"])
                if key not in self.edges:
                    self.edges[key] = {"source": url, "target": tgt, "action": "click", "role": ln["role"],
                                       "name": ln["name"], "visible": ln["visible"]}
                    out += 1
                if depth < self.o.max_depth and self.allowed(tgt):
                    self.enqueue(tgt, depth + 1, "link")
            node["out_links"] = out

            st = info["status"] or 200
            if st >= 400:
                self.index.append({"file": None, "url": url, "status": st, "skipped": "status"})
                return f"{st} (오류 응답, AX 생략)"
            if node["final_url"] in self.captured:
                self.index.append({"file": None, "url": url, "finalUrl": info["finalUrl"],
                                   "status": st, "skipped": "duplicate_final_url"})
                return f"{st} (리다이렉트 중복, AX 생략)"
            self.captured.add(node["final_url"])
            raw = {**info, **await capture_ax(ctx, page)}
            self.saved += 1
            name = f"{self.saved:03d}_{slug(url)}.json"
            (self.out / "raw" / name).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            self.index.append({"file": name, "url": url, "finalUrl": raw["finalUrl"], "status": st,
                               "canonical": raw["canonical"], "nodes": raw["nodeCount"]})
            return f"{st} {raw['nodeCount']:5d} nodes"
        except Exception as e:
            node.update(visited=True, error=f"{type(e).__name__}: {str(e).splitlines()[0][:200]}")
            self.index.append({"file": None, "url": url, "error": node["error"]})
            return f"실패 {node['error'][:60]}"
        finally:
            await page.close()

    async def _worker(self, ctx):
        while True:
            url, depth = await self.queue.get()
            try:
                msg = await self.visit(ctx, url, depth)
                self.done += 1
                if self.o.verbose:
                    print(f"  [{self.done:>3}/{len(self.nodes):<3}] d{depth} {msg}  {url}", flush=True)
                if self.o.delay:
                    await asyncio.sleep(self.o.delay)
            finally:
                self.queue.task_done()

    async def run_async(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=not self.o.headed)
            ctx = await new_context(browser, block=self.o.block, storage_state=self.o.storage_state)
            origin = "{0.scheme}://{0.netloc}".format(urlparse(self.start))
            self.robots, robot_sitemaps = await load_robots(ctx.request, origin)
            self.enqueue(self.start, 0, "start")
            seeds = 0
            if not self.o.no_sitemap:
                for u in await load_sitemap_urls(ctx.request, robot_sitemaps or [origin + "/sitemap.xml"],
                                                 self.o.max_pages):
                    nu = normalize(u)
                    if nu and self.scope(nu) and crawlable(nu) and self.allowed(nu):
                        before = len(self.nodes)
                        self.enqueue(nu, 1, "sitemap.xml")
                        seeds += len(self.nodes) - before
            if self.o.verbose:
                print(f"  시작 {self.start}  (sitemap.xml 시드 {seeds}개, robots.txt "
                      f"{'무시' if self.o.ignore_robots else '준수'}, 탭 {self.o.concurrency}개)")
            workers = [asyncio.create_task(self._worker(ctx)) for _ in range(max(1, self.o.concurrency))]
            await self.queue.join()
            for w in workers:
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            await browser.close()
        return self.write_outputs()

    def run(self) -> dict:
        return asyncio.run(self.run_async())

    def write_outputs(self) -> dict:
        links, count = [], {}
        for e in self.edges.values():
            k = (e["source"], e["target"])
            links.append({**e, "key": count.get(k, 0)})
            count[k] = count.get(k, 0) + 1
        g = {"directed": True, "multigraph": True,
             "graph": {"start": self.start, "generated_at": datetime.now(timezone.utc).isoformat(),
                       "generator": "axis"},
             "nodes": list(self.nodes.values()), "links": links}
        (self.out / "graph.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "index.json").write_text(json.dumps(self.index, ensure_ascii=False, indent=1), encoding="utf-8")
        return g
