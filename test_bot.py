import asyncio
import types
import unittest

import bot
import dashboard


class FakeBrain(bot.Brain):
    def __init__(self, gemini="", groq=""):
        self.gemini_key = "x" if gemini is not None else ""
        self.groq_key = "y" if groq is not None else ""
        self._g, self._q = gemini, groq
        self.usage = {}

    async def _gemini(self, mode, full, deep=False):
        if isinstance(self._g, Exception):
            raise self._g
        return self._g

    async def _groq(self, mode, full, deep=False):
        if isinstance(self._q, Exception):
            raise self._q
        return self._q


class TestBot(unittest.TestCase):
    def test_clean_reply_blocks_everyone_and_caps(self):
        out = bot.clean_reply("@everyone hi " + "x" * 3000)
        self.assertNotIn("@everyone", out)
        self.assertLessEqual(len(out), 1900)

    def test_parse_gemini_and_groq(self):
        g = {"candidates": [{"content": {"parts": [{"text": "wah "}, {"text": "ji"}]}}]}
        q = {"choices": [{"message": {"content": " sahi aa "}}]}
        self.assertEqual(bot.parse_gemini(g), "wah ji")
        self.assertEqual(bot.parse_groq(q), "sahi aa")
        self.assertEqual(bot.parse_gemini({}), "")
        self.assertEqual(bot.parse_groq({"choices": []}), "")

    def test_rate_limiter(self):
        rl = bot.RateLimiter(limit=2, window=60)
        self.assertTrue(rl.allow(1, now=0))
        self.assertTrue(rl.allow(1, now=1))
        self.assertFalse(rl.allow(1, now=2))
        self.assertTrue(rl.allow(2, now=2))
        self.assertTrue(rl.allow(1, now=61))

    def test_prompt_language_and_safety(self):
        p = bot.system_prompt("savage")
        self.assertIn("English only", p)
        self.assertIn("casual chat English", p)
        self.assertIn("Never book language", p)
        self.assertIn("at most ONE slang", p)
        self.assertIn("Millennial slang only", p)
        self.assertIn("No Gen Z slang", p)
        self.assertIn("No abuse", p)
        self.assertIn("stay humble", p)
        self.assertIn("Savage roast mode", p)
        self.assertIn("Moderate sarcasm", bot.system_prompt("full"))
        self.assertIn("Ajverse1 IS AJ", p)
        self.assertIn("second person", p)
        self.assertIn("React + Gif Master", p)
        self.assertIn("Sound human", p)
        self.assertIn("SMC and ICT", p)
        self.assertIn("live chart image", p)
        self.assertIn("never promise profit", p)

    def test_reply_only_when_mentioned(self):
        self.assertTrue(bot.should_reply(is_dm=False, mentioned=True))
        self.assertFalse(bot.should_reply(is_dm=False, mentioned=False))
        self.assertTrue(bot.should_reply(is_dm=True, mentioned=False))

    def test_pick_reaction(self):
        self.assertIn(bot.pick_reaction("lol that was funny"), ("😂", "🤣", "💀", "😭", "🫠"))
        self.assertIn(bot.pick_reaction("btc going up?"), ("📈", "👀", "🎯", "🧠", "💹"))
        self.assertIn(bot.pick_reaction("got liquidated bro"), ("💀", "🪦", "😬", "🫡"))
        self.assertIn(bot.pick_reaction("what is a stop loss?"), ("🤔", "🧐", "👀", "💭"))
        # recently used reactions never repeat straight away
        for _ in range(30):
            self.assertNotIn(
                bot.pick_reaction("lol funny", avoid=("😂", "🤣", "💀")),
                ("😂", "🤣", "💀"))

    def test_gemini_primary(self):
        brain = FakeBrain(gemini="gemini jawab", groq="groq jawab")
        out = asyncio.run(brain.ask("full", [], "AJ", "BTC upar jau?"))
        self.assertEqual(out, "gemini jawab")
        self.assertEqual(list(brain.usage.values())[0].get("gemini"), 1)

    def test_groq_backup_on_gemini_failure(self):
        brain = FakeBrain(gemini=RuntimeError("quota"), groq="groq jawab")
        out = asyncio.run(brain.ask("full", [], "AJ", "BTC upar jau?"))
        self.assertEqual(out, "groq jawab")

    def test_canned_fallback_when_both_down(self):
        brain = FakeBrain(gemini="", groq=RuntimeError("down"))
        out = asyncio.run(brain.ask("full", [], "AJ", "hello"))
        self.assertIn(out, bot.FALLBACKS)


