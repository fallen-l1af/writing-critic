#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stability_report.py — насколько устойчив судья: N прогонов на эталонах → согласие по осям.

Помогает найти «дрожащие» оси (низкое согласие между прогонами) и точечно уточнить их
определения в concepts/labels.txt (D-190). Запуск:
    .venv/bin/python tools/stability_report.py [--runs 3] [file1 file2 ...]
Без файлов берёт эталоны из concepts/fixtures/manifest.txt.
"""

import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yaml  # noqa: E402

from critic import config, genre, judge, pipeline, structures  # noqa: E402
from critic import provider as prov  # noqa: E402
from critic.knowledge import (examples_for, load_examples, load_examples_local,  # noqa: E402
                              preferred_folders)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fixtures():
    man = yaml.safe_load(open(os.path.join(ROOT, "concepts", "fixtures", "manifest.txt"),
                              encoding="utf-8"))
    return [os.path.join(ROOT, "concepts", "fixtures", f["file"]) for f in man["fixtures"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--threshold", type=float, default=0.99,
                    help="печатать оси с согласием ниже порога")
    args = ap.parse_args()

    cfg = config.load_config()
    pc = config.provider_conf(cfg)
    params = pc.get("params", {})
    p = prov.Provider(pc["base_url"], config.load_api_key(cfg),
                      timeout=params.get("llm_timeout", 90), retries=params.get("llm_retries", 1))
    jm = pc["models"].get("judge") or pc["models"].get("voice")
    entries = list((load_examples() or {}).get("examples", [])) \
        + list((load_examples_local() or {}).get("examples", []))

    for path in (args.files or fixtures()):
        text = open(path, encoding="utf-8").read()
        ctx = pipeline.local_context(text, cfg=cfg)
        try:
            g = genre.detect(p, pc["models"].get("chat") or jm, ctx["norm"])
            if g:
                ctx["form"]["genre"] = g
        except Exception:
            pass
        fl = pipeline.few_shot_limit(params, len(ctx.get("facets") or []))
        fs = judge.few_shot_text(examples_for(entries, ctx["concepts"], ctx["facets"],
                                              limit=fl, preferred=preferred_folders()))
        ap_structs = structures.applicable(ctx["labels"], ctx["concepts"], ctx["form"])
        genres = [g for g in (ctx["form"].get("genre") or []) if g and g != "unclear"]
        groups = ap_structs + structures.active_genres(ctx["labels"], genres)
        sigs, fits = [], []
        for _ in range(max(1, args.runs)):
            items = judge.judge_once(p, jm, ctx["labels"], ctx["facets"], ctx["norm"],
                                     temperature=0.0, norm_text=ctx["norm"], few_shot=fs,
                                     active_groups=groups)
            sig = {(i["facet"], i["axis"]): i["value"] for i in items}
            sigs.append(sig)
            fits.append(tuple(sorted(structures.active(structures.fit_map(ctx["labels"], sig)))))
        print(f"\n=== {os.path.basename(path)}  (прогонов: {args.runs}) ===")
        wob = []
        for k in sorted(set().union(*sigs) if sigs else set()):
            dist = Counter(s.get(k, "(нет)") for s in sigs)     # «(нет)» = ось не вернулась или улика не прошла (D-210)
            share = dist.most_common(1)[0][1] / len(sigs)
            if share < args.threshold:
                wob.append((share, k, dist.most_common()))
        wob.sort()
        for share, k, dist in wob[:25]:
            print(f"  {share:4.0%}  {k[0]}.{k[1]}  {dist}")
        if not wob:
            print("  все оси согласованы")
        uniq = sorted(set(fits))
        print(f"  активные каркасы по прогонам: {uniq}")


if __name__ == "__main__":
    main()
