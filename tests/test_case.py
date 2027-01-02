# -*- coding: utf-8 -*-
"""Память чата о разборе и поправка замысла (critic/case.py, critic/advisor.py). Запуск: python -m unittest discover -s tests"""

import json
import re
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from critic import advisor, case, checks, focus, verdict  # noqa: E402
from critic.knowledge import load_concepts, load_intent, load_labels, load_rubric, load_voice  # noqa: E402

CONCEPTS, INTENT, TABLE = load_concepts(), load_intent(), load_voice()
FULL = checks.extend(load_labels(), CONCEPTS)
NOTES = case.explain(FULL, CONCEPTS)
STORY = ("Дед Матвей сидел на причале и смотрел на море. Он каждый день чинил одну и ту же лодку.\n\n"
         "— Уедешь? — спросил сосед. Дед махнул рукой и снова взялся за молоток.\n\n"
         "Ночью лодку унесло. Утром дед начал строить новую, точно такую же.\n\nВода была холодная, и чайки кричали над причалом.")
FACET = {ax: f for f, d in FULL["facets"].items() for ax in (a["id"] for a in d["axes"])}


def item(axis, value, evidence, confidence="high"):
    return {"facet": FACET[axis], "axis": axis, "value": value, "evidence": evidence, "confidence": confidence}


ITEMS = [item("change_evidence", "no-change", "точно такую же"), item("arc_type", "none", "снова взялся за молоток"),
         item("stakes", "flat", "Ночью лодку унесло"), item("opening_line", "strong", "Дед Матвей сидел на причале"),
         item("subtext", "rich", "Дед махнул рукой"), item("show_tell", "tell-led", "смотрел на море")]
GUESS = [{"facet": "intent", "axis": p, "value": v, "evidence": e, "confidence": "high"}
         for p, v, e in (("hero", "fixed", "точно такую же"), ("feeling", "sadness", "Ночью лодку унесло"))]


def make(items=ITEMS, guess=GUESS, review="[задумчива] Мне жалко деда.\n\n[внимательна] Пробегись ещё раз."):
    form = {"scale": "short-story", "genre": ["drama"]}
    script = verdict.build(items, FULL, load_rubric(), local={}, guess=guess, excuses=INTENT["excuses"])
    return case.make(script, guess, form, STORY, focus.plan(script, guess, form, TABLE, STORY), review, NOTES, items)


class Model:
    """Отвечает по очереди заготовленным и запоминает запросы."""
    def __init__(self, *answers, request_max=None):
        self.answers, self.asked, self.request_max = list(answers), [], request_max

    def chat(self, model, messages, **_k):
        self.asked.append(messages[0]["content"] + messages[1]["content"])
        return json.dumps(self.answers.pop(0), ensure_ascii=False)


def talk(model, query, c, **k):
    return advisor.chat(model, "m", CONCEPTS, query, case=c, **k)


