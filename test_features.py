import datetime as dt
import pathlib
import tempfile
import unittest
from zoneinfo import ZoneInfo

import prediction as pred
from chart_roast import roast_prompt, wants_roast
from screenshot_chart import parse_detected, wants_live_chart
from session_timer import due_killzone, next_killzone, session_text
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
