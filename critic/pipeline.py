# -*- coding: utf-8 -*-
"""Оркестрация: локальный контур + LLM-половина (судья → консенсус → вердикт → голос)."""

from . import (analyzer, checks, chunks, config, consensus, forms, genre, intent, judge,
               lang as langmod, normalize, quotes, structures, verdict, voice)
from .knowledge import (examples_for, load_concepts, load_examples,
                        load_examples_local, load_intent, load_labels, load_rubric,
                        preferred_folders)
from .provider import settle
from .selector import fit_labels, select
from .advisor import guide_for_findings


def _fallback_review(script, err=None):
    """Если голос не ответил (таймаут/сбой) — отдаём краткую текстовую сводку разбора."""
    out = []
    for key, sign in (("praise_significant", "＋"), ("praise_minor", "＋"),
                      ("critique_significant", "−"), ("critique_minor", "−")):
        for e in (script.get(key) or [])[:4]:
            ev = f" («{e['evidence']}»)" if e.get("evidence") else ""
            out.append(f"{sign} {e.get('facet')}.{e.get('axis')} = {e.get('value')}{ev}")
    head = "Голос критика не ответил (таймаут) — вот краткая сводка разбора:"
    return head + ("\n" + "\n".join(out) if out else "")


def few_shot_limit(params, facets_n):
    """Сколько иллюстраций класть в промпт судьи.

    `few_shot_limit` может быть числом или "auto". Правило "auto": ~1.5 примера на
    каждый активный (оцениваемый) facet, с зажимом [few_shot_min, few_shot_max].
    """
    fl = (params or {}).get("few_shot_limit", "auto")
    if isinstance(fl, str) and fl.strip().lower() in ("auto", ""):
        lim = round(float((params or {}).get("few_shot_per_facet", 1.5)) * max(1, facets_n))
        return max(int((params or {}).get("few_shot_min", 6)),
                   min(int((params or {}).get("few_shot_max", 24)), lim))
    return int(fl)


def local_context(text, code=None, cfg=None):
    cfg = cfg or config.load_config()
    code = code or config.provider_conf(cfg)["language"]
    lp = langmod.load(code)
    norm = normalize.normalize(text)
    a = analyzer.analyze(norm, lp)
    form = forms.classify(analyzer.form_clues(a))
    concepts = load_concepts()
    labels = load_labels()
    rubric = load_rubric()
    sel = select(concepts, form)
    facets = sorted(set(sel) & set(labels["facets"]))
    return {"norm": norm, "analysis": a, "form": form, "concepts": concepts,
            "labels": labels, "rubric": rubric, "selected": sel, "facets": facets,
            "hash": normalize.content_hash(norm)}


def _judged(*args, **kw):
    try:
        return consensus.run_adaptive(*args, **kw)
    except Exception:
        settle(False)                            # повтор спросит только то, что сорвалось
        raise


