# -*- coding: utf-8 -*-
"""CLI: локальный анализ и (с --llm) полный отзыв.

Запуск:
    python -m critic <файл> [--lang ru] [--json]
    python -m critic <файл> --llm           # + судья/голос через requesty
"""

import argparse
import json
import sys
from pathlib import Path

from . import analyzer, config, forms, lang as langmod, normalize, reader
from .address import you
from .knowledge import load_concepts
from .selector import select


def _local_report(path, code, h, a, form, sel):
    lines = ["=" * 68,
             f"Writing Critic — локальный анализ: {Path(path).name}",
             "=" * 68,
             f"язык: {code}   content_hash: {h[:16]}…",
             f"форма: {form['scale']}   жанр: {', '.join(form['genre'])}",
             f"слов: {a['word_count']}  предложений: {a['sentences']}  "
             f"абзацев: {a['paragraphs']}  доля диалога: {a['dialogue_ratio']}",
             f"ср. длина предложения: {a['sentence_mean']} (σ {a['sentence_std']})",
             f"POV: {a['pov']}   время: {a['tense']}"]
    if a["tension_peak"]:
        lines.append(f"прокси-пик напряжения: абзац #{a['tension_peak']['index']} "
                     f"(Q{a['tension_peak']['quartile']})")
    for label, key in [("повторы", "repeats"), ("слова-паразиты", "crutch"), ("штампы", "cliche")]:
        if a[key]:
            lines.append(f"{label}: " + ", ".join(f"{w}×{c}" for w, c in a[key][:8]))
    lines += ["", f"концепций отобрано: {sum(len(v) for v in sel.values())} "
              f"по {len(sel)} facet'ам"]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="critic", description="Writing Critic")
    ap.add_argument("path", help="файл с рассказом")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--llm", action="store_true", help="полный отзыв (судья+голос)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    cfg = config.load_config()
    code = args.lang or config.provider_conf(cfg)["language"]
    try:
        text = reader.read(Path(args.path).read_bytes())
    except (OSError, reader.ReadError) as e:
        print(you(f"Не удалось прочитать файл: {e}", config.load_user(cfg)), file=sys.stderr)
        return 2

    if args.llm:
        from . import pipeline
        from .provider import ProviderError
        try:
            res = pipeline.review(text, cfg=cfg, use_llm=True)
        except ProviderError as e:
            print(you(f"Ошибка провайдера: {e}", config.load_user(cfg)), file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({k: v for k, v in res.items() if k != "selected"},
                             ensure_ascii=False, indent=2))
        else:
            print(res["review"])
            print(f"\n[голосование: прогонов {res['vote']['runs']}"
                  f"{' (достигнут максимум!)' if res['vote']['maxed'] else ''}]")
        return 0

    lp = langmod.load(code)
    h = normalize.content_hash(text)
    a = analyzer.analyze(text, lp)
    form = forms.classify(analyzer.form_clues(a))
    sel = select(load_concepts(), form)
    if args.json:
        print(json.dumps({"hash": h, "form": form, "analysis": a, "selected": sel},
                         ensure_ascii=False, indent=2))
    else:
        print(_local_report(args.path, code, h, a, form, sel))
    return 0


if __name__ == "__main__":
    sys.exit(main())
