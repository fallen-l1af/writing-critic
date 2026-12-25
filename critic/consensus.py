# -*- coding: utf-8 -*-
"""Адаптивное голосование с ранней остановкой (DECISIONS D-20, предупреждение D-27)."""

from collections import Counter, defaultdict

from . import provider as prov
from .judge import judge_once


def _key(it):
    return (it["facet"], it["axis"])


def run_adaptive(provider, model, labels, facets, text,
                 min_runs=2, max_runs=5, temperature=0.0,
                 judge_fn=None, norm_text=None, few_shot="",
                 parallel_first=2, similarity=0.9, progress=None, active_groups=None, hint=""):
    """Голосование судьи с ранней остановкой. `judge_fn` — запрос или список разных запросов: они идут одновременно, а
    повторяется только тот, чьи прогоны ещё не сошлись (D-262).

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

    fns = list(judge_fn) if isinstance(judge_fn, (list, tuple)) else [judge_fn]
    n0 = max(1, min(int(parallel_first or 1), int(max_runs)))
    note("судья: 1 прогон" if n0 == 1 else f"судья: {n0} прогона параллельно")
    first = [fn for fn in fns for _ in range(n0)]
    got = prov.parallel(first) if len(first) > 1 else [first[0]()]
    asked = [got[k * n0:(k + 1) * n0] for k in range(len(fns))]          # прогоны каждого запроса

    def settled(runs):
        sigs = [sig(r) for r in runs]
        return len(runs) >= max_runs or len(runs) >= min_runs and close(sigs[-1], maj(sigs))
    while True:
        again = [k for k, runs in enumerate(asked) if not settled(runs)]
        if not again:
            break
        note(f"судья: прогон {max(len(asked[k]) for k in again) + 1}/{max_runs}")
        more = [fns[k] for k in again]
        for k, items in zip(again, prov.parallel(more) if len(more) > 1 else [more[0]()]):
            asked[k].append(items)

    out = [it for runs in asked for it in _vote(runs)]
    n = max(map(len, asked))
    return out, {"runs": n, "maxed": n >= max_runs}


def _vote(runs):
    """Большинство по осям одного запроса."""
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
                    "confidence": conf, "evidence": ev, **_second(runs, (facet, axis), v)})
    return out


def _second(runs, key, value):
    """Второй вариант замысла: чаще всего названный прогонами вместо выигравшего, всё равно, первым или вторым."""
    found = [it for items in runs for it in items if _key(it) == key]
    if not any("others" in it for it in found):
        return {}
    rest = [o for it in found for o in [it, *it.get("others", [])] if o["value"] != value]
    if not rest:
        return {"others": []}
    best = Counter(o["value"] for o in rest).most_common(1)[0][0]
    return {"others": [{"value": best, "evidence": next(o["evidence"] for o in rest if o["value"] == best)}]}
