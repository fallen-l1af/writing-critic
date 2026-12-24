#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_bibliography.py — реестр литературы проекта.

Секция 1 (генерируется): источники концепций — из concepts.txt (author/source).
Секция 2 (константа): источники таксономии тегов/жанров.

Запуск:
    .venv/bin/python tools/gen_bibliography.py            # → concepts/bibliography.txt
    .venv/bin/python tools/gen_bibliography.py --stdout
"""

import os
import sys
from collections import defaultdict

try:
    import yaml
except ImportError:
    sys.exit("Нужен pyyaml: .venv/bin/pip install pyyaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONCEPTS = os.path.join(ROOT, "concepts", "concepts.txt")
OUT = os.path.join(ROOT, "concepts", "bibliography.txt")

# --- Источники таксономии тегов/жанров/режимов (для словаря и backlog) --------
TAXONOMY = [
    ("Aristotle", "Poetics (~335 до н.э.) — трагедия, катарсис, амартия, узнавание."),
    ("Northrop Frye", "Anatomy of Criticism (1957) — режимы, жанры, ирония."),
    ("Christopher Booker", "The Seven Basic Plots (2004) — 7 базовых сюжетов."),
    ("Georges Polti", "Les Trente-Six Situations Dramatiques (1895) — 36 ситуаций."),
    ("Vladimir Propp", "Morphology of the Folktale (1928) — функции сказки."),
    ("Gérard Genette", "Narrative Discourse (1972) — повествование, фокализация, анахрония."),
    ("Wayne C. Booth", "The Rhetoric of Fiction (1961) — ненадёжный рассказчик."),
    ("Robert McKee", "Story (1997); Dialogue (2016) — жанры и конвенции."),
    ("Blake Snyder", "Save the Cat! (2005) — 10 жанров по типу истории."),
    ("John Truby", "The Anatomy of Story (2007) — жанры и требования."),
    ("Darko Suvin", "Metamorphoses of Science Fiction (1979) — novum."),
    ("Tzvetan Todorov", "The Fantastic (1970) — фантастическое/uncanny."),
    ("Stephen King", "Danse Macabre (1981) — terror/horror/revulsion."),
    ("Linda Hutcheon", "A Theory of Parody (1985) — пародия/ирония/сатира."),
    ("S. S. Van Dine; Ronald Knox", "Правила детектива (1928/1929)."),
    ("Издательская практика", "возрастные категории (children/MG/YA/NA)."),
    ("Практические перечни жанров", "Википедия / TV Tropes — имена категорий."),
]


def main():
    d = yaml.safe_load(open(CONCEPTS, encoding="utf-8"))
    sources, checked = defaultdict(list), {}
    for c in d["concepts"]:
        key = (c.get("author", "—"), c.get("source", "—"))
        sources[key].append(c["id"])
        if c.get("checked"):
            checked[key] = c["checked"]

    L = []
    w = L.append
    w("=" * 72)
    w("BIBLIOGRAPHY — литература проекта (генерируется)")
    w("Не редактировать вручную: правь concepts.txt (и/или tools/gen_bibliography.py)")
    w("=" * 72)
    w("")
    w("-" * 72)
    w("1. ИСТОЧНИКИ КОНЦЕПЦИЙ (из concepts.txt: author / source)")
    w("-" * 72)
    w("  Строка «сверено» — страница, на которой источник проверен; без неё он записан по памяти.")
    for key, ids in sorted(sources.items(), key=lambda x: (-len(x[1]), x[0])):
        w(f"  [{len(ids):2d}] {key[0]} — {key[1]}")
        if key in checked:
            w(f"       сверено: {checked[key]}")
    w(f"  Итого источников: {len(sources)}, сверено: {len(checked)}")
    w("")
    w("-" * 72)
    w("2. ИСТОЧНИКИ ТАКСОНОМИИ ТЕГОВ/ЖАНРОВ")
    w("-" * 72)
    for author, what in TAXONOMY:
        w(f"  {author}: {what}")

    text = "\n".join(L) + "\n"
    if "--stdout" in sys.argv:
        print(text)
    else:
        open(OUT, "w", encoding="utf-8").write(text)
        print("written", OUT)


if __name__ == "__main__":
    main()