class TestCase(unittest.TestCase):
    def test_used_images_are_named(self):
        """Сравнение из прошлого ответа код называет в запросе: «не повторяй» модель не слушает (D-284)."""
        m = Model({"reply": "Да."}, {"reply": "Да."})
        talk(m, "а дальше?", make(), history=["Пользователь: как старый сапог?", "Критик: Середина дряблая, как старый растянутый носок! Я видела, как Вера ушла. Он вредный, как и в первой строчке."])
        self.assertIn("не повторяй ни их, ни похожие: старый растянутый носок.", m.asked[0])
        talk(m, "а дальше?", make(), history=["Критик: Мне жалко деда."])
        self.assertNotIn("СРАВНЕНИЯ УЖЕ БЫЛИ", m.asked[1])

    def test_survives_saving_and_does_not_change(self):
        c = make()
        self.assertEqual(json.loads(json.dumps(c, ensure_ascii=False)), c)
        before = json.dumps(c, ensure_ascii=False)
        case.brief(c), case.correct(c, {"hero": "changes"}), case.tell(c, [1])
        self.assertEqual(json.dumps(c, ensure_ascii=False), before)

    def test_brief_speaks_words_not_codes(self):
        c = {**make(), "said": []}
        text = case.brief(c)
        self.assertNotRegex(text.replace("intent", ""), r"[a-z]{3,}")
        self.assertNotIn("[задумчива]", text)
        for part in ("ТВОЙ ОТЗЫВ", "ЗАДУМКА", "С ЧЕГО НАЧАТЬ ПРАВКУ", "ЕЩЁ НЕ СКАЗАНО", "НА МЕСТЕ", "почему важно:", "что сделать:"):
            self.assertIn(part, text)
        self.assertRegex(case.brief(make()), r"ГЛАВНЫЕ МЕСТА ДЛЯ ПРАВКИ.*\n1\. .+Придумать: ")      # и то, о чём уже сказано в отзыве
        bad, good = text.split("ЧТО УДАЛОСЬ")
        self.assertIn("не становится страшнее", bad)
        self.assertNotIn("первая строка сразу цепляет", bad)
        self.assertIn("первая строка сразу цепляет", good)
        counted = {"facet": "repetition", "axis": "repeats", "value": "лодка×9", "evidence": "", "severity": 0.2, "level": "minor"}
        self.assertIn("близко: лодка — одной", case.brief({**c, "critique": [counted, *c["critique"]]}).split("МЕЛОЧЬ, напоследок")[1])
        self.assertIn("ничего: всё, что мешало, уже в отзыве", case.brief({**c, "critique": []}))

    def test_important_first_and_told_leaves_the_list(self):
        c = {**make(), "said": []}
        places = case.unsaid(c)
        weights = [e["severity"] for p in places for e in p["found"][:1] if "win" not in e]
        self.assertEqual(weights, sorted(weights, reverse=True))
        self.assertIn("win", places[-1]["found"][0])
        counted = {"facet": "repetition", "axis": "repeats", "value": "лодка×9", "evidence": "", "severity": 0.2, "level": "minor"}
        self.assertEqual(case.unsaid({**c, "critique": [counted, *c["critique"]]})[-1]["found"][0]["axis"], "repeats")
        after = case.tell(c, [1, 99, 0])
        self.assertEqual(len(after["said"]), 1)
        self.assertEqual([p["theme"] for p in case.unsaid(after)], [p["theme"] for p in places[1:]])

    def test_talk_knows_the_whole_review(self):
        calm = [item("knowledge", "reader-more", "Дед махнул рукой"), item("tense", "past", "Дед махнул рукой"), item("reliability", "unclear", "")]
        guess = [{**GUESS[0], "others": [{"value": "changes", "evidence": "снова взялся за молоток"}]}, GUESS[1]]
        c = make([*ITEMS, *calm], guess)
        self.assertEqual({e["axis"] for e in c["neutral"]} & {"knowledge", "tense", "reliability"}, {"knowledge", "tense"})
        self.assertIn("- читатель знает больше героя — «Дед махнул рукой», ".split(",")[0], "\n".join(case.rest(c)))
        text = case.brief(c)
        self.assertIn("а может быть: герой должен стать другим", text)
        self.assertIn("Жанр: драма", text)
        self.assertIn("читатель знает больше", case.about(c, "А что знает читатель?"))
        self.assertEqual(case.about(c, "Расскажи ещё что-нибудь про мой рассказ"), "")
        old = {k: v for k, v in c.items() if k != "neutral"}
        self.assertNotIn("ФАКТЫ", "\n".join(case.rest(old)))

    def test_every_place_has_a_number(self):
        with mock.patch.object(case, "WEAK", 1), mock.patch.object(case, "WINS", 1):
            c = make(review="")
            n = len(case.unsaid(c))
            text = case.brief(c) + "\n" + "\n".join(case.rest(c))
            self.assertEqual({int(x) for x in re.findall(r"(?m)^(\d+)\. ", text)}, set(range(1, n + 1)))
            self.assertIn("ОСТАЛЬНОЕ", "\n".join(case.rest(c)))
            self.assertNotIn("ОСТАЛЬНОЕ", "\n".join(case.rest(c, full=True)))
        self.assertEqual(case.fit(["ЗАГОЛОВОК:", "- длинная строка"], 15), "")

    def test_optional_is_not_a_flaw(self):
        text = case.brief(make([*ITEMS, item("symbolism", "none", "")], review=""))
        bad = focus.words({"axis": "symbolism", "value": "none"}, TABLE)
        self.assertTrue(bad)
        flaws, rest = text.split("ЧТО УДАЛОСЬ")
        self.assertNotIn(bad, flaws)
        self.assertIn(bad, rest.split("МОЖНО ПОПРОБОВАТЬ")[1])
        blunt = case.brief(make([*ITEMS, item("symbolism", "on-the-nose", "Дед махнул рукой")], review=""))
        self.assertNotIn("МОЖНО ПОПРОБОВАТЬ", blunt)                 # «слишком прямо» — настоящий недостаток

    def test_failed_review_leaves_everything_unsaid(self):
        self.assertEqual(make(review="")["said"], [])
        self.assertNotIn("ТВОЙ ОТЗЫВ", case.brief(make(review="")))

    def test_long_story_comes_in_excerpts(self):
        c = {**make(), "story": STORY + "\n\n" + "Шёл дождь. " * 3000}
        self.assertIn("ОТРЫВКИ РАССКАЗА", case.story(c, 30000))
        self.assertIn(c["story"].strip(), case.story(c, 10 ** 6))          # у платной модели предела нет
        self.assertLessEqual(len(case.story(c, 3000)), 3200)
        self.assertEqual(case.story({**c, "story": "Шёл дождь. " * 3000}, 10), "")


