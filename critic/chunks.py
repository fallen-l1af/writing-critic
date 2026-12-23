# -*- coding: utf-8 -*-
"""Смысловые куски отзыва (D-197).

Кусок — тема рассуждения голоса: конкретный **каркас** (structure), **жанровая группа**
(genre) или **супер-тема по facet'ам** (напр. «Персонажи» из arc + character-appeal).
Голос получает ПОЛНЫЙ бриф (все куски, с уровнями) — знание для отзыва и для диалога, —
а в самом отзыве говорит про значимые куски (и немного мелких): бюджет задаётся отдельно.
"""

from collections import OrderedDict

# facet → супер-тема для голоса (объединяем близкие грани в один кусок)
FAMILY = {
    "architecture": "Структура",
    "tension-rhythm": "Напряжение", "pacing": "Напряжение",
    "arc": "Персонажи", "character-appeal": "Персонажи",
    "theme": "Тема",
    "prose": "Стиль", "immersion": "Стиль", "tone": "Стиль", "imagery": "Стиль",
    "hook": "Завязка и финал", "ending": "Завязка и финал",
    "genre-contract": "Жанр",
    "narration": "Повествование", "audience": "Аудитория",
    "humor": "Юмор", "worldbuilding": "Мир",
    "repetition": "Повторы", "continuity": "Консистентность", "economy": "Экономика",
    "form": "Форма",
}

_SIGN_KEYS = (("praise_significant", "+"), ("praise_minor", "+"),
              ("critique_significant", "-"), ("critique_minor", "-"))


def _chunk_of(e):
    if e.get("structure"):
        return "structure:" + str(e["structure"]), "structure", str(e["structure"])
    if e.get("facet") == "genre-contract" and e.get("group"):
        return "genre:" + str(e["group"]), "genre", str(e["group"])
    f = e.get("facet") or "?"
    return "facet:" + FAMILY.get(f, f), "facet", FAMILY.get(f, f)


def _guide_titles(kind, name):
    """Разделы методички для куска (для ссылок §Название)."""
    try:
        from .advisor import _FACET_SECTIONS, _STRUCTURE_SECTIONS
    except Exception:
        return []
    if kind == "structure":
        t = _STRUCTURE_SECTIONS.get(name)
        return [t] if t else []
    if kind == "genre":
        return ["Жанр"]
    return list(_FACET_SECTIONS.get(name, []))[:2]


def build(script, labels=None, local=None, concept_names=None):
    """script (verdict.build) → список кусков, отсортированных по значимости (severity)."""
    groups = OrderedDict()
    for key, sign in _SIGN_KEYS:
        for e in (script.get(key) or []):
            ck, kind, name = _chunk_of(e)
            c = groups.setdefault(ck, {
                "key": ck, "kind": kind, "name": name,
                "structure": e.get("structure"), "group": e.get("group"),
                "praise": [], "critique": [], "sev": 0.0, "significant": False,
                "guide": _guide_titles(kind, name)})
            (c["praise"] if sign == "+" else c["critique"]).append(e)
            c["sev"] = max(c["sev"], float(e.get("severity") or 0))
            if e.get("level") == "significant":
                c["significant"] = True
    chunks = list(groups.values())
    chunks.sort(key=lambda c: -c["sev"])

    fit = script.get("fit") or {}
    structs = script.get("structures") or []
    for c in chunks:
        if c["kind"] == "structure":
            c["fit"] = fit.get(c["structure"])
        elif c["kind"] == "genre":
            c["genres"] = script.get("genres") or []
    return chunks


def _line(sign, e, concept_names=None):
    ev = f' — «{e["evidence"]}»' if (e.get("evidence") or "").strip() else ""
    conf = f" [{e.get('confidence','?')}]" if e.get("confidence") else ""
    ids = e.get("concepts") or []
    if concept_names and ids:
        tags = ", ".join(f"§{i}" + (f" {concept_names.get(i, '')}" if concept_names.get(i) else "")
                         for i in ids[:2])
        tags = f"  ({tags})"
    else:
        tags = ("  (" + ", ".join("§" + str(i) for i in ids[:2]) + ")") if ids else ""
    return f"  {sign} {e['facet']}.{e['axis']} = {e['value']}{conf}{tags}{ev}"


def brief(script, chunks, concept_names=None, max_minor=None):
    """Полный текстовый бриф по всем кускам (знание голоса + бюджет речи для отзыва)."""
    lines = []
    if max_minor is None:
        lines.append("БРИФ ПО ТЕМАМ (все куски — это то, что критик знает):")
    else:
        lines.append(f"БРИФ ПО ТЕМАМ (все куски — знание; в отзыве говори про ВСЕ "
                     f"значимые и не больше {max_minor} мелких):")
    if not chunks:
        return "\n".join(lines)
    for c in chunks:
        head = "значимо" if c["significant"] else "мелко"
        if c["kind"] == "structure":
            extra = f", похоже на {c['structure']} (подходит: {c.get('fit') or '?'})"
        elif c["kind"] == "genre":
            extra = f", жанровая группа {c['name']}" + (
                f" (распознаны: {', '.join(c.get('genres') or [])})" if c.get("genres") else "")
        else:
            extra = f" (грани: {', '.join(sorted({e['facet'] for e in c['praise'] + c['critique']}))})"
        lines.append(f"[{head}] ТЕМА: {c['name']}{extra}")
        for e in c["praise"]:
            lines.append(_line("+", e, concept_names))
        for e in c["critique"]:
            lines.append(_line("-", e, concept_names))
        if c.get("guide"):
            lines.append("  раздел методички: " + "; ".join("§" + g for g in c["guide"]))
    return "\n".join(lines)
