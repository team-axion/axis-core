"""작은 통계 함수(외부 의존 없음): Wilson 95% 구간, McNemar exact, 백분위, 과제 단위 cluster 검정."""
from __future__ import annotations

import math
import random


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float, float]:
    """-> (비율, 하한, 상한). n=0이면 (nan, 0, 1)."""
    if n == 0:
        return float("nan"), 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def mcnemar_exact(b: int, c: int) -> float:
    """짝지은 성공/실패에서 b = A만 성공, c = B만 성공. 양측 exact binomial p."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def percentile(xs: list[float], q: float) -> float | None:
    """선형 보간 백분위(numpy 기본과 같음). 비어 있으면 None."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    pos = (len(xs) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def cluster_test(a: dict, b: dict, seed: int = 0, n_perm: int = 20000, n_boot: int = 5000) -> dict:
    """과제 단위 짝 검정(리뷰 2 §2.2). a, b = {(과제, 변형): 0/1}. 두 쪽에 다 있는 키만 쓴다.
    과제마다 (a 평균 - b 평균)을 내고, 그 평균 차이의 sign-flip permutation 양측 p(n_perm)와
    과제를 다시 뽑는 cluster bootstrap 95% 구간(n_boot, 백분위 2.5/97.5). 같은 과제의 변형끼리 상관을 과제 묶음으로 처리한다.
    -> {diff, lo, hi, p, n_tasks, n_pairs} (diff/lo/hi는 비율, 예: -0.114)"""
    keys = sorted(set(a) & set(b))
    by_task: dict = {}
    for k in keys:
        by_task.setdefault(k[0], []).append(float(a[k]) - float(b[k]))
    diffs = [sum(v) / len(v) for _, v in sorted(by_task.items())]
    n = len(diffs)
    if not n:
        return {"diff": float("nan"), "lo": float("nan"), "hi": float("nan"), "p": 1.0, "n_tasks": 0, "n_pairs": 0}
    obs = sum(diffs) / n
    rp = random.Random(seed)
    hit = sum(abs(sum(d * rp.choice((1, -1)) for d in diffs) / n) >= abs(obs) - 1e-12 for _ in range(n_perm))
    rb = random.Random(seed)
    boot = sorted(sum(rb.choice(diffs) for _ in diffs) / n for _ in range(n_boot))
    return {"diff": obs, "lo": boot[int(0.025 * n_boot)], "hi": boot[int(0.975 * n_boot) - 1], "p": hit / n_perm,
            "n_tasks": n, "n_pairs": len(keys)}


def fmt_cluster(c: dict) -> str:
    """'-11.4%p [-25.1, +2.3], p=0.14 (과제 35)'"""
    if not c["n_tasks"]:
        return "-"
    p = "<0.0001" if c["p"] < 1e-4 else f"{c['p']:.3g}"
    return f"{c['diff'] * 100:+.1f}%p [{c['lo'] * 100:+.1f}, {c['hi'] * 100:+.1f}], p={p} (과제 {c['n_tasks']})"


if __name__ == "__main__":
    print(wilson(8, 10), mcnemar_exact(1, 9), percentile([1, 2, 3, 4], 50))
