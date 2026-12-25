# -*- coding: utf-8 -*-
"""Отбор концепций по форме/жанру (декларативно по тегам, D-08)."""

from .knowledge import parse_tags

ANY_SIZE = {"on_the_nose"}       # лобовая тема бывает и в крошечном рассказе, хотя её концепция — о длинных


def _fits(tags, scale):
    return "any" in tags.get("scale", []) or scale in tags.get("scale", [])


def fit_labels(labels, concepts, form):
    """Меню судьи без шкал, которым в таком рассказе нет места (D-264): остаётся шкала, если размер подходит хотя бы одной
    её концепции. Каркас, у которого так не осталось ни одной своей шкалы, не спрашиваем тоже."""
    fits = {c["id"]: _fits(parse_tags(c.get("tags", "")), form["scale"]) for c in concepts["concepts"]}
    ok = lambda ax: (ax["id"] in ANY_SIZE or not ax.get("concepts")      # noqa: E731
                     or any(fits.get(c, True) for c in ax["concepts"]))
    facets = {}
    for name, fd in labels["facets"].items():
        new = facets[name] = {**fd, "axes": [ax for ax in fd.get("axes") or [] if ok(ax)]}
        if fd.get("criteria"):
            new["criteria"] = {}
            for group, v in fd["criteria"].items():
                axes = [ax for ax in (v.get("axes") if isinstance(v, dict) else v) or [] if ok(ax)]
                if axes:
                    new["criteria"][group] = {**v, "axes": axes} if isinstance(v, dict) else axes
        if fd.get("fit"):
            empty = set(fd.get("criteria") or {}) - set(new.get("criteria") or {})
            new["fit"] = [ax for ax in fd["fit"] if ok(ax) and ax.get("structure") not in empty]
    return {**labels, "facets": facets}


def select(concepts, form, strict=False):
    """{facet: [концепции]} для этого размера и жанра. strict — жанр не распознан, значит, берём только общие."""
    scale = form["scale"]
    genres = set(form.get("genre", ["unclear"]))
    # если жанр не определён — фильтр по жанру ВЫКЛЮЧАЕМ (иначе теряются жанровые
    # концепции: юмор, детектив и т.п.). См. JOURNAL (калибровка).
    unknown_genre = not strict and ((not genres) or genres <= {"unclear"})
    out = {}
    for c in concepts["concepts"]:
        t = parse_tags(c.get("tags", ""))
        if "contraindicated" in t.get("fit", []):
            continue
        ok_scale = _fits(t, scale)
        ok_genre = (unknown_genre or "universal" in t.get("genre", [])
                    or bool(genres & set(t.get("genre", []))))
        if ok_scale and ok_genre:
            for f in t.get("facet", []):
                out.setdefault(f, []).append(c["id"])
    return out
