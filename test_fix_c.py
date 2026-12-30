"""Regression tests for bugs 63-88 (dashboard/news/alerts/whale/
session_timer/scheduled). One test per bug, named by number."""

import asyncio
import datetime as dt
import json
import math
import os
import pathlib
import tempfile
import unittest
from zoneinfo import ZoneInfo

import alerts
import dashboard
import news
import scheduled
import session_timer
import whale
from config import NY_TZ

NY = ZoneInfo("America/New_York")


class FakeBot:
    def __init__(self, **settings):
        self.settings = {**dashboard.DEFAULTS, "_rev": 0, **settings}
        self.usage, self.stats, self.modes = {}, {}, {"x": 1}
        self.memory, self.guilds, self.brain = {}, [], None
        self.user, self.latency = None, 0

    def is_closed(self):
        return False

    def apply_presence(self):
        pass


class SyncTests(unittest.TestCase):
    def setUp(self):
        self._save = dashboard.save_settings
        dashboard.save_settings = lambda settings: True

    def tearDown(self):
        dashboard.save_settings = self._save

    def test_63_equal_rev_old_host_does_not_overwrite(self):
        bot = FakeBot(mode="mild", _rev=5)
        ok, why = dashboard.apply_sync(
            bot, {"settings": {"mode": "savage", "_rev": 5}})
        self.assertEqual((ok, why), (False, "stale"))
        self.assertEqual(bot.settings["mode"], "mild")
        # same rev, same values: the switch handover still lands
        ok, _ = dashboard.apply_sync(
            bot, {"settings": {"mode": "mild", "_rev": 5}})
        self.assertTrue(ok)

    def test_64_save_fail_rolls_back_memory(self):
        dashboard.save_settings = lambda settings: False
        bot = FakeBot(mode="mild", _rev=5)
        ok, why = dashboard.apply_sync(
            bot, {"settings": {"mode": "savage", "_rev": 6}})
        self.assertEqual((ok, why), (False, "save failed"))
        self.assertEqual(bot.settings["mode"], "mild")
        self.assertEqual(bot.settings["_rev"], 5)

    def test_65_sync_payload_validation(self):
        bot = FakeBot(_rev=1)
        for bad in ({"mode": "<script>alert(1)</script>", "_rev": 2},
                    {"paused": "yes", "_rev": 2},
                    {"kz_asian": 'x"><svg|20:00|00:00|#26c6da|35|1',
                     "_rev": 2},
                    {"rate_limit": [6], "_rev": 2}):
            ok, why = dashboard.apply_sync(bot, {"settings": bad})
            self.assertEqual((ok, why), (False, "bad payload"), bad)
        ok, why = dashboard.apply_sync(
            bot, {"settings": {"mode": "mild", "_rev": 2},
                  "lessons": "not-a-list"})
        self.assertEqual((ok, why), (False, "bad payload"))
        self.assertEqual(bot.settings["_rev"], 1)

    def test_77_kz_ict_fib_checked(self):
        for key, bad in (("kz_london", "London|25:00|05:00|#ab47bc|35|1"),
                         ("ict_buob", "red|5|red|45|16|red|100|1"),
                         ("ict_max", "lots"), ("fib_levels", "0,nan,1"),
                         ("fib_levels", "0,9"), ("kz_names", 7)):
            if key == "kz_names":  # clamped to 0/1, not stored as 7
                self.assertEqual(dashboard._clean_setting(key, bad), 1)
                continue
            with self.assertRaises(ValueError, msg=key):
                dashboard._clean_setting(key, bad)


