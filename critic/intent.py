# -*- coding: utf-8 -*-
"""Сверка замечаний с угаданным замыслом (D-261, D-264).

Разбор идёт по самой вероятной комбинации — первым ответам всех частей. Замечание, которое она не объясняет, остаётся ошибкой.
Уместное при ней, но ошибка при другом варианте — ждёт рядом с этим вариантом. Уместное при всех — в отзыв не идёт, но хранится.
Списки лежат в script["hidden"] и script["otherwise"]. Что чем объясняется, записано в таблице excuses (concepts/intent.txt). Похвалу замысел не трогает."""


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
