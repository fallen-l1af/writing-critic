# -*- coding: utf-8 -*-
"""Режим советника/чата (лёгкая модель) + маршрутизация «гибрид C».

Лёгкая модель отвечает и возвращает структуру: reply, emotion, intensity,
suggest_analysis (мягкая подсказка «похоже на рассказ»). Тяжёлую модель сама НЕ зовёт.
"""

import json
import re
from pathlib import Path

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
    "Если тебе нужен конкретный раздел — верни его название(я) в поле read_sections "
    "(иначе пустой список). "
    "Ты можешь ШУТИТЬ и предлагать безумные, неожиданные идеи (например, радикально "
    "переписать сцену, добавить абсурдную деталь, спародировать приём). Когда в ответе "
    "есть шутка или такая безумная идея — ставь emotion \"озорство\" (и intensity 2–3); "
    "для серьёзных советов используй спокойные эмоции (внимательна/задумчива и т.п.)."
)


def _guide_sections():
    try:
        txt = GUIDE.read_text(encoding="utf-8")
    except Exception:
        return []
    return re.split(r"(?m)^## ", txt)[1:]          # каждая секция начинается с заголовка


def _guide_toc():
    out = []
    for s in _guide_sections():
        title = s.split("\n", 1)[0].strip()
        out.append("## " + title)
    return "\n".join(out)


def _pick_sections(names, limit=3):
    """Текст запрошенных моделью разделов методички (по вхождению в заголовок)."""
    secs = _guide_sections()
    got = []
    for want in (names or [])[:limit]:
        w = str(want).lower().strip().lstrip("# ")
        for s in secs:
            if w and w in s.split("\n", 1)[0].lower():
                got.append("## " + s)
                break
    return "\n\n".join(got)


# facet → разделы методички (для точечной подсказки голосу по топ-находкам)
_FACET_SECTIONS = {
    "prose": ["Проза: показ", "Проза: язык"],
    "imagery": ["Проза: показ"],
    "dialogue": ["Диалог"],
    "immersion": ["Мир и погружение"],
    "narration": ["Повествование"],
    "hook": ["Завязка и финал"],
    "ending": ["Завязка и финал"],
    "architecture": ["Структура: каркасы", "Структура: модели героя", "Структура: альтернативы"],
    "arc": ["Персонаж: дуги"],
    "character-appeal": ["Персонаж: вовлечение", "Персонаж: типы"],
    "theme": ["Тема"],
    "tension-rhythm": ["Напряжение: волна", "Напряжение: обещание"],
    "pacing": ["Напряжение: волна"],
    "tone": ["Тон и юмор"],
    "humor": ["Тон и юмор", "Жанр: комедия"],
    "genre-contract": ["Завязка и финал", "Жанр: детектив"],
    "worldbuilding": ["Мир и погружение", "Жанр: фэнтези"],
    "audience": ["Тон и юмор"],
}


# каркас → раздел методички (D-190)
_STRUCTURE_SECTIONS = {
    "three-act": "Структура: каркасы",
    "five-act": "Структура: каркасы",
    "freytag": "Структура: каркасы",
    "kishotenketsu": "Структура: альтернативы",
    "story-circle": "Структура: модели героя",
    "hero-journey": "Структура: модели героя",
    "mice": "Структура: альтернативы",
    "story-spine": "Структура: альтернативы",
}


def guide_for_findings(facets, limit=2, max_chars=2500, structures=None):
    """Текст разделов методички, релевантных перечисленным facet'ам (для голоса).
    Обрезается до max_chars, чтобы не раздувать промпт голосовой модели."""
    wanted = []
    for st in (structures or []):
        key = _STRUCTURE_SECTIONS.get(str(st))
        if key and key not in wanted:
            wanted.append(key)
    for f in (facets or []):
        for key in _FACET_SECTIONS.get(str(f), []):
            if key not in wanted:
                wanted.append(key)
    txt = _pick_sections(wanted, limit=limit)
    return txt[:max_chars].rstrip() if txt else txt


def _guide_context(query, budget=8000):
    """Релевантные разделы методички docs/WRITING_GUIDE.md под запрос."""
    try:
        txt = GUIDE.read_text(encoding="utf-8")
    except Exception:
        return ""
    secs = re.split(r"(?m)^## ", txt)
    words = {w for w in re.findall(r"[A-Za-zА-Яа-яЁё\-]{4,}", query.lower())}
    scored = []
    for s in secs[1:]:
        body = "## " + s
        sc = sum(1 for w in words if w in body.lower())
        scored.append((sc, body))
    scored.sort(key=lambda x: -x[0])
    out = [secs[0][:1500]]                 # короткая преамбула (принципы)
    total = len(out[0])
    for sc, body in scored:
        if total + len(body) > budget:
            continue
        out.append(body)
        total += len(body)
        if total >= budget * 0.8:
            break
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
    guide = _guide_context(query)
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
            f"ОГЛАВЛЕНИЕ МЕТОДИЧКИ (можно запросить раздел):\n{_guide_toc()}\n\n"
            f"РЕЛЕВАНТНЫЕ РАЗДЕЛЫ:\n{guide}\n\n"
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
