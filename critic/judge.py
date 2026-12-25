# -*- coding: utf-8 -*-
"""Судья: ярлыки из меню (concepts/labels.txt) + улики (VISION I3/I6)."""

import json
import re
import unicodedata
from difflib import SequenceMatcher

from . import structures as st_mod
from .provider import ProviderError

SYSTEM = (
    "Ты — строгий литературный аналитик. Оцени рассказ по осям из меню и верни ТОЛЬКО JSON, "
    "в одну строку, без отступов и пояснений: {\"labels\":[{\"facet\":\"раздел\",\"axis\":\"ось\","
    "\"value\":\"значение\",\"confidence\":\"high\",\"evidence\":\"дословная цитата\"}]}.\n"
    "ЯРЛЫКИ. Каждой оси меню — ровно один. value бери СТРОГО из меню оси; если не определить — "
    "\"unclear\" (так можно ответить на любую ось). confidence: high — видно прямо по тексту, low — "
    "сомневаешься. Колеблешься между двумя значениями — возьми то, для которого цитата явнее, "
    "поставь low и иди дальше.\n"
    "ЦИТАТЫ. В скобках у оси сказано, нужна ли цитата. Где нужна, ярлык с пустым evidence или с "
    "цитатой, которой в рассказе нет, отбрасывается. Копируй дословно, несколько слов подряд; хватит "
    "одного подходящего места, лучшее не ищи. Осям о рассказе целиком (тон, точка зрения, дистанция, "
    "надёжность рассказчика, ставки, исход сцен, идея, обещания жанра) цитата тоже нужна: приведи одну "
    "фразу, где это свойство заметно. Если вывод — «этого в рассказе нет», "
    "процитируй место, где это видно, а если такого нет — оставь evidence пустым, не выдумывай. "
    "Для unclear и n/a цитата не нужна."
)

STRUCT_HINT = (
    "ОСИ fit_* — это УРОВЕНЬ, насколько рассказ подходит каждому каркасу "
    "(strong/partial/weak/none/unclear); оцени их все.\n"
    "ОСИ-КРИТЕРИИ помечены [группа] — каркас или жанровая группа. Каркас: если его fit у тебя "
    "strong или partial — выбери значение, иначе сразу n/a. Жанровая группа: если такой жанр ты "
    "назвал в оси genre — выбери значение, иначе сразу n/a. Критериев, которых нет в меню, не добавляй."
)

# Круги в раздумьях начинались, когда все ярлыки уже выбраны: модель собирала из них черновик ответа и переписывала
# его снова и снова. Поэтому черновик просим вести сразу, а конец меню называем прямо (D-237).
FINISH_HINT = (
    "КАК РАБОТАТЬ: в меню {n} осей. Иди подряд, сверху вниз. По каждой сначала рассуди, что в рассказе "
    "на неё указывает и чем выбранное значение вернее соседнего, а потом сразу запиши решение: имя оси как "
    "в меню, значение, high или low, цитата, если нужна. Передумал — исправь только эту ось. Так к концу "
    "меню готов черновик ответа: второй раз список не составляй, не сокращай и не перепроверяй. "
    "Последняя ось — {last}: записал её — раздумья окончены, сразу пиши JSON в том же порядке."
)

MULTI_HINT = (
    "ОСИ «можно несколько» (жанр, форма повествования, типы юмора, регистр): верни НЕСКОЛЬКО "
    "значений через запятую (например, \"literary, magical-realism, coming-of-age\"); "
    "значение \"mixed\" не используй — просто перечисли, что есть."
)


def _canon_multi(values, value):
    """Значение multi-оси → каноническая строка «a, b» (порядок неважен) или None."""
    parts = value if isinstance(value, (list, tuple)) else re.split(r"\s*,\s*", str(value or ""))
    seen, out = set(), []
    for x in parts:
        x = str(x).strip().strip('"').lower()
        if x and x in values and x not in seen:
            seen.add(x)
            out.append(x)
    return ", ".join(sorted(out)) if out else None


EVIDENCE = {"required": "нужна цитата", "helpful": "цитата желательна", "none": "без цитаты"}


def _ax_line(ax, tag=None):
    ev = EVIDENCE[ax.get("evidence", "none")]
    t = f" [{tag}]" if tag else ""
    m = " (можно несколько через запятую)" if ax.get("multi") else ""
    return (f"  {ax['id']}{t} ({ev}): {' | '.join(ax['values'])}{m}"
            f"  // {ax.get('question','')}")


def menu_text(labels, facets, active_groups=None):
    out = []
    for f in facets:
        fd = labels["facets"].get(f)
        if not fd:
            continue
        out.append(f"[{f}]")
        for ax in fd.get("axes", []):
            out.append(_ax_line(ax))
        fit = fd.get("fit") or []
        if fit:
            out.append("  (подбор каркаса — уровень strong/partial/weak/none/unclear)")
            for ax in fit:
                if active_groups and ax.get("structure") not in active_groups:
                    continue
                out.append(_ax_line(ax))
        crit = fd.get("criteria") or {}
        act = [g for g in crit if not active_groups or g in active_groups]
        if act:
            out.append("  (оси-критерии: группа не подходит рассказу — n/a)")
            for g in act:
                for ax in st_mod._crit_axes(crit[g]):
                    out.append(_ax_line(ax, tag=g))
    return "\n".join(out)


