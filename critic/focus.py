# -*- coding: utf-8 -*-
"""О чём Поли скажет в отзыве: находки критика → 5–7 абзацев (docs/VOICE_PLAN.md).

Место — одна тема или одна цитата, сколько бы находок её ни касалось. Места, их порядок, задание и совет выбирает код, поэтому они одинаковы
для одного разбора (I1); голос только рассказывает. Таблицы — concepts/voice.txt."""

import re

HARM = 1.5                                # во столько раз важнее то, что касается задуманного
WIN = {"big": 1.0, "mid": 0.7}            # мелкая удача — просто нет ошибки, о ней не говорим
USUAL = 0.6                               # удача, которую критик видит почти у всех
MANY = {"repeats": 5, "crutch": 4}        # реже — и упоминать не стоит: одно «просто» есть у каждого
WINS, WEAK, EDITS, TOPICS = 2, 2, 3, 2    # удач в абзаце, абзацев о слабом, мест для правки, тем для разговора
COUNTED = ("repeats", "crutch", "cliche", "filters", "adverbs", "nominals")      # считает код: цитаты у них нет
LOCAL = {"repeats": "EDT-001", "crutch": "EDT-002", "cliche": "PRS-011", "filters": "PRS-003", "adverbs": "PRS-005", "nominals": "PRS-006"}      # их статьи
GROW = "grow"                            # level находки, которая не ошибка, а «можно сильнее»
TINY = "micro-fiction"
SHORT = 200                              # слов: короче — отзыв в 3–4 абзаца (автор, 2027-01-01); критик считает крошечным до 300
SAY = ("support", "hero", "feeling")      # какие части замысла назвать вслух
SPARE = ("idea", "ending", "world")       # и чем заменить те, что критик не понял


def _themes(table):
    return {ax: (name, t["level"]) for name, t in table["themes"].items() for ax in t["axes"]}


def _matches(value, allowed):
    return allowed == "any" or str(value) in allowed


def _norm(s):
    return re.sub(r"\W+", " ", str(s or "").lower().replace("ё", "е")).strip()


def words(e, table):
    """Находка словами: удача или слабое место."""
    w = table["words"].get(e["axis"]) or {}
    text = w.get("good" if "win" in e else "bad") or ""
    return text.get(str(e["value"]), "") if isinstance(text, dict) else text


def article(e):
    """Код статьи методички о находке."""
    return next(iter(e.get("concepts") or []), "") or LOCAL.get(e["axis"], "")


def counted(e, most=4):
    """Подсчёт кода словами: без чисел, иначе Поли их зачитывает."""
    return ", ".join(x.split("×")[0] for x in str(e["value"]).split(", ")[:most])


def split_disputes(praise, guess, table):
    """Похвала без той, что спорит с угаданным замыслом → (остаётся, спорная с другой догадкой `instead`)."""
    said = {g["axis"]: g["value"] for g in guess}
    keep, moot = [], []
    for e in praise:
        hit = next((d for d in table["disputes"] for part, vs in d["guess"].items()
                    if said.get(part) in vs and str(e["value"]) in (d["praise"].get(e["axis"]) or [])), None)
        if hit:
            moot.append({**e, "part": next(iter(hit["guess"])), "instead": hit["instead"], "vague": bool(hit.get("vague"))})
        else:
            keep.append(e)
    clear = {e["part"]: e["instead"] for e in moot if not e["vague"]}
    return keep, [{**e, "instead": clear.get(e["part"], e["instead"])} if e["vague"] else e for e in moot]


def same_lines(a, b):
    """Одно ли место рассказа: одна цитата внутри другой или четыре слова подряд общие."""
    a, b = _norm(a).split(), _norm(b).split()
    if not a or not b:
        return False
    n = min(4, len(a), len(b))
    runs = {tuple(a[i:i + n]) for i in range(len(a) - n + 1)}
    return any(tuple(b[i:i + n]) in runs for i in range(len(b) - n + 1))


def one_place(a, b, story):
    """Одни и те же строки или одно предложение рассказа: «свет погас» и «он не встал» из одной фразы — одна сцена."""
    if same_lines(a, b):
        return True
    a, b = _norm(a), _norm(b)
    return bool(a and b) and any(a in s and b in s for s in map(_norm, re.split(r"(?<=[.!?…])\s+", story or "")))


