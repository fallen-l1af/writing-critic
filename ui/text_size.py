# -*- coding: utf-8 -*-
"""Размеры текста, выбранные A+/A−: помним между запусками (D-219)."""

import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "text_size.txt")
DEFAULT = 12
LIMITS = {"ui": (9, 24), "guide": (9, 28)}      # интерфейс с перепиской / методичка


def clamp(name, size):
    lo, hi = LIMITS[name]
    return max(lo, min(hi, size))


def load(path=PATH):
    """{"ui": …, "guide": …}; нет файла или в нём ерунда — обычный размер."""
    out = {name: DEFAULT for name in LIMITS}
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return out
    for ln in lines:
        name, _, v = ln.partition("=")
        name = name.strip()
        try:
            if name in LIMITS:
                out[name] = clamp(name, int(v))
        except ValueError:
            pass
    return out


def save(ui, guide, path=PATH):
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"ui = {ui}\nguide = {guide}\n")
    except OSError:
        pass