def review(text, cfg=None, use_llm=True, temperature=0.0, judge_fn=None,
           motifs=None, progress=None):
    cfg = cfg or config.load_config()
    pc = config.provider_conf(cfg)
    ctx = local_context(text, cfg=cfg)
    out = {"hash": ctx["hash"], "form": ctx["form"], "analysis": ctx["analysis"],
           "selected": ctx["selected"]}
    if not use_llm:
        return out

    params = pc.get("params", {})
    p_judge = config.provider_for(cfg, "judge")      # провайдер по роли (D-195)
    p_voice = config.provider_for(cfg, "voice")
    jm = pc["models"].get("judge") or pc["models"].get("voice")
    # автоопределение жанра (лёгкой моделью) → включаем фильтр по жанру (D-54)
    ended = None
    if params.get("genre_autodetect", True):
        try:
            if progress:
                progress("определяю жанр")
            g, ended = genre.read(p_voice, pc["models"].get("chat") or jm, ctx["norm"])
            if g:
                ctx["form"]["genre"] = g
                ctx["selected"] = select(ctx["concepts"], ctx["form"])
                ctx["facets"] = sorted(set(ctx["selected"]) & set(ctx["labels"]["facets"]))
                out["form"] = ctx["form"]
                out["selected"] = ctx["selected"]
        except Exception:
            pass
    entries = list((load_examples() or {}).get("examples", [])) \
        + list((load_examples_local() or {}).get("examples", []))
    pref = preferred_folders()
    fl = few_shot_limit(params, len(ctx.get("facets") or []))
    fs = judge.few_shot_text(examples_for(entries, ctx["concepts"], ctx["facets"],
                                          limit=fl, preferred=pref))
    # мультивыбор каркаса (D-190) + per-genre критерии (D-192)
    structs = structures.applicable(ctx["labels"], ctx["concepts"], ctx["form"])
    genres = [g for g in (ctx["form"].get("genre") or []) if g and g != "unclear"]
    gg_pre = structures.active_genres(ctx["labels"], genres)
    hint = (f"РАСПОЗНАННЫЕ ЖАНРЫ (genre.detect): {', '.join(genres)}. "
            "Ось genre — мультизначная: перечисли все подходящие жанры.") if genres else ""
    nr_min = 1 if config.free_judge(cfg) else max(1, int(params.get("n_runs_min", 2) or 2))
    # два запроса одновременно: шкалы меню и проверки концепций с замыслом (D-262, D-264)
    menu, todo = fit_labels(ctx["labels"], ctx["concepts"], ctx["form"]), checks.plan(ctx["labels"], ctx["concepts"], ctx["form"])
    labels, theory = checks.extend(ctx["labels"], ctx["concepts"]), load_intent()
    if judge_fn is None:
        judge_fn = [lambda: judge.judge_once(p_judge, jm, menu, ctx["facets"], ctx["norm"], temperature=temperature,
                                             few_shot=fs, active_groups=structs + gg_pre, hint=hint),
                    lambda: checks.ask(p_judge, jm, todo, labels, ctx["norm"], temperature)]
    items, meta = _judged(
        p_judge, jm, menu, ctx["facets"], ctx["norm"],
        min_runs=nr_min, max_runs=params.get("n_runs_max", 3),
        judge_fn=judge_fn,
        parallel_first=nr_min,               # старт — сразу минимум прогонов, параллельно (D-196)
        similarity=params.get("vote_similarity", 0.9), progress=progress)
    items, guess = checks.split(items)
    if ended:                                    # закончен ли рассказ, сказал первый короткий запрос
        items, guess = items + checks.unfinished(ended, theory), guess + [{"facet": checks.INTENT, "axis": "finished", **ended}]
    sig = {(i["facet"], i["axis"]): i["value"] for i in items}
    fit = structures.fit_map(ctx["labels"], sig)
    active = structures.active(fit, margin=int(params.get("structure_margin", 1) or 1),
                               k=int(params.get("structure_k", 3) or 3))
    gval = str(sig.get(("genre-contract", "genre"), "") or "")
    gg = structures.active_genres(ctx["labels"], [g.strip() for g in gval.split(",") if g.strip()])
    keep = set(active) | set(gg) | {""}
    items = [it for it in items
             if (structures.group_of_axis(ctx["labels"], it["facet"], it["axis"]) or "") in keep]
    script = verdict.build(items, labels, ctx["rubric"], local=ctx["analysis"],
                           structures=active, fit=fit, guess=guess, excuses=theory["excuses"])
    out["structures"] = active
    out["fit"] = fit
    out["genres"] = gg
    # точечно: статьи методички о самих находках → голосу (D-85, D-254)
    guide = guide_for_findings(script, structures=active)
    # смысловые куски: ПОЛНЫЙ бриф (знание) голосу и в диалог (D-197)
    note_items = [i for i in items
                  if verdict._polarity(labels, i["facet"], i["axis"], i["value"]) is None
                  and i["value"] not in ("unclear", "n/a")]         # нейтральные → notes (D-203)
    cchunks = chunks.build(script, labels=labels, local=ctx["analysis"], notes=note_items)
    advice = chunks.advice_map(labels, ctx["concepts"])
    ints = intent.hints(script, guess, theory["parts"], theory["excuses"], advice)          # предположения о замысле
    _cs = ctx["concepts"]
    cnames = {c["id"]: c.get("name", "") for c in (_cs.get("concepts") if isinstance(_cs, dict) else _cs)}
    out["intents"], out["guess"] = ints, guess
    out["chunk_brief"] = chunks.brief(script, cchunks, concept_names=cnames, intents=ints)
    # цитаты — после chunk_brief: в диалог метки [Ц1] не нужны (D-208)
    try:
        out["quotes"] = quotes.attach(cchunks, quotes.pool(ctx["labels"]), preferred=pref,
                                      story=ctx["norm"], seed=ctx["hash"])
    except Exception as e:                       # битый файл цитат не должен ронять отзыв
        out["quotes"] = []
        if progress:
            progress(f"цитаты не подобраны: {e}")
    lo, hi = chunks.total_budget(cchunks)                    # цель длины — из кусков (D-198)
    cfg_st = (pc.get("output", {}) or {}).get("soft_target_sentences")
    if cfg_st and progress:
        try:
            if hi < int(cfg_st[0]) or lo > int(cfg_st[1]):
                progress(f"цель длины {lo}–{hi} предложений вне конфиг-рамок {cfg_st[0]}–{cfg_st[1]}")
        except Exception:
            pass
    # D-51: голос тяжёлый в разборе; при economy_voice — лёгкий (models.chat)
    if params.get("economy_voice"):
        vm = pc["models"].get("chat") or pc["models"].get("voice") or jm
    else:
        vm = pc["models"].get("voice") or jm
    if progress:
        progress("пишу отзыв")
    try:
        text_out = voice.compose(p_voice, vm, script,
                                 soft_target=tuple(pc.get("output", {}).get("soft_target_sentences", [10, 120])),
                                 guide=guide, motifs=motifs,
                                 timeout=params.get("voice_timeout", 90),
                                 params=params, chunks=cchunks, concept_names=cnames,
                                 intents=ints, user=config.load_user(cfg), story=ctx["norm"],
                                 advice=advice)
        settle(True)
    except Exception as e:                       # голос не ответил — краткая сводка разбора
        text_out = _fallback_review(script, e)
        settle(False)                            # повтору судья не понадобится: его ответы уже есть
    out.update({"consensus": items, "vote": meta, "script": script, "review": text_out})
    return out
