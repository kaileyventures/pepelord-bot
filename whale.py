"""Whale alert: a big BTC move inside a short window, said once."""


def whale_move(candles, threshold_pct=1.0, window=15):
    """candles are (ts, open, high, low, close, ...). Returns dict or None."""
    rows = [c for c in (candles or []) if len(c) > 4 and c[4]]
    if len(rows) < 2:
        return None
    window = max(1, min(int(window or 15), len(rows) - 1))
    start, end = float(rows[-1 - window][4]), float(rows[-1][4])
    if not start:
        return None
    pct = (end - start) / start * 100
    if abs(pct) < float(threshold_pct or 1.0):
        return None
    return {"pct": pct, "price": end, "minutes": window,
            "dir": "up" if pct > 0 else "down"}


def whale_text(move, fmt_price) -> str:
    arrow = "pumping" if move["dir"] == "up" else "dumping"
    return (f"Whale move bro. BTC {arrow} {move['pct']:+.2f}% in "
            f"{move['minutes']} min, now {fmt_price(move['price'])}. "
            "Big money is awake, your stop loss better be too.")
