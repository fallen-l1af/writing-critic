# -*- coding: utf-8 -*-
"""Смысловые куски отзыва (D-197/D-198).

Кусок — тема рассуждения голоса: конкретный **каркас**, **жанровая группа** или **facet-тема**
(грани, близкие по смыслу, слегка сливаются: arc+character-appeal → «Персонажи» и т.п.).
Голос получает ПОЛНЫЙ бриф по всем кускам (знание), а в отзыве — бюджет: значимые куски
подробно (предложений на кусок = clamp(2+⌈n/2⌉, 3, 7)), мелочь — коротко и с микропояснением,
сводными блоками. Длину отзыва задают сами куски (ड़erived soft target), а не константа.
"""

from collections import OrderedDict

facets_ru = {
    "architecture": "Структура", "worldbuilding": "Мир", "character-appeal": "Персонажи",
    "arc": "Арка героя", "theme": "Тема", "dialogue": "Диалог", "prose": "Стиль/проза",
    "immersion": "Погружение", "pacing": "Темп", "tone": "Тон", "hook": "Завязка",
    "ending": "Финал", "genre-contract": "Жанр", "narration": "Повествование",
    "imagery": "Образы", "humor": "Юмор", "audience": "Аудитория",
    "repetition": "Повторы", "continuity": "Консистентность", "economy": "Экономика",
    "branching": "Развилки", "form": "Форма",
}

# близкие грани, которые сливаем в одну тему (если вместе ≤ MERGE_MAX находок)
MERGE_PAIRS = [
    ({"hook", "ending"}, "Завязка и финал"),
    ({"tension-rhythm", "pacing"}, "Напряжение"),
]
MERGE_MAX = 8          # если в объединении больше находок — оставляем грани отдельно

# ведёрки для мелочи без значимой «родни»
DIGEST = [
    ("Мелочи по языку", {"prose", "immersion", "tone", "imagery"}),
    ("Мелочи по технике", {"repetition", "continuity", "economy", "form", "audience"}),
]
DIGEST_FALLBACK = "Мелочи"

_SIGN_KEYS = (("praise_significant", "+"), ("praise_minor", "+"),
              ("critique_significant", "-"), ("critique_minor", "-"))

# План тем (D-201/D-202): порядок кластеров, а severity — только внутри кластера.
CLUSTERS = ["О чём и ради чего", "Форма и структура", "Динамика", "Вовлечение", "Смысл",
            "Мир", "Стиль, тон и юмор", "Техника", "Прочее", "Мелочи"]

# порядок подтем (осей) ВНУТРИ темы (D-202)
AXIS_ORDER = {
    "arc": ["want_need_gap", "lie_believed", "arc_type", "change_evidence", "agency"],
    "architecture": ["inciting_incident", "causal_chain", "climax", "promise_payoff", "turn_reframe",
                     "midpoint_turn", "act_stakes", "kisho_parts", "ten_change", "circle_beats",
                     "journey_stages", "mice_quota", "spine_line", "freytag_pyramid", "act_five"],
    "form": ["scale"],
    "genre-contract": ["genre", "crime_conventions", "fairplay", "horror_conventions", "dread_vs_shock",
                       "spec_conventions", "world_rules", "romance_conventions", "comedy_conventions",
                       "literary_conventions", "promises_met"],
    "audience": ["age_band", "appropriateness", "language_complexity"],
    "hook": ["opening_line", "orientation_speed", "genre_promise"],
    "tension-rhythm": ["wave", "peak_position", "peak_matches_target", "scene_sequel",
                       "scene_goal_outcome", "stakes"],
    "pacing": ["pace", "pace_matches_form", "drag", "event_density"],
    "ending": ["ending_type", "setup_payoff", "final_image", "emotional_landing"],
    "character-appeal": ["likeability_hook", "gmc", "flaw", "competence", "roundness"],
    "theme": ["controlling_idea", "theme_delivery", "on_the_nose", "position_opposition"],
    "worldbuilding": ["world_delivery", "world_consistency", "specificity", "exposition_load"],
    "prose": ["show_tell", "psychic_distance", "density", "rhythm", "authorial_voice", "cliche", "crutch"],
    "narration": ["person", "tense", "reliability", "chronology", "narrative_form"],
    "imagery": ["imagery_system", "motif", "symbolism"],
    "tone": ["register", "tone_consistency", "register_matches_genre", "emotional_temperature"],
    "immersion": ["grounding", "world_specificity", "sensory_channels", "pov_consistency"],
    "dialogue": ["presence", "subtext", "dialogue_function", "distinct_voices"],
    "humor": ["joke_density", "humor_type", "laugh_lands", "comedy_mechanics"],
    "repetition": ["repeats", "crutch"],
    "continuity": [], "economy": [],
}

