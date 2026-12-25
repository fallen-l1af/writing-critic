# -*- coding: utf-8 -*-
"""Выписки для судьи (D-264): что сказано о каждом герое, сроки и числа, где сменилось время глаголов и о чём только сообщено.

Код выписывает, а судит модель: пока нужные места не лежали рядом, противоречия она не замечала ни разу. Только правила, без словаря."""

import re

SENT = re.compile(r"(?<=[.!?…])\s+(?=[—«А-ЯЁA-Z])")
WORD = re.compile(r"[А-Яа-яЁё-]+")
PRESENT = re.compile(r"(?:ает|яет|еет|ует|юет|ёт|ит|ают|яют|еют|уют|юют|ат|ят|ается|яется|ится|утся|ются|атся|ятся|жет|чет|шет|нет|дет|вет|рет)$")
NOT_VERBS = set("""нет ответ совет привет кабинет билет портрет предмет свет цвет лет обед вслед вид брат солдат халат аппарат виноват
богат рад назад сад ряд взгляд отряд пять опять десят пятьдесят шестьдесят семьдесят салат бархат аромат сенат секрет сюжет момент
вслух аппетит кредит визит магнит гранит бандит поэт букет пакет пистолет балет этикет паркет буфет клозет скелет авторитет
университет комитет факультет запрет предпочтет элемент""".split())
PAST = re.compile(r"(?:[аяеиоуыё]л|[аяеиоуыё]л[аои]|[аяеиоуыё]л(?:ся|ась|ось|ись)|шёл|шел|шл[аои]|нёс|мог|лёг|лег|сел|стих|умер|вез|вёз)$")
KIN = ("мам мать матер отец отца отцу отцом пап муж жен сын сынов доч брат сестр бабушк дедушк дядя дяди тётк тетк тёщ невест "
       "жених вдов").split()
SAME_KIN = {"мам": "мать", "матер": "мать", "отца": "отец", "отцу": "отец", "отцом": "отец", "пап": "отец"}
TIME = re.compile(r"\b(?:январ|феврал|март|апрел|мая|мае|май\b|июн|июл|август|сентябр|октябр|ноябр|декабр|понедельник|вторник|сред[ауы]\b"
                  r"|четверг|пятниц|суббот|воскресень|зим|весн|лет(?:о|ом|а|у)?\b|осен|год|недел|месяц|сутк|день|дня|дней|утр|вечер|ноч"
                  r"|полдень|полноч|вчера|сегодня|завтра|час)", re.I)
NUMBER = re.compile(r"\b(?:\d+|од(?:ин|на|ну|ной|ного)|дв[ае]|двух|тр[иё]|трёх|трое|двое|четыре|пять|шесть|семь|восемь|девять|десять"
                    r"|\w+надцать|двадцать|тридцать|сорок|\w+десят|сто|единственн\w+)\b", re.I)
# разговор или решение, о которых сказано одним словом
TOLD = re.compile(r"\b(?:поговорил|переговорил|побеседова|договорил|передума|решил|согласил|уговорил|убедил|рассказал|объяснил|призна[лв]"
                  r"|помирил|поссорил|расстал|отказал|пообеща|простил)\w*", re.I)
LONG, MOST, JUMPS_MOST, TOLD_MOST = 130, 2600, 6, 5


def paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def narration(paragraph):
    """Слова рассказчика: без реплик и цитат."""
    p = re.sub(r"\"[^\"]*\"", " ", re.sub(r"«[^»]*»", " ", paragraph))
    if re.match(r"\s*[—–-]", p):
        return " ".join(re.split(r"[,.!?…]\s*[—–]\s*", p)[1::2])
    return re.sub(r":\s*[—–].*", "", p)


def _tenses(paragraph):
    words = [w.lower() for w in WORD.findall(narration(paragraph))]
    return ([w for w in words if len(w) > 2 and PAST.search(w)],
            [w for w in words if len(w) > 3 and w not in NOT_VERBS and PRESENT.search(w)])


