"""BOS-OB: zigzag structure, BOS/CHoCH breaks and OB/BB zones.

Port of the wrun-ts ICT indicator logic to plain candles.
Candles are (ts, open, high, low, close, volume).
"""


def bos_ob_events(candles, zz_len=9, fib=0.1):
    n = len(candles)
    trend = 1
    market = 1
    highs = []  # (price, index), newest first
    lows = []
    last_l0 = last_h0 = None
    bos_high_used, bos_low_used = set(), set()  # (price, pivot index)
    last_up = last_down = -1
    breaks = []  # (kind, direction, pivot_index, pivot_price, bar_index)
    boxes = []  # (name, direction, candle_index, top, bottom, spawn_index)

    def last_opposite(start, end, want_down):
        # Pivots are not always in the assumed order; search the span
        # between them whichever way round they sit.
        start, end = min(start, end), max(start, end)
        found = None
        for k in range(max(0, start), min(n - 1, end) + 1):
            o, c = candles[k][1], candles[k][4]
            if (want_down and o > c) or (not want_down and o < c):
                found = k
        return found

    for i in range(n):
        o, h, l, c = candles[i][1], candles[i][2], candles[i][3], candles[i][4]
        win = candles[max(0, i - zz_len + 1):i + 1]
        to_up = h >= max(x[2] for x in win)
        to_down = l <= min(x[3] for x in win)
        if to_up and to_down:
            # Outside bar spans the whole window: its close direction
            # says which side it broke, not the stale trend.
            to_up, to_down = c >= o, c < o
        prev_trend = trend
        if trend == 1 and to_down:
            trend = -1
        elif trend == -1 and to_up:
            trend = 1

        up_win = i - last_up if last_up >= 0 else 1
        low_seg = candles[max(0, i - max(1, up_win) + 1):i + 1]
        low_val = min(x[3] for x in low_seg)
        low_idx = min(k for k in range(max(0, i - max(1, up_win) + 1), i + 1)
                      if candles[k][3] == low_val)  # equal low: first pivot
        down_win = i - last_down if last_down >= 0 else 1
        high_seg = candles[max(0, i - max(1, down_win) + 1):i + 1]
        high_val = max(x[2] for x in high_seg)
        high_idx = min(k for k in range(max(0, i - max(1, down_win) + 1), i + 1)
                       if candles[k][2] == high_val)  # equal high: first pivot

        if i > 0:
            prev = candles[max(0, i - zz_len):i]
            if prev and candles[i - 1][2] >= max(x[2] for x in prev):
                last_up = i - 1
            if prev and candles[i - 1][3] <= min(x[3] for x in prev):
                last_down = i - 1

        if trend != prev_trend:
            if trend == 1:
                lows.insert(0, (low_val, low_idx))
            else:
                highs.insert(0, (high_val, high_idx))
            del highs[5:], lows[5:]

        if len(highs) < 2 or len(lows) < 2:
            continue
        (h0, h0i), (h1, h1i) = highs[0], highs[1]
        (l0, l0i), (l1, l1i) = lows[0], lows[1]

        prev_market = market
        if l0 != last_l0 or h0 != last_h0:  # either side new is enough
            if market == 1 and l0 < l1 - abs(h0 - l1) * fib:
                market = -1
            elif market == -1 and h0 > h1 + abs(h1 - l0) * fib:
                market = 1
        changed = market != prev_market
        if changed:
            last_l0, last_h0 = l0, h0
            if market == 1:
                breaks.append(("CHoCH", 1, h1i, h1, i))
                ob = last_opposite(h1i, l0i, True)
                bb = last_opposite(l1i - zz_len, h1i, False)
                if ob is not None:
                    boxes.append(("Bu-OB", 1, ob, candles[ob][2], candles[ob][3], i))
                if bb is not None:
                    name = "Bu-BB" if l0 < l1 else "Bu-MB"
                    boxes.append((name, 1, bb, candles[bb][2], candles[bb][3], i))
            else:
                breaks.append(("CHoCH", -1, l1i, l1, i))
                ob = last_opposite(l1i, h0i, False)
                bb = last_opposite(h1i - zz_len, l1i, True)
                if ob is not None:
                    boxes.append(("Be-OB", -1, ob, candles[ob][2], candles[ob][3], i))
                if bb is not None:
                    name = "Be-BB" if h0 > h1 else "Be-MB"
                    boxes.append((name, -1, bb, candles[bb][2], candles[bb][3], i))
        elif market == 1 and c > h0 and (h0, h0i) not in bos_high_used:
            bos_high_used.add((h0, h0i))
            breaks.append(("BOS", 1, h0i, h0, i))
        elif market == -1 and c < l0 and (l0, l0i) not in bos_low_used:
            bos_low_used.add((l0, l0i))
            breaks.append(("BOS", -1, l0i, l0, i))

    # boxes live until a candle closes through them
    live = []
    for name, direc, idx, top, bot, spawn in boxes:
        end = n - 1
        for k in range(spawn + 1, n):
            if (direc > 0 and candles[k][4] < bot) or \
               (direc < 0 and candles[k][4] > top):
                end = k
                break
        live.append((name, direc, idx, top, bot, spawn, end))
    return breaks, live
