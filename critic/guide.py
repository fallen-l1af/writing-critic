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


def brief(md):
    """Методичка без подстатей (`####`): критик и отзыв их не видят, разговор берёт по одной через `steps` (D-280, D-281)."""
    return re.sub(r"(?ms)^#### .*?(?=^#{1,3} |^---\s*$|\Z)", "", md)


def parts(md):
    """Подстатьи: [{title, n, owner, section, text}]; owner — название главной статьи."""
    at = [m.start() for m in re.finditer(r"(?m)^#{1,6}\s+.*\S", md)] + [len(md)]
    return [{**p, "owner": i["title"], "section": s["title"], "text": re.sub(r"\n+---\s*$", "", md[at[p["n"]]:at[p["n"] + 1]]).strip()}
            for s in contents(md) for i in s["items"] for p in i["parts"]]


_ENDS = re.compile(r"(?:[аеиоуыэюяйь]|ам|ами|ах|ям|ями|ях|ом|ем|ей|ой|ою|ью|ов|ев|ии|ию|ия|ие|ий|ый|ым|ых|ые|им|их|ая|ую|ое|его|ого|ему|ому|ими|ыми)?")


def _named(title, words):
    """Есть ли в реплике все слова названия, в любом падеже: «порога», «первым поворотом»; «зовут» — не «зов»."""
    def same(t, w):
        base = re.sub(r"(?:ый|ий|ой|ая|[аеиоуыюяйь])$", "", t) if len(t) > 3 else t
        return any(w.startswith(b) and _ENDS.fullmatch(w[len(b):]) for b in {base, re.sub(r"ец$", "ц", base)})
    need = re.findall(r"[а-я]{3,}", title.lower().replace("ё", "е"))
    return bool(need) and all(any(same(t, w) for w in words) for t in need)


_ASKED = re.compile(r"(?i)\bпро\b|что так|чем .*отлича|объясн|расскаж|поясн|подробн|\bшаг|\bэтап|методич|стать[яюие]\b|как (?:с?делать|на?писать|показать)|как устро")


def _words(text):
    return re.findall(r"[а-я]{3,}", (text or "").lower().replace("ё", "е"))


def steps(md, query, talk=(), limit=2):
    """Подстатьи о шагах, которые названы в реплике (D-281, D-284).

    Каждому названному шагу ищем схему отдельно: «чем порог отличается от первого поворота?» — это две схемы. Шаг с таким названием бывает в
    нескольких: берём ту, что названа в реплике, потом ту, о которой шла речь в `talk` (реплики, последние в конце). Схемы нет — только шаг, чьё
    название ни с чем не спутать: «порог», но не «середина» и не «прозрение». Название из одного слова бывает и просто словом («он едет по
    дороге»), поэтому без схемы о таком шаге должны именно спросить: «расскажи про дорогу».
    """
    every, code = parts(md), {a["title"]: a["codes"][0] for a in articles(md)}
    found = [p for p in every if _named(p["title"], _words(query))]
    if not found:
        return []
    heads = [_words(h) for h in [*code, *re.findall(r"(?m)^### (.+)$", _help(md))]]

    def alone(said):
        """Шаги, которые названы в реплике и ни с чем не спутаются: не название статьи и не тема «Быстрой помощи»."""
        words = _words(said)
        return [p for p in every if _named(p["title"], words) and sum(q["title"] == p["title"] for q in every) == 1
                and not any(_named(p["title"], h) for h in heads)
                and (len(re.findall(r"[а-яё]{3,}", p["title"].lower())) > 1 or len(words) < 3 or _ASKED.search(said))]

    def about(said):
        """Схемы, о которых говорит реплика. Автор мог назвать только шаг: «первый поворот» — это три акта."""
        who, _, text = said.partition(": ")
        return {c for _, _, c in links(said) + refs(said)} | {code[p["owner"]] for p in (alone(text) if who == "Пользователь" else [])}

    sure, schemes = alone(query), [about(said) for said in [query, *reversed(talk or [])]]
    out = []
    for title in dict.fromkeys(p["title"] for p in found):
        same = [p for p in found if p["title"] == title]
        out += next(filter(None, ([p for p in same if code[p["owner"]] in s] for s in schemes)), [p for p in same if p in sure])
    return out[:limit]


def _help(md):
    """Текст «Быстрой помощи»."""
    return md.split("\n## Быстрая помощь")[1].split("\n## ")[0]


def front(contents):
    """Сколько разделов стоит до оглавления: все, что раньше первого с номером; последний из них — «Быстрая помощь» (D-282)."""
    return next(i for i, s in enumerate(contents) if s["title"][0].isdigit())


