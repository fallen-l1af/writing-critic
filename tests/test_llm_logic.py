# -*- coding: utf-8 -*-
"""Тесты LLM-логики без сети (консенсус, вердикт, провайдер)."""

import contextvars
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from critic import consensus, judge, pipeline, structures, verdict, voice  # noqa: E402
from critic.knowledge import load_labels, load_rubric  # noqa: E402
from critic.provider import Provider, ProviderError  # noqa: E402


class TestProviders(unittest.TestCase):
    def test_make_provider_kind(self):
        import critic.provider as prov
        self.assertIsInstance(prov.make_provider("anthropic", "https://x/v1", "k"),
                              prov.AnthropicProvider)
        self.assertIsInstance(prov.make_provider("openai", "https://x/v1", "k"),
                              prov.OpenAIProvider)
        self.assertIsInstance(prov.make_provider("", "https://x/v1", "k"), prov.OpenAIProvider)

    def test_anthropic_request_and_parse(self):
        import critic.provider as prov
        cap = {}

        def fake_post(url, headers, body, timeout, retries):
            cap.update(url=url, headers=headers, body=body)
            return {"content": [{"type": "text", "text": "привет"}]}

        orig = prov._post
        prov._post = fake_post
        try:
            p = prov.AnthropicProvider("https://api.anthropic.com/v1", "secret")
            out = p.chat("claude-x", [{"role": "system", "content": "sys"},
                                      {"role": "user", "content": "hi"}], json_mode=True)
        finally:
            prov._post = orig
        self.assertEqual(out, "привет")
        self.assertTrue(cap["url"].endswith("/v1/messages"))
        self.assertEqual(cap["headers"]["x-api-key"], "secret")
        self.assertIn("anthropic-version", cap["headers"])
        self.assertEqual(cap["body"]["system"], "sys")
        self.assertEqual(cap["body"]["messages"], [{"role": "user", "content": "hi"}])
        self.assertNotIn("response_format", cap["body"])
        self.assertNotIn("temperature", cap["body"])       # нынешние модели Claude отвечают на неё 400
        self.assertIn("max_tokens", cap["body"])
        for data, err in (({"content": [], "stop_reason": "max_tokens"}, prov.EmptyAnswer),
                          ({"content": [{"type": "text", "text": "не"}], "stop_reason": "refusal"}, prov.ProviderError),
                          ({"type": "error"}, prov.ProviderError)):
            with mock.patch.object(prov, "_post", return_value=data), self.assertRaises(err):
                p.chat("claude-x", [{"role": "user", "content": "hi"}])

    def test_openai_400_fallback_without_json_mode(self):
        import critic.provider as prov
        calls = []

        def fake_post(url, headers, body, timeout, retries):
            calls.append(dict(body))
            if "response_format" in body:
                raise prov.ProviderError("HTTP 400: bad response_format")
            return {"choices": [{"message": {"content": "ok"}}]}

        orig = prov._post
        prov._post = fake_post
        try:
            p = prov.OpenAIProvider("https://gw/v1", "k")
            out = p.chat("m", [{"role": "user", "content": "x"}], json_mode=True)
        finally:
            prov._post = orig
        self.assertEqual(out, "ok")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("response_format", calls[-1])

    def test_empty_answer_is_clear_error(self):
        import critic.provider as prov
        p = prov.OpenAIProvider("https://gw/v1", "k")
        for txt in (None, "", " \n"):
            got = {"choices": [{"message": {"content": txt}, "finish_reason": "length"}]}
            with mock.patch.object(prov, "_post", return_value=got):
                with self.assertRaisesRegex(ProviderError, "пустой ответ.*не хватило длины"):
                    p.chat("m", [{"role": "user", "content": "x"}])

    def test_provider_for_roles(self):
        from critic import config
        import critic.provider as prov
        cfg = {"providers": {"slot1": {"kind": "openai", "base_url": "https://a/v1"},
                             "slot2": {"kind": "anthropic", "base_url": "https://b/v1"}},
               "roles": {"judge": "slot2", "voice": "slot1"}, "params": {}}
        ok = config.load_key
        config.load_key = lambda cfg, name="slot1": "k"
        try:
            self.assertIsInstance(config.provider_for(cfg, "judge"), prov.AnthropicProvider)
            self.assertIsInstance(config.provider_for(cfg, "voice"), prov.OpenAIProvider)
        finally:
            config.load_key = ok

    def _saved(self, providers, roles, **keys):
        """Записать провайдеров и ключи во временные файлы и прочитать конфиг, как при запуске."""
        import tempfile
        from critic import config
        with tempfile.TemporaryDirectory() as d:
            p, sec = Path(d) / "config.toml", Path(d) / "secrets.toml"
            p.write_text(f'[models]\njudge = "pay/j"\nvoice = "pay/v"\nchat = "pay/c"\n'
                         f'[secrets]\npath = "{sec}"\n', encoding="utf-8")
            if providers:
                config.save_providers(providers, roles, path=p)
            for k, v in keys.items():
                config.save_key({}, k, v, path=sec)
            with mock.patch.dict("os.environ", {"REQUESTY_API_KEY": "", "WC_SECRETS": ""}):
                cfg = config.load_config(p, user_path=Path(d) / "x")
                out = []
                for role in ("judge", "voice"):
                    try:
                        c = config.provider_for(cfg, role)
                        out.append((c.url, c.key))
                    except ProviderError as e:
                        out.append(str(e))
            return cfg, out

    PAID = {"slot1": {"label": "свой", "kind": "openai", "base_url": "https://a/v1", "key_name": "slot1",
                      "judge_model": "pay/j", "voice_model": "pay/v"}}
    BOTH = {"judge": "slot1", "voice": "slot1"}

    def test_free_models_only_without_own_key(self):
        from critic import config
        free = next(iter(config.free_services().values()))
        cfg, got = self._saved(self.PAID, self.BOTH)                 # D-221: ключа нет → бесплатные
        self.assertEqual(config.roles(cfg), {"judge": "slot0", "voice": "slot0"})
        self.assertEqual((cfg["models"]["judge"], cfg["models"]["chat"]), (free["judge"][0], free["voice"][0]))
        self.assertEqual(config.providers(cfg)["slot1"]["judge_model"], "pay/j")
        self.assertIn("Провайдер 0", got[0])
        cfg, got = self._saved(self.PAID, self.BOTH, slot1="k")      # свой ключ → всё как было
        self.assertNotIn("slot0", config.providers(cfg))
        self.assertEqual((cfg["models"]["judge"], cfg["models"]["chat"]), ("pay/j", "pay/c"))
        self.assertEqual(got, [("https://a/v1/chat/completions", "k")] * 2)

    def test_removed_free_service_falls_back(self):
        from critic import config
        gone = {"slot0": {"service": "cloudflare", "judge_model": "@cf/x", "models": ["@cf/x"]}, **self.PAID}
        cfg, _got = self._saved(gone, {"judge": "slot0", "voice": "slot1"}, slot1="k", free_requesty="f")
        free = config.free_services()["requesty"]
        self.assertEqual((cfg["models"]["judge"], cfg["models"]["voice"]), (free["judge"][0], "pay/v"))
        self.assertFalse({"judge_model", "models"} & set(config.providers(cfg)["slot0"]))

    def test_own_model_list_is_kept(self):
        from critic import config
        slots = {"slot0": {"service": "requesty", "models": ["a/one", "b/two"]},
                 "slot1": {**self.PAID["slot1"], "models": ["pay/j"]}}
        cfg, _got = self._saved(slots, self.BOTH, slot1="k")
        pv = config.providers(cfg)
        self.assertEqual((pv["slot0"]["models"], pv["slot1"]["models"]), (["a/one", "b/two"], ["pay/j"]))
        self.assertNotIn("models", config.providers(self._saved(self.PAID, self.BOTH, slot1="k")[0])["slot1"])

    def test_free_judge_is_known_on_any_slot(self):
        from critic import config
        free = config.free_services()["requesty"]
        cfg = self._saved(None, None)[0]
        self.assertTrue(config.free_judge(cfg))
        cfg["models"]["judge"] = "other/paid"
        self.assertFalse(config.free_judge(cfg))
        own = {"slot1": {"label": "r", "kind": "openai", "base_url": free["base_url"] + "/"}}
        cfg = self._saved(own, self.BOTH, slot1="k")[0]
        self.assertFalse(config.free_judge(cfg))
        cfg["models"]["judge"] = free["judge"][0]
        self.assertTrue(config.free_judge(cfg))
        cfg["providers"]["slot1"]["base_url"] = "https://other.test/v1"       # та же модель, но сервис другой
        self.assertFalse(config.free_judge(cfg))

    @staticmethod
    def _answer(data, kind="text/event-stream"):
        import io
        r = io.BytesIO(data)
        r.headers = {"Content-Type": kind}
        return r

    def _stream(self, *answers, body=None):
        """Спросить через подставную сеть: (ответ или ошибка, температуры запросов, что показано в строке ожидания)."""
        import critic.provider as prov
        seq, temps, told, self.sent = iter(answers), [], [], []

        def urlopen(req, timeout):
            self.sent.append(json.loads(req.data))
            temps.append(self.sent[-1].get("temperature"))
            return self._answer("".join(f"data: {x if isinstance(x, str) else json.dumps(x)}\n\n"
                                        for x in next(seq)).encode("utf-8"))

        def ask():
            prov.follow(told.append)
            try:
                return prov._post("https://b/v1", {}, body or {"model": "m", "temperature": 0.0, "messages": []}, 60, 1)
            except ProviderError as e:
                return str(e)
        with mock.patch.object(prov.urllib.request, "urlopen", urlopen), mock.patch.object(prov.time, "sleep"), \
                mock.patch.object(prov, "_cured", {}), mock.patch.object(prov, "_thinkers", set()):
            return contextvars.copy_context().run(ask), temps, told

    def test_stream_is_collected_and_told(self):
        def part(finish=None, **delta):
            return {"choices": [{"delta": delta, "finish_reason": finish}]}
        got, _, told = self._stream([part(reasoning_content="думаю"), part(content="Да"), part("stop", content="!"), "[DONE]"])
        self.assertEqual(got["choices"][0], {"message": {"role": "assistant", "content": "Да!"}, "finish_reason": "stop"})
        self.assertEqual(told, ["жду ответа", "размышляет, 5 зн.", "пишет ответ, 2 зн.", "готово"])
        got, _, told = self._stream([{"type": "content_block_start", "content_block": {"type": "thinking"}},
                                     {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Да"}},
                                     {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}, {"type": "message_stop"}])
        self.assertEqual(got, {"content": [{"type": "text", "text": "Да"}], "stop_reason": "end_turn"})
        self.assertEqual(told[1], "размышляет")
        broken = [part(content="Да")]
        self.assertIn("оборвалась", self._stream(broken, broken)[0])

    LAP = "".join(f"пункт {i}: снова сверяю ярлык; " for i in range(40))
    CIRCLE = [{"choices": [{"delta": {"reasoning": "Разбор. "}}]}] + [{"choices": [{"delta": {"reasoning": LAP}}]}] * 9
    GOOD = [{"choices": [{"delta": {"content": "Да"}, "finish_reason": "stop"}]}]

    def test_circle_is_answered_from_thoughts(self):
        import critic.provider as prov
        got, temps, told = self._stream(self.CIRCLE, self.GOOD)
        self.assertEqual((got["choices"][0]["message"]["content"], temps), ("Да", [0.0, 0.0]))
        self.assertIn("модель пошла по кругу, прошу ответить по её раздумьям", told)
        notes, words = self.sent[1]["messages"]
        self.assertEqual(notes, {"role": "assistant", "content": "Разбор. " + self.LAP})
        self.assertEqual((words["content"], self.sent[1]["reasoning_effort"]), (prov.FINISH, "none"))

    def test_circle_midway_is_not_answered_from_thoughts(self):
        import critic.judge as judge
        menu = judge.menu_text({"facets": {"hook": {"axes": [{"id": "opening_line", "evidence": "required", "values": ["strong"]}]}}},
                               ["hook"])
        body = {"model": "m", "temperature": 0.0, "messages": [{"role": "user", "content": menu}]}
        _got, temps, _told = self._stream(self.CIRCLE, self.GOOD, body=body)
        self.assertEqual(temps, [0.0, 0.1])
        named = [{"choices": [{"delta": {"reasoning": "opening_line: strong. "}}]}] + self.CIRCLE
        _got, temps, _told = self._stream(named, self.GOOD, body=body)
        self.assertEqual(temps, [0.0, 0.0])

    def test_broken_stream_is_answered_from_ready_thoughts(self):
        import critic.judge as judge
        menu = judge.menu_text({"facets": {"hook": {"axes": [{"id": "opening_line", "evidence": "required", "values": ["strong"]}]}}},
                               ["hook"])
        body = {"model": "m", "temperature": 0.0, "messages": [{"role": "user", "content": menu}]}
        cut = [{"choices": [{"delta": {"reasoning": "opening_line: strong."}}]}]
        got, temps, told = self._stream(cut, self.GOOD, body=body)
        self.assertEqual((got["choices"][0]["message"]["content"], temps), ("Да", [0.0, 0.0]))
        self.assertEqual(self.sent[1]["messages"][1], {"role": "assistant", "content": "opening_line: strong."})
        self.assertIn("связь оборвалась, прошу ответить по готовым раздумьям", told)
        early = [{"choices": [{"delta": {"reasoning": "Начну разбор."}}]}]
        self._stream(early, self.GOOD, body=body)
        self.assertEqual(self.sent[1]["messages"], body["messages"])
        self._stream(cut, self.GOOD)                                  # не судья: закончены ли раздумья, не узнать
        self.assertEqual(self.sent[1]["messages"], [])

    def test_circle_is_asked_again_warmer(self):
        empty = [{"choices": [{"delta": {}, "finish_reason": "stop"}]}]
        got, temps, told = self._stream(self.CIRCLE, empty, self.GOOD)
        self.assertEqual((got["choices"][0]["message"]["content"], temps), ("Да", [0.0, 0.0, 0.1]))
        self.assertEqual(self.sent[2]["messages"], [])
        self.assertIn("модель пошла по кругу, спрашиваю ещё раз", told)
        got, temps, _ = self._stream(*[self.CIRCLE] * 8)
        self.assertIn("по кругу", got)
        self.assertEqual(temps, [0.0, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.5])

    def test_parallel_tells_every_run(self):
        import critic.provider as prov
        told = []

        def ask():
            prov.follow(told.append)
            prov.parallel(lambda: prov._tell.get()("готово"), 2)
        contextvars.copy_context().run(ask)
        self.assertEqual(told[-1], "прогон 1: готово, прогон 2: готово")

    def test_waits_when_service_is_busy(self):
        import io
        import urllib.error
        import critic.provider as prov
        answer = self._answer

        def run(codes, text="занято"):
            pauses, seq = [], iter(codes)

            def urlopen(_req, timeout):
                code = next(seq)
                if code == 200:
                    return answer(b'{"ok": 1}', "application/json")
                raise urllib.error.HTTPError("https://a/v1", code, "", {}, io.BytesIO(text.encode("utf-8")))
            with mock.patch.object(prov.urllib.request, "urlopen", urlopen), \
                    mock.patch.object(prov.time, "sleep", pauses.append):
                try:
                    return prov._post("https://a/v1", {}, {}, 1, 1), pauses
                except ProviderError as e:
                    return str(e)[:8], pauses
        self.assertEqual(run([429, 429, 200]), ({"ok": 1}, [10, 20]))
        self.assertEqual(run([429] * 9), ("HTTP 429", list(prov.BUSY_WAITS)))
        self.assertEqual(run([429], "insufficient_quota"), ("HTTP 429", []))      # кончились деньги: ждать нечего
        self.assertEqual(run([503, 200]), ({"ok": 1}, [1.5]))

    def test_model_check(self):
        import critic.provider as prov
        ok = {"choices": [{"message": {"content": "да"}}]}
        empty = {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}

        def check(*answers):
            with mock.patch.object(prov, "_post", side_effect=answers) as post:
                got = prov.check(prov.make_provider("openai", "https://a/v1", "k"), "m")
            return got[0], post.call_count
        self.assertEqual(check(ok), (True, 1))
        self.assertEqual(check(empty), (True, 1))                    # думала молча, но работает
        silent = {"choices": [{"message": {"role": "assistant"}, "finish_reason": "length"}]}
        self.assertEqual(check(silent), (True, 1))                   # так Requesty отвечает за Gemma
        self.assertEqual(check(ProviderError("HTTP 400: лимит"), ok), (True, 2))
        self.assertEqual(check(ProviderError("HTTP 404: нет такой")), (False, 1))
        self.assertEqual(check(ProviderError("HTTP 400: a"), ProviderError("HTTP 400: b")), (False, 2))
        self.assertEqual(check(ProviderError("HTTP 429: занято")), (None, 1))      # сбой — не приговор
        self.assertEqual(check(ProviderError("Сбой запроса: timed out")), (None, 1))

    def test_provider_off_keeps_data_and_frees_role(self):
        from critic import config
        two = {"label": "claude", "kind": "anthropic", "base_url": "https://b/v1", "key_name": "slot2",
               "on": False, "judge_model": "claude-x"}
        cfg, got = self._saved({**self.PAID, "slot2": two}, {"judge": "slot2", "voice": "slot1"},
                               slot1="k", slot2="k2")
        self.assertEqual(config.roles(cfg), self.BOTH)
        self.assertEqual(config.providers(cfg)["slot2"], two)
        self.assertEqual([k for _u, k in got], ["k", "k"])

    def test_providers_legacy_fallback(self):
        from critic import config
        cfg = {"provider": {"name": "requesty", "base_url": "https://r/v1"}}
        pv = config.providers(cfg)
        self.assertEqual(pv["slot1"]["kind"], "openai")
        self.assertEqual(pv["slot1"]["base_url"], "https://r/v1")
        self.assertEqual(config.roles(cfg), {"judge": "slot1", "voice": "slot1"})


class TestChunks(unittest.TestCase):
    def _script(self):
        def f(facet, axis, val, sev, level, structure=None, group=None, concepts=None):
            return {"facet": facet, "axis": axis, "value": val, "evidence": "цитата",
                    "severity": sev, "level": level, "structure": structure,
                    "group": group, "concepts": concepts or []}
        return {
            "praise_significant": [f("arc", "arc_type", "positive", 1.0, "significant"),
                                   f("character-appeal", "flaw", "present", 0.9, "significant")],
            "critique_significant": [f("architecture", "kisho_parts", "missing-ten", 0.9,
                                       "significant", "kishotenketsu", "kishotenketsu", ["STR-008"])],
            "praise_minor": [f("prose", "density", "controlled", 0.4, "minor"),
                             f("tone", "register", "lyrical", 0.3, "minor")],
            "critique_minor": [f("repetition", "repeats", "x×3", 0.2, "minor")],
            "fit": {"kishotenketsu": "strong"}, "structures": ["kishotenketsu"]}

    def test_digest_and_budget(self):
        from critic import chunks
        ch = chunks.build(self._script())
        by = {c["key"]: c for c in ch}
        self.assertIn("facet:arc", by)                  # arc отдельно (в другом кластере)
        self.assertIn("facet:character-appeal", by)
        self.assertIn("structure:kishotenketsu", by)
        self.assertIn("minor:Мелочи по языку", by)       # мелочь → сводный блок
        self.assertTrue(by["facet:arc"]["significant"])
        self.assertTrue(by["minor:Мелочи по языку"]["digest"])
        self.assertGreaterEqual(by["structure:kishotenketsu"]["budget"], 3)
        lo, hi = chunks.total_budget(ch)
        self.assertGreater(hi, lo)

    def test_topic_plan_order(self):
        from critic import chunks
        ch = chunks.build(self._script())
        names = [c["key"] for c in ch]
        self.assertEqual(names[0], "facet:arc")                # дуга — первая
        self.assertLess(names.index("structure:kishotenketsu"),
                        names.index("minor:Мелочи по языку"))   # мелочи — внизу
        self.assertEqual(ch[-1]["cluster"], "Мелочи")
        self.assertEqual(ch[0]["cluster"], "Форма и структура")

    def test_architecture_common_is_structure_cluster(self):
        from critic import chunks
        sc = {"praise_significant": [{"facet": "architecture", "axis": "climax", "value": "clear",
                                      "evidence": "", "severity": 1.0, "level": "significant",
                                      "structure": None, "group": None, "concepts": []}],
              "critique_significant": [], "praise_minor": [], "critique_minor": [],
              "fit": {}, "structures": []}
        self.assertEqual(chunks.build(sc)[0]["cluster"], "Форма и структура")

    def test_no_facet_in_other_cluster(self):
        from critic import chunks
        L = load_labels()
        bad = [f for f in L["facets"]
               if chunks._cluster({"kind": "facet", "facets": {f}, "digest": False,
                                   "sev": 0})[0] == 8]
        self.assertEqual(bad, [])                    # «Прочее» пусто (кроме branching)

    def test_axis_order_covers_all_axes(self):
        from critic import chunks
        L = load_labels()
        miss = [(f, a["id"]) for f, d in L["facets"].items()
                for a in d.get("axes", []) if a["id"] not in chunks.AXIS_ORDER.get(f, [])]
        self.assertEqual(miss, [])

    def test_axis_order_sorts_findings(self):
        from critic import chunks
        sc = self._script()
        sc["critique_significant"] = [
            {"facet": "tension-rhythm", "axis": "stakes", "value": "flat", "evidence": "",
             "severity": 0.9, "level": "significant", "structure": None, "group": None,
             "concepts": []},
            {"facet": "tension-rhythm", "axis": "wave", "value": "weak", "evidence": "",
             "severity": 0.9, "level": "significant", "structure": None, "group": None,
             "concepts": []}]
        c = [x for x in chunks.build(sc) if x["key"] == "facet:tension-rhythm"][0]
        self.assertEqual([e["axis"] for e in c["critique"]], ["wave", "stakes"])

    def test_brief_has_levels_budget_and_refs(self):
        from critic import chunks
        sc = self._script()
        b = chunks.brief(sc, chunks.build(sc), concept_names={"STR-008": "Ки-сё-тэн-кэцу"},
                         max_minor=2)
        self.assertIn("не больше 2 мелких", b)
        self.assertIn("§STR-008 Ки-сё-тэн-кэцу", b)
        self.assertIn("[значимо]", b)
        self.assertIn("[мелко]", b)
        self.assertIn("предл.", b)


class TestAdvice(unittest.TestCase):
    """Голос получает к замечаниям пояснение и рецепт и форму совета (D-215)."""

    @classmethod
    def setUpClass(cls):
        from critic import chunks
        from critic.knowledge import load_concepts
        cls.labels = load_labels()
        cls.advice = chunks.advice_map(cls.labels, load_concepts())

    def _entry(self, facet, axis, value):
        return {"facet": facet, "axis": axis, "value": value, "evidence": "он смотрел на море",
                "severity": 0.9, "level": "significant", "concepts": []}

    def test_every_bad_value_can_be_explained(self):
        from critic import chunks
        for (f, a), ax in structures.axis_index(self.labels).items():
            for v in (ax.get("polarity") or {}).get("bad") or []:
                lines = chunks._advice_lines(self._entry(f, a, v), self.advice)
                self.assertEqual(len(lines), 3, (f, a, v))

    def test_brief_explains_critique_only_and_by_value(self):
        from critic import chunks
        sc = {"critique_significant": [self._entry("arc", "agency", "low"),
                                       self._entry("tension-rhythm", "scene_sequel", "reaction-heavy"),
                                       self._entry("theme", "on_the_nose", "heavy")],
              "praise_significant": [self._entry("hook", "opening_line", "strong")]}
        cs = chunks.build(sc)
        b = chunks.brief(sc, cs, advice=self.advice)
        self.assertIn("дать герою решение/действие, влияющее на исход", b)
        self.assertIn("поступок: герой чего-то добивается", b)
        self.assertNotIn("миг на чувство", b)                      # рецепт для action-heavy
        self.assertNotIn("раннюю реплику, задающую тему", b)       # рецепт THM-005 тут вреден
        self.assertEqual(b.count("что сделать:"), 3)
        self.assertNotIn("что сделать:", chunks.brief(sc, cs))     # в диалог — без пояснений

    def test_budget_follows_content(self):
        from critic import chunks
        axes = ["agency", "arc_type", "want_need_gap", "lie_believed", "change_evidence"]
        bad = [self._entry("arc", a, "x") for a in axes]
        note = [{"facet": "arc", "axis": "lie_believed", "value": "implied"}]

        def size(crit=(), minor=(), praise=(), notes=None):
            return chunks.build({"critique_significant": list(crit), "critique_minor": list(minor),
                                 "praise_significant": list(praise)}, notes=notes)[0]["budget"]

        self.assertEqual(size(bad[:2], praise=bad[2:4], notes=note), 10)   # 1 + 3·2 + 2 + 1
        self.assertEqual(size(bad[:1], minor=[dict(bad[1], level="minor")]), 6)
        self.assertEqual(size(bad), 16)                                    # важное потолок не ужимает
        big = [dict(e, win="big") for e in bad]
        small = [dict(e, win="small", level="minor") for e in bad]
        self.assertEqual(size(praise=big[:3]), 7)                          # 1 + 2·3
        self.assertEqual(size(bad[:1], praise=big[1:3]), 9)                # 1 + 3 + 2·2 + что беречь
        self.assertEqual(size(bad[:1], praise=small[1:]), 5)               # все малые — одной фразой
        self.assertEqual(size(bad[:3], praise=big[3:] + small[:2]), 15)    # большие удачи тоже не ужимает

    def test_unexplained_groups_quotes_and_blocks(self):
        marks = [(m, {"name": "Т"}, self._entry("arc", "agency", "low")) for m in ("С1", "С2", "У1")]
        ok = ("[придирчива] [С1][С2] Герой ждёт. Дай ему шаг. [восторг] Ура! "
              "[тронута] [Y 1] Чашка вернулась в финале. Вот от этого и щиплет в носу.")
        self.assertEqual(voice.unexplained(ok, marks), [])
        self.assertEqual(voice.strip_marks(ok).count("С1"), 0)
        self.assertEqual(voice.strip_marks("Стоит. — **[С1]** Герой ждёт. **[С2] [У1]** Да. Шаг — [С4] да."),
                         "Стоит. Герой ждёт. Да. Шаг — да.")
        self.assertEqual(voice.strip_marks("[умилена] Живые §STR-002. [У...] Тонкий. **[С…]** Часто §repetition.repeats. Да §tension-rhythm.wave."),
                         "[умилена] Живые §STR-002. Тонкий. Часто. Да.")
        self.assertEqual(voice.split_emotions(voice.strip_marks(ok))[0],
                         ("придирчива", "Герой ждёт. Дай ему шаг."))
        poor = ("[придирчива] [С1] Герой ждёт: «Сел. Встал. Ушёл». [С2] Ставки плоские. "
                "[восторг] А финал хорош. Правда! Очень.")
        self.assertEqual(voice.unexplained(poor, marks), ["С1", "С2", "У1"])

    def test_compose_asks_once_to_explain_and_keeps_better(self):
        from critic import chunks

        class P:
            def __init__(self, *answers):
                self.answers, self.seen = list(answers), []

            def chat(self, model, msgs, **kw):
                self.seen.append(msgs[-1]["content"])
                return self.answers.pop(0)

        sc = {"critique_significant": [self._entry("arc", "agency", "low")]}
        kw = {"chunks": chunks.build(sc), "advice": self.advice}
        good = "[придирчива] [С1] Он только смотрит. Так за него не болеешь. Пусть шагнёт к воде."
        bad = "[придирчива] Он только смотрит. Жаль. Ну вот."
        p = P(bad, good)
        self.assertEqual(voice.compose(p, "m", sc, **kw), good.replace("[С1] ", ""))
        self.assertIn("[С1] Арка героя", p.seen[1])
        p = P(good)
        voice.compose(p, "m", sc, **kw)
        self.assertEqual(len(p.seen), 1)
        p = P(good.replace("[придирчива] ", "[придирчива] " + "слово " * 30 + ". "), bad)
        self.assertIn("шагнёт", voice.compose(p, "m", sc, **kw))      # вариант хуже не берём

    def test_judge_does_not_see_advice_and_praise(self):
        menu = judge.menu_text(self.labels, list(self.labels["facets"]))
        self.assertNotIn("превращается в мораль", menu)
        self.assertNotIn("'big'", menu)

    def test_free_model_gets_only_what_it_accepts(self):
        """Велик запрос — без рассказа; велик и так — отказ сразу, без четырёх минут ожидания (D-250)."""
        from critic import chunks
        import critic.provider as prov

        class P(prov.OpenAIProvider):
            seen = []

            def chat(self, model, msgs, **kw):
                self.seen.append(prov.size(msgs))
                return "[придирчива] " + "Ответ. " * 300

        sc = {"critique_significant": [self._entry("arc", "agency", "low")]}
        p = P("https://a/v1", "key")
        kw = {"chunks": chunks.build(sc), "advice": self.advice, "story": "а" * 9000}
        voice.compose(p, "m", sc, **kw)
        full, again = p.seen
        self.assertGreater(again, full)
        P.seen, p.request_max = [], full
        voice.compose(p, "m", sc, **kw)
        self.assertEqual(p.seen[0], full)
        self.assertLess(p.seen[1], full)                      # переписать просим уже без рассказа
        real = prov.OpenAIProvider("https://a/v1", "key")
        real.request_max = 10
        with mock.patch.object(prov, "_post") as post, self.assertRaisesRegex(ProviderError, "слишком длинный"):
            real.chat("m", [{"role": "user", "content": "а" * 11}])
        post.assert_not_called()

    def test_compose_gets_form_advice_and_story(self):
        from critic import chunks

        class P:
            def chat(self, model, msgs, **kw):
                self.prompt = msgs[1]["content"]
                return "Раз. Два! Три?"

        sc = {"critique_significant": [self._entry("arc", "agency", "low")]}
        p = P()
        kw = {"chunks": chunks.build(sc), "advice": self.advice, "params": {"style_retry": 0}}
        voice.compose(p, "m", sc, story="Старик сидел на причале.", **kw)
        for part in ("ФОРМА СОВЕТА", "почему важно:", "что сделать:", "Старик сидел на причале."):
            self.assertIn(part, p.prompt)
        voice.compose(p, "m", sc, story="а" * (voice.STORY_MAX + 1), **kw)
        self.assertNotIn("РАССКАЗ (", p.prompt)
        self.assertIn("из цитат брифа", p.prompt)


class TestWins(unittest.TestCase):
    """Удачи делятся на большие, средние и малые по весам и порогам (D-217)."""

    @classmethod
    def setUpClass(cls):
        from critic import chunks
        from critic.knowledge import load_concepts
        cls.labels, cls.rubric = load_labels(), load_rubric()
        cls.advice = chunks.advice_map(cls.labels, load_concepts())

    def _script(self, *rows, conf="high", evidence="он смотрел на море"):
        items = [{"facet": f, "axis": a, "value": v, "evidence": evidence, "confidence": conf}
                 for f, a, v in rows]
        return verdict.build(items, self.labels, self.rubric, local={})

    def test_size_by_value_confidence_and_evidence(self):
        def size(*row, **kw):
            sc = self._script(row, **kw)
            return (sc["praise_significant"] + sc["praise_minor"])[0]["win"]
        self.assertEqual(size("ending", "setup_payoff", "complete"), "big")
        self.assertEqual(size("dialogue", "subtext", "rich"), "big")          # вес грани не мешает
        self.assertEqual(size("dialogue", "subtext", "functional"), "small")
        self.assertEqual(size("ending", "final_image", "yes"), "mid")
        self.assertEqual(size("ending", "setup_payoff", "complete", conf="low"), "mid")
        self.assertEqual(size("ending", "setup_payoff", "complete", evidence=""), "mid")

    def test_themes_differ_and_nothing_is_picked(self):
        from critic import chunks
        sc = self._script(("ending", "setup_payoff", "complete"), ("hook", "opening_line", "strong"),
                          ("ending", "emotional_landing", "lands"), ("arc", "agency", "low"),
                          ("arc", "want_need_gap", "partial"))
        cs = chunks.build(sc)
        wins = {c["name"]: [chunks.win(e) for e in c["praise"]] for c in cs}
        self.assertEqual(wins["Завязка и финал"], ["big"] * 3)
        self.assertEqual(wins["Арка героя"], ["small"])
        self.assertEqual([m for m, _, _ in chunks.voice_marks(cs)], ["С1", "У1", "У2", "У3"])
        b = chunks.brief(sc, cs, advice=self.advice)
        self.assertEqual(b.count("→ метка [У"), 3)
        self.assertEqual(b.count("(вскользь)"), 3)                 # и две, посчитанные кодом
        self.assertEqual(b.count("почему это действует:"), 3)
        self.assertNotIn("удача", b)                               # голос повторял бы это вслух
        self.assertNotIn("вскользь", chunks.brief(sc, cs))         # в диалог — без пометок

    def test_every_big_value_can_be_explained(self):
        for (f, a), ax in structures.axis_index(self.labels).items():
            if (ax.get("praise") or {}).get("big"):
                self.assertTrue(self.advice[(f, a)]["good"], (f, a))

    def test_big_values_need_confidence(self):
        for (f, a), ax in structures.axis_index(self.labels).items():
            w = self.rubric["weights"]["facet"].get(f, 0.5)
            for v in (ax.get("praise") or {}).get("big") or []:
                self.assertEqual(verdict.win_size(ax, v, w, "high", "ц", self.rubric), "big", (f, a))
                self.assertNotEqual(verdict.win_size(ax, v, w, "low", "ц", self.rubric), "big")


class TestIntentsAndNotes(unittest.TestCase):
    def _script(self):
        def f(facet, axis, val, sev, level, structure=None, group=None):
            return {"facet": facet, "axis": axis, "value": val, "evidence": "цитата",
                    "severity": sev, "level": level, "structure": structure, "group": group,
                    "concepts": []}
        return {
            "praise_significant": [f("arc", "arc_type", "positive", 1.0, "significant"),
                                   f("immercion", "grounding", "clear", 0.9, "significant"),
                                   f("immersion", "sensory_channels", "multi", 0.9, "significant")],
            "critique_significant": [f("architecture", "kisho_parts", "missing-ten", 0.8,
                                       "significant", "kishotenketsu", "kishotenketsu")],
            "praise_minor": [], "critique_minor": [],
            "fit": {"kishotenketsu": "strong", "freytag": "partial"},
            "structures": ["kishotenketsu", "freytag"], "genres": []}

    def test_intents_derived_with_distinguishing(self):
        from critic import chunks
        sc = self._script()
        ints = chunks.intents(sc, chunks.build(sc),
                              {"dialogue_ratio": 0.0, "tension_peak": {"quartile": "Q3"}})
        self.assertTrue(ints)
        self.assertTrue(ints[0]["leading"])
        for it in ints:
            self.assertTrue(it["supports"])
        for it in ints[1:]:
            self.assertTrue(it["distinguishing"])          # альтернатива обязана отличаться

    def test_intents_empty_when_nothing(self):
        from critic import chunks
        self.assertEqual(chunks.intents({"fit": {}, "structures": [], "genres": []}, []), [])

    def test_notes_attach_to_theme(self):
        from critic import chunks
        sc = self._script()
        notes = [{"facet": "architecture", "axis": "turn_reframe", "value": "yes",
                  "confidence": "high", "evidence": ""}]
        ch = chunks.build(sc, notes=notes)
        c = [x for x in ch if "architecture" in x["facets"]][0]
        self.assertTrue(any(n["axis"] == "turn_reframe" for n in c["notes"]))

    def test_brief_has_intents(self):
        from critic import chunks
        sc = self._script()
        ints = chunks.intents(sc, chunks.build(sc))
        b = chunks.brief(sc, chunks.build(sc), intents=ints)
        self.assertIn("ПРЕДПОЛОЖЕНИЯ О ЗАМЫСЛЕ", b)
        self.assertIn("[ведущее]", b)


class TestQuotes(unittest.TestCase):
    POE, WELLS = "sources/pd/poe", "sources/pd/wells"

    @staticmethod
    def _q(text, author, folder, *axes):
        return {"text": text, "author": author, "title": "Т", "folder": folder,
                "axes": {tuple(a.split(".")) for a in axes}, "why": "w", "rank": 0}

    def _chunks(self, *axes, level="significant"):
        from critic import chunks
        crit = [{"facet": f, "axis": a, "value": "x", "level": level, "severity": 0.9 - i / 10}
                for i, (f, a) in enumerate(x.split(".") for x in axes)]
        return chunks.build({"critique_significant": crit})

    def test_pool_is_verbatim_and_signed(self):
        import re as _re
        from critic import quotes
        from critic.knowledge import C, load_quotes
        for e in load_quotes(C / "quotes.txt"):
            txt = (C / "fixtures" / e["fixture"]).read_text(encoding="utf-8")
            self.assertIn(e["quote"], _re.sub(r"\s+", " ", txt))
        pool = quotes.pool()
        self.assertTrue(all(q["author"] and q["axes"] for q in pool))
        for folder in (self.POE, self.WELLS, "sources/pd/doyle", "sources/pd/verne"):
            self.assertTrue(any(q["folder"] == folder for q in pool), folder)

    def test_local_quotes_live_in_examples_local(self):
        import tempfile
        from critic import knowledge, quotes
        body = ("examples: []\nquotes:\n  - {id: QL-001, fixture: sources/local/asimov/split/x.txt, "
                "title: Последний вопрос, quote: Цитата из личной копии, "
                "shows: [theme.controlling_idea], why: w}\n")
        orig = knowledge.C
        with tempfile.TemporaryDirectory() as d:
            for f in orig.iterdir():
                if f.name != "examples_local.txt":
                    (Path(d) / f.name).symlink_to(f)
            (Path(d) / "examples_local.txt").write_text(body, encoding="utf-8")
            knowledge.C = Path(d)
            try:
                got = [q for q in quotes.pool() if q["folder"] == "sources/local/asimov"]
                judge_sees = knowledge.load_examples_local()["examples"]
            finally:
                knowledge.C = orig
        self.assertEqual([(q["author"], q["title"]) for q in got],
                         [("Айзек Азимов", "Последний вопрос")])
        self.assertEqual(judge_sees, [])

    def test_attach_preferred_first_and_budget(self):
        from critic import chunks, quotes
        cs = self._chunks("theme.controlling_idea", "dialogue.subtext")
        before = chunks.total_budget(cs)[0]
        pool = [self._q("чужая цитата о теме", "Чехов", "sources/pd/chekhov", "theme.controlling_idea"),
                self._q("цитата любимого автора", "По", self.POE, "dialogue.subtext")]
        got = quotes.attach(cs, pool, preferred={self.POE})
        self.assertEqual([q["author"] for q in got], ["По"])       # тем мало — одна цитата
        self.assertEqual(chunks.total_budget(cs)[0], before + quotes.QUOTE_BONUS)
        self.assertIn("ЦИТАТА [Ц1]", chunks.brief({}, cs))

    def test_attach_limit_distinct_and_stable(self):
        from critic import quotes
        axes = ("theme.controlling_idea", "dialogue.subtext", "arc.agency",
                "character-appeal.flaw", "worldbuilding.specificity")
        pool = [self._q(f"цитата {i} про {a}", au, fo, a) for i, a in enumerate(axes)
                for au, fo in (("По", self.POE), ("Уэллс", self.WELLS))]
        with mock.patch.object(quotes, "QUOTE_EVERY", 10):
            runs = [quotes.attach(self._chunks(*axes), pool, preferred={self.POE, self.WELLS},
                                  seed="h") for _ in range(3)]
        self.assertEqual(len(runs[0]), 2)
        self.assertEqual({q["author"] for q in runs[0]}, {"По", "Уэллс"})
        self.assertEqual([q["n"] for q in runs[0]], [1, 2])
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[1], runs[2])

    def test_attach_dose_follows_length_and_prefers_critique(self):
        from critic import chunks, quotes
        axes = ("arc.agency", "architecture.climax", "tension-rhythm.stakes", "character-appeal.flaw",
                "theme.controlling_idea", "worldbuilding.specificity", "prose.density", "dialogue.subtext")
        pool = [self._q(f"цитата про {a}", "По", self.POE, a) for a in axes]

        def dose(total, bank=pool):
            cs = self._chunks(*axes)
            for c in cs:
                c["budget"] = total / len(cs)
            return len(quotes.attach(cs, bank, preferred={self.POE}))

        self.assertEqual([dose(n) for n in (8, 26, 28, 70, 85)], [1, 1, 2, 4, 5])
        self.assertEqual(dose(85, pool[:2]), 2)                    # подходящих мало — цитат меньше
        e = {"value": "x", "level": "significant"}
        cs = chunks.build({"praise_significant": [dict(e, facet="arc", axis="agency", severity=1.0)],
                           "critique_significant": [dict(e, facet="theme", axis="controlling_idea",
                                                         severity=0.7)]})
        got = quotes.attach(cs, pool, preferred={self.POE})
        self.assertEqual([(q["axis"], q["critique"]) for q in got], [("theme.controlling_idea", True)])
        self.assertIn("[Ц1] к замечанию", chunks.brief({}, cs))

    def test_attach_spreads_over_clusters(self):
        from critic import quotes
        cs = self._chunks("arc.agency", "architecture.climax", "theme.controlling_idea",
                          "worldbuilding.specificity")
        pool = [self._q("цитата про героя", "По", self.POE, "arc.agency"),
                self._q("цитата про пик", "Уэллс", self.WELLS, "architecture.climax"),
                self._q("цитата про смысл", "Уэллс", self.WELLS, "theme.controlling_idea")]
        with mock.patch.object(quotes, "QUOTE_EVERY", 8):
            got = quotes.attach(cs, pool, preferred={self.POE, self.WELLS})
        self.assertEqual([q["axis"] for q in got], ["arc.agency", "theme.controlling_idea"])

    def test_attach_skips_minor_foreign_axis_and_own_story(self):
        from critic import quotes
        pool = [self._q("Минутная стрелка двигалась", "По", self.POE, "theme.controlling_idea")]
        self.assertEqual(quotes.attach(self._chunks("arc.agency"), pool, preferred=set()), [])
        self.assertEqual(quotes.attach(self._chunks("theme.controlling_idea"), pool, preferred=set(),
                                       story="Тут Минутная  стрелка\nдвигалась сама."), [])
        self.assertEqual(quotes.attach(self._chunks("prose.density", level="minor"),
                                       pool, preferred=set()), [])

    def test_render(self):
        from critic import quotes
        qs = [{"n": 1, "text": "Тихо «скрипнул» пол.", "author": "По", "title": "Дом"},
              {"n": 2, "text": "и стало темно", "author": "Уэллс", "title": ""}]
        out = quotes.render("[умилена] Гляди: «[Ц1]» Видишь? А тут [ц 2], вот. [Ц1] [Ц7]", qs)
        self.assertEqual(out, "[умилена] Гляди: «Тихо „скрипнул“ пол» (По, «Дом»). Видишь? "
                              "А тут «…и стало темно…» (Уэллс), вот.")
        typed = quotes.render("Вот: «Тихо «скрипнул» пол.» Да.", qs)   # модель переписала сама
        self.assertEqual(typed, "Вот: «Тихо „скрипнул“ пол» (По, «Дом»). Да.")
        self.assertEqual(quotes.used("нет меток [Ц9]", qs), set())

    def test_compose_inserts_quote_and_asks_again_if_missing(self):
        from critic import quotes

        class P:
            def __init__(self, *answers):
                self.answers, self.seen = list(answers), []

            def chat(self, model, msgs, **kw):
                self.seen.append(msgs)
                return self.answers.pop(0)

        body = "[задумчива] Похоже, ты хотел тайну. Но она спряталась. Жалко же! "
        cs = self._chunks("theme.controlling_idea")
        quotes.attach(cs, [self._q("Старик умер молча", "По", self.POE, "theme.controlling_idea")],
                      preferred=set())
        p = P(body, body + "Смотри: [Ц1] Попробуй так же.")
        out = voice.compose(p, "m", {}, chunks=cs)
        self.assertEqual(len(p.seen), 2)
        self.assertIn("не в счёт", p.seen[0][1]["content"])
        self.assertIn("[Ц1]", p.seen[1][-1]["content"])
        self.assertIn("«Старик умер молча…» (По, «Т»).", out)
        self.assertNotIn("[Ц", out)

    def test_compose_without_quotes_forbids_inventing(self):
        class P:
            def chat(self, model, msgs, **kw):
                self.prompt = msgs[1]["content"]
                return "Раз. Два! Три?"
        p = P()
        voice.compose(p, "m", {}, chunks=self._chunks("theme.controlling_idea"))
        self.assertIn("Не цитируй писателей по памяти", p.prompt)


