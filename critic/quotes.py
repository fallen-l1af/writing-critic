# -*- coding: utf-8 -*-
"""Литературные цитаты для голоса (D-208): отбирает и вставляет код, голос даёт подводку.

Голос видит цитату в брифе и ставит на её место метку [Ц1]; дословный текст и подпись
(автор, произведение) подставляет `render` — исказить или приписать цитату модель не может.
"""

import hashlib
import re
from collections import Counter

from .knowledge import (author_folder, load_examples, load_examples_local, load_labels,
                        load_literature, load_manifest, load_quotes, preferred_folders)

QUOTE_EVERY = 18         # одна цитата примерно на столько предложений отзыва (D-216)
QUOTE_BONUS = 2          # предложений теме сверх бюджета: подводка + связь с рассказом
LEN_MIN, LEN_MAX = 20, 220
RESERVE_MAX = 8          # цитат, отложенных для облачка ожидания (D-212)

_MARK = re.compile(r"[«„“\"]?\[\s*Ц\s*(\d+)\s*\][»“”\"]?", re.I)


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def ok_values(labels):
    """{(facet, axis): удачные значения} по меню ярлыков, включая критерии каркасов/жанров."""
    out = {}
    for fname, f in ((labels or {}).get("facets") or {}).items():
        axes = list(f.get("axes") or [])
        for g in (f.get("criteria") or {}).values():
            axes += (g if isinstance(g, list) else (g or {}).get("axes") or [])
        for ax in axes:
            ok = (ax.get("polarity") or {}).get("ok") or []
            if ok:
                out[(fname, ax["id"])] = {str(v) for v in ok}
    return out


def pool(labels=None):
    """Все цитаты: quotes.txt, раздел quotes: в examples_local.txt и удачные примеры судьи."""
    ok = ok_values(labels or load_labels())
    lit = load_literature() or {}
    names = {a.get("folder"): a.get("name") for a in lit.get("authors") or []}
    names.update({i.get("folder"): i.get("author")
                  for i in (lit.get("local_works") or {}).get("items") or []})
    works = {f.get("file"): f for f in (load_manifest() or {}).get("fixtures") or []}
    out, seen = [], set()

    def add(e, axes, rank):
        text, fx = _norm(e.get("quote")), e.get("fixture") or ""
        w = works.get(fx) or {}
        author = w.get("author") or names.get(author_folder(fx))
        if not axes or not author or text in seen or not LEN_MIN <= len(text) <= LEN_MAX:
            return
        seen.add(text)
        out.append({"text": text, "author": author, "title": e.get("title") or w.get("title") or "",
                    "folder": author_folder(fx), "axes": axes, "why": e.get("why") or "",
                    "rank": rank})

    for e in load_quotes():
        add(e, {tuple(s.split(".", 1)) for s in e.get("shows") or []}, 0)
    for reg in (load_examples(), load_examples_local()):
        for e in (reg or {}).get("examples") or []:
            lab = e.get("label") or {}
            key = (lab.get("facet"), lab.get("axis"))
            if e.get("kind") == "example" and str(lab.get("value")) in ok.get(key, ()):
                add(e, {key}, 1)
    return out


def reserve(quotes, seed="", preferred=None, limit=RESERVE_MAX):
    """Цитаты для облачка ожидания (D-212): отзыв их не берёт, поэтому повторов не бывает.

    Пока идёт разбор, цитаты отзыва ещё неизвестны, а менять их из-за показанного облачка нельзя
    (I1). Поэтому запас зависит только от текста (`seed`) и банка. Берём лишь те, без которых у
    каждой оси остаётся другая цитата приоритетного автора; примеры судьи (обрывки) не берём.
    """
    preferred = set(preferred if preferred is not None else preferred_folders())
    bank = [q for q in quotes if q["folder"] in preferred] or list(quotes)
    left = Counter(a for q in bank for a in q["axes"])
    out = []
    for q in sorted((q for q in bank if q["rank"] == 0),
                    key=lambda q: hashlib.md5((seed + q["text"]).encode("utf-8")).hexdigest()):
        if len(out) < limit and all(left[a] > 1 for a in q["axes"]):
            left.subtract(q["axes"])
            out.append(q)
    return out