# порядок facet'ов внутри кластера (для склеенных тем вроде «Завязка и финал»)
FACET_SUB = {"arc": 0, "architecture": 10, "form": 50, "genre-contract": 60, "audience": 70,
             "hook": 0, "pacing": 5, "tension-rhythm": 10, "ending": 20,
             "character-appeal": 0, "theme": 0, "worldbuilding": 0,
             "prose": 0, "narration": 10, "imagery": 20, "tone": 30, "immersion": 40,
             "dialogue": 50, "humor": 60,
             "repetition": 0, "continuity": 10, "economy": 20}
# внутри «Формы»: дуга → конфликтные формы → безконфликтные/прочие → форма → жанр
STRUCT_ORDER = ["three-act", "five-act", "freytag",
                "kishotenketsu", "story-circle", "hero-journey", "mice", "story-spine"]


def _cluster(c):
    """(индекс кластера, подпорядок) по плану тем (D-201/D-202)."""
    fac = {f for f in (c.get("facets") or set()) if f}
    if c.get("digest") or c.get("kind") == "minor":
        return (9, 0)                                   # Мелочи — внизу
    if c.get("kind") == "structure":
        sub = 1 + (STRUCT_ORDER.index(c["structure"]) if c.get("structure") in STRUCT_ORDER else 50)
        return (1, sub)                                 # Форма и структура
    if c.get("kind") == "genre":
        return (1, 70)
    if fac & {"arc"}:
        return (1, 0)                                   # дуга — раньше каркасов
    if fac & {"architecture"}:
        return (1, 50)                                  # общие оси структуры
    if fac & {"form"}:
        return (1, 60)
    if fac & {"genre-contract"}:
        return (1, 80)                                  # жанровые обещания
    if fac & {"audience"}:
        return (1, 90)
    if fac & {"tension-rhythm", "pacing", "ending", "hook"}:
        return (2, 0)                                   # Динамика
    if fac & {"character-appeal"}:
        return (3, 0)                                   # Вовлечение
    if fac & {"theme"}:
        return (4, 0)                                   # Смысл
    if fac & {"worldbuilding"}:
        return (5, 0)                                   # Мир
    if fac & {"prose", "immersion", "tone", "imagery", "narration", "dialogue", "humor"}:
        return (6, 0)                                   # Стиль, тон и юмор
    if fac & {"repetition", "continuity", "economy"}:
        return (7, 0)                                   # Техника
    return (8, 0)                                       # Прочее (branching и пр.)


def _order_key(c):
    cl, sub = _cluster(c)
    return (cl, sub, -c["sev"], 0 if c.get("significant") else 1)


