# -*- coding: utf-8 -*-
"""Режим советника/чата (лёгкая модель) + маршрутизация «гибрид C».

Лёгкая модель отвечает и возвращает структуру: reply, emotion, intensity,
suggest_analysis (мягкая подсказка «похоже на рассказ»). Тяжёлую модель сама НЕ зовёт.
"""

import json
import re
from pathlib import Path

from . import case as case_mod
from . import guide, voice
from .provider import size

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

TALK = (
    "\n\n---\nРАЗГОВОР О РАССКАЗЕ. Ты уже прочитала рассказ и написала отзыв, теперь болтаешь о нём с автором.\n"
    "• Сначала ответь на то, о чём спросили; вопросов два — ответь на оба. Спросили о слабых местах или о том, что править, — назови все ГЛАВНЫЕ МЕСТА ДЛЯ ПРАВКИ в том же порядке, "
    "даже если уже говорила о них. Просят выбрать одно — выбери то, что поможет остальным, и скажи, что именно оно даст каждому из них.\n"
    "• Спросили, почему ты так решила, — назови строчки рассказа, которые тебя навели (они стоят у ЗАДУМКИ), и что ты в них увидела; «просто почувствовала» — не ответ.\n"
    "• Спросили, можно ли понять рассказ иначе, — возьми одну другую догадку о задумке, а не перечень, и перескажи рассказ с ней: какие две-три сцены тогда становятся главными и почему.\n"
    "• Спросили о самом напряжённом месте — назови сцену и скажи, что герой может в ней потерять и почему раньше это было не так страшно.\n"
    "• Просят рассказать ещё — возьми одно-два места из списков «ЕЩЁ НЕ СКАЗАНО», начиная с верхнего. О том, что "
    "мешает, скажи, почему это важно для рассказа, и придумай пример, как исправить, — кто, что делает, в какой сцене. То, что удалось, похвали и объясни, чем оно "
    "хорошо: недостатков в нём не ищи и советов не давай. Весь список не вываливай, предложи продолжить.\n"
    "• Автор не согласен с замечанием — признай, в чём он прав, объясни, что почувствовала ты как читатель, и оставь решение за ним.\n"
    "• Новых слабых мест не придумывай: всё, что нашлось, есть в списках. Того, что уже обсудили, не повторяй. До 150 слов.\n"
    "• Автор сделал что-то нарочно или спрашивает, есть ли способ лучше, — одной похвалы мало: скажи, что это даёт рассказу и чего читатель при этом лишается, а потом покажи хотя бы один другой способ "
    "на его же сцене (кто, что делает) и что он прибавит и отнимет. Что выбрать, решает автор.\n"
    "• Спросили о том, чего в разборе нет, — ответь по самому рассказу и честно скажи, что это твоё впечатление.\n"
    "• Совет должен подходить этому рассказу и его настроению. Безумные идеи — только если автор сам о них просит.\n"
    "• Советуешь событие — сначала найди это место в рассказе и скажи, как там сейчас. Такое там уже есть — не советуй его, а предложи, как усилить.\n"
    "• Пояснения в списках — для тебя: говори своими словами, о том, что делают герои, без слов из учебника.\n"
    "• Сроки, возраст, кто что сделал, где и когда — только как в рассказе; два разных срока не смешивай. Не помнишь — найди в тексте.\n"
    "• Вопрос приписывает тебе то, чего ты не говорила, — скажи об этом прямо и не выдумывай недостаток, чтобы согласиться.\n"
    "• В «ёлочки» бери только слова рассказа, буква в букву. Пересказ и свои примеры — без кавычек.\n"
    "• Говори так, чтобы каждая фраза была понятна без остальных: героя называй по имени, у цитаты скажи, что ты в ней увидела. Шутка — твоя реакция на рассказ; "
    "образ для неё — не больше одного на ответ, не тот, что уже был в диалоге, и только если сразу ясно, чем он похож; нет такого — обойдись без образа. Сравнивай с собой или с героями, автора в пример не бери: не „если бы ты…“, а „как будто я…“. Статью методички называй по имени в «ёлочках», без кода.\n"
    "• В поле told верни номера мест из списков «ЕЩЁ НЕ СКАЗАНО» и «ОСТАЛЬНОЕ ИЗ РАЗБОРА», о которых рассказала в этом ответе.\n"
    "• Поле intent — только когда автор сам говорит, что он задумал, и это видно без догадок («нет, герой меняется», «я хотел напугать»): "
    "[{\"part\": \"часть\", \"value\": \"ответ\"}] из списка ЧАСТИ ЗАДУМКИ. Что при этом меняется в разборе, посчитает программа и спросит тебя ещё раз. "
    "Вопрос, сомнение («а если бы…», «может, …»), спор с замечанием — не поправка: тогда intent пустой. Непонятно, что автор задумал, — переспроси в reply.")
