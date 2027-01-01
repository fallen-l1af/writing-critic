# -*- coding: utf-8 -*-
"""Литературные цитаты для голоса (D-208): отбирает и вставляет код, голос даёт подводку.

Голос видит цитату в брифе и ставит на её место метку [Ц1]; дословный текст и подпись
(автор, произведение) подставляет `render` — исказить или приписать цитату модель не может.
"""

import hashlib
import random
import re

from .knowledge import (author_folder, load_examples, load_examples_local, load_labels,
                        load_literature, load_manifest, load_quotes, load_voice, preferred_folders)

QUOTES_MAX = 3           # на отзыв
LEN_MIN, LEN_MAX = 20, 220
PREFERRED_WEIGHT = 3     # во столько раз чаще приоритетный автор попадает в облачко (D-244)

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


def for_bubble(quotes, preferred=None, rng=None):
    """Цитаты для облачка ожидания в случайном порядке (D-243); приоритетные авторы выпадают в
    PREFERRED_WEIGHT раз чаще, но звучат все (D-244). Примеры судьи (обрывки) не берём.
    От облачка отзыв не зависит, и цитаты у них общие."""
    preferred = set(preferred if preferred is not None else preferred_folders())
    rng = rng or random.Random()
    return sorted((q for q in quotes if q["rank"] == 0), reverse=True, key=lambda q: rng.random() ** (
        1 / PREFERRED_WEIGHT if q["folder"] in preferred else 1))


def attach(plan, quotes, preferred=None, story="", seed=""):
    """Прикрепить цитаты к абзацам плана (critic/focus.py): слабые места, потом правки (если там нет совета), и к похвале, если цитат меньше двух.

    Не больше QUOTES_MAX на отзыв (автор, 2026-12-25), одной на абзац и двух на крошечный рассказ. Подходящей по оси нет — цитат меньше. К похвале — только
    приём, который виден в одной фразе (`visible` в voice.txt): «герой живой» одной строкой не покажешь, и цитата ложилась ни к чему (D-277).
    Порядок: приоритетные авторы → не звучавший автор → сила находки → quotes.txt раньше примеров; равные разводит хеш текста (I1)."""
    preferred = set(preferred if preferred is not None else preferred_folders())
    story, body, visible = _norm(story), plan["paragraphs"], load_voice()["visible"]
    of = lambda kind: [b for b in body if b["kind"] == kind]      # noqa: E731
    picked, most = [], 2 if plan.get("tiny") else QUOTES_MAX
    for b in of("weak") + (of("edits") if not plan.get("advice") else []) + of("strong")[:2]:      # к похвале цитата ложится хуже всего
        if b["kind"] == "strong" and len(picked) > 1:
            break
        used = {q["author"] for _, _, q in picked}
        joy = b["kind"] == "strong"                                    # для похвалы годится любая удача абзаца: иначе у всех рассказов одна и та же цитата
        said = [(0 if joy else i, e) for i, e in enumerate(e for p in b["places"] for e in p["found"][:2 if joy else None])]
        if joy:
            said = [(i, e) for i, e in said if e["axis"] in visible]
        fit = [(i, e, q) for i, e in said for q in quotes
               if (e["facet"], e["axis"]) in q["axes"] and q["text"] not in story and all(q is not p[2] for p in picked)]
        if fit and len(picked) < most:
            _, e, q = min(fit, key=lambda x: (x[2]["folder"] not in preferred, x[2]["author"] in used, x[0], x[2]["rank"],
                                              hashlib.md5((seed + x[2]["text"]).encode("utf-8")).hexdigest()))
            picked.append((b, e, q))
    out = []
    for b, e, q in sorted(picked, key=lambda p: next(i for i, x in enumerate(body) if x is p[0])):
        b["quote"] = {"n": len(out) + 1, "text": q["text"], "author": q["author"], "title": q["title"], "critique": b["kind"] != "strong", "why": q["why"],
                      "preferred": q["folder"] in preferred, "axis": f"{e['facet']}.{e['axis']}"}
        out.append(b["quote"])
    return out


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


def _signed(q, around=""):
    """Цитата с подписью; автора в этом абзаце уже назвали — остаётся название."""
    name = q["author"].split()[-1].rstrip("аяийоь")
    known = q.get("title") and len(name) > 3 and re.search(rf"\b{re.escape(name)}", around)
    return f"{quoted(q)} ({'«' + q['title'] + '»' if known else source(q)})"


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
        around = src[src.rfind("\n\n", 0, m.start()) + 1:].lstrip().split("\n\n")[0]
        return _signed(q, around) + stop

    out = _MARK.sub(sub, src)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return re.sub(r"[ \t]+([.,!?…])", r"\1", out).strip()
