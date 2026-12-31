"""Candle data and the candlestick image."""

import io as _io
import os

import aiohttp

from config import NY_TZ
from symbols import (_FOREX_CCYS, _INDEX_FUTURES, _KUCOIN_TF, _YAHOO_TF,
                     TIMEFRAMES, fmt_price, resolve_symbol)

def _fold(candles, n):
    """Fold n small candles into one big candle, aligned to the clock
    (a 4h candle starts at 00/04/08... UTC, not wherever the fetch
    happened to start) and keeping the last, still-forming group."""
    if n <= 1 or len(candles) < 2:
        return candles
    candles = sorted(candles, key=lambda c: c[0])
    diffs = sorted(b[0] - a[0] for a, b in zip(candles, candles[1:])
                   if b[0] > a[0])
    if not diffs:
        return candles
    width = diffs[len(diffs) // 2] * n
    out, grp, bucket = [], [], None
    for c in candles:
        b = c[0] // width
        if grp and b != bucket:
            out.append((bucket * width, grp[0][1], max(g[2] for g in grp),
                        min(g[3] for g in grp), grp[-1][4],
                        sum(g[5] if len(g) > 5 else 0 for g in grp)))
            grp = []
        bucket = b
        grp.append(c)
    if grp:
        out.append((bucket * width, grp[0][1], max(g[2] for g in grp),
                    min(g[3] for g in grp), grp[-1][4],
                    sum(g[5] if len(g) > 5 else 0 for g in grp)))
    return out


def _base_fold(tf):
    """Custom timeframe -> (base tf, fold count). 17m = 1m x17,
    90m = 45m x2, 5h = 1h x5. None if not a plain m/h timeframe."""
    m = __import__("re").fullmatch(r"(\d+)(m|h|d|w)", tf or "")
    if not m:
        return None
    if m.group(2) in ("d", "w"):
        n = int(m.group(1))
        return (("1d" if m.group(2) == "d" else "1w"), n) if n > 1 else None
    mins = int(m.group(1)) * (1 if m.group(2) == "m" else 60)
    if not 1 <= mins <= 1440:
        return None
    for base_mins, base in ((720, "12h"), (360, "6h"), (240, "4h"),
                            (180, "3h"), (120, "2h"), (60, "1h"),
                            (45, "45m"), (30, "30m"), (15, "15m"),
                            (10, "10m"), (5, "5m"), (3, "3m"), (1, "1m")):
        if mins % base_mins == 0 and mins // base_mins > 1:
            return base, mins // base_mins
    return None


async def fetch_candles(source: str, symbol: str, tf: str, limit: int = 90):
    """Return list of (ts, open, high, low, close) oldest first.
    Any feed error (bad tf, error JSON, malformed rows) is [], never
    a crash: callers fall through to the next feed."""
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if source == "kucoin":
                if tf not in _KUCOIN_TF:
                    return []
                url = ("https://api.kucoin.com/api/v1/market/candles"
                       f"?type={_KUCOIN_TF[tf]}&symbol={symbol}")
                async with session.get(url) as r:
                    data = await r.json()
                rows = data.get("data") or []
                candles = []
                for x in rows:
                    try:
                        candles.append((int(x[0]), float(x[1]), float(x[3]),
                                        float(x[4]), float(x[2]), float(x[5])))
                    except Exception:
                        continue
                return sorted(candles)[-limit:]
            if tf not in _YAHOO_TF:
                return []
            interval, rng, fold = _YAHOO_TF[tf]
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
                   f"?interval={interval}&range={rng}")
            async with session.get(url, headers={"User-Agent": "Mozilla/5.0"}) as r:
                data = await r.json()
            result = (data.get("chart") or {}).get("result") or []
            if not result:
                return []
            res = result[0]
            quote = res["indicators"]["quote"][0]
            candles = []
            vols = quote.get("volume") or [0] * len(quote["open"])
            for ts, o, h, l, c, v in zip(res.get("timestamp") or [], quote["open"],
                                      quote["high"], quote["low"], quote["close"], vols):
                if None in (o, h, l, c):
                    continue
                candles.append((int(ts), float(o), float(h), float(l), float(c), float(v or 0)))
            candles = _fold(candles, fold)
            return candles[-limit:]
    except Exception:
        return []

_TD_SYMBOLS = {"GOLD": "XAU/USD", "XAUUSD": "XAU/USD", "XAU": "XAU/USD",
               "SILVER": "XAG/USD", "XAGUSD": "XAG/USD", "OIL": "WTI/USD",
               "USOIL": "WTI/USD", "WTI": "WTI/USD"}
_TD_TF = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min",
          "45m": "45min", "1h": "1h", "2h": "2h", "4h": "4h",
          "1d": "1day", "1w": "1week", "1mo": "1month"}


def _td_symbol(display: str):
    if display in _TD_SYMBOLS:
        return _TD_SYMBOLS[display]
    if len(display) == 6 and display[:3] in _FOREX_CCYS:
        return display[:3] + "/" + display[3:]
    return None


async def fetch_twelvedata(display: str, tf: str, limit: int = 90):
    """Broker-grade forex/gold candles, or [] without key/on error."""
    key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    sym = _td_symbol(display)
    if not key or not sym or tf not in _TD_TF:
        return []
    import datetime as _dt
    url = ("https://api.twelvedata.com/time_series"
           f"?symbol={sym}&interval={_TD_TF[tf]}&outputsize={limit}"
           f"&timezone=UTC&apikey={key}")
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as r:
                data = await r.json()
        values = data.get("values") or []
        candles = []
        for v in reversed(values):
            ts = int(_dt.datetime.strptime(
                v["datetime"], "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=_dt.timezone.utc).timestamp())                 if " " in v["datetime"] else int(_dt.datetime.strptime(
                v["datetime"], "%Y-%m-%d").replace(
                tzinfo=_dt.timezone.utc).timestamp())
            candles.append((ts, float(v["open"]), float(v["high"]),
                            float(v["low"]), float(v["close"]),
                            float(v.get("volume") or 0)))
        return candles
    except Exception:
        return []


_OANDA_SYMBOLS = {"GOLD": "XAU_USD", "XAUUSD": "XAU_USD", "XAU": "XAU_USD",
                  "SILVER": "XAG_USD", "XAGUSD": "XAG_USD",
                  "OIL": "WTICO_USD", "USOIL": "WTICO_USD", "WTI": "WTICO_USD",
                  "NAS100": "NAS100_USD", "NASDAQ": "NAS100_USD", "NAS": "NAS100_USD",
                  "US30": "US30_USD", "DOW": "US30_USD",
                  "SPX": "SPX500_USD", "SP500": "SPX500_USD", "US500": "SPX500_USD", "SPX500": "SPX500_USD"}
_OANDA_TF = {"1m": "M1", "5m": "M5", "10m": "M10", "15m": "M15",
             "30m": "M30", "1h": "H1", "2h": "H2", "3h": "H3", "4h": "H4",
             "6h": "H6", "12h": "H12", "1d": "D", "1w": "W", "1mo": "M"}
# OANDA has no 3m/45m: fold 1m/15m candles
_OANDA_FOLD = {"3m": ("1m", 3), "45m": ("15m", 3)}


def _oanda_symbol(display: str):
    if display in _OANDA_SYMBOLS:
        return _OANDA_SYMBOLS[display]
    if "_" in display:  # already an OANDA instrument name, e.g. EUR_CZK
        return display
    # Any 6-letter pair splits 3/3: majors and exotics alike (EURCZK,
    # USDZAR, XAUUSD...). Callers only route forex/metal symbols here.
    if len(display) == 6 and display.isalpha():
        return display[:3] + "_" + display[3:]
    return None


def _parse_oanda(data):
    import datetime as _dt
    candles = []
    for c in data.get("candles") or []:
        mid = c.get("mid") or {}
        try:
            ts = int(_dt.datetime.fromisoformat(
                c["time"].replace("Z", "+00:00")).timestamp())
            candles.append((ts, float(mid["o"]), float(mid["h"]),
                            float(mid["l"]), float(mid["c"]),
                            float(c.get("volume") or 0)))
        except Exception:
            continue
    return candles


async def fetch_oanda(display: str, tf: str, limit: int = 90):
    """OANDA practice broker candles, or [] without token/on error."""
    token = os.environ.get("OANDA_API_TOKEN", "").strip()
    sym = _oanda_symbol(display)
    if not token or not sym:
        return []
    if tf in _OANDA_FOLD:
        base, n = _OANDA_FOLD[tf]
        return _fold(await fetch_oanda(display, base, limit * n), n)[-limit:]
    host = os.environ.get("OANDA_HOST", "https://api-fxpractice.oanda.com").strip()
    url = (f"{host}/v3/instruments/{sym}/candles"
           f"?granularity={_OANDA_TF[tf]}&count={limit}&price=M")
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={
                    "Authorization": f"Bearer {token}"}) as r:
                data = await r.json()
        return _parse_oanda(data)
    except Exception:
        return []

_OKX_TF = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m",
           "1h": "1H", "2h": "2H", "4h": "4H", "6h": "6H", "12h": "12H",
           "1d": "1D", "1w": "1W", "1mo": "1M"}
_COINBASE_TF = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800,
                "1h": 3600, "4h": 21600, "1d": 86400}


async def fetch_okx(symbol: str, tf: str, limit: int = 90):
    """OKX public candles backup, no key. symbol like BTC-USDT."""
    if tf not in _OKX_TF:
        return []
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        url = ("https://www.okx.com/api/v5/market/candles"
               f"?instId={symbol}&bar={_OKX_TF[tf]}&limit={limit}")
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as r:
                data = await r.json()
        rows = data.get("data") or []
        candles = [(int(x[0]) // 1000, float(x[1]), float(x[2]),
                    float(x[3]), float(x[4]), float(x[5])) for x in rows]
        return sorted(candles)[-limit:]
    except Exception:
        return []


