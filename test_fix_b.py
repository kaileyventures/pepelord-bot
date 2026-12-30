"""Regression tests for bugs #25-62 (charts/heatmap/symbols/
screenshot_chart/bos_ob)."""
import asyncio
import datetime as dt
import io
import math
import os
import unittest
from unittest import mock

import charts
import heatmap
from bos_ob import bos_ob_events
from config import NY_TZ
from screenshot_chart import parse_detected
from symbols import fmt_price, parse_chart_request, resolve_symbol


def candles(n=90, start=1700000000, step=3600, base=100.0):
    return [(start + i * step, base + i * 0.1, base + i * 0.1 + 1,
             base + i * 0.1 - 1, base + i * 0.1 + 0.5, 10) for i in range(n)]


def pixels(png):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB")


class FoldTests(unittest.TestCase):
    def test_26_fold_clock_aligned_and_keeps_last(self):  # 26
        cs = [(3600 * i + 1800, 100 + i, 101 + i, 99 + i, 100.5 + i, 1)
              for i in range(10)]  # starts 00:30, hourly
        out = charts._fold(cs, 4)
        self.assertEqual([c[0] % (4 * 3600) for c in out], [0, 0, 0])
        self.assertEqual(out[-1][4], cs[-1][4])  # last partial kept
        self.assertEqual(sum(c[5] for c in out), 10)

    def test_31_flat_rsi_is_50(self):  # 31
        self.assertEqual(charts._rsi([100.0] * 30)[-1], 50.0)
        self.assertEqual(charts._rsi([float(i) for i in range(30)])[-1], 100.0)

    def test_32_vwap_resets_each_ny_day(self):  # 32
        day1 = dt.datetime(2026, 12, 28, 10, tzinfo=NY_TZ)
        cs = []
        for d, price in ((0, 100.0), (1, 200.0)):
            for h in range(3):
                ts = int((day1 + dt.timedelta(days=d, hours=h)).timestamp())
                cs.append((ts, price, price, price, price, 5))
        out = charts._vwap(cs)
        self.assertEqual(out[2], 100.0)
        self.assertEqual(out[3], 200.0)  # new session, no day-1 drag

    def test_40_supertrend_no_lookahead_backfill(self):  # 40
        cs = candles(40)
        out = charts._supertrend(cs)
        self.assertEqual(len(out), 40)
        self.assertNotEqual(out[:10], [out[10]] * 10)


class FetchTests(unittest.TestCase):
    def test_27_yahoo_kucoin_error_no_crash(self):  # 27
        class Resp:
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def json(self): return {"chart": {"error": "bad"}, "data": "x"}
        class Sess:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            def get(self, *a, **k): return Resp()
        with mock.patch.object(charts.aiohttp, "ClientSession", Sess):
            self.assertEqual(asyncio.run(
                charts.fetch_candles("yahoo", "GC=F", "1h")), [])
            self.assertEqual(asyncio.run(
                charts.fetch_candles("kucoin", "BTC-USDT", "1h")), [])
            self.assertEqual(asyncio.run(
                charts.fetch_candles("yahoo", "GC=F", "bogus")), [])

    def test_43_binance_pages_past_1000(self):  # 43
        calls = []
        class Resp:
            def __init__(self, rows): self.rows = rows
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def json(self): return self.rows
        class Sess:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            def get(self, url, **k):
                calls.append(url)
                end = 2000000
                if "endTime=" in url:
                    end = int(url.split("endTime=")[1]) // 1000
                n = int(url.split("limit=")[1].split("&")[0])
                rows = [[(end - n + i) * 1000, "1", "2", "0.5", "1.5", "3"]
                        for i in range(n)]
                return Resp(rows)
        with mock.patch.object(charts.aiohttp, "ClientSession", Sess):
            out = asyncio.run(charts.fetch_binance("BTCUSDT", "1m", 1500))
        self.assertEqual(len(out), 1500)
        self.assertEqual(len(calls), 2)
        self.assertEqual([c[0] for c in out], sorted(c[0] for c in out))

    def test_29_partial_result_not_overwritten_by_smaller(self):  # 29
        async def four(*a): return candles(4)
        async def three(*a): return candles(3)
        async def two(*a): return candles(2)
        with mock.patch.object(charts, "fetch_oanda", four), \
             mock.patch.object(charts, "fetch_twelvedata", three), \
             mock.patch.object(charts, "fetch_candles", two):
            cs, src = asyncio.run(
                charts._fetch_main("EURUSD", "yahoo", "EURUSD=X", "1h", 90))
        self.assertEqual((len(cs), src), (4, "OANDA"))

    def test_30_compare_uses_main_route_not_twelvedata_first(self):  # 30
        calls = []
        async def none_(*a): calls.append("oanda"); return []
        async def td(*a): calls.append("td"); return candles(90)
        async def yahoo(*a): calls.append("yahoo"); return candles(90)
        with mock.patch.object(charts, "fetch_oanda", none_), \
             mock.patch.object(charts, "fetch_twelvedata", td), \
             mock.patch.object(charts, "fetch_candles", yahoo):
            name, cs = asyncio.run(charts._candles_for("EURUSD", "1h"))
        self.assertEqual((name, len(cs)), ("EURUSD", 90))
        self.assertNotIn("td", calls)

    def test_34_news_displacement_wick_not_clamped_bad_tick_is(self):  # 34
        seen = {}
        def fake_render(display, tf, cs, *a, **k):
            seen["cs"] = cs
            return b"png"
        base = candles(30)
        news = list(base)
        o = news[15][1]
        news[15] = (news[15][0], o, o + 30, o - 1, o + 29, 10)  # real move
        bad = list(base)
        bad[15] = (bad[15][0], o, o + 30, o - 1, o + 0.1, 10)  # bad tick
        for cs, kept in ((news, True), (bad, False)):
            async def main(*a, cs=cs): return cs, "OANDA"
            with mock.patch.object(charts, "_fetch_main", main), \
                 mock.patch.object(charts, "render_chart_png", fake_render):
                asyncio.run(charts.make_chart("EURUSD", "1h"))
            hi = seen["cs"][15][2]
            self.assertEqual(hi > o + 20, kept)


