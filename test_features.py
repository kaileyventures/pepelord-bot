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
    killzone_close_at, killzone_range_text,
    next_killzone, session_text)
import random
from deez import REPLIES, has_deez, pick_deez
from trade_plan import compute_plan, plan_text
from brain import fix_level_direction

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
        # dashboard colour, no IST and no static closes pill anywhere.
        wed = dt.datetime(2026, 12, 30, tzinfo=NY)  # Wednesday
        expect = {
            "Asian killzone": ((20, 0), "8:00 PM - 12:00 AM NY",
                               (0x26, 0xC6, 0xDA)),
            "London killzone": ((2, 0), "2:00 - 5:00 AM NY",
                                (0xAB, 0x47, 0xBC)),
            "New York AM killzone": ((7, 0), "7:00 - 10:00 AM NY",
                                     (0x2E, 0xE6, 0x6B)),
            "London close killzone": ((10, 0), "10:00 AM - 12:00 PM NY",
                                      (0xFF, 0xA7, 0x26)),
            "New York PM killzone": ((13, 30), "1:30 - 4:00 PM NY",
                                     (0xEC, 0x40, 0x7A)),
        }
        self.assertEqual(set(KILLZONE_CARDS), set(expect))
        from PIL import Image
        import io
        for name, ((h, m), rng, color) in expect.items():
            now = wed.replace(hour=h, minute=m)
            self.assertEqual(due_killzone(now)[0], name)
            self.assertEqual(killzone_range_text(name), rng)
            self.assertNotIn("IST", rng)
            closes = killzone_close_at(name, now)
            self.assertGreater(closes, now)
            if name == "Asian killzone":
                self.assertEqual(closes.date(),
                                 wed.date() + dt.timedelta(days=1))
            png = killzone_card_png(name, now)
            self.assertTrue(png.startswith(b"\x89PNG"))
            img = Image.open(io.BytesIO(png)).convert("RGB")
            self.assertEqual(img.size, (1200, 292))
            # Former static CLOSES pill area is plain card body now.
            self.assertEqual(img.getpixel((1100, 168)), (30, 31, 34))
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


class TradePlan(unittest.TestCase):
    def candles(self):
        import random
        random.seed(1)
        rows, p = [], 3580
        for i in range(60):
            p = max(3572, min(3598, p + random.uniform(-6, 6)))
            rows.append((i, p, p + 4, p - 4, p, 0))
        rows[10] = (10, 3596, 3600, 3592, 3596, 0)
        rows[40] = (40, 3574, 3578, 3570, 3574, 0)
        return rows

    def test_sell_entry_at_zone_top_rr_checked(self):
        plan, why = compute_plan(self.candles(), "sell")
        self.assertIsNotNone(plan, why)
        self.assertEqual(plan["entry"], plan["zone_hi"])
        self.assertGreater(plan["sl"], plan["entry"])
        self.assertLess(plan["tp"], plan["entry"])
        self.assertGreaterEqual(plan["rr"], 1.5)
        self.assertIn("RR 1:", plan_text(plan, lambda v: f"{v:.0f}"))

    def test_no_candles_no_plan(self):
        self.assertIsNone(compute_plan([], "sell")[0])

    def test_bad_rr_tp_stripped(self):
        out = fix_level_direction(
            "sell entry at 3588, stop loss at 3605, take profit at 3570.")
        self.assertNotIn("3570", out)
        good = fix_level_direction(
            "sell entry near 3600, SL 3605, TP 3570.")
        self.assertIn("3570", good)