class TestWaitingBubble(unittest.TestCase):
    """Облачко ожидания (D-212)."""

    class P:
        def __init__(self, *says):
            self.says, self.asked = list(says), []

        def chat(self, model, messages, **k):
            self.asked.append(messages)
            s = self.says.pop(0)
            if isinstance(s, Exception):
                raise s
            return s

    def test_bubble_takes_whole_bank_preferred_more_often(self):
        import random
        from critic import quotes, waiting
        pool = quotes.pool()
        whole = {q["text"] for q in pool if q["rank"] == 0}
        verne = "sources/pd/verne"
        got = waiting.Talk("Рассказ.", preferred={verne}).quotes
        self.assertEqual({q["text"] for q in got}, whole)
        first = [waiting.Talk("Рассказ.", bank=pool, preferred={verne}, rng=random.Random(i)).quotes[0]
                 for i in range(300)]
        fair = sum(q["folder"] == verne for q in got) / len(got)
        share = sum(q["folder"] == verne for q in first) / len(first)
        self.assertTrue(1.5 * fair < share < 0.5, (fair, share))
        own = waiting.Talk("Рассказ. " + got[0]["text"]).quotes
        self.assertNotIn(got[0]["text"], {q["text"] for q in own})     # цитата из самого рассказа

    def test_review_chooses_from_whole_bank(self):
        from unittest import mock
        from critic import pipeline, quotes, voice
        story = "Старик вышел к морю. Море молчало, и он молчал. Потом он ушёл домой."
        seen = {}

        def attach(chunks, bank, **k):
            seen["bank"] = {q["text"] for q in bank}
            return []

        with mock.patch.object(pipeline.config, "provider_for", return_value=None), \
                mock.patch.object(pipeline.genre, "detect", return_value=[]), \
                mock.patch.object(quotes, "attach", side_effect=attach), \
                mock.patch.object(voice, "compose", return_value="ок"):
            pipeline.review(story, judge_fn=lambda: [])
        self.assertEqual(seen["bank"], {q["text"] for q in quotes.pool()})

    def test_talk_real_quotes_no_repeats_and_work_lines(self):
        from critic import quotes, waiting
        p = self.P(*[f"Ого, номер {i}!" for i in range(40)])
        t = waiting.Talk("Рассказ.", p, "m")
        got = [t.next() for _ in range(14)]
        qs = [g["quote"]["text"] for g in got if g["quote"]]
        self.assertEqual(len(qs), len(set(qs)))
        self.assertLessEqual(set(qs), {q["text"] for q in quotes.pool()})
        self.assertIsNone(got[2]["quote"])                       # каждое третье — о работе
        self.assertIn(quotes.quoted(got[0]["quote"]), p.asked[0][1]["content"])
        self.assertIn("Ого, номер 0!", p.asked[1][1]["content"])     # просим не повторяться

    def test_talk_without_voice(self):
        from critic import address, waiting
        t = waiting.Talk("Рассказ.", self.P(*[RuntimeError("429")] * 200), "m")
        t.quotes = t.quotes[:12]
        got = [t.next() for _ in range(3)]
        self.assertTrue(got[0]["quote"] and got[0]["remark"] == "")
        self.assertIn(got[2]["remark"], [address.you(ln, t.user) for ln in waiting.work_lines()])
        rest = [t.next() for _ in range(40)]
        self.assertIsNone(rest[-1])                              # всё сказано — молчим

    def test_clean_remark(self):
        from critic import waiting
        q = {"text": "Минутная стрелка на часах двигалась скорее, чем моя рука."}
        self.assertEqual(waiting.clean("[восторг] «Ой, мурашки!»"), "Ой, мурашки!")
        self.assertEqual(waiting.clean("Поли: Ой!\nСтрашно."), "Ой! Страшно.")
        self.assertIn("рука", waiting.clean("Ага, «скорее, чем моя рука», как я утром.", q))
        for bad in ("", "[озорство]", "Как писал Чехов: «в человеке должно быть всё прекрасно»."):
            with self.assertRaises(ValueError):
                waiting.clean(bad, q)
        long = "Раз предложение подлиннее для проверки. " * 8
        self.assertLessEqual(len(waiting.clean(long)), waiting.REMARK_MAX)

    def test_schedule_and_fade(self):
        from critic import waiting
        s = waiting.Schedule(100.0)
        self.assertTrue(s.want(100.0))                           # реплику просим сразу
        self.assertFalse(s.show(119.9, True, False))
        self.assertFalse(s.show(121.0, None, False))             # голос опаздывает — ждём
        self.assertTrue(s.show(123.0, True, False))
        self.assertFalse(s.show(179.0, True, False))
        self.assertTrue(s.show(180.0, True, False))              # отсчёт от начала разбора
        self.assertFalse(s.show(240.0, True, True))              # прошлое ещё под курсором
        self.assertFalse(s.show(299.0, True, False))
        self.assertTrue(s.show(300.0, True, False))
        self.assertEqual([waiting.alpha(x) for x in (0, 15, 17.5, 20)], [1, 1, 0.5, 0])
        c = waiting.Clock(0.0)
        self.assertEqual(c.tick(18.0), 18.0)
        c.hover = True
        self.assertEqual(c.tick(60.0), waiting.FADE_FROM)        # под курсором снова целое
        c.hover = False
        self.assertEqual(c.tick(62.0), waiting.FADE_FROM + 2)