class RenderTests(unittest.TestCase):
    def test_41_one_candle_no_hang(self):  # 41
        png = charts.render_chart_png("TEST", "1h", candles(1))
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_33_macd_stoch_panels_do_not_overlap(self):  # 33
        img = pixels(charts.render_chart_png(
            "TEST", "1h", candles(90), "macd+stoch"))
        yellow_low = sum(1 for y in range(1227, 1347) for x in range(0, 2267, 4)
                         if img.getpixel((x, y)) == (255, 213, 79))
        self.assertGreater(yellow_low, 0)

    def test_37_news_mark_on_current_candle(self):  # 37
        cs = candles(90)
        plain = charts.render_chart_png("TEST", "1h", cs)
        marked = charts.render_chart_png(
            "TEST", "1h", cs,
            opts={"news_times": [(cs[-1][0] + 600, "CPI", "high")]})
        self.assertNotEqual(plain, marked)

    def test_news_window_30min_proportional(self):
        # 30 real minutes: 30 candles on 1m, 6 on 5m, 2 on 15m,
        # single line on 1h. High red, Medium light orange, band
        # a low tint so candles stay clear.
        for step_s, tf, want_candles in ((60, "1m", 30), (300, "5m", 6),
                                         (900, "15m", 2)):
            cs = candles(120, step=step_s)
            img = pixels(charts.render_chart_png(
                "XAUUSD", tf, cs, opts={"news_times": [
                    (cs[40][0], "USD CPI", "high")]}))
            # band tint pixel (8% red on dark bg) near top, above candles
            tint = tuple(int(c * .08 + b * .92)
                         for c, b in zip((229, 72, 77), (17, 21, 33)))
            xs = [x for x in range(img.width)
                  if img.getpixel((x, 160)) == tint]
            self.assertTrue(xs, tf)
            step_px = (2560 - 32 - 176) / (120 + 28)
            self.assertAlmostEqual((max(xs) - min(xs)) / step_px,
                                   want_candles, delta=1.5, msg=tf)
        cs = candles(90)  # 1h: line only, no band tint
        img = pixels(charts.render_chart_png(
            "XAUUSD", "1h", cs, opts={"news_times": [
                (cs[40][0] + 600, "USD CPI", "high")]}))
        tint = tuple(int(c * .08 + b * .92)
                     for c, b in zip((229, 72, 77), (17, 21, 33)))
        self.assertFalse(any(img.getpixel((x, 160)) == tint
                             for x in range(img.width)))
        reds = [x for x in range(img.width)
                if img.getpixel((x, 160))[0] > 200
                and img.getpixel((x, 160))[1] < 100]
        self.assertTrue(reds)
        self.assertLess(max(reds) - min(reds), 8)
        # Medium light orange line + tint
        cs = candles(120, step=300)
        img = pixels(charts.render_chart_png(
            "XAUUSD", "5m", cs, opts={"news_times": [
                (cs[40][0], "USD Trump Speaks", "medium")]}))
        self.assertTrue(any(img.getpixel((x, 160))[0] > 230
                            and 150 < img.getpixel((x, 160))[1] < 210
                            for x in range(img.width)))

    def test_header_normal_size_every_canvas(self):
        # Nishant's screenshots: FHD header was normal, the larger
        # canvas header was about half-size at the same display
        # width. Header must keep its FHD proportions on HD, 4K
        # and wide canvases, event overlay or not.
        cs = candles(90)
        def header_ratio(img):
            pts = [(x, y) for y in range(int(img.height * .09))
                   for x in range(int(img.width * .30))
                   if sum(img.getpixel((x, y))) > 430]
            return ((max(x for x, y in pts) - min(x for x, y in pts)) / img.width,
                    (max(y for x, y in pts) - min(y for x, y in pts)) / img.width)
        event = {"news_times": [(cs[45][0] + 600,
                                 "USD President Trump Speaks", "medium")]}
        cases = [
            charts.render_chart_png("XAUUSD", "1h", cs, source="OANDA"),
            charts.render_chart_png("XAUUSD", "1h", cs, source="OANDA",
                                    opts={"chart_size": "hd", **event}),
            charts.render_chart_png("XAUUSD", "1h", cs, source="OANDA",
                                    opts={"chart_size": "4k", **event}),
            charts.render_chart_png("XAUUSD", "1h", cs, source="OANDA",
                                    wide=True, opts=event),
        ]
        ratios = [header_ratio(pixels(png)) for png in cases]
        grid = pixels(charts.render_chart_png(
            "XAUUSD", "1h", cs, source="OANDA",
            opts={"_wh": (960, 540), "_clean": True}))
        grid_pts = [(x, y) for y in range(60) for x in range(400)
                    if sum(grid.getpixel((x, y))) > 430]
        self.assertGreater(max(y for x, y in grid_pts)
                           - min(y for x, y in grid_pts), 20)
        for ratio in ratios[1:]:
            self.assertAlmostEqual(ratio[0], ratios[0][0], delta=.015)
            self.assertAlmostEqual(ratio[1], ratios[0][1], delta=.005)

    def test_35_live_ob_extends_past_last_candle(self):  # 35
        import bos_ob
        cs = candles(90)
        box = ("Bu-OB", 1, 80, 107.0, 105.0, 85, 89)
        with mock.patch.object(bos_ob, "bos_ob_events",
                               lambda c: ([], [box])):
            img = pixels(charts.render_chart_png("TEST", "1h", cs, "bosob"))
        # last candle sits near x=1370; live zone must reach past it
        greens = sum(1 for x in range(1450, 1650) for y in range(100, 1000)
                     if img.getpixel((x, y))[1] > 90
                     and img.getpixel((x, y))[0] < 80)
        self.assertGreater(greens, 0)

    def test_36_killzone_opacity_controls(self):  # 36
        start = dt.datetime(2026, 12, 28, 0, tzinfo=NY_TZ)
        cs = [(int((start + dt.timedelta(hours=i)).timestamp()),
               100 + i * 0.1, 101 + i * 0.1, 99 + i * 0.1,
               100.5 + i * 0.1, 10) for i in range(90)]
        def render(op, tint):
            return charts.render_chart_png(
                "TEST", "1h", cs, "swing",
                opts={"kz_london": f"London|02:00|05:00|#ab47bc|{op}|1",
                      "kz_tint": tint})
        self.assertNotEqual(render(0, 20), render(100, 20))
        self.assertNotEqual(render(100, 0), render(100, 20))

    def test_38_equal_swing_high_labelled_eqh(self):  # 38
        prices = [100, 102, 104, 106, 110, 106, 104, 102, 104, 106,
                  110, 106, 104, 102, 100, 98, 96, 94, 92, 90]
        cs = [(1700000000 + i * 3600, p, p + 0.5, p - 0.5, p, 10)
              for i, p in enumerate(prices * 3)]
        img = pixels(charts.render_chart_png("TEST", "1h", cs, "swing"))
        eqh = sum(1 for y in range(img.height) for x in range(0, img.width, 2)
                  if img.getpixel((x, y)) == (255, 193, 7))
        self.assertGreater(eqh, 0)

    def test_39_fvg_filled_on_last_candle_hidden(self):  # 39
        cs = [(1700000000 + i * 3600, 100, 101, 99, 100, 10) for i in range(20)]
        cs += [(1700000000 + 20 * 3600, 100, 110, 100, 109, 10),
               (1700000000 + 21 * 3600, 109, 111, 105, 110, 10)]
        cs += [(1700000000 + (22 + i) * 3600, 110, 111, 109, 110, 10)
               for i in range(10)]
        opts = {"ict_fvg": "#ff00ff|50|#ff00ff|100|16|#ff00ff|100|1",
                **{k: "X|02:00|05:00|#ab47bc|35|0" for k in
                   ("kz_asian", "kz_london", "kz_nyam", "kz_ldnclose", "kz_nypm")}}
        def magenta(c):
            img = pixels(charts.render_chart_png("TEST", "1h", c, "swing",
                                                 opts=opts))
            return sum(1 for y in range(img.height)
                       for x in range(0, img.width, 3)
                       if img.getpixel((x, y))[0] > 150
                       and img.getpixel((x, y))[2] > 150
                       and img.getpixel((x, y))[1] < 120)
        self.assertGreater(magenta(cs), 0)
        filled = cs + [(cs[-1][0] + 3600, 110, 111, 100, 110, 10)]
        self.assertEqual(magenta(filled), 0)

    def test_28_compare_aligns_by_time(self):  # 28
        a = [(i * 3600, 100 + i, 101 + i, 99 + i, 100 + i, 1) for i in range(60)]
        b = [((i + 30) * 3600, 100 + i + 30, 101 + i + 30, 99 + i + 30,
              100 + i + 30, 1) for i in range(60)]  # same price at same time
        img = pixels(charts.render_compare_png("A", a, "B", b, "1h"))
        yellow = sum(1 for y in range(img.height) for x in range(img.width)
                     if img.getpixel((x, y)) == (255, 193, 7))
        # aligned lines overlap exactly, cyan covers yellow
        self.assertLess(yellow, 1500)  # label text only

    def test_42_grid_failure_no_distort(self):  # 42
        from PIL import Image
        def cell_png():
            buf = io.BytesIO()
            Image.new("RGB", (640, 540), (200, 30, 30)).save(buf, "PNG")
            return buf.getvalue()
        made = [("EURUSD", "1h", cell_png(), 1, 0)] * 4
        async def fake_make(symbol, tf, **k):
            return made.pop(0) if made else None
        with mock.patch.object(charts, "make_chart", fake_make):
            names, png = asyncio.run(
                charts.make_grid(["a", "b", "c", "d", "e"], "1h"))
        img = pixels(png)
        # Sharp is the default grid quality now.
        self.assertEqual(img.size, (2560, 1440))
        # 4th survivor sits in row 2 col 1, not stretched into col 2.
        self.assertEqual(img.getpixel((426, 1080)), (200, 30, 30))
        self.assertNotEqual(img.getpixel((1200, 1080)), (200, 30, 30))

    def test_chart_quality_supersampling_and_grid_cells(self):
        cs = candles(30)
        cases = [(None, (2560, 1440)), ("Fast", (1280, 720)),
                 ("Sharp", (2560, 1440)), ("Max 4K", (3840, 2160)),
                 ("hd", (1280, 720)), ("fhd", (2560, 1440)),
                 ("4k", (3840, 2160))]
        for quality, size in cases:
            opts = {} if quality is None else {"chart_size": quality}
            img = pixels(charts.render_chart_png(
                "XAUUSD", "1h", cs, source="OANDA", opts=opts))
            self.assertEqual(img.size, size, quality)
        self.assertEqual(charts._quality_sizes({"chart_size": "Sharp"}),
                         ((3840, 2160), (2560, 1440)))
        self.assertEqual(charts._quality_sizes({"chart_size": "Max 4K"}),
                         ((5760, 3240), (3840, 2160)))
        # Grid cells render 1.5x delivered size in Sharp, direct in Fast.
        seen = []
        async def fake_make(symbol, tf, **k):
            seen.append(k["opts"])
            return (symbol, tf, charts.render_chart_png(
                symbol, tf, cs, opts=k["opts"]), 1, 0)
        with mock.patch.object(charts, "make_chart", fake_make):
            _names, png = asyncio.run(charts.make_grid(
                ["a", "b", "c", "d"], "1h", opts={"chart_size": "Sharp"}))
        self.assertEqual(pixels(png).size, (2560, 1440))
        self.assertEqual(seen[0]["_wh"], (1920, 1080))
        self.assertEqual(seen[0]["_clean_base_w"], 960)
        seen.clear()
        with mock.patch.object(charts, "make_chart", fake_make):
            _names, png = asyncio.run(charts.make_grid(
                ["a", "b", "c", "d"], "1h", opts={"chart_size": "Fast"}))
        self.assertEqual(pixels(png).size, (1280, 720))
        self.assertEqual(seen[0]["_wh"], (640, 360))