def _places(entries, serve, themes, table):
    """Находки → места: первая находка главная, остальные того же места при ней. Важные раньше. Упрёки об одном (`once`) — тоже одно место."""
    once = lambda e: next((i for i, axes in enumerate(table["once"]) if "win" not in e and e["axis"] in axes), None)      # noqa: E731

    def force(e):
        size = WIN.get(e.get("win"), 0) * (USUAL if e["axis"] in table["usual"] else 1) if "win" in e else 1.0
        theme, _ = themes.get(e["axis"], ("", 3))
        return size * float(e["severity"]) * (HARM if theme in serve else 1.0)

    out = []
    for e in sorted(entries, key=lambda e: (e["axis"] not in table["urgent"], -force(e), themes.get(e["axis"], ("", 3))[1], e["axis"])):
        theme, level = themes.get(e["axis"], ("", 3))
        quote = _norm(e.get("evidence"))
        home = next((p for p in out if theme and p["theme"] == theme or quote and quote == _norm(p["found"][0].get("evidence"))
                     or once(e) is not None and once(e) == once(p["found"][0])), None)
        if home:
            home["found"].append(e)
        else:
            out.append({"theme": theme, "level": level, "serves": theme in serve, "found": [e]})
    return out


def grows(place):
    return _main(place).get("level") == GROW


def _main(place):
    return place["found"][0]


def _counted(critique, story):
    """Подсчёты кода без имён: «конь×8» остаётся, «даниэль×8» нет. Имя посреди фразы пишется с большой буквы."""
    names = {w.lower() for w in re.findall(r"(?<=[а-яёa-z,] )[А-ЯЁA-Z][а-яёa-z]+", story or "")}
    out = []
    for e in critique:
        if e["axis"] in COUNTED:
            left = [x for x in str(e["value"]).split(", ") if x.split("×")[0] not in names]
            if e["axis"] == "crutch":                                      # «один раз как будто» — не повтор
                left = [x for x in left if not x.endswith("×1")]
            counts = [int(x.split("×")[1]) for x in left]
            if left and (max(counts) if e["axis"] == "repeats" else sum(counts)) >= MANY.get(e["axis"], 1):
                out.append({**e, "value": ", ".join(left)})
    return out


def _other_guess(guess, moot, script, table):
    """Одна другая догадка о замысле: критика, от которой больше зависит; нет — из спорной похвалы; нет и её — самая шаткая часть без ответа."""
    order = table["doubt"]
    rank = lambda part: order.index(part) if part in order else len(order)      # noqa: E731
    found = []
    for g in guess:
        for o in g.get("others") or []:
            hangs = sum(float(e["severity"]) for e in script.get("otherwise") or [] if f"{g['axis']}={g['value']}" in e["excuse"])
            hangs += sum(float(e["severity"]) for e in moot if (e["part"], e["instead"]) == (g["axis"], o["value"]))
            found.append((-hangs, rank(g["axis"]), {"part": g["axis"], "value": o["value"], "evidence": o["evidence"]}))
    for e in moot if not found else []:
        weight = sum(float(x["severity"]) for x in moot if (x["part"], x["instead"]) == (e["part"], e["instead"]))
        found.append((-weight, rank(e["part"]), {"part": e["part"], "value": e["instead"], "evidence": e["evidence"]}))
    if found:
        return min(found, key=lambda x: x[:2])[2]
    said = {g["axis"]: g for g in guess if not g.get("author")}                    # о чём сказал сам автор, в том не сомневаемся
    g = next((said[p] for p in table["shaky"] if p in said), None)
    return g and {"part": g["axis"], "value": None, "main": g["value"], "evidence": g.get("evidence", "")}


def _needed(script, table):
    """Цитаты решающих сцен: примеры к советам не должны с ними спорить."""
    found = {e["axis"]: e["evidence"] for e in script["praise_minor"] + script["praise_significant"] if (e.get("evidence") or "").strip()}
    return list(dict.fromkeys(found[ax] for ax in table["needed"] if ax in found))[:3]


def _defend(script, other, table, mute):
    """Замечание, которое снял замысел: (находка, почему это на месте). Спорное с другой догадкой и то, что ругаем
    в этом же отзыве (`mute` — темы), не защищаем: «обрывается на пике» и тут же «не слушай, если скажут, что обрывается»."""
    order = table["defend"]
    for entries in (script.get("hidden") or [], script.get("otherwise") or []):
        fit = [(e, why) for e in entries if e["axis"] in order and words(e, table) and _themes(table).get(e["axis"], ("",))[0] not in mute for why in e["excuse"]
               if why in table["because"] and why.split("=")[0] != (other or {}).get("part")]
        if fit:
            return min(fit, key=lambda x: order.index(x[0]["axis"]))
    return None


