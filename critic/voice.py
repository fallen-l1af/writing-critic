# -*- coding: utf-8 -*-
"""Голос персонажа: озвучивает скрипт вердикта (VISION I4, docs/PERSONA.md)."""

import re

from . import chunks as chunks_mod
from . import quotes as quotes_mod
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERSONA_FILE = ROOT / "persona.txt"              # редактируемый файл персонажа
PERSONA_FALLBACK = ROOT / "docs" / "PERSONA.md"

SYSTEM = (
    "Ты — критик-персонаж: девочка-подросток 16–17 лет, наивная, эмоциональная и дерзкая. "
    "Говоришь по-русски, живо и коротко, как в переписке с подругой. "
    "Ты озвучиваешь готовые выводы (не выдумываешь факты, не изобретаешь чисел и процентов). "
    "\n\nРИТМ И ЖИВОСТЬ (важно):\n"
    "• Одна-две мысли на предложение, не больше. Коротко, разговорно. "
    "НИКАКИХ перечислений через запятую из трёх и более находок и никаких списков.\n"
    "• Каждая ТЕМА из брифа — отдельный блок, 2–5 предложений; тема с литературной цитатой — "
    "4–7 (сама цитата не в счёт). Мысль не бросай на полуслове: "
    "разворачивай её в 2–3 предложения (что не так и почему это важно).\n"
    "• Живые реакции (восклицание, наивный вопрос, «ой», «ну нет», «стоп, а вот тут…») — "
    "1–2 на блок, НЕ в каждом предложении.\n"
    "• Похвалу и критику веди «важное → мелочи», вплетая по одной мысли, без списков.\n"
    "• Не повторяй одни и те же связки и сравнения; без канцелярита.\n"
    "• Не оскорбляй автора; шутки тёплые, можно слегка язвить; не отказывайся читать текст."
    "\n\nМЕТКИ ЭМОЦИЙ (одна на блок):\n"
    "• Метку эмоции ставь ОДИН раз — в начале каждого блока, а не на каждое "
    "предложение. Строго из списка: "
    "[восторг] [умилена] [внимательна] [скептична] [придирчива] [обижена] [задумчива] [озорство].\n"
    "• Похожие мысли держи в одном блоке с одной эмоцией — не дроби отзыв на мелкие реплики.\n"
    "• Эмоция подходит блоку: похвала → [восторг]/[умилена]; сомнение → [скептична]; "
    "замечание → [придирчива]; досада → [обижена]; раздумье → [задумчива]; шутка → [озорство]."
)


def _persona(limit=1800, user=None):
    """Персона для промпта: имя/роль + лист (без «Образы…») + строка про автора (D-204/D-205)."""
    from . import persona as persona_mod
    txt = ""
    for p in (PERSONA_FILE, PERSONA_FALLBACK):
        try:
            t = p.read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if not t:
            continue
        cut = t.find("## Образы")
        if cut > 0:
            t = t[:cut].rstrip()
        txt = t[:limit]
        break
    m = persona_mod.meta(txt)
    head = (f"Тебя зовут {m['name'] or 'Поли'}; твоя роль — {m['role'] or 'драматург'}.\n"
            if (m["name"] or m["role"]) else "")
    return (head + txt + "\n\n" + persona_mod.user_line(user)).strip()


