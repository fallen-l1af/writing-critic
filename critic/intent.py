# -*- coding: utf-8 -*-
"""Сверка замечаний с угаданным замыслом (D-261, D-264).

Разбор идёт по самой вероятной комбинации — первым ответам всех частей. Замечание, которое она не объясняет, остаётся ошибкой.
Уместное при ней, но ошибка при другом варианте — ждёт рядом с этим вариантом. Уместное при всех — в отзыв не идёт, но хранится.
Списки лежат в script["hidden"] и script["otherwise"]. Что чем объясняется, записано в таблице excuses (concepts/intent.txt). Похвалу замысел не трогает."""

SAY = 3              # сколько частей замысла назвать голосу
OTHERS = 2           # и сколько менее вероятных вариантов


def _variants(guess):
    return {g["axis"]: [g["value"], *(o["value"] for o in g.get("others") or [])] for g in guess}


def _excuses(table, part, value, e):
    ok = (table.get(f"{part}={value}") or {}).get(e.get("axis")) or []
    return bool(ok) and all(v in ok for v in str(e.get("value")).split(", "))


def sort_out(critique, guess, table):
    """Замечания → (остаются, уместны при любом варианте замысла, уместны только при главном)."""
    parts = _variants(guess)
    keep, hidden, otherwise = [], [], []
    for e in critique:
        main = [p for p, vs in parts.items() if _excuses(table, p, vs[0], e)]
        sure = [p for p in main if all(_excuses(table, p, v, e) for v in parts[p])]
        if main:
            e = {**e, "excuse": [f"{p}={parts[p][0]}" for p in sure or main]}
        (hidden if sure else otherwise if main else keep).append(e)
    return keep, hidden, otherwise


def _weight(entries):
    return sum(float(e.get("severity") or 0) for e in entries)


def _words(entries, advice, key):
    """Замечания словами из `advice`: код оси голос повторил бы в отзыве."""
    out = []
    for e in entries:
        v = (advice.get((e["facet"], e["axis"])) or {}).get(key)
        v = v.get(str(e["value"])) if isinstance(v, dict) else v
        if v and v not in out:
            out.append(v)
    return "; ".join(v.rstrip(".") for v in out)


def hints(script, guess, parts, table, advice):
    """Замысел в виде, привычном голосу: ведущее предположение и менее вероятные варианты с опорами-цитатами."""
    names = {p["id"]: p for p in parts}
    order = [p["id"] for p in parts]
    guess = [g for g in guess if not names[g["axis"]].get("bad")]
    moved = script.get("hidden", []) + script.get("otherwise", [])
    # после «;» в пояснении ответа — указание модели, голосу оно не нужно
    say = lambda g, v: f"{names[g['axis']]['name']} — {names[g['axis']]['values'][v].split(';')[0]}"      # noqa: E731
    if not guess:
        return []

    top = sorted(guess, key=lambda g: (-_weight([e for e in moved if f"{g['axis']}={g['value']}" in e["excuse"]]),
                                       order.index(g["axis"])))[:SAY]
    top.sort(key=lambda g: order.index(g["axis"]))
    out = [{"label": "; ".join(say(g, g["value"]) for g in top), "leading": True, "score": 1.0,
            "supports": [f"«{g['evidence']}»" for g in top], "distinguishing": []}]

    others = []
    for g in guess:
        for o in g.get("others") or []:
            worse = [e for e in script.get("otherwise", []) if f"{g['axis']}={g['value']}" in e["excuse"]
                     and not _excuses(table, g["axis"], o["value"], e)]
            fine = [e for e in script["critique_significant"] + script["critique_minor"]
                    if _excuses(table, g["axis"], o["value"], e)]
            fix, keep = _words(worse, advice, "fix"), _words(fine, advice, "question")
            differs = ([f"тогда стоит {fix}"] if fix else []) + ([f"тогда не страшно, если слабо здесь: {keep}"] if keep else [])
            others.append((-_weight(worse + fine), order.index(g["axis"]),
                           {"label": say(g, o["value"]), "leading": False, "score": round(_weight(worse + fine), 2),
                            "supports": [f"«{o['evidence']}»"], "distinguishing": differs}))
    return out + [o for _, _, o in sorted(others, key=lambda x: x[:2])[:OTHERS]]
