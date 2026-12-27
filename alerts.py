"""Price alerts: set by chat, checked every minute, fired once."""

import json
import pathlib
import re as _re

from symbols import resolve_symbol

ALERTS_FILE = pathlib.Path("alerts.json")


def load_alerts() -> list:
    try:
        data = json.loads(ALERTS_FILE.read_text())
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_alerts(alerts: list) -> None:
    tmp = ALERTS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(alerts))
    tmp.replace(ALERTS_FILE)


def parse_alert(text: str):
    """'alert gold 3650' / 'gold alert above 3650' -> (display, price, dir).

    dir is 'above', 'below', or '' when the user did not say; the caller
    picks the side from the current price.
    """
    low = (text or "").lower()
    if "alert" not in low:
        return None
    price_m = _re.search(r"(\d+(?:\.\d+)?)", low.replace(",", ""))
    if not price_m:
        return None
    direction = ""
    if any(w in low for w in ("above", "over", "upto", "up to", "crosses up")):
        direction = "above"
    elif any(w in low for w in ("below", "under", "down to", "crosses down")):
        direction = "below"
    for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text):
        if tok.lower() in ("alert", "above", "below", "over", "under",
                           "when", "price", "hits", "hit", "reaches",
                           "reach", "at", "me", "set", "please", "bro"):
            continue
        resolved = resolve_symbol(tok, loose=True)
        if resolved:
            return resolved[0], float(price_m.group(1)), direction
    return None


def alert_fired(alert: dict, price: float) -> bool:
    if alert.get("dir") == "above":
        return price >= alert["price"]
    return price <= alert["price"]