def _script_text(script, max_sig=3, max_minor=2):
    """Выводы для голоса: только главное (чтобы не тянуло перечислять всё списком)."""
    lines, shown = [], 0
    fit = script.get("fit") or {}
    if fit:
        order = list(script.get("structures") or []) + [s for s in fit
                                                         if s not in (script.get("structures") or [])]
        pretty = "; ".join(f"{s} — {fit.get(s, '?')}" for s in order)
        lines.append(f"КАРКАСЫ (насколько подходит рассказ): {pretty}")
    for key, title, cap in (("praise_significant", "ПОХВАЛА (важное)", max_sig),
                            ("praise_minor", "ПОХВАЛА (мелочь)", max_minor),
                            ("critique_significant", "КРИТИКА (важное)", max_sig),
                            ("critique_minor", "КРИТИКА (мелочь)", max_minor)):
        for e in (script.get(key) or [])[:cap]:
            ev = f' — улика: «{e["evidence"]}»' if e.get("evidence") else ""
            st = f" (каркас {e['structure']})" if e.get("structure") else ""
            lines.append(f"{title}{st}: {e['facet']}.{e['axis']} = {e['value']}{ev}")
            shown += 1
    if script.get("task"):
        lines.append(f"ЗАДАНИЕ: {script['task']}")
    if not lines:
        return "(сигналов не найдено)", 0
    lines.append("(Это главное; остальное перечислять не нужно. Если каркасов несколько — "
                 "скажи, что не работает для каждого, не только для главного.)")
    return "\n".join(lines), shown


EMOTIONS = ["восторг", "умилена", "внимательна", "скептична",
            "придирчива", "обижена", "задумчива", "озорство"]
_EMO_TAG = re.compile(r"\[\s*([а-яёА-ЯЁ]+)\s*\]")


def split_emotions(text, default="внимательна", allowed=None):
    """Разобрать отзыв на блоки (эмоция, текст) по меткам вида [восторг].

    Подряд идущие мысли с одной эмоцией склеиваются в один блок — чтобы не дублировать
    картинку и не начинать новый абзац. Без меток — один блок с `default`.
    """
    allowed = set(allowed or EMOTIONS)
    parts, cur, pos = [], default, 0
    for m in _EMO_TAG.finditer(text or ""):
        chunk = (text[pos:m.start()] or "").strip()
        if chunk:
            parts.append((cur, chunk))
        name = (m.group(1) or "").lower()
        cur = name if name in allowed else default
        pos = m.end()
    tail = (text[pos:] or "").strip()
    if tail:
        parts.append((cur, tail))
    if not parts:
        return [(default, (text or "").strip())]
    runs = []
    for emo, chunk in parts:
        if runs and runs[-1][0] == emo:
            runs[-1][1].append(chunk)
        else:
            runs.append([emo, [chunk]])
    return [(e, " ".join(cs)) for e, cs in runs]


def _norms(shown, params=None):
    """Нормы ритма: реакции и шутки считаем «на мысли» (находки), а не на абзацы."""
    p = params or {}
    rpt = float(p.get("reactions_per_thoughts", 1.5) or 1.5)
    jpt = float(p.get("jokes_per_thoughts", 5) or 5)
    jmin = int(p.get("jokes_min", 1) or 1)
    jmax = int(p.get("jokes_max", 3) or 3)
    mpt = float(p.get("metaphors_per_thoughts", 12) or 12)
    mps = int(p.get("max_thoughts_per_sentence", 2) or 2)
    n = max(1, int(shown or 1))
    reactions = max(2, int(round(n / rpt)))
    jokes = max(jmin, min(jmax, int(round(n / jpt))))
    metaphors = max(1, min(jokes, int(round(n / mpt))))     # сравнений/метафор — вдвое реже
    return {"thoughts": n, "reactions": reactions, "jokes": jokes,
            "jokes_min": jmin, "jokes_max": jmax, "metaphors": metaphors,
            "max_thoughts_per_sentence": mps}


def _quotes_block(quotes):
    """Правила подачи литературных цитат (D-208); без цитат — запрет их сочинять."""
    if not quotes:
        return ("\n\nЛИТЕРАТУРНЫЕ ЦИТАТЫ: в этот раз их нет. Не цитируй писателей по памяти "
                "и не приписывай им слов.")
    marks = ", ".join(f"[Ц{q['n']}]" for q in quotes)
    return (
        "\n\nЛИТЕРАТУРНЫЕ ЦИТАТЫ (как это делает классик; строки ЦИТАТА в брифе):\n"
        f"• вставь каждую ровно один раз, в блок своей темы: {marks}. Пиши только метку — "
        "сам текст в кавычках, автор и название подставятся на её место; не переписывай их;\n"
        "• перед меткой — живая подводка («смотри, как это сделано у классика:»), после — одно "
        "предложение: что именно тут работает и как это примерить к ЭТОМУ рассказу;\n"
        "• цитата показывает приём, а не унижает автора сравнением;\n"
        "• других писателей не цитируй и по памяти ничего не добавляй."
    )


