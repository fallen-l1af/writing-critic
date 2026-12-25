#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prompt_report.py — сравнить варианты промпта судьи на бесплатной модели «Провайдера 0» (D-238).

Вариант — это папка с кодом (git worktree нужного коммита): запрос строит и ответ разбирает его собственный critic.

    python tools/prompt_report.py build  --code КОД --name v2 --out ПАПКА --work РАБОЧАЯ [--start 3000] рассказы…
    python tools/prompt_report.py run    --out ПАПКА --work РАБОЧАЯ --names v1,v2 [--hours 5.5] [--probe v2:10]
    python tools/prompt_report.py read   --code КОД --name v2 --out ПАПКА --work РАБОЧАЯ
    python tools/prompt_report.py report --out ПАПКА --names v1,v2

`build` готовит запросы, `run` спрашивает модель (по два прогона: при температуре 0 они обычно одинаковы),
`read` превращает ответы в ярлыки, `report` считает таблицы. К модели обращается только `run`, ключ — REQUESTY_FREE_KEY.
Прерванный замер продолжается с того же места. Ответы и раздумья цитируют рассказы: на GitHub — только public domain.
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
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("judge1", "judge2", "finish", "probe")
LONGEST = 1200                  # с: дольше этого один ответ не ждём


class Stop(Exception):
    pass


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# --- запрос и ответ глазами варианта -------------------------------------------------------------------------------

def variant(code):
    """critic из папки варианта и настройки: одна бесплатная модель, один прогон судьи."""
    sys.path.insert(0, str(Path(code).resolve()))
    from critic import config
    free = next(iter(config.free_services().values()))
    cfg = config.load_config()
    cfg["providers"] = {"slot1": {"label": "free", "kind": "openai", "base_url": free["base_url"], "key": "k"}}
    cfg["roles"] = {"judge": "slot1", "voice": "slot1"}
    model = free["judge"][0]
    cfg["models"] = {**cfg.get("models", {}), "judge": model, "voice": model, "chat": model}
    cfg["params"] = {**cfg.get("params", {}), "n_runs_min": 1, "n_runs_max": 1}
    config.load_key = lambda *_a, **_k: "k"
    return cfg


def judged(cfg, story, genres, post):
    """Разбор рассказа до голоса; `post(url, body)` отвечает за судью."""
    from critic import genre, judge, pipeline, provider

    def send(url, _headers, body, _timeout, _retries):
        if "\nЧАСТИ ЗАМЫСЛА:\n" in body["messages"][-1]["content"]:         # сравниваем только меню шкал, не второй запрос (D-264)
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        if body["messages"][0]["content"] != judge.SYSTEM:
            raise provider.ProviderError("отзыв здесь не нужен")
        return post(url, body)
    provider._post = send
    genre.read = lambda *_a, **_k: ([g for g in genres if g in genre.GENRES][:3], None)
    return pipeline.review(story, cfg=cfg, temperature=0.0)


def manifest():
    import yaml
    data = yaml.safe_load((ROOT / "concepts/fixtures/manifest.txt").read_text(encoding="utf-8"))
    return {Path(f["file"]).stem: f.get("genre") or [] for f in data["fixtures"]}


def opening(text, limit):
    """Начало длинного рассказа до конца абзаца: похоже на незаконченный черновик."""
    end = text.find("\n", limit)
    return text if end < 0 else text[:end].rstrip() + "\n"


def do_build(args):
    cfg, genres = variant(args.code), manifest()
    for f in map(Path, args.files):
        text, name = f.read_text(encoding="utf-8"), f.stem
        if args.start:
            text, name = opening(text, args.start), name + "-nachalo"
        asked = []

        def post(url, body):
            asked.append({"url": url, "body": body})
            raise Stop
        try:
            judged(cfg, text, genres.get(f.stem, []), post)
        except Stop:
            pass
        save(Path(args.work) / name / f"ask-{args.name}.json", asked[0])
        save(Path(args.work) / name / "story.json", {"text": text, "genres": genres.get(f.stem, [])})


