# -*- coding: utf-8 -*-
"""Загрузка базы знаний: concepts.txt, labels.txt, rubric.txt."""

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent
C = ROOT / "concepts"
PREFERRED = C / "preferred_authors.txt"      # выбор пользователя


def load_concepts(path=None):
    with open(path or C / "concepts.txt", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _strify(x):
    """YAML 1.1 читает yes/no как bool — возвращаем их к строкам."""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, list):
        return [_strify(i) for i in x]
    if isinstance(x, dict):
        return {k: _strify(v) for k, v in x.items()}
    return x


def load_labels(path=None):
    with open(path or C / "labels.txt", encoding="utf-8") as f:
        return _strify(yaml.safe_load(f))


def load_rubric(path=None):
    with open(path or C / "rubric.txt", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_examples(path=None):
    with open(path or C / "examples.txt", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_quotes(path=None):
    """Цитаты для голоса: quotes.txt + раздел quotes: в examples_local.txt (не-PD, если есть)."""
    out = []
    for p in ([path] if path else [C / "quotes.txt", C / "examples_local.txt"]):
        if Path(p).exists():
            with open(p, encoding="utf-8") as f:
                out += (yaml.safe_load(f) or {}).get("quotes") or []
    return out


def load_checks(path=None):
    """Второй запрос судье: вопросы к концепциям и свои шкалы (D-264)."""
    with open(path or C / "checks.txt", encoding="utf-8") as f:
        return _strify(yaml.safe_load(f))


def load_intent(path=None):
    """Части замысла и таблица «что с чем спорит» (D-261)."""
    with open(path or C / "intent.txt", encoding="utf-8") as f:
        return _strify(yaml.safe_load(f))


def load_voice(path=None):
    """Как находки раскладываются по абзацам отзыва и какими словами их называть (critic/focus.py)."""
    with open(path or C / "voice.txt", encoding="utf-8") as f:
        return _strify(yaml.safe_load(f))


def load_guide_terms(path=None):
    """{код статьи методички: [термины]} — слова, по которым отзыв на неё ссылается (D-214)."""
    with open(path or C / "guide_terms.txt", encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("terms") or {}


def load_manifest(path=None):
    with open(path or C / "fixtures" / "manifest.txt", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_literature(path=None):
    with open(path or C / "literature.txt", encoding="utf-8") as f:
        return yaml.safe_load(f)


def preferred_folders(path=None):
    """Папки приоритетных авторов: из concepts/preferred_authors.txt (если есть),
    иначе — из literature.txt (авторы с preferred: true)."""
    if PREFERRED.exists():
        return {ln.strip() for ln in PREFERRED.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")}
    out = set()
    for a in (load_literature(path) or {}).get("authors", []):
        if a.get("preferred"):
            out.add(a.get("folder", ""))
    return {x for x in out if x}


def save_preferred(folders):
    PREFERRED.write_text("# Приоритетные авторы (заполняется из GUI). Одна папка в строке.\n"
                         + "".join(f + "\n" for f in folders), encoding="utf-8")


def author_folder(fixture):
    m = __import__("re").match(r"(sources/(?:pd|local)/[^/]+)", fixture or "")
    return m.group(1) if m else ""


def load_examples_local(path=None):
    """Локальные иллюстрации из купленных работ; пусто, если файла нет."""
    p = path or C / "examples_local.txt"
    if not Path(p).exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


_COUNT_RANK = {"many": 0, "three": 1, "two": 2, "one": 3}


def examples_for(entries, concepts, facets, limit=6, preferred=None):
    """Примеры для few-shot: только example_need=high и только по активным facet'ам.

    Отбор: локальные (купленные) и примеры **приоритетных авторов** — первыми;
    по одному примеру на концепцию (сначала `example_count=many`), затем добор для `many`.
    `preferred` — множество папок авторов с приоритетом.
    """
    preferred = set(preferred or [])
    high, cf, cnt = set(), {}, {}
    for c in concepts["concepts"]:
        t = parse_tags(c.get("tags", ""))
        if "high" in t.get("example_need", []):
            high.add(c["id"])
        cf[c["id"]] = t.get("facet", [])
        if "example_count" in t:
            cnt[c["id"]] = t["example_count"][0]

    def prio(e):
        # приоритет — ТОЛЬКО по выбранным (preferred) авторам; «локальность» сама
        # по себе приоритета НЕ даёт (локальный автор без выбора → неприоритетный).
        return 0 if author_folder(e.get("fixture", "")) in preferred else 1

    elig = [e for e in (entries or [])
            if e.get("concept") in high
            and (set(cf.get(e.get("concept"), [])) & set(facets))]
    by, quotes = {}, set()
    for e in elig:
        if e.get("quote") in quotes:         # одна цитата в двух ролях сбивает судью (D-237)
            continue
        quotes.add(e.get("quote"))
        by.setdefault(e["concept"], []).append(e)
    for cid in by:                       # внутри концепции — локальные/приоритетные первыми
        by[cid].sort(key=prio)
    order = sorted(by, key=lambda c: (_COUNT_RANK.get(cnt.get(c), 3), prio(by[c][0])))
    out = []
    for cid in order:                    # по одному примеру на концепцию
        out.append(by[cid][0])
        if len(out) >= limit:
            return out[:limit]
    for cid in order:                    # добор для example_count=many
        if cnt.get(cid) != "many":
            continue
        for e in by[cid][1:]:
            out.append(e)
            if len(out) >= limit:
                return out[:limit]
    return out[:limit]


def parse_tags(tag_str):
    tags = {}
    for pair in str(tag_str).split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        tags[k.strip()] = [x.strip() for x in v.split(",")]
    return tags
