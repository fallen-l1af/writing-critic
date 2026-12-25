# -*- coding: utf-8 -*-
"""Чат вокруг разбора: общее для окна (ui/app.py) и веб-версии (web/), без отрисовки (D-225)."""

import json
import os
import re
from pathlib import Path

from . import guide
from .voice import split_emotions

LOG_MAX = 100            # реплик в журнале диалога
LINE = 1200              # знаков от реплики: по началу ответа не понять, о чём Поли уже рассказала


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


def line(who, text):
    """Реплика для журнала диалога: длинную (рассказ в поле ввода) не храним целиком."""
    return f"{who}: {(text or '')[:LINE]}"


def recent(log, budget=6000):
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