async def fetch_coinbase(symbol: str, tf: str, limit: int = 90):
    """Coinbase public candles backup, no key. symbol like BTC-USDT."""
    if tf not in _COINBASE_TF:
        return []
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        pair = symbol.replace("-USDT", "-USD")
        url = (f"https://api.exchange.coinbase.com/products/{pair}/candles"
               f"?granularity={_COINBASE_TF[tf]}")
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={"User-Agent": "PepeLord"}) as r:
                rows = await r.json()
        candles = [(int(x[0]), float(x[3]), float(x[2]), float(x[1]),
                    float(x[4]), float(x[5])) for x in rows]
        return sorted(candles)[-limit:]
    except Exception:
        return []


_BINANCE_FOLD = {"10m": ("5m", 2), "45m": ("15m", 3), "3h": ("1h", 3)}


async def fetch_binance(symbol: str, tf: str, limit: int = 90):
    if tf in _BINANCE_FOLD:
        base, n = _BINANCE_FOLD[tf]
        return _fold(await fetch_binance(symbol, base, limit * n), n)[-limit:]
    try:
        pair = symbol.replace("-", "")
        interval = "1M" if tf == "1mo" else tf
        # Binance caps one call at 1000 rows; folded/custom timeframes
        # need more base candles than that, so page backwards.
        out, end = [], None
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            while len(out) < limit:
                url = (f"https://data-api.binance.vision/api/v3/klines?symbol={pair}"
                       f"&interval={interval}&limit={min(limit - len(out), 1000)}"
                       + (f"&endTime={end}" if end else ""))
                async with session.get(url) as r:
                    rows = await r.json()
                if not isinstance(rows, list) or not rows:
                    break
                out = [(int(x[0])//1000,float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])) for x in rows] + out
                end = int(rows[0][0]) - 1
                if len(rows) < 2:
                    break
        return sorted({c[0]: c for c in out}.values())[-limit:]
    except Exception:
        return []

def _ema(values, period):
    k = 2 / (period + 1)
    out, cur = [], values[0]
    for v in values:
        cur = v * k + cur * (1 - k)
        out.append(cur)
    return out


def _rsi(values, period=14):
    out = [50.0] * len(values)
    gains = losses = 0.0
    for i in range(1, len(values)):
        diff = values[i] - values[i - 1]
        gains = (gains * (period - 1) + max(diff, 0)) / period
        losses = (losses * (period - 1) + max(-diff, 0)) / period
        out[i] = (50.0 if gains == 0 else 100.0) if losses == 0 else 100 - 100 / (1 + gains / losses)
    return out


def _vwap(candles):
    # Anchored VWAP resets each New York session day, it does not
    # average the whole chart window forever.
    import datetime as _dt
    out, pv, vol, day = [], 0.0, 0.0, None
    for c in candles:
        d = _dt.datetime.fromtimestamp(c[0], NY_TZ).date()
        if d != day:
            day, pv, vol = d, 0.0, 0.0
        typical = (c[2] + c[3] + c[4]) / 3
        v = c[5] if len(c) > 5 and c[5] else 1.0
        pv += typical * v; vol += v
        out.append(pv / vol)
    return out


def _supertrend(candles, period=10, mult=3.0):
    out, trend, final_up, final_lo = [], 1, None, None
    trs = []
    for i, c in enumerate(candles):
        prev = candles[i - 1][4] if i else c[4]
        trs.append(max(c[2] - c[3], abs(c[2] - prev), abs(c[3] - prev)))
        atr = sum(trs[-period:]) / len(trs[-period:])
        mid = (c[2] + c[3]) / 2
        up, lo = mid + mult * atr, mid - mult * atr
        if final_up is None or up < final_up or candles[i - 1][4] > final_up:
            final_up = up
        if final_lo is None or lo > final_lo or candles[i - 1][4] < final_lo:
            final_lo = lo
        if trend == 1 and c[4] < final_lo:
            trend = -1
        elif trend == -1 and c[4] > final_up:
            trend = 1
        out.append(final_lo if trend == 1 else final_up)
    return out


def _stoch(candles, period=14):
    out = []
    for i in range(len(candles)):
        win = candles[max(0, i - period + 1):i + 1]
        hi = max(c[2] for c in win); lo = min(c[3] for c in win)
        out.append(50.0 if hi == lo else (candles[i][4] - lo) / (hi - lo) * 100)
    return out


def chart_font(size, bold=False):
    """One font loader for charts and heatmap, Inter with fallbacks."""
    from PIL import ImageFont
    try:
        f = ImageFont.truetype("assets/fonts/Inter.ttf", int(size * 4 / 3))
        try:
            f.set_variation_by_axes([14, 750 if bold else 500])
        except Exception:
            pass
        return f
    except Exception:
        pass
    path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _chart_quality(opts=None):
    """Dashboard quality, with old HD/FHD/4K values migrated."""
    value = str((opts or {}).get("chart_size", "Sharp")).strip().lower()
    return {"hd": "fast", "fast": "fast", "fhd": "sharp",
            "sharp": "sharp", "4k": "max", "max": "max",
            "max 4k": "max", "max4k": "max"}.get(value, "sharp")


def _quality_sizes(opts=None, wide=False):
    """(render size, delivered size).

    Sharp is the default: draw at 4K, Lanczos-downscale to 2560px.
    That anti-aliases text/candles for Discord's preview while the
    delivered PNG still has more real pixels than FHD, so zooming
    does not immediately turn blocky. Max 4K draws at 5760px and
    delivers a true 3840px image. Fast stays direct 1280px.
    """
    quality = _chart_quality(opts)
    if wide:
        return {"fast": ((1707, 720), (1707, 720)),
                "sharp": ((5120, 2160), (3413, 1440)),
                "max": ((7680, 3240), (5120, 2160))}[quality]
    return {"fast": ((1280, 720), (1280, 720)),
            "sharp": ((3840, 2160), (2560, 1440)),
            "max": ((5760, 3240), (3840, 2160))}[quality]


def render_chart_png(display: str, tf: str, candles, indicators="none",
                     style="dark", kind="candles", grid=True, source="", wide=False, opts=None) -> bytes:
    opts = opts or {}
    from PIL import Image, ImageDraw, ImageFont
    _render_sz, _out_sz = _quality_sizes(opts, wide)
    W, H = opts.get("_wh") or _render_sz
    dark = style != "light"
    img = Image.new("RGB", (W, H), (17, 21, 33) if dark else (255, 255, 255))
    d = ImageDraw.Draw(img)
    # Every chart label keeps its normal FHD size on every canvas.
    # Fixed px looked half-size when a 4K chart was shown at normal
    # width, so scale by whichever canvas dimension grew (wide
    # included). Grid cells scale from their old base cell width:
    # a supersampled cell is drawn larger, then downscaled, and its
    # labels must land at the same proportion of the delivered cell.
    if opts.get("_clean"):
        s = W / opts.get("_clean_base_w", W)
    else:
        s = max(W / 1920, H / 1080)
    def font(size, bold=False):
        return chart_font(max(1, round(size * s)), bold)
    closes = [c[4] for c in candles]
    last, first = closes[-1], candles[0][1]
    change = (last - first) / first * 100 if first else 0.0
    up = change >= 0
    accent = ((38, 198, 218) if up else (233, 30, 99)) if dark else ((0,121,107) if up else (211,47,47))
    title = f"{display}  {tf}"
    d.text((24*s, 16*s), title, font=font(25, True), fill=(240, 248, 243) if dark else (20, 35, 28))
    tw = d.textlength(title, font=font(25, True))
    try:
        from PIL import Image as _LI
        _map = {"Binance":"binance","OANDA":"oanda","KuCoin":"kucoin","OKX":"okx","Coinbase":"coinbase"}
        if source in _map and not opts.get("_no_broker"):
            _logo = _LI.open(f"assets/logos/{_map[source]}{'' if dark or source!='OANDA' else '-light'}.png").convert("RGBA")
            _logo=_logo.resize((max(1,int(_logo.width*32*s/_logo.height)),max(1,int(32*s))))
            img.paste(_logo, (int(24*s+tw+16*s), int(18*s)), _logo)
            if source != "OANDA":
                d.text((24*s+tw+16*s+_logo.width+8*s, 16*s), source, font=font(25, True), fill=(240,248,243) if dark else (20,35,28))
                tw = tw + 16*s + _logo.width + 8*s + d.textlength(source, font=font(25, True))
            else:
                tw = tw + 16*s + _logo.width
    except Exception:
        pass
    if opts.get("market_closed"):
        d.ellipse((24*s + tw + 14*s, 24*s, 24*s + tw + 26*s, 36*s), fill=(229, 72, 77))
        d.text((24*s + tw + 34*s, 20*s), "Market closed", font=font(18, True), fill=(229, 72, 77))
    else:
        d.ellipse((24*s + tw + 14*s, 24*s, 24*s + tw + 26*s, 36*s), fill=(46, 230, 107))
    if not opts.get("_clean"):
        o_, h_, l_ = candles[-1][1], candles[-1][2], candles[-1][3]
        d.text((24*s, 56*s), f"O {fmt_price(o_)}  H {fmt_price(h_)}  L {fmt_price(l_)}  "
               f"C {fmt_price(last)}  {change:+.2f}%", font=font(19, True), fill=accent)
    # Branding: exact Tradingo x PepeLord wordmark, transparent, no bg
    try:
        from PIL import Image as _Img
        if not opts.get("chart_watermark", True):
            raise ValueError("watermark off")
        wm = _Img.open("assets/wordmark-dark.png" if dark
                       else "assets/wordmark-light.png").convert("RGBA")
        wm_h = {"small": 18, "normal": 26, "large": 40}.get(opts.get("chart_watermark_size", "normal"), 26) * H // 1080
        wm = wm.resize((int(wm.width * wm_h / wm.height), wm_h),
                       _Img.LANCZOS)
        img.paste(wm, (int(W - 24*s - wm.width), int(18*s)), wm)
        if opts.get("chart_watermark_bottom", True) and not opts.get("_clean"):
            _pct=int(opts.get("chart_watermark_size_pct",100))
            bw = wm.resize((wm.width*_pct//100, wm.height*_pct//100)) if _pct!=100 else wm.copy()
            px = bw.load()
            for yy in range(bw.height):
                for xx in range(bw.width):
                    r, g, b, a0 = px[xx, yy]
                    if a0:
                        _col = opts.get("wm_colour", "auto")
                        _rgb = {"white": (255,255,255), "black": (0,0,0), "green": (46,230,107), "grey": (140,140,140)}.get(_col)
                        if _rgb:
                            px[xx, yy] = (*_rgb, a0 * int(opts.get("chart_watermark_opacity", 40)) // 100)
                        elif dark:
                            v = 255 if (r + g + b) / 3 > 90 else 0
                            px[xx, yy] = (v, v, v, a0 * int(opts.get("chart_watermark_opacity", 40)) // 100)
                        else:
                            v = 90 if (r + g + b) / 3 > 90 else 40
                            px[xx, yy] = (v, v, v, a0 * int(opts.get("chart_watermark_opacity", 40)) // 100)
            if opts.get("wm_rotation") == "diagonal":
                bw = bw.rotate(20, expand=True, resample=_Img.BICUBIC)
            _pos = opts.get("wm_position", "bottom-left")
            _xy = {"bottom-left": (int(44*s), int(H - 86*s - bw.height)),
                   "bottom-right": (int(W - 44*s - bw.width), int(H - 86*s - bw.height)),
                   "center": (int((W - bw.width)/2), int((H - bw.height)/2)),
                   "top-right": (int(W - 44*s - bw.width), int(110*s))}.get(_pos, (int(44*s), int(H - 86*s - bw.height)))
            if opts.get("wm_shadow"):
                _sh = _Img.new("RGBA", bw.size, (0,0,0,0)); _sh.putalpha(bw.split()[3].point(lambda a: a//2))
                img.paste(_sh, (_xy[0]+4, _xy[1]+4), _sh)
            img.paste(bw, _xy, bw)
    except Exception:
        pass
    if opts.get("pair_wm", True) and not opts.get("_clean"):
        try:
            _pair = display.replace("USDT", "/USDT")
            if len(_pair) == 6 and "/" not in _pair:
                _pair = _pair[:3] + "/" + _pair[3:]
            _txt = f"{_pair}  {tf}"
            _sz = int(64 * int(opts.get("pair_wm_size", 100)) / 100)
            _f = font(_sz, True)
            _col = {"white": (255,255,255), "black": (0,0,0), "green": (46,230,107), "grey": (140,140,140)}.get(opts.get("pair_wm_colour", "auto"), (255,255,255) if dark else (0,0,0))
            _alpha = int(255 * int(opts.get("pair_wm_opacity", 18)) / 100)
            _ov = Image.new("RGBA", (W, H), (0,0,0,0)); _od = ImageDraw.Draw(_ov)
            _tw = _od.textlength(_txt, font=_f)
            _design = opts.get("pair_wm_design", "big-bottom")
            _pos = opts.get("pair_wm_position", "bottom-left")
            if _design == "center" or _pos == "center":
                _xy = ((W-_tw)/2, H/2-_sz*s/2)
            elif _design == "top-right":
                _xy = (W-_tw-40*s, 110*s)
            elif _pos == "bottom-right" or _pos == "right":
                _xy = (W-132*s-_tw-16*s, H-_sz*s-90*s)
            else:
                _xy = (40*s, H-_sz*s-90*s)
            if _design == "outline":
                _od.text(_xy, _txt, font=_f, fill=(0,0,0,0), stroke_width=max(1,int(2*s)), stroke_fill=(*_col, _alpha))
            elif _design == "right-vertical":
                _tmp = Image.new("RGBA", (int(_tw)+40, int(_sz*s*2)+40), (0,0,0,0))
                ImageDraw.Draw(_tmp).text((20,int(_sz*s/2)), _txt, font=_f, fill=(*_col, _alpha))
                _tmp = _tmp.rotate(90, expand=True)
                _ov.alpha_composite(_tmp, (int(W-132*s-_tmp.width-48*s), int((H-_tmp.height)/2)))
            else:
                _od.text(_xy, _txt, font=_f, fill=(*_col, _alpha))
            img.paste(Image.alpha_composite(img.convert("RGBA"), _ov).convert("RGB"), (0,0)); d = ImageDraw.Draw(img)
        except Exception:
            pass
    left, right, top = int(24*s), int(W - 132*s), int((64 if opts.get("_clean") else 104) * s)
    panels = [n for n in ("volume", "rsi", "macd", "stoch") if n in indicators]
    bottom = int(H - 58*s - 96*s * len(panels))
    hi = max(c[2] for c in candles)
    lo = min(c[3] for c in candles)
    for _price, _label, _col in (opts.get("plan_levels") or []):
        # Plan/user level lines must be visible, not off-chart.
        try:
            hi = max(hi, float(_price))
            lo = min(lo, float(_price))
        except Exception:
            pass
    pad = (hi - lo) * 0.06 or hi * 0.01 or 1
    hi, lo = hi + pad, lo - pad
    _lw = max(d.textlength(fmt_price(lo + (hi - lo) * i / 4), font=font(20)) for i in range(5))
    right = int(W - max(132*s, int(_lw) + 28*s))
    def y(price):
        return top + (hi - price) / (hi - lo) * (bottom - top)
    step = (right - left) / (len(candles) + 28)  # empty space after last candle
    if grid:
        # Vertical grid covers the whole plot, including the empty
        # space after the last candle, at the same spacing as the
        # time-axis ticks. It used to stop at the last candle, so
        # the right side of the chart had no grid at all.
        tick_step = max(step, step * (len(candles) - 1) / 7)  # 1 candle: step 0 hung forever
        x = left + step * 0.5
        while x <= right:
            d.line([(x, top), (x, bottom)],
                   fill=(30, 38, 56) if dark else (228, 236, 230), width=1)
            x += tick_step
        # Plot border + price-axis separator, so the grid ends
        # exactly where the price labels start.
        d.rectangle([left, top, right, bottom],
                    outline=(38, 46, 66) if dark else (220, 230, 224), width=1)
    for i in range(5):
        p = lo + (hi - lo) * i / 4
        yy = y(p)
        if grid:
            d.line([(left, yy), (right, yy)], fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
        if abs(yy - y(last)) < 22:
            continue  # last-price tag sits here, label would hide behind it
        d.text((right + 12*s, yy), f"{fmt_price(p)}", font=font(20),
               fill=(150, 175, 160) if dark else (90, 110, 100), anchor="lm")
    body_w = max(2, int(step * 0.62))
    if opts.get("chart_sessions"):
        import datetime as _dt
        _tz = NY_TZ
        _sess = [(19*60, 24*60, (59,130,246)), (0, 3*60, (59,130,246)),
                 (3*60, 12*60, (168,85,247)), (8*60, 17*60, (46,230,107))]
        for i, c in enumerate(candles):
            _m = _dt.datetime.fromtimestamp(c[0], _tz)
            _mins = _m.hour * 60 + _m.minute
            for a, bb, col in _sess:
                if a <= _mins < bb:
                    d.rectangle([left + step * i, top, left + step * (i + 1), bottom],
                                fill=tuple(int(x * .12 + y * .88) for x, y in zip(col, (17,21,33) if dark else (250,252,250))))
    # News impact window: 30 real minutes after the event, so its
    # width follows the timeframe (30 candles on 1m, 6 on 5m, 2 on
    # 15m). On 1h and above the news sits inside one candle, so it
    # is a single vertical line. High red, Medium light orange.
    # The band is a low-opacity tint only (8% colour), drawn behind
    # the candles, so candles stay clearly visible through it.
    _news_items = []
    for _ev in opts.get("news_times", []):
        _ts, _label, _imp = _ev if isinstance(_ev, (list, tuple)) else (_ev, "NEWS", "high")
        _col = (229,72,77) if _imp == "high" else (255,183,77)
        _span = candles[-1][0] - candles[-2][0] if len(candles) > 1 else 3600
        if not candles[0][0] - _span <= _ts < candles[-1][0] + _span:
            continue
        # x of a timestamp: candle i spans [left+step*i, +step)
        def _x_at(ts):
            return left + step * ((ts - candles[0][0]) / _span)
        _x = min(max(_x_at(_ts), left), right)
        _bg = (17,21,33) if dark else (255,255,255)
        if _span >= 3600:
            d.line([(_x, top), (_x, bottom)], fill=_col,
                   width=max(2, round(3*s)))
        else:
            _x2 = min(_x_at(_ts + 30 * 60), right)
            _band = tuple(int(_col[j]*.08+_bg[j]*.92) for j in range(3))
            d.rectangle([_x, top, _x2, bottom], fill=_band)
            d.line([(_x, top), (_x, bottom)], fill=_col,
                   width=max(2, round(3*s)))
            d.line([(_x2, top), (_x2, bottom)], fill=_col,
                   width=max(1, round(1*s)))
        _short = (_label.replace("Meeting Minutes", "Minutes")
                  .replace("President Trump Speaks", "Trump Speaks"))
        if (_short, _col) not in _news_items:
            _news_items.append((_short, _col))

    if "smc" in indicators:
        from PIL import Image as _Im
        ov = _Im.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        def X(i): return left + step * (i + 0.5)
        n = len(candles)
        # killzones, New York time: London 02-05, NY AM 07-10, NY PM 13:30-16
        import datetime as _d2
        nytz = NY_TZ
        kz = [(2*60, 5*60, "London KZ", (66,165,245)), (7*60, 10*60, "NY AM KZ", (46,230,107)),
              (13*60+30, 16*60, "NY PM KZ", (255,193,7))]
        _smc = lambda k, d=True: opts.get(k, d) not in (False, 0, "0")
        _op = lambda k, d: max(0, min(255, round(255 * float(opts.get(k) or d) / 100)))
        # Proper killzone boxes: header strip with the name centred
        # inside it, light body, border. Like the ICT killzone box.
        _boxes = {}
        for i, c in enumerate(candles if _smc("smc_killzones") else []):
            dt = _d2.datetime.fromtimestamp(c[0], nytz)
            mins = dt.hour * 60 + dt.minute
            for a, bb, name, col in kz:
                if a <= mins < bb:
                    key = (name, dt.date())
                    if key in _boxes:
                        _boxes[key][1] = i
                    else:
                        _boxes[key] = [i, i, name, col]
        for _i0, _i1, _name, _col in _boxes.values():
            _x0, _x1 = X(_i0) - step/2, X(_i1) + step/2
            _full = {"London KZ": "London",
                     "NY AM KZ": "NY AM",
                     "NY PM KZ": "NY PM"}[_name]
            if (_x1 - _x0) > 150 * s:
                _full += " Killzone"
            od.rectangle([_x0, top, _x1, bottom],
                         fill=_col + (_op("smc_killzones_opacity", 10),),
                         outline=_col + (160,), width=1)
            if _smc("smc_labels"):
                _hh = 26 * s
                _fs = 13
                _tw = od.textlength(_full, font=font(_fs, True)) + 14 * s
                _hw = max(_x1 - _x0, _tw)
                _hx0 = (_x0 + _x1)/2 - _hw/2
                od.rectangle([_hx0, top, _hx0 + _hw, top + _hh],
                             fill=_col + (235,))
                od.text(((_x0 + _x1)/2, top + _hh/2), _full,
                        font=font(_fs, True), fill=(10, 18, 38, 255),
                        anchor="mm")
        _label_rects = []
        def _slabel(x, yy, text, col, anchor="lm"):
            if not _smc("smc_labels"):
                return
            f = font(13)
            w = od.textlength(text, font=f)
            x0 = x - w/2 if anchor == "mm" else x - w if anchor == "rm" else x
            rect = (x0, yy - 9*s, x0 + w, yy + 9*s)
            if any(rect[0] < r[2] and r[0] < rect[2]
                   and rect[1] < r[3] and r[1] < rect[3]
                   for r in _label_rects):
                return
            _label_rects.append(rect)
            od.text((x, yy), text, font=f,
                    fill=col + (_op("smc_labels_opacity", 100),),
                    anchor=anchor, stroke_width=2,
                    stroke_fill=(17, 21, 33, 200))
        # swings (fractal 2)
        sh, sl = [], []
        for i in range(2, n-2):
            if candles[i][2] == max(c[2] for c in candles[i-2:i+3]): sh.append(i)
            if candles[i][3] == min(c[3] for c in candles[i-2:i+3]): sl.append(i)
        # BOS / CHoCH + order blocks
        trend = 0; bos = []
        last_sh = last_sl = None; shi = sli = 0
        for i in range(n):
            while shi < len(sh) and sh[shi] < i-1:
                last_sh = sh[shi]; shi += 1
            while sli < len(sl) and sl[sli] < i-1:
                last_sl = sl[sli]; sli += 1
            c = candles[i][4]
            if last_sh is not None and c > candles[last_sh][2]:
                bos.append((last_sh, i, 1, trend == -1)); trend = 1; last_sh = None
            elif last_sl is not None and c < candles[last_sl][3]:
                bos.append((last_sl, i, -1, trend == 1)); trend = -1; last_sl = None
        _ob_zones = []
        for s_i, b_i, direc, choch in (bos[-3:] if _smc("smc_bos") or _smc("smc_ob") else []):
            price = candles[s_i][2] if direc > 0 else candles[s_i][3]
            col = (46,230,107) if direc > 0 else (233,30,99)
            for x in range(int(X(s_i)), int(X(b_i)), 12):
                od.line([(x, y(price)), (x+7, y(price))], fill=col+(_op("smc_bos_opacity", 80),), width=2)
            if _smc("smc_bos"):
                _slabel((X(s_i)+X(b_i))/2, y(price)-16*s, "CHoCH" if choch else "BOS", col, "mm")
            # order block: last opposite candle before break
            for j in (range(b_i-1, max(0, b_i-8), -1) if _smc("smc_ob") else []):
                o_, c_ = candles[j][1], candles[j][4]
                if (direc > 0 and c_ < o_) or (direc < 0 and c_ > o_):
                    # Zone is the candle body, not the whole wick range,
                    # and never stacked on another OB zone.
                    _zt, _zb = max(o_, c_), min(o_, c_)
                    if any(_zb < z[0] and z[1] < _zt for z in _ob_zones):
                        break
                    # Mitigated OB: price already closed through it.
                    if any(candles[k][4] < _zb if direc > 0
                           else candles[k][4] > _zt
                           for k in range(b_i + 1, n)):
                        break
                    _ob_zones.append((_zt, _zb))
                    od.rectangle([X(j), y(_zt), right, y(_zb)],
                                 fill=col+(_op("smc_ob_opacity", 15),), outline=col+(_op("smc_ob_opacity", 60),), width=1)
                    _slabel(right-6, (y(_zt)+y(_zb))/2, "OB", col, "rm")
                    break
        # FVGs, last 6 unfilled
        fvgs = []
        for i in range(2, n):
            if candles[i][3] > candles[i-2][2]:
                fvgs.append((i-1, candles[i-2][2], candles[i][3], 1))
            elif candles[i][2] < candles[i-2][3]:
                fvgs.append((i-1, candles[i][2], candles[i-2][3], -1))
        shown = 0
        for i, lo_p, hi_p, direc in reversed(fvgs):
            if not _smc("smc_fvg") or shown >= int(opts.get("smc_max") or 3): break
            filled = any(candles[k][3] <= lo_p if direc > 0 else candles[k][2] >= hi_p
                         for k in range(i+2, n))
            if filled: continue
            col = (38,198,218) if direc > 0 else (255,138,101)
            od.rectangle([X(i), y(hi_p), right, y(lo_p)], fill=col+(_op("smc_fvg_opacity", 15),),
                         outline=col+(_op("smc_fvg_opacity", 55),), width=1)
            _slabel(X(i)+6, (y(hi_p)+y(lo_p))/2, "FVG", col)
            shown += 1
        # equal highs/lows liquidity
        for swings, direc, name in (((sh, 1, "EQH"), (sl, -1, "EQL")) if _smc("smc_eq") else []):
            done = 0
            for a in range(len(swings)):
                for bb2 in range(a+1, len(swings)):
                    pa = candles[swings[a]][2 if direc>0 else 3]
                    pb = candles[swings[bb2]][2 if direc>0 else 3]
                    if pa and abs(pa-pb)/pa < 0.0008 and swings[bb2]-swings[a] > 4:
                        for x in range(int(X(swings[a])), int(X(swings[bb2])), 8):
                            od.line([(x, y(pa)), (x+4, y(pa))], fill=(255,193,7,_op("smc_eq_opacity", 85)), width=2)
                        _slabel(X(swings[bb2])+6, y(pa), name, (255,193,7))
                        done += 1
                        break
                if done >= 1: break
        # premium / discount of last 50
        win = candles[-50:] if _smc("smc_premium", False) else []
        rhi, rlo = (max(c[2] for c in win), min(c[3] for c in win)) if win else (0, 0)
        mid = (rhi + rlo) / 2
        for x in (range(left, right, 14) if win else []):
            od.line([(x, y(mid)), (x+8, y(mid))], fill=(150,175,160,_op("smc_premium_opacity", 70)), width=1)
        if win and _smc("smc_labels"):
            od.text((left+6, y(rhi)+8), "Premium", font=font(15, True), fill=(233,30,99,_op("smc_labels_opacity", 90)))
            od.text((left+6, y(rlo)-26), "Discount", font=font(15, True), fill=(46,230,107,_op("smc_labels_opacity", 90)))
        img.paste(_Im.alpha_composite(img.convert("RGBA"), ov).convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
    for i, (ts, o, h, l, c, v) in enumerate(candles):
        x = left + step * (i + 0.5)
        if dark:
            col = (38, 198, 218) if c >= o else (233, 30, 99); bord = col
        else:
            col = (77,182,172) if c >= o else (239,83,80)
            bord = (0,121,107) if c >= o else (211,47,47)
        d.line([(x, y(h)), (x, y(l))], fill=bord, width=2)
        y1, y2 = y(max(o, c)), y(min(o, c))
        d.rectangle([x - body_w / 2, y1, x + body_w / 2, max(y2, y1 + 2)], fill=col, outline=bord, width=2)
    if kind == "line":
        pts = [(left + step * (i + 0.5), y(c[4])) for i, c in enumerate(candles)]
        d.line(pts, fill=accent, width=3)
    if "ema" in indicators:
        for period, col in ((20, (255, 193, 7)), (50, (66, 165, 245))):
            pts = [(left + step * (i + 0.5), y(v))
                   for i, v in enumerate(_ema(closes, period))]
            d.line(pts, fill=col, width=2)
        d.text((left, top - 36*s), "EMA20", font=font(18, True), fill=(255, 193, 7))
        d.text((left + 115*s, top - 36*s), "EMA50", font=font(18, True),
               fill=(66, 165, 245))
    if "bb" in indicators:
        import statistics as _st
        upper, lower = [], []
        for i in range(len(closes)):
            win = closes[max(0, i - 19):i + 1]
            mid = sum(win) / len(win)
            sd = _st.pstdev(win) if len(win) > 1 else 0
            upper.append(mid + 2 * sd); lower.append(mid - 2 * sd)
        for series in (upper, lower):
            pts = [(left + step * (i + 0.5), y(v)) for i, v in enumerate(series)]
            d.line(pts, fill=(255, 138, 101), width=2)
        d.text((left + 230*s, top - 36*s), "BB", font=font(18, True),
               fill=(255, 138, 101))
    if "vwap" in indicators:
        pts = [(left + step * (i + 0.5), y(v))
               for i, v in enumerate(_vwap(candles))]
        d.line(pts, fill=(255, 213, 79), width=2)
        d.text((left + 560*s, top - 36*s), "VWAP", font=font(18, True),
               fill=(255, 213, 79))
    if "supertrend" in indicators:
        pts = [(left + step * (i + 0.5), y(v))
               for i, v in enumerate(_supertrend(candles))]
        d.line(pts, fill=(46, 230, 107), width=2)
        d.text((left + 660*s, top - 36*s), "SUPERTREND", font=font(18, True),
               fill=(46, 230, 107))
    if "fib" in indicators:
        # auto fibonacci, Nishant's levels: 0, 0.5, 0.62, 0.705, 0.79,
        # 0.886, 1, 1.1 on the last big swing (last 60 candles)
        # smart swing: last real leg from fractal swings, not the
        # oldest biggest high/low in the window
        base = max(0, len(candles) - 80)
        win = candles[base:]
        pts = []
        for i in range(2, len(win) - 2):
            if win[i][2] == max(c[2] for c in win[i-2:i+3]):
                pts.append((i, win[i][2], 1))
            if win[i][3] == min(c[3] for c in win[i-2:i+3]):
                pts.append((i, win[i][3], -1))
        pts.sort()
        # keep alternating extremes, merging same-side runs
        swings = []
        for pt in pts:
            if swings and swings[-1][2] == pt[2]:
                if (pt[2] > 0 and pt[1] > swings[-1][1]) or \
                   (pt[2] < 0 and pt[1] < swings[-1][1]):
                    swings[-1] = pt
            else:
                swings.append(pt)
        legs = [(swings[i], swings[i+1]) for i in range(len(swings) - 1)]
        if legs:
            biggest = max(abs(b[1] - a[1]) for a, b in legs) or 1
            good = [(a, b) for a, b in legs
                    if abs(b[1] - a[1]) >= biggest * 0.35]
            a, b = (good or legs)[-1]
            hi_p, lo_p = max(a[1], b[1]), min(a[1], b[1])
            up = b[1] > a[1]
            x0 = left + step * (base + a[0] + 0.5)
        else:
            win = candles[-60:]
            hi_i = max(range(len(win)), key=lambda i: win[i][2])
            lo_i = min(range(len(win)), key=lambda i: win[i][3])
            hi_p, lo_p = win[hi_i][2], win[lo_i][3]
            up = hi_i > lo_i
            x0 = left + step * (len(candles) - len(win) + min(hi_i, lo_i) + 0.5)
        grey = (150, 160, 175)
        try:
            nums = [float(x) for x in str(opts.get("fib_levels") or
                    "0,0.5,0.62,0.705,0.79,0.886,1,1.1").replace(" ", ",").split(",") if x.strip()]
            nums = [n for n in nums if -1 <= n <= 2][:12] or [0, 0.5, 0.62, 0.705, 0.79, 0.886, 1, 1.1]
        except Exception:
            nums = [0, 0.5, 0.62, 0.705, 0.79, 0.886, 1, 1.1]
        def _fib_col(r):
            if r == 0: return (0, 191, 165)
            if r > 1: return (255, 23, 68)
            if 0.6 <= r <= 0.8: return (41, 121, 255)
            return grey
        levels = [(r, _fib_col(r)) for r in nums]
        for r, col in levels:
            price = hi_p - (hi_p-lo_p)*r if up else lo_p + (hi_p-lo_p)*r
            yy = y(price)
            x1 = left + step * (len(candles) - 0.5)
            d.line([(x0, yy), (x1, yy)], fill=col, width=2)
            label = f"{r:g} ({fmt_price(price)})"
            d.text((x1 + 8, yy), label, font=font(18), fill=col,
                   anchor="lm")
        d.text((left + 830*s, top - 36*s), "FIB", font=font(18, True),
               fill=(41, 121, 255))

    if _news_items:
        _cx, _cy = left, top + 10*s
        _cw = max(d.textlength(t, font=font(16, True))
                  for t, c in _news_items) + 56*s
        _ch = (38 + 24 * len(_news_items)) * s
        d.rounded_rectangle([_cx, _cy, _cx + _cw, _cy + _ch],
                            radius=14*s,
                            fill=(23, 29, 46) if dark else (255, 255, 255),
                            outline=(37, 46, 71) if dark else (220, 226, 235),
                            width=max(1, round(2*s)))
        d.text((_cx + 16*s, _cy + 18*s), "NEWS TODAY",
               font=font(13, True), fill=(152, 163, 179), anchor="lm")
        for _i, (_t, _c) in enumerate(_news_items):
            _iy = _cy + (44 + _i * 24) * s
            d.ellipse([_cx + 16*s, _iy - 5*s, _cx + 26*s, _iy + 5*s], fill=_c)
            d.text((_cx + 36*s, _iy), _t, font=font(16, True),
                   fill=(237, 241, 245) if dark else (23, 32, 48),
                   anchor="lm")

    _plan_draw = []
    for _price, _label, _col in (opts.get("plan_levels") or []):
        try:
            _plan_draw.append((y(float(_price)), _price, _label, _col))
        except Exception:
            continue
    _plan_draw.sort()
    _last_label_y = -999
    for yy, _price, _label, _col in _plan_draw:
        # Trade plan lines: zone, SL, TP, user level. Labels never
        # overlap: close levels stagger their label down.
        x1 = left + step * (len(candles) - 0.5)
        d.line([(left, yy), (x1, yy)], fill=_col, width=2)
        label_y = max(yy, _last_label_y + 24 * s)
        _last_label_y = label_y
        if abs(label_y - yy) > 2:
            d.line([(x1 + 4, yy), (x1 + 4, label_y)], fill=_col, width=1)
        d.text((x1 + 8, label_y), f"{_label} {fmt_price(float(_price))}",
               font=font(18, True), fill=_col, anchor="lm")

    if "bosob" in indicators:
        from bos_ob import bos_ob_events
        from PIL import Image as _Im2
        _ov = _Im2.new("RGBA", (W, H), (0, 0, 0, 0))
        _od = ImageDraw.Draw(_ov)
        def _X(i): return left + step * (i + 0.5)
        _breaks, _boxes = bos_ob_events(candles)
        _cols = {"Bu-OB": (76,175,80), "Be-OB": (244,67,54),
                 "Bu-BB": (76,175,80), "Bu-MB": (76,175,80),
                 "Be-BB": (244,67,54), "Be-MB": (244,67,54)}
        for _name, _dir, _idx, _top, _bot, _spawn, _end in _boxes[-8:]:
            _col = _cols[_name]
            _x1 = _X(_end + 15) if _end >= len(candles) - 1 else _X(_end)  # live zone runs into the empty right space
            _od.rectangle([_X(_idx), y(_top), _x1, y(_bot)],
                          fill=_col + (51,), outline=_col + (200,), width=1)
            _od.text((_x1 - 6, (y(_top) + y(_bot)) / 2), _name,
                     font=font(15, True), fill=_col + (255,), anchor="rm")
        for _kind, _dir, _pi, _price, _bi in _breaks[-6:]:
            if _kind == "BOS":
                _col = (76,175,80) if _dir > 0 else (244,67,54)
            else:
                _col = (38,198,218) if _dir > 0 else (255,145,0)
            _od.line([(_X(_pi), y(_price)), (_X(_bi), y(_price))],
                     fill=_col + (220,), width=2)
            _od.text(((_X(_pi) + _X(_bi)) / 2, y(_price) - 14), _kind,
                     font=font(16, True), fill=_col + (255,), anchor="mm")
        img.paste(_Im2.alpha_composite(img.convert("RGBA"), _ov).convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
        d.text((left + 830*s, top - 36*s), "BOS-OB", font=font(18, True),
               fill=(150, 160, 175))
    if "swing" in indicators:
        pts = []
        for i in range(2, len(candles) - 2):
            if candles[i][2] == max(c[2] for c in candles[i-2:i+3]):
                pts.append((i, candles[i][2], 1))
            if candles[i][3] == min(c[3] for c in candles[i-2:i+3]):
                pts.append((i, candles[i][3], -1))
        pts.sort()
        swings = []
        for pt in pts:
            if swings and swings[-1][2] == pt[2]:
                if (pt[2] > 0 and pt[1] > swings[-1][1]) or \
                   (pt[2] < 0 and pt[1] < swings[-1][1]):
                    swings[-1] = pt
            else:
                swings.append(pt)
        # drop tiny swings, keep legs worth naming
        rng = (max(c[2] for c in candles) - min(c[3] for c in candles)) or 1
        swings = [sw for j, sw in enumerate(swings)
                  if j == 0 or abs(sw[1] - swings[j-1][1]) > rng * 0.04]
        def SX(i): return left + step * (i + 0.5)
        if True:
            d.line([(SX(i), y(p)) for i, p, _ in swings],
                   fill=(41, 121, 255), width=2)
        prev = {}
        for i, p, side in swings:
            if side > 0:
                label = "H" if 1 not in prev else "HH" if p > prev[1] else "EQH" if p == prev[1] else "LH"
                col = (46, 230, 107) if label in ("H", "HH") else (255, 193, 7) if label == "EQH" else (255, 138, 101)
                d.text((SX(i), y(p) - 26), label, font=font(19, True),
                       fill=col, anchor="mm")
            else:
                label = "L" if -1 not in prev else "HL" if p > prev[-1] else "EQL" if p == prev[-1] else "LL"
                col = (38, 198, 218) if label in ("L", "HL") else (255, 193, 7) if label == "EQL" else (233, 30, 99)
                d.text((SX(i), y(p) + 26), label, font=font(19, True),
                       fill=col, anchor="mm")
            prev[side] = p
        if True:
            # mark where a swing broke the one before it
            breaks = []
            for j in range(2, len(swings)):
                i, p, side = swings[j]
                pp = swings[j-2][1]
                if (side > 0 and p > pp) or (side < 0 and p < pp):
                    breaks.append((swings[j-2][0], i, pp, side))
            for x0i, i, pp, side in breaks[-3:]:
                col = (255, 183, 77)  # BOS light orange
                x = SX(x0i)
                while x < SX(i) + step * 4:
                    d.line([(x, y(pp)), (min(x + 14, SX(i) + step * 4), y(pp))],
                           fill=col, width=3)
                    x += 24
                d.text(((SX(x0i) + SX(i) + step * 4) / 2, y(pp) - 14), "BOS",
                       font=font(16, True), fill=col, anchor="mm")
        # ICT OB: last opposite candle before the displacement leg that
        # broke structure (BOS). Zone runs right until price mitigates it.
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        labels = []
        obs = []
        seen_ob = set()
        for j in range(2, len(swings)):
            i1, p1, s1 = swings[j]
            pp = swings[j-2][1]
            if not ((s1 > 0 and p1 > pp) or (s1 < 0 and p1 < pp)):
                continue
            i0 = swings[j-1][0]  # leg starts at the swing before the break
            up = s1 > 0
            ob = None
            for i in range(i0, max(i0 - 8, -1), -1):
                o, c = candles[i][1], candles[i][4]
                if (up and c < o) or (not up and c > o):
                    ob = i
                    break
            if ob is None or ob in seen_ob:
                continue
            # accuracy filters: leg must be real displacement, not noise
            if abs(p1 - swings[j-1][1]) < rng * 0.18:
                continue
            seen_ob.add(ob)
            ob_lo, ob_hi = candles[ob][3], candles[ob][2]
            # premium/discount: buy OB only in discount, sell OB only
            # in premium, of the recent dealing range
            _win = candles[max(0, len(candles) - 80):]
            _mid = (max(c[2] for c in _win) + min(c[3] for c in _win)) / 2
            if up and ob_lo > _mid:
                continue
            if not up and ob_hi < _mid:
                continue
            # ICT breaker: OB fails when price closes through the whole
            # zone the other way. Failed bullish OB = bearish breaker,
            # failed bearish OB = bullish breaker.
            broke = None
            for i in range(i1, len(candles)):
                if up and candles[i][4] < ob_lo:
                    broke = i
                    break
                if not up and candles[i][4] > ob_hi:
                    broke = i
                    break
            if broke is not None:
                # breaker zone runs from the break until mitigated again
                end = len(candles) - 1
                for i in range(broke + 1, len(candles)):
                    if candles[i][3] <= ob_hi and candles[i][2] >= ob_lo:
                        end = i
                        break
                obs.append((ob, ob_lo, ob_hi, not up, end, True, broke))
            else:
                end = len(candles) - 1
                for i in range(i1, len(candles)):
                    if candles[i][3] <= ob_hi and candles[i][2] >= ob_lo:
                        end = i
                        break
                obs.append((ob, ob_lo, ob_hi, up, end, False, ob))
        def _rgb(h):
            return tuple(int(h.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        def _zone(key, dflt):
            # bg|bgop|outline|outop|textsize|textcolor|textop|show
            try:
                a = str(opts.get(key) or dflt).split("|")
                if len(a) < 8:  # old hex|op|show
                    a = [a[0], a[1], a[0], "45", "16", a[0], "100",
                         a[2] if len(a) > 2 else "1"]
                return (_rgb(a[0]), max(0, min(100, int(a[1]))) * 255 // 100,
                        _rgb(a[2]), max(0, min(100, int(a[3]))) * 255 // 100,
                        max(8, min(40, int(a[4]))), _rgb(a[5]),
                        max(0, min(100, int(a[6]))) * 255 // 100, a[7] != "0")
            except Exception:
                return _zone(key, dflt) if opts.get(key) else (
                    _rgb("#ffffff"), 13, _rgb("#ffffff"), 115, 16,
                    _rgb("#ffffff"), 255, True)
        _zcfg = {"Bu-OB": _zone("ict_buob", "#2ee66b|5|#2ee66b|45|16|#2ee66b|100|1"),
                 "Be-OB": _zone("ict_beob", "#ff5252|5|#ff5252|45|16|#ff5252|100|1"),
                 "Bu-BB": _zone("ict_bubb", "#00bfa5|5|#00bfa5|45|16|#00bfa5|100|1"),
                 "Be-BB": _zone("ict_bebb", "#ff9100|5|#ff9100|45|16|#ff9100|100|1"),
                 "FVG": _zone("ict_fvg", "#ffffff|6|#ffffff|0|12|#ffffff|100|1")}
        try:
            _extend = max(0, min(60, int(opts.get("ict_extend") or 20)))
        except Exception:
            _extend = 20
        try:
            _zmax = max(1, min(20, int(opts.get("ict_max") or 6)))
        except Exception:
            _zmax = 6
        _zlabels = str(opts.get("ict_labels", 1)) != "0"
        # old unmitigated zones stay, recent ones too, cap for clutter
        _unmit = [it for it in obs if it[4] >= len(candles) - 1]
        _recent = {}
        for item in obs:
            _recent[(item[3], item[5])] = item
        picked = {id(it): it for it in _unmit[-_zmax:]}
        for it in _recent.values():
            picked[id(it)] = it
        for ob, ob_lo, ob_hi, up, end, is_bb, start in picked.values():
            name = ("Bu-BB" if up else "Be-BB") if is_bb else ("Bu-OB" if up else "Be-OB")
            _bg, _zop, _out, _oop, _tsz, _tcol, _top, _zshow = _zcfg[name]
            if not _zshow:
                continue
            zend = len(candles) - 1 + _extend if end >= len(candles) - 1 else end
            od.rectangle([SX(start), y(ob_hi), SX(zend), y(ob_lo)],
                         fill=_bg + (_zop,),
                         outline=_out + (_oop,) if _oop else None, width=1)
            if _zlabels:
                labels.append((SX(zend) - 10, (y(ob_hi)+y(ob_lo))/2,
                               name, _tcol, _tsz, _top))
        # ICT FVG: 3-candle imbalance, zone runs right until filled
        fvgs = []
        for i in range(2, len(candles)):
            if candles[i][3] > candles[i-2][2]:
                gap = (candles[i-2][2], candles[i][3], 1)
            elif candles[i][2] < candles[i-2][3]:
                gap = (candles[i][2], candles[i-2][3], -1)
            else:
                continue
            if gap[1] - gap[0] < rng * 0.008:
                continue
            # ICT valid only: middle candle is displacement, body bigger
            # than the recent average body
            bodies = [abs(c[4] - c[1]) for c in candles[max(0, i-15):i]]
            if bodies and abs(candles[i-1][4] - candles[i-1][1]) < sum(bodies)/len(bodies):
                continue
            end = None  # None = unfilled; a fill on the last candle counts
            for k in range(i + 1, len(candles)):
                if candles[k][3] <= gap[0] if gap[2] > 0 else candles[k][2] >= gap[1]:
                    end = k
                    break
            if end is None:
                fvgs.append((i, gap, len(candles) - 1))
        _bg, _zop, _out, _oop, _tsz, _tcol, _top, _zshow = _zcfg["FVG"]
        for i, (f_lo, f_hi, side), end in (fvgs[-_zmax:] if _zshow else []):
            zend = len(candles) - 1 + _extend
            od.rectangle([SX(i-1), y(f_hi), SX(zend), y(f_lo)],
                         fill=_bg + (_zop,),
                         outline=_out + (_oop,) if _oop else None, width=1)
            if _zlabels:
                labels.append((SX(zend) - 8, (y(f_hi) + y(f_lo)) / 2,
                               "FVG", _tcol, _tsz, _top))
        kz_overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        kd = ImageDraw.Draw(kz_overlay)
        # ICT killzones: box behind candles, name inside the box.
        # Times are New York, editable in dashboard Charts > ICT killzones.
        import datetime as _kdt
        _kz_def = [("kz_asian", "Asian|20:00|00:00|#26c6da|35"),
                   ("kz_london", "London|02:00|05:00|#ab47bc|35"),
                   ("kz_nyam", "NY AM|07:00|10:00|#2ee66b|35"),
                   ("kz_ldnclose", "LDN Close|10:00|12:00|#ffa726|35"),
                   ("kz_nypm", "NY PM|13:30|16:00|#ec407a|35")]
        _kz_labels = []
        def _mins(t):
            h, m = t.split(":"); return int(h) * 60 + int(m)
        for _key, _def in _kz_def:
            try:
                _parts = str(opts.get(_key) or _def).split("|")
                _name, _a, _b, _hex, _op = _parts[:5]
                if len(_parts) > 5 and _parts[5].strip() == "0":
                    continue  # hidden from dashboard
                _col = tuple(int(_hex.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
                _alpha = max(0, min(100, int(_op))) * 255 // 100
                _a, _b = _mins(_a), _mins(_b)
            except Exception:
                continue
            _run = None
            for _i, _c in enumerate(candles + [None]):
                _inside = False
                if _c is not None:
                    _t = _kdt.datetime.fromtimestamp(_c[0], NY_TZ)
                    _m = _t.hour * 60 + _t.minute
                    _inside = _a <= _m < _b if _a < _b else (_m >= _a or _m < _b)
                if _inside and _run is None:
                    _run = _i
                if not _inside and _run is not None:
                    _x0, _x1 = SX(_run), SX(_i - 1) + step
                    _seg = candles[_run:_i]
                    _sh = max(c[2] for c in _seg) if _seg else 0
                    _sl = min(c[3] for c in _seg) if _seg else 0
                    if _seg:
                        _tint = opts.get("kz_tint")
                    _tint = 3 if _tint is None else max(0, min(100, int(_tint)))
                    # per-killzone opacity slider (default 35) scales the
                    # global tint, so both controls do something and the
                    # default look (35 x tint 7) is unchanged
                    kd.rectangle([_x0, y(_sh), _x1, y(_sl)], fill=_col + (int(_alpha * _tint / 35),))
                    if _seg:
                        kd.line([(_x0, y(_sh)), (_x0, y(_sl))], fill=_col + (60,), width=1)
                        kd.line([(_x1, y(_sh)), (_x1, y(_sl))], fill=_col + (60,), width=1)
                    if _seg:
                        for _yy in (y(_sh), y(_sl)):
                            _xx = _x0
                            while _xx < _x1:
                                kd.line([(_xx, _yy), (min(_xx + 8, _x1), _yy)],
                                        fill=_col + (170,), width=1)
                                _xx += 14
                        _kz_labels.append(((_x0 + _x1) / 2, _name.strip(), _col, y(_sh) + 11))
                        labels.append((_x1 - 4, y(_sh) - 9, "H", _col, 13))
                        labels.append((_x1 - 4, y(_sl) + 9, "L", _col, 13))
                    if not (_x1 - _x0 > 34 and str(opts.get("kz_names", 1)) != "0"):
                        _kz_labels.pop()
                    _run = None
        img.paste(Image.alpha_composite(img.convert("RGBA"), kz_overlay)
                  .convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
        # candles over killzones, OB/BB/FVG stay on top of candles
        for i, (ts, o, h, l, c, v) in enumerate(candles):
            x = left + step * (i + 0.5)
            if dark:
                col = (38, 198, 218) if c >= o else (233, 30, 99); bord = col
            else:
                col = (77, 182, 172) if c >= o else (239, 83, 80)
                bord = (0, 121, 107) if c >= o else (211, 47, 47)
            d.line([(x, y(h)), (x, y(l))], fill=bord, width=2)
            y1, y2 = y(max(o, c)), y(min(o, c))
            d.rectangle([x - body_w / 2, y1, x + body_w / 2,
                         max(y2, y1 + 2)], fill=col, outline=bord, width=2)
        img.paste(Image.alpha_composite(img.convert("RGBA"), overlay)
                  .convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
        _lov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        _ld = ImageDraw.Draw(_lov)
        for _lab in labels:
            lx, ly, text, col, fsz = _lab[:5]
            _la = _lab[5] if len(_lab) > 5 else 255
            _ld.text((lx, ly), text, font=font(fsz, True),
                     fill=col + (_la,), anchor="rm")
        img.paste(Image.alpha_composite(img.convert("RGBA"), _lov)
                  .convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
        for _lx, _name, _col, _ly in _kz_labels:
            d.text((_lx, _ly), _name, font=font(13, True), fill=_col, anchor="mm")
        d.text((left + 830*s, top - 36*s), "ICT", font=font(18, True),
               fill=(150, 160, 175))
    panel_y = bottom + 10*s
    if "volume" in indicators:
        vmax = max((c[5] for c in candles), default=0) or 1
        vtop, vbot = panel_y, panel_y + 72*s
        panel_y = vbot + 14*s
        for i, c in enumerate(candles):
            x = left + step * (i + 0.5)
            vh = c[5] / vmax * (vbot - vtop)
            col = (38, 198, 218) if c[4] >= c[1] else (233, 30, 99)
            d.rectangle([x - body_w / 2, vbot - vh, x + body_w / 2, vbot], fill=col)
        d.text((left, vtop - 2), "VOL", font=font(16, True),
               fill=(150, 175, 160) if dark else (90, 110, 100))
    if "rsi" in indicators:
        rtop, rbot = panel_y, panel_y + 72*s
        panel_y = rbot + 14*s
        rsi = _rsi(closes)
        for level in (30, 50, 70):
            yy = rbot - level / 100 * (rbot - rtop)
            d.line([(left, yy), (right, yy)],
                   fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
            d.text((right + 10*s, yy), str(level), font=font(20),
                   fill=(150, 175, 160) if dark else (90, 110, 100), anchor="lm")
        pts = [(left + step * (i + 0.5), rbot - v / 100 * (rbot - rtop))
               for i, v in enumerate(rsi)]
        d.line(pts, fill=(186, 104, 255), width=2)
        d.text((left, rtop - 2), f"RSI {rsi[-1]:.0f}", font=font(16, True),
               fill=(186, 104, 255))
    if "macd" in indicators:
        fast, slow = _ema(closes, 12), _ema(closes, 26)
        macd = [f - sl for f, sl in zip(fast, slow)]
        signal = _ema(macd, 9)
        hist = [m - sg for m, sg in zip(macd, signal)]
        mtop, mbot = panel_y, panel_y + 72*s
        peak = max(max(abs(v) for v in macd), max(abs(v) for v in hist), 1e-9)
        zero = (mtop + mbot) / 2
        def my(v):
            return zero - v / peak * (mbot - mtop) / 2
        d.line([(left, zero), (right, zero)],
               fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
        for i, hv in enumerate(hist):
            x = left + step * (i + 0.5)
            col = (38, 198, 218) if hv >= 0 else (233, 30, 99)
            d.rectangle([x - body_w / 2, min(zero, my(hv)),
                         x + body_w / 2, max(zero, my(hv))], fill=col)
        for series, col in ((macd, (66, 165, 245)), (signal, (255, 138, 101))):
            pts = [(left + step * (i + 0.5), my(v)) for i, v in enumerate(series)]
            d.line(pts, fill=col, width=2)
        panel_y = mbot + 14*s  # stoch panel sits below, not on top
        d.text((left, mtop - 2), "MACD", font=font(16, True),
               fill=(66, 165, 245))
    if "stoch" in indicators:
        stop_, sbot = panel_y, panel_y + 72*s
        stoch = _stoch(candles)
        for level in (20, 50, 80):
            yy = sbot - level / 100 * (sbot - stop_)
            d.line([(left, yy), (right, yy)],
                   fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
        pts = [(left + step * (i + 0.5), sbot - v / 100 * (sbot - stop_))
               for i, v in enumerate(stoch)]
        d.line(pts, fill=(255, 213, 79), width=2)
        d.text((left + 8, stop_ + 4), f"STOCH {stoch[-1]:.0f}", font=font(16, True),
               fill=(255, 213, 79))
    # dotted last-price line + tag, inset from right edge
    for x in range(left, right, 10):
        d.line([(x, y(last)), (x + 6, y(last))], fill=accent, width=3)
    tag = f"{fmt_price(last)}"
    tw = d.textlength(tag, font=font(16, True)) + 16*s
    d.rounded_rectangle([right + 8*s, y(last) - 17*s, right + 8*s + tw, y(last) + 17*s],
                        radius=max(1, round(5*s)), fill=accent)
    d.text((right + 8*s + tw / 2, y(last)), tag, font=font(16, True),
           fill=(10, 14, 20), anchor="mm")
    # bottom time axis, New York time
    import datetime as _dt
    ist = NY_TZ
    fmt = "%d %b" if tf in ("1d", "1w") else "%d %b %H:%M"  # date+time: bare times jumped 09->21->10 across days, no sense
    ticks = 8
    _label_end = 0
    for k in range(ticks):
        i = int(k * (len(candles) - 1) / (ticks - 1))
        x = left + step * (i + 0.5)
        # vertical grid is drawn with the horizontal grid, behind candles
        label = _dt.datetime.fromtimestamp(candles[i][0], ist).strftime(fmt)
        _half = d.textlength(label, font=font(19)) / 2
        lx = min(max(x, _half + 4), W - _half - 4)  # keep labels inside chart
        if lx - _half < _label_end + 8:
            continue  # would overlap the previous label
        _label_end = lx + _half
        d.text((lx, H - 26*s), label, font=font(19),
               fill=(150, 175, 160) if dark else (90, 110, 100), anchor="mm")
    if not opts.get("_wh") and img.size != _out_sz:
        # Supersampling finish. Never upscale here: the old wide/4K
        # path resized 2560px up to 5120px, which only made pixels.
        img = img.resize(_out_sz, Image.LANCZOS)
    buf = _io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


async def _fetch_main(display, source, symbol, tf, count):
    """Candles from the main feeds in order. (candles, source name)"""
    candles, src_name = [], ""

    def keep(candidate, name):
        # A later feed with fewer candles never overwrites an earlier
        # partial result (4 good candles beat 3 from the next feed).
        nonlocal candles, src_name
        if len(candidate) > len(candles):
            candles, src_name = candidate, name

    # TwelveData forex wicks are freakish vs FX_IDC/Alpha (huge spikes,
    # Nishant caught it). Yahoo forex candles are clean: use Yahoo first
    # for currency pairs, TwelveData stays for gold/silver/oil.
    is_forex = len(display) == 6 and display[:3] in _FOREX_CCYS and display[3:] in _FOREX_CCYS
    if is_forex or display in _OANDA_SYMBOLS:
        keep(await fetch_oanda(display, tf, count), "OANDA")
    if source == "yahoo" and not is_forex and len(candles) < 5:
        keep(await fetch_twelvedata(display, tf, count), "TwelveData")
    if len(candles) < 5 and display in _INDEX_FUTURES:
        # Broker index CFDs (Capital.com US Tech 100 etc.) run ~23h like
        # futures but price near spot. Spot index alone has no overnight
        # candles, futures alone sit hundreds of points away. Use futures
        # candles shifted by the spot-futures basis: continuous + right price.
        fut = await fetch_candles("yahoo", _INDEX_FUTURES[display], tf, count)
        spot = await fetch_candles("yahoo", symbol, tf, count)
        if len(fut) >= 5 and spot:
            sts, sclose = spot[-1][0], spot[-1][4]
            near = min(fut, key=lambda c: abs(c[0] - sts))
            off = sclose - near[4]
            keep([(c[0], c[1] + off, c[2] + off, c[3] + off,
                   c[4] + off, c[5] if len(c) > 5 else 0) for c in fut],
                 "Yahoo Finance")
    if len(candles) < 5 and source == "kucoin":
        keep(await fetch_binance(symbol, tf, count), "Binance")
    if len(candles) < 5:
        keep(await fetch_candles(source, symbol, tf, count),
             "KuCoin" if source == "kucoin" else "Yahoo Finance")
    if len(candles) < 5 and source == "kucoin":
        keep(await fetch_okx(symbol, tf, count), "OKX")
    if len(candles) < 5 and is_forex:
        keep(await fetch_twelvedata(display, tf, count), "TwelveData")
    if len(candles) < 5 and source == "kucoin":
        keep(await fetch_coinbase(symbol, tf, count), "Coinbase")
    return candles, src_name


async def make_chart(raw_symbol: str, tf: str, indicators="none",
                     style="dark", kind="candles", count=90, grid=True, wide=False, opts=None):
    """Return (display, tf, png_bytes, last_price, change_pct) or None."""
    resolved = resolve_symbol(raw_symbol, loose=True)
    if not resolved:
        return None
    display, source, symbol = resolved
    if tf in TIMEFRAMES:
        candles, src_name = await _fetch_main(display, source, symbol, tf, count)
    else:
        bf = _base_fold(tf)
        if not bf:
            return None
        base, fold = bf
        candles, src_name = await _fetch_main(display, source, symbol, base, count * fold)
        candles = _fold(sorted(candles, key=lambda c: c[0]), fold)[-count:]
    if len(candles) < 5:
        return None
    # TwelveData order flipped the EURUSD chart mirror-image (time ran
    # right-to-left, AJ/Nishant caught it vs Alpha). Always sort by time,
    # and clamp freak bad-tick wicks that squash the whole scale.
    candles = sorted(candles, key=lambda c: c[0])
    ranges = sorted(c[2] - c[3] for c in candles)
    med = ranges[len(ranges) // 2] or 0
    if med:
        clean = []
        for c in candles:
            hi, lo = c[2], c[3]
            if hi - lo > 8 * med and abs(c[4] - c[1]) < 2 * med:
                hi = min(hi, max(c[1], c[4]) + 2 * med)
                lo = max(lo, min(c[1], c[4]) - 2 * med)
            clean.append((c[0], c[1], hi, lo, c[4],
                          c[5] if len(c) > 5 else 0))
        candles = clean
    png = render_chart_png(display, tf, candles, indicators, style, kind, grid, src_name, wide, opts)
    last, first = candles[-1][4], candles[0][1]
    change = (last - first) / first * 100 if first else 0.0
    return display, tf, png, last, change




async def last_price(raw_symbol: str):
    """Latest close for price alerts, same feeds as charts."""
    made = await make_chart(raw_symbol, "1m", count=5)
    return made[3] if made else None


async def _candles_for(raw_symbol: str, tf: str, count=120):
    """(display, candles) via the same main feeds as make_chart, so
    compare never routes forex through TwelveData first or skips the
    index-futures basis / OKX / Coinbase fallbacks."""
    resolved = resolve_symbol(raw_symbol, loose=True)
    if not resolved:
        return None, []
    display, source, symbol = resolved
    if tf not in TIMEFRAMES:
        bf = _base_fold(tf)
        if not bf:
            return display, []
        base, fold = bf
        _, candles = await _candles_for(raw_symbol, base, count * fold)
        return display, _fold(candles, fold)[-count:]
    candles, _src = await _fetch_main(display, source, symbol, tf, count)
    return display, sorted(candles, key=lambda c: c[0])


def render_compare_png(name_a, candles_a, name_b, candles_b, tf, opts=None) -> bytes:
    """Two symbols, one chart, both lines as % change from the start."""
    from PIL import Image, ImageDraw
    (W, H), out_sz = _quality_sizes(opts)
    s = W / 1920
    img = Image.new("RGB", (W, H), (17, 21, 33))
    d = ImageDraw.Draw(img)
    def font(size, bold=False):
        return chart_font(max(1, round(size * s)), bold)
    # Align on common timestamps: index alignment compares different
    # times when one feed starts later or has gaps, and each line's
    # 0% must be the same moment.
    by_ts = [{c[0]: c[4] for c in candles} for candles in (candles_a, candles_b)]
    common = sorted(set(by_ts[0]) & set(by_ts[1]))
    if len(common) >= 2:
        aligned = [[by_ts[i][ts] for ts in common] for i in (0, 1)]
    else:
        aligned = [[c[4] for c in candles] for candles in (candles_a, candles_b)]
    series = [[(v - vals[0]) / vals[0] * 100 if vals[0] else 0.0
               for v in vals] for vals in aligned]
    hi = max(max(v) for v in series); lo = min(min(v) for v in series)
    pad = (hi - lo) * 0.1 or 0.1
    hi, lo = hi + pad, lo - pad
    left, right, top, bottom = 24*s, W - 140*s, 130*s, H - 70*s
    def y(v):
        return top + (hi - v) / (hi - lo) * (bottom - top)
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        d.line([(left, y(v)), (right, y(v))], fill=(38, 46, 66),
               width=max(1, round(s)))
        d.text((right + 12*s, y(v)), f"{v:+.2f}%", font=font(20),
               fill=(150, 175, 160), anchor="lm")
    d.line([(left, y(0)), (right, y(0))], fill=(90, 100, 130),
           width=max(1, round(2*s)))
    d.text((24*s, 16*s), f"{name_a} vs {name_b}  {tf}", font=font(25, True),
           fill=(240, 248, 243))
    for (name, vals), col, x in zip(((name_a, series[0]), (name_b, series[1])),
                                 ((255, 193, 7), (38, 198, 218)), (24, 360)):
        d.text((x*s, 58*s), f"{name} {vals[-1]:+.2f}%", font=font(21, True), fill=col)
        pts = [(left + i * (right - left) / max(len(vals) - 1, 1), y(v))
               for i, v in enumerate(vals)]
        d.line(pts, fill=col, width=max(1, round(3*s)), joint="curve")
    d.text((24*s, H - 44*s), "both lines = % change from chart start",
           font=font(18), fill=(150, 175, 160))
    if img.size != out_sz:
        img = img.resize(out_sz, Image.LANCZOS)
    buf = _io.BytesIO(); img.save(buf, "PNG", optimize=True)
    return buf.getvalue()

async def make_compare(raw_a: str, raw_b: str, tf: str, opts=None):
    name_a, candles_a = await _candles_for(raw_a, tf)
    name_b, candles_b = await _candles_for(raw_b, tf)
    if len(candles_a) < 5 or len(candles_b) < 5:
        return None
    return name_a, name_b, render_compare_png(name_a, candles_a, name_b, candles_b, tf, opts)


async def make_grid(raw_symbols, tf: str, opts=None):
    """Up to 6 charts in one image. Items can be (symbol, tf) pairs
    for one symbol across timeframes, or plain symbols at one tf."""
    from PIL import Image
    items = raw_symbols[:6]
    cols = 3 if len(items) > 4 else 2
    rows = (len(items) + cols - 1) // cols
    # Old base layout was 1920x1080. Quality scales the delivered
    # grid, and each cell is rendered 1.5x its delivered size for
    # Sharp/Max, then Lanczos-downscaled into place. Fast is direct.
    _render_sz, (out_w, out_h) = _quality_sizes(opts)
    cell_w, cell_h = out_w // cols, out_h // rows
    base_cell_w = 1920 // cols
    render_scale = 1 if _chart_quality(opts) == "fast" else 1.5
    render_cell = (round(cell_w * render_scale),
                   round(cell_h * render_scale))
    cell_opts = dict(opts or {}, _wh=render_cell, _clean=True,
                     _clean_base_w=base_cell_w)
    made = []
    for idx, raw in enumerate(items):
        symbol, item_tf = raw if isinstance(raw, tuple) else (raw, tf)
        # broker name once, on the first chart only
        opts_i = cell_opts if idx == 0 else dict(cell_opts, _no_broker=True)
        chart = await make_chart(symbol, item_tf, count=90, opts=opts_i)
        if chart:
            made.append(chart)
    if len(made) < 2:
        return None
    # Layout from the requested count, not the survivors: resizing a
    # chart rendered for a 3-col cell into a 2-col cell distorted it
    # whenever one symbol failed.
    grid = Image.new("RGB", (out_w, out_h), (17, 21, 33))
    gap = max(2, round(2 * out_w / 1920))
    for idx, chart in enumerate(made):
        im = Image.open(_io.BytesIO(chart[2]))
        target = (cell_w - gap * 2, cell_h - gap * 2)
        if im.size != target:
            im = im.resize(target, Image.LANCZOS)
        grid.paste(im, ((idx % cols) * cell_w + gap,
                        (idx // cols) * cell_h + gap))
    buf = _io.BytesIO(); grid.save(buf, "PNG", optimize=True)
    return [f"{c[0]} {c[1]}" for c in made], buf.getvalue()