NEWS = ("Автор поправил тебя насчёт задумки, и разбор пересчитан. Расскажи живо, одним-двумя абзацами, до 150 слов: обрадуйся поправке, скажи, что снимаешь, что "
        "добавляешь и с чего теперь начать. Только то, что записано ниже: других перемен нет. К тому, что добавляешь, придумай пример — кто, что делает, в какой "
        "сцене. Фразы из списков не повторяй, перескажи по-своему: они для тебя. Пример должен подходить настроению рассказа, безумных "
        "идей не надо. Спорить с автором о его задумке тоже. Если автор в этой реплике сам назвал место, которое сделал нарочно, упрёк за него снимаешь и начинать с него "
        "правку не зовёшь, даже если оно стоит ниже: скажи, как эту же сцену сделать ещё сильнее при его задумке.")


_IMAGE = re.compile(r"(?<![а-яё])(?:как(?: будто| если бы)?|словно|будто) (?![а-яё]+ть(?:ся)?\b)(?!(?:он|она|оно|они|я|мы|ты|вы|это|бы|раз|только|так|и|в|на|у|с|к|по|от|из|за)\b)((?:[а-яё-]+ ){0,5}?[а-яё-]+)(?=[,.!?…:;)]| —|$)")


def _used_images(history, most=6):
    """Сравнения, которые Поли уже взяла в разговоре: «растянутый носок» вернулся через ответ, хотя правило это запрещало (D-284)."""
    got = [m.group(1) for ln in history or [] if ln.startswith("Критик: ") for m in _IMAGE.finditer(ln)]
    return list(dict.fromkeys(got))[-most:]


def _guide_full():
    try:
        return GUIDE.read_text(encoding="utf-8")
    except Exception:
        return ""


def _guide_text():
    return guide.brief(_guide_full())


def _step(p):
    """Подстатья для модели. Ссылка в ответе ведёт на главную статью: подстатьи кода не имеют (D-281)."""
    return f"### {p['owner']}\nШаг «{p['title']}» из этой статьи. В ответе называй статью «{p['owner']}».\n" + p["text"].split("\n", 1)[1].strip()


def _guide_sections():
    return re.split(r"(?m)^## ", _guide_text())[1:]          # каждая секция начинается с заголовка


def _guide_toc():
    out = []
    for s in _guide_sections():
        title = s.split("\n", 1)[0].strip()
        out.append("## " + title)
    return "\n".join(out)


def _pick_sections(names, limit=3):
    """Текст запрошенных моделью статей (по коду или названию), шагов («Путь героя: порог») либо разделов методички."""
    arts, secs, steps = guide.articles(_guide_text()), _guide_sections(), guide.parts(_guide_full())
    got = []
    for want in (names or [])[:limit]:
        w = str(want).lower().strip().lstrip("#§ ").rstrip(". ")
        if not w:
            continue
        owner, _, step = w.replace("«", "").replace("»", "").rpartition(": ")
        mine = [p for p in steps if p["title"].lower() == step and (not owner or owner == p["owner"].lower())]
        hit = next((a["text"] for a in arts if w.upper() in a["codes"] or w == a["title"].lower()), None) or (
            _step(mine[0]) if len(mine) == 1 else None) or next(
            ("## " + s for s in secs if w in s.split("\n", 1)[0].lower()), None) or next(
            (a["text"] for a in arts if w in a["title"].lower()), None)
        if hit and hit not in got:
            got.append(hit)
    return "\n\n".join(got)


