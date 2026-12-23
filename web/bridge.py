# -*- coding: utf-8 -*-
"""Мост между страницей и пакетом critic (D-225). Работает внутри браузера, в Pyodide.

Python в браузере не умеет ни ждать ответа из сети, ни заводить потоки. Поэтому задача (отзыв,
реплика, облачко) выполняется **повтором**: доходит до запроса, ответа на который ещё нет, и
прерывается; страница спрашивает модель, и задача идёт с начала уже с этим ответом. Всё между
запросами детерминировано (I1), так что повтор проходит тот же путь, а код разбора — общий с окном.
"""

import copy
import hashlib
import json
import random

from critic import (advisor, config, guide, knowledge, motifs, normalize, persona, pipeline,
                    provider, session, waiting)

EMOTIONS = advisor.EMOTIONS


class Pending(BaseException):
    """Нужны ответы моделей. Не Exception: перехваты ошибок в critic его не глотают."""

    def __init__(self, calls):
        super().__init__("нужен ответ модели")
        self.calls = calls


class Job:
    """Одна задача: `step()` ведёт её до следующего запроса или до результата."""

    current = None

    def __init__(self, fn):
        self.fn, self.got, self.last = fn, {}, []

    def post(self, url, headers, body, timeout, retries):
        key = hashlib.sha256((url + json.dumps(body, sort_keys=True)).encode("utf-8")).hexdigest()
        n = self.seen[key] = self.seen.get(key, 0) + 1       # одинаковые прогоны судьи — разные ответы
        cid = f"{key}:{n}"
        if cid not in self.got:
            raise Pending([{"id": cid, "url": url, "headers": headers, "body": body,
                            "timeout": timeout, "retries": retries}])
        ans = self.got[cid]
        if "error" in ans:
            raise provider.ProviderError(ans["error"])
        return ans["data"]

    def step(self, answers=None):
        """{"ask": [запросы], "progress": …} | {"done": …} | {"error": …}"""
        if answers:
            self.got.update(answers)
            self.last = list(answers)
        self.seen, self.note, Job.current = {}, "", self
        try:
            return {"done": self.fn(self)}
        except Pending as p:
            return {"ask": p.calls, "progress": self.note}
        except provider.ProviderError as e:
            return {"error": f"Ошибка провайдера: {e}"}
        except Exception as e:
            return {"error": f"Сбой: {e}"}
        finally:
            Job.current = None

    def forget_last(self):
        """Перед повтором: выбросить сорвавшиеся ответы последнего круга, а нет таких — весь круг."""
        bad = [c for c in self.last if "error" in self.got.get(c, {})] or self.last
        for c in bad:
            self.got.pop(c, None)
        self.last = []


def _post(url, headers, body, timeout, retries):
    return Job.current.post(url, headers, body, timeout, retries)


def _parallel(fn, n):
    out, calls = [], []
    for _ in range(n):
        try:
            out.append(fn())
        except Pending as p:
            calls += p.calls
    if calls:
        raise Pending(calls)
    return out


provider._post, provider.parallel = _post, _parallel


