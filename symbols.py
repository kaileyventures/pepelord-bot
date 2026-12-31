"""Pair names: aliases, shorthand, typos. Chart shows broker name."""

import random
import re as _re

TIMEFRAMES = ["1m", "3m", "5m", "10m", "15m", "30m", "45m", "1h", "2h",
              "3h", "4h", "6h", "12h", "1d", "1w", "1mo"]
_KUCOIN_TF = {"1m": "1min", "3m": "3min", "5m": "5min", "15m": "15min",
              "30m": "30min", "1h": "1hour", "2h": "2hour", "4h": "4hour",
              "6h": "6hour", "12h": "12hour", "1d": "1day", "1w": "1week",
              "1mo": "1month"}
# (yahoo interval, range, fold) fold>1: yahoo has no such candle, fold
# smaller ones together (3m from 1m, 45m from 15m, 6h from 1h...)
_YAHOO_TF = {"1m": ("1m", "1d", 1), "3m": ("1m", "2d", 3),
             "5m": ("5m", "5d", 1), "10m": ("5m", "5d", 2),
             "15m": ("15m", "5d", 1), "30m": ("30m", "1mo", 1),
             "45m": ("15m", "1mo", 3), "1h": ("60m", "1mo", 1),
             "2h": ("60m", "3mo", 2), "3h": ("60m", "3mo", 3),
             "4h": ("60m", "3mo", 4), "6h": ("60m", "6mo", 6),
             "12h": ("60m", "1y", 12), "1d": ("1d", "6mo", 1),
             "1w": ("1wk", "2y", 1), "1mo": ("1mo", "10y", 1)}
_YAHOO_SYMBOLS = {"GOLD": "GC=F", "XAUUSD": "GC=F", "XAU": "GC=F",
                  "SILVER": "SI=F", "XAGUSD": "SI=F", "OIL": "CL=F",
                  "USOIL": "CL=F", "WTI": "CL=F", "NAS100": "^NDX", "NAS": "^NDX",
                  "NASDAQ": "^NDX", "US30": "^DJI", "DOW": "^DJI",
                  "SPX": "^GSPC", "SP500": "^GSPC", "US500": "^GSPC",
                  "DXY": "DX-Y.NYB", "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD"}
_INDEX_FUTURES = {"NAS100": "NQ=F", "NASDAQ": "NQ=F", "US30": "YM=F",
                  "DOW": "YM=F", "SPX": "ES=F", "SP500": "ES=F", "US500": "ES=F", "SPX500": "ES=F"}
_CRYPTO = {"BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "LTC", "LINK",
           "DOT", "AVAX", "MATIC", "POL", "SHIB", "PEPE", "TRX", "NEAR",
           "UNI", "ATOM", "FIL", "ARB", "OP", "INJ", "SUI", "APT", "TON"}
