#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
coverage_report.py — отчёт «провенанс + покрытие» из concepts.txt.

Показывает БЕЗ ручного ведения:
  1) на какую литературу/концепции опираемся (авторы и источники);
  2) сколько моделей есть под каждый facet × жанр / форму (где много, где мало);
  3) пробелы (пустые ячейки матрицы).

Запуск:
    .venv/bin/python tools/coverage_report.py            # пишет concepts/coverage.txt
    .venv/bin/python tools/coverage_report.py --stdout   # только печатает
"""

import os
import sys
from collections import Counter, defaultdict

try:
    import yaml
except ImportError:
    sys.exit("Нужен pyyaml: .venv/bin/pip install pyyaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONCEPTS = os.path.join(ROOT, "concepts", "concepts.txt")
OUT = os.path.join(ROOT, "concepts", "coverage.txt")


def parse_tags(s):
    tags = {}
    for pair in s.split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        tags[k.strip()] = [x.strip() for x in v.split(",")]
    return tags


def load():
    d = yaml.safe_load(open(CONCEPTS, encoding="utf-8"))
    td = d["tag_dictionary"]
    rows = []
    for c in d["concepts"]:
        rows.append((c, parse_tags(c.get("tags", ""))))
    return td, rows


def bar(n, scale=1):
    return "█" * min(n * scale, 40)


def build(td, rows):
    L = []
    w = L.append

    w("=" * 72)
    w("COVERAGE — провенанс и покрытие (генерируется из concepts.txt)")
    w("Не редактировать вручную: правь concepts.txt и перегенерируй отчёт.")
    w("=" * 72)
    w(f"Концепций: {len(rows)}")

    # ---- 1. Литература / источники
    w("")
    w("-" * 72)
    w("1. ЛИТЕРАТУРА И ИСТОЧНИКИ (на что опираемся)")
    w("-" * 72)
    src = defaultdict(list)
    for c, t in rows:
        key = (c.get("author", "—"), c.get("source", "—"))
        src[key].append(c["id"])
    for (author, source), ids in sorted(src.items(), key=lambda x: -len(x[1])):
        w(f"  [{len(ids):2d}] {author} — {source}")
    w(f"  Итого уникальных источников: {len(src)}")

    # ---- 2. Покрытие facet × жанр
    genres = td["genre"]
    facets = td["facet"]
    w("")
    w("-" * 72)
    w("2. ПОКРЫТИЕ: facet × ЖАНР (число концепций)")
    w("-" * 72)
    gr = {g: 0 for g in genres}
    mat = defaultdict(lambda: Counter())
    for c, t in rows:
        for f in t.get("facet", []):
            for g in t.get("genre", []):
                mat[f][g] += 1
                gr[g] += 1
    hdr = "facet".ljust(16) + "".join(g[:6].rjust(8) for g in genres)
    w(hdr)
    for f in facets:
        row = f.ljust(16)
        for g in genres:
            n = mat[f][g]
            row += (str(n) if n else "·").rjust(8)
        w(row)
    w("")
    w("  Всего по жанрам:")
    for g in genres:
        w(f"    {g:14s} {gr[g]:3d}  {bar(gr[g])}")

    # ---- 3. Покрытие facet × форма
    scales = td["scale"]
    w("")
    w("-" * 72)
    w("3. ПОКРЫТИЕ: facet × ФОРМА (scale)")
    w("-" * 72)
    w("facet".ljust(16) + "".join(s[:9].rjust(11) for s in scales))
    msc = defaultdict(lambda: Counter())
    for c, t in rows:
        for f in t.get("facet", []):
            for s in t.get("scale", []):
                msc[f][s] += 1
    for f in facets:
        row = f.ljust(16)
        for s in scales:
            n = msc[f][s]
            row += (str(n) if n else "·").rjust(11)
        w(row)

    # ---- 4. Сводки
    w("")
    w("-" * 72)
    w("4. ИТОГИ ПО facet / origin")
    w("-" * 72)
    fc, oc = Counter(), Counter()
    for c, t in rows:
        for f in t.get("facet", []):
            fc[f] += 1
        for o in t.get("origin", []):
            oc[o] += 1
    w("  По facet:")
    for f, n in fc.most_common():
        w(f"    {f:16s} {n:3d}  {bar(n)}")
    w("  По origin:")
    for o, n in oc.most_common():
        w(f"    {o:16s} {n:3d}  {bar(n)}")

    # ---- 5. Пробелы
    w("")
    w("-" * 72)
    w("5. ПРОБЕЛЫ И СЛАБЫЕ МЕСТА (кандидаты на пополнение)")
    w("-" * 72)
    weak_facets = [f for f in facets if fc[f] < 3]
    w(f"  Мало моделей по facet (<3): {', '.join(weak_facets) if weak_facets else 'нет'}")
    gaps = []
    for f in facets:
        for g in genres:
            if g != "universal" and mat[f][g] == 0:
                gaps.append(f"{f}×{g}")
    w(f"  Пустые ячейки facet×жанр: {len(gaps)}")
    for chunk in [gaps[i:i + 6] for i in range(0, len(gaps), 6)]:
        w("    " + ", ".join(chunk))
    w("")
    w("  Подсказка: не всякий пробел — проблема (не всем жанрам нужны все facet).")
    w("  Ориентир — rubric.facet_families и применимость по форме.")

    # ---- 6. Примеры к концепциям (example_need)
    w("")
    w("-" * 72)
    w("6. ПРИМЕРЫ (concepts/examples.txt) vs example_need=high")
    w("-" * 72)
    high = [c["id"] for c, t in rows if "high" in t.get("example_need", [])]
    NA = {"STR-006"}   # пример неприменим: Save the Cat — только для полного метра
    ex_path = os.path.join(ROOT, "concepts", "examples.txt")
    have, counters = set(), set()
    if os.path.exists(ex_path):
        ex = yaml.safe_load(open(ex_path, encoding="utf-8"))
        for e in ex.get("examples", []):
            (counters if e.get("kind") == "counterexample" else have).add(e["concept"])
    exl_path = os.path.join(ROOT, "concepts", "examples_local.txt")
    local_have = set()
    if os.path.exists(exl_path):
        exl = yaml.safe_load(open(exl_path, encoding="utf-8")) or {}
        for e in exl.get("examples", []):
            if e.get("kind") != "counterexample":
                have.add(e["concept"]); local_have.add(e["concept"])
    missing = [h for h in high if h not in have and h not in NA]
    w(f"  example_need=high: {len(high)}  | с примерами: {len(high) - len(missing)}"
      f"  | без примеров: {len(missing)}")
    tgt = {}
    for c, t in rows:
        if "example_count" in t:
            tgt[c["id"]] = t["example_count"][0]
    for h in high:
        if h in have:
            mark = "пример"
        elif h in counters:
            mark = "контрпример"
        elif h in NA:
            mark = "n/a (форма)"
        else:
            mark = "—"
        w(f"    {h:9s} {mark:14s} target={tgt.get(h, '')}")
    if missing:
        w("  Кандидаты на пополнение (high без примера): " + ", ".join(missing))
    w(f"  из них локальные (examples_local.txt, купленные): {len(local_have)}")
    w(f"  Контрпримеров всего: {len(counters)}")

    ce_high = [c["id"] for c, t in rows if "high" in t.get("counterexample_need", [])]
    ce_missing = [h for h in ce_high if h not in counters]
    w(f"  counterexample_need=high: {len(ce_high)}  | с контрпримером: "
      f"{len(ce_high) - len(ce_missing)}  | без: {len(ce_missing)}")
    if ce_missing:
        w("  high без контрпримера: " + ", ".join(ce_missing))

    return "\n".join(L) + "\n"


if __name__ == "__main__":
    td, rows = load()
    text = build(td, rows)
    if "--stdout" in sys.argv:
        print(text)
    else:
        open(OUT, "w", encoding="utf-8").write(text)
        print("written", OUT)
