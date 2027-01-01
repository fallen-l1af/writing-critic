# -*- coding: utf-8 -*-
"""Второй запрос судье, замысел и обрывы ответа (D-264)."""

import contextvars
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from critic import (case, checks, consensus, extracts, intent, judge, provider, selector, structures,  # noqa: E402
                    verdict)
from critic.knowledge import load_checks, load_concepts, load_intent, load_labels, load_rubric  # noqa: E402

STORY = ("Стояло утро. Анна вошла в тёмный дом и зажгла лампу.\n\n"
         "— Кто здесь? — спросила она. Никто не ответил, только скрипнула дверь.\n\n"
         "Потом приходил сосед, они поговорили, и Анна передумала уезжать.")
LABELS, CONCEPTS = load_labels(), load_concepts()
FULL = checks.extend(LABELS, CONCEPTS)


def plan(genre=("literary",), scale="short"):
    return checks.plan(LABELS, CONCEPTS, {"scale": scale, "genre": list(genre)})


def parse(**data):
    return {i["axis"]: i for i in checks.parse(data, plan(), FULL, STORY) if i["facet"] != checks.INTENT}


class TestPlan(unittest.TestCase):
    def test_genre_and_size_choose_the_questions(self):
        plain, horror = plan()["checks"], plan(["horror"])["checks"]
        self.assertIn("HOR-001", horror)
        self.assertNotIn("HOR-001", plain)
        unknown = plan(["unclear"])["checks"]                     # жанр не распознан — только общие
        self.assertIn("EDT-003", unknown)
        self.assertTrue(set(unknown) < set(plain) | set(horror))

    def test_every_concept_is_asked_once(self):
        first = {c for ax in structures.axis_index(LABELS).values() for c in ax.get("concepts") or []}
        for genre in ("comedy", "crime", "fantasy"):
            self.assertFalse(first & set(plan([genre])["checks"]))

    def test_tiny_story_is_not_asked_about_long_ones(self):
        def axes(scale):
            menu = selector.fit_labels(LABELS, CONCEPTS, {"scale": scale})
            return {a for _, a in structures.axis_index(menu)}
        self.assertFalse({"lie_believed", "midpoint_turn", "fit_hero-journey"} & axes("flash"))
        self.assertLessEqual({"on_the_nose", "opening_line", "agency"}, axes("flash"))
        self.assertIn("lie_believed", axes("short"))
        self.assertIn("midpoint_turn", axes("novella"))

    def test_request_names_everything_for_unfinished_answers(self):
        todo = plan()
        body = {"messages": checks.messages(todo, STORY)}
        want = [*todo["checks"], *todo["scales"], *(p["id"] for p in todo["parts"])]
        self.assertEqual(provider.must_name(body), want)
        self.assertTrue(provider.decided(body, ", ".join(want)))
        self.assertFalse(provider.decided(body, ", ".join(want[:-1])))

    def test_longest_request_fits_the_free_model(self):
        """Самый длинный рассказ с тремя самыми «дорогими» жанрами помещается в запрос: место уступают выписки (D-250)."""
        from critic import config, genre
        svc = next(iter(config.free_services().values()))
        story = "\n\n".join(f"Однажды к нам пришёл {n}. Потом {n} уехал на 5 лет в город, а в мае вернулся и решил ждать." * 2
                            for n in ("Марк", "Осип", "Лука", "Фома", "Пётр", "Глеб", "Иван", "Антон"))
        story += "\n\n" + "Он шёл и молчал. " * ((svc["story_max"] - len(story)) // 17)
        dear = sorted(genre.GENRES, key=lambda g: provider.size(checks.messages(plan([g]), "")))[-3:]
        for limit in (svc["request_max"], provider.size(checks.messages(plan(dear), story)) - 900,
                      provider.size(checks.messages(plan(dear), story)) - 2000):
            tight = checks.messages(plan(dear), story, limit)
            self.assertLessEqual(provider.size(tight), limit)
            self.assertIn(story, tight[1]["content"])


class TestAnswer(unittest.TestCase):
    def test_marks_become_labels(self):
        got = parse(weak={"PRS-013": "Стояло утро"}, good={"EDT-004": "скрипнула дверь"}, na=["NAR-010"])
        self.assertEqual([got[c]["value"] for c in ("PRS-013", "EDT-004", "NAR-010", "TEN-005")], ["weak", "good", "n/a", "ok"])
        self.assertEqual(got["PRS-013"]["facet"], "economy")

    def test_invented_quote_is_dropped(self):
        got = parse(weak={"PRS-013": "Был пасмурный вторник", "EDT-004": ""},
                    scales=[{"axis": "crisis_choice", "value": "easy", "evidence": "выдумка целиком"}])
        self.assertFalse({"PRS-013", "EDT-004", "crisis_choice"} & set(got))

    def test_absence_needs_no_quote_but_is_unsure(self):
        got = parse(scales=[{"axis": "crisis_choice", "value": "none", "evidence": ""},
                            {"axis": "knowledge", "value": "equal", "evidence": ""}])
        self.assertEqual((got["crisis_choice"]["value"], got["crisis_choice"]["confidence"]), ("none", "low"))
        self.assertEqual(got["knowledge"]["value"], "n/a")            # не хорошо и не плохо: говорить не о чем

    def test_other_shapes_of_the_same_answer(self):
        got = parse(weak=[{"PRS-013 Поздний вход": ["Стояло утро"]}], na=None, scales=None, intent="нет")
        self.assertEqual(got["PRS-013"]["evidence"], "Стояло утро")

    def test_intent_needs_a_quote_and_keeps_one_other(self):
        rows = [{"part": "feeling", "value": "fear", "evidence": "только скрипнула дверь",
                 "others": [{"value": "fear", "evidence": "Стояло утро"}, {"value": "warmth", "evidence": "нет такого"},
                            {"value": "wonder", "evidence": "Стояло утро"}, {"value": "sadness", "evidence": "Стояло утро"}]},
                {"part": "hero", "value": "fixed", "evidence": "нет такого места"}]
        items = checks.parse({"intent": rows}, plan(), FULL, STORY)
        guess = {i["axis"]: i for i in checks.split(items)[1]}
        self.assertEqual([o["value"] for o in guess["feeling"]["others"]], ["wonder"])
        self.assertNotIn("hero", guess)

    def test_story_without_an_end_is_seen_by_the_first_request(self):
        from critic import genre

        def told(**answer):
            model = mock.Mock(chat=lambda *_a, **_k: json.dumps({"question": "Уедет ли Анна?", "genre": ["drama", "нет такого"], **answer}))
            return genre.read(model, "m", STORY)
        genres, cut = told(answer="", stops="middle")
        self.assertEqual((genres, cut["value"], cut["asked"]), (["drama"], "unfinished", "Уедет ли Анна?"))
        self.assertEqual(cut["evidence"], "Потом приходил сосед, они поговорили, и Анна передумала уезжать.")
        self.assertEqual(told(answer="", stops="end")[1]["value"], "forgotten")
        self.assertEqual(told(answer="Анна передумала уезжать", stops="end")[1]["value"], "complete")
        self.assertIsNone(told(stops="end")[1])                                  # не ответила — не обвиняем
        found = checks.unfinished(cut, load_intent())
        self.assertEqual((found[0]["facet"], found[0]["axis"]), ("ending", "finished"))
        self.assertEqual(checks.unfinished({**cut, "value": "complete"}, load_intent()), [])
        guess = [{"facet": "intent", "axis": "finished", **cut}]
        script = verdict.build(found, FULL, load_rubric(), local={}, guess=guess)
        plan = {"paragraphs": []}
        self.assertIn("Читатель ждёт ответа: Уедет ли Анна?", case.brief(case.make(script, guess, {}, STORY, plan, "", {}, found)))

    def test_unreadable_answer_is_asked_again(self):
        heats = []

        class Model:
            def chat(self, _m, _msgs, temperature=0.0, **_k):
                heats.append(temperature)
                return "не JSON" if len(heats) < 2 else '{"weak": {}}'
        self.assertEqual(judge.ask_json(Model(), "m", []), {"weak": {}})
        self.assertEqual(heats, [0.0, 0.1])


class TestVotes(unittest.TestCase):
    @staticmethod
    def _run(value, *others):
        return [{"facet": "intent", "axis": "feeling", "value": value, "evidence": f"цитата {value}",
                 "others": [{"value": o, "evidence": f"цитата {o}"} for o in others]}]

    def _vote(self, *runs):
        seq = iter(runs)
        items, _ = consensus.run_adaptive(None, "m", {}, [], "", min_runs=len(runs), max_runs=len(runs),
                                          parallel_first=1, judge_fn=lambda: next(seq))
        return items[0]["value"], [o["value"] for o in items[0]["others"]]

    def test_other_reading_comes_from_all_runs(self):
        self.assertEqual(self._vote(self._run("fear", "sadness")), ("fear", ["sadness"]))
        self.assertEqual(self._vote(self._run("fear"), self._run("wonder"), self._run("fear")), ("fear", ["wonder"]))
        self.assertEqual(self._vote(self._run("fear"), self._run("fear")), ("fear", []))

    def test_only_the_unsettled_request_is_repeated(self):
        calm, wild = [], []
        one = lambda: calm.append(1) or [{"facet": "a", "axis": "x", "value": "yes", "evidence": ""}]      # noqa: E731
        two = lambda: wild.append(1) or [{"facet": "b", "axis": "y", "value": str(len(wild)), "evidence": ""}]  # noqa: E731
        items, meta = consensus.run_adaptive(None, "m", {}, [], "", min_runs=2, max_runs=4, judge_fn=[one, two])
        self.assertEqual((len(calm), len(wild), meta["runs"]), (2, 4, 4))
        self.assertEqual({i["axis"] for i in items}, {"x", "y"})


class TestIntent(unittest.TestCase):
    TABLE = load_intent()["excuses"]

    @staticmethod
    def _guess(**parts):
        return [{"facet": "intent", "axis": k.rstrip("_"), "value": v[0], "evidence": "цитата",
                 "others": [{"value": o, "evidence": "другая цитата"} for o in v[1:]]} for k, v in parts.items()]

    def _script(self, guess, *found):
        items = [{"facet": f, "axis": a, "value": v, "confidence": "high", "evidence": "цитата"} for f, a, v in found]
        return verdict.build(items, FULL, load_rubric(), guess=guess, excuses=self.TABLE)

    STAKES = ("tension-rhythm", "stakes", "flat")
    ARC = ("arc", "arc_type", "none")
    WEAK = ("economy", "PRS-013", "weak")

    def test_three_fates_of_a_remark(self):
        s = self._script(self._guess(feeling=["laughter", "sadness"], hero=["fixed"]), self.STAKES, self.ARC, self.WEAK)
        names = lambda k: [e["axis"] for e in s[k]]      # noqa: E731
        self.assertEqual((names("hidden"), names("otherwise")), (["arc_type"], ["stakes"]))
        self.assertIn("PRS-013", names("critique_significant") + names("critique_minor"))
        self.assertFalse({"arc_type", "stakes"} & set(names("critique_significant") + names("critique_minor")))
        self.assertEqual(s["otherwise"][0]["excuse"], ["feeling=laughter"])

    def test_no_guess_hides_nothing(self):
        s = self._script([], self.STAKES, self.ARC)
        self.assertEqual({e["axis"] for e in s["critique_significant"]}, {"stakes", "arc_type"})
        self.assertEqual(s["hidden"] + s["otherwise"], [])

    def test_unfinished_story_is_an_error_itself(self):
        s = self._script(self._guess(finished=["unfinished"]), ("ending", "finished", "unfinished"),
                         ("ending", "ending_type", "abrupt"))
        self.assertEqual([e["axis"] for e in s["critique_significant"]], ["finished"])
        self.assertEqual([e["axis"] for e in s["hidden"]], ["ending_type"])

class TestExtracts(unittest.TestCase):
    def test_told_talk_is_found_and_scene_is_not(self):
        self.assertEqual(extracts.told(STORY), ["Потом приходил сосед, они поговорили, и Анна передумала уезжать."])
        self.assertEqual(extracts.told("Они поговорили.\n\n— Уезжай, — сказал он.\n\n— Нет."), [])

    def test_facts_and_tense_stand_side_by_side(self):
        text = ("Пётр приехал в среду. Вечером Пётр сел и закурил. Он помолчал и ушёл.\n\n"
                "Утром он идёт по улице, думает и улыбается.\n\nА в пятницу Пётр сказал, что приехал вчера. Все молчали и ждали, никто не ушёл.")
        got = extracts.notes(text)
        self.assertIn("Пётр приехал в среду. / ", got)
        self.assertIn("А в пятницу Пётр сказал, что приехал вчера.", got)
        self.assertIn("почти везде прошедшее. Другое время здесь: Утром он идёт", got)


class TestCutAnswers(unittest.TestCase):
    BODY = {"model": "m", "temperature": 0.0, "messages": checks.messages(plan(), STORY)}
    ALL = ", ".join(provider.must_name(BODY))

    @staticmethod
    def _part(finish=None, **delta):
        return {"choices": [{"delta": delta, "finish_reason": finish}]}

    def _ask(self, *answers, body=None):
        seq, self.sent, self.told = iter(answers), [], []

        def urlopen(req, timeout):
            import io
            self.sent.append(json.loads(req.data))
            answer = next(seq)
            if isinstance(answer, int):
                raise provider.urllib.error.HTTPError(req.full_url, answer, "", {}, io.BytesIO(b"busy"))
            r = io.BytesIO("".join(f"data: {json.dumps(x)}\n\n" for x in answer).encode("utf-8"))
            r.headers = {"Content-Type": "text/event-stream"}
            return r

        def ask():
            provider.follow(self.told.append)
            return provider._post("https://b/v1", {}, body or self.BODY, 60, 1)
        with mock.patch.object(provider.urllib.request, "urlopen", urlopen), mock.patch.object(provider.time, "sleep"), \
                mock.patch.object(provider, "_cured", {}), mock.patch.object(provider, "_thinkers", set()):
            return contextvars.copy_context().run(ask)

    def setUp(self):
        for d in (provider._fresh, provider._ready):
            d.clear()

    def test_cut_answer_is_finished_from_thoughts(self):
        cut = [self._part(reasoning=self.ALL), self._part("length", content='{"weak": {')]
        good = [self._part("stop", content="{}")]
        self.assertEqual(self._ask(cut, good)["choices"][0]["message"]["content"], "{}")
        self.assertEqual(self.sent[1]["messages"][-1]["content"], provider.FINISH)
        self.assertIn("ответ оборвался, прошу дописать его по готовым раздумьям", self.told)
        early = [self._part("length", reasoning="начну с EDT-003")]
        self._ask(early, good)                                            # решено не всё: спрашиваем заново, чуть теплее
        self.assertEqual([b["temperature"] for b in self.sent], [0.0, 0.1])
        self.assertIn("ответ оборвался, спрашиваю ещё раз", self.told)

    def test_busy_service_does_not_lose_ready_thoughts(self):
        """«Подождите» на просьбу дописать: сперва ждём, и только через минуту считаем, что запрос велик."""
        cut, good = [self._part("length", reasoning=self.ALL)], [self._part("stop", content="{}")]
        self._ask(cut, 429, good)
        self.assertEqual([len(b["messages"]) for b in self.sent], [2, 4, 4])
        self._ask(cut, 429, 429, 429, good)
        self.assertEqual(([len(b["messages"]) for b in self.sent], self.sent[-1]["temperature"]), ([2, 4, 4, 4, 2], 0.1))

    def test_too_long_request_to_finish_goes_without_story(self):
        cut, good = [self._part("length", reasoning=self.ALL + " Ещё раз: " * 9)], [self._part("stop", content="{}")]
        first, last = self.BODY["messages"]
        body = {**self.BODY, "messages": [first, {**last, "content": last["content"] + '\n\nТЕКСТ:\n"""\n' + "Дождь шёл. " * 40 + '\n"""\n\nОтветь.'}]}
        full = provider.size(body["messages"]) + len(self.ALL) + 90 + len(provider.FINISH)
        for limit, sent, told in ((full, [2, 4], True), (full - 1, [2, 4], False), (len(self.ALL), [2, 2], True)):
            with mock.patch.object(provider, "_limits", {("https://b/v1", body.get("model")): limit}):
                self._ask(cut, good, body=body)
            self.assertEqual(([len(b["messages"]) for b in self.sent], "Дождь" in self.sent[-1]["messages"][1]["content"]), (sent, told))
            if not told:
                self.assertIn("Ответь.", self.sent[-1]["messages"][1]["content"])
                self.assertLessEqual(provider.size(self.sent[-1]["messages"]), limit)
        talk = [{"role": "user", "content": "РАССКАЗ:\n<<<\nДождь шёл.\n>>>\n\nРЕПЛИКА"}]
        self.assertEqual(provider.without_story(talk)[0]["content"], "РАССКАЗ:\nТЕКСТ убран, нужные места — в заметках.\n\nРЕПЛИКА")

    def test_cut_voice_is_left_as_is(self):
        body = {"model": "m", "temperature": 0.0, "messages": [{"role": "user", "content": "напиши отзыв"}]}
        got = self._ask([self._part("length", content="Ой, как")], body=body)
        self.assertEqual((got["choices"][0]["message"]["content"], len(self.sent)), ("Ой, как", 1))

    def test_claude_gets_more_room(self):
        body = {**{k: v for k, v in self.BODY.items() if k != "temperature"}, "max_tokens": 16000}
        say = lambda t, stop: [{"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}},      # noqa: E731
                               {"type": "message_delta", "delta": {"stop_reason": stop}}, {"type": "message_stop"}]
        got = self._ask(say("{", "max_tokens"), say("{}", "end_turn"), body=body)
        self.assertEqual(got["content"][0]["text"], "{}")
        self.assertEqual([b["max_tokens"] for b in self.sent], [16000, provider.LONGER])

    def test_failed_review_keeps_ready_answers(self):
        good = [self._part("stop", content="{}")]
        self._ask(good)
        provider.settle(False)                                            # второй запрос сорвался
        self._ask()
        self.assertEqual(self.sent, [])                                   # этот ответ уже есть
        provider.settle(True)
        self._ask(good)
        self.assertEqual(len(self.sent), 1)


class TestWordy(unittest.TestCase):
    def test_only_clear_excess_is_told(self):
        from critic import analyzer, lang
        lp, rubric = lang.load("ru"), load_rubric()
        found = lambda t: {e["axis"] for e in verdict.build([], LABELS, rubric, local=analyzer.analyze(t, lp))["critique_minor"]}  # noqa: E731
        self.assertIn("filters", found("Он увидел дом. Он услышал шаги. Ему казалось, что дверь дышит. Он почувствовал холод."))
        self.assertIn("adverbs", found("— Да, — тихо сказал он.\n\n— Нет, — ответила она громко.\n\n— Да, — сердито буркнул он.\n\n"
                                       "— Нет, — спокойно ответила она."))
        self.assertFalse({"filters", "adverbs", "nominals"} & found(STORY))


class TestData(unittest.TestCase):
    def test_every_weak_place_can_be_explained(self):
        notes = case.explain(FULL, CONCEPTS)
        for (facet, axis), ax in structures.axis_index(FULL).items():
            for value in ax["polarity"].get("bad", []) if ax.get("polarity") else []:
                for text in notes[axis].values():
                    self.assertTrue(text.get(value) if isinstance(text, dict) else text, (facet, axis, value))

if __name__ == "__main__":
    unittest.main()
