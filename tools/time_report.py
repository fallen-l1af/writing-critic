#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сколько идёт разбор на бесплатной модели в зависимости от длины рассказа (D-250).

  run    — полные разборы рассказов из concepts/fixtures разной длины → <out>/times.json (дополняет готовое);
           ключ — в переменной REQUESTY_FREE_KEY, запросы идут по одному
  report — таблица и прямая «время от длины», которую показывают окно и страница
Тексты и ответы не сохраняются, только секунды по шагам. В облаке — .github/workflows/time.yml.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from critic import config, pipeline  # noqa: E402

PD = ROOT / "concepts/fixtures/sources/pd"
SIZES = [2000, 4500, 8000, 12000, 17000, 22000, 28000, 36000, 45000]


def free_config():
    """Настройки новичка: только «Провайдер 0», обе роли на его первой модели."""
    cfg = config.load_config()
    name, free = next(iter(config.free_services().items()))
    cfg["providers"] = {config.FREE: {"service": name}}
    cfg["roles"] = {"judge": config.FREE, "voice": config.FREE}
    cfg["models"] = {**cfg["models"], "judge": free["judge"][0], "voice": free["voice"][0], "chat": free["voice"][0]}
    key = os.environ.get("REQUESTY_FREE_KEY") or sys.exit("нет REQUESTY_FREE_KEY")
    config.load_key = lambda *_a, **_k: key
    return cfg


def plan(per_size):
    """Целые рассказы, ближайшие к каждому размеру: сначала по одному на размер, потом по второму."""
    whole = [(len(p.read_text(encoding="utf-8")), p) for p in sorted(PD.glob("*/*.txt")) if "nachalo" not in p.stem]
    rounds, taken = [[] for _ in range(per_size)], set()
    for size in SIZES:
        near = [x for x in sorted(whole, key=lambda x: abs(x[0] - size)) if x[1] not in taken][:per_size]
        for row, item in zip(rounds, near):
            row.append(item)
            taken.add(item[1])
    return [x for row in rounds for x in row]


def do_run(args):
    path = Path(args.out) / "times.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    cfg, until = free_config(), time.time() + 3600 * args.hours
    for size, story in plan(args.per_size):
        if time.time() > until or any(d["story"] == story.stem and d["ok"] for d in done):
            continue
        steps, notes = [], []

        def progress(msg):
            now, name = time.monotonic(), next((k for k, w in (("genre", "жанр"), ("voice", "отзыв")) if w in msg), "judge")
            if not steps or steps[-1][0] != name:
                steps.append((name, now))
            if any(w in msg for w in ("подождать", "кругу", "сбой", "замолчал", "оборвал")) and msg not in notes:
                notes.append(msg)

        start = time.monotonic()
        try:
            res = pipeline.review(story.read_text(encoding="utf-8"), cfg=cfg, progress=progress)
            ok = res["review"] != pipeline._fallback_review(res["script"])
            error = "" if ok else "нет отзыва"
        except Exception as e:
            ok, error = False, str(e)[:200]
        end = time.monotonic()
        marks = steps + [("", end)]
        done.append({"story": story.stem, "chars": size, "ok": ok, "error": error, "total": round(end - start), "notes": notes,
                     **{n: round(marks[i + 1][1] - t) for i, (n, t) in enumerate(steps)}})
        path.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        print(done[-1], flush=True)


def line(points):
    """Прямая наименьших квадратов: (секунд при нулевой длине, секунд на 1000 знаков)."""
    n, mx, my = len(points), sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points)
    slope = sum((x - mx) * (y - my) for x, y in points) / (sum((x - mx) ** 2 for x, _ in points) or 1) if n > 1 else 0
    return my - slope * mx, slope * 1000


def do_report(args):
    done = sorted(json.loads((Path(args.out) / "times.json").read_text(encoding="utf-8")), key=lambda d: d["chars"])
    print("| рассказ | знаков | всего, с | жанр | судья | голос | заметки |\n|---|---|---|---|---|---|---|")
    for d in done:
        print(f"| {d['story']} | {d['chars']} | {d['total']} | {d.get('genre', '')} | {d.get('judge', '')} | {d.get('voice', '')} "
              f"| {'; '.join(d['notes'] + ([d['error']] if d['error'] else []))} |")
    good = [d for d in done if d["ok"]]
    for name, key in (("всего", "total"), ("судья", "judge"), ("голос", "voice")):
        if good:
            print("\n%s: %.0f с + %.1f с на 1000 знаков" % (name, *line([(d["chars"], d[key]) for d in good if key in d])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["run", "report"])
    ap.add_argument("--out", default="out")
    ap.add_argument("--per-size", type=int, default=2)
    ap.add_argument("--hours", type=float, default=5)
    args = ap.parse_args()
    {"run": do_run, "report": do_report}[args.do](args)


if __name__ == "__main__":
    main()