class TestPersonaUser(unittest.TestCase):
    def test_meta_and_user_line(self):
        from critic import persona
        m = persona.meta("- имя: Поли\n- роль: драматург\n")
        self.assertEqual(m["name"], "Поли")
        self.assertEqual(m["role"], "драматург")
        self.assertIn("мужском роде", persona.user_line({"name": "Дима", "gender": "m"}))
        self.assertIn("без указания рода", persona.user_line({}))

    def test_minor_forms_compressed(self):
        from critic import chunks
        sc = {"praise_significant": [], "critique_significant": [],
              "praise_minor": [{"facet": "architecture", "axis": "freytag_pyramid", "value": "clear",
                                "evidence": "", "severity": 0.3, "level": "minor",
                                "structure": "freytag", "group": None, "concepts": []}],
              "critique_minor": [], "fit": {"freytag": "partial"}, "structures": ["freytag"],
              "genres": []}
        keys = [c["key"] for c in chunks.build(sc)]
        self.assertIn("minor:формы", keys)                 # сжато в один блок
        self.assertNotIn("structure:freytag", keys)


class TestMultiAxes(unittest.TestCase):
    def test_canon_multi_order_independent(self):
        vals = ["a", "b", "c"]
        self.assertEqual(judge._canon_multi(vals, "c, a"), "a, c")
        self.assertEqual(judge._canon_multi(vals, ["b", "a", "b"]), "a, b")
        self.assertIsNone(judge._canon_multi(vals, "z"))

    def test_in_menu_multi(self):
        L = load_labels()
        self.assertTrue(judge._in_menu(L, "genre-contract", "genre", "literary, magical-realism"))
        self.assertFalse(judge._in_menu(L, "genre-contract", "genre", "literary, nope"))

    def test_verdict_multi_polarity(self):
        L, R = load_labels(), load_rubric()
        items = [{"facet": "humor", "axis": "humor_type", "value": "verbal, absurd",
                  "confidence": "high", "evidence": "x"}]
        sc = verdict.build(items, L, R)
        self.assertTrue(any(e["axis"] == "humor_type" for e in sc["praise_minor"]))
        self.assertFalse(sc["critique_minor"])


