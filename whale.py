"""Whale alert: a big BTC move inside a short window, said once."""

import math


def _close(candle):
    try:
        value = float(candle[4])
    except Exception:
        return None
    return value if math.isfinite(value) and value > 0 else None


def whale_move(candles, threshold_pct=1.0, window=15):
    """candles are (ts, open, high, low, close, ...). Returns dict or None."""
    rows = [v for v in (_close(c) for c in (candles or [])) if v is not None]
    if len(rows) < 2:
        return None
    try:
        window = int(window)
    except Exception:
        window = 15
    try:
        threshold = float(threshold_pct)
    except Exception:
        threshold = 1.0
    if not math.isfinite(threshold) or threshold <= 0:
        threshold = 1.0
    window = max(1, min(window or 15, len(rows) - 1))
    start, end = rows[-1 - window], rows[-1]
    pct = (end - start) / start * 100
    if not math.isfinite(pct) or abs(pct) < threshold:
        return None
    return {"pct": pct, "price": end, "minutes": window,
            "dir": "up" if pct > 0 else "down"}


def whale_text(move, fmt_price) -> str:
    arrow = "pumping" if move["dir"] == "up" else "dumping"
    return (f"Whale move bro. BTC {arrow} {move['pct']:+.2f}% in "
            f"{move['minutes']} min, now {fmt_price(move['price'])}. "
            "Big money is awake, your stop loss better be too.")
