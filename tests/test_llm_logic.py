# -*- coding: utf-8 -*-
"""Тесты LLM-логики без сети (консенсус, вердикт, провайдер)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from critic import consensus, verdict  # noqa: E402
from critic.knowledge import load_labels, load_rubric  # noqa: E402
from critic.provider import Provider, ProviderError  # noqa: E402


def stub_items():
    return [
        {"facet": "ending", "axis": "ending_type", "value": "earned",
         "confidence": "high", "evidence": "он вошёл"},
        {"facet": "hook", "axis": "opening_line", "value": "weak",
         "confidence": "high", "evidence": "стояло утро"},
        {"facet": "theme", "axis": "theme_delivery", "value": "unclear",
         "confidence": "low", "evidence": ""},
    ]


class TestConsensus(unittest.TestCase):
    def setUp(self):
        self.labels = load_labels()

    def test_early_stop(self):
        items, meta = consensus.run_adaptive(
            None, None, self.labels, ["ending", "hook", "theme"], "",
            min_runs=2, max_runs=5, judge_fn=stub_items)
        self.assertEqual(meta["runs"], 2)      # два одинаковых прогона → стоп
        self.assertFalse(meta["maxed"])
        d = {(i["facet"], i["axis"]): i["value"] for i in items}
        self.assertEqual(d[("ending", "ending_type")], "earned")


class TestVerdict(unittest.TestCase):
    def test_polarity_and_order(self):
        labels, rubric = load_labels(), load_rubric()
        script = verdict.build(stub_items(), labels, rubric, local={"repeats": [("слово", 5)]})
        praise = {e["facet"] for e in script["praise_significant"] + script["praise_minor"]}
        crit = {e["facet"] for e in script["critique_significant"] + script["critique_minor"]}
        self.assertIn("ending", praise)      # earned → ok
        self.assertIn("hook", crit)          # weak → bad
        self.assertNotIn("theme", praise | crit)   # unclear — нейтрально
        self.assertIn("repetition", crit)    # локальный повтор → мелкая критика


class TestFewShotLimit(unittest.TestCase):
    def test_auto_rule(self):
        from critic.pipeline import few_shot_limit
        self.assertEqual(few_shot_limit({"few_shot_limit": "auto"}, 3), 6)   # зажим снизу
        self.assertEqual(few_shot_limit({}, 8), 12)                          # 1.5 * 8
        self.assertEqual(few_shot_limit({"few_shot_limit": "auto"}, 20), 24) # зажим сверху
        self.assertEqual(few_shot_limit({"few_shot_limit": 5}, 9), 5)        # число как есть


class TestAdvisorChat(unittest.TestCase):
    class _Stub:
        def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None):
            return ('{"reply":"Ага!","emotion":"умилена","intensity":3,'
                    '"suggest_analysis":true}')

    def test_chat_structured(self):
        from critic import advisor
        from critic.knowledge import load_concepts
        r = advisor.chat(self._Stub(), "x", load_concepts(), "вот рассказ")
        self.assertEqual(r["emotion"], "умилена")
        self.assertEqual(r["intensity"], 3)
        self.assertTrue(r["suggest"])
        self.assertEqual(r["reply"], "Ага!")

    def test_read_sections_second_call(self):
        from critic import advisor
        from critic.knowledge import load_concepts
        class Stub:
            def __init__(self): self.n = 0
            def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None):
                self.n += 1
                if self.n == 1:
                    return ('{"reply":"","emotion":"внимательна","intensity":2,'
                            '"read_sections":["Диалог"]}')
                return '{"reply":"Смотри §Диалог: показывай подтекст.","emotion":"скептична","intensity":2}'
        s = Stub()
        r = advisor.chat(s, "x", load_concepts(), "как писать диалог?", temperature=0.5)
        self.assertEqual(s.n, 2)                       # сделан доп. вызов за разделом
        self.assertIn("Диалог", r["reply"])
        self.assertEqual(r["emotion"], "скептична")

    def test_bad_emotion_falls_back(self):
        from critic import advisor
        from critic.knowledge import load_concepts
        class Bad(self._Stub):
            def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None):
                return '{"reply":"x","emotion":"злость","intensity":9}'
        r = advisor.chat(Bad(), "x", load_concepts(), "q")
        self.assertEqual(r["emotion"], "внимательна")   # не из меню → дефолт
        self.assertEqual(r["intensity"], 3)             # клампится


class TestProvider(unittest.TestCase):
    def test_no_key_raises(self):
        with self.assertRaises(ProviderError):
            Provider("https://router.requesty.ai/v1", "")


if __name__ == "__main__":
    unittest.main()
