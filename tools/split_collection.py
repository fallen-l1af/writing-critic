#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
split_collection.py — разбить сборник рассказов на отдельные файлы.

По умолчанию все рассказы хранятся отдельно (см. docs/DECISIONS.md).
Стратегия: в тексте есть блок CONTENTS со списком заголовков; сами рассказы
начинаются строками-заголовками (в верхнем регистре), совпадающими со списком.

Запуск:
    python tools/split_collection.py <collection.txt> --out <dir> \
        [--lang en] [--license PD] [--author chekhov]
"""

import argparse
import os
import re
import sys
import unicodedata


def slugify(s):
    s = s.lower()
    s = unicodedata.normalize("NFKD", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "story"


def find_titles(lines):
    idx = next((i for i, l in enumerate(lines)
                if l.strip().upper() == "CONTENTS"), None)
    if idx is None:
        sys.exit("Не найден блок CONTENTS")
    titles = []
    for l in lines[idx + 1:]:
        if not l.strip():
            if titles:
                break
            continue
        titles.append(l.strip())
    return titles


def split(lines, titles):
    ci = next(i for i, l in enumerate(lines) if l.strip().upper() == "CONTENTS")
    # после блока CONTENTS первый заголовок встречается ещё раз в списке, затем — в теле
    cand = [i for i, l in enumerate(lines) if i > ci and l.strip() == titles[0]]
    body_start = cand[1] if len(cand) > 1 else cand[0]
    stories, cur, buf, idx = [], None, [], 0
    for i in range(body_start, len(lines)):
        s = lines[i].strip()
        if idx < len(titles) and s == titles[idx]:
            if cur is not None:
                stories.append((cur, "\n".join(buf).strip()))
            cur, buf, idx = s, [], idx + 1
            continue
        if cur is not None:
            buf.append(lines[i])
    if cur is not None:
        stories.append((cur, "\n".join(buf).strip()))
    return stories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("collection")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--license", default="PD")
    ap.add_argument("--author", default="unknown")
    args = ap.parse_args()

    lines = open(args.collection, encoding="utf-8").read().splitlines()
    titles = find_titles(lines)
    stories = split(lines, titles)
    os.makedirs(args.out, exist_ok=True)
    made = []
    for title, body in stories:
        name = f"{args.lang}-{args.license}_{args.author}-{slugify(title)}.txt"
        path = os.path.join(args.out, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"{title}\n\n{body}\n")
        made.append(name)
    print(f"titles={len(titles)} stories={len(stories)} written={len(made)}")
    for m in made:
        print("  ", m)
    if len(stories) != len(titles):
        print("WARN: число рассказов ≠ числу заголовков — проверьте вручную")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
