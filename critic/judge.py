# -*- coding: utf-8 -*-
"""Судья: ярлыки из меню (concepts/labels.txt) + улики (VISION I3/I6)."""

import json
import re

SYSTEM = (
    "Ты — строгий литературный аналитик. Оцени текст по заданным осям и верни "
    "ТОЛЬКО JSON-объект вида {\"labels\":[{\"facet\":..,\"axis\":..,\"value\":..,"
    "\"confidence\":\"high|low\",\"evidence\":\"короткая цитата или пусто\"}]}. "
    "value бери СТРОГО из меню оси. Если не определить — value=\"unclear\", "
    "confidence=\"low\". Где evidence обязательна — приведи точную цитату из текста. "
    "Оцени ВСЕ перечисленные оси — по одному ярлыку на каждую, ничего не пропускай. "
    "Никаких пояснений вне JSON."
)


def menu_text(labels, facets):
    out = []
    for f in facets:
        fd = labels["facets"].get(f)
        if not fd:
            continue
        out.append(f"[{f}]")
        for ax in fd.get("axes", []):
            ev = ax.get("evidence", "none")
            out.append(f"  {ax['id']} ({ev}): {' | '.join(ax['values'])}"
                       f"  // {ax.get('question','')}")
    return "\n".join(out)


def parse_json(s):
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\n?|\n?```$", "", s).strip()
    data = None
    try:
        data = json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}|\[.*\]", s, re.S)
        if not m:
            raise ValueError("в ответе судьи нет JSON")
        data = json.loads(m.group(0))
    # модель иногда возвращает МАССИВ ярлыков вместо объекта
    if isinstance(data, list):
        data = {"labels": data}
    return data


def _in_menu(labels, facet, axis, value):
    for ax in labels["facets"].get(facet, {}).get("axes", []):
        if ax["id"] == axis:
            return value in ax["values"]
    return False


def _evidence_ok(labels, facet, axis, ev, norm_text):
    for ax in labels["facets"].get(facet, {}).get("axes", []):
        if ax["id"] == axis:
            if ax.get("evidence") != "required":
                return True
            return bool(ev) and ev.strip()[:40] in norm_text
    return False


def few_shot_text(examples):
    if not examples:
        return ""
    lines = ["ПРИМЕРЫ-ИЛЛЮСТРАЦИИ понятий (ориентир, не перефразируй и не копируй):"]
    for e in examples:
        kind = "КОНТРПРИМЕР" if e.get("kind") == "counterexample" else "пример"
        lab = e.get("label")
        labtxt = f" → {lab['facet']}.{lab['axis']} = {lab['value']}" if lab else ""
        why = f"  // {e['why']}" if e.get("why") else ""
        lines.append(f'- ({kind}) "{e.get("quote", "")}"{labtxt}{why}')
    return "\n".join(lines)


def judge_once(provider, model, labels, facets, text, temperature=0.0, norm_text=None,
               few_shot=""):
    menu = menu_text(labels, facets)
    fs = f"\n\n{few_shot}" if few_shot else ""
    user = (f"МЕНЮ ОСЕЙ:\n{menu}{fs}\n\nТЕКСТ:\n\"\"\"\n{text}\n\"\"\"")
    raw = provider.chat(
        model, [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": user}],
        temperature=temperature, json_mode=True)
    data = parse_json(raw)
    items = []
    norm_text = norm_text or text
    for it in data.get("labels", []):
        f, a = it.get("facet"), it.get("axis")
        v = it.get("value")
        ev = (it.get("evidence") or "").strip()
        conf = it.get("confidence", "low")
        if not _in_menu(labels, f, a, v):
            v, conf = "unclear", "low"
        elif not _evidence_ok(labels, f, a, ev, norm_text):
            conf = "low"
        items.append({"facet": f, "axis": a, "value": v,
                      "confidence": conf, "evidence": ev})
    return items