def index(md):
    """Статьи для поиска: к названию добавлены жалобы из «Быстрой помощи», которые на статью ссылаются.

    По нему ищут и окно (`search`), и страница (`findIn` в web/app.js): правила менять вместе. Подстатьи — в конце, под именем
    главной статьи: «Путь героя: порог».
    """
    def flat(s):
        return " " + re.sub(r"[^а-яa-z]+", " ", s.lower().replace("ё", "е"))
    pains, topic = {}, ""
    for ln in _help(md).split("\n"):
        if ln.startswith("### "):
            topic = ln[4:]
        elif ln.startswith("- "):
            for c in _CODE.findall(ln):
                pains[c] = f"{pains.get(c, '')} {topic} {ln[2:].rpartition(': ')[0]}"
    return [{"title": a["title"], "n": a["n"], "head": flat(a["title"]), "body": flat(a["text"]),
             "pain": flat(" ".join(pains.get(c, "") for c in a["codes"])), "part": flat(a["section"])} for a in articles(md)] + [
            {"title": f"{p['owner']}: {p['title'][:1].lower()}{p['title'][1:]}", "n": p["n"], "head": flat(p["title"]), "body": flat(p["text"]),
             "pain": "", "part": flat(p["owner"])} for p in parts(md)]


def search(idx, query, limit=8):
    """Статьи по словам запроса, лучшие первыми. Слово только в тексте статьи берём, если больше ничего не нашлось."""
    want, best, rest = stems(query), [], []
    for i, a in enumerate(idx):
        named = sum(10 * (" " + w in a["head"]) + 6 * (" " + w in a["pain"]) + 3 * (" " + w in a["part"]) for w in want)
        score = named + sum(" " + w in a["body"] for w in want)
        if score:
            (best if named else rest).append((-score, i))
    return [idx[i] for _, i in sorted(best or rest)[:limit]]


def contents(md):
    """Оглавление методички: [{title, n, items: [{title, n, codes, parts: [{title, n}]}]}]; n — который это заголовок в тексте (D-251).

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
            out[-1]["items"].append({"title": title.replace("*", ""), "n": n, "codes": _CODE.findall(m.group(2)), "parts": []})
        elif level == 4 and out and out[-1]["items"]:
            out[-1]["items"][-1]["parts"].append({"title": title, "n": n})
    return out


@lru_cache(maxsize=1)
def titles():
    """{код: название статьи}. Без кавычек и многоточий: название само стоит в кавычках, а по «…» отзыв делится на предложения."""
    md = (ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
    return {c: re.sub(r"[«»…]", "", a["title"]) for a in articles(md) for c in a["codes"]}


def sections():
    """Названия разделов методички без номеров, длинные раньше."""
    md = (ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
    return sorted((re.sub(r"^\d+\.\s*", "", t.strip()) for t in re.findall(r"^## (.+)$", md, re.M)), key=len, reverse=True)


def named(codes, gap="\n\n"):
    """Строка под абзацем или ответом: статьи методички названиями; по ним ссылки найдёт `refs`."""
    names = list(dict.fromkeys(titles()[c] for c in codes if c in titles()))
    return gap + "В методичке: " + ", ".join(f"«{t}»" for t in names) + "." if names else ""


def uncoded(text):
    """Коды статей в ответе модели → названия, по которым `refs` найдёт статью: «§DIA-005 «У каждого своя речь»», [END-010]."""
    text, names = str(text or ""), titles()
    text = re.sub(r"«([^«»:]+): [^«»]+»", lambda m: f"«{m.group(1)}»" if m.group(1) in names.values() else m.group(0), text)      # шаг → его статья
    for c in dict.fromkeys(_CODE.findall(text)):
        name, any_code = names.get(c), rf"[\[(]?§?\s*{c}[\])]?"
        if name:
            text = re.sub(rf"(«{re.escape(name)}»)\s*{any_code}|{any_code}\s*(«{re.escape(name)}»)", lambda m: m.group(1) or m.group(2), text)
            text = re.sub(any_code, f"(в методичке: «{name}»)", text)
    for name in sorted(set(names.values()), key=len, reverse=True) if "§" in text else ():
        text = re.sub(rf"§\s*«?{re.escape(name)}»?", f"«{name}»", text)
    for name in sections() if "§" in text else ():                       # «В §Тема говорится» → «В разделе «Тема» говорится»
        text = re.sub(rf"(\b[Вв]\s+)?§\s*«?{re.escape(name)}\b»?", lambda m: (m.group(1) or "") + ("разделе " if m.group(1) else "") + f"«{name}»", text)
    for name in sorted(set(names.values()), key=len, reverse=True) if "§" in text else ():      # «в §Решающем выборе»: название просклоняли
        words = r"\s+".join(re.escape(w[:max(4, len(w) - 3)]) + r"\w{0,4}\b" for w in re.findall(r"\w+", name))
        text = re.sub(rf"(\b[Вв]\s+)?§\s*«?{words}»?", lambda m: (f"{m.group(1)}статье " if m.group(1) else "") + f"«{name}»", text)
    return text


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
