# -*- coding: utf-8 -*-
"""Отзыв по плану абзацев: что спрашивает голос и что код делает с ответом (critic/voice.py)."""

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import critic.provider as prov  # noqa: E402
from critic import focus, guide, quotes, session, voice  # noqa: E402
from critic.knowledge import load_voice  # noqa: E402
from test_focus import GUESS, PRAISE, bad  # noqa: E402

TABLE = load_voice()
STORY = "Старик сидел на причале.\n\nОн обняла бы весь мир, да дед ворчал как всегда. «Ну и пусть», — сказал он.\n\nЛодка ушла без него."


def plan(critique=(), scale="short", **kw):
    script = {"praise_significant": PRAISE, "praise_minor": [], "critique_significant": [{**e, "facet": "arc"} for e in critique], "critique_minor": [], **kw}
    return focus.plan(script, GUESS, {"scale": scale}, TABLE, STORY if scale == focus.TINY else STORY + " слово" * focus.SHORT)


def answer(p, moods=None, last="Набери вопрос и нажми «Поболтать»!", body="Дед ворчал, и это важно. "):
    n = len(p["paragraphs"])
    marks = [f" [Ц{b['quote']['n']}]" if b.get("quote") else "" for b in p["paragraphs"]]
    return "\n\n".join(f"[{(moods or ['восторг'] * n)[i]}] Абзац {i}. {body}{marks[i]}{last if i == n - 1 else ''}" for i in range(n))


class P:
    request_max = None

    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def chat(self, model, msgs, **kw):
        self.seen.append(msgs)
        return self.answers.pop(0)


def compose(p, pl, **kw):
    kw = {"story": STORY, "table": TABLE, **kw}
    return voice.compose(p, "m", pl, **kw)


