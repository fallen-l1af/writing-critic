# -*- coding: utf-8 -*-
"""Вердикт: ярлыки → похвала/критика, severity и «живой поток» (D-21, D-25, D-31)."""

from . import intent as intent_mod
from . import structures as st_mod


def _polarity(labels, facet, axis, value):
    ax = st_mod.axis_index(labels).get((facet, axis))
    if not ax:
        return None
    pol = ax.get("polarity", {})
    vals = str(value).split(", ") if ax.get("multi") else [value]
    if any(v in pol.get("bad", []) for v in vals):
        return "bad"
    if any(v in pol.get("ok", []) for v in vals):
        return "ok"
    return None


def win_size(ax, value, weight, confidence, evidence, rubric):
    """Величина удачи: big / mid / small — по весам и порогам из rubric (D-217)."""
    conf = (rubric.get("weights", {}) or {}).get("praise") or {}
    strength = conf.get("strength") or {"big": 1.0, "mid": 0.65, "small": 0.3}
    limits = conf.get("thresholds") or {"big": 0.7, "mid": 0.4}
    vals = str(value).split(", ") if ax.get("multi") else [str(value)]
    marks = ax.get("praise") or {}
    kind = next((k for k in ("big", "small") if any(v in (marks.get(k) or []) for v in vals)), "mid")
    score = float(strength[kind]) * (0.5 + float(weight) / 2) * (1.0 if confidence == "high" else 0.5)
    if score >= float(limits["big"]) and (evidence or "").strip():
        return "big"
    return "mid" if score >= float(limits["mid"]) else "small"


