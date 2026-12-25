# -*- coding: utf-8 -*-
"""Сколько ждать разбор (D-250). У бесплатной модели — по замеру (`seconds` в free_models.toml, tools/time_report.py),
у своих — по прошлым разборам теми же моделями, а пока их нет — PAID. Обещаем с запасом."""

import math
from statistics import mean

from . import config

MARGIN = 1.2             # запас: лучше закончить раньше обещанного
KEEP, LAST = 40, 5       # помним разборов всего; считаем по последним
PAID = 300               # с: платные модели, пока нет своих разборов; с запасом «до 6 минут» — слово автора, а не замер (D-267)
CRITIC = 2               # другой критик — другое время: сменилось число или вид запросов, прибавь 1, и старые разборы забудутся


def key(cfg):
    """Чьи это секунды: модели и число прогонов судьи."""
    m, p = cfg.get("models") or {}, cfg.get("params") or {}
    return f"{m.get('judge')} | {m.get('voice')} | {p.get('n_runs_min')}-{p.get('n_runs_max')} | {CRITIC}"


def free(cfg):
    """Сервис, если обе роли у бесплатной модели; иначе {}."""
    both = [config.free_service(cfg, r) for r in ("judge", "voice")]
    return both[0] if all(both) else {}


def seconds(chars, cfg, past=()):
    """Секунд с запасом; None — одна роль у бесплатной модели, другая у платной: такого не меряли. past — [{key, sec}], старые первыми."""
    svc = free(cfg)
    if svc:
        start, per_1000 = svc["seconds"]
        return MARGIN * (start + per_1000 * chars / 1000)
    mine = [p["sec"] for p in past if p.get("key") == key(cfg)][-LAST:]
    if not mine and any(config.free_service(cfg, r) for r in ("judge", "voice")):
        return None
    return MARGIN * (mean(mine) if mine else PAID)


def words(sec):
    """До полуминуты, всегда вверх: просьба автора, чтобы медлительность модели огорчала меньше."""
    n, half = divmod(max(1, math.ceil(sec / 30)), 2)
    if half:
        return f"до {n},5 минуты" if n else "до полуминуты"
    return f"до {n} " + ("минуты" if n % 10 == 1 and n % 100 != 11 else "минут")


def expect(text, cfg, past=()):
    """{line — строка у поля ввода, wait — приписка к строке ожидания, key — чем пометить этот разбор}."""
    svc, n = config.free_service(cfg, "judge"), len(text)
    line = wait = ""
    if n > svc.get("story_max", n):
        long, limit = (f"{x:,}".replace(",", " ") for x in (n, svc["story_max"]))
        line = f"⚠ Бесплатной модели этот рассказ не по силам: в нём {long} знаков, а она берёт примерно до {limit}."
    else:
        sec = seconds(n, cfg, past)
        if sec:
            line, wait = f"Разбор такого рассказа обычно занимает {words(sec)}.", f"обычно {words(sec)}"
    return {"line": line, "wait": wait, "key": key(cfg)}
