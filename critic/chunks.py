# -*- coding: utf-8 -*-
"""Смысловые куски, предположения о замысле и нейтральные заметки (D-197…D-205).

Кусок — тема рассуждения голоса: конкретный **каркас**, **жанровая группа** или **facet-тема**.
Голос получает ПОЛНЫЙ бриф по всем кускам (знание), а в отзыве — бюджет речи: значимые темы
подробно, мелочь коротко и с микропояснением. Длину задают сами куски. Плюс:
* `intents` — 0–N **обоснованных предположений о замысле** (ведущее + альтернативы);
* нейтральные (без ok/bad) ярлыки идут как `notes` в свою тему (в связке с упором).
"""

import math
from collections import OrderedDict

from . import quotes as quotes_mod
from . import structures as st_mod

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
MERGE_MAX = 8

# ведёрки для мелочи без значимой «родни»
DIGEST = [
    ("Мелочи по языку", {"prose", "immersion", "tone", "imagery"}),
    ("Мелочи по технике", {"repetition", "continuity", "economy", "form", "audience"}),
]
DIGEST_FALLBACK = "Мелочи"

# План тем (D-201/D-202)
CLUSTERS = ["О чём и ради чего", "Форма и структура", "Динамика", "Вовлечение", "Смысл",
            "Мир", "Стиль, тон и юмор", "Техника", "Прочее", "Мелочи"]
STRUCT_ORDER = ["three-act", "five-act", "freytag",
                "kishotenketsu", "story-circle", "hero-journey", "mice", "story-spine"]

# порядок подтем (осей) внутри темы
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
FACET_SUB = {"arc": 0, "architecture": 10, "form": 50, "genre-contract": 60, "audience": 70,
             "hook": 0, "pacing": 5, "tension-rhythm": 10, "ending": 20,
             "character-appeal": 0, "theme": 0, "worldbuilding": 0,
             "prose": 0, "narration": 10, "imagery": 20, "tone": 30, "immersion": 40,
             "dialogue": 50, "humor": 60,
             "repetition": 0, "continuity": 10, "economy": 20}

# архетипы «куда вложился автор» (для предположений о замысле)
INTENT_ARCHETYPES = [
    ("настроение и образ", {"prose", "immersion", "tone", "imagery"}),
    ("герой и его изменение", {"arc", "character-appeal"}),
    ("идея", {"theme"}),
    ("динамика и развязка", {"tension-rhythm", "pacing", "hook", "ending"}),
    ("язык и форма", {"narration", "dialogue"}),
]

INTENTS_MAX = 3          # максимум предположений о замысле
INTENTS_MARGIN = 1.0     # зазор «в пределах» от ведущего
INTENT_MIN = 1.5         # ниже — гипотезу не показываем
NOTES_MAX = 2            # нейтральных заметок на тему

_SIGN_KEYS = (("praise_significant", "+"), ("praise_minor", "+"),
              ("critique_significant", "-"), ("critique_minor", "-"))


# локальные находки (их нет в меню ярлыков) → концепция с пояснением и рецептом
_LOCAL_ADVICE = {("repetition", "repeats"): "EDT-001", ("repetition", "crutch"): "EDT-002",
                 ("prose", "cliche"): "PRS-011"}


# место теме — по содержанию (D-215), в предложениях
LINE_ADVICE = 3          # важное замечание: что не так, почему важно, что сделать
LINE_WIN = 2             # большая удача: что получилось и почему это действует (D-217)
LINE_MINOR = 1.5         # мелкое замечание
BUDGET_MAX = 12          # потолок темы; важное объясняется и сверх него


def win(e):
    """Величина удачи: big / mid / small (verdict.win_size, D-217)."""
    return e.get("win") or ("mid" if e.get("level") == "significant" else "small")