class TestStructures(unittest.TestCase):
    def setUp(self):
        self.L = load_labels()

    def test_applicable_by_form(self):
        flash = structures.applicable(self.L, None, {"scale": "flash", "genre": ["literary"]})
        self.assertIn("kishotenketsu", flash)
        novel = structures.applicable(self.L, None, {"scale": "novel", "genre": ["fantasy"]})
        self.assertNotIn("kishotenketsu", novel)     # ки-сё-тэн-кэцу — не для романа
        self.assertIn("five-act", novel)

    def test_active_margin(self):
        fit = {"three-act": "strong", "freytag": "partial", "mice": "weak"}
        self.assertEqual(structures.active(fit, margin=0, k=3), ["three-act"])
        self.assertEqual(structures.active(fit, margin=1, k=3), ["three-act", "freytag"])
        self.assertEqual(structures.active({"a": "none", "b": "unclear"}), [])

    def test_structure_of_axis(self):
        self.assertEqual(structures.structure_of_axis(self.L, "architecture", "kisho_parts"),
                         "kishotenketsu")
        self.assertIsNone(structures.structure_of_axis(self.L, "architecture", "climax"))

    def test_fit_map(self):
        sig = {("architecture", "fit_kishotenketsu"): "strong",
               ("architecture", "climax"): "clear"}
        self.assertEqual(structures.fit_map(self.L, sig), {"kishotenketsu": "strong"})

    def test_active_genres(self):
        self.assertEqual(structures.active_genres(self.L, ["literary", "magical-realism"]),
                         ["literary"])
        self.assertEqual(structures.active_genres(self.L, ["mystery", "horror"]),
                         ["crime", "horror"])
        self.assertEqual(structures.active_genres(self.L, ["unclear"]), [])

    def test_genre_criteria_menu(self):
        m = judge.menu_text(self.L, ["genre-contract"], ["literary"])
        self.assertIn("literary_conventions", m)
        self.assertNotIn("crime_conventions", m)


