# -*- coding: utf-8 -*-
"""Тесты локального контура (без LLM). Запуск: python -m unittest discover -s tests"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

from critic import address, advisor, analyzer, config, forms, guide, lang, normalize, persona, reader  # noqa: E402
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

    def test_past_chats(self):
        """Список прошлых чатов: свежие первыми, название — первая строка, битый файл не мешает (D-249)."""
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "chats"
            self.assertEqual(session.past(folder), [])
            self.assertTrue(session.save(folder / "1.json", {"items": [{"who": "user", "text": "\nТоска\nРассказ"}], "time": 10}))
            session.save(folder / "2.json", {"items": [], "draft": "черновик", "time": 20})
            (folder / "3.json").write_text("{", encoding="utf-8")
            self.assertEqual([(c["id"], c["title"]) for c in session.past(folder)], [("2", "черновик"), ("1", "Тоска")])
            session.save(folder / "2.json", None)
            self.assertEqual([c["id"] for c in session.past(folder)], ["1"])
            self.assertFalse(session.save(folder / "1.json" / "x.json", {"items": []}))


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


class TestReader(unittest.TestCase):
    """Файлы текстовых редакторов (D-245)."""

    W = 'xmlns:w="w" xmlns:mc="mc"'

    @staticmethod
    def zipped(**files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, xml in files.items():
                z.writestr(name.replace("__", "/") + ".xml", xml)
        return buf.getvalue()

    def docx(self, body, **parts):
        return self.zipped(word__document=f"<w:document {self.W}><w:body>{body}</w:body></w:document>",
                           **{f"word__{k}": f"<w:{k} {self.W}>{v}</w:{k}>" for k, v in parts.items()})

    def test_plain_encodings(self):
        text = "Ёж ушёл — «домой»."
        for enc in ("utf-8", "utf-8-sig", "utf-16", "cp1251"):
            self.assertEqual(reader.read(text.encode(enc)), text)

    def test_docx(self):
        def p(text, props="", tag="t"):
            return f"<w:p><w:pPr>{props}</w:pPr><w:r><w:{tag}>{text}</w:{tag}></w:r></w:p>"
        body = (p("Да", '<w:pStyle w:val="D"/>') + p("Нет", '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="7"/></w:numPr>')
                + "<w:p><w:r><w:t>раз</w:t><w:br/><w:t>два</w:t><w:instrText>PAGE</w:instrText></w:r>"
                "<w:del><w:r><w:delText>удалено</w:delText></w:r></w:del></w:p>"
                "<w:p><mc:AlternateContent><mc:Choice>" + p("рамка") + "</mc:Choice><mc:Fallback>" + p("рамка")
                + "</mc:Fallback></mc:AlternateContent></w:p>")
        num = ('<w:abstractNum w:abstractNumId="5"><w:lvl w:ilvl="0"><w:lvlText w:val="-"/></w:lvl></w:abstractNum>'
               '<w:num w:numId="7"><w:abstractNumId w:val="5"/></w:num>')
        style = '<w:style w:styleId="D"><w:pPr><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr></w:style>'
        self.assertEqual(reader.read(self.docx(body, numbering=num, styles=style)),
                         "— Да\n\n— Нет\n\nраз\nдва\n\nрамка")

    def test_odt(self):
        ns = 'xmlns:o="o" xmlns:t="t"'
        body = ('<t:list t:style-name="L"><t:list-item><t:p>Кто там?</t:p></t:list-item></t:list>'
                '<t:p>Раз<t:note><t:p>сноска</t:p></t:note><t:line-break/>два<t:s t:c="2"/>три</t:p>')
        xml = (f'<o:document {ns}><t:list-style t:name="L"><t:level t:bullet-char="–"/></t:list-style>'
               f"<o:body><o:text>{body}</o:text></o:body></o:document>")
        self.assertEqual(reader.read(self.zipped(content=xml, **{"META-INF__manifest": "<m/>"})),
                         "— Кто там?\n\nРаз\nдва  три")

    def test_rtf(self):
        cyr = "".join(f"\\'{b:02x}" for b in "Привет".encode("cp1251"))
        rtf = ("{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fcharset204 Times;}}{\\*\\generator X;}"
               "{\\listtext –\\tab}" + cyr + "\\emdash \\u1070?!{\\footnote no}\\par\r\nend\\}\\line x}")
        self.assertEqual(reader.read(rtf.encode("cp1252")), "— Привет—Ю!\n\nend}\nx")

    def test_fb2(self):
        xml = ('<?xml version="1.0" encoding="windows-1251"?><FictionBook><description><p>о книге</p></description>'
               '<body><title><p>Глава</p></title><p>Снег<a type="note">1</a> <emphasis>шёл</emphasis>.</p>'
               '<poem><stanza><v>раз</v><v>два</v></stanza></poem></body><body name="notes"><p>сноска</p></body></FictionBook>')
        self.assertEqual(reader.read(xml.encode("cp1251")), "Глава\n\nСнег шёл.\n\nраз\nдва")

    def test_old_doc(self):
        got = reader.read((ROOT / "tests" / "word97.doc").read_bytes())
        self.assertEqual(got, "Глава «Ёж»\n\nПервый абзац со ссылкой.\n\nСтрока раз\nстрока два — тире…")

    def test_bad_files_explain_themselves(self):
        for data, why in ((b"", "нет текста"), (b"PK\x03\x04junk", "повреждён"), (b"%PDF-1.7", "PDF"),
                          (b"\xd0\xcf\x11\xe0" + b"a" * 600, "повреждён"), (b"\0\1\2", "не текстовый"),
                          (b"<!DOCTYPE html><p>", "веб-страница"), (self.zipped(other="<x/>"), "не поддерживается")):
            with self.assertRaisesRegex(reader.ReadError, why):
                reader.read(data)

    def test_page_offers_the_same_formats(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'accept="{",".join(reader.EXT)},text/plain"', html)


class TestInterface(unittest.TestCase):
    """Подсказки, тон, прогоны и оглавление (D-251)."""

    def test_address(self):
        t = "[Вставь|Вставьте] [рассказал|рассказала|рассказано|рассказали] [восторг] [С1]"
        for user, want in (({"gender": "m"}, "Вставь рассказал"), ({"gender": "f"}, "Вставь рассказала"),
                           ({"gender": "n"}, "Вставь рассказано"), ({"gender": "f", "formal": True}, "Вставьте рассказали")):
            self.assertEqual(address.you(t, user), want + " [восторг] [С1]")
        self.assertTrue(address.greeting({"name": "Оля", "gender": "f"}).startswith("Оля, если написала"))
        self.assertTrue(address.greeting({"gender": "n"}).startswith("Если получилось"))

    def test_tone_lives_in_persona(self):
        self.assertEqual(persona.tone("## Тон\n- энтузиазм: 0,5\n- язвительность: 7\n\n## Дальше\n- обидчивость: 1"),
                         {"enthusiasm": 0.5, "offense": 0.10, "sass": 1.0})
        self.assertNotIn("## Тон", persona.load_text(100000))
        self.assertIn("## Образы для шуток", persona.load_text(100000))

    def test_runs_are_remembered(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text("[params]\nn_runs_min = 2  # начало\nn_runs_max = 5\n\n[models]\njudge = \"x\"\n", encoding="utf-8")
            config.save_runs({"params": {}}, 3, 4, path=p)
            self.assertEqual(p.read_text(encoding="utf-8"),
                             "[params]\nn_runs_min = 3  # начало\nn_runs_max = 4\n\n[models]\njudge = \"x\"\n")

    def test_guide_contents(self):
        md = (ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
        toc = guide.contents(md)
        heads = [ln for ln in md.split("\n") if ln.startswith("#")]
        self.assertEqual([s["title"] for s in toc], [h[3:].strip() for h in heads if h.startswith("## ")])
        self.assertEqual([s["title"].split(":")[0] for s in toc[:guide.front(toc)]], ["На чём держатся истории", "Быстрая помощь"])      # до оглавления
        self.assertFalse(any(i["codes"] for s in toc[:guide.front(toc)] for i in s["items"]))
        for s in toc:
            for i in s["items"]:
                self.assertIn(i["title"].split()[0], heads[i["n"]].replace("*", ""))
                self.assertNotRegex(i["title"], r"\[[A-Z]{3}-\d")

    def test_guide_search(self):
        idx = guide.index((ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8"))

        def first(query):
            return [a["title"] for a in guide.search(idx, query, 3)]
        self.assertIn("Провисание", first("скучно в середине"))              # жалоба из «Быстрой помощи»
        self.assertIn("Правило трёх", first("как сделать смешно"))
        self.assertEqual(first("Хронотопа")[:1], ["Хронотоп"])               # другое окончание
        self.assertEqual(first("как это сделать"), [])                       # одни служебные слова
        self.assertEqual(first("ывапро"), [])

    def test_guide_parts(self):
        md = (ROOT / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
        heads = [ln for ln in md.split("\n") if ln.startswith("#")]
        hero = next(i for s in guide.contents(md) for i in s["items"] if "STR-004" in i["codes"])
        self.assertEqual(len(hero["parts"]), 12)
        for p in hero["parts"]:
            self.assertEqual(heads[p["n"]], "#### " + p["title"])
        found = guide.search(guide.index(md), "порог")[0]
        self.assertEqual((found["title"], heads[found["n"]]), ("Путь героя: порог", "#### Порог"))
        self.assertEqual(guide.search(guide.index(md), "путь героя")[0]["title"], "Путь героя")
        self.assertEqual(guide.search(guide.index(md), "наставник")[0]["title"], "Наставник")       # статья раньше шага

    def test_guide_parts_hidden_from_models(self):
        """Целиком методичка идёт без подстатей, а ссылки — только на главные статьи (D-280)."""
        self.assertNotIn("\n#### ", advisor._guide_text())
        self.assertNotIn("\n#### ", advisor._pick_sections(["Структура: модели героя", "STR-004"]))
        self.assertNotIn("Порог", guide.titles().values())
        self.assertEqual(guide.uncoded("В методичке: «Путь героя: порог»."), "В методичке: «Путь героя».")

    def test_guide_step_in_talk(self):
        """Спросили о шаге — в разговор идёт его подстатья вместо главной статьи (D-281)."""
        def steps(query, talk=()):
            return [f"{p['owner']}: {p['title']}" for p in guide.steps(advisor._guide_full(), query, talk)]
        self.assertEqual(steps("расскажи про порог"), ["Путь героя: Порог"])
        self.assertEqual(steps("чем порог отличается от первого поворота?"), ["Трёхактная структура: Первый поворот", "Путь героя: Порог"])
        self.assertEqual(steps("что должно быть в середине?"), [])                                # схема не названа
        self.assertEqual(steps("а в середине?", ["Критик: возьми трёхактную структуру", "Пользователь: хорошо"]), ["Трёхактная структура: Середина"])
        both = ["Трёхактная структура: Первый поворот", "Путь героя: Порог"]                       # прошлый разговор не прячет вторую схему (D-284)
        said = ["Пользователь: расскажи про порог", "Критик: Это шаг из статьи «Путь героя»."]
        self.assertEqual(steps("чем порог отличается от первого поворота?", said), both)
        said += ["Пользователь: чем порог отличается от первого поворота?", "Критик: В «Пути героя» всё по-другому."]
        self.assertEqual(steps("а в середине?", said), ["Трёхактная структура: Середина"])
        self.assertEqual(steps("у меня герои едут ночью по дороге за город. может, показать это?", said), [])
        self.assertEqual(steps("что делать с концом в трёх актах?"), ["Трёхактная структура: Конец"])
        self.assertEqual(steps("расскажи про прозрение"), [])                                     # есть такая статья
        self.assertEqual(steps("прозрение в семи шагах"), ["Семь шагов истории: Прозрение"])
        self.assertEqual(steps("расскажи про замок"), ["Хронотоп: Замок"])
        self.assertEqual(steps("даритель у Проппа"), ["Как устроена волшебная сказка: Даритель"])
        self.assertEqual(steps("у меня в рассказе есть замок, бой и трагедия"), [])                  # слова, а не вопрос о шаге
        self.assertEqual(steps("отступление в вехах любовной истории"), ["Вехи любовной истории: Отступление"])
        self.assertEqual(steps("как зовут героя"), [])                                            # «зовут» — не «зов»
        got = advisor._guide_context("расскажи про порог в пути героя", 4000)
        self.assertTrue(got.startswith("### Путь героя\nШаг «Порог»"))
        self.assertNotIn("[STR-004] —", got)                                                      # главная статья не нужна
        self.assertIn("Шаг «Порог»", advisor._pick_sections(["«Путь героя: порог»"]))
        self.assertTrue(advisor._pick_sections(["Наставник"]).startswith("### Наставник [CHR-015]"))

    def test_guide_by_query(self):
        self.assertIn("Подтекст", advisor._guide_context("как написать подтекст?")[:60])
        self.assertTrue(advisor._pick_sections(["§DIA-005"]).startswith("### У каждого своя речь"))
        self.assertTrue(advisor._pick_sections(["Диалог"]).startswith("## 12. Диалог"))


if __name__ == "__main__":
    unittest.main()