def _budget(c):
    """Вступление, замечания, удачи, заметки; потолок ужимает только мелочь."""
    sig = sum(1 for e in c["critique"] if e.get("level") == "significant")
    wins = [win(e) for e in c["praise"]]
    big, mid = wins.count("big"), wins.count("mid")
    intro = 0 if c["digest"] else 1
    need = intro + LINE_ADVICE * sig + LINE_WIN * big + mid + bool(big and sig)   # +1 — что беречь
    n = need + math.ceil(LINE_MINOR * (len(c["critique"]) - sig)) \
        + ("small" in wins) + bool(c["notes"])                 # малые удачи — одной фразой
    return max(1 if c["digest"] else 3, min(n, max(BUDGET_MAX, need)))


def advice_map(labels, concepts):
    """{(facet, axis): {question, why, fix, good}} — чем голосу пояснить находку (D-215/D-217).

    Основа — essence и prescription первой концепции оси; `advice` оси в labels.txt их
    замещает там, где они про другое. why/fix бывают словарём «значение → текст».
    good — почему удача действует на читателя."""
    by = {c["id"]: c for c in (concepts or {}).get("concepts") or []}

    def entry(cid, ax=None):
        c, own = by.get(cid) or {}, (ax or {}).get("advice") or {}
        essence, why = " ".join(str(c.get("essence") or "").split()), own.get("why")
        return {"question": (ax or {}).get("question") or "", "why": why or essence,
                "good": why if isinstance(why, str) else essence,
                "fix": own.get("fix") or " ".join(str(c.get("prescription") or "").split())}

    out = {key: entry(cid) for key, cid in _LOCAL_ADVICE.items()}
    for key, ax in st_mod.axis_index(labels).items():
        if any((ax.get("polarity") or {}).values()):
            out[key] = entry(next(iter(ax.get("concepts") or []), None), ax)
    return out


_BAD_LINES = (("question", "проверяли"), ("why", "почему важно"), ("fix", "что сделать"))
_WIN_LINES = (("question", "проверяли"), ("good", "почему это действует"))


def _advice_lines(e, advice, lines=_BAD_LINES):
    a = (advice or {}).get((e.get("facet"), e.get("axis"))) or {}
    out = []
    for key, title in lines:
        v = a.get(key)
        if isinstance(v, dict):
            v = v.get(str(e.get("value")))
        if v:
            out.append(f"      {title}: {v}")
    return out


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


def _axis_key(e):
    order = AXIS_ORDER.get(e.get("facet")) or []
    return (FACET_SUB.get(e.get("facet"), 99),
            order.index(e["axis"]) if e.get("axis") in order else 99,
            e.get("axis") or "")


def _new_chunk(key, kind, name):
    return {"key": key, "kind": kind, "name": name, "praise": [], "critique": [],
            "notes": [], "sev": 0.0, "significant": False, "facets": set(), "digest": False,
            "guide": _guide_titles(kind, name), "structure": None, "group": None}


def _cluster(c):
    """(индекс кластера, подпорядок) по плану тем."""
    fac = {f for f in (c.get("facets") or set()) if f}
    if c.get("digest") or c.get("kind") == "minor":
        return (9, 0)
    if c.get("kind") == "structure":
        sub = 1 + (STRUCT_ORDER.index(c["structure"]) if c.get("structure") in STRUCT_ORDER else 50)
        return (1, sub)
    if c.get("kind") == "genre":
        return (1, 70)
    if fac & {"arc"}:
        return (1, 0)
    if fac & {"architecture"}:
        return (1, 50)
    if fac & {"form"}:
        return (1, 60)
    if fac & {"genre-contract"}:
        return (1, 80)
    if fac & {"audience"}:
        return (1, 90)
    if fac & {"tension-rhythm", "pacing", "ending", "hook"}:
        return (2, 0)
    if fac & {"character-appeal"}:
        return (3, 0)
    if fac & {"theme"}:
        return (4, 0)
    if fac & {"worldbuilding"}:
        return (5, 0)
    if fac & {"prose", "immersion", "tone", "imagery", "narration", "dialogue", "humor"}:
        return (6, 0)
    if fac & {"repetition", "continuity", "economy"}:
        return (7, 0)
    return (8, 0)


def _order_key(c):
    cl, sub = _cluster(c)
    return (cl, sub, -c["sev"], 0 if c.get("significant") else 1)


def _add(parts, e, sign):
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