class TestJudgeMenu(unittest.TestCase):
    def test_menu_has_fit_and_criteria(self):
        L = load_labels()
        m = judge.menu_text(L, ["architecture"], ["kishotenketsu"])
        self.assertIn("fit_kishotenketsu", m)
        self.assertIn("kisho_parts", m)
        self.assertIn("turn_reframe", m)
        self.assertNotIn("fit_five-act", m)           # неприменимый каркас не показываем


class TestVerdictStructure(unittest.TestCase):
    def test_structure_tag_and_weight(self):
        L, R = load_labels(), load_rubric()
        items = [{"facet": "architecture", "axis": "kisho_parts", "value": "missing-ten",
                  "confidence": "high", "evidence": "x"},
                 {"facet": "architecture", "axis": "climax", "value": "clear",
                  "confidence": "high", "evidence": "x"}]
        sc = verdict.build(items, L, R, structures=["kishotenketsu"],
                           fit={"kishotenketsu": "strong"})
        crit = [e for e in sc["critique_significant"] if e["axis"] == "kisho_parts"]
        self.assertTrue(crit)
        self.assertEqual(crit[0]["structure"], "kishotenketsu")
        self.assertEqual(sc["structures"], ["kishotenketsu"])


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


class TestJudgeParsing(unittest.TestCase):
    def test_unescaped_quotes_inside_evidence(self):
        bad = ('{"labels":[{"facet":"narration","axis":"tense","value":"past",'
               '"confidence":"high","evidence":"опустился", "приходил", "вылетали"}]}')
        data = judge.parse_json(bad)
        self.assertEqual(len(data["labels"]), 1)
        self.assertIn("опустился", data["labels"][0]["evidence"])

    def test_valid_json_untouched(self):
        ok = ('{"labels":[{"facet":"a","axis":"b","value":"c",'
              '"evidence":"одна цитата"}]}')
        self.assertEqual(judge.parse_json(ok)["labels"][0]["evidence"], "одна цитата")


