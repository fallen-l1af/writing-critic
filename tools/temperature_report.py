#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""temperature_report.py — как температура судьи влияет на круги в раздумьях, согласие прогонов и вывод критика (D-234).

    .venv/bin/python tools/temperature_report.py run    --out ПАПКА [--temps 0,0.1,0.2,0.3] [--runs 3] рассказ1 рассказ2 …
    .venv/bin/python tools/temperature_report.py report --out ПАПКА

`run` спрашивает бесплатную модель «Провайдера 0» (ключ — `free_requesty`, другой — через --key или REQUESTY_FREE_KEY) и
складывает ответы в ПАПКУ (держать вне репозитория). Прерванный замер продолжается с того же места. `report` считает
таблицы без запросов. На серверах GitHub то же самое запускает .github/workflows/temperature.yml: туда — только PD.
Разбор идёт через `pipeline.review`, поэтому запросы те же, что у программы; подменяется только отправка.
"""

import argparse
import itertools
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from critic import config, genre, judge, motifs, pipeline, provider  # noqa: E402

LONGEST = 1200                  # с: дольше этого один ответ не ждём
_job = threading.local()
_ask = provider._post
_lock = threading.Lock()
_until = [float("inf")]


class Stop(provider.ProviderError):
    pass


def kind_of(body):
    system = body["messages"][0]["content"]
    return "judge" if system == judge.SYSTEM else "genre" if system == genre.SYSTEM else "voice"


def patient(url, headers, body, timeout):
    """Один ответ модели: 429 пережидаем сколько нужно, круг не лечим, а записываем."""
    busy = 0
    while True:
        t0, seen = time.monotonic(), {"thoughts": 0}

        def tell(s):
            m = re.match(r"размышляет, (\d+)", s)
            seen["thoughts"] = int(m[1]) if m else seen["thoughts"]
            if time.monotonic() - t0 > LONGEST:
                raise TimeoutError(f"дольше {LONGEST} с")
        rec = {"at": time.time(), "busy": busy}
        try:
            rec.update(status="ok", data=provider._stream(url, headers, body, timeout, tell))
        except provider.Circle:
            rec["status"] = "circle"
        except urllib.error.HTTPError as e:
            if e.code == 429 and time.time() < _until[0]:
                busy += 1
                time.sleep(min(600, 15 * busy))
                continue
            rec.update(status="error", why=f"HTTP {e.code}")
        except Exception as e:
            rec.update(status="error", why=str(e)[:200] or type(e).__name__)
        return {**rec, "seconds": round(time.monotonic() - t0), "thoughts": seen["thoughts"]}


def warmer(url, headers, body, timeout):
    """Жанр нужен один на рассказ: при круге греем, как программа."""
    for t in (0.0, 0.1, 0.2, 0.3):
        rec = patient(url, headers, {**body, "temperature": t}, timeout)
        if rec["status"] != "circle":
            break
    return rec


def stored(path, ask):
    """Ответ из папки, а если его нет — от модели. Сбой не записываем: его спросит следующий запуск."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    rec = ask()
    if rec["status"] != "error":
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return rec


def send(url, headers, body, timeout, retries):
    if "\nЧАСТИ ЗАМЫСЛА:\n" in body["messages"][-1]["content"]:             # здесь меряем только первый запрос судьи (D-264)
        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
    job, kind = _job.now, kind_of(body)
    if kind == "genre":
        with job["genre_lock"]:
            rec = stored(job["dir"] / "genre.json", lambda: warmer(url, headers, body, timeout))
    elif kind == "judge":
        n = next(job["runs"])
        rec = stored(job["dir"] / f"judge-{job['temp']}-{n}.json", lambda: patient(url, headers, body, timeout))
    elif job.get("voice"):
        rec = stored(job["dir"] / f"voice-{job['temp']}-{next(job['voice'])}.json",
                     lambda: patient(url, headers, body, timeout))
    else:
        raise Stop("отзыв в этом проходе не нужен")
    job["last"] = rec
    if rec["status"] != "ok":
        raise Stop(rec.get("why") or "круг в раздумьях")
    return rec["data"]