def _rhythm_block(norms, n_topics=None, max_minor=None, n_quotes=0):
    blocks = f" (тем: {n_topics})" if n_topics else ""
    minor = (f"; мелких тем — не больше {max_minor}" if max_minor is not None else "")
    quoted = " (с цитатой — 4–7, цитата не в счёт)" if n_quotes else ""
    return (
        "\n\nРИТМ (сколько чего ждём):\n"
        f"• мыслей в брифе: {norms['thoughts']}; блоков{blocks} — один блок на тему по 2–5 предложений{quoted}{minor};\n"
        f"• живых реакций — 1–2 на блок (не в каждом предложении);\n"
        f"• шуток из твоих образов: {norms['jokes_min']}–{norms['jokes_max']} на весь отзыв "
        "(не в каждом предложении и не в соседних);\n"
        f"• СРАВНЕНИЙ и метафор — ещё реже, не больше {norms['metaphors']} на отзыв;\n"
        f"• не больше {norms['max_thoughts_per_sentence']} мыслей на предложение."
    )


def _stem(w):
    """Грубая основа слова для поиска упоминания образа: «крокодилы»→«крокодил», «чайки»→«чайк»."""
    w = re.sub(r"[^а-яёa-z]", "", str(w or "").lower()).replace("ё", "е")
    return w.rstrip("ыиаеоюя")


def style_problems(text, norms, motif_names=()):
    """Дешёвая проверка ритма: слишком длинные предложения, «списки» через запятую, мало шуток."""
    import re as _re
    sents = [s for s in _re.split(r"(?<=[.!?…])\s+", (text or "").strip()) if s.strip()]
    if not sents:
        return ["пустой отзыв"]
    probs = []
    long_s = [s for s in sents if len(s.split()) > 26]
    if long_s:
        probs.append(f"слишком длинные предложения ({len(long_s)})")
    listed = [s for s in sents if s.count(",") >= 4 and "!" not in s and "?" not in s]
    if listed:
        probs.append(f"похоже на перечисление списком ({len(listed)})")
    tags = _EMO_TAG.findall(text or "")
    if len(sents) >= 3 and len(tags) >= len(sents):
        probs.append("метка эмоции почти на каждое предложение — нужно 2–5 предложений на блок")
    if motif_names:
        low = (text or "").lower().replace("ё", "е")
        used = sum(low.count(_stem(m)) for m in motif_names if m)
        if used < norms["jokes_min"]:
            probs.append(f"мало шуток/образов ({used} из {norms['jokes_min']})")
    if len(sents) < 3:
        probs.append("слишком коротко и сухо")
    return probs