class SwitchTests(unittest.IsolatedAsyncioTestCase):
    async def test_66_switch_fail_never_both_hosts(self):
        stopped = []
        real_push, real_power = dashboard._push_sync, dashboard._power

        async def power(host, signal):
            stopped.append(host)
            return host != "SillyDev"  # stopping here keeps failing

        async def true(*a, **k):
            return True

        async def false(*a, **k):
            return False

        try:
            dashboard._power = power
            dashboard._push_sync = true
            self.assertFalse(await dashboard._finish_switch(
                FakeBot(), "SillyDev", "Altare"))
            self.assertIn("Altare", stopped)  # other stopped, stay here
            stopped.clear()
            dashboard._push_sync = false
            self.assertFalse(await dashboard._finish_switch(
                FakeBot(), "SillyDev", "Altare"))
            self.assertEqual(stopped, ["Altare"])
        finally:
            dashboard._push_sync, dashboard._power = real_push, real_power

    async def test_67_switch_edit_not_lost(self):
        bot = FakeBot(mode="mild", _rev=3)
        payloads = []

        async def post(url, payload, headers):
            payloads.append(payload["settings"]["mode"])
            if len(payloads) == 1:  # edit lands mid-switch
                bot.settings["mode"] = "savage"
                bot.settings["_rev"] = 4
            return 200, {"ok": True,
                         "settings_rev": payload["settings"]["_rev"],
                         "settings_hash": dashboard._settings_hash(
                             payload["settings"])}

        self.assertTrue(await dashboard._push_sync(
            bot, "https://example.invalid/", attempts=3, delay=0,
            post=post))
        self.assertEqual(payloads, ["mild", "savage"])


class SettingsFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.real = dashboard.SETTINGS_FILE
        dashboard.SETTINGS_FILE = os.path.join(self.tmp.name, "settings.json")

    def tearDown(self):
        dashboard.SETTINGS_FILE = self.real
        self.tmp.cleanup()

    def test_70_nav_pill_survives_restart(self):
        settings = dict(dashboard.DEFAULTS, _rev=2, nav_pill="panel")
        self.assertTrue(dashboard.save_settings(settings))
        self.assertEqual(dashboard.load_settings()["nav_pill"], "panel")

    def test_76_corrupt_file_kept_not_overwritten(self):
        pathlib.Path(dashboard.SETTINGS_FILE).write_text("{not json")
        loaded = dashboard.load_settings()
        self.assertEqual(loaded["mode"], dashboard.DEFAULTS["mode"])
        backup = pathlib.Path(dashboard.SETTINGS_FILE + ".corrupt")
        self.assertEqual(backup.read_text(), "{not json")


class DashboardHttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer
        os.environ["DASHBOARD_PASSWORD"] = "pässwörd"
        os.environ.pop("HOST_NAME", None)
        self.bot = FakeBot(_rev=3)
        self.client = TestClient(TestServer(dashboard.make_app(self.bot)))
        await self.client.start_server()
        self.cookie = {"pepelord_admin": dashboard._token()}

    async def asyncTearDown(self):
        await self.client.close()
        os.environ.pop("DASHBOARD_PASSWORD", None)

    async def test_68_save_fail_not_saved_and_rolled_back(self):
        real = dashboard.save_settings
        dashboard.save_settings = lambda settings: False
        try:
            resp = await self.client.post(
                "/api/settings", json={"mode": "mild"},
                cookies=self.cookie)
            body = await resp.json()
        finally:
            dashboard.save_settings = real
        self.assertEqual(resp.status, 500)
        self.assertFalse(body["ok"])
        self.assertFalse(body["saved"])
        self.assertNotEqual(self.bot.settings["mode"], "mild")
        self.assertIn("r.saved===false", dashboard.PAGE)

    async def test_69_bad_value_no_half_update(self):
        resp = await self.client.post(
            "/api/settings",
            json={"mode": "mild", "rate_limit": "lots"},
            cookies=self.cookie)
        self.assertEqual(resp.status, 400)
        self.assertNotEqual(self.bot.settings["mode"], "mild")
        self.assertEqual(self.bot.settings["_rev"], 3)

    async def test_71_three_toggles_can_turn_off(self):
        resp = await self.client.post(
            "/api/settings",
            json={"session_timer": False, "prediction_game": False,
                  "deez_replies": False},
            cookies=self.cookie)
        self.assertEqual(resp.status, 200)
        for key in ("session_timer", "prediction_game", "deez_replies"):
            self.assertFalse(self.bot.settings[key], key)

    def test_72_cookie_token_expires_and_differs_from_sync(self):
        self.assertNotEqual(dashboard._token(), dashboard._sync_token())
        self.assertTrue(dashboard._valid_token(dashboard._token()))
        exp = int(__import__("time").time()) - 10
        import hashlib
        import hmac
        sig = hmac.new(b"p\xc3\xa4ssw\xc3\xb6rd",
                       f"pepelord-admin:{exp}".encode(),
                       hashlib.sha256).hexdigest()
        self.assertFalse(dashboard._valid_token(f"{exp}.{sig}"))

    async def test_73_correct_login_not_locked_out(self):
        for _ in range(7):
            resp = await self.client.post(
                "/api/login", json={"password": "wrong"})
            self.assertEqual(resp.status, 401)
        for _ in range(10):  # correct logins never count as tries
            resp = await self.client.post(
                "/api/login", json={"password": "pässwörd"})
            self.assertEqual(resp.status, 200)

    async def test_74_non_ascii_password_no_crash(self):
        resp = await self.client.post(
            "/api/login", json={"password": "pässwörd✓"})
        self.assertEqual(resp.status, 401)
        resp = await self.client.get(
            "/api/status", cookies={"pepelord_admin": "✓✓✓"})
        self.assertEqual((await resp.json()), {"login": True})

    async def test_75_status_crash_and_hot_topic_xss(self):
        self.bot.latency = math.inf
        self.bot.memory = None
        self.bot.learn_server_topics = lambda: {
            "<script>alert(1)</script>": 3, "gold": "many"}
        resp = await self.client.get("/api/status", cookies=self.cookie)
        body = await resp.json()
        self.assertEqual(resp.status, 200)
        self.assertEqual(body["latency"], 0)
        self.assertEqual(body["hot_topics"],
                         [["<script>alert(1)</script>", 3]])
        self.assertIn("esc(String(k).toUpperCase())", dashboard.PAGE)

    async def test_78_bad_action_and_announce_fail(self):
        resp = await self.client.post(
            "/api/action", json={"action": "explode"}, cookies=self.cookie)
        self.assertEqual(resp.status, 400)
        self.assertFalse((await resp.json())["ok"])

        class Channel:
            async def send(self, text):
                raise RuntimeError("discord down")

        self.bot.get_channel = lambda cid: Channel()
        resp = await self.client.post(
            "/api/action", json={"action": "announce", "text": "hi"},
            cookies=self.cookie)
        self.assertEqual(resp.status, 502)
        self.assertFalse((await resp.json())["ok"])
        self.assertIn("r.ok?'Done.':'Failed.", dashboard.PAGE)

    def test_79_login_and_polling_failure_paths(self):
        self.assertIn("catch(e){return{ok:false,error:", dashboard.PAGE)
        self.assertIn("Still switching after 2 minutes", dashboard.PAGE)
        self.assertIn("if(s&&s.login){clearInterval(iv);load();return}",
                      dashboard.PAGE)