class MarketClockTests(unittest.TestCase):
    def test_forex_clock_dst_and_holiday(self):
        import datetime as dt
        winter = dt.datetime(2026, 12, 28, 12, 0, tzinfo=bot.NY_TZ)  # Monday
        summer = dt.datetime(2027, 7, 5, 12, 0, tzinfo=bot.NY_TZ)    # Monday
        self.assertEqual(winter.utcoffset(), dt.timedelta(hours=-5))  # EST
        self.assertEqual(summer.utcoffset(), dt.timedelta(hours=-4))  # EDT
        self.assertTrue(bot.forex_open_at(winter))
        self.assertTrue(bot.forex_open_at(summer))
        christmas = dt.datetime(2026, 12, 25, 12, 0, tzinfo=bot.NY_TZ)  # Friday
        self.assertFalse(bot.forex_open_at(christmas))
        fri_close = dt.datetime(2027, 7, 2, 17, 0, tzinfo=bot.NY_TZ)  # Friday 5pm EDT
        self.assertFalse(bot.forex_open_at(fri_close))
        sun_open = dt.datetime(2027, 7, 4, 17, 0, tzinfo=bot.NY_TZ)   # Sunday 5pm EDT
        self.assertTrue(bot.forex_open_at(sun_open))


class ChartTests(unittest.TestCase):
    def test_resolve(self):
        self.assertEqual(bot.resolve_symbol("gold")[1], "yahoo")
        self.assertEqual(bot.resolve_symbol("BTC")[2], "BTC-USDT")
        self.assertEqual(bot.resolve_symbol("EURUSD")[2], "EURUSD=X")
        self.assertIsNone(bot.resolve_symbol("blahblah"))
    def test_parse(self):
        self.assertEqual(bot.parse_chart_request("chart bhej gold 1h"), ("gold", "1h", "none", False, False, True))
        self.assertEqual(bot.parse_chart_request("send BTC chart 15m"), ("BTC", "15m", "none", False, False, True))
        self.assertIsNone(bot.parse_chart_request("what is a chart pattern"))
        self.assertEqual(bot.parse_chart_request("chart gold 1h nv w"),
                         ("gold", "1h", "none", True, False, True))
        self.assertEqual(bot.parse_chart_request("chart gold 1h v r")[2],
                         "volume+rsi")
    def test_trading_question_answers_first_not_chart_only(self):
        # the exact miss: question named gold, bot sent only a chart
        for q in ("so basically we can sell gold from 3588",
                  "gold buy or sell right now?",
                  "gold buy or sell, I am on 1h, SMC style",
                  "EURUSD setup?", "should i long btc here",
                  "what is gold price", "gold vs silver which is better"):
            self.assertTrue(bot.is_trading_question(q), q)
            self.assertIsNone(bot.parse_chart_request(q), q)
            self.assertIsNotNone(bot.question_chart_request(q), q)
        self.assertEqual(
            bot.question_chart_request("so basically we can sell gold from 3588")[0],
            "gold")
        # pure chart asks still chart straight away, no answer needed
        for c in ("chart gold 1h", "gold", "eu 15m", "guldd 4h",
                  "can you send gold chart", "send BTC chart 15m"):
            self.assertFalse(bot.is_trading_question(c), c)
            self.assertIsNotNone(bot.parse_chart_request(c), c)
            self.assertIsNone(bot.question_chart_request(c), c)
        # a sentence naming a pair is talk for the brain, not a chart
        self.assertIsNone(bot.parse_chart_request("remember i only trade gold"))
        self.assertIsNone(bot.question_chart_request("explain liquidity sweep"))

    def test_catchphrase_never_repeats_or_comes_too_often(self):
        b = bot.BOT_NAME
        h = [(b, "nice try, skill issue.")]
        # same line again, and any catchphrase right after one: stripped
        self.assertEqual(bot.vary_catchphrase("late entry, skill issue.", h),
                         "late entry")
        self.assertEqual(bot.vary_catchphrase("late entry, gg.", h),
                         "late entry")
        self.assertEqual(bot.vary_catchphrase("thats a skill issue bro", h),
                         "thats a rough one bro")
        # lone catchphrase swaps to a different one, never the same
        self.assertNotEqual(bot.vary_catchphrase("skill issue", h),
                            "skill issue")
        # clean recent replies: a catchphrase may land
        self.assertEqual(
            bot.vary_catchphrase("late entry, gg.", [(b, "clean answer")]),
            "late entry, gg.")
        # skill issue capped over the last five, others not
        h2 = [(b, "skill issue."), (b, "a"), (b, "b"), (b, "c")]
        self.assertEqual(bot.vary_catchphrase("late again, skill issue.", h2),
                         "late again")
        self.assertEqual(bot.vary_catchphrase("late again, gg.", h2),
                         "late again, gg.")
        # no catchphrase, no change; prompt says rare and rotating
        self.assertEqual(bot.vary_catchphrase("wait for confirm.", h),
                         "wait for confirm.")
        prompt = bot.system_prompt("full")
        self.assertIn("1 in 10", prompt)
        self.assertIn("Never the same one twice in a row", prompt)
        self.assertIn("Skill issue is worn out", prompt)

    def test_level_direction_catches_contradictory_sweep(self):
        f = bot.fix_level_direction
        # the exact screenshot bug: sell 3588, "sweep above 3579 first"
        out = f("selling gold up there near 3588 lines up nicely with that "
                "bearish order block zone, ngl. just watch for a liquidity "
                "sweep above 3579 first before entering so u dont get "
                "wicked out.")
        self.assertNotIn("sweep above 3579", out)
        self.assertIn("3579 is below that 3588 zone", out)
        self.assertIn("sweep above 3588", out)
        # buy mirror
        out = f("buying gold near 3579 is fine. wait for a sweep below "
                "3588 first before entering.")
        self.assertNotIn("sweep below 3588", out)
        self.assertIn("3588 is above that 3579 zone", out)
        # correct triggers pass through untouched
        good = ("selling near 3588 works. wait for a sweep above 3592 "
                "first, then rejection.")
        self.assertEqual(f(good), good)
        good = "buying near 3579 works, sweep below 3570 first pls."
        self.assertEqual(f(good), good)
        # false comparisons flip, true ones stay
        self.assertIn("3579 is below 3588", f("3579 above 3588 innit"))
        self.assertEqual(f("3579 is below 3588"), "3579 is below 3588")
        # reversed zone swaps, movement does not
        self.assertIn("3,576 to 3,585",
                      f("bearish zone around 3,585 to 3,576 overhead"))
        self.assertEqual(f("gold dropped 3588 to 3579 fast"),
                         "gold dropped 3588 to 3579 fast")
        # SL/TP swapped on a sell get swapped back
        out = f("sell at 3588, sl 3560, tp 3610")
        self.assertIn("sl 3610", out)
        self.assertIn("tp 3560", out)
        out = f("buy at 3579, sl 3560, tp 3610")
        self.assertEqual(out, "buy at 3579, sl 3560, tp 3610")
        # no skill issue on a trading answer, banter untouched
        self.assertNotIn("skill issue",
                         f("sell near 3588 looks fine. skill issue"))
        self.assertEqual(f("missed the bus lol, skill issue"),
                         "missed the bus lol, skill issue")
        # prompt carries the accuracy rules
        prompt = bot.system_prompt("full")
        self.assertIn("LEVEL ACCURACY", prompt)
        self.assertIn("above means the bigger number", prompt)
        self.assertIn("never guess a level", prompt)

    def test_bump_keeps_brain_usage_dict_shared(self):
        b = bot.PepeLordBot.__new__(bot.PepeLordBot)
        b.usage, b.stats = {}, {}
        brain = bot.Brain(None, b.usage)
        b.bump("charts")
        brain.usage.setdefault("2026-12-27", {})["gemini"] = 1
        self.assertIs(brain.usage, b.usage)
        self.assertEqual(b.usage["2026-12-27"]["gemini"], 1)

    def test_merge_usage_keeps_higher_and_same_dict(self):
        dst = {"2026-12-27": {"gemini": 3, "replies": 50}}
        out = dashboard.merge_usage(dst, {
            "2026-12-27": {"gemini": 1, "charts": 67},
            "2026-12-26": {"replies": 8},
            "bad": "nope", "2026-12-25": {"gemini": "x"}})
        self.assertIs(out, dst)
        self.assertEqual(dst["2026-12-27"], {"gemini": 3, "replies": 50, "charts": 67})
        self.assertEqual(dst["2026-12-26"]["replies"], 8)

    def test_brain_health_ping_counts_quota(self):
        async def go():
            brain = bot.Brain(None, {})
            brain.gemini_key = brain.groq_key = brain.openrouter_key = "k"
            async def ok(mode, full):
                return "ok"
            brain._gemini = brain._groq = brain._openrouter = ok
            await brain.health()
            return list(brain.usage.values())[0]
        counts = asyncio.run(go())
        self.assertEqual(counts, {"gemini": 1, "groq": 1, "openrouter": 1})

    def test_alias_shows_broker_pair_name(self):
        for typed, shown in [("xau", "XAUUSD"), ("gold", "XAUUSD"),
                             ("silver", "XAGUSD"), ("oil", "USOIL"),
                             ("nasdaq", "NAS100"), ("dow", "US30"),
                             ("sp500", "SPX500"), ("eurusd", "EURUSD")]:
            self.assertEqual(bot.resolve_symbol(typed)[0], shown, typed)

    def test_typo_pair_caught_with_note(self):
        for typed, shown in [("eurusdd", "EURUSD"), ("gbpjyp", "GBPJPY"),
                             ("goldd", "XAUUSD"), ("xauusdd", "XAUUSD"),
                             ("btcusdd", "BTCUSDT"), ("nas10", "NAS100"),
                             ("golddd", "XAUUSD"), ("eurusddd", "EURUSD")]:
            self.assertEqual(bot.resolve_symbol(typed)[0], shown, typed)
            self.assertIn(shown, bot.typo_note(typed), typed)
        # typed right, alias or not: no correction, no comment
        for typed in ("eurusd", "gold", "xau", "btc"):
            self.assertEqual(bot.typo_note(typed), "", typed)
        # plain English one letter from a symbol is not a chart request
        self.assertIsNone(bot.resolve_symbol("good"))
        self.assertIsNone(bot.parse_chart_request("good chart"))
        self.assertIsNone(bot.parse_chart_request("btcc"))
        self.assertEqual(bot.parse_chart_request("btcc 1h")[0], "btcc")
        # asked for a chart means chart, typo or not, market open or not
        self.assertEqual(bot.parse_chart_request("golddd 1h")[0], "golddd")
        self.assertIn("\n- point", bot.clean_reply("Answer.\n- point one"))
        self.assertIn("ANSWER QUALITY", bot.system_prompt("full"))
        bot.LEARN.clear(); bot.LEARN.update({"users": {}, "server": {"topics": {}, "slang": {}}, "seen": 0, "lessons": [], "facts": {}})
        bot.learn_from_reply(1, "Crowley", "wrong bro, i already gave 4h", "what timeframe?")
        bot.learn_from_reply(1, "Crowley", "remember i only trade gold", "ok")
        self.assertEqual(len(bot.LEARN["lessons"]), 1)
        self.assertIn("never repeat", bot.learned_context(1, "Crowley"))
        self.assertIn("only trade gold", bot.learned_context(1, "Crowley"))
        for abbr, shown in [("eu", "EURUSD"), ("gu", "GBPUSD"),
                            ("uj", "USDJPY"), ("gj", "GBPJPY"),
                            ("au", "AUDUSD"), ("nu", "NZDUSD"),
                            ("uc", "USDCAD"), ("uf", "USDCHF"),
                            ("eg", "EURGBP"), ("ej", "EURJPY"),
                            ("aj 1h", "AUDJPY"), ("eur", "EURUSD")]:
            tok = bot.parse_chart_request(abbr)[0]
            self.assertEqual(bot.resolve_symbol(tok)[0], shown, abbr)
            self.assertEqual(bot.typo_note(tok), "", abbr)
        # wrong vowel plus extra letter, timeframe given: chart, no questions
        for typed, shown in [("guldd 4h", "XAUUSD"), ("guld 4h", "XAUUSD"),
                             ("erusd 15m", "EURUSD"), ("silvr 4h", "XAGUSD"),
                             ("btcust 1h", "BTCUSDT")]:
            tok = bot.parse_chart_request(typed)[0]
            self.assertEqual(bot.resolve_symbol(tok, loose=True)[0], shown, typed)
            self.assertIn(shown, bot.typo_note(tok), typed)
        self.assertIsNone(bot.resolve_symbol("golden"))

    def test_crypto_never_market_closed(self):
        # crypto is 24/7: every USDT pair counts, not just big coins
        for sym in ("PEPEUSDT", "BNBUSDT", "pepe", "bnb", "BTCUSD"):
            self.assertTrue(bot.is_crypto_symbol(sym), sym)
        for sym in ("EURUSD", "GOLD", "NAS100"):
            self.assertFalse(bot.is_crypto_symbol(sym), sym)
        self.assertEqual(bot.fmt_price(3.81e-06), "0.00000381")
        self.assertEqual(bot.fmt_price(469.9), "469.9")
    def test_price_alert_parse_and_fire(self):
        self.assertEqual(bot.parse_alert("alert gold 3650"), ("XAUUSD", 3650.0, ""))
        self.assertEqual(bot.parse_alert("eurusd alert below 1.08"), ("EURUSD", 1.08, "below"))
        self.assertIsNone(bot.parse_alert("gold 1h chart"))
        self.assertTrue(bot.alert_fired({"dir": "above", "price": 3650}, 3651))
        self.assertFalse(bot.alert_fired({"dir": "above", "price": 3650}, 3649))
        self.assertTrue(bot.alert_fired({"dir": "below", "price": 1.08}, 1.07))

    def test_best_indicators_only(self):
        candles = [(i, 100 + i, 102 + i, 99 + i, 101 + i, 10) for i in range(90)]
        self.assertEqual(len(bot._vwap(candles)), 90)
        self.assertEqual(len(bot._supertrend(candles)), 90)
        self.assertTrue(all(0 <= v <= 100 for v in bot._stoch(candles)))
        self.assertEqual(bot.parse_chart_request("chart gold 1h vwap")[2], "vwap")
        self.assertEqual(bot.parse_chart_request("chart gold 1h supertrend")[2], "supertrend")
        png = bot.render_chart_png("TEST", "1h", candles, "vwap+supertrend+stoch")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_scheduled_session_pairs(self):
        self.assertEqual(bot.SESSION_POSTS[3][1], ["GBPUSD", "EURUSD", "XAUUSD"])
        self.assertEqual(bot.SESSION_POSTS[8][1], ["XAUUSD", "NAS100", "EURUSD"])
        self.assertIn("USDJPY", bot.SESSION_POSTS[19][1])

    def test_compare_render(self):
        a = [(i, 100, 101, 99, 100 + i * 0.1, 1) for i in range(60)]
        b = [(i, 100, 101, 99, 100 - i * 0.1, 1) for i in range(60)]
        png = bot.render_compare_png("DXY", a, "EURUSD", b, "1h")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_render(self):
        candles = [(i, 100 + i, 102 + i, 99 + i, 101 + i, 10) for i in range(90)]
        png = bot.render_chart_png("TEST", "1h", candles)
        self.assertTrue(png.startswith(b"\x89PNG"))


