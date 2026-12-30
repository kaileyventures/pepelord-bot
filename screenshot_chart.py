"""Screenshot to Chart: read the symbol off a screenshot, send live chart."""

import re as _re

from symbols import resolve_symbol

WORDS = ("live chart", "same chart", "screenshot", "this symbol",
         "chart like this", "real chart")
# Broker timeframes as screenshots show them: 15m/1h and M15/H1/D1/W1/MN1,
# plus 15min/1hour spellings.
_TF = _re.compile(
    r"\b(?:(\d+)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w)"
    r"|(mn|m|h|d|w)(\d+))\b", _re.I)


def _norm_tf(m):
    if m.group(1):
        n, u = int(m.group(1)), m.group(2)[0].lower()
        return f"{n}{u}"
    u, n = m.group(3).lower(), int(m.group(4))
    return "1mo" if u == "mn" else f"{n}{u}"


def wants_live_chart(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in WORDS)


def detect_prompt() -> str:
    return ("Read this trading chart screenshot. Reply with ONLY the symbol "
            "and timeframe you can read, like: XAUUSD 1h. Use the broker "
            "pair name (BTCUSD, EURUSD, XAUUSD, NAS100). If either is not "
            "readable, reply exactly: UNKNOWN. No other words.")


def parse_detected(text: str):
    """Vision reply -> (display, timeframe) or None when unclear."""
    if not text:
        return None
    # UNKNOWN anywhere does not veto a symbol that was read fine
    # ("XAUUSD, timeframe UNKNOWN"); no symbol at all still fails.
    tf_m = _TF.search(text)
    tf = _norm_tf(tf_m) if tf_m else "1h"
    for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,11}", text):
        if tok.upper() == "UNKNOWN" or tok.lower() == tf or _TF.fullmatch(tok):
            continue
        # A screenshot token is meant to be a symbol, so a typo'd read
        # (XAIIUSD) gets loose correction, but only for shouty/digit
        # tokens: loose matching turned the word "some" into SOLUSDT.
        loose = tok.isupper() or any(c.isdigit() for c in tok)
        resolved = resolve_symbol(tok, loose=loose)
        if resolved:
            return resolved[0], tf
    return None
