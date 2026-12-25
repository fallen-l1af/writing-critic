# -*- coding: utf-8 -*-
"""Чат вокруг разбора: общее для окна (ui/app.py) и веб-версии (web/), без отрисовки (D-225)."""

import json
import os
import re
from pathlib import Path

from . import guide
from .voice import split_emotions

LOG_MAX = 100            # реплик в журнале диалога


def save(path, data):
    """Сохранить чат между запусками (D-230); нечего хранить — файла нет. False — записать не вышло."""
    path = Path(path)
    try:
        if not data:
            path.unlink(missing_ok=True)
            return True
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def load(path):
    """Прошлый чат или {}: нет файла либо он испорчен."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    ok = isinstance(data, dict) and isinstance(data.get("items"), list)
    return data if ok and all(isinstance(m, dict) for m in data["items"]) else {}


def title(chat):
    """Название чата — первая строка первого сообщения автора, как на странице (D-248)."""
    said = next((m.get("text") for m in chat["items"] if m.get("who") == "user"), "") or chat.get("draft") or ""
    return (said.strip().split("\n")[0][:120]) or "Без названия"


_heads = {}              # (файл, время записи) → строка списка: чаты с рассказами не перечитываем зря


def past(folder):
    """Чаты из папки: [{id, title, time}], свежие первыми. id — имя файла."""
    out = []
    for p in Path(folder).glob("*.json"):
        try:
            mark = (str(p), p.stat().st_mtime_ns)
        except OSError:
            continue
        if mark not in _heads:
            chat = load(p)
            _heads[mark] = chat and {"id": p.stem, "title": title(chat), "time": chat.get("time") or mark[1] / 1e9}
        if _heads[mark]:
            out.append(_heads[mark])
    return sorted(out, key=lambda c: -c["time"])


def meta_line(res):
    """Строка «форма | слов | POV | пик» над отзывом."""
    a, form = res.get("analysis", {}), res.get("form", {})
    return (f"форма: {form.get('scale','?')}  |  слов: {a.get('word_count','?')}  |  "
            f"POV: {a.get('pov','?')}  |  пик: Q{(a.get('tension_peak') or {}).get('quartile','?')}")


def brief(res, meta):
    """Развёрнутый конспект разбора для дальнейшего обсуждения лёгкой моделью."""
    a = res.get("analysis", {}) or {}
    form = res.get("form", {}) or {}
    out = []
    genre = ", ".join(form.get("genre") or []) or "—"
    out.append(f"ФОРМА И МЕТРИКИ: {form.get('scale','?')} ({genre}); {a.get('word_count','?')} слов, "
               f"{a.get('paragraphs','?')} абзацев, POV={a.get('pov','?')}, время={a.get('tense','?')}, "
               f"диалог≈{a.get('dialogue_ratio', 0):.0%}, пик напряжения Q{(a.get('tension_peak') or {}).get('quartile','?')}")
    fit = res.get("fit") or {}
    if fit:
        st = res.get("structures") or []
        order = list(st) + [s for s in fit if s not in st]
        out.append("КАРКАСЫ (насколько подходит рассказ): "
                   + "; ".join(f"{s} — {fit.get(s, '?')}" for s in order)
                   + (f"; подробно разобраны: {', '.join(st)}" if st else ""))

    def ev(e):
        s = ""
        if e.get("confidence"):
            s += f" (уверенность {e['confidence']})"
        if (e.get("evidence") or "").strip():
            s += f"; улика: «{e['evidence'].strip()[:180]}»"
        return s

    cons = res.get("consensus") or []
    if cons:
        rows = [f"- {i.get('facet')}.{i.get('axis')} = {i.get('value')}{ev(i)}" for i in cons[:24]]
        out.append("РЕШЕНИЯ ПО ОСЯМ:\n" + "\n".join(rows))

    sc = res.get("script") or {}
    for title, key in (("СИЛЬНОЕ (значимое)", "praise_significant"),
                       ("СЛАБОЕ (значимое)", "critique_significant"),
                       ("СИЛЬНОЕ (мелкое)", "praise_minor"),
                       ("СЛАБОЕ (мелкое)", "critique_minor")):
        arr = sc.get(key) or []
        if arr:
            rows = [f"- {e.get('facet')}.{e.get('axis')} = {e.get('value')}{ev(e)}" for e in arr[:8]]
            out.append(title + ":\n" + "\n".join(rows))
    for title, key in (("НЕ СКАЗАНО В ОТЗЫВЕ: уместно при таком замысле", "hidden"),
                       ("НЕ СКАЗАНО В ОТЗЫВЕ: уместно, если замысел угадан верно, иначе это ошибки", "otherwise")):
        if sc.get(key):
            out.append(title + ":\n" + "\n".join(
                f"- {e['facet']}.{e['axis']} = {e['value']} (объясняет {', '.join(e['excuse'])}){ev(e)}" for e in sc[key][:8]))
    if sc.get("task"):
        out.append("ЗАДАЧА ДЛЯ ПРАВКИ: " + str(sc["task"]))

    loc = []
    for label, key in (("повторы", "repeats"), ("слова-паразиты", "crutch"), ("клише", "cliche")):
        seq = a.get(key) or []
        if seq:
            loc.append(f"{label}: " + ", ".join(f"{w}×{c}" for w, c in seq[:8]))
    if loc:
        out.append("ЛОКАЛЬНЫЕ НАХОДКИ:\n- " + "\n- ".join(loc))

    if res.get("review"):
        out.append("ОТЗЫВ КРИТИКА:\n" + res["review"][:3000])
    cb = res.get("chunk_brief")
    if cb:                                  # полный бриф: вкл. незначимые — обсуждаемо в диалоге (D-197)
        out.append("ПОЛНЫЙ БРИФ ПО ТЕМАМ (все находки критика, в т.ч. незначимые —\n"
                   "об этом можно спрашивать и обсуждать):\n" + cb)
    return "\n\n".join(out) or meta


def recent(log, budget=3500):
    """Недавний диалог до ~budget символов (из хвоста журнала)."""
    picked, total = [], 0
    for line in reversed(log):
        if total + len(line) + 1 > budget:
            break
        picked.append(line)
        total += len(line) + 1
    return list(reversed(picked))


def pieces(text, allowed=None):
    """Отзыв по предложениям: [(эмоция, предложение, начало блока?, ссылки на методичку)]."""
    out, seen = [], set()                          # статья методички — одна ссылка на отзыв
    for emo, block in split_emotions(text, allowed=allowed):
        block = block.strip()
        links = guide.links(block, seen)           # по блоку: цитата может занять два предложения
        pos = 0
        for i, sent in enumerate(s for s in re.split(r"(?<=[.!?…])\s+", block) if s):
            pos = block.index(sent, pos)
            end = pos + len(sent)
            out.append((emo, sent, i == 0,
                        [(a - pos, b - pos, c) for a, b, c in links if pos <= a and b <= end]))
            pos = end
    return out
