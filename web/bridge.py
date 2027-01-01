# -*- coding: utf-8 -*-
"""Мост между страницей и пакетом critic (D-225). Работает внутри браузера, в Pyodide.

Python в браузере не умеет ни ждать ответа из сети, ни заводить потоки. Поэтому задача (отзыв,
реплика, облачко) выполняется **повтором**: доходит до запроса, ответа на который ещё нет, и
прерывается; страница спрашивает модель, и задача идёт с начала уже с этим ответом. Всё между
запросами детерминировано (I1), так что повтор проходит тот же путь, а код разбора — общий с окном.
"""

import base64
import copy
import hashlib
import json

from critic import (advisor, config, guide, knowledge, motifs, persona, petnames, pipeline,
                    provider, reader, session, timing, waiting)

EMOTIONS = advisor.EMOTIONS


class Pending(BaseException):
    """Нужны ответы моделей. Не Exception: перехваты ошибок в critic его не глотают."""

    def __init__(self, calls):
        super().__init__("нужен ответ модели")
        self.calls = calls


class Job:
    """Одна задача: `step()` ведёт её до следующего запроса или до результата."""

    current = None

    def __init__(self, fn, cfg=None, got=None):
        self.fn, self.cfg, self.got, self.last = fn, cfg, dict(got or {}), []

    def post(self, url, headers, body, timeout, retries):
        key = hashlib.sha256((url + json.dumps(body, sort_keys=True)).encode("utf-8")).hexdigest()
        n = self.seen[key] = self.seen.get(key, 0) + 1       # одинаковые прогоны судьи — разные ответы
        cid = f"{key}:{n}"
        if cid not in self.got:
            raise Pending([{"id": cid, "url": url, "headers": headers, "body": body,
                            "timeout": timeout, "retries": retries, "finish": provider.FINISH, "must": provider.must_name(body), "longer": provider.LONGER,
                            "most": provider.limit_of(url, body), "spare": provider.without_story(body["messages"]), "spareWords": provider.FINISH_SPARE}])
        ans = self.got[cid]
        if "error" in ans:
            self.failed = {"text": ans["error"], "url": url}
            raise provider.ProviderError(ans["error"])
        return ans["data"]

    def step(self, answers=None):
        """{"ask": [запросы], "progress": …} | {"done": …} | {"error": …, "failed": {text, url}|null}"""
        if answers:
            self.got.update(answers)
            self.last = list(answers)
        self.seen, self.note, self.failed, Job.current = {}, "", None, self
        try:
            return {"done": self.fn(self)}
        except Pending as p:
            return {"ask": p.calls, "progress": self.note}
        except provider.ProviderError as e:
            return {"error": f"Ошибка провайдера: {e}", "failed": self.failed}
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


