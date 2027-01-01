# -*- coding: utf-8 -*-
"""Какие находки попадут в отзыв и в каком порядке (critic/focus.py, docs/VOICE_PLAN.md)."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from critic import focus  # noqa: E402
from critic.knowledge import load_voice  # noqa: E402

TABLE = load_voice()
GUESS = [{"axis": "feeling", "value": "warmth", "evidence": "обняла", "others": []},
         {"axis": "support", "value": "hero", "evidence": "дед", "others": []},
         {"axis": "hero", "value": "fixed", "evidence": "как всегда", "others": []}]


def bad(axis, value, severity=1.0, level="significant", evidence=None):
    return {"facet": "f", "axis": axis, "value": value, "severity": severity, "level": level, "evidence": evidence or f"цитата {axis}"}


def good(axis, value, win="big", severity=1.0):
    return {**bad(axis, value, severity), "win": win}


PRAISE = [good("gmc", "complete"), good("roundness", "round"), good("ending_type", "earned"), good("climax", "clear"), good("subtext", "rich"),
          good("specificity", "rich"), good("imagery_system", "systematic"), good("opening_line", "strong"), good("drag", "none", "small")]


def plan(critique=(), praise=PRAISE, guess=GUESS, scale="short", story="", otherwise=()):
    script = {"praise_significant": list(praise), "praise_minor": [], "critique_significant": [e for e in critique if e["level"] == "significant"],
              "critique_minor": [e for e in critique if e["level"] != "significant"], "otherwise": list(otherwise)}
    return focus.plan(script, guess, {"scale": scale}, TABLE, story)


def kinds(p):
    return [b["kind"] for b in p["paragraphs"]]


def axes(p, *which):
    return [e["axis"] for b in p["paragraphs"] if b["kind"] in which for x in b["places"] for e in x["found"]]


class TestParagraphs(unittest.TestCase):
    def test_same_analysis_gives_the_same_review(self):
        critique = [bad("stakes", "flat"), bad("agency", "low"), bad("cliche", "×3", level="minor")]
        one = plan(critique)
        turned = plan(copy.deepcopy(critique)[::-1], copy.deepcopy(PRAISE)[::-1])
        self.assertEqual(json.dumps(one, ensure_ascii=False, sort_keys=True, default=str),
                         json.dumps(plan(copy.deepcopy(critique)), ensure_ascii=False, sort_keys=True, default=str))
        self.assertEqual((axes(one, "strong", "weak", "edits"), one["topics"]), (axes(turned, "strong", "weak", "edits"), turned["topics"]))

    def test_number_and_order(self):
        self.assertEqual(kinds(plan()), ["intent", "strong", "strong", "strong", "keep", "other"])
        self.assertEqual(kinds(plan([bad("stakes", "flat")])), ["intent", "strong", "strong", "weak", "keep", "other"])
        self.assertEqual(kinds(plan([bad("stakes", "flat"), bad("exposition_load", "heavy")])),
                         ["intent", "strong", "weak", "strong", "weak", "keep", "other"])
        self.assertEqual(kinds(plan([bad("show_tell", "tell-led", level="minor")]))[-2], "edits")

    def test_tiny_story_gets_a_short_review(self):
        self.assertEqual(kinds(plan(scale="micro-fiction")), ["intent", "strong", "keep", "other"])
        self.assertEqual(kinds(plan([bad("stakes", "flat")], scale="micro-fiction")), ["intent", "strong", "weak", "other"])
        many = plan([bad("stakes", "flat"), bad("exposition_load", "heavy"), bad("agency", "low")], scale="micro-fiction")
        self.assertEqual(kinds(many), ["intent", "strong", "edits", "other"])
        self.assertEqual(set(axes(many, "edits")), {"stakes", "exposition_load", "agency"})

    def test_unfinished_story_starts_with_that(self):
        p = plan([bad("agency", "low", 3.0), bad("finished", "unfinished", 0.5), bad("stakes", "flat"), bad("exposition_load", "heavy")])
        self.assertEqual(kinds(p)[1], "weak")
        self.assertEqual(axes(p, "weak")[0], "finished")
        self.assertEqual(p["task"]["found"][0]["axis"], "finished")
        self.assertFalse({"ending_type", "climax"} & set(axes(p, "strong")))      # развязки нет — хвалить её нечего


class TestPlaces(unittest.TestCase):
    def test_one_theme_or_one_quote_is_one_place(self):
        p = plan([bad("stakes", "flat"), bad("act_stakes", "flat"), bad("exposition_load", "heavy", evidence="Во-первых, — сказал"),
                  bad("subtext", "on-the-nose", evidence="во первых сказал")])
        self.assertEqual([len(b["places"][0]["found"]) for b in p["paragraphs"] if b["kind"] == "weak"], [2, 2])

    def test_nothing_important_is_lost(self):
        many = [bad(a, v) for a, v in (("stakes", "flat"), ("agency", "low"), ("exposition_load", "heavy"), ("causal_chain", "and-then"),
                                       ("theme_delivery", "absent"), ("promise_payoff", "no-payoff"), ("distinct_voices", "no"))]
        p = plan(many)
        said = set(axes(p, "weak", "edits"))
        for e in many:
            theme = focus._themes(TABLE)[e["axis"]][0]
            self.assertTrue(e["axis"] in said or TABLE["themes"][theme]["topic"] in p["topics"], e["axis"])

    def test_harm_to_the_intent_goes_first(self):
        weak = [bad("agency", "low"), bad("causal_chain", "and-then")]
        self.assertEqual(axes(plan(weak), "weak")[0], "agency")
        event = [{**GUESS[0], "value": "reflection"}, {**GUESS[1], "value": "event"}, GUESS[2]]
        self.assertEqual(axes(plan(weak, guess=event), "weak")[0], "causal_chain")

    def test_weak_place_is_not_praised(self):
        p = plan([bad("agency", "low")])
        self.assertFalse({"gmc", "roundness"} & set(axes(p, "strong")))

    def test_careful_finding_is_last_and_never_a_task(self):
        praise = [e for e in PRAISE if e["axis"] != "climax"]
        p = plan([bad("crisis_choice", "none", 2.0), bad("show_tell", "tell-led", 0.2, "minor")], praise)
        self.assertEqual(axes(p, "weak", "edits"), ["show_tell", "crisis_choice"])
        self.assertEqual(p["task"]["found"][0]["axis"], "show_tell")
        self.assertIsNone(plan([bad("crisis_choice", "none", 2.0)], praise)["task"])

    def test_no_flaws_means_keep_the_best(self):
        p = plan()
        self.assertIsNone(p["task"])
        kept, praised = p["paragraphs"][-2]["keep"], [x for b in p["paragraphs"] if b["kind"] == "strong" for x in b["places"]]
        self.assertNotIn(kept, praised)                                       # беречь просим то, что ещё не хвалили
        self.assertNotIn(kept, p["left"])
        few = plan(praise=PRAISE[:3])
        self.assertEqual(few["paragraphs"][-2]["keep"], few["paragraphs"][1]["places"][0])      # хвалить больше нечего — главное

    def test_what_the_intent_explains_is_defended(self):
        off = [{**bad("crisis_choice", "none"), "excuse": ["hero=fixed"]}, {**bad("roundness", "flat"), "excuse": ["hero=fixed"]},
               {**bad("joke_density", "none"), "excuse": ["feeling=warmth"]}]
        script = {"praise_significant": PRAISE, "praise_minor": [], "critique_significant": [], "critique_minor": [], "hidden": off}
        found, why = focus.plan(script, GUESS, {}, TABLE)["paragraphs"][-2]["defend"]
        self.assertEqual((found["axis"], why), ("roundness", "hero=fixed"))
        doubt = [GUESS[0], GUESS[1], {**GUESS[2], "others": [{"value": "changes", "evidence": "вдруг"}]}]      # сами сомневаемся — не защищаем
        self.assertIsNone(focus.plan(script, doubt, {}, TABLE)["paragraphs"][-2]["defend"])
        self.assertIsNone(focus.plan({**script, "hidden": off[2:]}, GUESS, {}, TABLE)["paragraphs"][-2]["defend"])

    def test_one_reproach_is_one_place(self):
        p = plan([bad("agency", "low"), bad("crisis_choice", "none"), bad("competence", "no"), bad("stakes", "flat", 0.9)])
        told = [e["axis"] for b in p["paragraphs"] if b["kind"] in ("weak", "edits") for x in b["places"] for e in x["found"][:1]]
        self.assertEqual(len([a for a in told if a in ("agency", "crisis_choice", "competence")]), 1)

    def test_same_lines_are_not_praised_and_scolded(self):
        line = "Письмо осталось на столе нераспечатанным"
        praise = [{**good("arc_type", "positive", severity=3.0), "evidence": line}, *PRAISE]
        for level in ("significant", "minor"):
            p = plan([bad("scene_goal_outcome", "pointless", level=level, evidence=line + " до весны")], praise, guess=[])
            told = [e for b in p["paragraphs"] for x in b["places"] for e in x["found"][:1] if focus.same_lines(e["evidence"], line)]
            self.assertEqual(len(told), 1, level)
        self.assertFalse(focus.same_lines("дед сел", "дед встал"))

    def test_one_sentence_is_one_scene(self):
        story = "Когда за окном погас фонарь, он не встал. Потом пришёл сосед."
        self.assertTrue(focus.one_place("Когда за окном погас фонарь", "он не встал", story))
        self.assertFalse(focus.one_place("он не встал", "пришёл сосед", story))

    def test_one_scene_is_scolded_once(self):
        line = "Письмо осталось на столе нераспечатанным"
        p = plan([bad("stakes", "flat", evidence=line), bad("event_density", "sparse", level="minor", evidence=line)], guess=[])
        told = [e for b in p["paragraphs"] if b["kind"] in ("weak", "edits", "keep") for x in b["places"] for e in x["found"][:1] if focus.same_lines(e["evidence"], line)]
        self.assertEqual(len(told), 1)

    def test_neutral_answers_fill_up_to_three_places(self):
        calm = [{"facet": "arc", "axis": a, "value": v, "evidence": f"цитата {a}"} for a, v in (("specificity", "thin"), ("wonder_root", "sudden"), ("close_one", "sketched"), ("tense", "past"))]
        told = lambda p: [x["found"][0]["axis"] for b in p["paragraphs"] if b["kind"] == "edits" for x in b["places"]]      # noqa: E731
        make = lambda crit, **k: focus.plan({"praise_significant": list(PRAISE), "praise_minor": [], "critique_significant": crit, "critique_minor": []}, GUESS, {"scale": "short"}, TABLE, neutral=calm, **k)      # noqa: E731
        self.assertEqual(told(make([bad("stakes", "flat")])), ["close_one", "wonder_root"])            # третье место — слабое, своим абзацем
        self.assertEqual(told(make([])), ["close_one", "wonder_root"])                                 # мелочь без слабых мест не предлагаем
        self.assertEqual(told(make([bad("stakes", "flat")], story="слово " * 100)), [])                # крошечному рассказу хватит одного
        self.assertEqual(told(make([bad("stakes", "flat"), bad("event_density", "sparse", level="minor")])), ["close_one", "wonder_root"])      # мелочь уступает
        left = make([])["left"]
        self.assertNotIn("specificity", [p["found"][0]["axis"] for p in left if p["found"][0].get("level") == focus.GROW])

    def test_short_is_under_two_hundred_words(self):
        size = lambda n: len(plan([bad("stakes", "flat")], story="слово " * n)["paragraphs"])      # noqa: E731
        self.assertLessEqual(size(199), 4)
        self.assertGreater(size(200), 4)

    def test_does_not_defend_what_it_scolds(self):
        """«Обрывается на пике» и тут же «не слушай, если скажут, что обрывается» — так было с «Красной комнатой»."""
        fine = [{**bad("ending_type", "abrupt"), "excuse": ["support=mood"]}, {**bad("roundness", "flat"), "excuse": ["hero=fixed"]}]
        mood = [{**GUESS[0]}, {**GUESS[1], "value": "mood"}, GUESS[2]]
        defended = lambda critique, hidden: next(b for b in plan(critique, guess=mood, otherwise=hidden)["paragraphs"] if b["kind"] == "keep")["defend"]      # noqa: E731
        self.assertEqual(defended([], fine[:1])[0]["axis"], "ending_type")
        self.assertIsNone(defended([bad("freytag_pyramid", "no-falling")], fine[:1]))
        self.assertEqual(defended([bad("freytag_pyramid", "no-falling")], fine)[0]["axis"], "roundness")

    def test_counts_are_words_not_numbers(self):
        self.assertEqual(focus.counted({"value": "конь×8, белый×6, поймать×5, лошадей×5, вождь×4"}), "конь, белый, поймать, лошадей")
        few = plan([bad("crutch", "просто×3, вроде×1, значит×1", level="minor")])
        self.assertEqual([e["value"] for b in few["paragraphs"] for x in b["places"] for e in x["found"] if e["axis"] == "crutch"], [])

    def test_counted_words(self):
        story = "Потом Даниэль сел. А рядом Даниэль лёг, и конь стоял."
        rare = plan([bad("repeats", "конь×3", level="minor"), bad("crutch", "просто×1", level="minor")], story=story)
        self.assertEqual(axes(rare, "edits", "keep"), [])
        names = plan([bad("repeats", "даниэль×8, конь×6", level="minor")], story=story)
        self.assertEqual([e["value"] for b in names["paragraphs"] for x in b["places"] for e in x["found"] if e["axis"] == "repeats"], ["конь×6"])


class TestGuess(unittest.TestCase):
    def test_praise_against_the_intent_becomes_another_guess(self):
        p = plan(praise=[*PRAISE, good("change_evidence", "shown")])
        self.assertNotIn("change_evidence", axes(p, "strong"))
        self.assertEqual((p["other"]["part"], p["other"]["value"]), ("hero", "changes"))

    def test_the_critic_knows_better_than_the_code(self):
        guess = [{**GUESS[0], "others": [{"value": "sadness", "evidence": "ушёл"}]}, *GUESS[1:]]
        other = plan(praise=[*PRAISE, good("change_evidence", "shown")], guess=guess)["other"]
        self.assertEqual((other["part"], other["value"]), ("feeling", "sadness"))

    def test_change_for_the_worse_is_not_called_a_change(self):
        other = plan(praise=[*PRAISE, good("change_evidence", "shown"), good("turn_reframe", "yes"), good("arc_type", "negative")])["other"]
        self.assertEqual((other["part"], other["value"]), ("hero", "breaks"))

    def test_without_another_guess_the_shaky_part_is_named(self):
        other = plan()["other"]
        self.assertEqual((other["part"], other["value"]), ("feeling", None))

    def test_unclear_part_is_not_named(self):
        guess = [{**GUESS[0], "value": "unclear"}, *GUESS[1:], {"axis": "ending", "value": "closed", "evidence": "", "others": []}]
        self.assertEqual([g["axis"] for g in plan(guess=guess)["paragraphs"][0]["guess"]], ["support", "hero", "ending"])

    def test_one_advice_where_it_fits(self):
        p = plan([bad("exposition_load", "heavy"), bad("climax", "weak")])
        self.assertEqual((p["advice"]["id"], p["advice"]["place"]["found"][0]["axis"]), ("PRS-008", "exposition_load"))
        loose = bad("adverbs", "громко×4", level="minor")
        self.assertEqual(plan([loose])["advice"]["id"], "EDT-006")
        self.assertIsNone(plan([loose, bad("agency", "low")])["advice"])          # сначала история, потом слова


if __name__ == "__main__":
    unittest.main()
