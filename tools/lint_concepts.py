#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lint_concepts.py — линтер базы знаний (concepts.txt, labels.txt, rubric.txt).

Проверяет (см. docs/CONVENTIONS.md §7, DECISIONS D-38):
  errors:
    - YAML парсится;
    - все значения тегов ∈ tag_dictionary;
    - id уникальны; see_also без битых ссылок;
    - обязательные поля у концепций;
    - meta.count == число концепций;
    - каждый LLM-facet (detect=llm/hybrid) имеет оси в labels.txt;
    - facet'ы labels.txt ∈ словарю facet'ов;
    - значения polarity в labels ∈ values оси;
    - praise.big/small ⊂ polarity.ok и не пересекаются (D-217);
    - у каждого значения polarity.bad есть чем пояснить совет: почему важно и что сделать (D-215);
    - каждую концепцию кто-то проверяет: labels, checks, код или голос; excuses ссылаются на настоящие оси (D-264);
    - у каждого слабого места критика есть тема и слова для отзыва (voice.txt);
    - цитаты голоса (quotes.txt) — дословные, с осями из labels.txt;
    - термины guide_terms.txt ведут на существующие статьи методички, без повторов;
    - facet_families в rubric: ключи ∈ facet'ам словаря, семейства ∈ family.
  warnings:
    - yaml-only наблюдения (неточные ссылки и т.п.)