def do_read(args):
    cfg = variant(args.code)
    from critic import judge
    check = judge._check_evidence
    for d in sorted(p for p in Path(args.out).iterdir() if p.is_dir() and (Path(args.work) / p.name / "story.json").exists()):
        story = load(Path(args.work) / d.name / "story.json")
        for kind in KINDS:
            rec, out = load(d / f"{kind}-{args.name}.json"), d / f"labels-{kind}-{args.name}.json"
            if rec and rec["thoughts"] and "depth" not in rec:
                end = decided_at(axes_of(load(Path(args.work) / d.name / f"ask-{args.name}.json")["body"]), rec["thoughts"])
                rec["depth"] = end and len(re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”', "", rec["thoughts"][:end]))
                save(d / f"{kind}-{args.name}.json", rec)
            if not rec or rec["status"] != "ok":
                continue
            lost = Counter()

            def counted(ax, facet, value, ev, plain):
                keep, real = check(ax, facet, value, ev, plain)
                if ev and not judge.quote_in_text(ev, plain):
                    lost["цитаты нет в рассказе"] += 1
                elif not keep:
                    lost["нет обязательной цитаты"] += 1
                return keep, real
            judge._check_evidence = counted
            try:
                res = judged(cfg, story["text"], story["genres"], lambda _u, _b: rec["data"])
            except Exception as e:
                save(out, {"broken": str(e)[:200]})
                continue
            save(out, {"labels": {f"{i['facet']}.{i['axis']}": [i["value"], i.get("evidence", "")] for i in res["consensus"]},
                       "main": sorted(f"{e['facet']}.{e['axis']}={e['value']}" for k in ("praise", "critique")
                                      for e in res["script"][f"{k}_significant"]), "lost": dict(lost)})


# --- вопросы модели ------------------------------------------------------------------------------------------------

class Tee:
    """Ответ сети, который запоминает раздумья, пока его читает provider._stream."""

    def __init__(self, response, thoughts):
        self.r, self.thoughts, self.headers = response, thoughts, response.headers

    def __enter__(self):
        self.r.__enter__()
        return self

    def __exit__(self, *e):
        return self.r.__exit__(*e)

    def read(self, *a):
        return self.r.read(*a)

    def __iter__(self):
        for line in self.r:
            try:
                delta = json.loads(line[5:])["choices"][0]["delta"]
                self.thoughts.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
            except (ValueError, KeyError, IndexError, TypeError):
                pass
            yield line


def axes_of(body):
    """Имена осей из меню; как у оси записано про цитату, зависит от варианта."""
    return re.findall(r"^  ([\w-]+)(?: \[[\w-]+\])? \([^()]*\): ", body["messages"][1]["content"], re.M)


def decided_at(axes, thoughts):
    """Где в раздумьях впервые названа последняя из осей («Inciting Incident» — тоже имя); None — названы не все."""
    found = [re.search(r"[\W_]{0,3}".join(re.split(r"[_-]", a)), thoughts, re.I) for a in axes]
    return max(m.start() for m in found) if found and all(found) else None


def do_run(args):
    sys.path.insert(0, str(ROOT))
    from critic import provider
    key = os.environ.get("REQUESTY_FREE_KEY")
    if not key:
        sys.exit("нет REQUESTY_FREE_KEY")
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    until, plain, mine, lock = time.time() + 3600 * args.hours, urllib.request.urlopen, threading.local(), threading.Lock()
    urllib.request.urlopen = lambda *a, **k: Tee(plain(*a, **k), mine.thoughts)
    names = args.names.split(",")
    probe, probes = (args.probe.split(":") + ["0"])[:2] if args.probe else ("", "0")
    stories = [d.name for d in sorted(Path(args.work).iterdir()) if (d / "story.json").exists()]
    stories.sort(key=lambda s: (s not in args.first.split(","), sum(map(ord, s)) * 7919 % 1009))   # вперемешку, но всегда одинаково
    left, count = iter(range(int(probes))), itertools.count(1)

    def ask(path, url, body, note):
        """Один ответ в файл: 429 пережидаем, сбой оставляем следующему запуску, круг не лечим."""
        if path.exists():
            return load(path)
        busy = fails = 0
        while time.time() < until:
            t0, mine.thoughts = time.monotonic(), []

            def tell(_s):
                if time.monotonic() - t0 > LONGEST:
                    raise TimeoutError(f"дольше {LONGEST} с")
            rec = {"at": time.time(), "busy": busy}
            try:
                rec.update(status="ok", data=provider._stream(url, headers, body, 600, tell))
            except provider.Circle as e:
                rec.update(status="circle", before=len(e.thoughts))
            except urllib.error.HTTPError as e:
                rec.update(status="error", why=f"HTTP {e.code}")
                if e.code == 429:
                    busy += 1
                    time.sleep(min(600, 15 * busy))
                    continue
            except Exception as e:
                rec.update(status="error", why=str(e)[:200] or type(e).__name__)
            rec.update(seconds=round(time.monotonic() - t0), thoughts="".join(mine.thoughts))
            with lock:
                print(time.strftime("%H:%M"), next(count), note, rec["status"], rec.get("why", ""), f"{rec['seconds']} с,",
                      f"раздумий {len(rec['thoughts'])}, отказов 429: {busy}", flush=True)
            if rec["status"] != "error":
                save(path, rec)
                return rec
            fails += 1
            if fails > 2:
                return None
        return None

    def job(j):
        story, n, name = j
        q, d = load(Path(args.work) / story / f"ask-{name}.json"), Path(args.out) / story
        rec = ask(d / f"judge{n}-{name}.json", q["url"], q["body"], f"{story} {name} №{n}")
        if n > 1:
            return
        if not rec:
            return
        ready = decided_at(axes_of(q["body"]), rec["thoughts"])
        if rec["status"] == "circle" and ready is not None:
            ask(d / f"finish-{name}.json", q["url"], provider.finishing(q["body"], rec["thoughts"][:rec["before"]]),
                f"{story} {name}, ответ по раздумьям:")
        elif rec["status"] == "ok" and name == probe and ready is not None:
            with lock:
                chosen = next(left, None) is not None
            cut = rec["thoughts"].find("\n", ready + 200)       # решена последняя ось — дальше не думаем
            if chosen and cut > 0:
                ask(d / f"probe-{name}.json", q["url"], provider.finishing(q["body"], rec["thoughts"][:cut]),
                    f"{story} {name}, проба ответа по раздумьям:")
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(job, itertools.product(stories, range(1, args.runs + 1), names)))


