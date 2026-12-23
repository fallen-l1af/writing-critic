# -*- coding: utf-8 -*-
"""Облачко ожидания (D-212): что Поли говорит, пока идёт разбор, и когда.

Цитату выбирает код из банка (`quotes.reserve`), модель голоса пишет к ней короткую реплику.
Судья не участвует. Рисует облачко `ui/bubble.py`.
"""

import random
import re
from pathlib import Path

import yaml

from . import normalize, quotes, voice

FIRST = 20.0             # с от начала разбора до первого облачка
EVERY = 60.0             # с между появлениями
FADE_FROM = 15.0         # с: облачко начинает таять…
LIFE = 20.0              # …и исчезает
LEAD = 30.0              # за сколько секунд до показа просим реплику у голоса
TIMEOUT = 25             # с на ответ голоса
WORK_EACH = 3            # каждое третье облачко — реплика о самой работе
REMARK_MAX = 160

WAITING_FILE = Path(__file__).resolve().parent.parent / "concepts" / "waiting.txt"

SYSTEM = (
    "Ты — критик-персонаж: девочка-подросток 16–17 лет, наивная, смешная и дерзкая, говоришь "
    "по-русски, как в переписке. Прямо сейчас ты разбираешь рассказ автора, а автор ждёт. "
    "Напиши ОДНУ реплику для облачка комикса: 1–2 коротких предложения, до 120 знаков. "
    "Не говори, хорош рассказ или плох, и ничего о нём не сообщай: разбор ещё не готов. "
    "Не цитируй писателей и не приписывай им слов. Без меток эмоций, кавычек вокруг реплики, "
    "эмодзи и обращения по имени. Верни только текст реплики."
)
WORK = (
    "Скажи что-нибудь забавное о том, чем занята. Что при разборе и правда происходит: считаешь "
    "повторы и слова-паразиты; угадываешь жанр; ищешь самое напряжённое место; несколько раз "
    "перечитываешь и споришь сама с собой, пока не сойдёшься во мнении; сверяешь каждую цитату с "
    "текстом. Выбери что-то одно. Пример тона: «Считаю повторы, не отвлекай!»"
)

_TAG = re.compile(r"\[[^\]\n]{0,30}\]")
_CITED = re.compile(r"[«„“\"]([^«»„“”\"]+)[»“”\"]")


def alpha(age):
    """Непрозрачность облачка (0…1) по его возрасту в секундах."""
    return max(0.0, min(1.0, (LIFE - age) / (LIFE - FADE_FROM)))


class Clock:
    """Возраст показанного облачка; под курсором время стоит, а начавшее таять — проявляется."""

    def __init__(self, now):
        self.age, self._last, self.hover = 0.0, now, False

    def tick(self, now):
        dt, self._last = max(0.0, now - self._last), now
        self.age = min(self.age, FADE_FROM) if self.hover else self.age + dt
        return self.age


class Schedule:
    """Когда просить реплику и когда показывать: FIRST с, затем каждые EVERY с."""

    def __init__(self, now):
        self.due = now + FIRST

    def want(self, now):
        return now >= self.due - LEAD

    def show(self, now, ready, busy):
        """Пора ли показать. Прошлое облачко ещё открыто (под курсором) — этот показ пропускаем."""
        if now < self.due:
            return False
        if busy or ready:
            self._next(now)
            return not busy
        return False

    def _next(self, now):
        while self.due <= now:
            self.due += EVERY


def work_lines(path=None):
    with open(path or WAITING_FILE, encoding="utf-8") as f:
        return [str(s) for s in (yaml.safe_load(f) or {}).get("work") or []]


def clean(raw, quote=None):
    """Реплика без меток и лишних кавычек. Пустая или с чужой цитатой → ValueError."""
    s = _TAG.sub(" ", str(raw or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[А-ЯЁ][а-яё]+:\s*", "", s)
    m = re.fullmatch(r"[«„“\"]([^«»„“”\"]+)[»“”\"][.!]?", s)
    if m:
        s = m.group(1).strip()
    known = " ".join(re.findall(r"\w+", quote["text"].lower())) if quote else ""
    for c in _CITED.findall(s):
        words = re.findall(r"\w+", c.lower())
        if len(words) > 3 and " ".join(words) not in known:
            raise ValueError("в реплике цитата не из банка")
    if len(s) > REMARK_MAX:
        cut = [m.end() for m in re.finditer(r"[.!?…]+(?=\s)", s[:REMARK_MAX + 1])]
        if not cut:
            raise ValueError("слишком длинная реплика")
        s = s[:cut[-1]]
    if not re.search(r"\w", s):
        raise ValueError("пустая реплика")
    return s


class Talk:
    """Очередь реплик на один разбор: цитаты и строки о работе без повторов."""

    def __init__(self, story, provider=None, model=None, user=None, bank=None, preferred=None,
                 rng=None):
        self.provider, self.model, self.user = provider, model, user
        rng = rng or random.Random()
        norm = normalize.normalize(story)
        own = re.sub(r"\s+", " ", norm)
        bank = quotes.pool() if bank is None else bank
        self.quotes = [q for q in quotes.reserve(bank, normalize.content_hash(norm), preferred)
                       if q["text"] not in own]
        self.lines = work_lines()
        rng.shuffle(self.quotes)
        rng.shuffle(self.lines)
        self.said, self.n = [], 0

    def _remark(self, task, quote=None):
        if not (self.provider and self.model):
            return ""
        if self.said:
            task += "\n\nТы уже говорила (не повторяйся): " + " | ".join(self.said)
        try:
            s = clean(self.provider.chat(
                self.model,
                [{"role": "system", "content": SYSTEM + "\n\n---\nПРАВИЛА ПЕРСОНАЖА:\n"
                  + voice._persona(user=self.user)},
                 {"role": "user", "content": task}],
                temperature=0.9, timeout=TIMEOUT), quote)
        except Exception:                        # облачко — украшение: разбор из-за него не страдает
            return ""
        self.said.append(s)
        return s

    def next(self):
        """{"quote": цитата|None, "remark": реплика}; None — сказать больше нечего."""
        self.n += 1
        if self.quotes and self.n % WORK_EACH:
            q = self.quotes.pop()
            why = f"\nЧто в ней хорошо: {q['why']}" if q.get("why") else ""
            return {"quote": q, "remark": self._remark(
                f"В облачке уже стоит цитата: {quotes.quoted(q)} — {quotes.source(q)}.{why}\n"
                "Ниже неё пойдёт твоя реплика. Отреагируй на цитату забавно и по-своему, саму "
                "цитату не повторяй и не пересказывай.", q)}
        s = self._remark(WORK) or (self.lines.pop() if self.lines else "")
        return {"quote": None, "remark": s} if s else None