class HeatmapTests(unittest.TestCase):
    def test_25_exotic_no_wrong_pair_fallback(self):  # 25
        calls = []
        async def none_(*a): return []
        async def wrong(*a):
            calls.append(a)
            return candles(5)
        with mock.patch.object(heatmap, "fetch_oanda", none_), \
             mock.patch.object(heatmap, "fetch_candles", wrong):
            cs, src = asyncio.run(heatmap._heat_candles("EURCZK", "forex"))
            self.assertEqual((cs, src), ([], "no data"))
            cs, src = asyncio.run(heatmap._heat_candles("EURUSD", "forex"))
            self.assertEqual(src, "Yahoo fallback")
        self.assertEqual(len(calls), 1)  # only the exact pair fell back

    def test_44_crypto_rank_by_max_volume(self):  # 44
        info = {"symbols": [
            {"symbol": s, "status": "TRADING", "isSpotTradingAllowed": True,
             "baseAsset": s[:-4], "quoteAsset": s[-4:]}
            for s in ("BTCUSDT", "ETHUSDT", "AAAUSDT", "AAAUSDC", "BBBUSDT")]}
        tickers = [
            {"symbol": "BTCUSDT", "lastPrice": "100", "priceChangePercent": "1", "quoteVolume": "1000"},
            {"symbol": "ETHUSDT", "lastPrice": "10", "priceChangePercent": "1", "quoteVolume": "900"},
            {"symbol": "AAAUSDT", "lastPrice": "1", "priceChangePercent": "1", "quoteVolume": "1"},
            {"symbol": "AAAUSDC", "lastPrice": "1", "priceChangePercent": "1", "quoteVolume": "5000"},
            {"symbol": "BBBUSDT", "lastPrice": "1", "priceChangePercent": "1", "quoteVolume": "100"}]
        rows = heatmap.parse_binance_rows(info, tickers)
        self.assertEqual([r[0] for r in rows[:4]],
                         ["BTCUSDT", "ETHUSDT", "AAAUSDC", "BBBUSDT"])

    def test_45_binance_error_no_crash(self):  # 45
        self.assertEqual(heatmap.parse_binance_rows({"code": -1003}, {"x": 1}), [])
        self.assertEqual(heatmap.parse_binance_rows(None, None), [])

    def test_46_weekend_label(self):  # 46
        sat = dt.datetime(2026, 12, 26, 12, tzinfo=NY_TZ)
        mon = dt.datetime(2026, 12, 28, 12, tzinfo=NY_TZ)
        rows = [("EURUSD", 1.1, 0.5, "OANDA")]
        self.assertIn("last session", heatmap._heat_source_line(rows, "forex", sat))
        self.assertIn("today", heatmap._heat_source_line(rows, "forex", mon))

    def test_47_oanda_fallback_negative_cached(self):  # 47
        heatmap._cache.clear()
        with mock.patch.dict(os.environ, {"OANDA_API_TOKEN": ""}):
            first = asyncio.run(heatmap.fetch_oanda_pairs())
            self.assertIn("oanda_pairs", heatmap._cache)
            second = asyncio.run(heatmap.fetch_oanda_pairs())
        self.assertIs(first, second)
        self.assertFalse(first[1])
        heatmap._cache.clear()


