#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
calibrate_labels.py — прогон судьи по эталонам для калибровки concepts/labels.txt.

Печатает ярлыки судьи (facet.axis=value, уверенность, улика) и ожидаемые из манифеста.
Один прогон на файл (для экономии вызовов). Запуск:
    .venv/bin/python tools/calibrate_labels.py <file1> <file2> ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yaml  # noqa: E402

from critic import analyzer, config, forms, judge, normalize  # noqa: E402
from critic import lang as langmod  # noqa: E402
from critic import provider as prov  # noqa: E402
from critic import verdict  # noqa: E402
from critic.knowledge import (examples_for, load_concepts, load_examples,  # noqa: E402
                              load_examples_local, load_labels, load_rubric,
                              preferred_folders)
from critic.selector import select  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def expected_map(path):
    man = yaml.safe_load(open(os.path.join(ROOT, "concepts", "fixtures", "manifest.txt"),
                              encoding="utf-8"))
    for f in man["fixtures"]:
        full = os.path.join(ROOT, "concepts", "fixtures", f["file"])
        if os.path.abspath(full) == os.path.abspath(path):
            return f.get("expected", {}) or {}
    return {}


def main():
    files = sys.argv[1:]
    if not files:
        sys.exit("укажите файлы-эталоны")
    cfg = config.load_config()
    pc = config.provider_conf(cfg)
    p = prov.Provider(pc["base_url"], config.load_api_key(cfg))
    labels = load_labels()
    concepts = load_concepts()
    lp = langmod.load(pc["language"])
    entries = list((load_examples() or {}).get("examples", [])) \
        + list((load_examples_local() or {}).get("examples", []))
    pref = preferred_folders()

    for f in files:
        text = normalize.normalize(open(f, encoding="utf-8").read())
        a = analyzer.analyze(text, lp)
        form = forms.classify(analyzer.form_clues(a))
        facets = sorted(set(select(concepts, form)) & set(labels["facets"]))
        fs = judge.few_shot_text(examples_for(entries, concepts, facets,
                                              limit=int(pc["params"].get("few_shot_limit", 6)),
                                              preferred=pref))
        print("=" * 70)
        print(f"{os.path.basename(f)}  | форма: {form['scale']} | facet'ов: {len(facets)}")
        print("ожидаемое:", expected_map(f))
        try:
            items = judge.judge_once(p, pc["models"]["judge"], labels, facets, text,
                                     temperature=0.0, norm_text=text, few_shot=fs)
        except Exception as e:
            print("ОШИБКА судьи:", e)
            continue
        for it in items:
            ev = f'  «{it["evidence"][:40]}»' if it.get("evidence") else ""
            print(f"  {it['facet']}.{it['axis']} = {it['value']}  [{it['confidence']}]{ev}")
        # пороги значимости (verdict)
        rub = load_rubric()
        script = verdict.build(items, labels, rub, local=a)
        print(f"  --- значимость (порог {rub.get('abbreviation',{}).get('significance_threshold')}) ---")
        for grp in ("praise_significant", "praise_minor",
                    "critique_significant", "critique_minor"):
            for e in script[grp]:
                print(f"    {grp}: {e['facet']}.{e['axis']}={e['value']} sev={e['severity']}")


if __name__ == "__main__":
    main()
