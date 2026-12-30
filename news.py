"""Economic calendar and the New York market clock."""

import datetime as _dt

import aiohttp

from config import NY_TZ

_CAL_CACHE = {"at": 0, "events": []}

async def fetch_calendar(session, force=False):
    import time as _time
    if not force and _time.time() - _CAL_CACHE["at"] < 3600 and _CAL_CACHE["events"]:
        return _CAL_CACHE["events"]
    try:
        async with session.get(
                "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                timeout=aiohttp.ClientTimeout(total=15)) as resp:
            events = await resp.json(content_type=None)
        if not isinstance(events, list) or not events:
            raise ValueError("empty calendar feed")
    except Exception:
        try:
            # Backup feed, same calendar via PipAtlas cache, no key.
            async with session.get(
                    "https://pipatlas.com/api/calendar",
                    timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json(content_type=None)
            raw = data.get("events") if isinstance(data, dict) else None
            events = [{"title": e.get("name", ""),
                       "country": e.get("currency", ""),
                       "date": e.get("date", ""),
                       "impact": e.get("impact", ""),
                       "forecast": e.get("forecast", ""),
                       "previous": e.get("previous", ""),
                       "actual": e.get("actual") or e.get("actualValue") or ""}
                      for e in (raw or []) if isinstance(e, dict)]
            if not events:
                raise ValueError("empty backup calendar feed")
        except Exception:
            # Both feeds down: stale cache beats an error, and an
            # empty calendar beats crashing the caller.
            return _CAL_CACHE["events"]
    _CAL_CACHE.update(at=_time.time(), events=events)
    return events

def format_calendar(events, now=None):
    ny = NY_TZ
    now = now or _dt.datetime.now(ny)
    if now.tzinfo is None:
        now = now.replace(tzinfo=ny)
    today = now.date()
    rows = []
    for e in events or []:
        if not isinstance(e, dict):
            continue
        try:
            when = _dt.datetime.fromisoformat(
                str(e["date"]).replace("Z", "+00:00"))
            if when.tzinfo is None:
                # Feed dates without an offset are UTC. astimezone() on a
                # naive value would silently use the host's local zone.
                when = when.replace(tzinfo=_dt.timezone.utc)
            when = when.astimezone(ny)
        except Exception:
            continue
        if when.date() != today or e.get("impact") not in ("High", "Medium"):
            continue
        dot = "🔴" if e["impact"] == "High" else "🟠"
        extra = ""
        if e.get("forecast") or e.get("previous"):
            extra = f" (F {e.get('forecast') or '-'} · P {e.get('previous') or '-'})"
        rows.append((when, f"{dot} {when:%H:%M} {e.get('country','')} {e.get('title','')}{extra}"))
    rows.sort(key=lambda r: r[0])
    head = f"**Economic calendar · {today:%a %d %b} · New York {now:%Z}**"
    if not rows:
        return head + "\nNo high or medium impact events today. Quiet market, enjoy it while it lasts."
    return head + "\n" + "\n".join(r[1] for r in rows[:15]) + \
        "\nRed is high impact. Size down around it, trust me bro."



HOLIDAYS = {(12, 25): "Christmas", (1, 1): "New Year"}

def forex_open_at(ny) -> bool:
    """NY local time in, forex open or not out. Fri 5pm to Sun 5pm NY
    closed, Christmas and New Year closed. NY_TZ handles EST/EDT."""
    if (ny.month, ny.day) in HOLIDAYS:
        return False
    wd, mins = ny.weekday(), ny.hour * 60 + ny.minute  # Mon=0 .. Sun=6
    return not (wd == 5 or (wd == 6 and mins < 17 * 60)
                or (wd == 4 and mins >= 17 * 60))

def market_status() -> str:
    """Forex/metals/indices close Fri 5pm NY to Sun 5pm NY. Crypto 24/7."""
    import datetime as _dt
    ny = _dt.datetime.now(NY_TZ)
    when = ny.strftime("%a %d %b %H:%M %Z") + " New York"
    if forex_open_at(ny):
        return (f"[market clock: {when}. Forex, gold and indices are OPEN. "
                f"Crypto trades 24/7.] ")
    why = HOLIDAYS.get((ny.month, ny.day))
    closed_for = f"for {why}" if why else "for the weekend, they reopen Sunday 5pm New York"
    return (f"[market clock: {when}. Forex, gold and indices are CLOSED "
            f"{closed_for}. Only crypto trades 24/7. If asked about "
            f"forex/gold/indices now, say market is closed, last price is "
            f"the last close, no live move happening. Never talk like "
            f"forex is moving right now.] ")


# --- Major-news filter for the auto news channel -------------------------
# The channel gets only market-moving trading news. Every RSS item used to
# be posted, so opinion pieces, price predictions, technical-analysis
# filler and coin promos flooded it. Now an item needs a strong trigger
# (central-bank decision, big data release, crash, hack, ETF ruling,
# war/tariff shock...) tied to a traded market, and filler formats are
# vetoed outright.
import re as _re

NEWS_CHANNEL_ID = 784503851209719809
FOREX_CHAT_CHANNEL_ID = 784490845143302175


def news_impact(score):
    """English impact label from news_score: two or more strong
    triggers is High, one strong trigger is Medium."""
    if score >= 6:
        return "High"
    if score >= 3:
        return "Medium"
    return "Low"


IMPACT_WARN_MIN = 15
IMPACT_COLORS = {"High": 0xE5484D, "Medium": 0xFFB74D}
# Banner carries the impact colour; the Discord embed border stays
# neutral so there is no second red/orange line beside the card.
IMPACT_EMBED_COLOR = 0x2B2D31


def impact_banner_png(impact):
    """Design 1 bold banner. High always red, Medium always light orange."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    high = impact == "High"
    color = (229, 72, 77) if high else (255, 183, 77)
    img = Image.new("RGB", (1200, 120), color)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 54)
    except Exception:
        font = ImageFont.load_default()
    left = "HIGH IMPACT" if high else "MEDIUM IMPACT"
    right = f"{IMPACT_WARN_MIN} MIN"
    d.text((36, 30), left, font=font, fill="white" if high else (43, 45, 49))
    w = d.textlength(right, font=font)
    d.text((1200 - 36 - w, 30), right, font=font, fill="white" if high else (43, 45, 49))
    out = io.BytesIO(); img.save(out, "PNG"); return out.getvalue()


def impact_card_png(impact, title, when_text, forecast, previous):
    """Full Design 1 card as one image, Discord embed image sits
    below text so a banner alone would land at the bottom."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    high = impact == "High"
    color = (229, 72, 77) if high else (255, 183, 77)
    img = Image.new("RGB", (1200, 560), (43, 45, 49))
    d = ImageDraw.Draw(img)
    def font(size):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
        except Exception:
            return ImageFont.load_default()
    banner = Image.open(io.BytesIO(impact_banner_png(impact)))
    img.paste(banner.resize((1120, 112)), (40, 30))
    d.text((40, 150), title[:52], font=font(46), fill="white")
    d.text((40, 215), when_text, font=font(36), fill=(200, 205, 215))
    for x, label, val in ((40, "FORECAST", forecast or "-"),
                          (620, "PREVIOUS", previous or "-")):
        d.rounded_rectangle((x, 290, x + 540, 420), 18, fill=(30, 31, 34))
        d.text((x + 28, 308), label, font=font(30), fill=(180, 185, 195))
        d.text((x + 28, 348), str(val)[:18], font=font(52), fill="white")
    d.text((40, 465), "Watch  Gold · EURUSD · GBPUSD",
           font=font(38), fill=color)
    out = io.BytesIO(); img.save(out, "PNG"); return out.getvalue()


def _num(val):
    """'256K' / '0.3%' / '-1.2M' -> float in base units, or None."""
    m = _re.search(r"-?[\d,]+(?:\.\d+)?", str(val or ""))
    if not m:
        return None
    n = float(m.group(0).replace(",", ""))
    suffix = str(val)[m.end():m.end() + 1].upper()
    return n * {"K": 1e3, "M": 1e6, "B": 1e9}.get(suffix, 1)


_INVERSE = ("unemployment", "jobless claims", "claimant count")


def result_verdict(actual, forecast, title=""):
    """BEAT / MISS / IN LINE vs forecast, RESULT if unparseable.
    Unemployment/jobless claims are inverse: higher is a MISS."""
    a, f = _num(actual), _num(forecast)
    if a is None or f is None:
        return "RESULT"
    if a == f:
        return "IN LINE"
    beat = a > f
    if any(k in (title or "").lower() for k in _INVERSE):
        beat = not beat
    return "BEAT" if beat else "MISS"


def _diff_text(actual, forecast):
    a, f = _num(actual), _num(forecast)
    if a is None or f is None:
        return "-"
    d = a - f
    sign = "+" if d > 0 else ""
    raw = str(actual or "")
    if "%" in raw:
        return f"{sign}{d:.1f}%"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(d) >= div:
            v = d / div
            return f"{sign}{v:.0f}{suf}" if v == int(v) else f"{sign}{v:.1f}{suf}"
    return f"{sign}{d:.1f}" if d != int(d) else f"{sign}{int(d)}"


REACTION_SYMBOLS = ("Gold", "EURUSD", "GBPUSD")


def market_reaction_text(before, after):
    """'Gold +0.42% · EURUSD -0.08% · GBPUSD +0.05%' from price
    dicts taken before/after the event. Any symbol missing on
    either side is dropped; nothing usable means the honest
    pending line, never a made-up move."""
    parts = []
    for sym in REACTION_SYMBOLS:
        b = (before or {}).get(sym)
        a = (after or {}).get(sym)
        try:
            b, a = float(b), float(a)
        except (TypeError, ValueError):
            continue
        if b <= 0 or a <= 0:
            continue
        parts.append(f"{sym} {(a - b) / b * 100:+.2f}%")
    if not parts:
        return "Market reaction pending"
    return " · ".join(parts)


def currency_verdict(country, title, actual, forecast):
    """'USD stronger · Gold pressure' style line. Most releases
    beating forecast strengthen the currency; unemployment and
    jobless claims are inverse, higher means weaker. Unparseable
    numbers give an honest pending line."""
    cur = (country or "").strip().upper() or "Currency"
    a, f = _num(actual), _num(forecast)
    if a is None or f is None:
        return f"{cur} verdict pending"
    if a == f:
        return f"{cur} neutral, in line with forecast"
    stronger = a > f
    if any(k in (title or "").lower() for k in _INVERSE):
        stronger = not stronger
    if stronger:
        return f"{cur} stronger" + (" · Gold pressure" if cur == "USD" else "")
    return f"{cur} weaker" + (" · Gold support" if cur == "USD" else "")


def result_card_png(impact, title, actual, forecast, previous,
                    reaction=None, verdict_text=None):
    """Result Design 2 stamp + table. Banner High red / Medium
    light orange always, rotated BEAT/MISS stamp, table rows Actual /
    Forecast / Previous / Difference. No extra coloured line."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    high = impact == "High"
    color = (229, 72, 77) if high else (255, 183, 77)
    verdict = result_verdict(actual, forecast, title)
    vcolor = {"BEAT": (46, 230, 107), "MISS": (229, 72, 77)}.get(
        verdict, (200, 205, 215))
    img = Image.new("RGB", (1200, 1030), (43, 45, 49))
    d = ImageDraw.Draw(img)
    def font(size):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
        except Exception:
            return ImageFont.load_default()
    d.rounded_rectangle((40, 30, 1160, 150), 18, fill=color)
    left = "HIGH IMPACT RESULT" if high else "MEDIUM IMPACT RESULT"
    w = d.textlength(left, font=font(52))
    d.text(((1200 - w) / 2, 62), left, font=font(52), fill="white" if high else (43, 45, 49))
    # Title, two lines max, left room for stamp.
    words, lines, cur = str(title).split(), [], ""
    for word in words:
        if d.textlength(cur + " " + word, font=font(54)) > 700 and cur:
            lines.append(cur); cur = word
        else:
            cur = (cur + " " + word).strip()
    if cur:
        lines.append(cur)
    y = 185
    for line in lines[:2]:
        d.text((40, y), line, font=font(54), fill="white"); y += 68
    # Table rows.
    rows = (("Actual", actual or "pending", vcolor),
            ("Forecast", forecast or "-", "white"),
            ("Previous", previous or "-", "white"),
            ("Difference", _diff_text(actual, forecast), vcolor))
    y = 350
    for label, val, vc in rows:
        d.rounded_rectangle((40, y, 1160, y + 92), 16, fill=(30, 31, 34))
        d.text((76, y + 26), label, font=font(40), fill=(180, 185, 195))
        vw = d.textlength(str(val)[:14], font=font(48))
        d.text((1124 - vw, y + 20), str(val)[:14], font=font(48), fill=vc)
        y += 108
    # What changed line under the table.
    d.rounded_rectangle((40, y, 1160, y + 178), 16, fill=(30, 31, 34))
    d.text((76, y + 16), "WHAT CHANGED", font=font(30),
           fill=(180, 185, 195))
    def fit_font(text, size, max_width=1048):
        while size > 24 and d.textlength(text, font=font(size)) > max_width:
            size -= 2
        return font(size)
    if verdict_text:
        vtext = verdict_text[:58]
        d.text((76, y + 54), vtext, font=fit_font(vtext, 42), fill=color)
    rtext = (reaction or "Market reaction pending")[:58]
    d.text((76, y + 112), rtext, font=fit_font(rtext, 38), fill="white")
    # Rotated stamp over title/table corner.
    stamp = Image.new("RGBA", (520, 180), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sd.rounded_rectangle((8, 8, 512, 172), 28, outline=vcolor + (255,), width=12)
    sw = sd.textlength(verdict, font=font(96))
    sd.text(((520 - sw) / 2, 38), verdict, font=font(96), fill=vcolor + (255,))
    stamp = stamp.rotate(12, expand=True, resample=Image.BICUBIC)
    img.paste(stamp, (640, 165), stamp)
    out = io.BytesIO(); img.save(out, "PNG"); return out.getvalue()


def news_channels(score, category):
    """Where a news card goes. Every major card goes to #news; High
    and Medium impact Forex/Markets cards also go to forex-chat so
    traders see them where they trade. Crypto stays in #news only."""
    channels = [NEWS_CHANNEL_ID]
    if news_impact(score) in ("High", "Medium") and \
            (category or "").strip().lower() in ("forex", "markets"):
        channels.append(FOREX_CHAT_CHANNEL_ID)
    return tuple(channels)

_FILLER = _re.compile(
    r"price prediction|price forecast|technical analysis|analyst (says|predicts|"
    r"warns|expects)|could (reach|hit|soar|surge|fall)|might (reach|hit)|"
    r"top \d+ (altcoins|coins|cryptos|stocks)|best .* to (buy|watch)|coins? to watch|how to|what is|why (is|are|did)|"
    r"explained|opinion|interview|podcast|airdrop|giveaway|meme coin|nft|"
    r"partners? with|partnership|launches? (new|its)|unveils|introduces|"
    r"price analysis|market wrap|weekly (roundup|recap)|daily (roundup|recap)|"
    r"horoscope|celebrity|influencer|sponsored|press release|hike bets|rate bets|\bbets\b|traders eye|eye(s)? fomc|minutes|edges (higher|lower)|stalls|denies|rules out|could show|prepping|fake|to settle|clash over", _re.I)

_STRONG = [
    # central banks and macro data that actually moves forex/gold/indices
    r"\b(fed|federal reserve|fomc|ecb|bank of england|boe|bank of japan|boj|"
    r"rba|rbnz|bank of canada|boc|snb)\b.*\b(cut|cuts|hike|hikes|raise|raises|"
    r"lower|lowers|hold|holds|keeps|decision|rate)\b",
    r"\b(rate (cut|hike|decision)|interest rates? (cut|hike|raised|lowered))\b",
    r"\b(cpi|ppi|pce|nonfarm|non-farm|payrolls|jobs report|unemployment|"
    r"gdp|retail sales|inflation (rate|data|report|rose|fell|cooled|heated)|"
    r"consumer prices|producer prices|ism|pmi)\b",
    r"\b(powell|lagarde|bailey|ueda)\b.*\b(says|signals|warns|hints)\b.*"
    r"\b(rate|cut|hike|inflation|tighten|ease)\b",
    # market shocks
    r"\b(crash|crashes|crashed|plunge|plunges|plunged|tumble|tumbles|"
    r"liquidations?|sell-?off|rout|meltdown)\b",
    r"\b(record high|all-time high|ath|hits? \$[\d,]+|breaks? above \$)\b",
    r"\b(surge|surges|surged|soar|soars|soared|rally|rallies|rallied|jumps?|"
    r"spikes?)\b.*\b(\d+(\.\d+)?%|record)\b",
    r"\b\d+(\.\d+)?%\b.*\b(crash|plunge|drop|fall|surge|jump|rally)\b",
    # crypto events that move the whole market
    r"\b(etf)\b.*\b(approved|approval|rejected|denied|inflows?|outflows?)\b",
    r"\b(approves?|rejects?|denies)\b.*\b(etf)\b",
    r"\b(sec|cftc|regulators?)\b.*\b(approve|approved|reject|ban|bans|charge|"
    r"sue|sues|lawsuit|fine|fines)\b",
    r"\b(hack|hacked|exploit|exploited|breach|stolen|drained)\b",
    r"\b(halts?|pauses?|suspends?)\b.*\b(withdrawals?|trading|deposits?)\b",
    r"\b(bankrupt|bankruptcy|insolv|collapse|collapses|collapsed)\b",
    r"\b(mainnet|upgrade|halving|hard fork)\b.*\b(live|complete|completed|done)\b",
    # geopolitics / commodities shocks
    r"\b(tariff|tariffs|sanctions?|embargo)\b",
    r"\b(war|invasion|missile|airstrike|attack)\b",
    r"\b(opec)\b.*\b(cut|cuts|raise|output|production)\b",
    r"\b(debt ceiling|government shutdown|sovereign default)\b",
    r"\b(earnings)\b.*\b(nvidia|apple|microsoft|amazon|alphabet|meta|tesla)\b",
]
_STRONG_RE = [_re.compile(p, _re.I) for p in _STRONG]

_MARKET = _re.compile(
    r"\b(bitcoin|btc|ethereum|eth|crypto|gold|xauusd|silver|oil|wti|brent|"
    r"dollar|euro|pound|yen|franc|forex|eurusd|gbpusd|usdjpy|nasdaq|s&p|"
    r"dow|stocks?|markets?|treasury|yields?|bonds?|fed|ecb|inflation|"
    r"binance|coinbase|etf|opec|tariffs?|rates?|payrolls?|unemployment|cpi|ppi|gdp|powell|central bank)\b", _re.I)

def news_score(title, summary=""):
    """0 = filler, higher = more market-moving. Title counts most;
    the summary can only add a little, so a clickbait title with a
    strong word buried in the blurb does not sneak through."""
    title = (title or "").strip()
    if not title or not _MARKET.search(title + " " + (summary or "")):
        return 0
    score = 3 * sum(1 for rx in _STRONG_RE if rx.search(title))
    # Small hack/exploit on an unknown platform is not market-moving:
    # it needs a big amount ($50M+) or a top exchange name.
    if score == 3 and _re.search(r"hack|exploit|breach|stolen|drained", title, _re.I):
        big = False
        for m in _re.finditer(
                r"\$\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                r"\s*(billion|million|[MBK])?\b", title, _re.I):
            amount = float(m.group(1).replace(",", ""))
            unit = (m.group(2) or "").lower()
            amount *= {"billion": 1000, "b": 1000, "million": 1,
                       "m": 1, "k": 0.001}.get(unit, 0.000001)
            big = big or amount >= 50  # $50M, in millions
        top = _re.search(r"binance|coinbase|bybit|okx|kraken|bitfinex", title, _re.I)
        if not big and not top:
            return 0
    if _FILLER.search(title):
        # Filler format: only a truly huge event (hack, rate decision,
        # ETF ruling) still gets through.
        huge = _re.search(r"hack|rate (cut|hike|decision)|etf.*(approved|rejected)",
                          title, _re.I)
        return score if huge and score >= 6 else 0
    return score

def is_major_news(title, summary=""):
    return news_score(title, summary) >= 3

_STOP = {"the", "a", "an", "to", "of", "in", "on", "for", "and", "as",
         "at", "by", "with", "is", "are", "after", "amid", "over"}

def _title_words(title):
    return {w for w in _re.findall(r"[a-z0-9]+", (title or "").lower())
            if w not in _STOP and len(w) > 2}

_OPPOSITES = [
    ({"surge", "surges", "surged", "soar", "soars", "soared", "rally",
      "rallies", "rallied", "jump", "jumps", "jumped", "rise", "rises",
      "rose", "gain", "gains", "gained", "climb", "climbs", "climbed",
      "bullish", "higher", "up"},
     {"crash", "crashes", "crashed", "plunge", "plunges", "plunged",
      "tumble", "tumbles", "tumbled", "fall", "falls", "fell", "drop",
      "drops", "dropped", "sink", "sinks", "sank", "bearish", "lower",
      "down", "rout", "selloff"}),
    ({"cut", "cuts", "lower", "lowers", "lowered", "ease", "eases"},
     {"hike", "hikes", "raise", "raises", "raised", "tighten", "tightens"}),
    ({"approve", "approves", "approved", "approval"},
     {"reject", "rejects", "rejected", "deny", "denies", "denied"}),
    ({"beat", "beats", "above"}, {"miss", "misses", "missed", "below"}),
    ({"hold", "holds", "keeps", "pause", "pauses"},
     {"cut", "cuts", "hike", "hikes", "raise", "raises"}),
]


def same_story(title_a, title_b):
    """Same event from two feeds (CoinDesk + Cointelegraph) posts once.
    Opposite headlines share most words ('Bitcoin surges' / 'Bitcoin
    crashes') but are different stories, so they never dedupe."""
    a, b = _title_words(title_a), _title_words(title_b)
    if not a or not b:
        return False
    for side_x, side_y in _OPPOSITES:
        if (a & side_x and b & side_y) or (a & side_y and b & side_x):
            if not ((a & side_x and a & side_y)
                    or (b & side_x and b & side_y)):
                return False
    return len(a & b) / min(len(a), len(b)) >= 0.6


# --- News card image + topic label ------------------------------------
# Feeds hide the cover image in different places: Cointelegraph and
# MarketWatch use media:content, FXStreet only uses <enclosure>, and
# some feeds only put an <img> inside the description HTML. Checking
# media:content alone meant every Forex card posted with no image.

def extract_news_image(item):
    """Cover image URL from an RSS <item>, or None."""
    if item is None:
        return None
    # media:content / media:thumbnail first (largest, typed as image)
    for suffix in ("content", "thumbnail"):
        for el in item.iter():
            if el.tag.endswith("}" + suffix) or el.tag == suffix:
                url = (el.get("url") or "").strip()
                medium = (el.get("medium") or el.get("type") or "").lower()
                if url.startswith("http") and ("image" in medium or not medium):
                    return url
    # <enclosure url=... type="image/..."> (FXStreet)
    for el in item.iter():
        if el.tag.endswith("enclosure"):
            url = (el.get("url") or "").strip()
            kind = (el.get("type") or "").lower()
            if url.startswith("http") and (kind.startswith("image") or not kind):
                return url
    # <img src=...> inside description / content:encoded HTML
    for el in item.iter():
        text = el.text or ""
        m = _re.search(r'<img[^>]+src=["\']([^"\']+)["\']', text, _re.I)
        if m and m.group(1).startswith("http"):
            return m.group(1).strip()
    return None


_TOPICS = [
    (r"\b(bitcoin|btc)\b", "Bitcoin"),
    (r"\b(ethereum|ether|eth)\b", "Ethereum"),
    (r"\b(solana|sol)\b", "Solana"),
    (r"\b(xrp|ripple)\b", "XRP"),
    (r"\b(dogecoin|doge)\b", "Dogecoin"),
    (r"\b(etf)\b", "ETF"),
    (r"\b(hack|hacked|exploit|exploited|breach|stolen|drained)\b",
     "Hack / Security"),
    (r"\b(sec|cftc|regulators?|lawsuit|charges?|sues?)\b",
     "Regulation"),
    (r"\b(gold|xauusd)\b", "Gold"),
    (r"\b(silver|xagusd)\b", "Silver"),
    (r"\b(oil|wti|brent|opec)\b", "Oil"),
    (r"\b(fed|federal reserve|fomc|powell)\b", "Fed / US Rates"),
    (r"\b(ecb|lagarde)\b", "ECB / Euro Rates"),
    (r"\b(bank of england|boe|bailey)\b", "Bank of England"),
    (r"\b(bank of japan|boj|ueda)\b", "Bank of Japan"),
    (r"\b(cpi|inflation|consumer prices|ppi|pce)\b", "Inflation Data"),
    (r"\b(nonfarm|non-farm|payrolls|jobs report|unemployment)\b",
     "US Jobs Data"),
    (r"\b(gdp|retail sales|ism|pmi)\b", "Economic Data"),
    (r"\b(rate (cut|hike|decision)|interest rates?)\b", "Interest Rates"),
    (r"\b(eurusd|euro)\b", "EUR/USD"),
    (r"\b(gbpusd|pound|sterling)\b", "GBP/USD"),
    (r"\b(usdjpy|yen)\b", "USD/JPY"),
    (r"\b(dollar|dxy)\b", "US Dollar"),
    (r"\b(nasdaq|s&p|dow|stocks?|shares|earnings)\b", "Stocks"),
    (r"\b(tariff|tariffs|sanctions?|embargo)\b", "Tariffs / Sanctions"),
    (r"\b(war|invasion|missile|airstrike|attack)\b", "Geopolitics"),
    (r"\b(crash|plunge|liquidations?|sell-?off|meltdown)\b",
     "Market Crash"),
    (r"\b(record high|all-time high|ath)\b", "Record High"),
    (r"\b(crypto|binance|coinbase|bybit|okx|kraken)\b", "Crypto"),
    (r"\b(forex)\b", "Forex"),
]


def news_topic(title, category=""):
    """Short English label saying what the news is about, e.g.
    'Bitcoin', 'Gold', 'Fed / US Rates'. Falls back to the feed
    category so the card heading is never empty."""
    text = (title or "").lower()
    for pattern, label in _TOPICS:
        if _re.search(pattern, text):
            return label
    return (category or "Markets").strip() or "Markets"


def clean_news_summary(raw, limit=280):
    """Plain-text summary from RSS description HTML, or ''."""
    text = _re.sub(r"<[^>]+>", " ", raw or "")
    text = (text.replace("&amp;", "&").replace("&quot;", '"')
            .replace("&#39;", "'").replace("&nbsp;", " "))
    text = _re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit - 3].rsplit(" ", 1)[0] + "..."
    return text
