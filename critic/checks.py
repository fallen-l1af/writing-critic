# -*- coding: utf-8 -*-
"""Второй запрос судье, одновременно с первым (D-262, D-264): проверки концепций, свои шкалы и замысел.

Вопросы — в concepts/checks.txt и concepts/intent.txt. Ответы становятся такими же ярлыками, как у первого запроса, поэтому
голосование, вердикт и пояснения у них общие; `extend` добавляет для этого оси в меню."""

from . import extracts, judge
from . import structures as st_mod
from .knowledge import load_checks, load_intent, parse_tags
from .provider import size
from .selector import select

SYSTEM = (
    "Ты — редактор: читаешь рассказ внимательно и честно. Верни ТОЛЬКО JSON, в одну строку, без отступов и пояснений: "
    '{"weak":{"TEN-005":"дословная цитата"},"good":{"CHR-014":"дословная цитата"},"na":["NAR-010"],'
    '"scales":[{"axis":"unity","evidence":"дословная цитата","value":"значение"}],'
    '"intent":[{"part":"имя части","evidence":"дословная цитата","value":"ответ","others":[{"evidence":"дословная цитата",'
    '"value":"другой ответ"}]}],"thought":"одна фраза: о чём рассказ"}.\n'
    "Везде сначала найди место в тексте, потом по нему выбери ответ, а не наоборот. Цитаты копируй дословно, 3–10 слов подряд; не выдумывай.\n"
    "ПРОВЕРКИ. По каждой сделай то, о чём она просит, и реши: weak — слабое место, которое автору стоит переписать, цитата показывает его; "
    "good — удалось лучше всего в рассказе, таких не больше пяти; na — приёма нет, и рассказу он не нужен; ok — всё в порядке, в ответ не "
    "пиши. Рассказ может быть без единого слабого места, а может быть с несколькими: не ищи weak для счёта и не прощай его из уважения к автору.\n"
    "ШКАЛЫ. Каждой — одно значение; не определить — unclear.\n"
    "ЗАМЫСЕЛ. Не хорошо ли вышло, а чего автор хотел. value — самый вероятный ответ; не понять — unclear. others: как ещё мог бы понять "
    "это внимательный читатель? Приведи место, которое его к этому подтолкнёт, не то же, что у главного ответа. Не больше одного на часть. "
    "Нет такого места — пустой список."
)
FINISH = (
    "КАК РАБОТАТЬ: сначала проверки подряд, потом шкалы, потом части замысла. По каждому пункту выпиши найденное место, скажи, что из "
    "него следует, и реши: это решение и его цитата окончательные. Второго списка не составляй, JSON в раздумьях не пиши. Последняя "
    "часть — {last}: записал её — раздумья окончены, сразу пиши JSON."
)
GOOD_MAX = 5
SILENT = ("ok", "n/a")             # «всё в порядке» и «приёма нет»: голосуют, но в отзыв не идут
INTENT = "intent"                  # facet ответов о замысле


def _facet(concepts, cid):
    return parse_tags(concepts[cid].get("tags", "")).get("facet", ["?"])[0]


def plan(labels, concepts, form, data=None, intent=None):
    """Что спросить у этого рассказа: {checks: {id: вопрос}, scales, parts}. Жанр не распознан — берём только общие концепции."""
    data, intent = data or load_checks(), intent or load_intent()
    fit = {c for ids in select(concepts, form, strict=True).values() for c in ids}
    asked = {c for ax in st_mod.axis_index(labels).values() for c in ax.get("concepts") or []}
    names = {c["id"]: c.get("name", "") for c in concepts["concepts"]}
    return {"checks": {i: (names[i], q) for i, q in data["checks"].items() if i in fit and i not in asked},
            "scales": {k: s for k, s in data["scales"].items() if set(s["concepts"]) & fit},
            "parts": [p for p in intent["parts"] if not p.get("first")]}


def extend(labels, concepts, data=None, intent=None):
    """Меню первого запроса вместе с осями второго: по нему считаются вердикт, величина удачи и пояснения голосу."""
    data, intent = data or load_checks(), intent or load_intent()
    by = {c["id"]: c for c in concepts["concepts"]}
    facets = {f: {**fd, "axes": list(fd.get("axes") or [])} for f, fd in labels["facets"].items()}

    def put(facet, ax):
        facets.setdefault(facet, {"axes": []})["axes"].append(ax)
    for cid, question in data["checks"].items():
        put(_facet(by, cid), {"id": cid, "question": question, "values": ["weak", "good", *SILENT], "evidence": "required",
                              "polarity": {"ok": ["good"], "bad": ["weak"]}, "concepts": [cid]})
    for name, s in data["scales"].items():
        put(_facet(by, s["concepts"][0]), _scale(name, s))
    for p in intent["parts"]:
        if p.get("bad"):
            put(p["facet"], _scale(p["id"], p))
    return {**labels, "facets": facets}


def _scale(name, s):
    return {"id": name, "question": s["question"], "values": [*s["values"], "unclear", "n/a"], "evidence": "required",
            "absence": s.get("absence") or [], "polarity": {"ok": s.get("ok") or [], "bad": s.get("bad") or []},
            "praise": s.get("praise") or {}, "concepts": s["concepts"], "advice": s.get("advice") or {}}


