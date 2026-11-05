"""작은 통계 함수(외부 의존 없음): Wilson 95% 구간, McNemar exact, 백분위."""
from __future__ import annotations

import math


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


if __name__ == "__main__":
    print(wilson(8, 10), mcnemar_exact(1, 9), percentile([1, 2, 3, 4], 50))