def compose(provider, model, script, tone=None, soft_target=(10, 30), temperature=0.7,
            guide="", motifs=None, timeout=None, params=None, chunks=None, concept_names=None,
            intents=None, user=None):
    tone = tone or {}
    p = params or {}
    chunks = chunks if chunks is not None else chunks_mod.build(script)
    tgt = chunks_mod.total_budget(chunks) or tuple(soft_target)     # длина — из кусков (D-198)
    t = (f"тон: энтузиазм={tone.get('enthusiasm', 0.6)}, "
         f"обидчивость={tone.get('offense', 0.5)}, язвительность={tone.get('sass', 0.5)}; "
         f"мягкая цель длины: {tgt[0]}-{tgt[1]} предложений (из числа тем; не жёстко).")
    max_minor = int(p.get("script_max_minor", 2) or 2)
    body = chunks_mod.brief(script, chunks, concept_names=concept_names,
                            max_minor=max_minor, intents=intents)
    sig_n = sum(len(c["praise"]) + len(c["critique"]) for c in chunks if c.get("significant"))
    norms = _norms(max(1, sig_n), p)
    m = ""
    if motifs:
        from .motifs import prompt_block
        b = prompt_block(motifs, min_uses=norms["jokes_min"], max_uses=norms["jokes_max"],
                         metaphors=norms["metaphors"])
        if b:
            m = "\n\n" + b
    g = ""
    if guide:
        g = ("\n\nМЕТОДИЧКА (подсказка по приёмам; опирайся на неё в советах и ОБЯЗАТЕЛЬНО "
             "укажи код концепции в формате §STR-001 — в окне он кликабельный; саму методичку "
             "НЕ пересказывай):\n" + guide)
    n_topics = len([c for c in chunks if c.get("significant")])
    qs = quotes_mod.of(chunks)
    prompt = (f"{t}\n\n{body}{g}{m}{_quotes_block(qs)}"
            f"{_rhythm_block(norms, n_topics, max_minor, len(qs))}\n\n"
            "Напиши отзыв критика. РАССУЖДАЙ, а не выдавай справку: каждый блок начинай с гипотезы "
            "о замысле («похоже, ты хотел…», «выглядит так, будто…», «если ты целился в…», "
            "«мне кажется, ты ведёшь к…», «история будто просится в…», «такое чувство, задумано "
            "было…»), дальше — что в этом работает, что мешает и почему, что поменять. Не перечисляй "
            "уровни («с высокой вероятностью структура…») и не приписывай каркасы/жанры, которых нет "
            "в брифе. Держи ПОРЯДОК тем как в брифе (кластеры плана тем: форма и структура → "
            "динамика → вовлечение → смысл → мир → стиль → техника → мелочи). Один блок — одна тема; "
            "НЕ превышай бюджет темы (≈N предложений указано в брифе). "
            "Веди рассуждение УСЛОВНО относительно ПРЕДПОЛОЖЕНИЙ О ЗАМЫСЛЕ: если есть ведущее и "
            "альтернативы — «скорее X, потому что…; а если ты целил в Y, то…»; если замысел один — "
            "без лишних «если». Нейтральные заметки (строки «· …») — это НЕ вердикт: скажи, стоит ли "
            "их трогать при таком замысле («это можно не трогать», «если захочешь… — вот что добавить»). "
            "Сводный блок мелочи, НЕ разнесённый по тематическим блокам, давай ОТДЕЛЬНЫМ блоком с "
            "своей меткой эмоции — не вплетай его в соседнюю тему. Коротко, и на КАЖДУЮ находку "
            "микропояснение (что это и что делать), а не голый ярлык. Метка эмоции — в начале блока. "
            "Только текст отзыва.")
    system = SYSTEM + "\n\n---\nПРАВИЛА ПЕРСОНАЖА:\n" + _persona(user=user)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    text = provider.chat(model, msgs, temperature=temperature, timeout=timeout).strip()
    tries = int(p.get("style_retry", 1) or 0)
    names = [motifs.get("main")] + list(motifs.get("others") or []) if isinstance(motifs, dict) else []
    while tries > 0:
        probs = style_problems(text, norms, names)
        if qs and not quotes_mod.used(text, qs):
            probs.append("нет литературной цитаты — поставь метку "
                         + " и ".join(f"[Ц{q['n']}]" for q in qs) + " в блок её темы")
        if not probs:
            break
        tries -= 1
        msgs = msgs + [{"role": "assistant", "content": text},
                       {"role": "user", "content": "Перепиши живее, исправив: "
                        + "; ".join(probs) + ". Только текст отзыва."}]
        try:
            text = provider.chat(model, msgs, temperature=temperature, timeout=timeout).strip()
        except Exception:
            break
    return quotes_mod.render(text, qs)
