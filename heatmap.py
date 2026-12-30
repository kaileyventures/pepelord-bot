"""Heatmap: every OANDA forex pair and every live Binance spot pair.

Pair lists are fetched live, never hard-coded as the source of truth:
- Forex: OANDA account instruments (type CURRENCY/METAL). A pair OANDA
  stops offering drops off the list on the next fetch.
- Crypto: Binance exchangeInfo, only symbols with status TRADING and
  spot trading allowed. Delisted/halted pairs (status BREAK etc.) are
  removed automatically. All quote assets count, A to Z.
Lists are cached 60s so a delist disappears within a minute without
hammering either API. Tiles are paginated, PAGE_SIZE per image, and
forex candles are only fetched for the page being shown.
"""

import asyncio
import io as _io
import os
import time

import aiohttp

from charts import chart_font, fetch_binance, fetch_candles, fetch_oanda
from symbols import fmt_price, is_crypto_symbol, resolve_symbol

PAGE_SIZE = 48          # 8 x 6 tiles, still readable on Discord
_COLS = 8
_CACHE_TTL = 60         # seconds; delisted pairs vanish within a minute
_cache = {}             # key -> (expires_at, value)

# Only used when OANDA cannot be reached (no token / API down). The
# image labels that case, and tiles fall back to Yahoo where possible.
_OANDA_FALLBACK_PAIRS = [
    "AUDCAD", "AUDCHF", "AUDHKD", "AUDJPY", "AUDNZD", "AUDSGD", "AUDUSD",
    "CADCHF", "CADHKD", "CADJPY", "CADSGD", "CHFJPY", "CHFSGD",
    "EURAUD", "EURCAD", "EURCHF", "EURCZK", "EURDKK", "EURGBP", "EURHKD",
    "EURHUF", "EURJPY", "EURNOK", "EURNZD", "EURPLN", "EURSEK", "EURSGD",
    "EURTRY", "EURUSD", "EURZAR",
    "GBPAUD", "GBPCAD", "GBPCHF", "GBPHKD", "GBPJPY", "GBPNZD", "GBPPLN",
    "GBPSGD", "GBPUSD", "GBPZAR", "HKDJPY",
    "NZDCAD", "NZDCHF", "NZDHKD", "NZDJPY", "NZDSGD", "NZDUSD",
    "SGDCHF", "SGDHKD", "SGDJPY", "TRYJPY",
    "USDCAD", "USDCHF", "USDCNH", "USDCZK", "USDDKK", "USDHKD", "USDHUF",
    "USDINR", "USDJPY", "USDMXN", "USDNOK", "USDPLN", "USDSAR", "USDSEK",
    "USDSGD", "USDTHB", "USDTRY", "USDZAR", "ZARJPY",
    "XAGUSD", "XAUUSD",
]
_HEAT_PAIRS = _OANDA_FALLBACK_PAIRS  # back-compat name


def _cached(key):
    hit = _cache.get(key)
    return hit[1] if hit and hit[0] > time.monotonic() else None


def _store(key, value):
    _cache[key] = (time.monotonic() + _CACHE_TTL, value)
    return value


