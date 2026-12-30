import asyncio
import types
import unittest

import bot
import dashboard
import heatmap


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

    def test_scheduled_session_start_embed_only(self):
        # Session start is one compact embed per session, no charts.
        self.assertEqual(bot.SESSION_POSTS[3], "London session started.")
        self.assertEqual(bot.SESSION_POSTS[8], "New York session started.")
        self.assertEqual(bot.SESSION_POSTS[19], "Asia session started.")
        colors = set()
        for hour, name in ((19, "Asia"), (3, "London"), (8, "New York")):
            s = bot.session_embed(hour)
            self.assertEqual(s["title"], f"{name} session started")
            self.assertTrue(s["markets"] and s["focus"] and s["next"])
            self.assertIn("Pepe Lord", s["footer"])
            colors.add(s["color"])
        self.assertEqual(bot.EYEBROW, "S E S S I O N   O P E N")
        self.assertEqual(bot.session_embed(19)["next"], "London · 3:00 AM")
        self.assertEqual(bot.session_embed(3)["next"], "New York · 8:00 AM")
        self.assertEqual(bot.session_embed(8)["next"], "Asia · 7:00 PM")
        self.assertEqual(len(colors), 3)  # each session its own colour
        # Design 2 bold banner: card image, NY only, live countdown.
        import datetime as _dt
        from config import NY_TZ
        winter = _dt.datetime(2026, 12, 30, tzinfo=NY_TZ)
        for hour, name, color in ((19, "ASIA", 0x08A9C4),
                                  (3, "LONDON", 0x9C27B0),
                                  (8, "NEW YORK", 0x2EE66B)):
            s = bot.session_embed(hour, winter)
            self.assertEqual((s["name"], s["color"]), (name, color))
            png = bot.session_card_png(hour, winter.replace(hour=hour))
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertNotIn("IST", str(s))
        self.assertEqual(bot.session_embed(19, winter)["focus"],
                         "USDJPY \u00b7 AUDUSD \u00b7 XAUUSD")
        nxt = bot.next_session_at(8, winter.replace(hour=8))
        self.assertEqual((nxt.hour, (nxt - winter.replace(hour=8)).total_seconds()),
                         (19, 11 * 3600))
        content, file = bot.session_message(8, winter.replace(hour=8))
        # Image only + countdown line: no duplicate title or
        # next-session name, the card already shows both.
        self.assertEqual(
            content, f"Next session <t:{int(nxt.timestamp())}:R>")
        self.assertNotIn("session started", content)
        self.assertNotIn("Asia", content)
        self.assertNotIn("IST", content)
        self.assertEqual(file.filename, "session-card.png")
        src = open("bot.py").read()
        block = src[src.index('sched_posts'):src.index('async def impact_loop')]
        self.assertIn("session_message", block)
        self.assertNotIn("make_chart", block)

    def test_compare_render(self):
        a = [(i, 100, 101, 99, 100 + i * 0.1, 1) for i in range(60)]
        b = [(i, 100, 101, 99, 100 - i * 0.1, 1) for i in range(60)]
        png = bot.render_compare_png("DXY", a, "EURUSD", b, "1h")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_render(self):
        candles = [(i, 100 + i, 102 + i, 99 + i, 101 + i, 10) for i in range(90)]
        png = bot.render_chart_png("TEST", "1h", candles)
        self.assertTrue(png.startswith(b"\x89PNG"))
        # vertical grid must reach the right side, past the last candle
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(png)).convert("RGB")
        grid_px = sum(1 for x in range(img.width * 3 // 4, img.width - 187)
                      for y in range(160, img.height - 107)
                      if all(abs(a - b) <= 8 for a, b in
                             zip(img.getpixel((x, y)), (30, 38, 56))))
        self.assertGreater(grid_px, 500)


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


class HeatmapSourceTests(unittest.TestCase):
    CANDLES = [(1, 1.0, 1.0, 1.0, 100.0, 0), (2, 1.0, 1.0, 1.0, 101.0, 0)]

    def _run(self, sym, oanda=None, binance=None, yahoo=None):
        calls = []
        async def fake_oanda(s, tf, n=90):
            calls.append(("oanda", s)); return oanda or []
        async def fake_binance(s, tf, n=90):
            calls.append(("binance", s)); return binance or []
        async def fake_yahoo(src, code, tf, n=90):
            calls.append(("yahoo", code)); return yahoo or []
        old = heatmap.fetch_oanda, heatmap.fetch_binance, heatmap.fetch_candles
        heatmap.fetch_oanda, heatmap.fetch_binance, heatmap.fetch_candles = (
            fake_oanda, fake_binance, fake_yahoo)
        try:
            return asyncio.run(bot._heat_candles(sym)), calls
        finally:
            heatmap.fetch_oanda, heatmap.fetch_binance, heatmap.fetch_candles = old

    def test_forex_uses_oanda_not_yahoo(self):
        (candles, src), calls = self._run("EURUSD", oanda=self.CANDLES,
                                          yahoo=self.CANDLES)
        self.assertEqual(src, "OANDA")
        self.assertEqual(calls, [("oanda", "EURUSD")])

    def test_gold_uses_oanda(self):
        (_c, src), calls = self._run("XAUUSD", oanda=self.CANDLES)
        self.assertEqual((src, calls), ("OANDA", [("oanda", "XAUUSD")]))

    def test_crypto_uses_binance_usdt_pair(self):
        (_c, src), calls = self._run("BTCUSD", binance=self.CANDLES,
                                     yahoo=self.CANDLES)
        self.assertEqual((src, calls), ("Binance", [("binance", "BTCUSDT")]))

    def test_fallback_is_labelled_yahoo(self):
        (_c, src), calls = self._run("EURUSD", oanda=[], yahoo=self.CANDLES)
        self.assertEqual(src, "Yahoo fallback")
        self.assertEqual([c[0] for c in calls], ["oanda", "yahoo"])
        (_c, src), _calls = self._run("BTCUSD", binance=[], yahoo=self.CANDLES)
        self.assertEqual(src, "Yahoo fallback")

    def test_source_line_names_actual_feeds(self):
        rows = [("EURUSD", 1.0, 0.1, "OANDA")]
        self.assertIn("forex OANDA", bot._heat_source_line(rows, "forex"))
        rows = [("BTCUSDT", 1.0, 0.1, "Binance")]
        self.assertIn("crypto Binance", bot._heat_source_line(rows, "crypto"))
        rows = [("EURUSD", 1.0, 0.1, "Yahoo fallback")]
        self.assertIn("Yahoo fallback (OANDA unavailable)",
                      bot._heat_source_line(rows, "forex"))

    def test_binance_delisted_pairs_auto_removed(self):
        info = {"symbols": [
            {"symbol": "BTCUSDT", "status": "TRADING", "isSpotTradingAllowed": True},
            {"symbol": "DEADUSDT", "status": "BREAK", "isSpotTradingAllowed": True},
            {"symbol": "HALTUSDT", "status": "TRADING", "isSpotTradingAllowed": False},
            {"symbol": "ETHBTC", "status": "TRADING", "isSpotTradingAllowed": True},
            {"symbol": "AAATUSDT", "status": "TRADING", "isSpotTradingAllowed": True}]}
        tickers = [{"symbol": s, "lastPrice": "10", "priceChangePercent": "1.5"}
                   for s in ("BTCUSDT", "DEADUSDT", "ETHBTC")]
        rows = heatmap.parse_binance_rows(info, tickers)
        # BTC pinned top, dead gone; no-volume coins after, A-Z
        self.assertEqual([r[0] for r in rows],
                         ["BTCUSDT", "AAATUSDT", "ETHBTC"])
        self.assertEqual(rows[1][3], "no data")  # live but no ticker yet
        self.assertEqual(rows[0][1:], (10.0, 1.5, "Binance"))

    def test_binance_best_pairs_first_btc_eth_pinned(self):
        def sym(s, base, quote):
            return {"symbol": s, "baseAsset": base, "quoteAsset": quote,
                    "status": "TRADING", "isSpotTradingAllowed": True}
        info = {"symbols": [
            sym("XRPUSDT", "XRP", "USDT"), sym("SOLBTC", "SOL", "BTC"),
            sym("ETHUSDT", "ETH", "USDT"), sym("USDCUSDT", "USDC", "USDT"),
            sym("BTCUSDC", "BTC", "USDC"), sym("SOLUSDT", "SOL", "USDT"),
            sym("BTCUSDT", "BTC", "USDT"), sym("FOOTRY", "FOO", "TRY"),
            sym("DOGEUSDT", "DOGE", "USDT")]}
        # SOL out-volumes ETH today and BTCUSDC/USDCUSDT are huge, BTC
        # and ETH still stay 1-2; FOOTRY nominal volume is billions of
        # lira, only $25m once converted, so it ranks near the bottom
        vols = {"BTCUSDT": 100_000_000, "ETHUSDT": 90_000_000,
                "SOLUSDT": 500_000_000, "XRPUSDT": 300_000_000,
                "DOGEUSDT": 50_000_000, "BTCUSDC": 999_000_000,
                "SOLBTC": 2, "USDCUSDT": 9_999_000_000,
                "FOOTRY": 10**9, "USDTTRY": 0}  # FOO = 1e9/40 = $25m
        tickers = [{"symbol": s, "lastPrice": "40" if s == "USDTTRY" else "10",
                    "priceChangePercent": "1", "quoteVolume": str(v)}
                   for s, v in vols.items()]
        rows = heatmap.parse_binance_rows(info, tickers)
        self.assertEqual([r[0] for r in rows], [
            "BTCUSDT", "ETHUSDT",          # pinned, always 1-2
            "SOLUSDT", "XRPUSDT", "DOGEUSDT", "FOOTRY",  # best per coin
            "SOLBTC", "BTCUSDC",           # quote variants after
            "USDCUSDT"])                   # stablecoin pair last

    def test_oanda_pairs_majors_first_then_rest_a_to_z(self):
        data = {"instruments": [
            {"name": "USD_JPY", "type": "CURRENCY"},
            {"name": "EUR_CZK", "type": "CURRENCY"},
            {"name": "AUD_CAD", "type": "CURRENCY"},
            {"name": "GBP_USD", "type": "CURRENCY"},
            {"name": "EUR_USD", "type": "CURRENCY"},
            {"name": "XAU_USD", "type": "METAL"},
            {"name": "NAS100_USD", "type": "CFD"},
            {"name": "WTICO_USD", "type": "CFD"}]}
        self.assertEqual(heatmap.parse_oanda_pairs(data), [
            "XAUUSD", "EURUSD", "GBPUSD", "USDJPY",  # gold + majors
            "AUDCAD",                                # major cross
            "EURCZK"])                               # exotic last
        # exotic pairs still map to an OANDA instrument name
        self.assertEqual(bot._oanda_symbol("EURCZK"), "EUR_CZK")
        # static fallback list is ordered the same way
        pairs, live = asyncio.run(heatmap.fetch_oanda_pairs())
        if not live:
            self.assertEqual(pairs[:3], ["XAUUSD", "EURUSD", "GBPUSD"])

    def test_pagination_clamps_and_slices(self):
        items = list(range(100))
        page_items, page, pages = heatmap.paginate(items, 3)
        self.assertEqual((len(page_items), page, pages), (4, 3, 3))
        self.assertEqual(heatmap.paginate(items, 99)[1], 3)
        self.assertEqual(heatmap.paginate(items, 0)[1], 1)
        self.assertEqual(heatmap.paginate([], 5), ([], 1, 1))

    def test_parse_heatmap_request(self):
        self.assertEqual(heatmap.parse_heatmap_request("heatmap"), ("forex", 1))
        self.assertEqual(heatmap.parse_heatmap_request("heatmap crypto 3"),
                         ("crypto", 3))
        self.assertEqual(heatmap.parse_heatmap_request("heat map forex 2"),
                         ("forex", 2))
        self.assertEqual(heatmap.parse_heatmap_request("heatmap 2"), ("forex", 2))
        self.assertIsNone(heatmap.parse_heatmap_request("heatmap pls bro"))
        self.assertIsNone(heatmap.parse_heatmap_request("chart gold"))

    def test_make_heatmap_crypto_pages_all_live_pairs(self):
        rows = [(f"C{i:04d}USDT", 1.0, 0.5, "Binance") for i in range(100)]
        async def fake_rows():
            return rows
        old = heatmap.fetch_binance_rows
        heatmap.fetch_binance_rows = fake_rows
        try:
            png, page, pages, total = asyncio.run(
                heatmap.make_heatmap("crypto", 2))
        finally:
            heatmap.fetch_binance_rows = old
        self.assertEqual((page, pages, total), (2, 3, 100))
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_make_heatmap_forex_fetches_only_shown_page(self):
        pairs = [f"P{i:03d}USD" for i in range(100)]
        fetched = []
        async def fake_pairs():
            return pairs, True
        async def fake_candles(sym, market=None):
            fetched.append(sym)
            return self.CANDLES, "OANDA"
        old = heatmap.fetch_oanda_pairs, heatmap._heat_candles
        heatmap.fetch_oanda_pairs, heatmap._heat_candles = fake_pairs, fake_candles
        try:
            png, page, pages, total = asyncio.run(
                heatmap.make_heatmap("forex", 2))
        finally:
            heatmap.fetch_oanda_pairs, heatmap._heat_candles = old
        self.assertEqual((page, pages, total), (2, 3, 100))
        self.assertEqual(fetched, pairs[48:96])  # page 2 only, not all 100
        self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()


class MajorNewsTests(unittest.TestCase):
    def test_major_trading_news_passes(self):
        for title in (
                "Fed cuts interest rates by 25 basis points",
                "US CPI inflation rose 3.1% in December",
                "Nonfarm payrolls jump as unemployment falls",
                "ECB cuts rates by 25 basis points",
                "Bitcoin crashes 12% as liquidations top $1 billion",
                "SEC approves spot Ethereum ETF",
                "Binance halts withdrawals after hack",
                "Gold hits record high as dollar falls",
                "Trump announces new tariffs on China",
                "OPEC cuts oil output again"):
            self.assertTrue(bot.news_score(title) >= 3, title)

    def test_filler_and_irrelevant_blocked(self):
        for title in (
                "XRP price prediction: could reach $5 in 2026",
                "Analyst says Bitcoin could soar soon",
                "Top 5 altcoins to watch this week",
                "EUR/USD technical analysis: pair tests resistance",
                "Dogecoin meme coin launches NFT airdrop",
                "Bitcoin rises 2% in quiet trading",
                "Why is Ethereum up today?",
                "Local bakery partners with crypto payments firm",
                "Fed official gives speech on community banking",
                "Celebrity buys a Bitcoin-themed watch",
                "BitMart liquidators clash over crypto transfers",
                "Bitget Wallet denies breach after fake tools found",
                "Gold stalls as traders eye FOMC Minutes for rate cues",
                "Euro edges higher despite ECB pause, Fed hike bets",
                "Small exchange halts after suspected $6.7M hack"):
            self.assertEqual(bot.news_score(title), 0, title)

    def test_same_story_posts_once(self):
        self.assertTrue(bot.same_story(
            "Fed cuts interest rates by 25 basis points",
            "Federal Reserve cuts interest rates"))
        self.assertFalse(bot.same_story(
            "Fed cuts interest rates by 25 basis points",
            "Gold hits record high as dollar falls"))

    def test_news_channel_id(self):
        self.assertEqual(bot.NEWS_CHANNEL_ID, 784503851209719809)