class TestBrief(unittest.TestCase):
    def test_quotes_are_whole(self):
        story = "Дед сидел. На его старом окне краснела герань. Старый дед молчал, пока за тонкой стеной очень громко спорили о цене двое подвыпивших соседей. Он запер старый сарай."
        self.assertEqual(voice.whole("На его старом окне краснела", story), "На его старом окне краснела герань")
        self.assertEqual(voice.whole("Старый дед молчал, пока за", story), "Старый дед молчал")
        self.assertEqual(voice.whole("чужие слова", story), "чужие слова")
        self.assertEqual(voice._unbroken("Вот «на его старом окне краснела» — и хорошо.", story), "Вот «На его старом окне краснела герань» — и хорошо.")
        for fine in ("Вот «на его старом окне краснела» герань.", "Там «Дед сидел».", "«Он запер» и всё."):
            self.assertEqual(voice._unbroken(fine, story), fine)

    def test_glued_quote_gives_its_longer_part(self):
        story = "В кресле сидит сам дед, старый и седой. У ног его лежит на ковре рыжий пёс."
        self.assertEqual(voice.piece("сидит сам дед... лежит на ковре рыжий пёс", story), "лежит на ковре рыжий пёс")
        self.assertEqual(voice.piece("нет такого... и такого нет", story), "нет такого... и такого нет")

    def test_two_wild_ideas(self):
        for scale in ("short", "micro-fiction"):
            pl = plan(scale=scale)
            last = voice.brief(pl, TABLE, "Дед.").split("АБЗАЦ ")[-1]
            self.assertEqual((last.count("ПЕРВАЯ ИДЕЯ"), last.count("ВТОРАЯ ИДЕЯ")), (1, 1))
            pl["other"] = None                              # другой догадки нет — идеи всё равно две
            last = voice.brief(pl, TABLE, "Дед.").split("АБЗАЦ ")[-1]
            self.assertEqual((last.count("ПЕРВАЯ ИДЕЯ"), last.count("ВТОРАЯ ИДЕЯ"), last.count(voice.BUTTON)), (1, 1, 1))

    def test_first_word_of_quote_is_not_doubled(self):
        self.assertEqual(voice._once("Он ушёл, когда «Когда погас свет в доме», и всё."), "Он ушёл, когда «погас свет в доме», и всё.")
        self.assertEqual(voice._once("Вот «Когда погас свет», и ещё: он «Он»."), "Вот «Когда погас свет», и ещё: он «Он».")
        self.assertEqual(voice._own_words("Она могла бы сказать: «Смотри, море дышит!», и он вспомнит.", "Дед."), "Она могла бы сказать: „Смотри, море дышит!“, и он вспомнит.")

    def test_hint_says_what_worries(self):
        p = focus.plan({"praise_significant": [], "praise_minor": [], "critique_minor": [], "otherwise": [], "critique_significant": [
            {"facet": "f", "axis": "stakes", "value": "flat", "severity": 1.0, "level": "significant", "evidence": "Дед махнул рукой"}]}, [], {}, TABLE, "Дед махнул рукой. " * 80)
        intent = voice.brief(p, TABLE, "Дед махнул рукой. " * 80).split("АБЗАЦ 2")[0]
        self.assertRegex(intent, "«мне не даёт покоя, что…»: «Дед махнул рукой» .*" + TABLE["words"]["stakes"]["bad"]["flat"])

    def test_invented_line_keeps_other_quotes(self):
        got = voice._own_words("Пусть она скажет: «Море сегодня дышит», и он вспомнит «что-то своё». Вот тут: «Дед махнул ногой сердито».", "Дед махнул рукой.")
        self.assertEqual(got, "Пусть она скажет: „Море сегодня дышит“, и он вспомнит что-то своё. Вот тут: Дед махнул ногой сердито.")

    def test_gender_of_unknown_author(self):
        for said, want in (("Готов к безумной идее?", "Готов(а) к безумной идее?"), ("Ну что, ты готов услышать её?", "Ну что, ты готов(а) услышать её?"),
                           ("Всё, что обещала в начале, сбылось.", "Всё, что обещал(а) в начале, сбылось."), ("Дед был готов к буре. Он ждал.", "Дед был готов к буре. Он ждал."),
                           ("Всё, что обещал в начале рассказ, сбылось.", "Всё, что обещал в начале рассказ, сбылось."),
                           ("если ты генерал, то ты победил", "если ты генерал, то ты победил(а)")):
            self.assertEqual(voice.no_gender(said, {"gender": "n"}), want)
            self.assertEqual(voice.no_gender(said, {"gender": "m"}), said)
        self.assertEqual(voice.no_gender("Ты показал финал. Готов к идее? Там «ты убил его». Ты прав.", {"gender": "f"}), "Ты показала финал. Готова к идее? Там «ты убил его». Ты права.")

    def test_author_gender_in_hard_verbs(self):
        """(сказано, мужчине, женщине, пол не указан); D-284."""
        for said, m, f, n in (
                ("если бы ты зашла в магазин, а очнулась на сцене", "если бы ты зашёл в магазин, а очнулся на сцене", None, "если бы ты зашёл(а) в магазин, а очнулся(-ась) на сцене"),
                ("ты не просто пошёл, а нашёл", None, "ты не просто пошла, а нашла", "ты не просто пошёл(а), а нашёл(а)"),
                ("ты вернулся", None, "ты вернулась", "ты вернулся(-ась)"), ("ты помогла ей", "ты помог ей", None, "ты помог(ла) ей"),
                ("ты вышла и принесла", "ты вышел и принёс", None, "ты вышел(а) и принёс(ла)"), ("ты привёл героя", None, "ты привела героя", "ты привёл(а) героя"),
                ("ты пошёл(а) дальше", "ты пошёл дальше", "ты пошла дальше", None), ("ты сама решила", "ты сам решил", None, "ты сам(а) решил(а)"),
                ("Ты права, он ушёл.", "Ты прав, он ушёл.", None, "Ты прав(а), он ушёл."), ("ты показал, как Коля сидел и ломал спички", None,
                 "ты показала, как Коля сидел и ломал спички", "ты показал(а), как Коля сидел и ломал спички")):
            for g, want in (("m", m), ("f", f), ("n", n)):
                self.assertEqual(voice.no_gender(said, {"gender": g}), want or said, g)
        for alone in ("Вера зашла, а Коля вернулся", "пусть скажет: „ты решила ехать“", "в тексте «ты зашла»", "ты без школы", "ты видишь его силы"):
            for g in "mfn":
                self.assertEqual(voice.no_gender(alone, {"gender": g}), alone)

    def test_openers_do_not_address_the_author(self):
        """Начало абзаца не знает ни пола автора, ни «ты» или «вы»: «готов ли автор» выходило мужским родом."""
        for kind, ways in TABLE["openers"].items():
            for w in ways:
                self.assertNotRegex(w, r"(?i)\bготов\b|\bавтор(?! возьмётся)", kind)

    def test_whole_scene_is_not_a_quote(self):
        scene = "Дед сидел у окна. Чайник давно остыл, а он всё смотрел на дорогу. По ней никто не шёл, и снег на ней лежал ровный, как скатерть."
        asked = ["Чайник давно остыл", "снег на ней лежал ровный"]
        self.assertEqual(voice._short(f"Вот: «{scene}» Да.", asked), "Вот: «снег на ней лежал ровный» Да.")
        for fine in ("Вот: «Чайник давно остыл, а он всё смотрел на дорогу».", f"«{scene}»"):
            self.assertEqual(voice._short(fine, asked if fine.startswith("Вот") else ["другое"]), fine)

    def test_every_paragraph_tells_what_to_say(self):
        pl = plan([bad("agency", "low", evidence="сидел на причале")], otherwise=[{**bad("roundness", "flat"), "excuse": ["hero=fixed"]}])
        p = P(answer(pl))
        compose(p, pl)
        ask = p.seen[0][1]["content"]
        self.assertEqual(len(re.findall(r"(?m)^АБЗАЦ \d", ask)), len(pl["paragraphs"]))
        for part in ("Старик сидел на причале.", "с героем всё случается", "какое решение герой примет сам", "ЗАДАНИЕМ", "нажать кнопку «Поболтать»",
                     "если ты промахнулась", "Не цитируй писателей по памяти"):
            self.assertIn(part, ask)
        self.assertNotRegex(re.sub("«[^»]*»", "", ask.split("ПЛАН ОТЗЫВА")[1]), r"[a-z]+_[a-z]+|\b[A-Z]{3}-\d")           # коды голос повторил бы в отзыве

    def test_advice_knows_what_the_hero_needs_later(self):
        pl = plan([bad("agency", "low")])
        self.assertEqual(pl["needed"], ["цитата climax", "цитата ending_type"])
        p = P(answer(pl))
        compose(p, pl)
        self.assertRegex(p.seen[0][1]["content"], r"(?s)не должен им мешать.*цитата climax")

    def test_neighbours_have_different_moods(self):
        for critique in ([], [bad("agency", "low")], [bad("agency", "low"), bad("exposition_load", "heavy")]):
            seen = {}
            moods = [voice.mood(b, seen) for b in plan(critique)["paragraphs"]]
            self.assertTrue(all(a != b for a, b in zip(moods, moods[1:])), moods)
            self.assertLessEqual(set(moods), set(voice.EMOTIONS))

    def test_long_quote_is_cut_to_real_words(self):
        q = "Он долго смотрел на воду, потом встал, взял старую удочку и пошёл домой, ни разу не оглянувшись на причал"
        self.assertIn(voice.piece(q), q)
        self.assertLessEqual(len(voice.piece(q).split()), voice.PIECE)
        self.assertEqual(voice.piece("— Ну и пусть"), "Ну и пусть")
        one = " ".join(f"слово{i}" for i in range(20))
        self.assertEqual(voice.piece(one), " ".join(one.split()[:voice.PIECE]))

    def test_place_and_excerpt(self):
        self.assertEqual(voice.place("Лодка ушла", STORY), "«Ну и пусть», — сказал он. Лодка ушла без него.")
        self.assertEqual(voice.place("нет такого", STORY), "")
        long = "\n\n".join(["Начало."] + [f"Абзац {i}. " + "а" * 90 for i in range(50)] + ["Конец."])
        got = voice.excerpt(long, ["Абзац 30."], 300)
        self.assertEqual([x[:9] for x in got.split("\n\n")], ["Начало.", "[…]", "Абзац 30.", "[…]", "Конец."])
        self.assertLessEqual(len(voice.excerpt(long, [f"Абзац {i}." for i in range(50)], 1000)), 1200)


