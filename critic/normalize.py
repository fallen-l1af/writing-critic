# -*- coding: utf-8 -*-
"""Нормализация текста и детерминированный хеш (VISION I1)."""

import hashlib
import re
import unicodedata


def normalize(text):
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = unicodedata.normalize("NFC", t)
    t = t.replace("\u00a0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.split("\n")]
    t = "\n".join(lines)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def content_hash(text):
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def words(text):
    return re.findall(r"[A-Za-zА-Яа-яЁё0-9ёЁ\-]+", text)