def _guide_context(query, budget=8000, talk=()):
    """Статьи методички под реплику автора: шаги, о которых он спросил, потом статьи, названные своим термином, потом найденные по словам.

    Спросили о шаге — вместо всей главной статьи идёт его подстатья: точнее и короче (D-281).
    """
    md, steps = _guide_text(), guide.steps(_guide_full(), query, talk)
    owners = {p["owner"] for p in steps}
    arts = guide.articles(md)
    by, at = {c: a for a in arts for c in a["codes"]}, {a["n"]: a for a in arts}
    named = [by[c] for _, _, c in guide.links(query) + guide.refs(query) if c in by]
    out = []
    for a in [{"title": "", "text": _step(p)} for p in steps] + named + [at[f["n"]] for f in guide.search(guide.index(md), query)]:
        if a["title"] not in owners and a["text"] not in out and sum(map(len, out)) + len(a["text"]) <= budget:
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
         allow_read=True, brief="", history=None, motifs=None, case=None, user=None):
    """Ответ лёгкой модели. Возвращает dict: reply, emotion, intensity, suggest, ids, case.

    case — разбор, который помнит чат (critic/case.py): по нему Поли знает рассказ, свой отзыв и несказанное. В ответе он обновлён:
    отмечено рассказанное, учтена поправка замысла (на неё уходит второй запрос). brief — конспект чатов, сохранённых до D-269.

    Модель может запросить разделы методички (read_sections) — тогда делается один
    доп. вызов с их текстом; цитировать разделы разрешено.
    """
    hits = search(concepts, query, limit) if not case else []         # о рассказе говорят его словами: статьи тут невпопад
    ctx = "\n".join(f"- {c['id']} {c['name']}: {c['essence']}" for c in hits)
    limit_ = getattr(provider, "request_max", None)
    about = not case or set(guide.stems(query)) - set(guide.stems(case_mod.COMMON))          # «расскажи ещё»: статьи нашлись бы наугад
    found = _guide_context(query, 8000, history) if about and not (case and limit_) else ""
    system = SYSTEM + ("\n\n---\nПРАВИЛА ПЕРСОНАЖА:\n" + persona_text if persona_text else "")
    if motifs and not (case and sum(ln.startswith("Критик:") for ln in history or []) % 3):       # одна и та же шутка в каждом ответе надоедает
        from .motifs import prompt_block
        b = voice.tastes(motifs) if case else prompt_block(motifs, min_uses=1, max_uses=2, where="ответ")
        if b:
            system += "\n\n---\n" + b
    talk = "НЕДАВНИЙ ДИАЛОГ:\n" + "\n".join(history) + "\n\n" if history else ""

    def ask(system, before, after, extra=""):
        """Запрос, который поместится: рассказ и запрошенные статьи занимают то, что осталось."""
        room = limit_ - size([{"content": system + before + after}]) - 300 if limit_ else 10 ** 6
        extra = extra[:max(0, room)]
        body = case_mod.story(case, room - len(extra)) if case else ""
        return _ask(provider, model, system, before + (body + "\n\n" if body else "") + after + extra, temperature)

    pre = ""
    if case:
        pre = "\n\n".join(t for t in (case_mod.brief(case, full=not limit_), case_mod.about(case, query)) if t) + "\n\n"
    elif brief:
        pre = "КОНСПЕКТ РАЗБОРА (тяжёлый критик уже прочитал рассказ; опирайся на это в дальнейшем обсуждении):\n" + brief + "\n\n"
    images = _used_images(history) if case else []

    def after(found):
        return (f"{talk}РЕПЛИКА ПОЛЬЗОВАТЕЛЯ: {query}\n\n"
                + (f"ЧАСТИ ЗАДУМКИ (для поля intent):\n{case_mod.menu()}\n\n" if case else "")
                + f"ОГЛАВЛЕНИЕ МЕТОДИЧКИ (можно запросить раздел, статью или шаг схемы, например «Путь героя: порог»):\n{_guide_toc()}\n\n"
                + (f"РЕЛЕВАНТНЫЕ СТАТЬИ:\n{found}\n\n" if found else "")
                + (f"КОНЦЕПЦИИ (подсказка, если уместны):\n{ctx}\n\n" if ctx else "")
                + (f"ЭТИ СРАВНЕНИЯ УЖЕ БЫЛИ, не повторяй ни их, ни похожие: {'; '.join(images)}.\n\n" if images else "")
                + "Ответь JSON по схеме (при необходимости — с полем read_sections).")
    if case:                                          # место делим так: рассказ целиком, весь разбор по строке, и только потом статьи
        room = 10 ** 6
        if limit_:
            room = limit_ - size([{"content": system + TALK + pre + after("")}]) - 500
            room -= len(case["story"]) if len(case["story"]) <= min(room, voice.STORY_MAX) else min(voice.EXCERPT_MAX, room // 2)
        more = case_mod.fit(case_mod.rest(case, full=not limit_), room)
        pre += more
        if about and limit_:
            found = _guide_context(query, max(0, min(4000, room - len(more))), history)
    tail = after(found)
    was, d = case, ask(system + (TALK if case else ""), pre, tail)
    d = d if isinstance(d, dict) else {}

    said = case_mod.changes(d.get("intent")) if case else {}
    if said:
        case, news = case_mod.correct(case, said)
        d2 = ask(system, f"{NEWS}\n\n{news}\n\n", f"{talk}РЕПЛИКА АВТОРА: {query}\n\nОтветь JSON по схеме.")
        d = d2 if isinstance(d2, dict) and d2.get("reply") else d
    elif allow_read and d.get("read_sections"):
        extra = _pick_sections(d.get("read_sections"))
        if extra:
            d2 = ask(system + (TALK if case else ""), pre, tail + "\n\nЗАПРОШЕННЫЕ РАЗДЕЛЫ МЕТОДИЧКИ (прочти; можешь процитировать фрагмент или ВЕСЬ раздел, если "
                     "уместно; укажи раздел §Название). Ответь финальным JSON по схеме.\n", extra)
            if isinstance(d2, dict) and d2.get("reply"):
                d = d2
    ids = [c["id"] for c in hits]
    if case:
        if not said:
            told = d.get("told") if isinstance(d.get("told"), list) else []
            case = case_mod.tell(case, [int(n) for n in told if str(n).isdigit()])
        ids = case_mod.articles(was, case)
        d["reply"] = guide.uncoded(d.get("reply"))
        d["reply"] = voice.tidy(str(d.get("reply") or ""), case["story"], user, "\n".join([query, _guide_full(), *(history or [])]))

    emo = d.get("emotion") if d.get("emotion") in EMOTIONS else "внимательна"
    try:
        inten = max(1, min(3, int(d.get("intensity", 2))))
    except Exception:
        inten = 2
    return {"reply": (d.get("reply") or "").strip(),
            "emotion": emo,
            "intensity": inten,
            "suggest": bool(d.get("suggest_analysis")),
            "ids": ids,
            "case": case}
