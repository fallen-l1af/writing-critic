# -*- coding: utf-8 -*-
"""Тесты веб-версии (D-225): повтор задач в web/bridge.py и состав публикуемых файлов. Без сети и браузера."""

import base64
import copy
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "web")]

from critic import config, guide, knowledge, motifs, persona, provider, session, timing, voice  # noqa: E402

_own = provider._post, provider.parallel
import bridge  # noqa: E402  (web/bridge.py; подменяет сеть и потоки в critic.provider)
import build  # noqa: E402  (web/build.py)
provider._post, provider.parallel = _own

STORY = ("Иван вошёл в дом. Дом был пуст. Он позвал сестру, но никто не ответил.\n\n"
         "На столе лежала записка. Иван прочёл её и сел на пол. За окном начался дождь.")
LABELS = json.dumps({"labels": [
    {"facet": "arc", "axis": "agency", "value": "low", "evidence": "Иван вошёл в дом.", "confidence": "high"},
    {"facet": "architecture", "axis": "climax", "value": "missing", "evidence": "", "confidence": "low"}]},
    ensure_ascii=False)
SECOND = json.dumps({"weak": {"PRS-013": "За окном начался дождь."}, "good": {}, "na": [], "scales": [], "intent": [
    {"part": "feeling", "evidence": "Иван прочёл её и сел на пол", "value": "sadness", "others": []}]}, ensure_ascii=False)


def answer(call):
    """Заглушка модели: ответ зависит только от запроса."""
    text = "\n".join(m["content"] for m in call["body"]["messages"])
    out = ('{"genre": ["drama"]}' if "1–3 жанра" in text else LABELS if "МЕНЮ ОСЕЙ" in text
           else SECOND if "ЧАСТИ ЗАМЫСЛА:" in text
           else '{"reply": "Привет!", "emotion": "умилена", "suggest_analysis": false}'
           if "РЕПЛИКА ПОЛЬЗОВАТЕЛЯ" in text else "[придирчива] [С1] Ой, Иван почти ничего не решает. "
           "Читателю важно, чтобы герой действовал. Дай ему ответить на записку.")
    return {"data": {"choices": [{"message": {"content": out}, "finish_reason": "stop"}]}}


class TestBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = config.load_config(user_path=Path(tmp.name) / "user.toml")
        cfg["secrets"] = {"path": str(Path(tmp.name) / "secrets.toml")}
        cfg.pop("providers", None)
        with mock.patch.dict("os.environ", {"REQUESTY_API_KEY": "", "WC_SECRETS": ""}):
            cfg = config._with_free(cfg)
        cfg["providers"] = {config.FREE: {"service": next(iter(config.free_services()))}}
        cfg["roles"] = {"judge": config.FREE, "voice": config.FREE}
        config.save_key(cfg, "free_requesty", "key")
        sheet = Path(tmp.name) / "persona.txt"
        sheet.write_text(persona.FILE.read_text(encoding="utf-8"), encoding="utf-8")
        for p in (mock.patch.object(persona, "FILE", sheet), mock.patch.object(motifs, "PERSONA", sheet),
                  mock.patch.object(voice, "PERSONA_FILE", sheet),
                  mock.patch.object(config, "load_config", lambda: copy.deepcopy(cfg)),
                  mock.patch.object(knowledge, "PREFERRED", Path(tmp.name) / "authors.txt"),
                  mock.patch.object(provider, "_post", bridge._post),
                  mock.patch.object(provider, "parallel", bridge._parallel)):
            p.start()
            self.addCleanup(p.stop)
        self.page = bridge.Page()

    def play(self, job, reply=answer):
        """Крутить задачу, как это делает worker.js; вернуть итог и размеры кругов."""
        res, rounds = self.page.step(job), []
        while "ask" in res:
            rounds.append(len(res["ask"]))
            res = self.page.step(job, {c["id"]: reply(c) for c in res["ask"]})
        return res, rounds

    def test_review_is_replayed_to_the_end(self):
        res, rounds = self.play(self.page.review(STORY)["job"])
        self.assertIn("done", res, res)
        self.assertEqual(rounds[:2], [1, 2])               # жанр, затем оба запроса бесплатного судьи, по одному прогону
        self.assertEqual(res["done"]["vote"], {"runs": 1, "maxed": False})
        self.assertIn("Иван почти ничего не решает", res["done"]["text"])
        self.assertFalse(res["done"]["partial"])
        self.assertTrue(res["done"]["pieces"][0]["start"])
        self.assertLessEqual({("agency", "low"), ("PRS-013", "weak")}, {(e["axis"], e["value"]) for e in self.page.case["critique"]})
        self.assertEqual(self.page.jobs, {})
        json.dumps(res)                                    # итог уходит на страницу как JSON

    def test_same_as_desktop(self):
        """Тот же ответ моделей — тот же отзыв, что у окна, где запросы идут напрямую."""
        web, _ = self.play(self.page.review(STORY)["job"])
        direct = lambda url, headers, body, timeout, retries: answer({"body": body})["data"]  # noqa: E731
        with mock.patch.object(provider, "_post", direct), mock.patch.object(provider, "parallel", _own[1]):
            res = bridge.pipeline.review(STORY, motifs=self.page.motifs)
        self.assertEqual(web["done"]["text"], res["review"])
        self.assertEqual(self.page.case, res["case"])

    @mock.patch.object(config, "free_judge", lambda _cfg: False)      # два прогона — у платных моделей
    def test_retry_asks_only_what_failed(self):
        job = self.page.review(STORY)["job"]
        seen = []

        def flaky(call):
            seen.append(call["id"])
            bad = "МЕНЮ ОСЕЙ" in call["body"]["messages"][-1]["content"] and call["id"].endswith(":2")
            return {"error": "HTTP 500: занято"} if bad and len(seen) < 4 else answer(call)

        res, _ = self.play(job, flaky)
        self.assertIn("HTTP 500", res["error"])
        before = len(seen)
        self.page.retry(job)
        res, rounds = self.play(job, flaky)
        self.assertIn("done", res, res)
        self.assertEqual(rounds[0], 1)                     # второй прогон судьи; первый уже есть
        self.assertEqual([seen.count(i) for i in seen[1:before]], [1, 2, 1, 1])      # из четырёх запросов судьи повторён сорвавшийся

    def test_voice_failure_keeps_analysis(self):
        def mute(call):
            ok = any(s in call["body"]["messages"][-1]["content"] for s in ("МЕНЮ ОСЕЙ", "ТЕКСТ:"))
            return answer(call) if ok else {"error": "HTTP 503: нет"}

        job = self.page.review(STORY)["job"]
        res, _ = self.play(job, mute)
        self.assertTrue(res["done"]["partial"])
        self.page.retry(job)
        res, rounds = self.play(job)
        self.assertFalse(res["done"]["partial"])
        self.assertEqual(rounds[0], 1)

    def test_chat_and_bubble(self):
        res, _ = self.play(self.page.chat("Привет 🎉")["job"])
        self.assertTrue(res["done"]["text"].startswith("Привет!"))
        self.assertEqual(res["done"]["mood"], "умилена")
        self.assertEqual(self.page.bubble() and self.play(self.page.n)[0], {"done": {}})   # разбора ещё не было
        self.page.review(STORY)
        texts = [self.play(self.page.bubble()["job"])[0]["done"]["quote"] for _ in range(2)]
        self.assertEqual(len({t for t in texts if t}), 2)  # цитаты не повторяются

    def test_author_corrects_the_intent(self):
        """Поправка на странице: код проходит задачу повторно, но разбор меняется один раз; закрытая страница его помнит."""
        self.play(self.page.review(STORY)["job"])
        before = json.dumps(self.page.case, ensure_ascii=False)

        def reply(call):
            first = "ЧАСТИ ЗАДУМКИ" in call["body"]["messages"][-1]["content"]
            said = {"reply": "Ой!", "intent": [{"part": "hero", "value": "changes"}]} if first else {"reply": "Тогда иначе!"}
            return {"data": {"choices": [{"message": {"content": json.dumps(said, ensure_ascii=False)}}]}}

        res, rounds = self.play(self.page.chat("нет, герой меняется")["job"], reply)
        self.assertEqual(rounds, [1, 1])
        self.assertTrue(res["done"]["text"].startswith("Тогда иначе!"))
        self.assertNotEqual(json.dumps(self.page.case, ensure_ascii=False), before)
        self.assertEqual([g["value"] for g in self.page.case["guess"] if g.get("author")], ["changes"])
        state = json.loads(json.dumps(self.page.state()))
        other = bridge.Page()
        self.assertEqual(other.restore(**state)["case"], self.page.case)

    def own(self, judge="judge-1", voice="claude-x", key="k1"):
        """Настройки, как их присылает страница: судья и голос у разных провайдеров."""
        return {"name": "Аня", "gender": "f", "runs": [3, 3], "authors": ["concepts/fixtures/sources/pd/chekhov"],
                "providers": {"slot1": {"label": "a", "kind": "openai", "base_url": "https://a.test/v1", "key": key},
                              "slot2": {"label": "b", "kind": "anthropic", "base_url": "https://b.test/v1", "key": "k2"}},
                "roles": {"judge": {"slot": "slot1", "model": judge}, "voice": {"slot": "slot2", "model": voice}}}

    @staticmethod
    def both(seen):
        """Заглушка двух провайдеров: запоминает (хост, модель) и отвечает в формате каждого."""
        def reply(call):
            host = call["url"].split("/")[2]
            seen.append((host, call["body"]["model"], call["headers"]))
            if host == "a.test":
                return answer(call)
            body = {"messages": [{"content": call["body"].get("system") or ""}, *call["body"]["messages"]]}
            out = answer({"body": body})["data"]["choices"][0]["message"]["content"]
            return {"data": {"content": [{"type": "text", "text": out}], "stop_reason": "end_turn"}}
        return reply

    def test_page_settings_reach_critic(self):
        seen = []
        self.page.setup(**self.own())
        res, rounds = self.play(self.page.review(STORY)["job"], self.both(seen))
        self.assertFalse(res["done"]["partial"], res)
        self.assertEqual(res["done"]["vote"]["runs"], 3)
        self.assertEqual({(h, m) for h, m, _ in seen}, {("a.test", "judge-1"), ("b.test", "claude-x")})
        self.assertTrue(all("k1" in str(hd) if h == "a.test" else "k2" in str(hd) for h, _, hd in seen))
        self.assertEqual(knowledge.preferred_folders(), {"concepts/fixtures/sources/pd/chekhov"})

    def test_settings_changed_midway_wait_for_retry(self):
        seen, mute = [], lambda call: {"error": "HTTP 401: нет"}
        reply = self.both(seen)
        self.page.setup(**self.own())
        job = self.page.review(STORY)["job"]
        first = self.page.step(job)
        self.page.setup(**self.own(voice="claude-y"))       # пока идёт разбор, запросы не меняются
        res = self.page.step(job, {c["id"]: reply(c) for c in first["ask"]})
        while "ask" in res:
            res = self.page.step(job, {c["id"]: (reply if "a.test" in c["url"] else mute)(c) for c in res["ask"]})
        self.assertTrue(res["done"]["partial"])
        self.assertEqual(res["done"]["failed"]["url"].split("/")[2], "b.test")
        self.assertNotIn("claude-y", {m for _, m, _ in seen})
        del seen[:]
        self.page.retry(job)
        res, _ = self.play(job, reply)
        self.assertFalse(res["done"]["partial"], res)
        self.assertEqual({(h, m) for h, m, _ in seen}, {("b.test", "claude-y")})    # судью не переспрашиваем

    def test_persona_and_pet_names(self):
        def prompts(job):
            seen = []
            self.play(job, lambda call: seen.append(call["body"]["messages"][0]["content"]) or answer(call))
            return seen
        sheet = "## Имя и роль\n- имя: Зина\n- роль: суфлёр\n\n## Образы\n- утюги — горячие\n"
        self.page.setup(name="Аня", gender="f", pets="Ань, Анечка", persona=sheet)
        self.assertEqual(self.page.clear()["motifs"]["main"], "утюги")
        for job in (self.page.chat("Привет"), self.page.review(STORY)):
            last = prompts(job["job"])[-1]
            self.assertIn("Тебя зовут Зина; твоя роль — суфлёр", last)
            self.assertIn("ласково: Ань, Анечка", last)
        self.page.setup(name="Аня", gender="f", pets="", persona=None)
        last = prompts(self.page.chat("Привет")["job"])[-1]
        self.assertIn("Тебя зовут Поли", last)
        self.assertNotIn("ласково", last)
        self.assertEqual(self.page.about()["persona"].strip(), persona.FILE.read_text(encoding="utf-8").strip())

    def test_generated_pet_names(self):
        reply = {"data": {"choices": [{"message": {"content": '{"names": ["ань", "Анечка"]}'}}]}}
        job = self.page.petnames("openai", "https://a.test/v1", "k", "m", "Аня", "f")["job"]
        self.assertEqual(self.play(job, lambda call: reply)[0]["done"], {"pets": "Ань, Анечка"})

    @mock.patch.object(config, "free_judge", lambda _cfg: False)      # два прогона — у платных моделей
    def test_reopened_page_pays_only_for_the_rest(self):
        seen, got = [], {}

        def reply(call):
            seen.append(call["id"])
            if any(s in call["body"]["messages"][-1]["content"] for s in ("МЕНЮ ОСЕЙ", "ЧАСТИ ЗАМЫСЛА:")) or len(seen) == 1:
                got[call["id"]] = answer(call)
                return got[call["id"]]
            return {"error": "HTTP 503: нет"}
        state = self.page.state()
        self.assertTrue(self.play(self.page.review(STORY)["job"], reply)[0]["done"]["partial"])
        page = bridge.Page()                               # страницу закрыли и открыли снова
        page.restore(**json.loads(json.dumps(state)))
        self.page, before = page, len(got)
        res, rounds = self.play(page.review(STORY, json.loads(json.dumps(got)))["job"])
        self.assertFalse(res["done"]["partial"])
        self.assertEqual((before, rounds[0]), (5, 1))      # жанр и судья готовы, остался отзыв
        self.assertIn("Разбор рассказа", page.state()["log"][-1])

    def test_check(self):
        def run(reply):
            return self.play(self.page.check("openai", "https://a.test/v1", "k", "m")["job"], lambda call: reply)[0]["done"]
        self.assertEqual(run({"data": {"choices": [{"message": {"content": "Да"}}]}}), {"ok": True, "why": ""})
        self.assertIs(run({"error": "HTTP 404: нет"})["ok"], False)
        self.assertIn("из браузера", run({"error": "нет связи с a.test"})["why"])

    def test_about_is_json(self):
        about = json.loads(json.dumps(self.page.about()))
        self.assertTrue(about["models"]["openai"] and about["models"]["anthropic"] and about["free"]["models"])
        self.assertTrue(any(a["on"] for a in about["authors"]))
        self.assertTrue(all("/pd/" in a["folder"] for a in about["authors"]))

    def test_expected_time(self):
        """Время обещаем с запасом: у бесплатной модели по замеру, у своей по прошлым разборам (D-250), а до них — 6 минут (D-267)."""
        got = self.page.expect("а" * 5000, [])
        start, per_1000 = config.free_services()["requesty"]["seconds"]
        self.assertAlmostEqual(timing.seconds(5000, self.page._cfg()), 1.2 * (start + 5 * per_1000))
        self.assertEqual((got["wait"], got["line"]), ("обычно до 11 минут", "Разбор такого рассказа обычно занимает до 11 минут."))
        self.assertIn("не по силам", self.page.expect("а" * 20001, [])["line"])
        own = {"models": {"judge": "a", "voice": "b"}, "params": {"n_runs_min": 2, "n_runs_max": 5}, "providers": {"slot1": {}},
               "roles": {"judge": "slot1", "voice": "slot1"}}
        self.assertEqual(timing.expect("а" * 90000, own), {"line": "Разбор такого рассказа обычно занимает до 6 минут.",
                                                                 "wait": "обычно до 6 минут", "key": "a | b | 2-5 | 2"})
        self.assertAlmostEqual(timing.seconds(100, own, [{"key": "a | b | 2-5", "sec": 200}]), 360)     # время прежнего критика
        past = [{"key": "a | b | 2-5 | 2", "sec": s} for s in (9999, 100, 100, 100, 100, 100)] + [{"key": "другие", "sec": 1}]
        self.assertAlmostEqual(timing.seconds(100, own, past), 120)
        self.assertEqual([timing.words(s) for s in (5, 60, 61, 91, 1250)],
                         ["до полуминуты", "до 1 минуты", "до 1,5 минуты", "до 2 минут", "до 21 минуты"])

    def test_open_file(self):
        def opened(data):
            return self.page.open(base64.b64encode(data).decode())
        self.assertEqual(opened(STORY.encode("cp1251")), {"text": STORY.strip()})
        self.assertIn("PDF", opened(b"%PDF-1.7")["error"])

    def test_parts_keep_text(self):
        s = "🎉 Смотри §STR-001: тут пирамида Фрейтага."
        parts = bridge._parts(s, guide.links(s) + guide.refs(s))
        self.assertEqual("".join(p[0] for p in parts), s)
        self.assertEqual([p[1] for p in parts if p[1]], ["STR-001", "STR-001"])


