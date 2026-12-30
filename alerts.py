"""Price alerts: set by chat, checked every minute, fired once."""

import json
import math
import pathlib
import re as _re

from symbols import resolve_symbol

ALERTS_FILE = pathlib.Path("alerts.json")


def _valid_alert(a) -> bool:
    if not isinstance(a, dict):
        return False
    price = a.get("price")
    return (isinstance(a.get("user"), int)
            and isinstance(a.get("channel"), int)
            and isinstance(a.get("symbol"), str) and bool(a["symbol"])
            and isinstance(price, (int, float))
            and not isinstance(price, bool)
            and math.isfinite(price) and price > 0
            and a.get("dir") in ("above", "below"))


def load_alerts() -> list:
    """Only well-formed alerts: one bad row in the file used to crash
    every check (and the my-alerts list) until the file was hand-fixed."""
    try:
        data = json.loads(ALERTS_FILE.read_text())
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [a for a in data if _valid_alert(a)]


def save_alerts(alerts: list) -> None:
    tmp = ALERTS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(alerts))
    tmp.replace(ALERTS_FILE)


_ABOVE = {"above", "over", "up to", "crosses up", "breaks above"}
_DIR = _re.compile(
    r"\b(above|over|up\s+to|crosses\s+up|breaks\s+above|below|under|"
    r"down\s+to|crosses\s+down|breaks\s+below)\b")
_NUM = _re.compile(
    r"(?<![\w.])\$?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*([kKmM])?(?![\w.])")
_TIMEFRAME = _re.compile(r"\s*(?:m|min|mins|h|hr|hrs|d|w|%)\b")


def parse_alert(text: str):
    """'alert gold 3650' / 'gold alert above 3650' -> (display, price, dir).

    dir is 'above', 'below', or '' when the user did not say; the caller
    picks the side from the current price. The price is the number after
    the direction word, else the last plain number: 'alert gold 1h above
    3,650' is 3650, not 1, and 'overnight' is not 'over'.
    """
    low = (text or "").lower()
    if "alert" not in low:
        return None
    dirs = [(m.start(), "above" if " ".join(m.group(1).split()) in _ABOVE
             else "below") for m in _DIR.finditer(low)]
    prices = []
    for m in _NUM.finditer(low):
        if _TIMEFRAME.match(low[m.end():]):
            continue  # 1h, 15m, 2% are not prices
        value = float(m.group(1).replace(",", ""))
        if m.group(2):
            value *= 1_000 if m.group(2).lower() == "k" else 1_000_000
        if value > 0 and math.isfinite(value):
            # '15m' is a timeframe, '1.5m'/'above 1m' is a price
            prices.append((m.start(), value,
                           bool(m.group(2)) and m.group(2).lower() == "m"
                           and "." not in m.group(1)))
    if not prices:
        return None
    if dirs:
        after = [val for pos, val, _ in prices if pos > dirs[-1][0]]
        direction = dirs[-1][1]
        price = after[0] if after else prices[-1][1]
    else:
        plain = [val for _, val, is_m in prices if not is_m] or \
            [prices[-1][1]]
        direction, price = "", plain[-1]
    for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text):
        if tok.lower() in ("alert", "above", "below", "over", "under",
                           "when", "price", "hits", "hit", "reaches",
                           "reach", "at", "me", "set", "please", "bro",
                           "crosses", "breaks", "down", "up", "to"):
            continue
        resolved = resolve_symbol(tok, loose=True)
        if resolved:
            return resolved[0], price, direction
    return None


def alert_fired(alert: dict, price: float) -> bool:
    try:
        price, target = float(price), float(alert["price"])
    except Exception:
        return False
    if not (math.isfinite(price) and math.isfinite(target)) or target <= 0:
        return False
    if alert.get("dir") == "above":
        return price >= target
    if alert.get("dir") == "below":
        return price <= target
    return False