class TestInventedEvidence(unittest.TestCase):
    """I6 / D-210: ярлык с цитатой, которой нет в рассказе, не доходит до отзыва."""

    STORY = ("Стояло утро. Анна вошла в тёмный дом и зажгла лампу.\n\n"
             "— Кто здесь? — спросила она. Никто не ответил, только скрипнула дверь.")

    class Judge:
        def __init__(self, *runs):
            self.runs = list(runs)

        def chat(self, *a, **k):
            run = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return json.dumps({"labels": [
                {"facet": f, "axis": a, "value": v, "confidence": "high", "evidence": e}
                for f, a, v, e in run]}, ensure_ascii=False)

    def setUp(self):
        self.labels = load_labels()

    def _once(self, *run):
        items = judge.judge_once(self.Judge(run), "m", self.labels, ["hook"], self.STORY)
        return {(i["facet"], i["axis"]): i for i in items}

    def _vote(self, *runs):
        items, _ = consensus.run_adaptive(
            self.Judge(*runs), "m", self.labels, ["hook"], self.STORY,
            min_runs=len(runs), max_runs=len(runs), parallel_first=1)
        return {(i["facet"], i["axis"]): i for i in items}

    def test_quote_matching(self):
        text = judge._plain(self.STORY)
        for ok in ("Анна вошла в темный дом", "«анна вошла в тёмный дом»", "Кто здесь?» - спросила она",
                   "Анна вошла… зажгла лампу", "Анна вошла в тёмный дом и заж", "Стояло утро [...] скрипнула дверь.",
                   'вошла", "зажгла", "спросила', "«Стояло утро» / «скрипнула дверь»"):
            self.assertTrue(judge.quote_in_text(ok, text), ok)
        for bad in ("", "…", "Анна убила мужа", "Анна вошла в тёмный дом и закричала от ужаса",
                    "зажгла лампу … Анна вошла", "Анна … она … дверь", "вошла\", \"убила", "тояло утро", "Анна вош"):
            self.assertFalse(judge.quote_in_text(bad, text), bad)

    def test_miscopied_quote_becomes_the_real_one(self):
        story = "Ему захотелось во что бы то ни стало завладеть им. Он лёг на диван и… помер. Стояло у́тро в саду."
        plain = judge._plain(story)
        for said, real in (("Ему захотелось во что бы то ни было завладеть им", "Ему захотелось во что бы то ни стало завладеть им"),
                           ("Придя домой... он лег на диван и… помер.", "он лег на диван и… помер."),
                           ("ему хотелось во что бы то ни стало", "Ему захотелось во что бы то ни стало"),
                           ("стояло утро в саду", "стояло утро в саду"),
                           ("Стояла утро в саду", "Стояло у́тро в саду")):
            self.assertEqual(judge.real_quote(said, story, plain), real)
            self.assertTrue(judge.quote_in_text(real, plain), real)
        for fake in ("", "герой не меняется в ходе сцены", "Был пасмурный вторник", "диван... сад", "он лёг на стол и уснул"):
            self.assertEqual(judge.real_quote(fake, story, plain), fake)

    def test_judge_drops_invented_and_missing(self):
        d = self._once(("hook", "opening_line", "weak", "Был пасмурный вторник"),
                       ("hook", "orientation_speed", "confusing", ""),
                       ("hook", "genre_promise", "misleading", "Дракон расправил крылья"),
                       ("ending", "final_image", "no", ""),
                       ("theme", "on_the_nose", "n/a", "Дракон расправил крылья"),
                       ("ending", "ending_type", "abrupt", "только скрипнула дверь"))
        self.assertEqual(set(d), {("ending", "final_image"), ("theme", "on_the_nose"),
                                  ("ending", "ending_type")})
        self.assertEqual(d[("theme", "on_the_nose")]["evidence"], "")

    def test_structure_and_genre_choice_survive_without_fake_quote(self):
        d = self._once(("architecture", "fit_three-act", "strong", "Дракон расправил крылья"),
                       ("genre-contract", "genre", "horror", "Дракон расправил крылья"))
        self.assertEqual([i["evidence"] for i in d.values()], ["", ""])
        self.assertEqual(d[("architecture", "fit_three-act")]["value"], "strong")

    def test_votes_do_not_restore_confidence(self):
        fake = ("hook", "opening_line", "weak", "Был пасмурный вторник")
        real = ("hook", "opening_line", "weak", "Стояло утро")
        self.assertEqual(self._vote([fake], [fake]), {})
        it = self._vote([fake], [real])[("hook", "opening_line")]
        self.assertEqual((it["confidence"], it["evidence"]), ("low", "Стояло утро"))
        it = self._vote([real], [real])[("hook", "opening_line")]
        self.assertEqual(it["confidence"], "high")

    def test_absence_without_quote_stays_with_low_confidence(self):
        key = ("theme", "position_opposition")
        none, fake = (*key, "none", ""), (*key, "none", "Был пасмурный вторник")
        it = self._vote([none], [none], [none])[key]
        self.assertEqual((it["value"], it["confidence"], it["evidence"]), ("none", "low", ""))
        self.assertEqual(self._vote([none], [(*key, "none", "Никто не ответил")])[key]["confidence"], "high")
        self.assertEqual(self._vote([fake], [fake]), {})             # выдумка отбрасывается и здесь
        self.assertEqual(self._vote([(*key, "two", "")]), {})        # «есть» без цитаты — тоже
        self.assertEqual(self._once(("genre-contract", "promises_met", "no", ""))[
            ("genre-contract", "promises_met")]["confidence"], "low")     # no в YAML — bool (D-42)
        script = verdict.build([it], self.labels, load_rubric())
        self.assertEqual([e["axis"] for e in script["critique_minor"]][:1], ["position_opposition"])

    def test_review_never_sees_invented_quote(self):
        run = [("hook", "opening_line", "weak", "Был пасмурный вторник"),
               ("ending", "ending_type", "abrupt", "только скрипнула дверь")]
        seen = []

        def compose(_p, _m, script, **k):
            seen.append(json.dumps([script, k["chunks"], k["intents"]], ensure_ascii=False, default=str))
            return "отзыв"

        cfg = pipeline.config.load_config()
        cfg["params"]["genre_autodetect"] = False
        with mock.patch.object(pipeline.config, "provider_for", return_value=self.Judge(run)), \
                mock.patch.object(pipeline.voice, "compose", compose):
            out = pipeline.review(self.STORY, cfg=cfg)
        self.assertIn("скрипнула дверь", seen[0])
        self.assertNotIn("вторник", seen[0] + out["chunk_brief"])
        self.assertNotIn("opening_line", seen[0])


