"""라벨/검색 평가 공용: 지도 적재, 정답(goal) 풀기, 질의 세트, 순위 지표 + 부트스트랩 신뢰구간.

정답은 queries.jsonl에 ID가 아니라 (url_template, ui_key) / (role, name[, url, ui])로 적혀 있다(지도를 다시 빌드해도
그대로 쓰려고). 여기서 지도에 맞춰 서버와 같은 목표 키 (goal_state, goal_action)로 바꾼다(store._goal_of 규칙).
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import numpy as np

from axis.build._paths import ROOT, models as M
from axis.serve import store

HERE = Path(__file__).resolve().parent
# 라벨/검색 숫자(docs/labeler.md)를 잰 지도 버전으로 고정한다. ACTIVE를 따라가면 builder-v01 병합 뒤 rev3 지도로
# 바뀌어 LLM 입력(사실)이 달라지고, 커밋된 캐시가 안 맞아 서버를 다시 부르고 숫자도 달라진다(docs/review-1.md).
SITES = {"mini-admin": ("maps/mini-admin", "axis/label/specs/mini-admin.json", "mini-admin-20261029-d00a70"),
         "govuk-demo": ("maps/govuk-demo", "axis/label/specs/govuk-demo.json", "govuk-20261029-fab69f")}
D_UI = "o=;e=;s="


def load_gv(site: str) -> M.GraphVersion:
    return M.load_version(ROOT / SITES[site][0] / SITES[site][2])


def with_labels(gv: M.GraphVersion, metas: list[M.LabelSetMeta], labels: list[M.Label]) -> M.GraphVersion:
    """같은 지도에 라벨만 바꿔 끼운 복사본(파일은 안 건드림)."""
    return dataclasses.replace(gv, labels=list(labels), label_sets={m.label_set: m for m in metas})


def only_sets(gv: M.GraphVersion, names: list[str]) -> M.GraphVersion:
    return with_labels(gv, [gv.label_sets[n] for n in names], [l for l in gv.labels if l.label_set in names])


def resolve_gold(gv: M.GraphVersion, gold: list[dict]) -> set[tuple]:
    """gold 항목 -> {(goal_state, goal_action)}. 지도에 없는 항목이면 KeyError(질의 세트 오류를 바로 드러냄)."""
    keys: set[tuple] = set()
    for g in gold:
        if "role" not in g:
            sids = [s.state_id for s in gv.state_list if s.url_template == g["url"] and s.ui.key() == g.get("ui", D_UI)]
            if not sids:
                raise KeyError(f"gold 상태 없음: {g}")
            keys |= {(sid, None) for sid in sids}
            continue
        hit = False
        for a in gv.action_list:
            if not a.locator or a.locator.role != g["role"] or a.locator.name != g["name"]:
                continue
            if "url" in g:
                s = gv.states[a.src_state]
                if s.url_template != g["url"] or s.ui.key() != g.get("ui", D_UI):
                    continue
            keys.add(store._goal_of(gv, a.action_id))
            hit = True
        if not hit:
            raise KeyError(f"gold 행동 없음: {g}")
    return keys


def load_queries(kind: str | None = None) -> list[dict]:
    rows = [json.loads(l) for l in (HERE / "queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return [r for r in rows if kind is None or r["kind"] == kind]


def manual_gold_queries(site: str) -> list[dict]:
    """(a) 수동 capability 라벨 문장을 질의로, 그 라벨의 목표를 정답으로."""
    gv = load_gv(site)
    out = []
    for lb in gv.labels:
        if gv.label_sets[lb.label_set].producer != "manual" or lb.kind != "capability":
            continue
        key = store._goal_of(gv, lb.action_id) if lb.action_id else (lb.state_id, None)
        out.append({"id": f"{site}/{lb.label_id}", "site": site, "kind": "manual", "style": "manual", "q": lb.text,
                    "gold_keys": {key}})
    return out


def rank_of(cands: list[tuple], gold: set[tuple]) -> int | None:
    """후보 목표 키 목록에서 첫 정답의 순위(1부터). 없으면 None."""
    for i, c in enumerate(cands):
        if c in gold:
            return i + 1
    return None


def metrics(ranks: list[int | None], neg_top: list[bool] | None = None, seed: int = 0, n_boot: int = 2000) -> dict:
    """top1/top3/MRR(+95% 부트스트랩 구간). neg_top = 부정 질의마다 '후보를 냈나'(낮을수록 좋음)."""
    r = np.array([0 if x is None else x for x in ranks])
    t1, t3 = (r == 1).astype(float), ((r >= 1) & (r <= 3)).astype(float)
    rr = np.where(r > 0, 1.0 / np.maximum(r, 1), 0.0)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(r), size=(n_boot, len(r))) if len(r) else None

    def ci(v):
        if idx is None:
            return [None, None]
        b = v[idx].mean(axis=1)
        return [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]
    out = {"n": len(r), "top1": round(float(t1.mean()), 3) if len(r) else None, "top1_ci": ci(t1),
           "top3": round(float(t3.mean()), 3) if len(r) else None, "top3_ci": ci(t3),
           "mrr": round(float(rr.mean()), 3) if len(r) else None, "mrr_ci": ci(rr)}
    if neg_top is not None:
        v = np.array(neg_top, dtype=float)
        out["neg_n"] = len(v)
        out["neg_false_hit"] = round(float(v.mean()), 3) if len(v) else None
    return out


def paired_diff(ranks_a: list, ranks_b: list, metric: str = "top1", seed: int = 0, n_boot: int = 2000) -> dict:
    """같은 질의에서 A-B 차이의 부트스트랩 95% 구간(짝지은 재표집)."""
    def v(rs):
        r = np.array([0 if x is None else x for x in rs])
        if metric == "top1":
            return (r == 1).astype(float)
        if metric == "top3":
            return ((r >= 1) & (r <= 3)).astype(float)
        return np.where(r > 0, 1.0 / np.maximum(r, 1), 0.0)
    a, b = v(ranks_a), v(ranks_b)
    d = a - b
    idx = np.random.default_rng(seed).integers(0, len(d), size=(n_boot, len(d)))
    bs = d[idx].mean(axis=1)
    return {"diff": round(float(d.mean()), 3), "ci": [round(float(np.percentile(bs, 2.5)), 3),
                                                    round(float(np.percentile(bs, 97.5)), 3)]}
