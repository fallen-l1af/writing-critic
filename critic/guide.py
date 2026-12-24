# -*- coding: utf-8 -*-
"""Ссылки из реплик критика на статьи методички (D-214): где упомянут термин, решает код."""

import re
from functools import lru_cache

from .knowledge import load_guide_terms

_WORD = r"[а-яёa-z]*"
_DASH = r"\s*[-–—‑→]\s*"
_OPEN, _CLOSE = "«„“\"", "»“”\""
_REF = re.compile(r"§\s*([A-Z]{2,4}-[0-9]{3}|[0-9]{0,2}\.?\s*[А-ЯЁ][А-Яа-яЁё0-9 :,\-]{2,60})")
_ID = re.compile(r"(?<![A-Za-z0-9\-])([A-Z]{2,4}-[0-9]{3})(?![0-9])")   # голый код: [концепции: PRS-007, …]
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


def contents(md):
    """Оглавление методички: [{title, n, items: [{title, n}]}]; n — который это заголовок в тексте (D-251).

    Коды и источники из названий статей убраны: в оглавлении они мешают искать глазами.
    """
    out, n = [], -1
    for m in re.finditer(r"(?m)^(#{1,6})\s+(.*\S)", md):
        n += 1
        level, title = len(m.group(1)), m.group(2)
        if level == 2:
            out.append({"title": title, "n": n, "items": []})
        elif level == 3 and out:
            name, coded, tail = title.rpartition("]")
            title = re.sub(r"\s*\[[A-Z0-9 ,\-]+(?:\]|$)", "", name + ("" if tail.startswith(" — ") else tail)) if coded else title
            out[-1]["items"].append({"title": title.replace("*", ""), "n": n})
    return out


def refs(text):
    """[(начало, конец, статья)] для явных ссылок: «§STR-001», «§Раздел» и голых кодов."""
    out, taken = [], []
    for m in _REF.finditer(text or ""):
        cid = m.group(1).rstrip(".,;:—- ")
        if cid.strip():
            out.append((m.start(), m.start(1) + len(cid), cid.strip()))
            taken.append(m.span())
    for m in _ID.finditer(text or ""):
        if not any(a <= m.start() < b for a, b in taken):
            out.append((m.start(), m.end(), m.group(1)))
    return out