class TestChartImageNoUpload(unittest.TestCase):
    def _bot(self):
        b = object.__new__(bot.PepeLordBot)
        b.session = None
        return b

    def _att(self, data=b"png"):
        async def read():
            return data
        return types.SimpleNamespace(content_type="image/png", size=len(data),
                                     read=read)

    def _msg(self, attachments=(), embeds=(), ref=None):
        reference = (types.SimpleNamespace(resolved=ref, message_id=1)
                     if ref is not None else None)
        return types.SimpleNamespace(attachments=list(attachments),
                                     embeds=list(embeds),
                                     reference=reference, jump_url="jump")

    def test_slash_image_optional_and_context_menus(self):
        self.assertEqual([(p.name, p.required)
                          for p in bot.chartroast_cmd.parameters],
                         [("image", False), ("note", False)])
        self.assertEqual([(p.name, p.required)
                          for p in bot.screenshotchart_cmd.parameters],
                         [("image", False)])
        names = [c.name for c in bot.bot.tree.get_commands()]
        self.assertIn("Roast this chart", names)
        self.assertIn("Live chart from this", names)

    def test_replied_attachment_and_embed_image(self):
        b = self._bot()
        chart = self._msg(attachments=[self._att(b"chart")])
        reply = self._msg(ref=chart)
        self.assertEqual(asyncio.run(b._image_from(reply)),
                         (b"chart", "image/png"))

        async def fake_download(url):
            return (b"embed", "image/png") if url == "u" else None
        b._download_image = fake_download
        embed = types.SimpleNamespace(
            image=types.SimpleNamespace(proxy_url="u", url=None),
            thumbnail=None)
        reply2 = self._msg(ref=self._msg(embeds=[embed]))
        self.assertEqual(asyncio.run(b._image_from(reply2)),
                         (b"embed", "image/png"))

    def test_slash_no_image_uses_latest_channel_chart(self):
        b = self._bot()
        chart = self._msg(attachments=[self._att(b"latest")])

        class Channel:
            async def history(self, limit=25):
                yield types.SimpleNamespace(attachments=[], embeds=[])
                yield chart
        interaction = types.SimpleNamespace(channel=Channel(), message=None)
        got, src = asyncio.run(b._interaction_image(interaction))
        self.assertEqual(got, (b"latest", "image/png"))
        self.assertIs(src, chart)

        class Empty:
            async def history(self, limit=25):
                if False:
                    yield None
        interaction.channel = Empty()
        got, src = asyncio.run(b._interaction_image(interaction))
        self.assertIsNone(got)
        self.assertIsNone(src)


if __name__ == "__main__":
    unittest.main()
