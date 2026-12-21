#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_tags_doc.py — единый справочник по тегам → docs/TAGS.md.

Источник значений — concepts.txt (tag_dictionary). Смыслы осей/значений — здесь.
Запуск: .venv/bin/python tools/gen_tags_doc.py
"""

import os
import sys

try:
    import yaml
except ImportError:
    sys.exit("Нужен pyyaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "TAGS.md")

AXIS_ORDER = ["facet", "kind", "family", "scale", "genre", "fit", "detect",
              "transfer", "evidence", "origin", "example_need", "counterexample_need"]

AXIS_NOTE = {
    "facet": "Что именно проверяем (грань анализа). Основная ось отбора.",
    "kind": "Природа концепции.",
    "family": "Родственная группа (против двойного счёта).",
    "scale": "Масштаб формы, к которой применима концепция.",
    "genre": "Жанр или `universal`.",
    "fit": "Пригодность концепции.",
    "detect": "Способ выявления.",
    "transfer": "Переносимость между масштабами/жанрами.",
    "evidence": "Обязательность улики-цитаты.",
    "origin": "Происхождение знания.",
    "example_need": "Нужда в примере-иллюстрации (few-shot судьи).",
    "counterexample_need": "Нужда в контрпримере (граница понятия).",
}

VALUE_MEAN = {
    "kind": {"model": "blueprint хорошей структуры", "technique": "конкретный приём",
             "principle": "правило-эвристика", "diagnostic": "детектор дефекта",
             "taxonomy": "классификация/различение"},
    "fit": {"core": "ядро, применять по умолчанию", "recommended": "рекомендуется",
            "optional": "по желанию", "contraindicated": "противопоказано этой форме/жанру"},
    "detect": {"local": "считает код (детерминированно)", "llm": "судит модель",
               "hybrid": "и код, и модель"},
    "transfer": {"high": "хорошо переносится", "middle": "частично", "low": "плохо"},
    "evidence": {"required": "без цитаты вердикт недействителен",
                 "helpful": "цитата желательна", "none": "цитата не нужна"},
    "origin": {"classical": "античность/классика", "screenwriting": "сценарное",
               "literary": "литературная теория", "genre": "жанровая практика",
               "editorial": "редакторская практика"},
    "example_need": {"high": "нужен пример (абстрактно/терминологично)",
                     "medium": "частые пограничные случаи", "low": "хватает пояснения",
                     "none": "очевидно или считается кодом"},
    "counterexample_need": {"high": "есть близнец/сосед — легко спутать",
                            "medium": "сосед есть, но путают редко",
                            "low": "редко", "none": "понятие однозначно"},
    "scale": {"any": "любая форма", "micro-fiction": "<300 слов", "flash": "<1000",
              "short": "рассказ", "novella": "повесть", "novel": "роман",
              "feature": "полный метр", "tv": "сериал", "play": "пьеса"},
}

FACET_RU = {
    "architecture": "Структура", "worldbuilding": "Мир", "character-appeal": "Персонажи",
    "arc": "Арка героя", "theme": "Тема", "dialogue": "Диалог", "prose": "Стиль/проза",
    "immersion": "Погружение", "pacing": "Темп", "tone": "Тон", "hook": "Завязка",
    "ending": "Финал", "genre-contract": "Жанр", "narration": "Повествование",
    "imagery": "Образы", "humor": "Юмор", "audience": "Аудитория",
    "repetition": "Повторы", "continuity": "Консистентность", "economy": "Экономика",
    "branching": "Развилки",
}


def main():
    td = yaml.safe_load(open(os.path.join(ROOT, "concepts", "concepts.txt"),
                             encoding="utf-8"))["tag_dictionary"]
    order = [a for a in AXIS_ORDER if a in td] + [a for a in td if a not in AXIS_ORDER]
    L = ["# TAGS — справочник по тегам", "",
         "> Генерируется `tools/gen_tags_doc.py` из `concepts/concepts.txt` (tag_dictionary).",
         "> Смыслы осей и малых перечислений задаются в генераторе; значения — из словаря.",
         "> Не редактировать вручную. Правила ведения — `docs/CONVENTIONS.md` §2.", ""]
    L.append("## Оси тегов\n")
    L.append("| ось | назначение |")
    L.append("|---|---|")
    for a in order:
        L.append(f"| `{a}` | {AXIS_NOTE.get(a, '')} |")
    L.append("")
    for a in order:
        vals = td[a]
        L.append(f"## `{a}`")
        if a in VALUE_MEAN:
            L.append("")
            for v in vals:
                note = VALUE_MEAN[a].get(v, "")
                L.append(f"- `{v}` — {note}" if note else f"- `{v}`")
        elif a == "facet":
            L.append("")
            for v in vals:
                L.append(f"- `{v}` — {FACET_RU.get(v, '')}")
        else:
            L.append("")
            L.append("Значения: " + ", ".join(f"`{v}`" for v in vals))
        L.append("")
    L.append("## Правила")
    L.append("- Значения тегов — **только** из словаря `concepts.txt`. Новое значение →")
    L.append("  сначала в `tag_dictionary`, затем использовать.")
    L.append("- Оси `scale`/`genre` допускают список значений через запятую.")
    L.append("- Проверка: `tools/lint_concepts.py`.")
    open(OUT, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("written", OUT)


if __name__ == "__main__":
    main()
