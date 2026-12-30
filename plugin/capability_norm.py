"""跨量纲归一：把各榜单原始分（0-100 / Elo / 百分位）换算成候选池内百分位（0-100）。"""

from __future__ import annotations

from typing import Any


def percentile_scores(scores_by_model: dict[str, dict[str, float | None]]) -> dict[str, dict[str, float | None]]:
    models = list(scores_by_model)
    dims: set[str] = set()
    for row in scores_by_model.values():
        for k, v in (row or {}).items():
            if v is not None:
                dims.add(k)
    out: dict[str, dict[str, float | None]] = {m: {} for m in models}
    for dim in dims:
        vals = sorted((float(scores_by_model[m][dim]), m) for m in models
                      if (scores_by_model.get(m) or {}).get(dim) is not None)
        n = len(vals)
        rank: dict[str, float] = {}
        i = 0
        while i < n:
            j = i
            while j + 1 < n and vals[j + 1][0] == vals[i][0]:
                j += 1
            avg_rank = (i + 1 + j + 1) / 2.0
            for t in range(i, j + 1):
                rank[vals[t][1]] = avg_rank
            i = j + 1
        for m in models:
            if (scores_by_model.get(m) or {}).get(dim) is None:
                out[m][dim] = None
            elif n == 1:
                out[m][dim] = 100.0
            else:
                out[m][dim] = round((rank[m] - 1) / (n - 1) * 100.0, 1)
    return out
