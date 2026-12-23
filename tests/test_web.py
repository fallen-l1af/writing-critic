# -*- coding: utf-8 -*-
"""Тесты веб-версии (D-225): повтор задач в web/bridge.py и состав публикуемых файлов. Без сети и браузера."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "web")]

from critic import config, guide, provider, session  # noqa: E402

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


def answer(call):
    """Заглушка модели: ответ зависит только от запроса."""
    text = "\n".join(m["content"] for m in call["body"]["messages"])
    out = ('{"genre": ["drama"]}' if "1–3 жанра" in text else LABELS if "МЕНЮ ОСЕЙ" in text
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
        for p in (mock.patch.object(config, "load_config", lambda: cfg),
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
        self.assertEqual(rounds[:2], [1, 2])               # жанр, затем два прогона судьи сразу
        self.assertIn("Иван почти ничего не решает", res["done"]["text"])
        self.assertFalse(res["done"]["partial"])
        self.assertTrue(res["done"]["pieces"][0]["start"])
        self.assertIn("arc.agency = low", self.page.brief)
        self.assertEqual(self.page.jobs, {})
        json.dumps(res)                                    # итог уходит на страницу как JSON

    def test_same_as_desktop(self):
        """Тот же ответ моделей — тот же отзыв, что у окна, где запросы идут напрямую."""
        web, _ = self.play(self.page.review(STORY)["job"])
        direct = lambda url, headers, body, timeout, retries: answer({"body": body})["data"]  # noqa: E731
        with mock.patch.object(provider, "_post", direct), mock.patch.object(provider, "parallel", _own[1]):
            res = bridge.pipeline.review(STORY, motifs=self.page.motifs)
        self.assertEqual(web["done"]["text"], res["review"])
        self.assertEqual(self.page.brief, session.brief(res, session.meta_line(res)))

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
        self.assertNotIn(seen[before], seen[:before - 1])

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

    def test_first_free_service_works_in_browser(self):
        self.assertTrue(next(iter(config.free_services().values())).get("browser", True))

    def test_faces(self):
        for mood in bridge.EMOTIONS:
            self.assertIn("<ellipse", build.face_svg(mood))


if __name__ == "__main__":
    unittest.main()