def _advice(places, table, calm, tiny):
    """Один совет из шести (D-263) и место, у которого он уместен. Задание — первое в списке мест."""
    for a in table["advice"]:
        if a.get("calm") and (not calm or tiny):
            continue
        for p in places:
            if any(e["axis"] in a["when"] and _matches(e["value"], a["when"][e["axis"]]) for e in p["found"]):
                return {"id": a["id"], "words": a["words"], "place": p}
    return None


def _order(strong, weak, trouble):
    """Сильное и слабое по порядку: беда с самим рассказом (`trouble`) — сначала она; слабых мест два — вперемежку; иначе сильное, потом слабое."""
    if trouble or len(weak) > 1:
        first, second = (weak, strong) if trouble or not strong else (strong, weak)
        out = []
        for i in range(max(len(first), len(second))):
            out += first[i:i + 1] + second[i:i + 1]
        return out
    return strong + weak


def _keep(pool, chosen, liked, story):
    """Что просить беречь: удача, которую ещё не хвалили; нет такой — главная."""
    return next((p for p in pool if not any(one_place(_main(p).get("evidence"), q, story) for q in liked)), None) or next(iter(chosen), None)


def _growth(neutral, table, themes, fill):
    """Что можно сделать сильнее: нейтральные ответы критика из таблицы `grow`, важные сверху; мелочи — только с fill."""
    have = {(i["axis"], str(i["value"])): i for i in neutral if (i.get("evidence") or "").strip()}
    rows = [(r, have[r["axis"], r["value"]]) for r in table["grow"] if (r["axis"], r["value"]) in have and (fill or not r.get("fill"))]
    return [{"theme": themes[r["axis"]][0], "level": themes[r["axis"]][1], "serves": False, "found": [
        {**{k: i.get(k) for k in ("facet", "axis", "value", "evidence")}, "severity": 0.1, "level": GROW, "concepts": [r["article"]]}]} for r, i in rows]