def build(consensus_items, labels, rubric, local=None, threshold=None,
          structures=None, fit=None, guess=None, excuses=None):
    """`guess` — угаданный замысел, `excuses` — что он объясняет: такие замечания уходят в hidden и otherwise (D-264)."""
    if threshold is None:                       # порог берём из rubric (D-55/D-56)
        threshold = (rubric.get("abbreviation", {}) or {}).get("significance_threshold", 0.5)
    weights = (rubric.get("weights", {}) or {}).get("facet", {})
    wstruct = (rubric.get("weights", {}) or {}).get("structure", {})
    praise, critique = [], []
    for it in consensus_items:
        pol = _polarity(labels, it["facet"], it["axis"], it["value"])
        if pol is None:
            continue
        grp = st_mod.group_of_axis(labels, it["facet"], it["axis"])
        st = grp if it["facet"] == "architecture" else None
        ax = st_mod.axis_index(labels).get((it["facet"], it["axis"])) or {}
        w = float(weights.get(it["facet"], 0.5))
        if st:
            w *= float(wstruct.get(st, 1.0))
        sev = round(w * (1.0 if it["confidence"] == "high" else 0.5), 3)
        entry = {"facet": it["facet"], "axis": it["axis"], "value": it["value"],
                 "evidence": it["evidence"], "severity": sev, "structure": st,
                 "group": grp, "concepts": list(ax.get("concepts") or []),
                 "level": "significant" if sev >= threshold else "minor"}
        if pol == "ok":
            entry["win"] = win_size(ax, it["value"], w, it["confidence"], it["evidence"], rubric)
            if entry["win"] == "big":              # большая удача достойна своей темы
                entry["level"] = "significant"
        (praise if pol == "ok" else critique).append(entry)

    # локальные находки → мелкая критика
    local = local or {}
    if local.get("repeats"):
        critique.append({"facet": "repetition", "axis": "repeats",
                         "value": ", ".join(f"{w}×{c}" for w, c in local["repeats"][:6]),
                         "evidence": "", "severity": 0.2, "level": "minor"})
    if local.get("crutch"):
        critique.append({"facet": "repetition", "axis": "crutch",
                         "value": ", ".join(f"{w}×{c}" for w, c in local["crutch"][:6]),
                         "evidence": "", "severity": 0.2, "level": "minor"})
    if local.get("cliche"):
        critique.append({"facet": "prose", "axis": "cliche",
                         "value": ", ".join(f"{w}×{c}" for w, c in local["cliche"][:6]),
                         "evidence": "", "severity": 0.3, "level": "minor"})
    limits = rubric.get("wordy") or {}
    for key, words in (local.get("wordy") or {}).items():
        n = sum(c for _, c in words)
        if key in limits and n >= limits["least"] and 1000 * n > limits[key] * max(1, local.get("word_count", 0)):
            critique.append({"facet": "prose", "axis": key,
                             "value": ", ".join(f"{w}×{c}" for w, c in words[:6]),
                             "evidence": "", "severity": 0.2, "level": "minor"})
    # локальная похвала: что в тексте уже сделано хорошо (чтобы критик это назвал)
    a = local or {}
    if a.get("dialogue_ratio", 0) >= 0.35:
        praise.append({"facet": "dialogue", "axis": "share",
                       "value": f"диалог {a['dialogue_ratio']:.0%} текста",
                       "evidence": "", "severity": 0.2, "level": "minor"})
    if a.get("word_count", 0) and a.get("word_count", 0) <= 400:
        praise.append({"facet": "form", "axis": "scale",
                       "value": f"короткая форма ({a.get('word_count')} слов) — плотно и по делу",
                       "evidence": "", "severity": 0.2, "level": "minor"})
    if a.get("paragraphs", 0) >= 6:
        praise.append({"facet": "form", "axis": "paragraphs",
                       "value": f"{a['paragraphs']} абзацев — текст разбит и читается легко",
                       "evidence": "", "severity": 0.15, "level": "minor"})
    tp = (a.get("tension_peak") or {})
    if tp.get("quartile") in (3, 4):
        praise.append({"facet": "tension-rhythm", "axis": "peak",
                       "value": "пик напряжения в финальной части — хорошая дуга",
                       "evidence": "", "severity": 0.25, "level": "minor"})
    if not a.get("cliche"):
        praise.append({"facet": "prose", "axis": "cliche",
                       "value": "штампов не замечено — язык свой, живой",
                       "evidence": "", "severity": 0.15, "level": "minor"})
    if not a.get("crutch"):
        praise.append({"facet": "prose", "axis": "crutch",
                       "value": "слов-паразитов нет — фразы чистые",
                       "evidence": "", "severity": 0.15, "level": "minor"})
    sm = a.get("sentence_mean") or 0
    if 8 <= sm <= 20:
        praise.append({"facet": "prose", "axis": "rhythm",
                       "value": f"средняя длина фразы {sm:.0f} слов — ритм ровный, читается легко",
                       "evidence": "", "severity": 0.15, "level": "minor"})
    if a.get("pov") in ("first", "third"):
        praise.append({"facet": "narration", "axis": "pov",
                       "value": "точка зрения выдержана последовательно",
                       "evidence": "", "severity": 0.1, "level": "minor"})

    for e in praise:
        e.setdefault("win", "small")               # посчитанное кодом — просто нет ошибки

    def _sort(items):
        return sorted(items, key=lambda e: -e["severity"])

    def _split(items):
        s = [e for e in _sort(items) if e["level"] == "significant"]
        m = [e for e in _sort(items) if e["level"] == "minor"]
        return s, m

    critique, hidden, otherwise = intent_mod.sort_out(critique, guess or [], excuses or {})
    ps, pm = _split(praise)
    cs, cm = _split(critique)

    task = None
    if cs:
        e = cs[0]
        task = f"взгляни на «{e['facet']}.{e['axis']}» = {e['value']}"

    return {
        "praise_significant": ps, "praise_minor": pm,
        "critique_significant": cs, "critique_minor": cm,
        "hidden": _sort(hidden), "otherwise": _sort(otherwise),
        "task": task,
        "structures": list(structures or []), "fit": dict(fit or {}),
        "counts": {"praise": len(praise), "critique": len(critique)},
    }
