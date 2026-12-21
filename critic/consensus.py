# -*- coding: utf-8 -*-
"""Адаптивное голосование с ранней остановкой (DECISIONS D-20, предупреждение D-27)."""

from collections import Counter, defaultdict

from .judge import judge_once


def _key(it):
    return (it["facet"], it["axis"])


def run_adaptive(provider, model, labels, facets, text,
                 min_runs=2, max_runs=5, temperature=0.0,
                 judge_fn=None, norm_text=None, few_shot=""):
    """Возвращает (items, meta). Остановка — два подряд одинаковых набора ярлыков."""
    if judge_fn is None:
        judge_fn = lambda: judge_once(provider, model, labels, facets, text,  # noqa: E731
                                      temperature=temperature, norm_text=norm_text,
                                      few_shot=few_shot)
    runs, prev = [], None
    while len(runs) < max_runs:
        items = judge_fn()
        runs.append(items)
        sig = {_key(i): i["value"] for i in items}
        if prev is not None and sig == prev and len(runs) >= min_runs:
            break
        prev = sig

    vals = defaultdict(list)
    evs = defaultdict(list)
    for items in runs:
        for it in items:
            vals[_key(it)].append(it["value"])
            evs[_key(it)].append(it.get("evidence", ""))

    out = []
    for (facet, axis), vs in vals.items():
        v, n = Counter(vs).most_common(1)[0]
        conf = "high" if n / len(runs) >= 0.6 else "low"
        # улика — первая непустая для мажоритарного значения
        ev = ""
        for items in runs:
            for it in items:
                if _key(it) == (facet, axis) and it["value"] == v and it.get("evidence"):
                    ev = it["evidence"]
                    break
            if ev:
                break
        out.append({"facet": facet, "axis": axis, "value": v,
                    "confidence": conf, "evidence": ev})

    meta = {"runs": len(runs), "maxed": len(runs) >= max_runs}
    return out, meta