def plan(script, guess, form, table, story="", neutral=()):
    """Разбор → {paragraphs, task, advice, other, topics, ahead, left, moot, tiny, needed}.

    paragraphs: [{kind, places}] — intent, strong, weak, edits (или keep, когда править почти нечего), other; left — места, о которых Поли промолчала: их обсуждают в разговоре."""
    themes, tiny = _themes(table), len(story.split()) < SHORT if story else (form or {}).get("scale") == TINY
    bad_parts = set(table["urgent"])
    guess = [g for g in guess if g["axis"] not in bad_parts and g["value"] != "unclear"]
    said = {g["axis"]: g for g in guess}
    serve = {t for part in ("feeling", "support") if part in said for t in table["serve"].get(f"{part}={said[part]['value']}") or []}

    critique = script["critique_significant"] + script["critique_minor"]
    praise, moot = split_disputes([e for e in script["praise_significant"] + script["praise_minor"] if e.get("win") in WIN], guess, table)
    praise = [e for e in praise if words(e, table) and (e.get("evidence") or "").strip()]
    weak = _places([e for e in critique if e["axis"] not in COUNTED and words(e, table)], serve, themes, table)
    heavy = [p for p in weak if any(e["level"] == "significant" and e["axis"] not in table["careful"] for e in p["found"])]
    careful = [p for p in weak if p not in heavy and _main(p)["axis"] in table["careful"]]
    light = [p for p in weak if p not in heavy and p not in careful]
    counted = _places(_counted(critique, story), serve, themes, table)

    n_weak = min(WEAK, len(heavy)) if not tiny else int(len(heavy) == 1)       # у крошечного несколько бед — сразу в абзац правок
    main, rest = heavy[:n_weak], heavy[n_weak:]
    # удача на той же теме, что и главное слабое место, путает: «держит в напряжении» и рядом «не страшно»
    mute = {p["theme"] for p in heavy} | {t for p in heavy for t in table["cancels"].get(_main(p)["axis"]) or []}
    scolded = [_main(p).get("evidence") for p in heavy]                            # одни и те же строки в одном отзыве не хвалим и не ругаем
    wins = _places([e for e in praise if themes.get(e["axis"], ("",))[0] not in mute and not any(one_place(e["evidence"], q, story) for q in scolded)], serve, themes, table)
    n_strong = 1 if tiny else 3 - bool(main)
    serving, others = [p for p in wins if p["serves"]], [p for p in wins if not p["serves"]]
    chosen = (serving + others)[:WINS]
    strong = [{"kind": "strong", "places": chosen}] if chosen else []
    pool = [p for p in others + serving if p not in chosen]
    while pool and len(strong) < n_strong:
        near = {p["level"] for s in strong[1:] for p in s["places"]}               # третий абзац — о другом: история, сцена, язык
        pool.sort(key=lambda p: p["level"] in near)
        strong.append({"kind": "strong", "places": pool[:WINS]})
        pool = pool[WINS:]

    praised = {p["theme"] for b in strong for p in b["places"]}
    liked = [_main(p).get("evidence") for b in strong for p in b["places"]] + [_main(p).get("evidence") for p in main]      # и дважды не ругаем
    calm = lambda ps: [p for p in ps if not any(one_place(_main(p).get("evidence"), q, story) for q in liked)]      # noqa: E731
    fixes = (rest + calm(light) + calm(p for p in careful if p["theme"] not in praised))[:0 if tiny and main else EDITS]
    growth = _growth(neutral, table, themes, fill=bool(main or fixes))
    if not tiny:                                                                   # важных мест для правки — до трёх вместе со слабыми
        firm = [p for p in fixes if p not in careful]
        big = {r["axis"] for r in table["grow"] if not r.get("fill")}
        seen_, more = set(), []
        for p in growth:                                                           # одна тема — один совет
            if p["theme"] not in seen_:
                seen_.add(p["theme"])
                more.append(p)
        rank = lambda p: 0 if p in rest else 1 if grows(p) and _main(p)["axis"] in big else 2 if p in firm else 3 if grows(p) else 4      # noqa: E731
        fixes = sorted(firm + more + [p for p in fixes if p in careful], key=rank)[:max(1, EDITS - len(main))]                       # мелкая ошибка уступает важному совету
    trouble = bool(main) and (_main(main[0])["axis"] in table["urgent"] or len(heavy) >= len(wins))
    body = _order(strong, [{"kind": "weak", "places": [p]} for p in main], trouble)
    first = main if main and _main(main[0])["axis"] in table["urgent"] else []      # недописанное сначала дописать
    task = next(iter(first + [p for p in fixes if p in rest] + main + [p for p in fixes if p not in careful]), None)
    other = _other_guess(guess, moot, script, table)
    if any(p not in careful for p in fixes):
        body.append({"kind": "edits", "places": fixes})
    elif not (tiny and main):                                                      # править почти нечего: беречь лучшее
        body.append({"kind": "keep", "places": (fixes + counted)[:1], "keep": _keep(pool, chosen, liked, story), "defend": _defend(script, other, table, mute)})
    used = {id(p) for b in body for p in [*b["places"], b.get("keep")]}
    left = [p for p in heavy + light + careful + growth + counted + serving + others if id(p) not in used]
    spoken = {p["theme"] for b in body for p in b["places"]}
    unsaid = [p for p in left if p in rest]
    fresh = [p for p in left if p not in unsaid and p["theme"] not in spoken]
    joys = [p for p in fresh if "win" in _main(p)]
    dull = [p for p in fresh if p in counted]                                      # о повторах слов болтать скучнее всего
    lacks = [p for p in fresh if p not in joys and p not in dull]
    topics = (unsaid + lacks[:1] + joys + lacks[1:] + dull)[:max(TOPICS, len(unsaid))]
    return {"paragraphs": [{"kind": "intent", "guess": ([said[p] for p in SAY if p in said] + [said[p] for p in SPARE if p in said])[:3],
                            "places": []}, *body, {"kind": "other", "places": []}],
            "task": task, "advice": _advice([task] * bool(task) + [p for b in body[::-1] if b["kind"] != "strong" for p in b["places"] if p is not task], table, not heavy, tiny),
            "other": other, "topics": [table["themes"][p["theme"]]["topic"] for p in topics if p["theme"]],
            "ahead": [article(_main(p)) for p in topics if p["theme"]],                # статьи о темах для разговора
            "left": left, "moot": moot, "tiny": tiny, "needed": _needed(script, table)}
