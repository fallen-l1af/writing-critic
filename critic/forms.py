# -*- coding: utf-8 -*-
"""Классификатор формы (по признакам, локально). Жанр — предварительно."""

SCALE_BY_WORDS = [
    (300, "micro-fiction"),
    (1000, "flash"),
    (7500, "short"),
    (40000, "novella"),
]


def classify_scale(word_count):
    for limit, name in SCALE_BY_WORDS:
        if word_count < limit:
            return name
    return "novel"


def classify(clues):
    scale = classify_scale(clues.get("words", 0))
    return {
        "scale": scale,
        "genre": ["unclear"],   # уточнит genre.detect (multi); судья зеркалит в genre-contract.genre
        "clues": clues,
    }