class NewsTests(unittest.IsolatedAsyncioTestCase):
    async def test_80_both_feeds_down_no_crash(self):
        class Boom:
            def get(self, *a, **k):
                raise RuntimeError("down")

        news._CAL_CACHE.update(at=0, events=[])
        self.assertEqual(await news.fetch_calendar(Boom()), [])

    def test_81_opposite_news_not_deduped(self):
        self.assertFalse(news.same_story(
            "Bitcoin surges 10% as ETF inflows hit record",
            "Bitcoin crashes 10% as ETF outflows hit record"))
        self.assertFalse(news.same_story(
            "Fed cuts interest rates by 25 basis points",
            "Fed hikes interest rates by 25 basis points"))
        self.assertTrue(news.same_story(
            "Fed cuts interest rates by 25 basis points",
            "Federal Reserve cuts interest rates"))

    def test_82_comma_amount_hack_filter(self):
        self.assertGreaterEqual(news.news_score(
            "Bitcoin exchange hacked, $60,000,000 stolen"), 3)
        self.assertGreaterEqual(news.news_score(
            "Bitcoin exchange hacked, $60 million stolen"), 3)
        self.assertEqual(news.news_score(
            "Bitcoin exchange hacked, $6.7M stolen"), 0)

    def test_83_naive_date_is_utc(self):
        now = dt.datetime(2026, 12, 30, 12, 0, tzinfo=NY_TZ)
        out = news.format_calendar(
            [{"date": "2026-12-30T13:30:00", "impact": "High",
              "country": "USD", "title": "CPI"}], now=now)
        self.assertIn("08:30 USD CPI", out)  # 13:30 UTC = 08:30 EST

    def test_83b_news_image_all_feed_shapes(self):
        import xml.etree.ElementTree as ET
        fx = ET.fromstring('<item><title>Gold</title>'
            '<enclosure url="https://x.test/gold.png" type="image/png"/></item>')
        self.assertEqual(news.extract_news_image(fx), "https://x.test/gold.png")
        ct = ET.fromstring('<item xmlns:media="http://search.yahoo.com/mrss/">'
            '<media:content url="https://x.test/btc.webp" medium="image"/></item>')
        self.assertEqual(news.extract_news_image(ct), "https://x.test/btc.webp")
        desc = ET.fromstring('<item><description>&lt;p&gt;&lt;img src='
            '"https://x.test/eth.jpg"&gt;&lt;/p&gt;</description></item>')
        self.assertEqual(news.extract_news_image(desc), "https://x.test/eth.jpg")
        self.assertIsNone(news.extract_news_image(ET.fromstring('<item/>')))

    def test_83c_news_topic_label_english(self):
        self.assertEqual(news.news_topic(
            "Gold struggles ahead of Fed meeting", "Forex"), "Gold")
        self.assertEqual(news.news_topic(
            "Bitcoin ETF inflows hit record", "Crypto"), "Bitcoin")
        self.assertEqual(news.news_topic(
            "Fed cuts interest rates", "Markets"), "Fed / US Rates")
        self.assertEqual(news.news_topic("Quiet day", "Forex"), "Forex")
        self.assertEqual(news.clean_news_summary(
            "<p>Hello <b>world</b> &amp; markets</p>"), "Hello world & markets")

    def test_83d_news_impact_routing_forex_chat(self):
        self.assertEqual(news.news_impact(6), "High")
        self.assertEqual(news.news_impact(3), "Medium")
        self.assertEqual(news.news_impact(0), "Low")
        # High and Medium Forex/Markets go to #news and forex-chat.
        self.assertEqual(news.news_channels(6, "Forex"),
                         (news.NEWS_CHANNEL_ID,
                          news.FOREX_CHAT_CHANNEL_ID))
        self.assertEqual(news.news_channels(3, "Markets"),
                         (news.NEWS_CHANNEL_ID,
                          news.FOREX_CHAT_CHANNEL_ID))
        # Crypto stays in #news, low impact never reaches forex-chat.
        self.assertEqual(news.news_channels(6, "Crypto"),
                         (news.NEWS_CHANNEL_ID,))
        self.assertEqual(news.news_channels(0, "Forex"),
                         (news.NEWS_CHANNEL_ID,))

    def test_83e_impact_design1_countdown(self):
        self.assertEqual(news.IMPACT_WARN_MIN, 15)
        self.assertEqual(news.IMPACT_COLORS["High"], 0xE5484D)
        self.assertEqual(news.IMPACT_COLORS["Medium"], 0xFFB74D)
        for impact in ("High", "Medium"):
            png = news.impact_card_png(impact, "USD CPI", "in 15 min", "0.3%", "0.2%")
            self.assertTrue(png.startswith(b"\x89PNG"))
        src = open("bot.py").read()
        self.assertIn("IMPACT_WARN_MIN - 2 <= mins <= IMPACT_WARN_MIN + 2", src)
        self.assertIn("<t:{int(when.timestamp())}:R>", src)
        # Image only + countdown line: no embed repeating the card.
        self.assertNotIn("color=IMPACT_EMBED_COLOR", src)
        self.assertNotIn('emb.add_field(name="Forecast"', src)
        self.assertNotIn('emb.add_field(name="Actual"', src)
        self.assertIn("ch.send(file=card)", src)
        from PIL import Image
        import io
        for impact in ("High", "Medium"):
            for png in (
                    news.impact_card_png(impact, "USD CPI", "in 15 min",
                                         "0.3%", "0.2%"),
                    news.result_card_png(impact, "USD CPI result",
                                         "256K", "200K", "180K")):
                img = Image.open(io.BytesIO(png)).convert("RGB")
                self.assertEqual(img.getpixel((2, img.height // 2)),
                                 (43, 45, 49))

    def test_83f_result_card_design1_verdict(self):
        self.assertEqual(news.result_verdict("256K", "200K"), "BEAT")
        self.assertEqual(news.result_verdict("150K", "200K"), "MISS")
        self.assertEqual(news.result_verdict("0.3%", "0.3%"), "IN LINE")
        self.assertEqual(news.result_verdict("", "200K"), "RESULT")
        self.assertEqual(news.result_verdict("-0.1%", "0.2%"), "MISS")
        for impact in ("High", "Medium"):
            png = news.result_card_png(impact, "USD CPI result",
                                       "256K", "200K", "180K")
            self.assertTrue(png.startswith(b"\x89PNG"))
        # Currency strong/weak + market reaction, honest pending.
        self.assertEqual(news.currency_verdict(
            "USD", "Non-Farm Employment Change", "256K", "200K"),
            "USD stronger · Gold pressure")
        self.assertEqual(news.result_verdict(
            "4.2%", "4.0%", "Unemployment Rate"), "MISS")
        self.assertEqual(news.currency_verdict(
            "USD", "Unemployment Rate", "4.2%", "4.0%"),
            "USD weaker · Gold support")
        self.assertEqual(news.currency_verdict(
            "EUR", "CPI y/y", "2.0%", "2.4%"), "EUR weaker")
        self.assertIn("neutral", news.currency_verdict(
            "USD", "CPI m/m", "0.3%", "0.3%"))
        self.assertIn("pending", news.currency_verdict(
            "USD", "CPI", "", "0.3%"))
        self.assertEqual(news.market_reaction_text(
            {"Gold": 2600, "EURUSD": 1.05},
            {"Gold": 2611, "EURUSD": 1.049}),
            "Gold +0.42% · EURUSD -0.10%")
        self.assertEqual(news.market_reaction_text({}, {}),
                         "Market reaction pending")
        png = news.result_card_png(
            "High", "USD Non-Farm Employment Change result",
            "256K", "200K", "180K",
            "Gold -0.42% · EURUSD -0.10% · GBPUSD -0.08%",
            "USD stronger · Gold pressure")
        self.assertTrue(png.startswith(b"\x89PNG"))
        src = open("bot.py").read()
        # Actual refresh around event, result held until it lands.
        self.assertIn("force=True", src)
        self.assertIn("-45 <= mins <= -3", src)
        self.assertNotIn("IMPACT RESULT", src)  # on the card image

    async def test_83g_demo_news_admin_only_no_ping(self):
        import types
        from unittest import mock
        import bot as botmod

        self.assertTrue(botmod._is_demo_news_command("demo news"))
        self.assertTrue(botmod._is_demo_news_command("  Demo   News! "))
        self.assertFalse(botmod._is_demo_news_command("demo news please"))
        self.assertFalse(botmod._message_is_admin(types.SimpleNamespace(
            guild=None,
            author=types.SimpleNamespace(guild_permissions=
                types.SimpleNamespace(administrator=True)))))

        now = dt.datetime(2026, 12, 30, 12, 0,
                          tzinfo=dt.timezone.utc)
        payloads = botmod.demo_news_messages(now)
        self.assertEqual(len(payloads), 2)
        # Image only + countdown line, no embed duplicate text.
        self.assertIn(f"<t:{int((now + dt.timedelta(minutes=15)).timestamp())}:R>",
                      payloads[0][0])
        for content, file in payloads:
            self.assertIn("DEMO", content)
            self.assertNotIn("@everyone", content)
            self.assertNotIn("Forecast", content)
            self.assertTrue(file.filename.startswith("demo-"))
            self.assertTrue(file.fp.read(8).startswith(b"\x89PNG"))

        fields = {f.name: f.value for f in botmod.help_embed().fields}
        self.assertIn("demo news", fields["Demo news (admins only)"])
        self.assertIn("#forex-chat", fields["Demo news (admins only)"])
        self.assertNotIn("@everyone", fields["Demo news (admins only)"])

        sent = []

        class FakeChannel:
            async def send(self, content, **kwargs):
                sent.append((content, kwargs))

        await botmod.send_demo_news(FakeChannel(), now)
        self.assertEqual(len(sent), 2)
        for _content, kwargs in sent:
            self.assertNotIn("embed", kwargs)
            self.assertIn("file", kwargs)
            mentions = kwargs["allowed_mentions"]
            self.assertFalse(mentions.everyone)
            self.assertFalse(mentions.roles)
            self.assertFalse(mentions.users)

        # Full tagged-message route: non-admin is refused, admin
        # sends warning + result to forex-chat only.
        sent.clear()
        replies = []
        bot_user = types.SimpleNamespace(id=999)
        forex = FakeChannel()

        def msg(admin):
            async def reply(text, **kwargs):
                replies.append(text)
            return types.SimpleNamespace(
                author=types.SimpleNamespace(
                    id=5 if admin else 6,
                    display_name="Admin" if admin else "Member",
                    bot=False,
                    guild_permissions=types.SimpleNamespace(
                        administrator=admin)),
                guild=types.SimpleNamespace(id=99),
                channel=types.SimpleNamespace(id=10),
                content="<@999> demo news", mentions=[bot_user],
                reference=None, reply=reply)

        with mock.patch.object(
                type(botmod.bot), "user",
                new_callable=mock.PropertyMock,
                return_value=bot_user), \
                mock.patch.object(botmod.bot, "get_channel",
                                  return_value=forex) as get_channel, \
                mock.patch.object(botmod, "learn_observe",
                                  lambda *args: None), \
                mock.patch.object(botmod, "ALLOWED_CHANNELS", set()), \
                mock.patch.dict(botmod.bot.settings, {
                    "paused": False, "muted_users": "",
                    "channel_lock": False, "quiet_hours": "off",
                    "dm_replies": True}):
            await botmod.bot.on_message(msg(False))
            self.assertEqual(sent, [])
            self.assertIn("admins only", replies[-1])
            await botmod.bot.on_message(msg(True))
            get_channel.assert_called_with(
                botmod.FOREX_CHAT_CHANNEL_ID)
            self.assertEqual(len(sent), 2)
            self.assertIn("Demo sent to #forex-chat", replies[-1])


class AlertTests(unittest.TestCase):
    def test_84_alert_price_and_direction(self):
        self.assertEqual(alerts.parse_alert("alert gold 1h above 3,650"),
                         ("XAUUSD", 3650.0, "above"))
        self.assertEqual(alerts.parse_alert("alert btc above 100k")[1:],
                         (100000.0, "above"))
        self.assertEqual(alerts.parse_alert("gold alert overnight 3650")[2],
                         "")
        self.assertEqual(
            alerts.parse_alert("alert gold crosses down 3400")[2], "below")

    def test_85_bad_alert_rows_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = alerts.ALERTS_FILE
            alerts.ALERTS_FILE = pathlib.Path(tmp) / "alerts.json"
            try:
                alerts.ALERTS_FILE.write_text(json.dumps([
                    {"user": 1, "channel": 2, "symbol": "XAUUSD",
                     "price": 3650, "dir": "above"},
                    {"user": 1}, "junk",
                    {"user": 1, "channel": 2, "symbol": "XAUUSD",
                     "price": "high", "dir": "above"},
                    {"user": 1, "channel": 2, "symbol": "XAUUSD",
                     "price": 10, "dir": "sideways"}]))
                loaded = alerts.load_alerts()
            finally:
                alerts.ALERTS_FILE = real
        self.assertEqual(len(loaded), 1)
        self.assertFalse(alerts.alert_fired({"dir": "sideways",
                                             "price": 10}, 5))
        self.assertFalse(alerts.alert_fired({"price": 10}, 5))


class WhaleSessionScheduledTests(unittest.TestCase):
    def test_86_nan_whale_no_alert(self):
        nan_candles = [(i, 0, 0, 0, math.nan) for i in range(17)]
        self.assertIsNone(whale.whale_move(nan_candles, 1.0, 15))
        mixed = [(i, 0, 0, 0, 100.0) for i in range(16)] + \
            [(16, 0, 0, 0, math.inf)]
        self.assertIsNone(whale.whale_move(mixed, 1.0, 15))
        self.assertIsNone(whale.whale_move(mixed, math.nan, "soon"))

    def test_87_friday_evening_killzone_off(self):
        fri_8pm = dt.datetime(2026, 12, 25, 20, 0, tzinfo=NY)  # Friday
        self.assertIsNone(session_timer.due_killzone(fri_8pm))
        fri_2pm = dt.datetime(2026, 12, 25, 14, 0, tzinfo=NY)
        name, starts = session_timer.next_killzone(fri_2pm)
        self.assertEqual((name, starts.weekday()), ("London killzone", 0))
        mon_8pm = dt.datetime(2026, 12, 28, 20, 0, tzinfo=NY)
        self.assertEqual(session_timer.due_killzone(mon_8pm)[0],
                         "Asian killzone")

    def test_88_asia_post_summer_hour(self):
        summer = dt.datetime(2026, 7, 1, 12, 0, tzinfo=NY)
        winter = dt.datetime(2026, 12, 30, 12, 0, tzinfo=NY)
        self.assertEqual(scheduled.asia_hour(summer), 20)
        self.assertEqual(scheduled.asia_hour(winter), 19)
        self.assertIn("8:00 PM", scheduled.session_embed(20)["footer"])
        self.assertEqual(scheduled.session_embed(8, summer)["next"],
                         "Asia · 8:00 PM")
        self.assertIn(scheduled.asia_hour(), scheduled.SESSION_POSTS)
        other = 19 if scheduled.asia_hour() == 20 else 20
        self.assertNotIn(other, scheduled.SESSION_POSTS)

    def test_89_killzone_design6_live_countdown(self):
        # Design 6 gradient glass post: NY time only, live relative
        # timestamp countdown to the close, card is the whole post.
        import bot as botmod
        wed_7am = dt.datetime(2026, 12, 30, 7, 0, tzinfo=NY)
        content, file = botmod.killzone_message(
            "New York AM killzone", wed_7am)
        # Image only + countdown line: no duplicate title text,
        # the card already says NY AM KILLZONE OPEN.
        closes = wed_7am.replace(hour=10)
        self.assertEqual(
            content, f"Closes <t:{int(closes.timestamp())}:R>")
        self.assertNotIn("killzone open", content)
        self.assertNotIn("IST", content)
        self.assertEqual(file.filename, "killzone-card.png")
        self.assertTrue(file.fp.read(8).startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