def review(cfg, folder, temp, runs, locks, voice=False):
    """Разбор с ответами судьи номер `runs` при температуре `temp`; без voice — только вывод, без отзыва."""
    c = {**cfg, "params": {**cfg["params"], "n_runs_min": 1, "n_runs_max": len(runs), "vote_similarity": 2}}
    job = _job.now = {"dir": folder, "temp": temp, "runs": iter(runs), "genre_lock": locks[folder.name],
                      "voice": itertools.count(1) if voice else None}
    text = (folder / "story.txt").read_text(encoding="utf-8")
    try:
        return pipeline.review(text, cfg=c, temperature=temp, motifs=motifs.pick(seed=1)), job.get("last")
    except provider.ProviderError:
        return None, job.get("last")


def setup(key_name):
    cfg = config.load_config()
    free = next(iter(config.free_services().values()))
    model = free["judge"][0]
    key = os.environ.get("REQUESTY_FREE_KEY") or config.load_key(cfg, key_name)
    cfg["providers"] = {"slot1": {"label": "free", "kind": "openai", "base_url": free["base_url"], "key": key_name}}
    cfg["roles"] = {"judge": "slot1", "voice": "slot1"}
    cfg["models"] = {**cfg.get("models", {}), "judge": model, "voice": model, "chat": model}
    cfg["params"] = {**cfg.get("params", {}), "llm_timeout": 600, "voice_timeout": 600}
    cfg["user"] = {"name": "", "gender": "n", "pet_names_on": False}
    config.load_key = lambda *_a, **_k: key or "нет"
    provider._post = send
    provider.parallel = lambda jobs: [job() for job in jobs]          # рассказы и так идут в своих потоках
    return cfg, key


def do_run(args):
    cfg, key = setup(args.key)
    if not key:
        sys.exit(f"нет ключа {args.key} в secrets.toml")
    folders = []
    for f in args.files:
        d = Path(args.out) / Path(f).stem
        d.mkdir(parents=True, exist_ok=True)
        (d / "story.txt").write_text(Path(f).read_text(encoding="utf-8"), encoding="utf-8")
        folders.append(d)
    locks = {d.name: threading.Lock() for d in folders}
    temps = [float(t) for t in args.temps.split(",")]
    jobs = [(d, t, n) for n in range(1, args.runs + 1) for t in temps for d in folders]
    jobs.sort(key=lambda j: j[0] not in folders[:args.first])       # первые рассказы — вперёд остальных
    done = itertools.count(1)

    _until[0] = time.time() + 3600 * args.hours

    def judge_job(j):
        d, t, n = j
        if time.time() > _until[0]:
            return
        _res, rec = review(cfg, d, t, [n], locks)
        with _lock:
            print(time.strftime("%H:%M"), f"{next(done)}/{len(jobs)}", d.name, f"t={t} №{n}:", rec["status"],
                  rec.get("why", ""), f"{rec['seconds']} с, раздумий {rec['thoughts']}, отказов 429: {rec['busy']}", flush=True)

    def voice_job(j):
        d, t = j
        good = [n for n in range(1, args.runs + 1) if status(d, t, n) == "ok"]
        out = d / f"review-{t}.txt"
        if good and not out.exists() and time.time() < _until[0]:
            res, _rec = review(cfg, d, t, good, locks, voice=True)
            ok = res and not res["review"].startswith("Голос критика не ответил")
            if ok:
                out.write_text(res["review"], encoding="utf-8")
            with _lock:
                print(time.strftime("%H:%M"), d.name, f"t={t} отзыв:", len(res["review"]) if ok else "не вышел", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(judge_job, jobs))
        if not args.no_reviews:
            list(ex.map(voice_job, [(d, t) for t in temps for d in folders]))


def status(folder, temp, n):
    p = folder / f"judge-{temp}-{n}.json"
    return json.loads(p.read_text(encoding="utf-8"))["status"] if p.exists() else None


def same(a, b):
    """Доля осей с одинаковым ответом среди тех, где оба ответили определённо (как в consensus)."""
    keys = [k for k in set(a) & set(b) if "unclear" not in (a[k], b[k])]
    return sum(a[k] == b[k] for k in keys) / len(keys) if keys else None


