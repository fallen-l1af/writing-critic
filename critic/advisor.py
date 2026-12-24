# -*- coding: utf-8 -*-
"""Режим советника/чата (лёгкая модель) + маршрутизация «гибрид C».

Лёгкая модель отвечает и возвращает структуру: reply, emotion, intensity,
suggest_analysis (мягкая подсказка «похоже на рассказ»). Тяжёлую модель сама НЕ зовёт.
"""

import json
import re
from pathlib import Path

from . import guide

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "WRITING_GUIDE.md"

# Эмоции (совпадают с пресетами лица в ui/face.py → MOODS)
EMOTIONS = ["восторг", "умилена", "внимательна", "озорство", "скептична",
            "придирчива", "обижена", "задумчива"]

SYSTEM = (
    "Ты — критик-персонаж: девочка-подросток 16–17 лет, наивная и дерзкая. "
    "Говоришь по-русски, наивно, эмоционально, местами напыщенно и резко, тёпло, иногда "
    "слегка язвишь. Отвечай по делу и коротко. Верни ТОЛЬКО JSON: "
    "{\"reply\": \"текст ответа\", \"emotion\": \"одна из: " + ", ".join(EMOTIONS) + "\", "
    "\"intensity\": 1|2|3, \"suggest_analysis\": true|false}. "
    "emotion — твоё настроение в ответ на слова пользователя (не связанное с текстом). "
    "suggest_analysis=true ставь ТОЛЬКО если прислали художественный рассказ для разбора. "
    "В режиме совета опирайся на МЕТОДИЧКУ (приёмы, почему работают) и на переданные "
    "концепции; называй приёмы и давай конкретные советы. Можешь ЦИТИРОВАТЬ методичку — "
    "от короткой фразы до ЦЕЛОГО раздела, когда это уместно, указывая раздел как §Название "
    "или код концепции §STR-001 (в окне такие ссылки кликабельны). "
    "Если тебе нужен конкретный раздел или статья — верни название(я) в поле read_sections "
    "(иначе пустой список). "
    "Ты можешь ШУТИТЬ и предлагать безумные, неожиданные идеи (например, радикально "
    "переписать сцену, добавить абсурдную деталь, спародировать приём). Когда в ответе "
    "есть шутка или такая безумная идея — ставь emotion \"озорство\" (и intensity 2–3); "
    "для серьёзных советов используй спокойные эмоции (внимательна/задумчива и т.п.)."
)


def _guide_text():
    try:
        return GUIDE.read_text(encoding="utf-8")
    except Exception:
        return ""


def _guide_sections():
    return re.split(r"(?m)^## ", _guide_text())[1:]          # каждая секция начинается с заголовка


def _guide_toc():
    out = []
    for s in _guide_sections():
        title = s.split("\n", 1)[0].strip()
        out.append("## " + title)
    return "\n".join(out)


def _pick_sections(names, limit=3):
    """Текст запрошенных моделью статей (по коду или названию) либо разделов методички."""
    arts, secs = guide.articles(_guide_text()), _guide_sections()
    got = []
    for want in (names or [])[:limit]:
        w = str(want).lower().strip().lstrip("#§ ").rstrip(". ")
        if not w:
            continue
        hit = next((a["text"] for a in arts if w.upper() in a["codes"] or w == a["title"].lower()), None) or next(
            ("## " + s for s in secs if w in s.split("\n", 1)[0].lower()), None) or next(
            (a["text"] for a in arts if w in a["title"].lower()), None)
        if hit and hit not in got:
            got.append(hit)
    return "\n\n".join(got)


# каркас → статья методички (D-190)
_STRUCTURE_ARTICLE = {
    "three-act": "STR-002", "five-act": "STR-003", "freytag": "STR-001", "kishotenketsu": "STR-008",
    "story-circle": "STR-005", "hero-journey": "STR-004", "mice": "STR-009", "story-spine": "STR-010",
}
# находки кода (без концепций) → статья
_LOCAL_ARTICLE = {"repeats": "EDT-001", "crutch": "EDT-002", "cliche": "PRS-011"}


def guide_for_findings(script, structures=None, max_chars=2500):
    """Статьи методички о самих находках — голосу: сначала значимая критика, потом каркас, потом остальное (D-254)."""
    def codes(*keys):
        return [(e.get("concepts") or [_LOCAL_ARTICLE.get(e.get("axis"))])[0] for k in keys for e in script.get(k) or []]
    frame = [_STRUCTURE_ARTICLE[s] for s in map(str, structures or []) if s in _STRUCTURE_ARTICLE]
    return guide.essence(_guide_text(), codes("critique_significant") + frame[:1]
                         + codes("praise_significant", "critique_minor", "praise_minor"), max_chars)


