# -*- coding: utf-8 -*-
"""Лист персонажа (persona.txt): текст для промптов, мета (имя/роль, D-204/D-205) и тон (D-251)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "persona.txt"
FALLBACK = ROOT / "docs" / "PERSONA.md"
TONE = {"энтузиазм": ("enthusiasm", 0.97), "обидчивость": ("offense", 0.10), "язвительность": ("sass", 0.35)}
_TONE_PART = re.compile(r"(?ms)^##[ \t]*Тон\b.*?(?=^##|\Z)")


def _read():
    for p in (FILE, FALLBACK):
        try:
            t = p.read_text(encoding="utf-8").strip()
            if t:
                return t
        except Exception:
            pass
    return ""


def without_tone(text):
    """Лист без раздела «## Тон»: числа модель получает отдельной строкой."""
    return _TONE_PART.sub("", text)


def load_text(limit=4000):
    """Текст персонажа из persona.txt (фолбэк — docs/PERSONA.md), без раздела «## Тон»."""
    return without_tone(_read())[:limit]


def tone(text=None):
    """{enthusiasm, offense, sass} из раздела «## Тон»; чего там нет или с ошибкой — обычное значение."""
    out = {key: usual for key, usual in TONE.values()}
    part = _TONE_PART.search(_read() if text is None else text)
    for name, v in re.findall(r"(?m)^\s*[-*]\s*(\w+)\s*[:=—-]\s*(\d+(?:[.,]\d+)?)", part.group(0) if part else ""):
        if name.lower() in TONE:
            out[TONE[name.lower()][0]] = min(1.0, float(v.replace(",", ".")))
    return out


def tone_line():
    t = tone()
    return f"тон: энтузиазм={t['enthusiasm']}, обидчивость={t['offense']}, язвительность={t['sass']}"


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


NO_GENDER = "без указания рода: не «ты написал» и не «ты сделала», а «у тебя вышло», «в рассказе есть»"


def user_line(user=None):
    """Строка про автора: пол, имя и ласковые обращения (config.load_user; D-204/D-207)."""
    u = user or {}
    name = (u.get("name") or "").strip()
    g = (u.get("gender") or "").strip().lower()
    who = {"m": "автор — мужчина", "f": "автор — женщина", "n": "пол автора неизвестен"}.get(g, "пол автора неизвестен")
    rod = {"m": "в мужском роде", "f": "в женском роде", "n": NO_GENDER}.get(g, NO_GENDER)
    s = f"АВТОР: {who}; обращайся к автору на «{'вы' if u.get('formal') else 'ты'}», {rod}"
    if u.get("formal"):
        s += " («вы» везде, даже если в правилах и примерах стоит «ты»)"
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
    return head + txt + "\n\n" + tone_line() + " (по шкале от 0 до 1)\n" + user_line(user)
