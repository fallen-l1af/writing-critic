# -*- coding: utf-8 -*-
"""Языковой пак: lang/<код>/ (DECISIONS D-23)."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANG_DIR = ROOT / "lang"


def available():
    if not LANG_DIR.exists():
        return []
    return sorted(p.name for p in LANG_DIR.iterdir()
                  if p.is_dir() and (p / "meta.toml").exists())


def _lines(path):
    if not path.exists():
        return []
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(ln)
    return out


class LangPack:
    def __init__(self, code):
        base = LANG_DIR / code
        if not (base / "meta.toml").exists():
            raise FileNotFoundError(
                f"Нет языкового пака «{code}». Доступны: {available() or '—'}")
        self.code = code
        with open(base / "meta.toml", "rb") as f:
            self.meta = tomllib.load(f)
        self.name = self.meta.get("name", code)
        self.abbrev = self.meta.get("abbreviations", [])
        self.open_quote = self.meta.get("open_quote", "«")
        self.close_quote = self.meta.get("close_quote", "»")
        self.dash = self.meta.get("dash", "—")
        self.stopwords = set(w.lower() for w in _lines(base / "stopwords.txt"))
        self.crutch = [w.lower() for w in _lines(base / "crutch_words.txt")]
        self.cliches = [w.lower() for w in _lines(base / "cliches.txt")]
        self.filters = [w.lower() for w in _lines(base / "filter_words.txt")]
        self.speech = [w.lower() for w in _lines(base / "speech_verbs.txt")]
        self.not_adverbs = set(w.lower() for w in _lines(base / "not_adverbs.txt"))

    def split_sentences(self, text):
        """Грубое, но устойчивое разбиение на предложения (с защитой сокращений)."""
        t = text
        marks = {}
        for i, ab in enumerate(self.abbrev):
            token = f"\u0001{i}\u0001"
            marks[token] = ab
            t = t.replace(ab, token)
        parts = re.split(r'(?<=[.!?…])\s+(?=[«"„(A-ZА-ЯЁ0-9])', t)
        out = []
        for p in parts:
            for token, ab in marks.items():
                p = p.replace(token, ab)
            p = p.strip()
            if p:
                out.append(p)
        return out


def load(code):
    return LangPack(code)