# --- таблицы -------------------------------------------------------------------------------------------------------

def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def num(x, pct=False):
    return "—" if x is None else f"{100 * x:.0f}%" if pct else f"{x:.0f}"


def table(head, rows):
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(map(str, r)) + " |")


def solid(labels):
    return {k: v[0] for k, v in labels["labels"].items() if v[0] not in ("unclear", "n/a")}


def same(a, b):
    a, b = solid(a), solid(b)
    keys = set(a) & set(b)
    return sum(a[k] == b[k] for k in keys) / len(keys) if keys else None


def overlap(a, b):
    a, b = set(a["main"]), set(b["main"])
    return len(a & b) / len(a | b) if a | b else 1.0


def do_report(args):
    names, stories = args.names.split(","), sorted(p for p in Path(args.out).iterdir() if p.is_dir())
    rec = {(d.name, n, k): load(d / f"{k}-{n}.json") for d in stories for n in names for k in KINDS}
    got = {(d.name, n, k): x for d in stories for n in names for k in KINDS
           for x in [load(d / f"labels-{k}-{n}.json")] if x and "labels" in x}
    whole = [d.name for d in stories if all(rec[d.name, n, "judge1"] for n in names)]
    quoted = lambda x: sum(bool(v[1]) for v in x["labels"].values())      # noqa: E731
    print(f"# Варианты промпта судьи, температура 0\n\nОтветов: {sum(bool(r) for r in rec.values())}. "
          f"Рассказов, где ответили все варианты: {len(whole)}; сводка — только по ним.\n")

    def row(n):
        rs = [rec[s, n, k] for s in whole for k in KINDS[:2] if rec[s, n, k]]
        ok = [r for r in rs if r["status"] == "ok"]
        ls = [got[s, n, k] for s in whole for k in KINDS[:2] if (s, n, k) in got]
        lost = sum((Counter(x["lost"]) for x in ls), Counter())
        stuck = sum(any((rec[s, n, k] or {}).get("status") == "circle" for k in KINDS[:2]) for s in whole)
        twins = [(got[s, n, "judge1"], got[s, n, "judge2"]) for s in whole if (s, n, "judge1") in got and (s, n, "judge2") in got]
        return [n, len(rs), sum(r["status"] == "circle" for r in rs), stuck, len(ok) - len(ls),
                num(mean(r["seconds"] for r in ok)), num(mean(len(r["thoughts"]) for r in ok)),
                num(mean(r.get("depth") for r in rs)), num(mean(len(solid(x)) for x in ls)), num(mean(map(quoted, ls))),
                *(f"{lost[k] / max(1, len(ls)):.1f}" for k in ("цитаты нет в рассказе", "нет обязательной цитаты")),
                num(mean(len(x["main"]) for x in ls)), num(mean(same(*p) for p in twins), True)]
    table(("вариант", "ответов", "кругов", "рассказов с кругом", "не разобрано", "секунд", "раздумий, зн.",
           "первый проход без цитат, зн.", "ярлыков по делу", "с цитатой", "выдумано цитат", "без нужной цитаты", "важных находок",
           "прогоны совпали"), map(row, names))
    print("\n## Согласие вариантов на одних и тех же рассказах\n")
    first = lambda s, n: got.get((s, n, "judge1"))      # noqa: E731
    pairs = {(a, b): [(first(s, a), first(s, b)) for s in whole if first(s, a) and first(s, b)]
             for a, b in itertools.combinations(names, 2)}
    table(("пара", "рассказов", "ярлыки", "важные находки"),
          ([f"{a} и {b}", len(p), num(mean(same(*x) for x in p), True), num(mean(overlap(*x) for x in p), True)]
           for (a, b), p in pairs.items()))
    print("\n## Что сдвинулось относительно первого варианта\n\nОси, где значение менялось чаще всего.\n")
    for (a, b), ps in pairs.items():
        if a == names[0]:
            moved = Counter(f"{k}: {x} → {y}" for p, q in ps for k, x in solid(p).items()
                            for y in [solid(q).get(k)] if y and x != y)
            print(f"- {b}: " + "; ".join(f"{m} ({c})" for m, c in moved.most_common(12)))
    print("\n## Ответ по готовым раздумьям\n")
    rows = []
    for kind, title in (("finish", "после круга"), ("probe", "проба без круга")):
        for n in names:
            xs = [d.name for d in stories if rec[d.name, n, kind]]
            ls = [got[s, n, kind] for s in xs if (s, n, kind) in got]
            near = [(got[s, n, kind], first(s, m)) for s in xs for m in names
                    if (s, n, kind) in got and first(s, m) and (kind == "finish" or m == n)]
            if xs:
                rows.append([f"{n}, {title}", len(xs), sum(rec[s, n, kind]["status"] == "ok" for s in xs),
                             num(mean(rec[s, n, kind]["seconds"] for s in xs)), num(mean(len(solid(x)) for x in ls)),
                             num(mean(map(quoted, ls))), num(mean(same(*p) for p in near), True),
                             num(mean(overlap(*p) for p in near), True)])
    table(("вариант", "раз", "ответов", "секунд", "ярлыков по делу", "с цитатой", "совпало с обычными", "важные находки"), rows)
    print("\n## По рассказам\n\nСекунд / раздумий, тыс. зн. / ярлыков по делу / с цитатой; второй прогон — если отличается.\n")

    def cell(s, n, k):
        r, x = rec[s, n, k], got.get((s, n, k))
        if not r:
            return ""
        if r["status"] == "circle":
            return f"круг, {r['seconds']} с"
        return f"{r['seconds']} / {len(r['thoughts']) / 1000:.0f} / " + (f"{len(solid(x))} / {quoted(x)}" if x else "не разобран")

    def both(s, n):
        a, b = (rec[s, n, k] for k in KINDS[:2])
        twin = a and b and a["status"] == b["status"] and a["thoughts"][:5000] == b["thoughts"][:5000]
        return cell(s, n, "judge1") + ("" if twin or not b else "; " + cell(s, n, "judge2"))
    table(("рассказ", *names), ([d.name.split("_", 1)[-1], *(both(d.name, n) for n in names)] for d in stories))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["build", "run", "read", "report"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", help="рабочая папка: запросы и тексты рассказов")
    ap.add_argument("--code", default=str(ROOT))
    ap.add_argument("--name")
    ap.add_argument("--names", default="")
    ap.add_argument("--start", type=int, default=0, help="взять только начало рассказа, столько знаков")
    ap.add_argument("--first", default="", help="рассказы, с которых начать, через запятую")
    ap.add_argument("--probe", default="", help="вариант:сколько — пробы ответа по раздумьям без круга")
    ap.add_argument("--hours", type=float, default=5.5)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--runs", type=int, default=2, help="прогонов на рассказ и вариант")
    args = ap.parse_args()
    {"build": do_build, "run": do_run, "read": do_read, "report": do_report}[args.what](args)


if __name__ == "__main__":
    main()
