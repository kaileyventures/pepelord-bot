import datetime as dt
import pathlib
import tempfile
import unittest
from zoneinfo import ZoneInfo

import prediction as pred
from chart_roast import roast_prompt, wants_roast
from screenshot_chart import parse_detected, wants_live_chart
from session_timer import (
    KILLZONE_CARDS, due_killzone, killzone_card_png,
    killzone_close_at, killzone_closes_text, killzone_range_text,
    next_killzone, session_text)
from whale import whale_move, whale_text
import random
from deez import REPLIES, has_deez, pick_deez

NY = ZoneInfo("America/New_York")


class Prediction(unittest.TestCase):
    def test_round_vote_settle_leaderboard_persist(self):
        data = {"round": None, "scores": {}}
        rnd = pred.start_round(data, 7, 100.0, 15, now=1000)
        self.assertEqual(rnd["ends_at"], 1900)
        self.assertIsNone(pred.start_round(data, 7, 101, 15, now=1100))
        self.assertTrue(pred.vote(data, 1, "AJ", "up", now=1100))
        self.assertTrue(pred.vote(data, 2, "Crowley", "down", now=1100))
        self.assertTrue(pred.vote(data, 2, "Crowley", "up", now=1200))
        self.assertFalse(pred.vote(data, 3, "Late", "up", now=1901))
        self.assertIsNone(pred.settle(data, 110, now=1800))
        rnd, winners = pred.settle(data, 110, now=1901)
        self.assertEqual((rnd["result"], winners), ("up", ["AJ", "Crowley"]))
        self.assertEqual(pred.leaderboard(data)[0]["points"], 10)
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "p.json"
            pred.save(data, path)
            self.assertEqual(pred.load(path)["scores"]["1"]["wins"], 1)
        self.assertIn("AJ - 10 pts", pred.board_text(data))

    def test_flat_round_no_points(self):
        data = {"round": None, "scores": {}}
        pred.start_round(data, 7, 100, 1, now=0)
        pred.vote(data, 1, "AJ", "up", now=1)
        rnd, winners = pred.settle(data, 100, now=61)
        self.assertEqual((rnd["result"], winners), ("flat", []))
        self.assertEqual(data["scores"]["1"]["points"], 0)


class Whale(unittest.TestCase):
    def candles(self, start, end, n=17):
        return [(i, 0, 0, 0, start + (end - start) * i / (n - 1))
                for i in range(n)]

    def test_big_move_only(self):
        move = whale_move(self.candles(100, 102), 1.0, 15)
        self.assertEqual(move["dir"], "up")
        self.assertAlmostEqual(move["pct"], 1.85, places=1)
        self.assertIsNone(whale_move(self.candles(100, 100.5), 1.0, 15))
        self.assertIsNone(whale_move([], 1.0, 15))
        self.assertIn("Whale move", whale_text(move, lambda v: f"{v:.0f}"))

    def test_default_channel_is_crypto_chat(self):
        import dashboard
        self.assertEqual(dashboard.DEFAULTS["whale_channel"],
                         899530443064479794)