def _parallel(jobs):
    out, calls = [], []
    for fn in jobs:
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
        self.talk, self.mine = None, {}
        self.persona = persona.FILE.read_text(encoding="utf-8")
        self.clear()

    def clear(self):
        self.log, self.case, self.brief = [], None, ""
        self._dress()
        self.motifs = motifs.pick()
        return {"motifs": self.motifs}

    def state(self):
        """Что хранит страница, чтобы продолжить разговор после закрытия (D-230)."""
        return {"log": self.log, "case": self.case, "brief": self.brief, "motifs": self.motifs}

    def restore(self, log, motifs, brief="", case=None):
        """brief — конспект из чата, сохранённого до D-269."""
        self._dress()
        self.log, self.case, self.brief, self.motifs = log, case, brief, motifs
        return self.state()

    def open(self, data):
        """Текст из файла посетителя (D-245); файл страница передаёт в base64."""
        try:
            return {"text": reader.read(base64.b64decode(data))}
        except reader.ReadError as e:
            return {"error": str(e)}

    def expect(self, text, past):
        """Сколько ждать разбор этого текста (D-250); past — прошлые разборы посетителя, хранит страница."""
        return timing.expect(text, self._cfg(), past)

    def about(self):
        """Что странице нужно знать при запуске."""
        name, svc = next(iter(config.free_services().items()))
        cfg = config.load_config()
        own = config.providers(cfg).get("slot1") or {}
        pref = knowledge.preferred_folders()
        return {"free": {"service": name, "models": list(dict.fromkeys(svc["judge"] + svc["voice"])),
                         **{f: svc[f] for f in ("judge", "label", "base_url", "key_url", "about", "steps", "privacy")}},
                "freeDoc": (config.ROOT / "docs/FREE_MODELS.md").read_text(encoding="utf-8"),
                "own": {"label": own.get("label", ""), "url": own.get("base_url", "")},
                "models": {"openai": config.MODELS, "anthropic": config.CLAUDE_MODELS,
                           "voice_first": config.VOICE_FIRST},
                "runs": [cfg["params"]["n_runs_min"], cfg["params"]["n_runs_max"]],
                "authors": [{"name": a["name"], "folder": a["folder"], "on": a["folder"] in pref}
                            for a in knowledge.load_literature()["authors"] if "/pd/" in a.get("folder", "")],
                "persona": self.persona, "motifs": self.motifs, **self._guide(),
                "bubble": {k.lower(): getattr(waiting, k)
                           for k in ("FIRST", "EVERY", "FADE_FROM", "LIFE", "LEAD")}}

    @staticmethod
    def _guide():
        md = advisor.GUIDE.read_text(encoding="utf-8")
        return {"guide": md, "contents": guide.contents(md), "index": guide.index(md), "skip": sorted(guide.SKIP)}

    def setup(self, **mine):
        """Настройки страницы: {name, gender, formal, pets, persona, providers, roles, runs, authors};
        хранит их только браузер. pets — ласковые обращения через запятую; persona — свой лист или null.

        providers: {слот: {on, label, kind, base_url, key}}, roles: {роль: {slot, model}}."""
        self.mine = mine
        return {}

    def _dress(self):
        text = self.mine.get("persona") or self.persona
        if text.rstrip() != persona.FILE.read_text(encoding="utf-8").rstrip():
            persona.save(text)

    def _cfg(self):
        """Конфиг задачи. Файлы живут в памяти вкладки; пишем их здесь, а не в setup: правка настроек
        посреди разбора сменила бы запросы судьи, и повтор спросил бы (и оплатил) их заново."""
        m, cfg = self.mine, config.load_config()
        pets = petnames.parse_list(m.get("pets"))
        cfg["user"] = {"name": m.get("name", ""), "gender": m.get("gender") or "n", "formal": bool(m.get("formal")),
                       "pet_names_on": bool(pets), "pet_names": pets}
        self._dress()
        if m.get("authors") is not None:
            knowledge.save_preferred(m["authors"])
        if m.get("runs"):
            cfg["params"].update(n_runs_min=m["runs"][0], n_runs_max=m["runs"][1])
        if m.get("providers"):
            cfg["providers"] = {}
            for slot, p in m["providers"].items():
                name = f"free_{p['service']}" if slot == config.FREE else slot
                cfg["providers"][slot] = {**p, "key": name}
                config.save_key(cfg, name, p.get("key", ""))
            cfg["roles"] = {r: d["slot"] for r, d in m["roles"].items()}
            cfg["models"].update({r: d["model"] for r, d in m["roles"].items()})
            cfg["models"]["chat"] = cfg["models"]["voice"]       # жанр — у провайдера голоса, там своих id
        return cfg

    def _start(self, fn, cfg=None, got=None):
        self.n += 1
        self.jobs[self.n] = Job(fn, cfg, got)
        return {"job": self.n}

    def step(self, job, answers=None):
        res = self.jobs[job].step(answers)
        if "done" in res and not res["done"].get("partial"):
            del self.jobs[job]
        return res

    def retry(self, job):
        """Ещё раз, уже с нынешними настройками: переспросим сорвавшееся и то, для чего сменили модель."""
        job = self.jobs[job]
        job.forget_last()
        job.cfg = self._cfg()
        if self.talk:
            self.talk.provider = config.provider_for(job.cfg, "voice")
            self.talk.model = job.cfg["models"]["voice"]
        return {}

    def check(self, kind, url, key, model):
        """Отвечает ли модель (D-226): {ok: true|false|null, why}."""
        def run(job):
            ok, why = provider.check(provider.make_provider(kind, url, key), model)
            if any("нет связи" in a.get("error", "") for a in job.got.values()):
                why = "нет связи: [проверь|проверьте] адрес; бывает, что сервис не пускает запросы из браузера"
            return {"ok": ok, "why": why}
        return self._start(run)

    def petnames(self, kind, url, key, model, name, gender):
        """Ласковые обращения к имени (D-207). Идёт и во время разбора, поэтому без _cfg."""
        return self._start(lambda _job: {"pets": ", ".join(
            petnames.generate(provider.make_provider(kind, url, key), model, name, gender))})

    # ------------------------------------------------------------ задачи
    # got — ответы моделей, полученные до закрытия страницы: за них второй раз не платят
    def review(self, text, got=None):
        cfg = self._cfg()
        mot = self.motifs
        self.talk = self._talk(text, cfg)

        def run(job):
            def progress(msg):
                job.note = str(msg)

            res = pipeline.review(text, cfg=job.cfg, motifs=mot, progress=progress,
                                  temperature=job.cfg["params"].get("temperature", 0.0))
            meta = session.meta_line(res)              # только для диалога: в чате её нет (D-251)
            self.case, self.brief = res["case"], ""
            self._say("Разбор рассказа: " + meta)
            return {"text": res["review"].strip(), "vote": res["vote"],
                    "pieces": [{"mood": m, "start": st, "parts": _parts(s, links + guide.refs(s))}
                               for m, s, st, links in session.pieces(res["review"])],
                    "partial": res["review"] == pipeline._fallback_review(res["script"]),
                    "failed": job.failed}
        return self._start(run, cfg, got)

    def chat(self, text, got=None):
        cfg = self._cfg()
        self._say(session.line("Пользователь", text))
        user = config.load_user(cfg)
        ctx = {"case": self.case, "user": user, "brief": self.brief, "history": session.recent(self.log), "motifs": self.motifs,
               "persona_text": persona.for_prompt(user=user, limit=4000)}

        def run(job):
            res = advisor.chat(config.provider_for(job.cfg, "voice"), job.cfg["models"]["voice"],
                               knowledge.load_concepts(), text, temperature=0.3, **ctx)
            reply = res["reply"] + guide.named(res["ids"])
            self.case = res["case"]
            self._say(session.line("Критик", res["reply"]))
            return {"text": reply, "mood": res["emotion"], "suggest": res["suggest"],
                    "parts": _parts(reply, guide.links(reply) + guide.refs(reply))}
        return self._start(run, cfg, got)

    def _talk(self, text, cfg):
        try:
            return waiting.Talk(text, config.provider_for(cfg, "voice"), cfg["models"]["voice"],
                                config.load_user(cfg))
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