class TestPipelineFacets(unittest.TestCase):
    def test_facets_intersect_with_label_facets(self):
        # регрессия: пересечение с ключами словаря labels (а не с labels["facets"]) давало 0 осей
        labels = load_labels()
        sel = {"prose": ["PRS-001"], "ending": ["END-001"]}
        self.assertEqual(sorted(set(sel) & set(labels["facets"])), ["ending", "prose"])
        self.assertEqual(sorted(set(sel) & set(labels)), [])   # старый баг


class TestConsensusClose(unittest.TestCase):
    def test_unclear_axes_ignored(self):
        a = {("f", "a"): "v", ("f", "b"): "w"}
        b = {("f", "a"): "v", ("f", "b"): "unclear"}
        it = iter([a, b])
        items, meta = consensus.run_adaptive(
            None, None, None, None, "t", min_runs=2, max_runs=5,
            judge_fn=lambda: [{"facet": k[0], "axis": k[1], "value": v,
                               "confidence": "high", "evidence": ""}
                              for k, v in next(it).items()],
            similarity=0.9)
        self.assertEqual(meta["runs"], 2)

    def test_stop_against_majority_not_only_previous(self):
        # A, B, A: разовая «икота» B. Новое правило сравнивает с накопленным большинством,
        # поэтому стоп на 3-м прогоне (старое «последние два» тянуло бы дальше — к 4–5).
        A = {"a": "v", "b": "w", "c": "x", "d": "y", "e": "z"}
        B = {"a": "q", "b": "w", "c": "x", "d": "y", "e": "z"}
        seq = iter([A, B, A, A, A])

        def jf():
            d = next(seq)
            return [{"facet": "f", "axis": k, "value": v,
                     "confidence": "high", "evidence": ""} for k, v in d.items()]

        items, meta = consensus.run_adaptive(
            None, None, None, None, "t", min_runs=2, max_runs=5,
            judge_fn=jf, parallel_first=1, similarity=0.9)
        self.assertEqual(meta["runs"], 3)
        val = {(i["facet"], i["axis"]): i["value"] for i in items}
        self.assertEqual(val[("f", "a")], "v")     # победило большинство