class TestCorrection(unittest.TestCase):
    def axes(self, c):
        s = case._script(c)
        return {e["axis"] for e in s["critique_significant"] + s["critique_minor"]}

    def test_remarks_come_back_and_leave_again(self):
        c = make()
        self.assertNotIn("arc_type", self.axes(c))                                    # герой нарочно прежний
        new, news = case.correct(c, {"hero": "changes"})
        self.assertIn("arc_type", self.axes(new))
        self.assertIn("ДОБАВЛЯЕШЬ", news)
        self.assertIn("придумай пример", news)
        self.assertIn(TABLE["guess"]["hero"]["fixed"], news)
        self.assertNotRegex(news, r"[a-z]")
        self.assertIn("arc_type", new["said"])
        self.assertIn("ЧТО ТЕБЯ СБИЛО: «точно такую же»", news)
        back, news = case.correct(new, {"hero": "fixed"})
        self.assertEqual(self.axes(back), self.axes(c))
        self.assertIn("СНИМАЕШЬ", news)

    def test_plan_that_the_text_does_not_show(self):
        """Критик записал «не меняется» нейтрально: ни удача, ни ошибка. Слова автора делают это главным."""
        new, news = case.correct(make(), {"hero": "changes"})
        self.assertIn("в тексте перемены не видно", news.split("ДОБАВЛЯЕШЬ")[0])
        self.assertIn("НАЧАТЬ ПРАВКУ ТЕПЕРЬ С ЭТОГО: придумать поступок", news)
        self.assertIn("в тексте перемены не видно", case.brief(new))
        self.assertNotIn("ЗАДУМАНО ОДНО", case.brief(make()))
        cut = {"facet": "ending", "axis": "finished", "value": "unfinished", "evidence": "Ночью лодку унесло", "confidence": "high"}
        self.assertIn("НАЧАТЬ ПРАВКУ ПО-ПРЕЖНЕМУ С ЭТОГО", case.correct(make([*ITEMS, cut]), {"hero": "changes"})[1])

    def test_author_cut_the_story_on_purpose(self):
        cut = {"facet": "ending", "axis": "finished", "value": "unfinished", "evidence": "Ночью лодку унесло", "confidence": "high"}
        c = make([*ITEMS, cut])
        self.assertIn("finished", self.axes(c))
        new, news = case.correct(c, {"ending": "cut"})
        self.assertNotIn("finished", self.axes(new))
        self.assertIn("пока он похож на случайный", news)
        self.assertNotIn("finished", self.axes(case.correct(c, {"ending": "open"})[0]))
        self.assertIn("finished", self.axes(case.correct(c, {"ending": "closed"})[0]))

    def test_what_harms_any_story_stays(self):
        new, _ = case.correct(make(), {"feeling": "laughter"})
        self.assertNotIn("stakes", self.axes(new))                                    # смешному бояться незачем
        self.assertIn("show_tell", self.axes(new))

    def test_same_guess_changes_nothing(self):
        _, news = case.correct(make(), {"hero": "fixed"})
        self.assertIn("ты так и думала", news)
        self.assertIn("остаются прежними", news)

    def test_author_is_not_doubted(self):
        new, _ = case.correct(make(), {"feeling": "warmth", "ending": "closed"})
        script = case._script(new)
        self.assertNotIn((case._plan(new, script)["other"] or {}).get("part"), ("feeling", "ending"))
        self.assertIn("это сказал сам автор", case.brief(new))

    def test_only_answers_from_the_menu(self):
        self.assertEqual(case.changes([{"part": "hero", "value": "changes"}, {"part": "hero2", "value": "x"}, "hero", {"part": "feeling", "value": "скука"}]),
                         {"hero": "changes"})
        self.assertEqual(case.changes({"part": "finished", "value": "complete"}), {})
        self.assertEqual(case.changes(None), {})
        for part, values in ((p["id"], p["values"]) for p in INTENT["parts"] if not p.get("first")):
            for v in values:                                                          # каждую поправку можно посчитать
                case.correct(make(), {part: v})