Выход: 0 — чисто, 1 — есть ошибки.
"""

import os
import sys

try:
    import yaml
except ImportError:
    sys.exit("Нужен pyyaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = os.path.join(ROOT, "concepts")
sys.path.insert(0, ROOT)
from critic import guide as _guide  # noqa: E402


def load(name):
    with open(os.path.join(C, name), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _same_title(said, title):
    """Названия совпадают с точностью до окончаний: «Вкусе мяса» — это «Вкус мяса»."""
    a, b = said.split(), title.split()
    return len(a) == len(b) and all(
        x[:max(2, min(len(x), len(y)) - 2)] == y[:max(2, min(len(x), len(y)) - 2)] for x, y in zip(a, b))


def main():
    errors, warnings = [], []
    concepts = load("concepts.txt")
    td = concepts["tag_dictionary"]
    rows = concepts["concepts"]

    # --- концепции: теги
    for c in rows:
        cid = c.get("id", "?")
        for pair in str(c.get("tags", "")).split(";"):
            pair = pair.strip()
            if not pair:
                continue
            if "=" not in pair:
                errors.append(f"{cid}: плохой тег «{pair}»")
                continue
            k, v = pair.split("=", 1)
            k = k.strip()
            if k not in td:
                errors.append(f"{cid}: неизвестная ось тега «{k}»")
                continue
            for one in v.split(","):
                if one.strip() not in td[k]:
                    errors.append(f"{cid}: значение «{one.strip()}» не в словаре оси {k}")

    # --- id и обязательные поля
    ids = [c.get("id") for c in rows]
    for dup in {i for i in ids if ids.count(i) > 1}:
        errors.append(f"дублирующийся id: {dup}")
    allids = set(ids)
    req = ["id", "name", "tags", "essence", "apply", "verdict"]
    for c in rows:
        miss = [r for r in req if not c.get(r)]
        if miss:
            errors.append(f"{c.get('id')}: нет обязательных полей {miss}")
        for ref in [x.strip() for x in str(c.get("see_also", "")).split(",") if x.strip()]:
            if ref not in allids:
                errors.append(f"{c.get('id')}: битая ссылка see_also → {ref}")

    # --- meta.count
    if concepts.get("meta", {}).get("count") != len(rows):
        warnings.append(f"meta.count={concepts.get('meta', {}).get('count')} "
                        f"≠ числа концепций {len(rows)}")

    # --- LLM-facet'ы должны иметь меню
    def detects(c):
        for pair in str(c.get("tags", "")).split(";"):
            if pair.strip().startswith("detect="):
                return pair.split("=", 1)[1].strip().split(",")
        return []
    llm_facets, local_facets = set(), set()
    for c in rows:
        for pair in str(c.get("tags", "")).split(";"):
            if pair.strip().startswith("facet="):
                fs = pair.split("=", 1)[1].strip().split(",")
        d = detects(c)
        for f in fs:
            (llm_facets if any(x in ("llm", "hybrid") for x in d) else local_facets).add(f)

    labels = load("labels.txt")
    lab_facets = set(labels.get("facets", {}).keys())
    no_menu = set(labels.get("local_facets", {}).keys()) | {"branching"}
    for f in sorted(llm_facets - no_menu):
        if f not in lab_facets:
            errors.append(f"LLM-facet «{f}» есть в concepts.txt, но нет осей в labels.txt (D-38)")
    for f in sorted(lab_facets - set(td["facet"])):
        errors.append(f"labels.txt: facet «{f}» отсутствует в словаре concepts.txt")
    for f in sorted(lab_facets & no_menu):
        warnings.append(f"labels.txt: facet «{f}» помечен как local/branching — меню не нужно?")

    # --- polarity ∈ values
    for fname, fdata in labels.get("facets", {}).items():
        for ax in fdata.get("axes", []):
            vals = set(ax.get("values", []))
            for pk in ("ok", "bad"):
                for v in ax.get("polarity", {}).get(pk, []):
                    if v not in vals:
                        errors.append(f"labels:{fname}.{ax.get('id')}: polarity.{pk} «{v}» не в values")
        crit = [g.get("axes", []) if isinstance(g, dict) else g for g in (fdata.get("criteria") or {}).values()]
        for ax in sum(crit, fdata.get("axes", [])):
            for v in ax.get("absence", []):
                if v not in ax.get("values", []):
                    errors.append(f"labels:{fname}.{ax.get('id')}: absence «{v}» не в values")

    # --- praise: big/small — из polarity.ok (D-217)
    for fname, fdata in labels.get("facets", {}).items():
        crit = [g.get("axes", []) if isinstance(g, dict) else g for g in (fdata.get("criteria") or {}).values()]
        for ax in sum(crit, fdata.get("axes", [])):
            size, ok = ax.get("praise") or {}, ax.get("polarity", {}).get("ok", [])
            big, small = size.get("big") or [], size.get("small") or []
            for v in big + small:
                if v not in ok:
                    errors.append(f"labels:{fname}.{ax.get('id')}: praise «{v}» не в polarity.ok")
            if set(size) - {"big", "small"} or set(big) & set(small):
                errors.append(f"labels:{fname}.{ax.get('id')}: praise — только big и small, без пересечений")

    # --- advice: каждое замечание можно объяснить (D-215)
    by_id = {c["id"]: c for c in rows}
    for fname, fdata in labels.get("facets", {}).items():
        crit = [g.get("axes", []) if isinstance(g, dict) else g for g in (fdata.get("criteria") or {}).values()]
        for ax in sum(crit, fdata.get("axes", [])):
            bad, adv = ax.get("polarity", {}).get("bad", []), ax.get("advice") or {}
            where = f"labels:{fname}.{ax.get('id')}"
            for k in set(adv) - {"why", "fix"}:
                errors.append(f"{where}: advice.{k} — допустимы только why и fix")
            base = by_id.get(next(iter(ax.get("concepts") or []), None)) or {}
            for k, field in (("why", "essence"), ("fix", "prescription")):
                v = adv.get(k) or base.get(field)
                if isinstance(v, dict) and set(v) != set(bad):
                    errors.append(f"{where}: advice.{k} — ключи должны совпадать с polarity.bad")
                elif bad and not v:
                    errors.append(f"{where}: замечание нечем объяснить — нет advice.{k} и {field}")

    # --- checks.txt и intent.txt: второй запрос судье (D-264)
    checks, intent = load("checks.txt"), load("intent.txt")
    axes = {ax["id"]: ax for fd in labels["facets"].values()
            for ax in sum([g.get("axes", []) if isinstance(g, dict) else g for g in (fd.get("criteria") or {}).values()],
                          (fd.get("axes") or []) + (fd.get("fit") or []))}
    where = {"labels": [c for ax in axes.values() for c in ax.get("concepts") or []], "checks": list(checks["checks"]),
             "scales": [c for s in checks["scales"].values() for c in s["concepts"]],
             "counted": checks["counted"], "voice": checks["voice"]}
    for name, cids in where.items():
        for cid in sorted(set(cids) - allids):
            errors.append(f"checks:{name}: нет концепции {cid}")
    for cid in sorted(allids - set(sum(where.values(), []))):
        errors.append(f"checks: концепцию {cid} не проверяет никто: ни labels, ни checks, ни код, ни голос")
    for cid in checks["checks"]:
        for field in ("essence", "prescription"):
            if not (by_id.get(cid) or {}).get(field):
                errors.append(f"checks:{cid}: замечание нечем объяснить — нет {field}")
    scales = {**checks["scales"], **{p["id"]: p for p in intent["parts"] if p.get("bad")}}
    for name, s in scales.items():
        if name in axes:
            errors.append(f"checks:{name}: такая ось уже есть в labels.txt")
        for v in sum((s.get(k) or [] for k in ("bad", "ok", "absence")), []) + sum((s.get("praise") or {}).values(), []):
            if v not in s["values"]:
                errors.append(f"checks:{name}: «{v}» не в values")
        axes[name] = {"values": s["values"], "polarity": {"bad": s.get("bad") or []}}
    parts = {p["id"]: p["values"] for p in intent["parts"]}
    flat = lambda vs: {("yes" if v else "no") if isinstance(v, bool) else v for v in vs}      # noqa: E731
    for key, table in intent["excuses"].items():
        part, _, value = key.partition("=")
        if value not in parts.get(part, ()):
            errors.append(f"intent: excuses.{key} — нет такой части или ответа")
        for ax, vs in table.items():
            for v in flat(vs) - flat((axes.get(ax) or {}).get("values") or []):
                errors.append(f"intent: excuses.{key}: у оси «{ax}» нет значения «{v}»")

    # --- voice.txt: у каждой находки критика есть тема и слова (critic/focus.py)
    voice = load("voice.txt")
    menu = {name: (flat(ax.get("polarity", {}).get("bad") or []), flat(ax.get("polarity", {}).get("ok") or [])) for name, ax in axes.items()}
    menu.update({name: (flat(s.get("bad") or []), flat(s.get("ok") or [])) for name, s in scales.items()})
    menu.update({cid: ({"weak"}, {"good"}) for cid in checks["checks"]})
    menu.update({name: ({"*"}, set()) for name in ("repeats", "crutch", "cliche", "filters", "adverbs", "nominals")})
    homes = [ax for t in voice["themes"].values() for ax in t["axes"]]
    for ax in sorted({a for a in homes if homes.count(a) > 1}):
        errors.append(f"voice: ось «{ax}» в двух темах")
    for ax in sorted(set(homes) ^ set(voice["words"])):
        errors.append(f"voice: у «{ax}» есть только тема или только слова")
    for ax, (bad, _ok) in menu.items():
        w = voice["words"].get(ax) or {}
        said = w.get("bad")
        lost = bad - set(flat(said)) if isinstance(said, dict) else bad if not said else set()
        if lost:
            errors.append(f"voice: {ax} — замечание нечем назвать: {', '.join(sorted(lost))}")
        if bad and not w.get("ask"):
            errors.append(f"voice: {ax} — нет ask")
    for part, vs in parts.items():
        if part != "finished" and set(vs) != set(voice["guess"].get(part) or {}):
            errors.append(f"voice: guess.{part} — не все ответы замысла названы словами Поли")
    answers = {p["id"]: set(p["values"]) for p in intent["parts"]}
    for key, a in voice["agreed"].items():
        part, _, value = key.partition("=")
        if value not in answers.get(part, ()) or not set(a["found"]) <= set(homes):
            errors.append(f"voice: agreed.{key} — нет такого ответа или находки")
    for a in voice["against"]:
        for part, vs in a["said"].items():
            if not set(vs) <= answers.get(part, set()):
                errors.append(f"voice: against — в intent.txt нет ответа {part}={vs}")
        for ax, vs in a["found"].items():
            if not flat(vs) <= flat((axes.get(ax) or {}).get("values") or []):
                errors.append(f"voice: against — в меню нет {ax}={vs}")
    for kind in ("task", "intent", "strong", "weak", "edits", "keep", "other"):
        if len(set(voice["openers"].get(kind) or [])) < 3:
            errors.append(f"voice: openers.{kind} — нужно хотя бы три разных начала")
    for r in voice["grow"]:
        bad, ok = menu.get(r["axis"], (set(), set()))
        if r["value"] not in flat((({**axes, **scales}).get(r["axis"]) or {}).get("values") or []) - bad - ok:
            errors.append(f"voice: grow — у «{r['axis']}» нет нейтрального ответа «{r['value']}»")
        said = (voice["words"].get(r["axis"]) or {})
        if not said.get("ask") or not (said["bad"].get(r["value"]) if isinstance(said.get("bad"), dict) else said.get("bad")) or r["article"] not in allids:
            errors.append(f"voice: grow — {r['axis']}: нужны слова, ask и существующая статья")
    for group in voice["once"]:
        for ax in sorted(set(group) - set(menu)):
            errors.append(f"voice: once — нет оси «{ax}»")
    for ax in sorted(set(voice["visible"]) - set(menu)):
        errors.append(f"voice: visible — нет оси «{ax}»")
    facts = voice["facts"]
    for ax in sorted(set(facts) - set(axes) - set(scales) - {"like"}):
        errors.append(f"voice: facts — нет оси «{ax}»")
    for ax, d in {**axes, **scales}.items():                                  # нейтральный ответ тоже надо назвать: его обсуждают в разговоре
        bad, ok = menu.get(ax, (set(), set()))
        calm = flat(d.get("values") or []) - bad - ok - {"unclear", "n/a"}
        known, good = facts.get(ax), (voice["words"].get(ax) or {}).get("good")
        if isinstance(known, dict) and not good:
            calm -= set(known)
        elif known or isinstance(good, str) and good:
            calm = set()
        if calm - {"standard", "universal"}:
            errors.append(f"voice: facts — {ax}: нечем назвать {', '.join(sorted(calm))}")
    for ax in sorted(set(homes) - set(menu)):
        errors.append(f"voice: нет оси «{ax}»")
    named = {"careful": voice["careful"], "usual": voice["usual"], "defend": voice["defend"], "needed": voice["needed"], "urgent": voice["urgent"], "cancels": voice["cancels"],
             "advice": [ax for a in voice["advice"] for ax in a["when"]], "disputes": [ax for d in voice["disputes"] for ax in d["praise"]]}
    for where_, names in named.items():
        for ax in sorted(set(names) - set(homes)):
            errors.append(f"voice: {where_} — нет оси «{ax}»")
    for t in sorted({t for ts in [*voice["serve"].values(), *voice["cancels"].values()] for t in ts} - set(voice["themes"])):
        errors.append(f"voice: нет темы «{t}»")
    answers = [tuple(k.split("=")) for k in voice["serve"]] + [(p, v) for d in voice["disputes"] for p, vs in d["guess"].items()
                                                              for v in [*vs, d["instead"]]]
    for part, value in answers:
        if value not in parts.get(part, ()):
            errors.append(f"voice: у замысла нет ответа {part}={value}")
    for d in voice["disputes"] + voice["advice"]:
        for ax, vs in (d.get("praise") or d.get("when")).items():
            for v in (flat(vs) if vs != "any" else set()) - set().union(*menu.get(ax, ())):
                errors.append(f"voice: у оси «{ax}» нет значения «{v}»")
    answers = {why for why, table in intent["excuses"].items() if set(table) & set(voice["defend"]) and why.split("=")[0] != "finished"}
    for why in sorted(answers ^ set(voice["because"])):
        errors.append(f"voice: because и excuses расходятся: {why}")
    for cid in sorted({a["id"] for a in voice["advice"]} - set(checks["voice"])):
        errors.append(f"voice: совет {cid} не отдан голосу в checks.txt")

    # --- rubric facet_families
    rubric = load("rubric.txt")
    for f, fams in rubric.get("facet_families", {}).items():
        if f not in td["facet"]:
            warnings.append(f"rubric.facet_families: неизвестный facet «{f}»")
        for fam in fams:
            if fam not in td["family"]:
                warnings.append(f"rubric.facet_families[{f}]: семейство «{fam}» нет в словаре")

    # --- examples.txt (реестр примеров)
    import re as _re
    EX = os.path.join(C, "examples.txt")
    if os.path.exists(EX):
        ex = yaml.safe_load(open(EX, encoding="utf-8"))
        fx_dir = os.path.join(C, "fixtures")
        for e in ex.get("examples", []):
            eid = e.get("id", "?")
            cid = e.get("concept")
            if cid not in allids:
                errors.append(f"examples:{eid}: concept «{cid}» не найден в concepts.txt")
            if e.get("kind") not in ("example", "counterexample"):
                errors.append(f"examples:{eid}: kind должен быть example|counterexample")
            fpath = os.path.join(fx_dir, e.get("fixture", ""))
            if not os.path.exists(fpath):
                errors.append(f"examples:{eid}: fixture не найден: {e.get('fixture')}")
            elif e.get("quote"):
                txt = _re.sub(r"\s+", " ", open(fpath, encoding="utf-8").read())
                q = _re.sub(r"\s+", " ", e["quote"]).strip()
                if q not in txt:
                    errors.append(f"examples:{eid}: цитата не найдена в {e.get('fixture')}")
            ctags = {c["id"]: c.get("tags", "") for c in rows}.get(cid, "")
            if e.get("kind") == "counterexample" and "counterexample_need=high" not in ctags:
                warnings.append(f"examples:{eid}: контрпример, но у {cid} нет counterexample_need=high")
            lab = e.get("label")
            if lab:
                for ax in labels.get("facets", {}).get(lab.get("facet"), {}).get("axes", []):
                    if ax["id"] == lab.get("axis") and lab.get("value") not in ax["values"]:
                        errors.append(f"examples:{eid}: label value «{lab.get('value')}» "
                                      f"не в меню {lab.get('facet')}.{lab.get('axis')}")
                if lab.get("facet") not in labels.get("facets", {}):
                    errors.append(f"examples:{eid}: label facet «{lab.get('facet')}» нет в labels.txt")
    else:
        warnings.append("examples.txt отсутствует")

    # --- examples_local.txt (иллюстрации из купленных работ; только если файл есть)
    EXL = os.path.join(C, "examples_local.txt")
    if os.path.exists(EXL):
        exl = yaml.safe_load(open(EXL, encoding="utf-8")) or {}
        for e in exl.get("examples", []):
            eid = e.get("id", "?")
            if e.get("concept") not in allids:
                errors.append(f"examples_local:{eid}: concept «{e.get('concept')}» не найден")
            if e.get("kind") not in ("example", "counterexample"):
                errors.append(f"examples_local:{eid}: kind должен быть example|counterexample")
            fp = os.path.join(fx_dir, e.get("fixture", ""))
            if not os.path.exists(fp):
                warnings.append(f"examples_local:{eid}: fixture локально отсутствует "
                                f"({e.get('fixture')}) — проверить вручную")
            lab = e.get("label")
            if lab and lab.get("facet") in labels.get("facets", {}):
                for ax in labels["facets"][lab["facet"]].get("axes", []):
                    if ax["id"] == lab.get("axis") and lab.get("value") not in ax["values"]:
                        errors.append(f"examples_local:{eid}: label value «{lab.get('value')}» "
                                      f"не в меню {lab['facet']}.{lab.get('axis')}")

    # --- quotes: в quotes.txt и examples_local.txt (литературные цитаты для голоса, D-208/D-211)
    sys.path.insert(0, ROOT)
    from critic.knowledge import load_labels
    from critic.quotes import LEN_MAX, LEN_MIN, ok_values
    ok_axes = {".".join(k) for k in ok_values(load_labels())}
    fixtures = {f.get("file") for f in
                yaml.safe_load(open(os.path.join(C, "fixtures", "manifest.txt"),
                                    encoding="utf-8")).get("fixtures", [])}
    qids = set()
    for fn in ("quotes.txt", "examples_local.txt"):
        fq = os.path.join(C, fn)
        if not os.path.exists(fq):
            continue
        for e in (yaml.safe_load(open(fq, encoding="utf-8")) or {}).get("quotes") or []:
            qid = f"{fn}:{e.get('id', '?')}"
            if qid in qids:
                errors.append(f"{qid}: id повторяется")
            qids.add(qid)
            q = _re.sub(r"\s+", " ", e.get("quote") or "").strip()
            if not LEN_MIN <= len(q) <= LEN_MAX:
                errors.append(f"{qid}: длина цитаты {len(q)} вне {LEN_MIN}–{LEN_MAX}")
            if not e.get("why"):
                errors.append(f"{qid}: нет поля why")
            for ax in e.get("shows") or [None]:
                if ax not in ok_axes:
                    errors.append(f"{qid}: ось «{ax}» не найдена в labels.txt или без polarity.ok")
            fx = e.get("fixture") or ""
            fpath = os.path.join(C, "fixtures", fx)
            if not os.path.isfile(fpath):
                (warnings if fn == "examples_local.txt" else errors).append(
                    f"{qid}: fixture не найден: {fx}")
            elif q not in _re.sub(r"\s+", " ", open(fpath, encoding="utf-8").read()):
                errors.append(f"{qid}: цитата не найдена дословно в {fx}")
            if fn == "quotes.txt" and fx not in fixtures:
                errors.append(f"{qid}: {fx} нет в manifest.txt (нужны автор и название)")

    # --- literature.txt: каждый рассказ записан, covers включает концепции примеров (D-247)
    covers = {f"{a.get('folder')}/{w['file']}": set(w.get("covers") or [])
              for a in load("literature.txt").get("authors") or []
              for w in a.get("works") or [] if w.get("file")}
    for fx in sorted(fixtures - set(covers)):
        errors.append(f"literature: нет записи о {fx}")
    for e in load("examples.txt").get("examples") or []:
        fx = e.get("fixture")
        if fx in covers and e.get("concept") not in covers[fx]:
            errors.append(f"literature: {fx}: в covers нет {e.get('concept')} (пример {e.get('id')})")

    # --- guide_terms.txt: термины → статьи методички (D-214)
    with open(os.path.join(ROOT, "docs", "WRITING_GUIDE.md"), encoding="utf-8") as f:
        guide = f.read().split("\n")
    articles = set(_re.findall(r"[A-Z]{2,4}-\d{3}", " ".join(ln for ln in guide if ln.startswith("### "))))
    for cid in sorted(set(ids) - articles):
        errors.append(f"guide:{cid}: в методичке нет статьи о концепции")
    for cid in sorted(set(_re.findall(r"\[([A-Z]{2,4}-\d{3})\]", "\n".join(guide))) - set(ids)):
        errors.append(f"guide:{cid}: методичка ссылается на несуществующую концепцию")

    # --- цитаты в строках «Пример» есть в рассказах дословно (D-254)
    def flat(t):
        return _re.sub(r"[^а-яѣіѳѵa-z0-9]+", " ", t.lower().replace("ё", "е")).strip()
    titles = {str(f["file"]): flat(str(f.get("title"))) for f in yaml.safe_load(
        open(os.path.join(C, "fixtures", "manifest.txt"), encoding="utf-8")).get("fixtures", [])}
    writers = {str(f.get("author")).split()[-1] for f in yaml.safe_load(
        open(os.path.join(C, "fixtures", "manifest.txt"), encoding="utf-8")).get("fixtures", [])}
    stories = {fx: flat(open(os.path.join(ROOT, "concepts", "fixtures", fx), encoding="utf-8").read())
               for fx in titles if os.path.exists(os.path.join(ROOT, "concepts", "fixtures", fx))}
    for ln in guide:
        if ln.startswith("**Пример.**"):
            who = ln[len("**Пример.** "):].split("«")[0].strip(" ,")
            if who in writers | {"Конан Дойль"}:
                errors.append(f"guide: у автора примера нет имени: {ln[:60]}")
            # цитата обязана быть из рассказа, который назван в этой же строке (D-279)
            quoted = [flat(q) for q in _re.findall(r"«([^»]+)»", ln)]
            named = [fx for fx, t in titles.items() if fx in stories and any(_same_title(q, t) for q in quoted)]
            for q in _re.findall(r"«([^»]{30,})»", ln):
                if flat(q) in titles.values():
                    continue
                parts = [flat(part) for part in q.split(" … ")]
                found = [fx for fx, t in stories.items() if all(part in t for part in parts)]
                if not found:
                    errors.append(f"guide: цитаты нет в рассказах: «{q[:60]}»")
                elif not set(found) & set(named):
                    errors.append(f"guide: цитата не из названного рассказа: «{q[:60]}»")
    # --- подстатьи (D-280): у каждой свой шаг в списке главной статьи, все части на месте, похожие шаги названы с обеих сторон
    md, similar = "\n".join(guide), {}
    arts = {a["title"]: a for a in _guide.articles(md)}
    for p in _guide.parts(md):
        name, main = f"guide: подстатья «{p['owner']}: {p['title']}»", arts.get(p["owner"])
        if not main:
            errors.append(f"{name}: главная статья без кода")
            continue
        if f"- **{p['title']}.**" not in main["text"]:
            errors.append(f"{name}: нет такого пункта в списке главной статьи")
        for part in ("Зачем читателю", "Пример", "Частая ошибка", "Вопрос к своему тексту"):
            if f"\n**{part}.**" not in p["text"]:
                errors.append(f"{name}: нет части «{part}»")
        if len(p["text"]) > 1300:
            errors.append(f"{name}: {len(p['text'])} знаков, предел 1300")
        alike = _re.search(r"\*\*Похожие шаги\.\*\* (.*)", p["text"])
        similar.setdefault(main["codes"][0], set()).update(_re.findall(r"\[([A-Z]{2,4}-\d{3})\]", alike[1]) if alike else [])
    for cid, others in similar.items():
        for o in others & set(similar):
            if cid not in similar[o]:
                errors.append(f"guide:{o}: в подстатьях нет ответной ссылки на похожий шаг из {cid}")

    owner = {}
    for cid, terms in (load("guide_terms.txt").get("terms") or {}).items():
        if cid not in articles:
            errors.append(f"guide_terms:{cid}: в методичке нет статьи с таким кодом")
        for t in terms or [None]:
            if not isinstance(t, str) or not t.strip(" *"):
                errors.append(f"guide_terms:{cid}: пустой термин")
            elif owner.setdefault(t.lower().replace("ё", "е"), cid) != cid:
                errors.append(f"guide_terms:{cid}: «{t}» уже ведёт на {owner[t.lower().replace('ё', 'е')]}")

    # --- отчёт
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print(f"\nconcepts={len(rows)} facets={len(td['facet'])} "
          f"labels_facets={len(lab_facets)} errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
