# -*- coding: utf-8 -*-
"""Автоопределение жанра (лёгкая модель) — чтобы включить фильтр по жанру (D-54)."""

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

SYSTEM = ("Определи 1–3 жанра текста. Верни ТОЛЬКО JSON {\"genre\": [\"...\"]} — "
          "значениями строго из списка: " + ", ".join(GENRES) +
          ". Если неясно — пустой список.")


def _parse(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\n?|\n?```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        return json.loads(m.group(0)) if m else {}


def detect(provider, model, text, temperature=0.0):
    raw = provider.chat(model, [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": f"ТЕКСТ:\n\"\"\"\n{text}\n\"\"\""}],
                        temperature=temperature, json_mode=True)
    d = _parse(raw)
    g = d.get("genre") if isinstance(d, dict) else None
    if not isinstance(g, list):
        return []
    return [x for x in g if x in GENRES][:3]
