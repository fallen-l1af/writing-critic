# -*- coding: utf-8 -*-
"""Локальный анализатор: измеримое считаем кодом (VISION I2).

Без LLM: метрики, прокси-кривая напряжения, повторы, слова-паразиты, штампы,
эвристики POV/времени, признаки формы.
"""

import re
from collections import Counter

from . import normalize as N

try:
    import pymorphy3 as _morph
    _MORPH = _morph.MorphAnalyzer()
except Exception:
    _MORPH = None

EMO = set("""радость страх гнев грусть боль слёзы ужас тревога счастье отчаяние
надежда любовь ненависть стыд вина восторг горе испуг волнение ярость нежность
обида тоска печаль умиление растерянность ярость злость спокойствие""".split())


def _lemma(w):
    if _MORPH:
        return _MORPH.parse(w)[0].normal_form
    return w.lower()


def _quartile(idx, n):
    if n <= 0:
        return None
    return int(idx / n * 4) + 1 if idx < n else 4


def _tension_curve(paras):
    """Прокси-напряжение по абзацам и пик (детерминированно)."""
    scores = []
    for p in paras:
        sents = [s for s in re.split(r"[.!?…]+", p) if s.strip()]
        lens = [len(N.words(s)) for s in sents] or [0]
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        excl = (p.count("!") + p.count("?")) / max(1, len(p)) * 100
        emo = sum(1 for w in N.words(p) if w.lower() in EMO) / max(1, len(lens))
        q_dash = 1 if ("—" in p or "«" in p) else 0
        scores.append(0.5 * (var ** 0.5) + 1.5 * excl + 2.0 * emo + 1.5 * q_dash)
    if not scores:
        return [], None
    mx = max(scores)
    if mx > 0:
        norm = [round(s / mx, 3) for s in scores]
    else:
        norm = scores
    peak = max(range(len(scores)), key=lambda i: scores[i])
    return norm, {"index": peak, "quartile": _quartile(peak, len(scores))}


FIRST = set("я мне меня мной мною мы нас нам нами мой моя моё мое мои моего моей моих моему моим моими мою "
            "наш наша наше наши".split())
THIRD = set("он она они его её ее их ему ей им ею ими него неё нее них нему ней ним нею ними нём нем".split())


def _narration(text):
    """Текст без реплик и цитат: «я» героя в диалоге не делает рассказчика героем."""
    text = re.sub(r'«[^«»]*»|“[^“”]*”|„[^„“”]*[“”]|"[^"\n]*"', " ", text)
    return "\n".join(ln for ln in text.split("\n") if not re.match(r"[—–-]", ln))


def _pov(text):
    """Лицо повествования. Рассказчик-герой говорит и о других, поэтому «я» хватает 40% местоимений (D-227)."""
    low = [w.lower() for w in N.words(_narration(text))]
    first, third = sum(w in FIRST for w in low), sum(w in THIRD for w in low)
    if not first + third:
        return "unclear"
    return "first" if first >= 0.4 * (first + third) else "third"


NOMINAL = re.compile(r"\b\w{3,}(?:ени|ани|аци)(?:е|я|ю|ем|и|й|ям|ями|ях|ей)\b")


def _wordy(text, lang):
    """Слова-фильтры, наречия в ремарках и отглагольные существительные (PRS-003/005/006): {что: [(слово, раз)]}.
    Много это или нет, решает вердикт по порогам из rubric.txt."""
    low = text.lower()
    starts = lambda words: "|".join(map(re.escape, words)) or r"(?!)"      # noqa: E731
    say = starts(lang.speech)
    adverbs = [a or b for a, b in re.findall(
              rf"\b(?:{say})\w*\s+(?:(?:он|она|они|я|мы|ты|вы)\s+)?(\w{{3,}}[ое])\b|\b(\w{{3,}}о)\s+(?:{say})\w*", low)]
    found = {"filters": re.findall(rf"\b(?:{starts(lang.filters)})\w*", _narration(low)),
             "adverbs": [w for w in adverbs if w not in lang.not_adverbs],
             "nominals": [m.group() for m in NOMINAL.finditer(low)]}
    return {k: Counter(v).most_common() for k, v in found.items()}


def analyze(text, lang):
    text = N.normalize(text)
    paras = N.paragraphs(text)
    sents = lang.split_sentences(text)
    toks = N.words(text)
    low = [w.lower() for w in toks]

    # --- базовые метрики
    word_count = len(re.findall(r"[A-Za-zА-Яа-яЁё0-9\-]+", text))
    sent_lens = [len(N.words(s)) for s in sents] or [0]
    mean = sum(sent_lens) / len(sent_lens)
    var = sum((x - mean) ** 2 for x in sent_lens) / len(sent_lens)

    # --- диалог
    dialogic = [p for p in paras if ("«" in p or p.strip().startswith("—") or p.strip().startswith("–"))]
    dialogue_ratio = round(len(dialogic) / len(paras), 3) if paras else 0.0

    # --- повторы (леммы, без стоп-слов, длина ≥ 4)
    lemmas = [_lemma(w) for w in low if len(w) >= 4 and w not in lang.stopwords]
    rep = Counter(l for l in lemmas if l not in lang.stopwords)
    repeats = [(w, c) for w, c in rep.most_common(12) if c >= 3]

    # --- слова-паразиты и штампы
    crutch = [(c, text.lower().count(c)) for c in lang.crutch if text.lower().count(c) > 0]
    cliche = [(c, text.lower().count(c)) for c in lang.cliches if text.lower().count(c) > 0]

    # --- POV и время (грубые эвристики)
    pov = _pov(text)
    past = sum(1 for w in low if len(w) > 3 and re.search(r"(л|ла|ло|ли)$", w))
    pres = sum(1 for w in low if len(w) > 3 and re.search(r"(ет|ит|ут|ат|ешь|ишь|юсь|ется)$", w))
    tense = "past" if past >= pres else ("present" if pres > past else "unclear")

    # --- сцены (маркеры-разделители)
    scenes = 1 + len(re.findall(r"(?m)^\s*(\*\s*\*\s*\*|#{1,3}\s|—{3,})\s*$", text))

    curve, peak = _tension_curve(paras)

    return {
        "word_count": word_count,
        "char_count": len(text),
        "paragraphs": len(paras),
        "sentences": len(sents),
        "scene_markers": scenes,
        "dialogue_ratio": dialogue_ratio,
        "sentence_mean": round(mean, 2),
        "sentence_std": round(var ** 0.5, 2),
        "repeats": repeats,
        "crutch": crutch,
        "cliche": cliche,
        "wordy": _wordy(text, lang),
        "pov": pov,
        "tense": tense,
        "tension_curve": curve,
        "tension_peak": peak,
    }


def form_clues(a):
    return {
        "words": a["word_count"],
        "scenes": a["scene_markers"],
        "dialogue_ratio": a["dialogue_ratio"],
    }
