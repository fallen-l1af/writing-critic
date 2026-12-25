# -*- coding: utf-8 -*-
"""Ссылки из реплик критика на статьи методички (D-214): где упомянут термин, решает код."""

import re
from functools import lru_cache

from .knowledge import ROOT, load_guide_terms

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


_CODE = re.compile(r"[A-Z]{2,4}-[0-9]{3}")


SKIP = {"как", "что", "где", "это", "для", "чтобы", "если", "сделать", "очень", "просто", "мой", "моя", "мои", "меня",
        "нет", "мне", "рассказ", "рассказе", "рассказа"}


def stems(text):
    """Слова запроса без окончаний: «напряжения» → «напряжен», ё=е; служебные не нужны."""
    words = [w for w in re.findall(r"[а-яa-z]{3,}", (text or "").lower().replace("ё", "е")) if w not in SKIP]
    return list(dict.fromkeys(w[:max(4, len(w) - 2)] for w in words))


def articles(md):
    """Статьи методички: [{title, codes, n, text}] — title и n такие же, как в оглавлении."""
    at = [m.start() for m in re.finditer(r"(?m)^#{1,6}\s+.*\S", md)] + [len(md)]
    return [{**i, "section": s["title"], "text": re.sub(r"\n+---\s*$", "", md[at[i["n"]]:at[i["n"] + 1]]).strip()}
            for s in contents(md) for i in s["items"] if i["codes"]]


def index(md):
    """Статьи для поиска: к названию добавлены жалобы из «Быстрой помощи» (первый раздел), которые на статью ссылаются.

    По нему ищут и окно (`search`), и страница (`findIn` в web/app.js): правила менять вместе.
    """
    def flat(s):
        return " " + re.sub(r"[^а-яa-z]+", " ", s.lower().replace("ё", "е"))
    pains, topic = {}, ""
    for ln in md.split("\n## ")[1].split("\n"):
        if ln.startswith("### "):
            topic = ln[4:]
        elif ln.startswith("- "):
            for c in _CODE.findall(ln):
                pains[c] = f"{pains.get(c, '')} {topic} {ln[2:].rpartition(': ')[0]}"
    return [{"title": a["title"], "n": a["n"], "head": flat(a["title"]), "body": flat(a["text"]),
             "pain": flat(" ".join(pains.get(c, "") for c in a["codes"])), "part": flat(a["section"])} for a in articles(md)]


def search(idx, query, limit=8):
    """Статьи по словам запроса, лучшие первыми. Слово только в тексте статьи берём, если больше ничего не нашлось."""
    want, best, rest = stems(query), [], []
    for i, a in enumerate(idx):
        named = sum(10 * (" " + w in a["head"]) + 6 * (" " + w in a["pain"]) + 3 * (" " + w in a["part"]) for w in want)
        score = named + sum(" " + w in a["body"] for w in want)
        if score:
            (best if named else rest).append((-score, i))
    return [idx[i] for _, i in sorted(best or rest)[:limit]]


def essence(md, codes, max_chars=2500):
    """Что это, зачем и как применять — из статей по кодам, по порядку, пока помещаются."""
    by = {c: a for a in articles(md) for c in a["codes"]}
    out, seen = [], set()
    for c in codes:
        a = by.get(c)
        if not a or a["n"] in seen:
            continue
        seen.add(a["n"])
        part = a["text"].split("**Пример")[0].strip()
        if sum(map(len, out)) + len(part) > max_chars:
            break
        out.append(part)
    return "\n\n".join(out)


def contents(md):
    """Оглавление методички: [{title, n, items: [{title, n, codes}]}]; n — который это заголовок в тексте (D-251).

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
            out[-1]["items"].append({"title": title.replace("*", ""), "n": n, "codes": _CODE.findall(m.group(2))})
    return out


@lru_cache(maxsize=1)
def titles():
    """{код: название статьи}. Без кавычек и многоточий: название само стоит в кавычках, а по «…» отзыв делится на предложения."""
    md = (ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
    return {c: re.sub(r"[«»…]", "", a["title"]) for a in articles(md) for c in a["codes"]}


def refs(text):
    """[(начало, конец, статья)] для явных ссылок: «§STR-001», «§Раздел», голых кодов и названий статей после слова «методичка»."""
    out, taken = [], []
    if "методичк" in (text or "").lower():
        named = {t: c for c, t in reversed(titles().items())}
        out = [(m.start(1), m.end(1), named[m.group(1)]) for m in re.finditer(r"«([^«»]+)»", text) if m.group(1) in named]
    for m in _REF.finditer(text or ""):
        cid = m.group(1).rstrip(".,;:—- ")
        if cid.strip():
            out.append((m.start(), m.start(1) + len(cid), cid.strip()))
            taken.append(m.span())
    for m in _ID.finditer(text or ""):
        if not any(a <= m.start() < b for a, b in taken):
            out.append((m.start(), m.end(), m.group(1)))
    return out