def build(script, labels=None, local=None, concept_names=None, notes=None):
    """script (verdict.build) + нейтральные items → список тем (значимые + мелкие каркасы/жанры +
    сводные мелочи), отсортированных по плану тем; нейтральные ярлыки — как `notes` в темах."""
    parts = OrderedDict()
    for key, sign in _SIGN_KEYS:
        for e in (script.get(key) or []):
            _add(parts, e, sign)

    for group, title in MERGE_PAIRS:                       # сливаем близкие грани
        keys = [k for k in parts if k.startswith("facet:") and (parts[k]["facets"] & group)]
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
        parts["facet:" + title] = merged

    chunks = []
    for c in parts.values():
        c["sev"] = max([float(e.get("severity") or 0) for e in c["praise"] + c["critique"]] or [0.0])
        c["significant"] = any(e.get("level") == "significant" for e in c["praise"] + c["critique"])
        chunks.append(c)

    digest = OrderedDict()                                 # мелочь-facet'ы → сводные блоки
    for c in chunks:
        if c["significant"] or c["kind"] in ("structure", "genre"):
            continue
        bucket = _digest_bucket(next(iter(c["facets"]), "?"))
        d = digest.setdefault("minor:" + bucket, _new_chunk("minor:" + bucket, "minor", bucket))
        d["praise"] += c["praise"]
        d["critique"] += c["critique"]
        d["facets"] |= c["facets"]
        d["digest"] = True
    for d in digest.values():
        d["sev"] = max([float(e.get("severity") or 0) for e in d["praise"] + d["critique"]] or [0.0])

    theme_chunks = [c for c in chunks if c["significant"]]
    # незначимые каркасы/жанры — сжать в один короткий блок (D-205), не дробить
    small = [c for c in chunks if (not c["significant"]) and c["kind"] in ("structure", "genre")]
    if small:
        m = _new_chunk("minor:формы", "facet", "Прочие формы и жанры")
        m["facets"] = {"architecture"}
        for c in small:
            m["praise"] += c["praise"]
            m["critique"] += c["critique"]
        m["sev"] = max([c["sev"] for c in small] or [0.0])
        theme_chunks.append(m)
    allc = theme_chunks + list(digest.values())

    for c in allc:                                         # порядок находок внутри темы
        for key in ("praise", "critique"):
            c[key].sort(key=_axis_key)

    _attach_notes(allc, notes or {})                       # нейтральные заметки в темы
    for c in allc:
        c["budget"] = _budget(c)
    allc.sort(key=_order_key)
    fit = script.get("fit") or {}
    for c in allc:
        c["cluster"] = CLUSTERS[_cluster(c)[0]]
        if c["kind"] == "structure":
            c["fit"] = fit.get(c["structure"])
        elif c["kind"] == "genre":
            c["genres"] = script.get("genres") or []
    return allc


def _attach_notes(allc, notes):
    """Нейтральные ярлыки — в тему с тем же facet'ом (иначе сводный блок «Наблюдения»)."""
    by_facet = {}
    for c in allc:
        for f in c["facets"]:
            by_facet.setdefault(f, c)
    extra = None
    for it in notes:
        f = it.get("facet")
        c = by_facet.get(f)
        if c is None:
            if extra is None:
                extra = _new_chunk("notes:Наблюдения", "facet", "Наблюдения")
                extra["digest"] = True
                allc.append(extra)
            c = extra
        c["notes"].append(it)
    for c in allc:
        c["notes"].sort(key=_axis_key)
        if c["notes"] and not c["significant"] and c["kind"] not in ("structure", "genre"):
            c["digest"] = True


def _local_signal(name, local):
    a = local or {}
    if name == "динамика и развязка":
        q = (a.get("tension_peak") or {}).get("quartile")
        return f"пик напряжения Q{q}" if q else ""
    if name == "герой и его изменение":
        r = a.get("repeats") or []
        return f"повторы: {r[0][0]}×{r[0][1]}" if r else ""
    if name == "настроение и образ":
        dr = a.get("dialogue_ratio")
        return f"диалог≈{dr:.0%}" if isinstance(dr, (int, float)) else ""
    return ""