def tense_jumps(text):
    """(главное время рассказчика, места, где он его сменил). У классиков смена почти всегда законна, поэтому это не ошибка."""
    ps = paragraphs(text)
    seen = [_tenses(p) for p in ps]
    past, present = (sum(len(t[k]) for t in seen) for k in (0, 1))
    main, out = 0 if past >= present else 1, []
    if past + present >= 10 and max(past, present) >= 0.55 * (past + present):
        for p, t in zip(ps, seen):
            other, own = t[1 - main], t[main]
            if len(other) < 2:
                continue
            if len(other) > 2 * len(own):
                out.append(p[:LONG])
                continue
            for s in SENT.split(p):
                st = _tenses(s)
                if len(st[1 - main]) >= 2 and not st[main]:
                    out.append(s[:LONG])
                    break
    return ("прошедшее", "настоящее")[main], out


def told(text):
    """Разговоры и решения, о которых рассказчик только сообщил: рядом нет ни одной реплики."""
    ps, out = paragraphs(text), []
    speech = [bool(re.match(r"\s*[—–-]", p) or re.search(r"«[^»]{2,}[?!.,…]»|: *[«—–]", p)) for p in ps]
    for i, p in enumerate(ps):
        if speech[i] or (i + 1 < len(ps) and speech[i + 1]):
            continue
        out += [s[:LONG] for s in SENT.split(p) if TOLD.search(s)]
    return out


def _stem(word):
    return word[:min(4, max(3, len(word) - 3))].lower()


def people_and_dates(text, most=MOST):
    """Строки «кто или что: первое сведение / следующее»."""
    sents = [s.strip() for p in paragraphs(text) for s in SENT.split(p) if s.strip()]
    who = {}
    for i, s in enumerate(sents):
        words, names = WORD.findall(s), set()
        for k, w in enumerate(words):
            if k and w[0].isupper() and len(w) > 2 and not re.search(r"[.!?…—«]\s*" + re.escape(w), s):
                names.add(_stem(w))
        for w in words:
            for root in KIN:
                if w.lower().startswith(root) and len(w) <= len(root) + 4:
                    names.add(SAME_KIN.get(root, root))
        for n in names:
            who.setdefault(n, []).append(i)
    dates = [i for i, s in enumerate(sents) if TIME.search(s) or NUMBER.search(s)]
    join = lambda ids: " / ".join(sents[i][:LONG] for i in ids)      # noqa: E731
    lines = ["Сроки, даты и числа: " + join(dates[:14])] if len(dates) > 1 else []
    for n, ids in sorted(who.items(), key=lambda x: (len(x[1]), x[1], x[0])):
        twin = any(set(ids) <= set(other) and (len(other) > len(ids) or m < n) for m, other in who.items() if m != n)
        if 2 <= len(ids) <= 12 and not twin:
            lines.append(f"{n}…: " + join(ids))
    out, size = [], 0
    for line in lines:
        if size + len(line) <= most:
            out.append(line)
            size += len(line)
    return out


def notes(text, most=MOST):
    """Блок ВЫПИСКИ целиком; most — сколько знаков отдать героям и срокам."""
    flat = lambda xs: " / ".join(x.replace("\n", " ") for x in xs)      # noqa: E731
    main, jumps = tense_jumps(text)
    lines = people_and_dates(text, most)
    lines.append(f"Время рассказчика почти везде {main}. Другое время здесь: {flat(jumps[:JUMPS_MOST])}" if jumps
                 else f"Время рассказчика: {main}, смены не видно.")
    just = told(text)
    lines.append(f"Только сообщено, без сцены: {flat(just[:TOLD_MOST])}" if just
                 else "Только сообщено, без сцены: важных решений и разговоров не видно.")
    return "ВЫПИСКИ, собраны программой из текста по порядку:\n" + "\n".join("  " + x for x in lines)
