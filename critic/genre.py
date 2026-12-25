# -*- coding: utf-8 -*-
"""Первый короткий запрос: жанр, чтобы отобрать вопросы (D-54), и чем кончилось начатое дело, чтобы заметить обрыв (D-264)."""

import json
import re

GENRES = ["literary", "comedy", "satire", "drama", "tragedy", "mystery", "crime",
          "noir", "thriller", "horror", "romance", "romcom", "fantasy", "urban-fantasy",
          "sf", "hard-sf", "space-opera", "time-travel", "dystopia", "post-apocalyptic",
          "alternate-history", "historical", "gothic", "weird", "spy", "heist", "war",
          "survival", "adventure", "western", "myth", "fable", "folk-tale", "parable",
          "magical-realism", "slice-of-life", "coming-of-age", "children", "middle-grade",
          "young-adult", "epic", "cozy-mystery", "hardboiled", "procedural", "melodrama",
          "slipstream", "surreal", "cyberpunk"]

# Дописан ли рассказ, спрашиваем здесь: среди других вопросов о замысле модель оправдывала обрыв «открытым финалом» (проба 2026-12-25)
SYSTEM = (
    "Прочитай рассказ и ответь на два вопроса. Верни ТОЛЬКО JSON, в одну строку: "
    '{"question":"…","answer":"…","last":"…","stops":"end или middle","genre":["…"]}.\n'
    "question — главный вопрос, с которым читатель ждёт конца: чем кончится дело, которое герой начал. Возьми его из первой половины рассказа.\n"
    "answer — дословная цитата, 3–10 слов подряд, из которой видно, чем это дело кончилось: удалось, сорвалось или герой от него отказался. "
    "Такого места нет — пустая строка. Не додумывай за автора, не ищи метафор и не вспоминай, чем кончается известный рассказ: суди только "
    "по этому тексту.\n"
    "last — последняя фраза. stops: end — на ней дело или разговор закончены, пусть финал и грустный или открытый; middle — на ней ещё "
    "что-то происходит, и следующая фраза напрашивается.\n"
    "genre — 1–3 жанра, строго из списка: " + ", ".join(GENRES) + ". Неясно — пустой список."
)


def _parse(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\n?|\n?```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        return json.loads(m.group(0)) if m else {}


def read(provider, model, text, temperature=0.0):
    """(жанры, ended). ended — закончен ли рассказ: {value: complete | unfinished | forgotten, evidence, asked} или None."""
    raw = provider.chat(model, [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": f"ТЕКСТ:\n\"\"\"\n{text}\n\"\"\""}],
                        temperature=temperature, json_mode=True)
    d = _parse(raw)
    d = d if isinstance(d, dict) else {}
    g = d.get("genre")
    return [x for x in g if x in GENRES][:3] if isinstance(g, list) else [], _ended(d, text)


def detect(provider, model, text, temperature=0.0):
    return read(provider, model, text, temperature)[0]


def _ended(d, text):
    asked, answer = (" ".join(str(d.get(k) or "").split()) for k in ("question", "answer"))
    if not asked or "answer" not in d or d.get("stops") not in ("end", "middle"):
        return None
    value = "unfinished" if d["stops"] == "middle" else "complete" if answer else "forgotten"
    last = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", text) if re.search(r"\w", x)]
    return {"value": value, "evidence": last[-1] if last else "", "asked": asked}