def _repair_json(s):
    """Починить частый дефект ответа судьи: неэкранированные кавычки внутри строк
    (например, "evidence": "опустился", "приходил", "вылетали")."""
    out, in_str, esc, n = [], False, False, len(s)
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                out.append(ch); esc = False
            elif ch == "\\":
                out.append(ch); esc = True
            elif ch == '"':
                j = i + 1
                while j < n and s[j] in " \t\r\n":
                    j += 1
                nxt = s[j] if j < n else ""
                legit = nxt in "}:]" or nxt == ""   # перед ":" — это ключ
                if nxt == ",":                       # это может быть «конец значения» или «внутри строки»
                    k = j + 1
                    while k < n and s[k] in " \t\r\n":
                        k += 1
                    if k < n and s[k] == '"':        # дальше идёт токен: ключ или следующее значение
                        e = k + 1
                        while e < n and s[e] != '"':
                            e += 2 if s[e] == "\\" else 1
                        m = e + 1
                        while m < n and s[m] in " \t\r\n":
                            m += 1
                        legit = (m < n and s[m] == ":")   # ключ → значит кавычка была закрывающей
                if legit:
                    out.append(ch); in_str = False
                else:
                    out.append('\\"')              # кавычка ВНУТРИ строки — экранируем
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_str = True
            out.append(ch)
    return "".join(out)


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
        raw = m.group(0)
        try:
            data = json.loads(raw)
        except Exception:
            data = json.loads(_repair_json(raw))     # чиним «кавычки внутри строк»
    # модель иногда возвращает МАССИВ ярлыков вместо объекта
    if isinstance(data, list):
        data = {"labels": data}
    return data


def ask_json(provider, model, messages, temperature=0.0):
    """Ответ модели как словарь. Если он не читается, спрашиваем ещё раз чуть теплее: с той же температурой он повторится."""
    for heat in (temperature, round(temperature + 0.1, 2)):
        raw = provider.chat(model, messages, temperature=heat, json_mode=True)
        try:
            data = parse_json(raw)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    raise ProviderError("Ответ модели не удалось прочитать. [Попробуй|Попробуйте] ещё раз.")


def _in_menu(labels, facet, axis, value):
    ax = st_mod.axis_index(labels).get((facet, axis))
    if not ax:
        return False
    if ax.get("multi"):
        return bool(value) and all(p in ax["values"] for p in str(value).split(", "))
    return value in ax["values"]


_QUOTE_SEP = re.compile(r'[»"”]\s*[,;/]?\s*[«"“„]|\s/\s|\n')     # несколько цитат в одной улике
_SKIP = re.compile(r"\[?\(?(?:…|\.{2,})\)?\]?")                   # пропуск внутри цитаты


def _plain(s):
    """Только слова: регистр, ё/е, пунктуация и вид кавычек для сверки цитаты не важны."""
    s = unicodedata.normalize("NFC", s).lower().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", re.sub("[\u0301\u00ad]", "", s)))


def quote_in_text(ev, plain_text):
    """Есть ли улика в рассказе целиком (`plain_text` — рассказ после `_plain`).

    Допустимы несколько цитат подряд и пропуски «…»: тогда в тексте обязан найтись каждый
    кусок, а куски одной цитаты — по порядку и не короче двух слов. У цитаты от четырёх слов
    последнее может быть обрезано («…в белой кофт»)."""
    hay = f" {plain_text} "

    def find(p, pos=0):
        return hay.find(f" {p}" + ("" if p.count(" ") >= 3 else " "), pos)

    whole = _plain(ev)
    if not whole:
        return False
    if find(whole) >= 0:
        return True
    for quote in filter(_plain, _QUOTE_SEP.split(ev)):
        parts = [p for p in map(_plain, _SKIP.split(quote)) if p]
        pos = 0
        for p in parts:
            pos = find(p, pos)
            if pos < 0 or (len(parts) > 1 and " " not in p):
                return False
            pos += len(p)
    return True


_WORD = re.compile(r"[^\W_]+(?:[\u0301\u00ad][^\W_]+)*")
MEND = 0.85                                                       # насколько цитата с ошибкой похожа на место в рассказе


def _nearest(part, text):
    """Место рассказа, которое модель переписала с ошибкой в букве или слове, или ""."""
    want, spans = _plain(part).split(), list(_WORD.finditer(text))
    have, n = [_plain(m.group()) for m in spans], len(want)
    if n < 4:
        return ""
    run = SequenceMatcher(None, have, want, autojunk=False).find_longest_match(0, len(have), 0, n)
    best, found = MEND, ""
    for a in range(run.a - run.b - 1, run.a - run.b + 2):
        for b in range(a + n - 1, a + n + 2):
            if run.size and 0 <= a < b <= len(have):
                like = SequenceMatcher(None, " ".join(have[a:b]), " ".join(want), autojunk=False).ratio()
                if like > best:
                    best, found = like, text[spans[a].start():spans[b - 1].end()]
    return found


