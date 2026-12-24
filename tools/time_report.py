#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сколько идёт разбор на бесплатной модели в зависимости от длины рассказа (D-250).

  run    — полные разборы рассказов из concepts/fixtures разной длины → <out>/times.json (дополняет готовое);
           ключ — в переменной REQUESTY_FREE_KEY, запросы идут по одному
  report — таблица и прямая «время от длины», по которой окно и страница обещают время
  probe  — какой длины запрос принимает бесплатная модель: сколько за раз и сколько за минуту → <out>/probe.json
Тексты и ответы не сохраняются, только длина запросов, секунды и отказы. В облаке — .github/workflows/time.yml.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from critic import config, pipeline, provider  # noqa: E402

PD = ROOT / "concepts/fixtures/sources/pd"
SIZES = [2000, 4500, 8000, 12000, 17000, 19500]            # длиннее бесплатная модель не принимает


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


def watch(asks):
    """Записывать каждый запрос: [знаков, секунд, чем кончился]."""
    real = provider._stream

    def stream(url, headers, body, *rest):
        start, end = time.monotonic(), "ок"
        try:
            return real(url, headers, body, *rest)
        except Exception as e:
            end = str(getattr(e, "code", None) or type(e).__name__)
            raise
        finally:
            asks.append([sum(len(m["content"]) for m in body["messages"]), round(time.monotonic() - start), end])
    provider._stream = stream


def do_probe(args):
    cfg, asks = free_config(), []
    watch(asks)
    client = config.provider_for(cfg, "judge")
    text = max(PD.glob("chekhov/*.txt"), key=lambda p: p.stat().st_size).read_text(encoding="utf-8")
    provider.BUSY_WAITS = ()
    for size, pause in ((30000, 70), (35000, 70), (38000, 70), (45000, 70), (22000, 0), (22000, 70), (10000, 0), (10000, 0), (10000, 0)):
        ask = [{"role": "user", "content": (text * 9)[:size - 60] + "\n\nОтветь одним словом: на каком языке этот текст?"}]
        try:
            client.chat(cfg["models"]["judge"], ask)
        except provider.ProviderError as e:
            print(str(e)[:300], flush=True)
        print(asks[-1], "пауза", pause, flush=True)
        time.sleep(pause)
    (Path(args.out) / "probe.json").write_text(json.dumps(asks, ensure_ascii=False), encoding="utf-8")


def do_run(args):
    asks = []
    watch(asks)
    path = Path(args.out) / "times.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    done = [d for d in done if "asks" in d]                 # прежние замеры ждали отказов, которых больше нет (D-250)
    cfg, until = free_config(), time.time() + 3600 * args.hours
    for size, story in plan(args.per_size):
        if time.time() > until or any(d["story"] == story.stem and d["ok"] for d in done):
            continue
        steps, notes = [], []
        asks.clear()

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
        done.append({"story": story.stem, "chars": size, "ok": ok, "error": error, "total": round(end - start), "notes": notes, "asks": asks[:],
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
    ap.add_argument("do", choices=["run", "report", "probe"])
    ap.add_argument("--out", default="out")
    ap.add_argument("--per-size", type=int, default=2)
    ap.add_argument("--hours", type=float, default=5)
    args = ap.parse_args()
    {"run": do_run, "report": do_report, "probe": do_probe}[args.do](args)


if __name__ == "__main__":
    main()
