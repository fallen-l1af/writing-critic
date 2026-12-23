# -*- coding: utf-8 -*-
"""«Образы» персонажа (motifs) — темы для шуток и метафор с consistency.

Список тем живёт **в редактируемом листе характера** `persona.txt` (раздел «## Образы для
шуток», строки вида «- имя — в чём комизм»). На каждую сессию выбирается **1 главный образ
и 1 вспомогательный**; шутки и метафоры держатся вокруг них (не больше 3 упоминаний за отзыв).
"""

import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERSONA = ROOT / "persona.txt"


def load():
    """Список образов из persona.txt: [{'name','note'}] (раздел «## Образы …»)."""
    try:
        text = PERSONA.read_text(encoding="utf-8")
    except Exception:
        return []
    items, inside = [], False
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("##"):
            inside = "образ" in s.lower()
            continue
        if not inside or not s.startswith("-"):
            continue
        body = s[1:].strip()
        if "—" in body:
            name, note = body.split("—", 1)
        elif " - " in body:
            name, note = body.split(" - ", 1)
        else:
            name, note = body, ""
        name = name.strip()
        if name:
            items.append({"name": name, "note": note.strip()})
    return items


def pick(n_other=1, seed=None):
    """Выбрать образы на сессию: {'main': имя, 'others': [имена]}."""
    items = load()
    if not items:
        return {"main": "", "others": []}
    rnd = random.Random(seed) if seed is not None else random
    n = min(1 + max(0, n_other), len(items))
    chosen = rnd.sample(items, n)
    return {"main": chosen[0]["name"], "others": [c["name"] for c in chosen[1:]]}


def notes(names):
    by = {i["name"]: i.get("note", "") for i in load()}
    return [f"{n} — {by.get(n, '')}".strip(" —") for n in (names or [])]


def label(sel):
    """Короткая подпись для UI: «главный: X; ещё: Y, Z»."""
    if not sel or not sel.get("main"):
        return ""
    out = "главный: " + sel["main"]
    if sel.get("others"):
        out += "; ещё: " + ", ".join(sel["others"])
    return out


def prompt_block(sel, min_uses=2, max_uses=4, where="отзыв", metaphors=None):
    """Блок промпта: главный образ (чаще) + вспомогательные (реже), с лимитом употреблений."""
    if not sel or not sel.get("main"):
        return ""
    main = sel["main"]
    others = [o for o in (sel.get("others") or []) if o]
    main_note = notes([main])[0]
    txt = ("ТВОИ СЕГОДНЯШНИЕ ОБРАЗЫ для шуток и метафор: главный — " + main_note)
    if others:
        txt += "; вспомогательный — " + "; ".join(notes(others))
    txt += (". Это твой юмор на сегодня: шути через эти образы — "
            f"не меньше {min_uses} и не больше {max_uses} раз за {where}. Главный образ — чаще, "
            "вспомогательный — реже. Называй САМ образ, а не только его свойство: «крокодильи "
            "зубы», «зубы как у крокодила», «щёлкает зубами, как крокодил». Свойство без имени "
            "образа (просто «зубы») за упоминание не считается.")
    if metaphors:
        txt += (f" Но КРАСИВЫХ СРАВНЕНИЙ и метафор — заметно меньше: не больше {metaphors} "
                "на отзыв (шутить — можно, сравнивать — редко).")
    txt += " К месту и в характере; не объясняй образы и не перечисляй списком."
    return txt
