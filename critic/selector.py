# -*- coding: utf-8 -*-
"""Отбор концепций по форме/жанру (декларативно по тегам, D-08)."""

from .knowledge import parse_tags


def select(concepts, form):
    scale = form["scale"]
    genres = set(form.get("genre", ["unclear"]))
    # если жанр не определён — фильтр по жанру ВЫКЛЮЧАЕМ (иначе теряются жанровые
    # концепции: юмор, детектив и т.п.). См. JOURNAL (калибровка).
    unknown_genre = (not genres) or genres <= {"unclear"}
    out = {}
    for c in concepts["concepts"]:
        t = parse_tags(c.get("tags", ""))
        if "contraindicated" in t.get("fit", []):
            continue
        ok_scale = "any" in t.get("scale", []) or scale in t.get("scale", [])
        ok_genre = (unknown_genre or "universal" in t.get("genre", [])
                    or bool(genres & set(t.get("genre", []))))
        if ok_scale and ok_genre:
            for f in t.get("facet", []):
                out.setdefault(f, []).append(c["id"])
    return out
