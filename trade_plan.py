"""Code-calculated trade plan from real candles.

The model kept inventing zones/SL/TP in serious follow-ups
(sell zone 3588-3600, TP 3570 from a 3588 entry). Levels now come
from the chart itself: recent swing high/low plus average range.
A plan only exists when reward is at least 1.5x risk, otherwise
the honest answer is no clean trade, wait.
"""


def compute_plan(candles, side):
    """(plan dict or None, reason). candles: (ts,o,h,l,c,v) rows."""
    rows = [c for c in (candles or []) if len(c) >= 5 and c[2] and c[3]]
    if len(rows) < 20 or side not in ("sell", "buy"):
        return None, "not enough candles"
    win = rows[-50:]
    hi = max(c[2] for c in win)
    lo = min(c[3] for c in win)
    atr = sum(c[2] - c[3] for c in win[-14:]) / min(14, len(win))
    if not atr or hi <= lo:
        return None, "flat range"
    if side == "sell":
        zone_hi, zone_lo = hi, hi - 0.5 * atr
        entry = zone_hi            # sell at the top of the zone
        sl = hi + 0.5 * atr
        tp = (hi + lo) / 2
    else:
        zone_lo, zone_hi = lo, lo + 0.5 * atr
        entry = zone_lo            # buy at the bottom of the zone
        sl = lo - 0.5 * atr
        tp = (hi + lo) / 2
    risk = abs(entry - sl)
    reward = abs(tp - entry)
    if not risk or reward < 1.5 * risk:
        return None, "reward under 1.5x risk, no clean trade"
    return {"side": side, "zone_lo": zone_lo, "zone_hi": zone_hi,
            "entry": entry, "sl": sl, "tp": tp,
            "rr": reward / risk}, ""


def plan_text(plan, fmt):
    if not plan:
        return ""
    return (f"{plan['side']} zone {fmt(plan['zone_lo'])} to "
            f"{fmt(plan['zone_hi'])}, entry near {fmt(plan['entry'])}, "
            f"SL {fmt(plan['sl'])}, TP {fmt(plan['tp'])}, "
            f"RR 1:{plan['rr']:.1f}. Logic, say exactly this if asked: "
            f"zone is the recent swing {'high' if plan['side']=='sell' else 'low'} "
            f"area, SL sits beyond it, TP is the midpoint of the recent "
            f"range. It is not an FVG, order block or liquidity level, "
            f"never claim it is")


def plan_levels(plan):
    """Chart lines: (price, label, rgb)."""
    if not plan:
        return []
    return [(plan["zone_hi"], "ZONE TOP", (255, 193, 7)),
            (plan["zone_lo"], "ZONE LOW", (255, 193, 7)),
            (plan["sl"], "SL", (255, 82, 82)),
            (plan["tp"], "TP", (46, 230, 107))]
