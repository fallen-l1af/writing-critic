# -*- coding: utf-8 -*-
"""Вердикт: ярлыки → похвала/критика, severity и «живой поток» (D-21, D-25, D-31)."""


def _polarity(labels, facet, axis, value):
    for ax in labels["facets"].get(facet, {}).get("axes", []):
        if ax["id"] == axis:
            pol = ax.get("polarity", {})
            if value in pol.get("ok", []):
                return "ok"
            if value in pol.get("bad", []):
                return "bad"
    return None


def build(consensus_items, labels, rubric, local=None, threshold=None):
    if threshold is None:                       # порог берём из rubric (D-55/D-56)
        threshold = (rubric.get("abbreviation", {}) or {}).get("significance_threshold", 0.5)
    weights = (rubric.get("weights", {}) or {}).get("facet", {})
    praise, critique = [], []
    for it in consensus_items:
        pol = _polarity(labels, it["facet"], it["axis"], it["value"])
        if pol is None:
            continue
        w = float(weights.get(it["facet"], 0.5))
        sev = round(w * (1.0 if it["confidence"] == "high" else 0.5), 3)
        entry = {"facet": it["facet"], "axis": it["axis"], "value": it["value"],
                 "evidence": it["evidence"], "severity": sev,
                 "level": "significant" if sev >= threshold else "minor"}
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

    def _sort(items):
        return sorted(items, key=lambda e: -e["severity"])

    def _split(items):
        s = [e for e in _sort(items) if e["level"] == "significant"]
        m = [e for e in _sort(items) if e["level"] == "minor"]
        return s, m

    ps, pm = _split(praise)
    cs, cm = _split(critique)

    task = None
    if cs:
        e = cs[0]
        task = f"взгляни на «{e['facet']}.{e['axis']}» = {e['value']}"

    return {
        "praise_significant": ps, "praise_minor": pm,
        "critique_significant": cs, "critique_minor": cm,
        "task": task,
        "counts": {"praise": len(praise), "critique": len(critique)},
    }