class TestTalk(unittest.TestCase):
    def test_plain_question_is_one_request(self):
        m = Model({"reply": "Вот что я заметила: дед «смотрел на море».", "emotion": "внимательна", "told": [1]})
        c = {**make(), "said": []}
        r = talk(m, "расскажи ещё", c)
        self.assertEqual(len(m.asked), 1)
        self.assertIn(STORY, m.asked[0])
        self.assertIn("ЧАСТИ ЗАДУМКИ", m.asked[0])
        self.assertEqual(len(r["case"]["said"]), 1)
        self.assertEqual(r["ids"], [focus.article(case.unsaid(c)[0]["found"][0])])
        self.assertEqual(talk(Model({"reply": "Привет!"}), "привет", c)["ids"], [])

    def test_correction_takes_two_requests(self):
        m = Model({"reply": "Ой!", "intent": [{"part": "hero", "value": "changes"}]}, {"reply": "Тогда всё иначе!", "emotion": "восторг"})
        r = talk(m, "нет, герой меняется", make())
        self.assertEqual((len(m.asked), r["reply"], r["emotion"]), (2, "Тогда всё иначе!", "восторг"))
        self.assertIn("ДОБАВЛЯЕШЬ", m.asked[1])
        self.assertNotIn("ЧАСТИ ЗАДУМКИ", m.asked[1])
        self.assertTrue(any(g.get("author") for g in r["case"]["guess"]))
        self.assertTrue(r["ids"])

    def test_fits_the_free_model(self):
        long = {**make(), "story": "\n\n".join([STORY] + ["Шёл дождь, и дед молчал. " * 40] * 19)}
        m = Model({"reply": "", "read_sections": ["Диалог", "Сюжет", "Герой"]}, {"reply": "Да."}, request_max=35000)
        talk(m, "как писать диалог?", long, history=["Пользователь: " + "а" * 1000] * 6, persona_text="п" * 4000)
        self.assertEqual(len(m.asked), 2)
        self.assertLessEqual(max(map(len, m.asked)), 35000)

    def test_quotes_and_gender(self):
        m = Model({"reply": "Ты показал, как дед «улетел на Марс», а ведь он «сидел на причале»."})
        self.assertEqual(talk(m, "?", make(), user={"gender": "n"})["reply"], "Ты показал(а), как дед улетел на Марс, а ведь он «сидел на причале».")

    def test_articles_by_name(self):
        m = Model({"reply": "Есть §DIA-005 «У каждого своя речь», и ещё [MEL-001]. Или §Подтекст. Круто, что уточнил! Ты прав, решай сам."})
        reply = talk(m, "?", make())["reply"]
        self.assertEqual(reply, "Есть «У каждого своя речь», и ещё (в методичке: «Мелодрама»). Или «Подтекст». Круто, что уточнил(а)! Ты прав(а), решай сам(а).")
        self.assertEqual([c for _, _, c in advisor.guide.refs(reply)], ["DIA-005", "MEL-001", "DIA-001"])
        self.assertEqual(advisor.guide.uncoded("В §Тема говорится"), "В разделе «Тема» говорится")
        self.assertEqual(advisor.guide.uncoded("А в §Решающем выборе герой сам"), "А в статье «Решающий выбор» герой сам")

    def test_old_chat_and_no_story(self):
        m = Model({"reply": "Привет!"}, {"reply": "Помню."})
        self.assertIsNone(advisor.chat(m, "m", CONCEPTS, "привет")["case"])
        advisor.chat(m, "m", CONCEPTS, "а что было?", brief="прежний конспект")
        self.assertIn("прежний конспект", m.asked[1])
        self.assertNotIn("told", m.asked[1])


if __name__ == "__main__":
    unittest.main()