class SymbolTests(unittest.TestCase):
    def test_48_fmt_price_never_scientific(self):  # 48
        for v in (100000, 1234567, 1e-9, 3.81e-06, 469.9):
            self.assertNotIn("e", fmt_price(v).lower(), v)
        self.assertEqual(fmt_price(3.81e-06), "0.00000381")

    def test_49_timeframe_words(self):  # 49
        for q, tf in (("chart gold 15min", "15m"), ("chart gold 1hour", "1h"),
                      ("chart gold 2d", "2d"), ("chart gold 15 minutes", "15m"),
                      ("chart gold 2 days", "2d"), ("chart gold daily", "1d")):
            self.assertEqual(parse_chart_request(q)[1], tf, q)

    def test_50_no_volume_means_off(self):  # 50
        self.assertEqual(parse_chart_request("chart gold no volume")[2], "none")
        self.assertEqual(
            parse_chart_request("chart gold rsi no volume")[2], "rsi")
        self.assertEqual(
            parse_chart_request("chart gold without ema")[2], "none")

    def test_51_bos_ob_indicator_map(self):  # 51
        for q in ("chart gold bos", "chart gold ob", "chart gold bos-ob",
                  "chart gold order block"):
            self.assertEqual(parse_chart_request(q)[2], "bosob", q)

    def test_52_ema_word_boundary(self):  # 52
        self.assertEqual(parse_chart_request("chart gold schema")[2], "none")
        self.assertEqual(parse_chart_request("chart gold ema")[2], "ema")

    def test_53_usdusd_fake_pair(self):  # 53
        self.assertIsNone(resolve_symbol("USDUSD"))
        self.assertIsNone(resolve_symbol("EUREUR"))

    def test_54_aj_person_does_not_hijack(self):  # 54
        self.assertEqual(parse_chart_request("AJ chart gold 1h")[0], "gold")
        self.assertEqual(parse_chart_request("chart aj 1h")[0], "aj")


