# -*- coding: utf-8 -*-
"""Ссылки из реплик критика на статьи методички (D-214): где упомянут термин, решает код."""

import re
from functools import lru_cache

from .knowledge import load_guide_terms

_WORD = r"[а-яёa-z]*"
_DASH = r"\s*[-–—‑→]\s*"
_OPEN, _CLOSE = "«„“\"", "»“”\""
_QUOTED = re.compile(r"«[^»]*»|„[^“”]*[“”]|“[^”]*”|\"[^\"\n]*\"")


def _pattern(term):
    """Термин из guide_terms.txt → регулярка: `*` — любое окончание, ё=е, тире любое."""
    out = []
    for ch in re.sub(r"\s*[-–—]\s*", "-", re.sub(r"\s+", " ", term.strip().lower())):
        out.append({"*": _WORD, " ": r"\s+", "-": _DASH, "е": "[её]", "ё": "[её]",
                    "«": f"[{_OPEN}]", "»": f"[{_CLOSE}]"}.get(ch) or re.escape(ch))
    return r"(?<!\w)" + "".join(out) + r"(?!\w)"


@lru_cache(maxsize=1)
def _terms():
    pairs = [(cid, t) for cid, ts in load_guide_terms().items() for t in ts]
    pairs.sort(key=lambda p: -len(p[1]))              # длинный термин важнее вложенного короткого
    return ([cid for cid, _ in pairs],
            re.compile("|".join(f"({_pattern(t)})" for _, t in pairs), re.I))


def links(text, seen=None):
    """[(начало, конец, код статьи)] для терминов методички в тексте.

    Каждая статья — один раз, при первом упоминании; `seen` переносит это между кусками
    одного отзыва. Внутри цитат (из рассказа или классика) ссылок нет.
    """
    ids, rx = _terms()
    seen = set() if seen is None else seen
    quoted = [m.span() for m in _QUOTED.finditer(text or "")]
    out = []
    for m in rx.finditer(text or ""):
        a, b = m.span()
        cid = ids[m.lastindex - 1]
        if cid in seen or any(qa < a and b < qb and (a - qa, qb - b) != (1, 1)
                              for qa, qb in quoted):
            continue
        seen.add(cid)
        out.append((a, b, cid))
    return out
