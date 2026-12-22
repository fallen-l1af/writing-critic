# -*- coding: utf-8 -*-
"""«Образы» персонажа (motifs) — для шуток и метафор с consistency.

На каждую сессию выбираются 2–3 образа из `knowledge/motifs.txt` и передаются модели
(голосу и чату): шутки и сравнения опираются на них, повторяются 1–3 раза и не объясняются.
Так неожиданные метафоры («драматическая чайка») выглядят намеренными и последовательными.
"""

import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "knowledge" / "motifs.txt"


def _read_meta(p):
    meta = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        k, v = s.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta


def load():
    """Список образов: [{'id','name','note'}]."""
    if not FILE.exists():
        return []
    items, cur = [], None
    for ln in FILE.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if s.startswith("- id:"):
            if cur:
                items.append(cur)
            cur = {"id": s.split(":", 1)[1].strip()}
        elif cur is not None and s.startswith("name:"):
            cur["name"] = s.split(":", 1)[1].strip().strip('"')
        elif cur is not None and s.startswith("note:"):
            cur["note"] = s.split(":", 1)[1].strip().strip('"')
    if cur:
        items.append(cur)
    return [i for i in items if i.get("name")]


def pick(n=3, seed=None):
    """Выбрать n образов (для сессии). Возвращает список имён."""
    items = load()
    if not items:
        return []
    rnd = random.Random(seed) if seed is not None else random
    n = max(1, min(n, len(items)))
    return [i["name"] for i in rnd.sample(items, n)]


def notes(names):
    """Подсказки (комизм) для выбранных образов: «имя — note»."""
    by = {i["name"]: i.get("note", "") for i in load()}
    return [f"{n} — {by.get(n, '')}".strip(" —") for n in (names or [])]


def prompt_block(names, limit=6):
    """Блок для промпта модели (или пустая строка)."""
    if not names:
        return ""
    lines = "; ".join(notes(names)[:limit])
    return ("ТВОИ СЕГОДНЯШНИЕ ОБРАЗЫ для шуток и метафор: " + lines +
            ". Опирайся на них (1–3 раза), к месту и в характере; не объясняй их и не перечисляй "
            "списком — это твои привычные сравнения на сегодня.")