def _sup(e):
    ev = f" «{e['evidence']}»" if (e.get("evidence") or "").strip() else ""
    return f"{e['facet']}.{e['axis']}={e['value']}{ev}"


def intents(script, chunks, local=None):
    """0–N обоснованных предположений о замысле: ведущее + альтернативы, у каждой — опоры."""
    fit = script.get("fit") or {}
    cands = []
    for st in (script.get("structures") or []):
        lvl = fit.get(st)
        sc = 3.0 if lvl == "strong" else (2.0 if lvl == "partial" else 1.0)
        sup = [f"каркас {st}: fit={lvl}"]
        fnd = [e for c in chunks if c.get("structure") == st for e in c["praise"] + c["critique"]]
        sup += [_sup(e) for e in fnd[:1]]
        cands.append({"label": st, "kind": "structure", "score": sc, "supports": sup})
    for g in (script.get("genres") or []):
        fnd = [e for c in chunks if c.get("kind") == "genre" and c["name"] == g
               for e in c["praise"] + c["critique"]]
        sc = 2.0 if any(e.get("value") == "yes" for e in fnd) else 1.2
        cands.append({"label": g, "kind": "genre", "score": sc,
                      "supports": [f"жанр {g}"] + [_sup(e) for e in fnd[:1]]})
    for name, facs in INTENT_ARCHETYPES:
        fnd = [e for c in chunks if (c["facets"] & facs) for e in c["praise"] + c["critique"]]
        sig = [e for e in fnd if e.get("level") == "significant"]
        if not sig:
            continue
        sc = max(float(e.get("severity") or 0) for e in sig) * 3.0
        sup = [_sup(e) for e in sig[:2]]
        loc = _local_signal(name, local)
        if loc:
            sup.append(loc)
        cands.append({"label": name, "kind": "focus", "score": sc, "supports": sup})
    if not cands:
        return []
    cands.sort(key=lambda c: -c["score"])
    leader = cands[0]
    kept = [c for c in cands if c["score"] >= max(INTENT_MIN, leader["score"] - INTENTS_MARGIN)]
    kept = kept[:INTENTS_MAX]

    # слить ведущее с совместимой «вложенностью» (форма + образ = одно прочтение)
    if leader["kind"] in ("structure", "genre"):
        for c in kept[1:]:
            if c["kind"] == "focus":
                leader["label"] = f"{c['label']} — {leader['label']}"
                leader["supports"] = leader["supports"] + c["supports"]
                kept.remove(c)
                break

    out = []
    for i, c in enumerate(kept):
        others = [o for o in kept if o is not c]
        dist = [s for s in c["supports"] if all(s not in o["supports"] for o in others)]
        if i > 0 and not dist:                             # альтернатива без отличия — не гипотеза
            continue
        out.append({"label": c["label"], "leading": i == 0, "score": round(c["score"], 2),
                    "supports": c["supports"], "distinguishing": dist})
    return out


def total_budget(chunks):
    if not chunks:
        return (0, 0)
    lo = sum(int(c.get("budget") or 3) for c in chunks)
    return (lo, lo + len(chunks))


def voice_marks(chunks):
    """Что голос обязан объяснить: [(метка, тема, находка)] — важные замечания [С1] (D-215) и
    большие удачи [У1] (D-217)."""
    crit = [(c, e) for c in chunks for e in c["critique"] if e.get("level") == "significant"]
    wins = [(c, e) for c in chunks for e in c["praise"] if win(e) == "big"]
    return [(f"{letter}{n}", c, e) for letter, found in (("С", crit), ("У", wins))
            for n, (c, e) in enumerate(found, 1)]


def intent_budget(n):
    """Бюджет блока упора: 1 предположение → 2–3 предложения, 2 → 3–4, 3 → 4–5."""
    return max(2, min(5, 2 + int(n)))


def _line(sign, e, concept_names=None):
    ev = f' — «{e["evidence"]}»' if (e.get("evidence") or "").strip() else ""
    conf = f" [{e.get('confidence','?')}]" if e.get("confidence") else ""
    ids = e.get("concepts") or []
    tags = ("  (" + ", ".join(
        f"§{i}" + (f" {concept_names.get(i, '')}" if (concept_names or {}).get(i) else "")
        for i in ids[:2]) + ")") if ids else ""
    return f"  {sign} {e['facet']}.{e['axis']} = {e['value']}{conf}{tags}{ev}"


