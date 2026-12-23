# -*- coding: utf-8 -*-
"""Адаптивное голосование с ранней остановкой (DECISIONS D-20, предупреждение D-27)."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from .judge import judge_once


def _key(it):
    return (it["facet"], it["axis"])


def run_adaptive(provider, model, labels, facets, text,
                 min_runs=2, max_runs=5, temperature=0.0,
                 judge_fn=None, norm_text=None, few_shot="",
                 parallel_first=2, similarity=0.9, progress=None, active_groups=None, hint=""):
    """Голосование судьи с ранней остановкой.

    Первые `parallel_first` прогонов идут **параллельно** (если нужен второй), затем —
    по одному. Остановка — когда последний прогон совпадает хотя бы на `similarity` с
    **накопленным большинством** уже сделанных прогонов (а не только с предыдущим): разовая
    «икота» модели тогда не гонит счёт до потолка (D-178).
    """
    if judge_fn is None:
        judge_fn = lambda: judge_once(provider, model, labels, facets, text,  # noqa: E731
                                      temperature=temperature, norm_text=norm_text,
                                      few_shot=few_shot, active_groups=active_groups, hint=hint)

    def note(msg):
        if progress:
            try:
                progress(msg)
            except Exception:
                pass

    def sig(items):
        return {_key(i): i["value"] for i in items}

    def close(a, b):
        """Похожи ли два прогона. Оси, где хотя бы один ответ «unclear» (неопределённо),
        не считаем расхождением; сравниваем только содержательные ярлыки."""
        if not a or not b:
            return False
        keys = set(a) | set(b)
        solid = [k for k in keys if a.get(k) not in (None, "unclear")
                 and b.get(k) not in (None, "unclear")]
        if not solid:
            return False
        same = sum(1 for k in solid if a.get(k) == b.get(k))
        return (same / len(solid)) >= similarity

    def maj(sigs):
        """Накопленное большинство по осям (значение, чаще всего встречавшееся)."""
        acc = defaultdict(list)
        for s in sigs:
            for k, v in s.items():
                acc[k].append(v)
        return {k: Counter(vs).most_common(1)[0][0] for k, vs in acc.items()}

    runs = []
    n0 = max(1, min(int(parallel_first or 1), int(max_runs)))
    if n0 > 1:
        note(f"судья: {n0} прогона параллельно")
        with ThreadPoolExecutor(max_workers=n0) as ex:
            for items in ex.map(lambda _i: judge_fn(), range(n0)):
                runs.append(items)
    else:
        note("судья: 1 прогон")
        runs.append(judge_fn())

    sigs = [sig(r) for r in runs]
    while len(runs) < max_runs:
        if len(runs) >= min_runs and close(sigs[-1], maj(sigs)):
            break
        note(f"судья: прогон {len(runs) + 1}/{max_runs}")
        runs.append(judge_fn())
        sigs.append(sig(runs[-1]))

    vals = defaultdict(list)
    evs = defaultdict(list)
    for items in runs:
        for it in items:
            vals[_key(it)].append(it["value"])
            evs[_key(it)].append(it.get("evidence", ""))

    out = []
    for (facet, axis), vs in vals.items():
        v, n = Counter(vs).most_common(1)[0]
        ev, unproven = "", False
        for items in runs:
            for it in items:
                if _key(it) == (facet, axis) and it["value"] == v:
                    unproven = unproven or it.get("unproven", False)
                    ev = ev or it.get("evidence") or ""
        conf = "high" if n / len(runs) >= 0.6 and (ev or not unproven) else "low"
        out.append({"facet": facet, "axis": axis, "value": v,
                    "confidence": conf, "evidence": ev})

    meta = {"runs": len(runs), "maxed": len(runs) >= max_runs}
    return out, meta