class Sessions(unittest.TestCase):
    def test_due_and_next_weekday(self):
        mon_2am = dt.datetime(2026, 12, 28, 2, 0, tzinfo=NY)  # Monday
        self.assertEqual(due_killzone(mon_2am)[0], "London killzone")
        sat_2am = dt.datetime(2027, 1, 2, 2, 0, tzinfo=NY)  # Saturday
        self.assertIsNone(due_killzone(sat_2am))
        name, starts = next_killzone(sat_2am)
        self.assertEqual((name, starts.weekday()), ("London killzone", 0))
        self.assertIn("Next:", session_text(mon_2am))

    def test_ny_am_killzone_is_7am_not_8am_session(self):
        # 30 Dec 17:57 IST = 07:27 EST: killzone already open since
        # 07:00 NY (17:30 IST), NY session post is 08:00 NY (18:30 IST).
        wed_7am = dt.datetime(2026, 12, 30, 7, 0, tzinfo=NY)
        name, line = due_killzone(wed_7am)
        self.assertEqual(name, "New York AM killzone")
        self.assertIn("session opens 8:00 AM", line)
        self.assertIsNone(due_killzone(wed_7am.replace(minute=27)))
        ist = ZoneInfo("Asia/Kolkata")
        self.assertEqual(wed_7am.astimezone(ist).strftime("%H:%M"), "17:30")

    def test_design6_cards_all_killzones_ny_only(self):
        # Design 6 gradient glass: every killzone, NY range only,
        # closes pill, dashboard colour, no IST anywhere.
        wed = dt.datetime(2026, 12, 30, tzinfo=NY)  # Wednesday
        expect = {
            "Asian killzone": ((20, 0), "8:00 PM - 12:00 AM NY",
                               "CLOSES 4h 00m", (0x26, 0xC6, 0xDA)),
            "London killzone": ((2, 0), "2:00 - 5:00 AM NY",
                                "CLOSES 3h 00m", (0xAB, 0x47, 0xBC)),
            "New York AM killzone": ((7, 0), "7:00 - 10:00 AM NY",
                                     "CLOSES 3h 00m", (0x2E, 0xE6, 0x6B)),
            "London close killzone": ((10, 0), "10:00 AM - 12:00 PM NY",
                                      "CLOSES 2h 00m", (0xFF, 0xA7, 0x26)),
            "New York PM killzone": ((13, 30), "1:30 - 4:00 PM NY",
                                     "CLOSES 2h 30m", (0xEC, 0x40, 0x7A)),
        }
        self.assertEqual(set(KILLZONE_CARDS), set(expect))
        from PIL import Image
        import io
        for name, ((h, m), rng, pill, color) in expect.items():
            now = wed.replace(hour=h, minute=m)
            self.assertEqual(due_killzone(now)[0], name)
            self.assertEqual(killzone_range_text(name), rng)
            self.assertNotIn("IST", rng)
            self.assertEqual(killzone_closes_text(name, now), pill)
            closes = killzone_close_at(name, now)
            self.assertGreater(closes, now)
            if name == "Asian killzone":
                self.assertEqual(closes.date(),
                                 wed.date() + dt.timedelta(days=1))
            png = killzone_card_png(name, now)
            self.assertTrue(png.startswith(b"\x89PNG"))
            img = Image.open(io.BytesIO(png)).convert("RGB")
            self.assertEqual(img.size, (1200, 292))
            # Gradient: banner left is the killzone colour, right
            # fades much darker.
            left = img.getpixel((6, 46))
            right = img.getpixel((1193, 46))
            for got, want in zip(left, color):
                self.assertAlmostEqual(got, want, delta=12)
            self.assertLess(sum(right), sum(left) * 0.45)


class ImageFeatures(unittest.TestCase):
    def test_roast_words_and_prompt(self):
        self.assertTrue(wants_roast("roast this chart bro"))
        self.assertFalse(wants_roast("chart gold 1h"))
        p = roast_prompt("AJ", "long here")
        self.assertIn("English only", p)
        self.assertIn("never the person", p)
        self.assertIn("do not invent prices", p)

    def test_screenshot_parse(self):
        self.assertTrue(wants_live_chart("live chart of this"))
        self.assertEqual(parse_detected("XAUUSD 1h"), ("XAUUSD", "1h"))
        self.assertEqual(parse_detected("EURUSD 15m"), ("EURUSD", "15m"))
        self.assertIsNone(parse_detected("UNKNOWN"))
        self.assertIsNone(parse_detected(""))
        self.assertIsNone(parse_detected("some random words here"))


class Deez(unittest.TestCase):
    def test_100_unique_and_word_match(self):
        self.assertEqual(len(REPLIES), 100)
        self.assertEqual(len(set(REPLIES)), 100)
        self.assertTrue(has_deez("deez"))
        self.assertTrue(has_deez("Deez!"))
        self.assertTrue(has_deez("what are deez things"))
        self.assertFalse(has_deez("deeznuts"))
        self.assertFalse(has_deez("nope"))

    def test_random_never_repeats_last(self):
        rng = random.Random(7)
        last = None
        for _ in range(200):
            got = pick_deez(avoid=last, rng=rng)
            self.assertIn(got, REPLIES)
            self.assertNotEqual(got, last)
            last = got


if __name__ == "__main__":
    unittest.main()