def _note_line(it):
    return f"  · {it.get('facet')}.{it.get('axis')} = {it.get('value')}"


def brief(script, chunks, concept_names=None, max_minor=None, intents=None, advice=None):
    """Полный текстовый бриф: предположения о замысле → темы (с находками и заметками).

    `advice` (advice_map) добавляет пояснения, метки [С1]/[У1] и «вскользь» у малых удач: это для
    голоса, в диалоге не нужно (D-215). Слов «средняя удача» в брифе нет: голос их повторял (D-217)."""
    marks = {id(e): m for m, _, e in voice_marks(chunks)} if advice else {}
    lines = ["БРИФ ПО ТЕМАМ (все куски — это то, что критик знает):"
             if max_minor is None else
             "БРИФ ПО ТЕМАМ (знание; в отзыве: значимые темы — подробно, мелкие — в пару фраз, "
             "но тоже понятно; не больше %d мелких тем)" % max_minor]
    if intents:
        lines.append(f"ПРЕДПОЛОЖЕНИЯ О ЗАМЫСЛЕ (ведущее первым; рассуждай условно, "
                     f"бюджет блока ≈{intent_budget(len(intents))} предл.):")
        for it in intents:
            tag = "ведущее" if it.get("leading") else "альтернатива"
            sup = "; ".join(it.get("supports") or [])
            d = it.get("distinguishing") or []
            extra = ("  отличается: " + "; ".join(d)
                     if (d and set(d) != set(it.get("supports") or [])) else "")
            lines.append(f"  [{tag}] {it['label']} — опоры: {sup}{extra}")
    if not chunks:
        return "\n".join(lines)
    for c in chunks:
        n = len(c["praise"]) + len(c["critique"])
        nm = len(c["notes"])
        if c.get("digest"):
            lines.append(f"[мелко] МЕЛОЧИ: {c['name']} (находок: {n}; ≈{c['budget']} предл.) — "
                         "ОТДЕЛЬНЫЙ блок с отдельной меткой эмоции; про каждое замечание — "
                         "что это и что делать")
        elif c.get("significant"):
            extra = _head_extra(c)
            lines.append(f"[значимо] ТЕМА ({c.get('cluster','')}): {c['name']}{extra} "
                         f"(находок: {n}; ≈{c['budget']} предл.)")
        else:                                              # мелкий каркас/жанр — коротко
            lines.append(f"[мелко] ТЕМА ({c.get('cluster','')}): {c['name']}{_head_extra(c)} "
                         f"— коротко (≈{c['budget']} предл.)")
        for e in c["praise"]:
            big = id(e) in marks
            lines.append(_line("+", e, concept_names)
                         + (f"  → метка [{marks[id(e)]}]" if big else
                            "  (вскользь)" if advice and win(e) == "small" else ""))
            if big:
                lines += _advice_lines(e, advice, _WIN_LINES)
        for e in c["critique"]:
            mark = f"  → метка [{marks[id(e)]}]" if id(e) in marks else ""
            lines.append(_line("-", e, concept_names) + mark)
            lines += _advice_lines(e, advice)
        for it in c["notes"][:NOTES_MAX]:
            lines.append(_note_line(it))
        if c.get("quote"):
            lines.append(quotes_mod.brief_line(c["quote"]))
        if c.get("guide"):
            lines.append("  раздел методички: " + "; ".join("§" + g for g in c["guide"]))
    return "\n".join(lines)


def _head_extra(c):
    if c["kind"] == "structure":
        return f", похоже на {c['structure']} (подходит: {c.get('fit') or '?'})"
    if c["kind"] == "genre":
        gs = f" (распознаны: {', '.join(c.get('genres') or [])})" if c.get("genres") else ""
        return f", жанровая группа {c['name']}{gs}"
    return f" (грани: {', '.join(sorted(x for x in c['facets'] if x))})"