def attach(chunks, quotes, preferred=None, story="", seed=""):
    """Прикрепить к значимым темам цитаты (детерминированно) и поднять их бюджет.

    Доза — от длины отзыва, которую код планирует заранее (сумма бюджетов тем); не больше одной на
    тему. Подходящей по оси нет — цитат меньше.

    Порядок: приоритетные авторы → замечание раньше похвалы (цитата поясняет совет, D-215) → ещё
    не звучавший автор → другой кластер тем (чтобы цитаты не стояли подряд) → сила находки →
    quotes.txt раньше примеров; равные разводит хеш текста (I1).
    """
    preferred = set(preferred if preferred is not None else preferred_folders())
    story = _norm(story)
    themes = [c for c in chunks if c.get("significant")]
    limit = max(1, int(sum(c["budget"] for c in chunks) / QUOTE_EVERY + 0.5))
    cands = []
    for c in themes:
        for minus, key in ((0, "critique"), (1, "praise")):
            for e in c[key]:
                if e.get("level") != "significant" or (minus and e.get("win") == "small"):
                    continue
                for q in quotes:
                    if (e.get("facet"), e.get("axis")) in q["axes"] and q["text"] not in story:
                        cands.append((c, e, q, minus))
    picked = []
    while cands and len(picked) < limit:
        used = {q["author"] for _, _, q, _ in picked}
        near = {c.get("cluster") for c, _, _, _ in picked}
        c, e, q, _ = best = min(cands, key=lambda x: (
            x[2]["folder"] not in preferred, x[3], x[2]["author"] in used,
            x[0].get("cluster") in near, -float(x[1].get("severity") or 0), x[2]["rank"],
            hashlib.md5((seed + x[2]["text"]).encode("utf-8")).hexdigest()))
        picked.append(best)
        cands = [x for x in cands if x[0] is not c and x[2] is not q]
    order = [c for c in chunks if any(c is p[0] for p in picked)]
    out = []
    for n, c in enumerate(order, 1):
        _, e, q, _ = next(p for p in picked if p[0] is c)
        c["quote"] = {"n": n, "text": q["text"], "author": q["author"], "title": q["title"],
                      "critique": any(e is x for x in c["critique"]), "why": q["why"], "preferred": q["folder"] in preferred,
                      "axis": f"{e['facet']}.{e['axis']}"}
        c["budget"] += QUOTE_BONUS
        out.append(c["quote"])
    return out


def brief_line(q):
    fav = ", любимый автор собеседника" if q.get("preferred") else ""
    kind = "к замечанию" if q.get("critique") else "к похвале"
    return (f"  ЦИТАТА [Ц{q['n']}] {kind} {q['axis']} ({q['author']}{fav}): «{q['text']}» "
            f"— что в ней работает: {q['why']}")


def of(chunks):
    return [c["quote"] for c in chunks or [] if c.get("quote")]


def used(text, quotes):
    """Номера цитат, которые голос вставил (меткой или дословно)."""
    t = _collapse(text, quotes)
    known = {q["n"] for q in quotes}
    return {int(m.group(1)) for m in _MARK.finditer(t)} & known


def _collapse(text, quotes):
    """Дословно переписанную моделью цитату превращаем обратно в метку."""
    for q in quotes:
        body = r"\s+".join(re.escape(w) for w in q["text"].rstrip(".").split())
        text = re.sub(r"[«„“\"]?" + body + r"\.?[»“”\"]?", f"[Ц{q['n']}]", text or "")
    return text or ""


def quoted(q):
    """Дословный текст в «ёлочках», без подписи."""
    body = q["text"].replace("«", "„").replace("»", "“")
    body = ("…" if body[0].islower() else "") + body      # обрывок фразы — с многоточием
    body = body[:-1] if body.endswith(".") else body + ("" if body[-1] in "!?…“" else "…")
    return f"«{body}»"


def source(q):
    """Подпись: автор и, если известно, название."""
    return q["author"] + (f", «{q['title']}»" if q.get("title") else "")


def _signed(q):
    return f"{quoted(q)} ({source(q)})"


def render(text, quotes):
    """Метки [Ц1] → дословная цитата с подписью; повторы и чужие метки убираем."""
    left = {q["n"]: q for q in quotes}
    src = _collapse(text, quotes)

    def sub(m):
        q = left.pop(int(m.group(1)), None)
        if not q:
            return ""
        tail = src[m.end():].lstrip()
        stop = "." if (not tail or tail[0] == "[" or tail[0].isupper()) else ""
        return _signed(q) + stop

    out = _MARK.sub(sub, src)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return re.sub(r"[ \t]+([.,!?…])", r"\1", out).strip()