class Page:
    """Состояние страницы: ключ, обращение к автору, журнал диалога, конспект разбора."""

    def __init__(self):
        self.jobs, self.n = {}, 0
        self.talk = None
        self.clear()

    def clear(self):
        self.log, self.brief = [], ""
        self.motifs = motifs.pick()
        return {"motifs": self.motifs}

    def about(self):
        """Что странице нужно знать при запуске."""
        svc = {k: {f: s.get(f, "") for f in ("label", "key_url", "about", "steps", "privacy")}
               for k, s in config.free_services().items() if s.get("browser", True)}
        return {"services": svc, "moods": EMOTIONS, "name": persona.meta()["name"],
                "motifs": self.motifs, "guide": advisor.GUIDE.read_text(encoding="utf-8"),
                "bubble": {k.lower(): getattr(waiting, k)
                           for k in ("FIRST", "EVERY", "FADE_FROM", "LIFE", "LEAD")}}

    def setup(self, service="", key="", name="", gender=""):
        """Файлы живут в памяти вкладки: ключ и имя хранит только браузер пользователя."""
        config.save_key(config.load_config(), f"free_{service}", key)
        config.save_user(None, name, gender or "n", pet_names_on=False)
        if self.talk and key:                    # облачко повторённого разбора — уже с новым ключом
            self.talk.provider = config.provider_for(config.load_config(), "voice")
        return {}

    def _start(self, fn):
        self.n += 1
        self.jobs[self.n] = Job(fn)
        return {"job": self.n}

    def step(self, job, answers=None):
        res = self.jobs[job].step(answers)
        if "done" in res and not res["done"].get("partial"):
            del self.jobs[job]
        return res

    def retry(self, job):
        self.jobs[job].forget_last()
        return {}

    def drop(self, job):
        self.jobs.pop(job, None)
        return {}

    # ------------------------------------------------------------ задачи
    def review(self, text):
        cfg = config.load_config()
        mot = self.motifs
        self.talk = self._talk(text, cfg)

        def run(job):
            def progress(msg):
                job.note = str(msg)

            res = pipeline.review(text, cfg=cfg, motifs=mot, progress=progress,
                                  temperature=cfg["params"].get("temperature", 0.0))
            meta = session.meta_line(res)
            self.brief = session.brief(res, meta)
            self._say("Разбор рассказа: " + meta)
            return {"meta": meta, "text": res["review"].strip(), "vote": res["vote"],
                    "pieces": [{"mood": m, "start": st, "parts": _parts(s, links + guide.refs(s))}
                               for m, s, st, links in session.pieces(res["review"])],
                    "partial": res["review"] == pipeline._fallback_review(res["script"])}
        return self._start(run)

    def chat(self, text):
        cfg = config.load_config()
        self._say("Пользователь: " + text[:300])
        ctx = {"brief": self.brief, "history": session.recent(self.log), "motifs": self.motifs,
               "persona_text": persona.for_prompt(user=config.load_user(cfg), limit=4000)}

        def run(_job):
            res = advisor.chat(config.provider_for(cfg, "voice"), cfg["models"]["voice"],
                               knowledge.load_concepts(), text, temperature=0.3, **ctx)
            reply = res["reply"] + (f"\n\n[концепции: {', '.join(res['ids'])}]" if res["ids"] else "")
            self._say("Критик: " + reply[:300])
            return {"text": reply, "mood": res["emotion"], "suggest": res["suggest"],
                    "parts": _parts(reply, guide.links(reply) + guide.refs(reply))}
        return self._start(run)

    def _talk(self, text, cfg):
        try:
            return waiting.Talk(text, config.provider_for(cfg, "voice"), cfg["models"]["voice"],
                                config.load_user(cfg), rng=random.Random(normalize.content_hash(text)))
        except Exception:                        # облачко — украшение
            return None

    def bubble(self):
        """Следующее облачко. Повтор начинает с копии, иначе цитаты терялись бы на каждом круге."""
        before = self.talk

        def run(_job):
            talk = copy.deepcopy(before)
            item = talk.next() if talk else None
            if self.talk is before:
                self.talk = talk
            if not item:
                return {}
            q = item["quote"]
            return {"remark": item["remark"], "quote": waiting.quotes.quoted(q) if q else "",
                    "source": waiting.quotes.source(q) if q else ""}
        return self._start(run)

    def _say(self, line):
        self.log = (self.log + [line])[-session.LOG_MAX:]


def _parts(text, links):
    """Текст кусками [строка, статья|""]: смещения Python и JavaScript расходятся на эмодзи."""
    out, pos = [], 0
    for a, b, cid in sorted(links):
        if a < pos:
            continue
        out += [[text[pos:a], ""], [text[a:b], cid]]
        pos = b
    return [p for p in out + [[text[pos:], ""]] if p[0]]


PAGE = Page()


def call(name, args="{}"):
    """Единственный вход со страницы: имя метода и аргументы в JSON."""
    return json.dumps(getattr(PAGE, name)(**json.loads(args)), ensure_ascii=False)