def messages(todo, text, limit=None):
    """limit — сколько знаков примет сервис (D-250): не хватает места — короче выписки, а не рассказ и вопросы."""
    def values(p):
        return " | ".join(f"{k} ({v})" for k, v in p["values"].items()) + " | unclear"
    lists = [("ПРОВЕРКИ", [f"  {i} {name}: {q}" for i, (name, q) in todo["checks"].items()]),
             ("ШКАЛЫ", [f"  {k}: {s['question']}\n    {values(s)}" for k, s in todo["scales"].items()]),
             ("ЧАСТИ ЗАМЫСЛА", [f"  {p['id']}: {p['question']}\n    {values(p)}" for p in todo["parts"]])]
    menu = "\n\n".join(f"{title}:\n" + "\n".join(rows) for title, rows in lists if rows)

    def build(most, cut=None):
        return [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f'{menu}\n\nТЕКСТ:\n"""\n{text}\n"""\n\n{extracts.notes(text, most)[:cut]}\n\n'
                                            + FINISH.format(last=todo["parts"][-1]["id"])}]
    most = extracts.MOST
    out = build(most)
    while limit and size(out) > limit and most > 0:
        most = max(0, most - max(100, size(out) - limit))         # выписка о героях бывает короче, чем most: одного шага мало
        out = build(most)
    over = size(out) - limit if limit else 0
    return build(0, -over) if over > 0 else out


def ask(provider, model, todo, labels, text, temperature=0.0):
    """Один прогон второго запроса → ярлыки. `labels` — уже с осями второго запроса (`extend`)."""
    return parse(judge.ask_json(provider, model, messages(todo, text, getattr(provider, "request_max", None)), temperature), todo, labels, text)


def _pairs(v):
    """{id: цитата}; модель иногда отдаёт список таких словарей или несколько цитат сразу."""
    out = {}
    for d in v if isinstance(v, list) else [v]:
        for k, q in (d.items() if isinstance(d, dict) else [(d, "")]):
            out[str(k).split()[0] if str(k).strip() else ""] = str((q[0] if q else "") if isinstance(q, list) else q or "")
    return out


def parse(data, todo, labels, text):
    plain = judge._plain(text)
    home = {a: (f, ax) for (f, a), ax in st_mod.axis_index(labels).items()}
    out = []

    def quote(q):
        """Настоящая цитата или пусто."""
        q = judge.real_quote(str(q or "").strip(), text, plain)
        return q if judge.quote_in_text(q, plain) else ""

    def put(axis, value, ev=""):
        facet, ax = home[axis]
        if value not in ax["values"]:
            value = "unclear" if "unclear" in ax["values"] else "ok"
        raw = str(ev or "").strip()
        unproven = not raw and value in ax.get("absence", [])
        if value in ("unclear", *SILENT):
            ev = ""
        elif not unproven:
            ev = quote(raw)
            if not ev:                         # вывод без настоящей цитаты не считается (D-210)
                return
        if value in ax.get("absence", []) and not any(value in v for v in ax["polarity"].values()):
            value, ev = "n/a", ""              # «этого нет», и это не хорошо и не плохо: говорить не о чем
        out.append({"facet": facet, "axis": axis, "value": value, "evidence": ev, "unproven": unproven,
                    "confidence": "low" if unproven or value == "unclear" else "high"})

    weak, good, na = (_pairs(data.get(k) or {}) for k in ("weak", "good", "na"))
    good = dict(list(good.items())[:GOOD_MAX])
    for cid in todo["checks"]:
        value = "weak" if cid in weak else "good" if cid in good else "n/a" if cid in na else "ok"
        put(cid, value, weak.get(cid) or good.get(cid))
    scales = {it.get("axis"): it for it in reversed(_rows(data.get("scales")))}      # повторила шкалу — верим первому ответу
    for name in todo["scales"]:
        it = scales.get(name)
        if it:
            put(it["axis"], str(it.get("value")), it.get("evidence"))
    parts = {p["id"]: p for p in todo["parts"]}
    for it in _rows(data.get("intent")):
        p, value = parts.pop(it.get("part"), None), str(it.get("value"))
        if not p or value not in p["values"]:
            continue
        ev = quote(it.get("evidence"))
        if not ev:                             # догадка без места в тексте ничего не оправдывает
            continue
        others = [{"value": o["value"], "evidence": quote(o.get("evidence"))} for o in _rows(it.get("others"))
                  if o.get("value") in p["values"] and o["value"] != value]
        out.append({"facet": INTENT, "axis": p["id"], "value": value, "evidence": ev, "confidence": "high",
                    "others": [o for o in others if o["evidence"]][:1]})
    return out


def unfinished(ended, intent):
    """Оборванный рассказ или забытое дело — замечание, а не выбор автора."""
    part = next(p for p in intent["parts"] if p["id"] == "finished")
    return [{"facet": part["facet"], "axis": part["id"], **ended, "confidence": "high"}] if ended["value"] in part["bad"] else []


def _rows(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def split(items):
    """(находки для вердикта, ответы о замысле)."""
    return ([i for i in items if i["facet"] != INTENT and i["value"] not in SILENT],
            [i for i in items if i["facet"] == INTENT])