class ScreenshotTests(unittest.TestCase):
    def test_55_typo_symbol_corrected(self):  # 55
        self.assertEqual(parse_detected("XAIIUSD 1h"), ("XAUUSD", "1h"))
        self.assertIsNone(parse_detected("some random words here"))

    def test_56_broker_timeframes(self):  # 56
        self.assertEqual(parse_detected("EURUSD M15"), ("EURUSD", "15m"))
        self.assertEqual(parse_detected("XAUUSD H1"), ("XAUUSD", "1h"))
        self.assertEqual(parse_detected("BTCUSD D1"), ("BTCUSD", "1d"))
        self.assertEqual(parse_detected("GOLD MN1"), ("XAUUSD", "1mo"))

    def test_57_unknown_anywhere_does_not_veto(self):  # 57
        self.assertEqual(parse_detected("XAUUSD UNKNOWN"), ("XAUUSD", "1h"))
        self.assertIsNone(parse_detected("UNKNOWN"))


class BosObTests(unittest.TestCase):
    def _series(self):
        prices = ([100 + i * 0.5 + 6 * math.sin(i / 4) for i in range(80)]
                  + [140 - i * 0.9 + 6 * math.sin(i / 4) for i in range(60)]
                  + [90 + i * 0.9 + 6 * math.sin(i / 4) for i in range(60)])
        out = []
        for i, p in enumerate(prices):
            o = prices[i - 1] if i else p
            out.append((i * 3600, o, max(o, p) + 0.3, min(o, p) - 0.3, p, 1))
        return out

    def test_58_choch_both_sides(self):  # 58
        breaks, _ = bos_ob_events(self._series())
        kinds = {(k, d) for k, d, *_ in breaks}
        self.assertIn(("CHoCH", -1), kinds)
        self.assertIn(("CHoCH", 1), kinds)

    def test_59_bos_at_multiple_levels(self):  # 59
        breaks, _ = bos_ob_events(self._series())
        bos = [b for b in breaks if b[0] == "BOS"]
        self.assertGreaterEqual(len({round(b[3], 2) for b in bos}), 3)

    def test_60_61_62_pivots_and_ob_boxes(self):  # 60, 61, 62
        breaks, boxes = bos_ob_events(self._series())
        self.assertTrue(boxes)  # OB found whichever pivot order
        # outside bar spanning the window must not crash or flip wrong
        cs = self._series()
        cs[100] = (cs[100][0], 100, 200, 50, 190, 1)  # bullish outside bar
        breaks2, boxes2 = bos_ob_events(cs)
        self.assertIsInstance(breaks2, list)
        # equal highs: first pivot index is used for the break line
        eq = [(i * 3600, p, p + 0.3, p - 0.3, p, 1) for i, p in enumerate(
            [100 + i * 0.5 + 6 * math.sin(i / 4) for i in range(120)])]
        b3, _ = bos_ob_events(eq)
        self.assertTrue(all(b[2] < b[4] for b in b3))


if __name__ == "__main__":
    unittest.main()
