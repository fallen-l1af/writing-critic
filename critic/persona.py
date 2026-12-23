# -*- coding: utf-8 -*-
"""Лист персонажа (persona.txt): текст для промптов и мета (имя/роль), D-204/D-205."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "persona.txt"
FALLBACK = ROOT / "docs" / "PERSONA.md"


def load_text(limit=4000):
    """Текст персонажа из persona.txt (фолбэк — docs/PERSONA.md)."""
    for p in (FILE, FALLBACK):
        try:
            t = open(p, encoding="utf-8").read().strip()
            if t:
                return t[:limit]
        except Exception:
            pass
    return ""


def save(text):
    """Записать лист персонажа (правка из окна или со страницы)."""
    FILE.write_text(text.rstrip() + "\n", encoding="utf-8")


def meta(text=None):
    """{name, role} из строк «- имя: …» / «- роль: …»."""
    t = text if text is not None else load_text(100000)
    out = {"name": "", "role": ""}
    for ln in (t or "").split("\n"):
        m = re.match(r"\s*[-*]\s*(имя|роль)\s*[:—-]\s*(.+?)\s*$", ln, re.I)
        if m:
            out["name" if m.group(1).lower() == "имя" else "role"] = m.group(2).strip()
    return out


def user_line(user=None):
    """Строка про автора: пол, имя и ласковые обращения (config.load_user; D-204/D-207)."""
    u = user or {}
    name = (u.get("name") or "").strip()
    g = (u.get("gender") or "").strip().lower()
    who = {"m": "автор — мужчина", "f": "автор — женщина", "n": "пол автора неизвестен"}.get(g, "пол автора неизвестен")
    rod = {"m": "мужском роде", "f": "женском роде", "n": "без указания рода"}.get(g, "без указания рода")
    s = f"АВТОР: {who}; обращайся к автору в {rod}"
    if name:
        s += f"; можешь обращаться по имени — {name}"
        pets = [p for p in (u.get("pet_names") or []) if p] if u.get("pet_names_on") else []
        if pets:
            s += (f" — или ласково: {', '.join(pets)} (бери формы только отсюда, не придумывай "
                  "новых; ласковых обращений — одно-два на весь отзыв, к месту, а в диалоге — "
                  "не в каждом ответе)")
    return s + "."


def for_prompt(user=None, limit=1800):
    """Готовый блок персонажа для промпта: имя/роль + лист + строка про автора."""
    txt = load_text(limit)
    m = meta(load_text(100000))
    head = ""
    if m["name"] or m["role"]:
        head = (f"Тебя зовут {m['name'] or 'Поли'}; твоя роль — {m['role'] or 'драматург'}.\n")
    return head + txt + "\n\n" + user_line(user)
