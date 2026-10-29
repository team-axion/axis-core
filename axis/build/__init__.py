"""AXIS 빌더 v0 (클릭 BFS → axis-graph/1 지도). 문서: docs/builder.md

    python -m axis.build --url <start_url> --site <site_id> --out <maps_root> [--depth 2] ...
    python -m axis.build.replay <version_dir> --site-url <url> --sample N

관측은 observer/observer.js(page.evaluate) 하나만 쓴다. CDP / page.accessibility / get_by_role 안 씀.
"""
from .build import BuildResult, abuild_graph, build_graph

__all__ = ["BuildResult", "abuild_graph", "build_graph"]