def _budget(n):
    return max(3, min(7, 2 + (n + 1) // 2))          # предложений на значимый кусок


def _minor_budget(n):
    return max(1, min(4, 1 + (n + 2) // 3))          # предложений на сводный блок мелочи


def _digest_bucket(facet):
    for name, facets in DIGEST:
        if facet in facets:
            return name
    return DIGEST_FALLBACK


def _guide_titles(kind, name):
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


def _new_chunk(key, kind, name):
    return {"key": key, "kind": kind, "name": name, "praise": [], "critique": [],
            "sev": 0.0, "significant": False, "facets": set(), "digest": False,
            "guide": _guide_titles(kind, name), "structure": None, "group": None}


def build(script, labels=None, local=None, concept_names=None):
    """script (verdict.build) → список кусков: значимые (по severity) + сводные блоки мелочи."""
    parts = OrderedDict()

    def add(e, sign):
        if e.get("structure"):
            key, kind, name = "structure:" + str(e["structure"]), "structure", str(e["structure"])
        elif e.get("facet") == "genre-contract" and e.get("group"):
            key, kind, name = "genre:" + str(e["group"]), "genre", str(e["group"])
        else:
            f = e.get("facet") or "?"
            key, kind, name = "facet:" + f, "facet", facets_ru.get(f, f)
        c = parts.setdefault(key, _new_chunk(key, kind, name))
        if kind == "structure":
            c["structure"] = e.get("structure")
        if kind == "genre":
            c["group"] = e.get("group")
        c["facets"].add(e.get("facet"))
        (c["praise"] if sign == "+" else c["critique"]).append(e)

    for key, sign in _SIGN_KEYS:
        for e in (script.get(key) or []):
            add(e, sign)

    # --- мерж близких граней (если не раздувается)
    for group, title in MERGE_PAIRS:
        keys = [k for k in parts if k.startswith("facet:") and parts[k]["name"] in
                [facets_ru.get(f, f) for f in group]]
        keys = [k for k in keys if (parts[k]["facets"] & group)]
        if len(keys) < 2:
            continue
        total = sum(len(parts[k]["praise"]) + len(parts[k]["critique"]) for k in keys)
        if total > MERGE_MAX:
            continue
        merged = _new_chunk("facet:" + title, "facet", title)
        for k in keys:
            merged["praise"] += parts[k]["praise"]
            merged["critique"] += parts[k]["critique"]
            merged["facets"] |= parts[k]["facets"]
            del parts[k]
        merged["guide"] = _guide_titles("facet", title) or _guide_titles(
            "facet", next(iter(group), ""))
        parts["facet:" + title] = merged

    # --- значимость, severity, бюджет
    chunks = []
    for c in parts.values():
        n = len(c["praise"]) + len(c["critique"])
        c["sev"] = max([float(e.get("severity") or 0) for e in c["praise"] + c["critique"]] or [0.0])
        c["significant"] = any(e.get("level") == "significant" for e in c["praise"] + c["critique"])
        c["budget"] = _budget(n)
        chunks.append(c)

    # --- мелочь без значимой «родни» → сводные блоки
    digest = OrderedDict()
    for c in chunks:
        if c["significant"]:
            continue
        bucket = _digest_bucket(next(iter(c["facets"]), "?"))
        d = digest.setdefault("minor:" + bucket, _new_chunk("minor:" + bucket, "minor", bucket))
        d["praise"] += c["praise"]
        d["critique"] += c["critique"]
        d["facets"] |= c["facets"]
        d["digest"] = True
    for d in digest.values():
        n = len(d["praise"]) + len(d["critique"])
        d["sev"] = max([float(e.get("severity") or 0) for e in d["praise"] + d["critique"]] or [0.0])
        d["budget"] = _minor_budget(n)

    for c in chunks + list(digest.values()):
        for key in ("praise", "critique"):
            c[key].sort(key=lambda e: (FACET_SUB.get(e["facet"], 99),
                                       (AXIS_ORDER.get(e["facet"]) or []).index(e["axis"])
                                       if e["axis"] in (AXIS_ORDER.get(e["facet"]) or []) else 99,
                                       e["axis"]))
    allc = [c for c in chunks if c["significant"]] + list(digest.values())
    allc.sort(key=_order_key)                               # план тем (D-201/D-202)
    fit = script.get("fit") or {}
    for c in allc:
        c["cluster"] = CLUSTERS[_cluster(c)[0]]
        if c["kind"] == "structure":
            c["fit"] = fit.get(c["structure"])
        elif c["kind"] == "genre":
            c["genres"] = script.get("genres") or []
    return allc


def total_budget(chunks):
    """Производная цель длины: Σ бюджетов (±2 предложения на кусок как запас)."""
    if not chunks:
        return (0, 0)
    lo = sum(int(c.get("budget") or 3) for c in chunks)
    return (lo, lo + 2 * len(chunks))


def _line(sign, e, concept_names=None):
    ev = f' — «{e["evidence"]}»' if (e.get("evidence") or "").strip() else ""
    conf = f" [{e.get('confidence','?')}]" if e.get("confidence") else ""
    ids = e.get("concepts") or []
    if ids:
        tags = "  (" + ", ".join(
            f"§{i}" + (f" {concept_names.get(i, '')}" if (concept_names or {}).get(i) else "")
            for i in ids[:2]) + ")"
    else:
        tags = ""
    return f"  {sign} {e['facet']}.{e['axis']} = {e['value']}{conf}{tags}{ev}"


def brief(script, chunks, concept_names=None, max_minor=None):
    """Полный текстовый бриф по всем кускам (знание голоса + бюджет речи для отзыва)."""
    lines = ["БРИФ ПО ТЕМАМ (все куски — это то, что критик знает):"
             if max_minor is None else
             "БРИФ ПО ТЕМАМ (знание; в отзыве: значимые темы — подробно, мелкие — коротко, "
             "с микропояснением; не больше %d мелких тем)" % max_minor]
    if not chunks:
        return "\n".join(lines)
    for c in chunks:
        n = len(c["praise"]) + len(c["critique"])
        if c.get("digest"):
            lines.append(f"[мелко] МЕЛОЧИ: {c['name']} (находок: {n}; ≈{c['budget']} предл.) — "
                         "ОТДЕЛЬНЫЙ короткий блок с отдельной меткой эмоции; на каждую находку "
                         "микропояснение (что это и что делать)")
        else:
            head = "значимо"
            if c["kind"] == "structure":
                extra = f", похоже на {c['structure']} (подходит: {c.get('fit') or '?'})"
            elif c["kind"] == "genre":
                extra = f", жанровая группа {c['name']}" + (
                    f" (распознаны: {', '.join(c.get('genres') or [])})" if c.get("genres") else "")
            else:
                extra = f" (грани: {', '.join(sorted(x for x in c['facets'] if x))})"
            lines.append(f"[{head}] ТЕМА ({c.get('cluster','')}): {c['name']}{extra} "
                         f"(находок: {n}; ≈{c['budget']} предл.)")
        for e in c["praise"]:
            lines.append(_line("+", e, concept_names))
        for e in c["critique"]:
            lines.append(_line("-", e, concept_names))
        if c.get("guide"):
            lines.append("  раздел методички: " + "; ".join("§" + g for g in c["guide"]))
    return "\n".join(lines)