def paginate(items, page, per_page=PAGE_SIZE):
    """(page_items, page, pages). Page is clamped into range."""
    pages = max(1, -(-len(items) // per_page))
    page = min(max(1, int(page or 1)), pages)
    start = (page - 1) * per_page
    return items[start:start + per_page], page, pages


def parse_heatmap_request(text):
    """'heatmap' / 'heatmap crypto 3' / 'heat map forex 2' / 'heatmap 2'
    -> (market, page) or None."""
    words = (text or "").lower().strip(" ?!.").split()
    if not words or words[0] not in ("heatmap", "heat"):
        return None
    if words[0] == "heat":
        if len(words) < 2 or words[1] != "map":
            return None
        words = words[1:]
    market, page = "forex", 1
    for w in words[1:]:
        if w in ("forex", "fx", "crypto"):
            market = "crypto" if w == "crypto" else "forex"
        elif w.isdigit():
            page = int(w)
        else:
            return None
    return market, page


# ---- Binance: all live spot pairs, delisted auto-removed ----

def parse_binance_rows(exchange_info, tickers):
    """Live (TRADING + spot allowed) pairs A to Z with 24h % change.
    Anything delisted or halted is simply not in the list."""
    ticker = {t.get("symbol"): t for t in tickers or []}
    rows = []
    for s in (exchange_info or {}).get("symbols") or []:
        if s.get("status") != "TRADING" or not s.get("isSpotTradingAllowed"):
            continue
        sym = s.get("symbol") or ""
        t = ticker.get(sym) or {}
        try:
            last = float(t["lastPrice"]); pct = float(t["priceChangePercent"])
            if last <= 0:
                raise ValueError
        except Exception:
            rows.append((sym, None, None, "no data"))
        else:
            rows.append((sym, last, pct, "Binance"))
    return sorted(rows)


async def fetch_binance_rows():
    hit = _cached("binance")
    if hit is not None:
        return hit
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(
                "https://data-api.binance.vision/api/v3/exchangeInfo") as r:
            info = await r.json()
        async with session.get(
                "https://data-api.binance.vision/api/v3/ticker/24hr") as r:
            tickers = await r.json()
    rows = parse_binance_rows(info, tickers)
    if not rows:
        raise ValueError("Binance returned no live pairs")
    return _store("binance", rows)


# ---- OANDA: all forex/metal instruments on the account ----

def parse_oanda_pairs(data):
    """Display names (EURUSD) A to Z from account instruments."""
    pairs = []
    for inst in (data or {}).get("instruments") or []:
        if inst.get("type") not in ("CURRENCY", "METAL"):
            continue
        name = (inst.get("name") or "").replace("_", "")
        if name:
            pairs.append(name)
    return sorted(set(pairs))


async def _oanda_get(session, host, token, path):
    async with session.get(host + path, headers={
            "Authorization": f"Bearer {token}"}) as r:
        return await r.json()


async def fetch_oanda_pairs():
    """(pairs A to Z, live?) live=False means static fallback list."""
    hit = _cached("oanda_pairs")
    if hit is not None:
        return hit
    token = os.environ.get("OANDA_API_TOKEN", "").strip()
    if not token:
        return list(_OANDA_FALLBACK_PAIRS), False
    host = os.environ.get(
        "OANDA_HOST", "https://api-fxpractice.oanda.com").strip()
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            account = os.environ.get("OANDA_ACCOUNT_ID", "").strip()
            if not account:
                data = await _oanda_get(session, host, token, "/v3/accounts")
                account = (data.get("accounts") or [{}])[0].get("id", "")
            if not account:
                raise ValueError("no OANDA account")
            data = await _oanda_get(
                session, host, token, f"/v3/accounts/{account}/instruments")
        pairs = parse_oanda_pairs(data)
        if not pairs:
            raise ValueError("OANDA returned no forex instruments")
        return _store("oanda_pairs", (pairs, True))
    except Exception:
        return list(_OANDA_FALLBACK_PAIRS), False


# ---- per-tile candles (forex page, and legacy single-pair use) ----

async def _heat_candles(sym, market=None):
    """(candles, source label). Forex/gold: OANDA first (token stays in
    server env, never shown). Crypto: Binance. Yahoo only as fallback,
    and the label says so, so a tile never claims a feed it did not use."""
    if market == "crypto" or (market is None and is_crypto_symbol(sym)):
        pair = sym[:-3] + "USDT" if sym.endswith("USD") and not sym.endswith("USDT") else sym
        candles = await fetch_binance(pair, "1d", 5)
        if len(candles) >= 2:
            return candles, "Binance"
    else:
        candles = await fetch_oanda(sym, "1d", 5)
        if len(candles) >= 2:
            return candles, "OANDA"
    resolved = resolve_symbol(sym)
    if not resolved:
        return [], "no data"
    _disp, src, code = resolved
    try:
        candles = await fetch_candles(src, code, "1d", 5)
        return (candles, "Yahoo fallback") if len(candles) >= 2 else ([], "no data")
    except Exception:
        return [], "no data"


def _heat_source_line(rows, market="forex"):
    primary = "Binance" if market == "crypto" else "OANDA"
    used = {src for _sym, _last, _pct, src in rows}
    if used <= {"no data"}:
        label = "no data"
    elif primary in used and "Yahoo fallback" in used:
        label = primary + " + Yahoo fallback"
    elif primary in used:
        label = primary
    else:
        label = "Yahoo fallback (" + primary + " unavailable)"
    return f"today % change - {market} {label} - Tradingo x Pepe Lord"


async def _forex_rows(symbols):
    sem = asyncio.Semaphore(8)  # be polite to OANDA, page is 48 calls max

    async def one(sym):
        async with sem:
            try:
                candles, source = await _heat_candles(sym, "forex")
                if len(candles) < 2:
                    return sym, None, None, "no data"
                last, prev = candles[-1][4], candles[-2][4]
                return sym, last, (last - prev) / prev * 100, source
            except Exception:
                return sym, None, None, "no data"
    return await asyncio.gather(*[one(s) for s in symbols])


def render_heatmap(rows, market, page, pages, total, live=True):
    from PIL import Image, ImageDraw
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (17, 21, 33))
    d = ImageDraw.Draw(img)
    font = chart_font
    title = "Crypto heatmap" if market == "crypto" else "Forex heatmap"
    d.text((40, 26), title, font=font(34, True), fill=(240, 248, 243))
    note = "" if live else " - live pair list unavailable, static list"
    d.text((40, 82),
           f"{_heat_source_line(rows, market)} - {total} pairs A-Z, "
           f"page {page}/{pages}{note}",
           font=font(17), fill=(150, 165, 185))
    if pages > 1:
        nxt = page % pages + 1
        d.text((W - 40, 82), f"next: heatmap {market} {nxt}",
               font=font(17), fill=(150, 165, 185), anchor="ra")
    rows_n = -(-len(rows) // _COLS) or 1
    gap, top = 12, 124
    tw = (W - 80 - gap * (_COLS - 1)) // _COLS
    th = (H - top - 32 - gap * (rows_n - 1)) // rows_n
    scale = 8.0 if market == "crypto" else 1.5  # crypto moves are bigger
    for i, (sym, last, pct, source) in enumerate(rows):
        x = 40 + (i % _COLS) * (tw + gap)
        y = top + (i // _COLS) * (th + gap)
        if pct is None:
            fill = (35, 42, 60)
        elif pct >= 0:
            k = min(abs(pct) / scale, 1)
            fill = (int(20 + 30 * k), int(90 + 110 * k), int(60 + 40 * k))
        else:
            k = min(abs(pct) / scale, 1)
            fill = (int(110 + 110 * k), int(35 + 10 * k), int(55 + 20 * k))
        d.rounded_rectangle([x, y, x + tw, y + th], 16, fill=fill)
        d.text((x + 16, y + 12), sym,
               font=font(19 if len(sym) <= 10 else 15, True),
               fill=(255, 255, 255))
        d.text((x + 16, y + th // 2 - 14),
               "no data" if pct is None else f"{pct:+.2f}%",
               font=font(30, True), fill=(255, 255, 255))
        if last is not None:
            d.text((x + 16, y + th - 34), fmt_price(last), font=font(15),
                   fill=(230, 238, 245))
        if source not in ("OANDA", "Binance"):
            d.text((x + tw - 16, y + th - 34), source, font=font(13),
                   fill=(230, 238, 245), anchor="ra")
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


async def make_heatmap(market="forex", page=1):
    """(png, page, pages, total_pairs) for one page of the heatmap."""
    if market == "crypto":
        rows = await fetch_binance_rows()
        page_rows, page, pages = paginate(rows, page)
        return render_heatmap(page_rows, market, page, pages, len(rows)), \
            page, pages, len(rows)
    pairs, live = await fetch_oanda_pairs()
    page_pairs, page, pages = paginate(pairs, page)
    rows = await _forex_rows(page_pairs)
    return render_heatmap(rows, "forex", page, pages, len(pairs), live), \
        page, pages, len(pairs)
