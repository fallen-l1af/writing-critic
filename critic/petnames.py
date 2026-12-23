# -*- coding: utf-8 -*-
"""Ласковые обращения к автору: генерация моделью голоса и разбор списка (D-207)."""

import re

from .genre import _parse

MAX_GENERATED = 3
MAX_USER = 8
MAX_LEN = 24

SYSTEM = (
    "Ты придумываешь ласковые обращения к человеку по имени — так, как зовут близкую подругу "
    "или друга. Нужны 2–3 живые формы ИМЕННО этого имени: короткая разговорная (звательная) и "
    "уменьшительно-ласкательные. Пример: Даша → Даш, Дашенька, Дашуля. "
    "Только естественные, тёплые формы, подходящие к полу; без грубых и пренебрежительных "
    "(«Дашка»), без прозвищ и слов вроде «солнышко», без самого имени. Если имя редкое или это "
    "ник — дай столько естественных форм, сколько есть, не выдумывай нелепых. "
    "Верни ТОЛЬКО JSON {\"names\": [\"…\", \"…\"]}."
)

_GENDER = {"m": "мужской", "f": "женский"}


def parse_list(text, limit=MAX_USER):
    """Строка «Даш, Дашенька» (или список) → список обращений без пустых и повторов."""
    parts = text if isinstance(text, (list, tuple)) else re.split(r"[,;\n]", str(text or ""))
    out, seen = [], set()
    for p in parts:
        s = re.sub(r"\s+", " ", str(p)).strip(" \t\"'«»„“”.!")[:MAX_LEN].strip()
        if s and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s)
    return out[:limit]


def generate(provider, model, name, gender="", temperature=0.4, timeout=40):
    """2–3 ласковые формы имени от модели голоса. Пусто/мусор → ValueError."""
    name = str(name or "").strip()
    user = f"Имя: {name}\nПол: {_GENDER.get(gender, 'не указан')}"
    raw = provider.chat(model, [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": user}],
                        temperature=temperature, json_mode=True, timeout=timeout)
    try:
        d = _parse(raw or "")
    except ValueError:
        d = {}
    got = d.get("names") if isinstance(d, dict) else d
    got = [x for x in got if isinstance(x, str)] if isinstance(got, list) else []
    forms = [s[:1].upper() + s[1:] for s in parse_list(got)
             if re.fullmatch(r"[^\W\d_]+(?:[ \-’'][^\W\d_]+)*", s)
             and s.casefold() != name.casefold()]
    if not forms:
        raise ValueError("модель не вернула подходящих обращений")
    return forms[:MAX_GENERATED]