class TestVoiceNorms(unittest.TestCase):
    def test_norms_scale_with_thoughts(self):
        n = voice._norms(9)
        self.assertEqual(n["thoughts"], 9)
        self.assertEqual(n["jokes"], 2)          # 9 / 5
        self.assertEqual(n["reactions"], 6)      # 9 / 1.5
        self.assertGreaterEqual(n["jokes"], n["jokes_min"])
        self.assertLessEqual(n["jokes"], n["jokes_max"])
        self.assertLessEqual(n["metaphors"], n["jokes"])   # метафор ещё реже шуток

    def test_style_flags_tag_per_sentence(self):
        # метка эмоции на каждое предложение — блоки должны быть 2–5 предложений
        text = ("[восторг] Раз! [скептична] Два. [придирчива] Три. [задумчива] Четыре. "
                "[озорство] Пять.")
        probs = voice.style_problems(text, voice._norms(9))
        self.assertTrue(any("блок" in p for p in probs))

    def test_script_text_caps_and_counts(self):
        sc = {"praise_significant": [{"facet": "a", "axis": "b", "value": "c", "evidence": ""}] * 9}
        body, shown = voice._script_text(sc, max_sig=3, max_minor=2)
        self.assertEqual(shown, 3)
        self.assertIn("остальное перечислять не нужно", body)

    def test_style_problems_detects_list_and_few_jokes(self):
        text = "Коротко! Ещё раз. А тут, знаешь, я, кажется, очень, прямо, совсем устала и всё."
        probs = voice.style_problems(text, voice._norms(9), ["хомяки"])
        self.assertTrue(any("перечислен" in p for p in probs))
        self.assertTrue(any("шуток" in p for p in probs))


class TestEmotionSplit(unittest.TestCase):
    def test_merges_same_and_changes(self):
        t = "[умилена] Раз! [умилена] Два. [скептична] Три. [восторг] Четыре!"
        runs = voice.split_emotions(t)
        self.assertEqual([e for e, _ in runs], ["умилена", "скептична", "восторг"])
        self.assertEqual(runs[0][1], "Раз! Два.")          # одна плашка, без дубля

    def test_unknown_tag_falls_back(self):
        runs = voice.split_emotions("[чепуха] Текст.")
        self.assertEqual(runs[0][0], "внимательна")

    def test_no_tags_single_block(self):
        runs = voice.split_emotions("Просто текст без меток.")
        self.assertEqual(len(runs), 1)


class TestGuideRefs(unittest.TestCase):
    def test_ref_regex(self):
        import re
        R = re.compile(r"§\s*([A-Z]{2,4}-[0-9]{3})")
        self.assertEqual(R.findall("По §STR-001 и § TEN-004"), ["STR-001", "TEN-004"])

    def test_anchors_exist_in_guide(self):
        import re
        from pathlib import Path
        g = (Path(__file__).resolve().parent.parent / "docs" / "WRITING_GUIDE.md").read_text(encoding="utf-8")
        for cid in ("STR-001", "TEN-001", "PRS-001", "END-003"):
            self.assertIn(f"[{cid}]", g)

    def _found(self, text, seen=None):
        from critic import guide
        return [(text[a:b], cid) for a, b, cid in guide.links(text, seen)]

    def test_terms_become_links(self):
        self.assertEqual(self._found("Похоже на Ки-сё-тэн-кэцу, а не на обещания с расплатой."),
                         [("Ки-сё-тэн-кэцу", "STR-008"), ("обещания с расплатой", "TEN-008")])
        self.assertEqual(self._found("Пирамиду Фрейтага и трехактную структуру не трогай."),
                         [("Пирамиду Фрейтага", "STR-001"), ("трехактную структуру", "STR-002")])

    def test_one_link_per_article(self):
        seen = set()
        self.assertEqual(self._found("Подтекст есть. Подтекста много.", seen), [("Подтекст", "DIA-001")])
        self.assertEqual(self._found("И снова подтекст.", seen), [])

    def test_no_links_inside_quotes(self):
        self.assertEqual(self._found("Вот: «Старый наставник молчал. Темп падал» — и всё."), [])
        self.assertEqual(self._found("Держится на «и потом», а не на причинах."), [("«и потом»", "TEN-006")])

    def test_everyday_words_are_not_terms(self):
        self.assertEqual(self._found("Он ушёл, и потом стало тихо. Поэтому я ставлю плюс, темпераментно!"), [])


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


class TestPetNames(unittest.TestCase):
    class _Stub:
        def __init__(self, raw): self.raw, self.calls = raw, []
        def chat(self, model, messages, **kw):
            self.calls.append(messages)
            return self.raw

    def test_generate_cleans_and_limits(self):
        from critic import petnames
        p = self._Stub('```json\n{"names": ["маш", "Машенька", "машенька", "Мария", "«Маруся»", '
                       '"Машуля", "x1", 5]}\n```')
        self.assertEqual(petnames.generate(p, "m", "Мария", "f"), ["Маш", "Машенька", "Маруся"])
        self.assertIn("Мария", p.calls[0][1]["content"])
        self.assertIn("женский", p.calls[0][1]["content"])

    def test_generate_garbage_raises(self):
        from critic import petnames
        for raw in ("", None, "не знаю", "{битый}", '{"names": []}', '{"names": "Маш"}', '["Мария"]'):
            with self.assertRaises(ValueError):
                petnames.generate(self._Stub(raw), "m", "Мария")

    def test_parse_user_list(self):
        from critic import petnames
        self.assertEqual(petnames.parse_list(" Даш, «Дашуля»;; даш ,Дашенька."),
                         ["Даш", "Дашуля", "Дашенька"])
        self.assertEqual(petnames.parse_list(""), [])

    def test_user_line(self):
        from critic import persona
        u = {"name": "Даша", "gender": "f", "pet_names_on": True, "pet_names": ["Даш", "Дашуля"]}
        self.assertIn("Даш, Дашуля", persona.user_line(u))
        self.assertNotIn("Дашуля", persona.user_line(dict(u, pet_names_on=False)))
        self.assertNotIn("Дашуля", persona.user_line(dict(u, name="")))


class TestUserConfig(unittest.TestCase):
    def _save(self, txt, *a, **kw):
        import tempfile
        import tomllib
        from critic import config
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text(txt, encoding="utf-8")
            config.save_user({}, *a, path=p, **kw)
            out = p.read_text(encoding="utf-8")
        return out, tomllib.loads(out)

    def test_defaults(self):
        from critic import config
        for u in (config.load_user({}),
                  config.load_user(config.load_config(user_path=ROOT / "нет-такого.toml"))):
            self.assertEqual((u["name"], u["gender"], u["pet_names_on"]), ("Даша", "f", True))
            self.assertEqual(u["pet_names"], ["Даш", "Дашенька", "Дашуля"])
        self.assertEqual(config.load_user({"user": {"name": "", "gender": "n"}})["name"], "")

    def test_save_touches_only_user_section(self):
        src = ('[provider]\nname = "requesty"\n\n[user]\nname = "Даша"   # имя\n'
               'gender = "f"   # m | f | n\npet_names_on = true\npet_names = ["Даш"]\n'
               'pet_names_for = "Даша"\n\n[output]\nx = 1\n')
        out, d = self._save(src, "Маша", "f", pet_names=["Маш", "Машуля"], pet_names_for="Маша")
        self.assertEqual(d["user"]["name"], "Маша")
        self.assertEqual(d["user"]["pet_names"], ["Маш", "Машуля"])
        self.assertTrue(d["user"]["pet_names_on"])
        self.assertEqual(d["provider"]["name"], "requesty")       # раньше имя автора писалось сюда
        a, b = src.splitlines(), out.splitlines()
        self.assertEqual(len(a), len(b))
        changed = [y for x, y in zip(a, b) if x != y]
        self.assertEqual(len(changed), 3)
        self.assertIn("# m | f | n", out)                         # комментарии на месте

    def test_name_lives_outside_git(self):
        import tempfile
        from critic import config
        self.assertEqual(config.USER_FILE, ROOT / "user.toml")
        self.assertIn("user.toml", (ROOT / ".gitignore").read_text(encoding="utf-8").split())
        self.assertNotIn("[user]", (ROOT / "config.toml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "user.toml"
            config.save_user({}, "Маша", "f", pet_names=["Маш"], pet_names_for="Маша", path=p)
            cfg = config.load_config(user_path=p)
            u = config.load_user(cfg)
            self.assertEqual((u["name"], u["pet_names"]), ("Маша", ["Маш"]))
            self.assertEqual(cfg["provider"]["name"], "requesty")
            old = Path(d) / "config.toml"                 # имя из старого config.toml не теряется
            old.write_text('[user]\nname = "Оля"\ngender = "f"\n', encoding="utf-8")
            self.assertEqual(config.load_user(config.load_config(old, Path(d) / "x"))["name"], "Оля")
            self.assertEqual(config.load_user(config.load_config(old, p))["name"], "Маша")

    def test_save_adds_missing_keys_and_section(self):
        old = '[provider]\nname = "requesty"\n\n[user]\nname = ""\ngender = ""   # пол\n\n[output]\nx = 1\n'
        out, d = self._save(old, 'О"\\', "m", pet_names_on=False, pet_names=[], pet_names_for="")
        self.assertEqual(d["user"], {"name": 'О"\\', "gender": "m", "pet_names_on": False,
                                     "pet_names": [], "pet_names_for": ""})
        self.assertEqual((d["provider"]["name"], d["output"]["x"]), ("requesty", 1))
        out2, d2 = self._save(out, "Оля", "f", pet_names=["Оль, ]", "Олюшка"])
        self.assertEqual(d2["user"]["pet_names"], ["Оль, ]", "Олюшка"])
        out3, d3 = self._save(out2, "Оля", "f", pet_names=[])
        self.assertEqual(d3["user"]["pet_names"], [])
        _, d4 = self._save('[app]\nlanguage = "ru"\n', "Оля", "f")
        self.assertEqual(d4["user"]["name"], "Оля")


class TestProvider(unittest.TestCase):
    def test_no_key_raises(self):
        with self.assertRaises(ProviderError):
            Provider("https://router.requesty.ai/v1", "")


if __name__ == "__main__":
    unittest.main()
