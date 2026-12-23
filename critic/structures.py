# -*- coding: utf-8 -*-
"""Мультивыбор каркаса (D-190): префильтр применимых структур + отбор активных по fit.

Идея: каркас не выбирается один. Судья ставит каждой структуре уровень (strong…none),
затем детерминированно отбираются «активные» каркасы (лучший + близкие по уровню),
и уже для них оцениваются критерии. Так критик говорит, что не работает для разных каркасов.
"""

STRUCTURES = ["three-act", "five-act", "freytag", "kishotenketsu",
              "story-circle", "hero-journey", "mice", "story-spine"]

LEVELS = {"strong": 3, "partial": 2, "weak": 1, "none": 0, "unclear": -1}


def applicable(labels, concepts=None, form=None, limit=6):
    """Каркасы, применимые к форме/жанру рассказа (по полю `applies` у fit-осей).

    Понижает разброс: судья видит не все 8 каркасов, а применимые (D-190). Где `applies`
    нет — каркас считается применимым всегда."""
    fd = (labels.get("facets") or {}).get("architecture") or {}
    scale = (form or {}).get("scale") or "short"
    genres = {str(g) for g in ((form or {}).get("genre") or [])} or {"universal"}
    out = []
    for ax in (fd.get("fit") or []):
        st = ax.get("structure")
        if not st:
            continue
        ap = ax.get("applies") or {}
        sc = {str(x) for x in (ap.get("scale") or [])}
        gn = {str(x) for x in (ap.get("genre") or [])}
        ok_s = (not sc) or ("any" in sc) or (scale in sc)
        ok_g = (not gn) or ("any" in gn) or ("universal" in gn) or bool(gn & genres)
        if ok_s and ok_g:
            out.append(st)
    return out[:limit] if limit else out


def fit_axes(labels):
    fd = (labels.get("facets") or {}).get("architecture") or {}
    return list(fd.get("fit") or [])


def _crit_axes(v):
    """Значение criteria: список осей ИЛИ {genres: [...], axes: [...]}."""
    return list((v.get("axes") if isinstance(v, dict) else v) or [])


def _crit_genres(v):
    return list((v.get("genres") if isinstance(v, dict) else []) or [])


def criteria_axes(labels, facet, group):
    fd = (labels.get("facets") or {}).get(facet) or {}
    return _crit_axes((fd.get("criteria") or {}).get(group))


def groups(labels, facet):
    fd = (labels.get("facets") or {}).get(facet) or {}
    return list((fd.get("criteria") or {}).keys())


def axis_index(labels):
    """(facet, axis_id) -> dict оси: общие + fit + criteria по всем facet'ам."""
    idx = {}
    for f, fd in (labels.get("facets") or {}).items():
        for ax in (fd.get("axes") or []):
            idx[(f, ax["id"])] = ax
        for ax in (fd.get("fit") or []):
            idx[(f, ax["id"])] = ax
        for v in (fd.get("criteria") or {}).values():
            for ax in _crit_axes(v):
                idx[(f, ax["id"])] = ax
    return idx


def group_of_axis(labels, facet, axis):
    """Группа критериев (каркас или жанровая группа), к которой относится ось (иначе None)."""
    fd = (labels.get("facets") or {}).get(facet) or {}
    for gname, v in (fd.get("criteria") or {}).items():
        if any(a.get("id") == axis for a in _crit_axes(v)):
            return gname
    return None


structure_of_axis = group_of_axis        # обратная совместимость


def active_genres(labels, genres):
    """Активные жанровые группы по распознанному списку жанров (для per-genre критериев)."""
    fd = (labels.get("facets") or {}).get("genre-contract") or {}
    gs = {str(g) for g in (genres or [])}
    out = []
    for name, v in (fd.get("criteria") or {}).items():
        if {str(x) for x in _crit_genres(v)} & gs:
            out.append(name)
    return out


def fit_map(labels, sig):
    """Вектор большинства {(facet,axis):value} → {structure: level}."""
    ax2st = {a["id"]: a.get("structure") for a in fit_axes(labels)}
    out = {}
    for (f, a), v in (sig or {}).items():
        st = ax2st.get(a)
        if st:
            out[st] = v
    return out


def active(fit, margin=1, k=3):
    """Активные каркасы: лучший + близкие по уровню (не ниже «лучший − margin»), не больше k."""
    lv = {s: LEVELS.get(str(v), -1) for s, v in (fit or {}).items()}
    lv = {s: n for s, n in lv.items() if n >= 0}
    if not lv:
        return []
    best = max(lv.values())
    if best <= 0:
        return []
    keep = [s for s, n in lv.items() if n >= best - max(0, int(margin))]
    keep.sort(key=lambda s: (-lv[s], STRUCTURES.index(s) if s in STRUCTURES else 99))
    return keep[:k]