_FOREX_CCYS = {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"}
# Trader shorthand: EU is EURUSD, GU is GBPUSD, UJ is USDJPY, and so on
# for every pair. Chart still shows the broker pair name.
_CCY_LETTER = {"E": "EUR", "G": "GBP", "U": "USD", "J": "JPY",
               "A": "AUD", "N": "NZD", "C": "CAD", "F": "CHF"}
# standard base/quote order, so UE also lands on EURUSD
_PAIR_ORDER = ["EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY"]
_ABBREV = {}
for _a, _ca in _CCY_LETTER.items():
    for _b, _cb in _CCY_LETTER.items():
        if _ca != _cb:
            _pair = sorted((_ca, _cb), key=_PAIR_ORDER.index)
            _ABBREV[_a + _b] = _pair[0] + _pair[1]
# a lone currency means against USD: EUR is EURUSD, JPY is USDJPY
for _c in _FOREX_CCYS - {"USD"}:
    _pair = sorted((_c, "USD"), key=_PAIR_ORDER.index)
    _ABBREV[_c] = _pair[0] + _pair[1]


def _exact_symbol(s: str):
    if s in _YAHOO_SYMBOLS:
        # Chart shows the broker pair name, not whatever alias was typed:
        # xau and gold both read XAUUSD on the chart.
        canon = {"GOLD": "XAUUSD", "XAU": "XAUUSD", "SILVER": "XAGUSD",
                 "OIL": "USOIL", "WTI": "USOIL", "NAS": "NAS100",
                 "NASDAQ": "NAS100", "DOW": "US30", "SPX": "SPX500",
                 "SP500": "SPX500", "US500": "SPX500", "XAGUSD": "XAGUSD"}
        return canon.get(s, s), "yahoo", _YAHOO_SYMBOLS[s]
    if s.endswith("USDT") and len(s) > 4:
        return s, "kucoin", s[:-4] + "-USDT"
    if s in _CRYPTO:
        return s + "USDT", "kucoin", s + "-USDT"
    if len(s) == 6 and s[:3] in _FOREX_CCYS and s[3:] in _FOREX_CCYS and s[:3] != s[3:]:
        return s, "yahoo", s + "=X"
    if s in _ABBREV:
        pair = _ABBREV[s]
        return pair, "yahoo", pair + "=X"
    return None


def _one_typo(a: str, b: str) -> bool:
    """One insert, delete, swap or letter change. Nothing wilder, so a
    normal word does not turn into a random pair."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long[i]:
        i += 1
    return short[i:] == long[i + 1:]


# Plain English words one letter away from a symbol. Typing these is
# talking, not asking for a chart.
_NOT_TYPOS = {"GOOD", "SOLD", "HOLD", "COLD", "TOLD", "BOLD", "GOLF", "DOWN", "GOLDEN",
              "WITH", "DON", "WAS", "TOO", "SIDE", "NOW", "CHECK", "CHART",
              "MARKINGS", "DRAWINGS", "YOUR", "JUST", "THAT", "THIS", "WHAT"}


def corrected_symbol(raw: str, loose: bool = False):
    """The symbol the user clearly meant, when they typo'd it. None when
    they typed it right (aliases like gold/xau count as right)."""
    s = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if len(s) == 6 and s[:3] == s[3:] and s[:3] in _FOREX_CCYS:
        return None  # USDUSD is a fake pair, not a typo of USDNZD
    if not s or s in _NOT_TYPOS or _exact_symbol(s):
        return None
    cands = (list(_YAHOO_SYMBOLS) + list(_CRYPTO)
             + [c + "USDT" for c in _CRYPTO]
             + [a + b for a in _FOREX_CCYS for b in _FOREX_CCYS if a != b])
    # People typo every way there is: hammered letters (golddd), wrong
    # vowel (guldd), swapped letters (gbpjyp), missing letter (silvr).
    # Strict mode is for a bare word in chat. Loose mode is when the
    # message already says chart or carries a timeframe, so the intent
    # is clear and two slips are fine.
    def collapse(x):
        return _re.sub(r"(.)\1+", r"\1", x)
    def skeleton(x):
        # consonant bones: guldd and gold both read gld
        return collapse(_re.sub(r"[AEIOU]", "", x))
    def dist(a, b):
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[-1] + 1,
                               prev[j - 1] + (ca != cb)
                               - (1 if i > 1 and j > 1 and ca == b[j - 2]
                                  and a[i - 2] == cb else 0)))
            prev = cur
        return prev[-1]
    def slips(a, b):
        if _one_typo(a, b) or collapse(a) == collapse(b):
            return True
        if loose:
            # No edit-distance guessing: "with" is not WTI, "don't"
            # is not DOW. Only same consonant bones (guldd/gold).
            return len(a) >= 4 and skeleton(a) == skeleton(b) and len(skeleton(a)) >= 3
        return len(a) >= 6 and a[:3] == b[:3] and dist(a, b) <= 2
    hits = [c for c in cands if slips(s, c)]
    if not hits:
        return None
    # Closest first, then longest shared start: guldd lands on GOLD,
    # eurusdd on EURUSD, never some other pair two letters away.
    def score(c):
        n = 0
        while n < min(len(s), len(c)) and s[n] == c[n]:
            n += 1
        usdt = 1 if c.endswith("USDT") and "UST" in s else 0
        return (-dist(s, c), usdt, n, -abs(len(s) - len(c)))
    return max(hits, key=score)


def resolve_symbol(raw: str, loose: bool = False):
    """Return (display, source, source_symbol) or None."""
    s = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if not s:
        return None
    exact = _exact_symbol(s)
    if exact:
        return exact
    fixed = corrected_symbol(s, loose)
    return _exact_symbol(fixed) if fixed else None


def typo_note(raw: str) -> str:
    """One light line when a pair name was typo'd, empty when it was not."""
    fixed = corrected_symbol(raw, loose=True)
    if not fixed:
        return ""
    typed = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    display = _exact_symbol(fixed)[0]
    return random.choice([
        f"close bro, it's {display}, not {typed}.",
        f"spelling took a small loss there. {display} it is.",
        f"fixed that typo before the market could. {display}.",
        f"bold spelling. anyway, {display}.",
    ])


def fmt_price(v) -> str:
    """Chart price label. Tiny crypto prices (PEPE 0.00000381) must
    not come out as 3.81e-06."""
    if v and abs(v) < 0.01:
        for dp in (8, 10, 12, 15, 18):
            out = f"{v:.{dp}f}".rstrip("0")
            if out.strip("-0."):
                return out
        return "0"
    # .5g turns 100000 into 1e+05; expand it back to plain digits
    from decimal import Decimal
    return f"{Decimal(f'{v:.5g}'):,.10f}".rstrip("0").rstrip(".") if v else "0"


def is_crypto_symbol(raw: str) -> bool:
    """Crypto trades 24/7, so it never gets the forex market-closed
    tag. Any USDT pair counts, not just a short list of big coins."""
    r = resolve_symbol(raw)
    if not r:
        return False
    return r[1] == "kucoin" or r[0] in ("BTCUSD", "ETHUSD")


# A trading question is not a chart request, even when it names a pair:
# "so basically we can sell gold from 3588" wants an answer first.
# The chart may ride along after the answer, never instead of it.
_TRADE_QUESTION = _re.compile(
    r"\b(buy|sell|long|short)\s+or\s+(buy|sell|long|short)\b"
    r"|\b(can|could|should|shall|would)\s+(we|i|you|u)\s+"
    r"(buy|sell|long|short|trade|enter|exit|hold|close)\b"
    r"|\b(buy|sell|long|short)\b[^?!.]{0,30}\b(from|at|here|now|entry)\b"
    r"|\b(setup|analysis|analyse|analyze|outlook|bias|bullish|bearish|"
    r"entry|target|stop\s*loss|support|resistance|levels?)\b"
    r"|\b(why|what|which|how|when|explain|describe|think|opinion)\b"
    r"|\b(going|go|will|gonna)\s+(up|down|to\s+the\s+moon)\b"
    r"|\b(sells?|buys?|long|short)\b[^?!.]{0,30}\b(bn|ban|rea|raha|hoga|chalega|valid)\b"
    r"|\b(bn|ban)\s*(rea|raha)\b[^?!.]{0,20}\b(sells?|buys?|long|short)\b"
    r"|\b(pump|dump|crash|moon)\b", _re.I)
# Words that can sit in a bare chart command: "bro send gold 1h pls".
# Anything else makes it a sentence, and sentences get answered.
_CHART_WORDS = {
    "chart", "send", "bhej", "show", "give", "drop", "post", "see",
    "please", "pls", "bro", "me", "the", "of", "for", "want", "need",
    "check", "look", "at", "now", "rn", "today", "price", "timeframe",
    "can", "you", "u", "to", "a", "an", "clean", "no", "without",
    "indicator", "indicators", "monthly", "month", "grid", "vs",
    "compare", "nv", "ng", "nr", "w", "l", "v", "r", "e", "m", "h", "d", "wk", "mo",
    "ema", "rsi", "volume", "macd", "bb", "bollinger", "smc", "ict",
    "vwap", "supertrend", "stoch", "stochastic", "fib", "fibonacci",
    "swing", "zigzag", "bosob", "bos", "ob", "order", "block",
    "min", "mins", "minute", "minutes", "hour", "hours", "hr", "hrs",
    "day", "days", "week", "weeks", "daily", "weekly"}


def is_trading_question(text: str) -> bool:
    """True when the user is asking about a trade, not for a picture.
    A pure chart ask ("can you send gold chart") is not a question."""
    low = (text or "").lower()
    if "chart" in low and not _re.search(
            r"\b(buy|sell|long|short|setup|analysis|analyse|analyze|"
            r"explain|why|bias|bullish|bearish)\b", low):
        return False
    return bool(_TRADE_QUESTION.search(low))


def _parse_chart_request(text: str, sentence_ok: bool = False):
    low = (text or "").lower()
    if "chart" not in low and not _re.search(r"\b(\d+\s*(m|h|d|w|min|mins|minutes?|hours?|hrs?|days?|weeks?)|1mo|monthly|daily|weekly|nv|ng)\b", low):
        # bare symbol like "audusd" also means chart
        if not any(resolve_symbol(tok) for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text)):
            return None
    tf = "1h"
    # 15m, 15min, 15 minutes, 1hour, 2d, 2 days, 2w all count
    m = _re.search(r"\b(\d+)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w)\b", low)
    if _re.search(r"\b(1mo|monthly|month)\b", low):
        tf = "1mo"
    elif m:
        n, u = int(m.group(1)), m.group(2)[0]
        if u in ("d", "w"):
            tf = f"{n}{u}" if 1 <= n <= 30 else "1d" if u == "d" else "1w"
        else:
            mins = n if u == "m" else n * 60
            # any custom timeframe works: 17m, 90m, 5h... folded from
            # smaller candles in charts.py. Cap at a day.
            tf = f"{n}{u}" if 1 <= mins <= 1440 else min(
                TIMEFRAMES[:-3],
                key=lambda x: abs((int(x[:-1]) if x.endswith("m") else int(x[:-1]) * 60) - mins))
    elif _re.search(r"\bdaily\b", low):
        tf = "1d"
    elif _re.search(r"\bweekly\b", low):
        tf = "1w"
    elif "chart" in low:
        _bare = _re.search(r"\b(1|3|5|10|15|30|45|60|120|240|1440)\b", low)
        if _bare:
            _n = int(_bare.group(1))
            tf = f"{_n}m" if _n < 60 else f"{_n//60}h" if _n < 1440 else "1d"
    inds = []
    # Word boundaries: "schema" is not EMA. bos/ob/order block all
    # mean the BOS-OB indicator, same as bosob/bos-ob.
    _ind_map = {"ema": "ema", "rsi": "rsi", "volume": "volume",
                "macd": "macd", "bb": "bb", "bollinger": "bb",
                "smc": "smc", "ict": "swing", "vwap": "vwap",
                "supertrend": "supertrend", "stoch": "stoch",
                "stochastic": "stoch", "fib": "fib", "fibonacci": "fib",
                "swing": "swing", "zigzag": "swing", "bosob": "bosob",
                "bos-ob": "bosob", "bos": "bosob", "ob": "bosob",
                "order block": "bosob", "orderblock": "bosob"}
    for name, ind in _ind_map.items():
        if _re.search(r"\b" + _re.escape(name) + r"\b", low) and ind not in inds:
            inds.append(ind)
    for name, ind in _ind_map.items():
        if _re.search(r"\b(no|without)\s+" + _re.escape(name) + r"\b", low):
            inds = [i for i in inds if i != ind]
    if "no indicator" in low or "clean chart" in low:
        inds = ["none"]
    words = set(_re.findall(r"[a-z]+", low))
    for flag, ind in (("v", "volume"), ("r", "rsi"), ("e", "ema")):
        if flag in words and ind not in inds:
            inds.append(ind)
    if "nv" in words:  # nv = no volume
        inds = [i for i in inds if i != "volume"]
    if "nr" in words:  # nr = no rsi
        inds = [i for i in inds if i != "rsi"]
    wide = "w" in words  # w = wide chart
    light = "l" in words  # l = light style
    grid = "ng" not in words  # ng = no grid
    explicit = "chart" in low or bool(
        _re.search(r"\b(\d+\s*(m|h|d|w|mins?|minutes?|hours?|hrs?|days?|weeks?)|1mo|monthly|daily|weekly)\b", low))
    if "chart" not in low and not sentence_ok:
        # Bare pair in a sentence is talk, not a chart command:
        # "remember i only trade gold" must reach the brain.
        extra = [w for w in _re.findall(r"[a-z]+", low)
                 if w not in _CHART_WORDS and not resolve_symbol(w, loose=explicit)]
        if extra:
            return None
    _toks = _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text)
    _chart_at = [i for i, w in enumerate(_toks) if w.lower() == "chart"]
    for _ti, tok in enumerate(_toks):
        if tok.lower() in ("chart", "send", "bhej", "show", "give", "the",
                           "please", "pls", "bro", "me", "of", "for",
                           "what", "which", "timeframe", "price", "send", "with",
                           "markings", "marking", "your", "side", "now",
                           "check", "acknowledged", "drawings",
                           "show", "give", "want", "need", "check", "look"):
            continue
        if tok.upper() == "AJ" and (not explicit or any(
                t.upper() != "AJ" and resolve_symbol(t, loose=explicit)
                for t in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text))):
            continue  # AJ the boss, unless AJ alone means AUDJPY
        if resolve_symbol(tok, loose=explicit):
            # A short typo alone ("btcc") is not a chart request. With
            # "chart" or a timeframe beside it, it clearly is.
            if (corrected_symbol(tok, loose=explicit) and not explicit
                    and len(tok) < 5 and not any(c.isdigit() for c in tok)):
                continue
            # Fuzzy typo match inside a long sentence is talk, not a
            # chart command: "acknowledged the chart and drawings"
            # must not turn "don't" into DOW/US30. Only a typo right
            # beside the word chart counts ("chart guldd 1h").
            if (corrected_symbol(tok, loose=explicit)
                    and len(_toks) > 4):
                continue  # only the pair actually asked, no smart-ass fuzzy
            return tok, tf, "+".join(inds) or "none", wide, light, grid
    return None




def parse_chart_request(text: str):
    """'chart bhej gold 1h' / 'send BTC chart 15m' -> chart tuple or None.
    Trading questions return None here so the brain answers first."""
    if is_trading_question(text):
        return None
    return _parse_chart_request(text)


def question_chart_request(text: str):
    """Chart to attach AFTER the answer to a trading question, or None
    when the question names no pair."""
    if not is_trading_question(text):
        return None
    return _parse_chart_request(text, sentence_ok=True)