def _guide_context(query, budget=8000):
    """Статьи методички под реплику автора: сначала названные своим термином, потом найденные по словам."""
    md = _guide_text()
    arts = guide.articles(md)
    by, at = {c: a for a in arts for c in a["codes"]}, {a["n"]: a for a in arts}
    named = [by[c] for _, _, c in guide.links(query) + guide.refs(query) if c in by]
    out = []
    for a in named + [at[f["n"]] for f in guide.search(guide.index(md), query)]:
        if a["text"] not in out and sum(map(len, out)) + len(a["text"]) <= budget:
            out.append(a["text"])
    return "\n\n".join(out)


def search(concepts, query, limit=6):
    words = {w for w in re.findall(r"[A-Za-zА-Яа-яЁё\-]{4,}", query.lower())}
    scored = []
    for c in concepts["concepts"]:
        hay = " ".join([c.get("name", ""), c.get("name_orig", ""),
                        c.get("essence", ""), c.get("tags", "")]).lower()
        score = sum(1 for w in words if w in hay)
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:limit]]


def _parse(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\n?|\n?```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        return json.loads(m.group(0)) if m else {"reply": raw.strip()}


def _ask(provider, model, system, user, temperature):
    raw = provider.chat(model, [{"role": "system", "content": system},
                                {"role": "user", "content": user}],
                        temperature=temperature, json_mode=True)
    return _parse(raw)


def chat(provider, model, concepts, query, persona_text="", limit=5, temperature=0.6,
         allow_read=True, brief="", history=None, motifs=None):
    """Ответ лёгкой модели. Возвращает dict: reply, emotion, intensity, suggest, ids.

    Модель может запросить разделы методички (read_sections) — тогда делается один
    доп. вызов с их текстом; цитировать разделы разрешено.
    """
    hits = search(concepts, query, limit)
    ctx = "\n".join(f"- {c['id']} {c['name']}: {c['essence']}" for c in hits)
    found = _guide_context(query)
    system = SYSTEM + ("\n\n---\nПРАВИЛА ПЕРСОНАЖА:\n" + persona_text if persona_text else "")
    if motifs:
        from .motifs import prompt_block
        b = prompt_block(motifs, min_uses=1, max_uses=2, where="ответ")
        if b:
            system += "\n\n---\n" + b
    pre = ""
    if brief:
        pre += ("КОНСПЕКТ РАЗБОРА (тяжёлый критик уже прочитал рассказ; опирайся на это "
                "в дальнейшем обсуждении):\n" + brief + "\n\n")
    if history:
        pre += "НЕДАВНИЙ ДИАЛОГ:\n" + "\n".join(history) + "\n\n"
    user = (f"{pre}РЕПЛИКА ПОЛЬЗОВАТЕЛЯ: {query}\n\n"
            f"ОГЛАВЛЕНИЕ МЕТОДИЧКИ (можно запросить раздел или статью по названию):\n{_guide_toc()}\n\n"
            f"РЕЛЕВАНТНЫЕ СТАТЬИ:\n{found}\n\n"
            f"КОНЦЕПЦИИ (подсказка, если уместны):\n{ctx}\n\n"
            "Ответь JSON по схеме (при необходимости — с полем read_sections).")
    d = _ask(provider, model, system, user, temperature)

    if allow_read and isinstance(d, dict) and d.get("read_sections"):
        extra = _pick_sections(d.get("read_sections"))
        if extra:
            user2 = (user + f"\n\nЗАПРОШЕННЫЕ РАЗДЕЛЫ МЕТОДИЧКИ (прочти; можешь процитировать "
                            f"фрагмент или ВЕСЬ раздел, если уместно; укажи раздел §Название):\n"
                            f"{extra}\n\nОтветь финальным JSON по схеме.")
            d2 = _ask(provider, model, system, user2, temperature)
            if isinstance(d2, dict) and d2.get("reply"):
                d = d2

    emo = d.get("emotion") if d.get("emotion") in EMOTIONS else "внимательна"
    try:
        inten = max(1, min(3, int(d.get("intensity", 2))))
    except Exception:
        inten = 2
    return {"reply": (d.get("reply") or "").strip(),
            "emotion": emo,
            "intensity": inten,
            "suggest": bool(d.get("suggest_analysis")),
            "ids": [c["id"] for c in hits]}