def real_quote(ev, text, plain_text):
    """Улика так, как она стоит в рассказе (D-240). Модель, копируя, ошибается в букве или добавляет к цитате чужой
    кусок: берём самый длинный настоящий. Если похожего места нет, улика остаётся как есть — её отбросит проверка."""
    if not _plain(ev) or quote_in_text(ev, plain_text):
        return ev
    text = unicodedata.normalize("NFC", text)
    cuts = [(0, 0), *sorted(m.span() for sep in (_QUOTE_SEP, _SKIP) for m in sep.finditer(ev)), (len(ev), len(ev))]
    piece = lambda i, j: ev[cuts[i][1]:cuts[j][0]].strip(" ,;:()[]{}«»“”„\"")      # noqa: E731
    n = len(cuts)
    runs = [piece(i, j) for i in range(n) for j in range(i + 1, n)]
    for p in sorted(runs, key=lambda p: -len(_plain(p).split())):
        if _plain(p).count(" ") >= 2 and f" {_plain(p)} " in f" {plain_text} ":
            return p
    near = [_nearest(piece(i, i + 1), text) for i in range(n - 1)]
    return max(near, key=len) or ev


def _check_evidence(ax, facet, value, ev, plain_text):
    """(оставить ли ярлык, улика) — I6: вывод без настоящей цитаты недействителен (D-210)."""
    real = quote_in_text(ev, plain_text)
    if value in ("unclear", "n/a") or ax.get("structure") or (facet, ax["id"]) == ("genre-contract", "genre"):
        return True, ev if real else ""      # не замечание, а «нет ответа» или выбор каркаса/жанра
    if _plain(ev):
        return real, ev
    return ax.get("evidence") != "required" or value in ax.get("absence", []), ""


def few_shot_text(examples):
    if not examples:
        return ""
    lines = ["ПРИМЕРЫ-ИЛЛЮСТРАЦИИ понятий из других рассказов (ориентир, не копируй; после стрелки — верный ярлык):"]
    for e in examples:
        kind = "КОНТРПРИМЕР" if e.get("kind") == "counterexample" else "пример"
        lab = e.get("label")
        labtxt = f" → {lab['facet']}.{lab['axis']} = {lab['value']}" if lab else ""
        why = f"  // {e['why']}" if e.get("why") else ""
        lines.append(f'- ({kind}) "{e.get("quote", "")}"{labtxt}{why}')
    return "\n".join(lines)


def judge_once(provider, model, labels, facets, text, temperature=0.0, norm_text=None,
               few_shot="", active_groups=None, hint=""):
    menu = menu_text(labels, facets, active_groups)
    sh = f"\n\n{STRUCT_HINT}" if active_groups else ""
    ctx = f"\n\n{hint}" if hint else ""
    fs = f"\n\n{few_shot}" if few_shot else ""
    axes = re.findall(r"^  ([\w-]+)", menu, re.M)
    end = FINISH_HINT.format(n=len(axes), last=axes[-1]) if axes else ""
    user = (f"МЕНЮ ОСЕЙ:\n{menu}{sh}{ctx}{fs}\n\n{MULTI_HINT}\n\nТЕКСТ:\n\"\"\"\n{text}\n\"\"\"\n\n{end}")
    data = ask_json(provider, model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], temperature)
    items = []
    plain_text = _plain(norm_text or text)
    idx = st_mod.axis_index(labels)
    for it in data.get("labels", []):
        f, a = it.get("facet"), re.sub(r"\s*\[.*", "", str(it.get("axis") or ""))     # «midpoint_turn [three-act]»
        ax = idx.get((f, a))
        v = it.get("value")
        ev = real_quote((it.get("evidence") or "").strip(), norm_text or text, plain_text)
        conf = it.get("confidence", "low")
        if ax and ax.get("multi"):
            v = _canon_multi(ax["values"], v)
            if v is None:
                v, conf = "unclear", "low"
        if not _in_menu(labels, f, a, v):
            v, conf = "unclear", "low"
        if ax:
            keep, ev = _check_evidence(ax, f, v, ev, plain_text)
            if not keep:
                continue
        unproven = bool(ax) and not ev and ax.get("evidence") == "required" and v in ax.get("absence", [])
        if unproven:                             # «этого в рассказе нет» без цитаты (D-213)
            conf = "low"
        if '", "' in ev:                         # «опустился", "приходил» → «опустился, приходил»
            ev = ev.replace('", "', ", ").strip('"')
        items.append({"facet": f, "axis": a, "value": v,
                      "confidence": conf, "evidence": ev, "unproven": unproven})
    return items
