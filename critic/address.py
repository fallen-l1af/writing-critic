# -*- coding: utf-8 -*-
"""Подсказки программы говорят с автором так, как он выбрал в «Как к тебе обращаться» (D-251).

Варианты пишутся прямо в строке: [ты|вы] или [мужской|женский|пол не указан|вы]. То же на странице — `you` в web/dom.js.
"""

import re

_PICK = re.compile(r"\[([^\[\]|]*(?:\|[^\[\]|]*){1,3})\]")


def you(text, user=None):
    """Выбрать варианты под автора (`config.load_user`)."""
    u = user or {}
    gender = {"m": 0, "f": 1}.get(u.get("gender"), 2)

    def pick(m):
        v = m.group(1).split("|")
        if len(v) == 2:
            return v[bool(u.get("formal"))]
        return v[3 if u.get("formal") else gender] if len(v) == 4 else m.group(0)
    return _PICK.sub(pick, text)


def greeting(user=None):
    """Первые слова в чате: по имени и в нужном роде."""
    name = (user or {}).get("name")
    return you((f"{name}, если" if name else "Если")
               + " [написал|написала|получилось|вы написали] что-то крутое, [жми|жмите] «Разобрать рассказ». Если [хочешь|хотите] "
                 "просто поговорить или обсудить разобранное, не [стесняйся|стесняйтесь] — кнопка «Поболтать» для этого и создана.",
               user)