class TestAnswer(unittest.TestCase):
    def test_code_sets_the_moods(self):
        pl = plan([bad("agency", "low")])
        out = compose(P(answer(pl)), pl)
        blocks = voice.split_emotions(out)
        self.assertEqual(len(blocks), len(pl["paragraphs"]))
        self.assertEqual([m for m, _ in blocks][0], "задумчива")
        untagged = re.sub(r"\[восторг\] ", "", answer(pl))                      # забыла метки, но абзацы на месте
        self.assertEqual(compose(P(untagged), pl), out)

    def test_only_story_words_stay_in_quotes(self):
        pl = plan()
        text = answer(pl, body="Он «сидел на причале», «дед ворчал как всгда», а потом «улетел на Марс». Это §STR-001 agency.low. ")
        out = compose(P(text), pl)
        self.assertIn("«сидел на причале»", out)
        self.assertIn("«дед ворчал как всегда»", out)
        self.assertIn("потом улетел на Марс.", out)
        self.assertIn("«Поболтать»", out)
        self.assertNotRegex(out, r"[A-Za-z§]")

    def test_author_of_unknown_gender(self):
        pl = plan()
        text = answer(pl, body="Ты так круто показал финал, а он сказал своё. Ты рисуешь финал. ")
        self.assertIn("Ты так круто показал(а) финал, а он сказал своё. Ты рисуешь финал.", compose(P(text), pl, user={"gender": "n"}))
        self.assertIn("Ты так круто показал финал", compose(P(text), pl, user={"gender": "m"}))

    def test_articles_in_every_paragraph_but_the_first(self):
        pl = plan([{**bad(a, v), "concepts": [c]} for a, v, c in (("agency", "low", "CHR-009"), ("stakes", "flat", "TEN-001"), ("show_tell", "tell-led", "PRS-001"))],
                  [{**e, "concepts": ["HOK-001"]} for e in PRAISE])
        out = compose(P(answer(pl)), pl).split("\n\n")
        self.assertNotIn("В методичке", out[0])
        for b, text in zip(pl["paragraphs"][1:], out[1:]):
            wanted = {guide.titles()[c] for p in b["places"] for c in [focus.article(p["found"][0])] if c}
            last = session.pieces(text)[-1][1]
            self.assertTrue(last.startswith("В методичке: ") or not wanted, text)
            self.assertLessEqual(wanted, {last[a:z] for a, z, _ in guide.refs(last)}, text)
        self.assertNotIn("В методичке", compose(P(answer(pl).split("\n\n")[0]), pl))      # абзацы не сошлись: к чему статья, неясно

    def test_every_article_opens_by_its_title(self):
        for code, title in guide.titles().items():
            text = f"Подробнее у меня в методичке: «{title}»."
            (a, b, c), = guide.refs(text)
            self.assertEqual((text[a:b], guide.titles()[c]), (title, title))
            self.assertEqual(len(session.pieces("[внимательна] " + text)), 1, title)
        self.assertEqual(guide.refs("В рассказе есть «Мелодрама»."), [])

    def test_paragraphs_open_differently(self):
        ways = [voice._opener(TABLE, "strong", k, STORY) for k in range(3)]
        self.assertEqual(len(set(ways)), 3)
        self.assertEqual(ways, [voice._opener(TABLE, "strong", k, STORY) for k in range(3)])
        self.assertGreater(len({voice._opener(TABLE, "weak", 0, f"рассказ {i}") for i in range(20)}), 2)

    def test_asks_again_once_and_keeps_the_better(self):
        pl = plan()
        fine, short = answer(pl), "[восторг] Один абзац."
        p = P(short, fine)
        self.assertEqual(compose(p, pl), compose(P(fine), pl))
        self.assertRegex(p.seen[1][-1]["content"], r"абзацев 1, а нужно ровно 6.*Поболтать")
        p = P(short, short)
        self.assertIn("Один абзац", compose(p, pl))
        self.assertEqual(len(p.seen), 2)
        self.assertEqual(len((q := P(short), compose(q, pl, params={"style_retry": 0}))[0].seen), 1)

    def test_story_that_does_not_fit_goes_in_pieces(self):
        pl = plan([bad("agency", "low", evidence="сидел на причале")])
        story = STORY + "\n\n" + "\n\n".join("б" * 400 for _ in range(40)) + "\n\nКонец."
        p = P(answer(pl))
        compose(p, pl, story=story)
        whole = prov.size(p.seen[0])
        self.assertIn("РАССКАЗ (", p.seen[0][1]["content"])
        p = P(answer(pl))
        p.request_max = whole - 5000
        compose(p, pl, story=story)
        self.assertLessEqual(prov.size(p.seen[0]), p.request_max)
        self.assertIn("ОТРЫВКИ РАССКАЗА", p.seen[0][1]["content"])
        self.assertIn("Конец.", p.seen[0][1]["content"])

    def test_free_model_refuses_what_is_too_long(self):
        """Слишком длинный запрос — отказ сразу, без четырёх минут ожидания (D-250)."""
        real = prov.OpenAIProvider("https://a/v1", "key")
        real.request_max = 10
        with mock.patch.object(prov, "_post") as post, self.assertRaisesRegex(prov.ProviderError, "слишком длинный"):
            real.chat("m", [{"role": "user", "content": "а" * 11}])
        post.assert_not_called()


