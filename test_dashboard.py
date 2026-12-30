import unittest

import dashboard


class DashboardTests(unittest.TestCase):
    def test_merge_usage_higher_wins_same_dict(self):
        dst = {"2026-12-27": {"replies": 5}}
        out = dashboard.merge_usage(dst, {"2026-12-27": {"replies": 3, "charts": 9},
                                          "bad": "x", "2026-12-28": {"replies": -1}})
        self.assertIs(out, dst)
        self.assertEqual(dst["2026-12-27"], {"replies": 5, "charts": 9})

    def test_defaults_cover_nav_and_pause(self):
        for key in ("paused", "nav_style", "nav_anim", "learning", "mode"):
            self.assertIn(key, dashboard.DEFAULTS)

    def test_host_row_tiny_and_mobile_optimized(self):
        # one small row: label, tiny host pill, tiny switch button
        self.assertIn(".hostpanel{padding:10px 14px;display:flex;", dashboard.PAGE)
        self.assertIn(".hostwrap span{padding:4px 12px;font-size:12.5px;", dashboard.PAGE)
        self.assertIn(".switchbtn{position:relative;overflow:hidden;width:auto;",
                      dashboard.PAGE)
        self.assertNotIn("min(360px", dashboard.PAGE)
        # mobile: label hides, pill stretches, switch stays a tap target
        self.assertIn("@media(max-width:520px){.hostpanel{padding:10px 12px;",
                      dashboard.PAGE)
        self.assertIn(".hostlabel{display:none}", dashboard.PAGE)
        self.assertIn(".segwrap::before{content:\"\";position:absolute;left:4px;",
                      dashboard.PAGE)

    def test_chart_quality_default_and_migration(self):
        self.assertEqual(dashboard.DEFAULTS["chart_size"], "Sharp")
        self.assertIn("['Fast','Sharp','Max 4K']", dashboard.PAGE)
        for old, new in (("hd", "Fast"), ("fhd", "Sharp"),
                         ("4k", "Max 4K"), ("Sharp", "Sharp")):
            self.assertEqual(
                dashboard._clean_setting("chart_size", old), new)

    def test_page_matches_source_file(self):
        with open("dashboard-page.html", encoding="utf-8") as fh:
            self.assertEqual(dashboard.PAGE, fh.read())


if __name__ == "__main__":
    unittest.main()


class FakeBot:
    def __init__(self, **settings):
        self.settings = {**dashboard.DEFAULTS, "_rev": 0, **settings}
        self.usage = {}
        self.stats = {}
        self.modes = {"x": 1}
        self.memory = {}
        self.guilds = []
        self.brain = None
        self.user = None
        self.latency = 0
        self.presence_applied = 0

    def is_closed(self):
        return False

    def apply_presence(self):
        self.presence_applied += 1


class SettingsSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._save = dashboard.save_settings
        dashboard.save_settings = lambda settings: True

    def tearDown(self):
        dashboard.save_settings = self._save

    def test_apply_sync_newer_wins_stale_rejected(self):
        bot = FakeBot(mode="mild", _rev=5)
        ok, _ = dashboard.apply_sync(bot, {"settings": {
            "mode": "savage", "fib_levels": "0,0.5,1",
            "price_alerts": False, "_rev": 4}})
        self.assertFalse(ok)
        self.assertEqual(bot.settings["mode"], "mild")
        ok, _ = dashboard.apply_sync(bot, {"settings": {
            "mode": "savage", "fib_levels": "0,0.5,1",
            "price_alerts": False, "_rev": 6}})
        self.assertTrue(ok)
        self.assertEqual(bot.settings["mode"], "savage")
        self.assertEqual(bot.settings["fib_levels"], "0,0.5,1")
        self.assertFalse(bot.settings["price_alerts"])
        self.assertEqual(bot.settings["_rev"], 6)
        self.assertEqual(bot.modes, {})

    def test_apply_sync_save_failure_reported(self):
        dashboard.save_settings = lambda settings: False
        ok, why = dashboard.apply_sync(
            FakeBot(), {"settings": {"mode": "mild", "_rev": 1}})
        self.assertFalse(ok)
        self.assertEqual(why, "save failed")

    async def test_push_sync_retries_until_hash_verified(self):
        bot = FakeBot(mode="savage", _rev=7)
        calls = []

        async def post(url, payload, headers):
            calls.append(url)
            if len(calls) < 3:
                return 502, {}
            return 200, {"ok": True, "settings_rev": 7,
                         "settings_hash": dashboard._settings_hash(
                             payload["settings"])}

        self.assertTrue(await dashboard._push_sync(
            bot, "https://example.invalid/", attempts=5, delay=0,
            post=post))
        self.assertEqual(len(calls), 3)

    async def test_push_sync_wrong_hash_or_401_never_ok(self):
        bot = FakeBot(_rev=1)

        async def wrong_hash(url, payload, headers):
            return 200, {"ok": True, "settings_rev": 1,
                         "settings_hash": "nope"}

        self.assertFalse(await dashboard._push_sync(
            bot, "https://example.invalid/", attempts=2, delay=0,
            post=wrong_hash))

        async def unauthorized(url, payload, headers):
            return 401, {"ok": False}

        self.assertFalse(await dashboard._push_sync(
            bot, "https://example.invalid/", attempts=5, delay=0,
            post=unauthorized))

    async def test_finish_switch_aborts_when_sync_fails(self):
        stopped = []
        real_push, real_power = dashboard._push_sync, dashboard._power

        async def fake_power(host, signal):
            stopped.append((host, signal))
            return True

        try:
            dashboard._power = fake_power
            dashboard._push_sync = lambda *a, **k: _false()
            self.assertFalse(await dashboard._finish_switch(
                FakeBot(), "SillyDev", "Altare"))
            self.assertEqual(stopped, [("Altare", "stop")])
            stopped.clear()
            dashboard._push_sync = lambda *a, **k: _true()
            self.assertTrue(await dashboard._finish_switch(
                FakeBot(), "SillyDev", "Altare"))
            self.assertEqual(stopped, [("SillyDev", "stop")])
        finally:
            dashboard._push_sync, dashboard._power = real_push, real_power

    def test_save_load_roundtrip_keeps_rev_and_fib(self):
        import os
        import tempfile
        dashboard.save_settings = self._save
        real = dashboard.SETTINGS_FILE
        with tempfile.TemporaryDirectory() as tmp:
            dashboard.SETTINGS_FILE = os.path.join(tmp, "settings.json")
            try:
                settings = dict(dashboard.DEFAULTS, _rev=9,
                                fib_levels="0,0.5,1", mode="mild")
                self.assertTrue(dashboard.save_settings(settings))
                loaded = dashboard.load_settings()
                self.assertEqual(loaded["_rev"], 9)
                self.assertEqual(loaded["fib_levels"], "0,0.5,1")
                self.assertEqual(loaded["mode"], "mild")
            finally:
                dashboard.SETTINGS_FILE = real

    async def test_settings_endpoint_saves_price_alerts_and_bumps_rev(self):
        import os
        from aiohttp.test_utils import TestClient, TestServer
        bot = FakeBot(_rev=3)
        real_push = dashboard._push_sync
        os.environ["DASHBOARD_PASSWORD"] = "test-only"
        os.environ["HOST_NAME"] = "SillyDev"
        dashboard._push_sync = lambda *a, **k: _true()
        try:
            client = TestClient(TestServer(dashboard.make_app(bot)))
            await client.start_server()
            try:
                resp = await client.post(
                    "/api/settings",
                    json={"price_alerts": False, "sched_posts": False,
                          "fib_levels": "0,0.5,1"},
                    cookies={"pepelord_admin": dashboard._token()})
                self.assertEqual(resp.status, 200)
                self.assertFalse(bot.settings["price_alerts"])
                self.assertFalse(bot.settings["sched_posts"])
                self.assertEqual(bot.settings["fib_levels"], "0.0,0.5,1.0")
                self.assertEqual(bot.settings["_rev"], 4)
                # stale sync from the other host is refused
                resp = await client.post(
                    "/api/sync-settings",
                    json={"settings": {"mode": "mild", "_rev": 2}},
                    headers={"X-Sync-Token": dashboard._token()})
                self.assertEqual(resp.status, 409)
                self.assertNotEqual(bot.settings["mode"], "mild")
            finally:
                await client.close()
        finally:
            dashboard._push_sync = real_push
            del os.environ["DASHBOARD_PASSWORD"]
            del os.environ["HOST_NAME"]


async def _true():
    return True


async def _false():
    return False
