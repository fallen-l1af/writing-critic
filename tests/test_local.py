# -*- coding: utf-8 -*-
"""Тесты локального контура (без LLM). Запуск: python -m unittest discover -s tests"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

from critic import analyzer, forms, lang, normalize  # noqa: E402
from critic.knowledge import load_concepts  # noqa: E402
from critic.selector import select  # noqa: E402
from critic import session  # noqa: E402
import text_size  # noqa: E402  (ui/text_size.py)
try:
    import backdrop  # (ui/backdrop.py)
    import bubble  # (ui/bubble.py)
except ImportError:                      # Pillow собран под другой Python
    bubble = None

SAMPLE = (
    "В один прекрасный вечер сидел чиновник в кресле и глядел в бинокль.\n\n"
    "Вдруг он чихнул! Обрызгал лысину генерала. Чиновник обмер.\n\n"
    "— Ваше превосходительство! — прошептал он. — Я обрызгал вас...\n\n"
    "Генерал вытерся и ничего не сказал. Но чиновник не мог успокоиться: "
    "он чихнул, он обрызгал, он погиб. И умер."
)


class TestNormalize(unittest.TestCase):
    def test_hash_stable_to_whitespace(self):
        a = "Привет,  мир!\n\n\nКак   дела?"
        b = "Привет, мир!\n\nКак дела?"
        self.assertEqual(normalize.normalize(a), normalize.normalize(b))
        self.assertEqual(normalize.content_hash(a), normalize.content_hash(b))

    def test_hash_changes_with_text(self):
        self.assertNotEqual(normalize.content_hash("один"), normalize.content_hash("два"))


class TestAnalyzer(unittest.TestCase):
    def test_basic_metrics(self):
        lp = lang.load("ru")
        a = analyzer.analyze(SAMPLE, lp)
        self.assertGreater(a["word_count"], 20)
        self.assertEqual(a["pov"], "third")
        self.assertIn(a["tense"], ("past", "present", "unclear"))
        self.assertTrue(a["tension_curve"])
        self.assertIsNotNone(a["tension_peak"]["quartile"])

    def test_pov_ignores_speech(self):
        def pov(text):
            return analyzer.analyze(text, lang.load("ru"))["pov"]
        self.assertEqual(pov("Он вошёл.\n\n— Я пришёл! Мне тут нравится, — сказал он. — Мой дом!\n\n«Я устал», подумал он."),
                         "third")
        self.assertEqual(pov("Я вошёл. Он молчал.\n\n— Он ждёт её, — сказали мне.\n\nЕму было не до меня."), "first")
        self.assertEqual(pov("— Я пришёл.\n\n— Мы ждали."), "unclear")          # одни реплики: судить не по чему
        pd = Path(__file__).resolve().parent.parent / "concepts/fixtures/sources/pd"
        for name, want in (("chekhov/ru-PD_chekhov-tolsty-i-tonkiy", "third"),
                           ("chekhov/ru-PD_chekhov-starost", "third"),
                           ("chekhov/ru-PD_chekhov-pustoy-sluchay", "first"),
                           ("doyle/ru-PD_doyle-poslednee-delo-holmsa", "first")):
            self.assertEqual(pov((pd / (name + ".txt")).read_text(encoding="utf-8")), want, name)

    def test_determinism(self):
        lp = lang.load("ru")
        a1 = analyzer.analyze(SAMPLE, lp)
        a2 = analyzer.analyze(SAMPLE, lp)
        self.assertEqual(a1, a2)


class TestForms(unittest.TestCase):
    def test_scale_thresholds(self):
        self.assertEqual(forms.classify_scale(100), "micro-fiction")
        self.assertEqual(forms.classify_scale(500), "flash")
        self.assertEqual(forms.classify_scale(5000), "short")
        self.assertEqual(forms.classify_scale(20000), "novella")
        self.assertEqual(forms.classify_scale(80000), "novel")


class TestSelector(unittest.TestCase):
    def test_selection_respects_scale_and_contraindicated(self):
        concepts = load_concepts()
        micro = select(concepts, {"scale": "micro-fiction", "genre": ["unclear"]})
        # STR-006 (Save the Cat) contraindicated для flash/рассказа → не должен попасть в micro
        flat = {i for ids in micro.values() for i in ids}
        self.assertNotIn("STR-006", flat)   # scale=novel,feature → не для micro
        self.assertIn("PRS-001", flat)      # scale=any, universal


class TestTextSize(unittest.TestCase):
    def test_saved_size_survives_restart_and_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "text_size.txt"
            self.assertEqual(text_size.load(p), {"ui": 12, "guide": 12})
            text_size.save(17, 20, p)
            self.assertEqual(text_size.load(p), {"ui": 17, "guide": 20})
            p.write_text("ui = 900\nguide = много\nчто-то ещё\n", encoding="utf-8")
            self.assertEqual(text_size.load(p), {"ui": 24, "guide": 12})


class TestSavedChat(unittest.TestCase):
    def test_round_trip_and_garbage(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "session.json"
            self.assertEqual(session.load(p), {})
            data = {"items": [{"who": "user", "text": "Привет"}], "draft": ""}
            session.save(p, data)
            self.assertEqual(session.load(p), data)
            for bad in ("{", "[]", '{"items": [1]}', '{"items": null}'):
                p.write_text(bad, encoding="utf-8")
                self.assertEqual(session.load(p), {}, bad)
            session.save(p, None)
            self.assertFalse(p.exists())


@unittest.skipUnless(bubble, "нет Pillow")
class TestBubbleOverChat(unittest.TestCase):
    """Облачко поверх чата (D-220)."""

    def test_only_bubble_is_opaque(self):
        pic = bubble.render({"quote": None, "remark": "Считаю повторы, не отвлекай!"},
                            22, 400, 900, (260, 200), 48, 400)
        im, (w, h) = pic["image"], pic["size"]
        self.assertLess(w, 900)                                  # рядом с облачком чат нажимается
        self.assertEqual(im.width, 400 + w)
        for corner in ((400, 0), (im.width - 1, 0), (im.width - 1, h - 1)):
            self.assertEqual(im.getpixel(corner)[3], 0)
        x, y, _ = pic["close"]
        self.assertEqual(im.getpixel((int(400 + x), int(y)))[3], 255)

    def test_no_x_server_means_plain_background(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":987"}):
            b = backdrop.Backdrop(1)
        self.assertIsNone(b.grab(0, 0, 10, 10))
        b.close()


class TestLinter(unittest.TestCase):
    def test_linter_clean(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "lint_concepts.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
