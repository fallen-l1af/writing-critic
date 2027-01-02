# -*- coding: utf-8 -*-
"""Род автора в словах Поли: «ты зашла» — мужчине «ты зашёл», женщине «ты зашла», пол не указан — «ты зашёл(а)» (D-284)."""

import re

# прошедшее время без «-л» в мужском роде; приставка может быть любой
_ODD = {"мог": "могла", "лёг": "легла", "нёс": "несла", "вёз": "везла", "спас": "спасла", "вык": "выкла", "лез": "лезла", "жёг": "жгла", "берёг": "берегла",
        "влёк": "влекла", "ошиб": "ошибла", "чез": "чезла", "стиг": "стигла", "умер": "умерла", "запер": "заперла", "рос": "росла", "тёр": "тёрла"}
_PRE = r"(?:вы|воз|вос|в|до|за|из|ис|на|об|от|пере|по|под|при|про|раз|рас|с|у|уво|при)?"
_NOUNS = ("финал|идеал|сигнал|материал|журнал|скандал|запал|накал|генерал|адмирал|капрал|нахал|профессионал|интеллектуал|оригинал|провинциал|театрал|зал|бал|квартал|подвал|"
          "вокзал|кинжал|бокал|карнавал|ритуал|потенциал|сериал|канал|капитал|провал|пол|стол|стул|угол|узел|орёл|осёл|козёл|котёл|ангел|дьявол|символ|идол|смысл")
_MORE = ("|зол|сила|силы|скала|школа|игла|стрела|пчела|смола|пила|скула|акула|кукла|зола|жила|метла|похвала|хвала|юла|мгла|шкала|зла|тепла|светла|дела|тела|стекла|числа|масла|"
         "кресла|весла|ремесла|угла|узла|посла|осла|орла|козла|котла|стола|пола|" + "|".join(f"{w}а" for w in _NOUNS.split("|")))
_HIS = rf"(?:[а-яё]+[аеёиоуыя]л|{_PRE}(?:{'|'.join(_ODD)}))(?:ся)?"
_HERS = r"[а-яё]+ла(?:сь)?"
_VERB = rf"(?!(?:{_NOUNS}{_MORE})\b)(?:{_HERS}|{_HIS})(?![а-яё(])"
_YOU = re.compile(rf"(?i)\b(ты (?:[а-яё]+ ){{0,2}}?)({_VERB})")
_NEXT = re.compile(rf"(?i)(,? (?:а|и|но|или) (?:(?:не|вдруг|потом|уже|сразу|даже|просто) )?)({_VERB})")      # «ты зашла в магазин, а очнулась…»
_OTHER = re.compile(rf"(?i)\b(?:как|что|чтобы|где|куда|откуда|когда|котор[а-яё]+|пока|если|он|она|оно|они|кто|я|мы|{_VERB})\b")      # дальше речь уже не об авторе
_SAID = re.compile(r"(?i)\b(что )((?:уточни|сказа|объясни|поправи|подсказа|написа|напомни)ла?)(?=[,.!?]| —|$)")      # «круто, что уточнил!»
_SHORT = {"готов": "готова", "прав": "права", "рад": "рада", "уверен": "уверена", "сам": "сама", "должен": "должна", "согласен": "согласна"}
_BE = re.compile(r"(?i)\b(ты (?:(?:не|уже|точно|совершенно|абсолютно) )?|решай )(готова?|рада?|уверена?|сама?|должен|должна|согласен|согласна|права?(?=[,.!?]| —|$))(?![а-яё(])")
_READY = re.compile(r"(?i)((?:^|[.!?…]\s+))(готова?)(?=\s+(?:к|ко|услышать|узнать|послушать|посмотреть)\b[^.!?]*\?|\s*\?)")      # «Готов к безумной идее?»
_PROMISED = re.compile(r"(?i)\b((?:всё|то|того|тем), что (?:обещ|задум|намеч)ал)(а?)(?= (?:в начале|вначале|сначала)\b)")      # о рассказе так не скажешь: он «обещал»


def _his(verb):
    """«зашла» → «зашёл»."""
    back = verb.endswith("сь")
    s = verb[:-2] if back else verb
    if s.endswith("шла"):
        s = s[:-3] + ("шел" if s.startswith("вы") else "шёл")
    elif s.endswith("чла"):
        s = s[:-3] + "чёл"
    elif re.fullmatch(rf"{_PRE}(?:произ)?вела|[а-яё]*(?:брела|плела|цвела)", s) and not s.startswith("вы"):
        s = s[:-3] + "ёл"
    elif s[-3] in "аеёиоуыя":
        s = s[:-1]
    else:
        s = next((s[:len(s) - len(f)] + m for m, f in _ODD.items() if s.endswith(f)), s[:-2])
        s = s.replace("ё", "е") if s.startswith("вы") and s != "вык" else s
    return s + "ся" * back


def _hers(verb):
    """«зашёл» → «зашла»."""
    back = verb.endswith("ся")
    s = verb[:-2] if back else verb
    if re.search(r"[шч][её]л$", s):
        s = s[:-2] + "ла"
    elif s.endswith("л"):
        s = (s[:-2] + "ел" if s.endswith("ёл") else s) + "а"
    else:
        s = next(s[:len(s) - len(m)] + f for m, f in _ODD.items() if s.endswith(m))
    return s + "сь" * back


def _form(verb, gender):
    low = verb.lower()
    his = _his(low) if re.search(r"ла(?:сь)?$", low) else low
    if gender == "m":
        return his
    if gender == "f":
        return _hers(his) if his == low else low
    return his + ("(-ась)" if his.endswith("лся") else "(-лась)" if his.endswith("ся") else "(а)" if his.endswith("л") else "(ла)")


def _short(word, gender):
    his = next(m for m, f in _SHORT.items() if word.lower() in (m, f))
    out = {"m": his, "f": _SHORT[his]}.get(gender, his + ("(на)" if his in ("должен", "согласен") else "(а)"))
    return word[0] + out[1:]


def _fix(text, gender):
    if gender in ("m", "f"):                     # «пошёл(а)» пишет и сама модель
        text = re.sub(r"(?<=[а-яё])\((?:а|ла|на|-ась|-лась)\)", "", text)
    out, at = [], 0
    while m := _YOU.search(text, at):
        out += [text[at:m.start(2)], _form(m.group(2), gender)]
        at = m.end()
        stop = re.search(r"[.!?…\n]|$", text[at:]).start() + at
        while (n := _NEXT.search(text, at, stop)) and not _OTHER.search(text[at:n.start()]):
            out += [text[at:n.start(2)], _form(n.group(2), gender)]
            at = n.end()
    s = "".join(out) + text[at:]
    s = _SAID.sub(lambda m: m.group(1) + _form(m.group(2), gender), s)
    s = _READY.sub(lambda m: m.group(1) + _short(m.group(2), gender), _BE.sub(lambda m: m.group(1) + _short(m.group(2), gender), s))
    return s if gender in ("m", "f") else _PROMISED.sub(lambda m: m.group(1) + "(а)" * bool(m.group(2)), s)


def agree(text, gender):
    """Обращение в роде автора: просьбу о роде модель нарушает. Слова рассказа в «ёлочках» и придуманные реплики в „лапках“ не трогаем."""
    return "".join(s if s[:1] in ("«", "„") else _fix(s, gender) for s in re.split(r"(«[^«»]*»|„[^„“]*“)", text or ""))
