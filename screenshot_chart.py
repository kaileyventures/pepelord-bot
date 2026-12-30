"""Screenshot to Chart: read the symbol off a screenshot, send live chart."""

import re as _re

from symbols import resolve_symbol

WORDS = ("live chart", "same chart", "screenshot", "this symbol",
         "chart like this", "real chart")
_TF = _re.compile(r"\b(1m|3m|5m|10m|15m|30m|45m|1h|2h|3h|4h|6h|12h|1d|1w|1mo)\b")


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
    if not text or "UNKNOWN" in text.upper():
        return None
    tf_m = _TF.search(text.lower())
    tf = tf_m.group(1) if tf_m else "1h"
    for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,11}", text):
        if tok.lower() == tf:
            continue
        # Exact only: loose typo matching turned "some" into SOLUSDT.
        resolved = resolve_symbol(tok)
        if resolved:
            return resolved[0], tf
    return None