def lit(text, author, folder, axis):
    return {"text": text, "author": author, "title": "Т", "folder": folder, "axes": {tuple(axis.split("."))}, "why": "w", "rank": 0}


class TestQuotes(unittest.TestCase):
    BANK = [lit(f"цитата {a} про {x}", a, a, f"arc.{x}") for a in ("Поляков", "Чехов") for x in ("agency", "exposition_load", "stakes", "show_tell")] + \
           [lit(f"цитата {a} про {x}", a, a, f"f.{x}") for a in ("Поляков", "Чехов") for x in ("gmc", "subtext", "climax", "opening_line", "specificity")]

    def test_weak_first_and_stable(self):
        weak = [bad(a, v) for a, v in (("agency", "low"), ("exposition_load", "heavy"), ("stakes", "flat"), ("show_tell", "tell-led"))]
        pl = plan(weak)
        got = quotes.attach(pl, self.BANK, preferred={"Чехов"}, seed="h")
        self.assertEqual([q["n"] for q in got], [1, 2])
        self.assertEqual([b["kind"] for b in pl["paragraphs"] if b.get("quote")], ["weak", "weak"])      # в правках уже есть совет
        self.assertEqual({q["author"] for q in got}, {"Чехов"})
        self.assertEqual(got, quotes.attach(plan(weak), self.BANK, preferred={"Чехов"}, seed="h"))

    def test_strong_places_get_the_rest(self):
        pl = plan()
        got = quotes.attach(pl, self.BANK, preferred=set())
        self.assertEqual({b["kind"] for b in pl["paragraphs"] if b.get("quote")}, {"strong"})
        self.assertEqual(len(got), 2)                   # слабых мест нет — обе к похвале
        self.assertFalse(any(q["critique"] for q in got))
        self.assertEqual(len(quotes.attach(plan(scale="micro-fiction"), self.BANK, preferred=set())), 1)

    def test_no_foreign_axis_and_no_own_story(self):
        self.assertEqual(quotes.attach(plan(), [lit("x" * 30, "По", "По", "f.nothing")], preferred=set()), [])
        self.assertEqual(quotes.attach(plan(), [lit("Старик сидел", "По", "По", "f.gmc")], preferred=set(), story=STORY), [])

    def test_quote_lands_in_the_review(self):
        pl = plan([bad("agency", "low")])
        quotes.attach(pl, self.BANK, preferred={"Чехов"})
        p = P(re.sub(r" \[Ц1\]", "", answer(pl)), answer(pl))
        out = compose(p, pl)
        self.assertIn("[Ц1]", p.seen[1][-1]["content"])
        self.assertIn("(Чехов, «Т»)", out)
        self.assertNotIn("[Ц", out)

    def test_named_author_is_not_named_twice(self):
        q = [{**lit("Тихо скрипнул пол", "Антон Чехов", "c", "a.b"), "n": 1}]
        self.assertIn("(«Т»)", quotes.render("[восторг] Вот у Чехова: [Ц1] Да.", q))
        self.assertIn("(Антон Чехов, «Т»)", quotes.render("[восторг] Чехов хорош.\n\n[умилена] Вот: [Ц1] Да.", q))


if __name__ == "__main__":
    unittest.main()