class TestBuild(unittest.TestCase):
    def test_nothing_private_is_published(self):
        names = set(build.code_files())
        self.assertTrue(all(p.exists() for p in build.code_files().values()))
        for bad in ("secrets.toml", "user.toml", "concepts/examples_local.txt"):
            self.assertNotIn(bad, names)
        self.assertFalse([n for n in names if "/sources/" in n])

    def test_only_tracked_files(self):
        try:
            got = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("нет git")
        tracked = set(got.stdout.split("\n"))
        self.assertEqual({n for n, p in build.code_files().items()
                          if p.relative_to(ROOT).as_posix() not in tracked}, set())

    def test_faces(self):
        for mood in bridge.EMOTIONS:
            self.assertIn("<ellipse", build.face_svg(mood))

    def test_character_sheets(self):
        """Лист страницы и шаблон — одной раскладки, у каждой эмоции поле с открытыми глазами и поле моргания (D-248)."""
        layout = build.sheet_layout()
        for p in build.SHEETS.values():
            self.assertEqual(struct.unpack(">II", p.read_bytes()[16:24]), layout["size"], p.name)
        self.assertEqual(set(layout["fields"]), set(bridge.EMOTIONS))
        for fields in layout["fields"].values():
            self.assertEqual(len(fields), 2)
            for x, y, w, h in fields:
                self.assertTrue(0 <= x and x + w <= layout["size"][0] and 0 <= y and y + h <= layout["size"][1])


if __name__ == "__main__":
    unittest.main()
