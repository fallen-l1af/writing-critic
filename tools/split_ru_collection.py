#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
split_ru_collection.py — разбить русский сборник (cp1251, Royallib и т.п.) на рассказы.

Признак нового рассказа: строка вида «Original Title (1957)» (латиница + год в скобках).
Русское название — начало того же абзаца. По умолчанию все рассказы — отдельными файлами.

Запуск:
    python tools/split_ru_collection.py <collection.txt> --out <dir> \
        [--lang ru] [--license personal] [--author asimov]
"""

import argparse
import os
import re
import sys
import unicodedata

YEAR = re.compile(r"\(\s*(19|20)\d{2}\s*\)")
LATIN = re.compile(r"[A-Za-z]")
TRANS = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'ж': 'zh',
    'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o',
    'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'ts',
    'ч': 'ch', 'ш': 'sh', 'щ': 'sch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu',
    'я': 'ya', '–': '-', '—': '-', '«': '', '»': '', '“': '', '”': '', '’': '',
}


def slugify(s):
    s = "".join(TRANS.get(ch, TRANS.get(ch.lower(), ch)) for ch in s.lower())
    s = unicodedata.normalize("NFKD", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "story"


def read_text(path):
    raw = open(path, "rb").read()
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        t = raw.decode("cp1251", "replace")   # Windows-1251 (Royallib и т.п.)
    return t.replace("\x85", "\n").replace("\r\n", "\n").replace("\r", "\n")


def find_starts(lines):
    markers = [i for i, l in enumerate(lines) if YEAR.search(l) and LATIN.search(l)]
    starts = []
    for m in markers:
        k = m - 1
        while k >= 0 and lines[k].strip() == "":   # вверх через пустые
            k -= 1
        while k > 0 and lines[k - 1].strip() != "":  # до начала абзаца
            k -= 1
        block = k
        title = None
        for t in range(block, m):
            s = lines[t].strip()
            if s and not s.startswith("("):
                title = s
                break
        if title is None:                       # нет русского заголовка — берём латинский
            title = YEAR.sub("", lines[m]).strip() or "story"
        starts.append((block, title))
    return starts


NOISE = re.compile(r"^(Часть\b|Рассказы\b|От издательства|Оглавление|Содержание|"
                   r"Продолжение|Окончание|Айзек Азимов|Избранное|\d+\s*(\(|$))")


def find_starts_best(lines):
    """Best-effort: заголовок = короткая строка между пустыми (для сборников без маркеров)."""
    cand = []
    for i, l in enumerate(lines):
        s = l.strip()
        if not s or len(s) > 60 or l.startswith((" ", "\t")):
            continue
        if not re.match(r"^[«\"А-ЯЁ]", s) or s[-1] in ".!?…:;,":
            continue
        if NOISE.match(s):
            continue
        if not (i == 0 or lines[i - 1].strip() == ""):
            continue
        if not (i + 1 < len(lines) and lines[i + 1].strip() == ""):
            continue
        cand.append((i, s))
    return cand


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("collection")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="ru")
    ap.add_argument("--license", default="personal")
    ap.add_argument("--author", default="asimov")
    ap.add_argument("--best-effort", action="store_true",
                    help="эвристика без маркеров (может резать неточно)")
    args = ap.parse_args()

    lines = read_text(args.collection).split("\n")
    starts = find_starts_best(lines) if args.best_effort else find_starts(lines)
    if not starts:
        print(f"WARN: маркеры рассказов не найдены в {args.collection}")
        return 1

    os.makedirs(args.out, exist_ok=True)
    made = []
    for j, (start, title) in enumerate(starts):
        end = starts[j + 1][0] if j + 1 < len(starts) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        name = f"{args.lang}-{args.license}_{args.author}-{slugify(title)}.txt"
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as f:
            f.write(body + "\n")
        made.append(name)
    print(f"stories={len(made)} from {os.path.basename(args.collection)}")
    for m in made:
        print("  ", m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