def overlap(a, b):
    return len(a & b) / len(a | b) if a | b else 1.0


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def do_report(args):
    cfg, _key = setup(args.key)
    pct = lambda x: "—" if x is None else f"{100 * x:.0f}%"      # noqa: E731
    total = defaultdict(lambda: defaultdict(list))
    folders = sorted((d for d in Path(args.out).iterdir() if (d / "story.txt").exists()),
                     key=lambda d: len((d / "story.txt").read_text(encoding="utf-8")))
    locks = {d.name: threading.Lock() for d in folders}
    head = ("темп.", "прогонов", "круг", "секунд", "раздумий", "ярлыков", "между собой", "с t=0", "со всеми",
            "важное: между собой", "важное: с t=0", "важное: со всеми")
    for d in folders:
        found = defaultdict(list)
        for p in sorted(d.glob("judge-*-*.json")):
            t, n = p.stem.split("-")[1:]
            rec = json.loads(p.read_text(encoding="utf-8"))
            rec["n"] = int(n)
            if rec["status"] == "ok":
                res, _ = review(cfg, d, float(t), [int(n)], locks)
                if res:
                    rec["sig"] = {(i["facet"], i["axis"]): i["value"] for i in res["consensus"]}
                    rec["main"] = {(e["facet"], e["axis"], e["value"]) for k in ("praise", "critique")
                                   for e in res["script"][f"{k}_significant"]}
                else:
                    rec["status"] = "broken"
            found[float(t)].append(rec)
        good = [r for rs in found.values() for r in rs if "sig" in r]
        print(f"\n## {d.name} ({len((d / 'story.txt').read_text(encoding='utf-8'))} зн.)\n")
        print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
        for t, rs in sorted(found.items()):
            ok = [r for r in rs if "sig" in r]
            pairs = list(itertools.combinations(ok, 2))
            zero = [r for r in found.get(0.0, []) if "sig" in r] if t else []
            row = {"runs": len(rs), "circle": sum(r["status"] == "circle" for r in rs),
                   "seconds": mean(r["seconds"] for r in ok), "thoughts": mean(r["thoughts"] for r in ok),
                   "labels": mean(len(r["sig"]) for r in ok)}
            for name, f, k in (("", same, "sig"), ("main ", overlap, "main")):
                row[name + "own"] = mean(f(a[k], b[k]) for a, b in pairs)
                row[name + "zero"] = mean(f(a[k], b[k]) for a in ok for b in zero)
                row[name + "all"] = mean(f(a[k], b[k]) for a in ok for b in good if a is not b)
            for k, v in row.items():
                total[t][k].append(v)
            show(t, row, pct)
        shown = Counter(e for r in good for e in r["main"])
        print("\nВажные находки, которые есть не во всех прогонах:")
        for e, n in shown.most_common():
            if n == len(good):
                continue
            print("- " + ".".join(e[:2]) + " = " + e[2] + ": "
                  + ", ".join(f"t={t} {sum(e in r['main'] for r in rs if 'main' in r)}/{sum('main' in r for r in rs)}"
                              for t, rs in sorted(found.items())))
    print("\n## Все рассказы вместе\n")
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for t, row in sorted(total.items()):
        show(t, {k: sum(v) if k in ("runs", "circle") else mean(v) for k, v in row.items()}, pct)


def show(t, r, pct):
    num = lambda x: "—" if x is None else f"{x:.0f}"      # noqa: E731
    print(f"| {t} | {r['runs']} | {r['circle']} | {num(r['seconds'])} | {num(r['thoughts'])} | {num(r['labels'])} | "
          + " | ".join(pct(r[k]) for k in ("own", "zero", "all", "main own", "main zero", "main all")) + " |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["run", "report"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--out", required=True)
    ap.add_argument("--temps", default="0,0.1,0.2,0.3")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--first", type=int, default=0, help="сколько первых рассказов прогнать целиком раньше остальных")
    ap.add_argument("--hours", type=float, default=24, help="через сколько часов остановиться")
    ap.add_argument("--key", default="free_requesty")
    ap.add_argument("--no-reviews", action="store_true")
    args = ap.parse_args()
    (do_run if args.what == "run" else do_report)(args)


if __name__ == "__main__":
    main()
