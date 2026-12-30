"""Session timer: ICT killzone starts, New York time, weekdays only.

Killzone open posts use Design 6 (gradient glass): a gradient banner
in the killzone's dashboard colour, the New York time range only
(no IST), a closes-in pill on the card, and a live Discord relative
timestamp in the embed so the countdown keeps ticking.
"""

import datetime as _dt

# (name, hour, minute, line) - same killzones the chart draws
KILLZONES = [
    ("London killzone", 2, 0, "London killzone open. Asia range is bait until proven otherwise bro."),
    ("New York AM killzone", 7, 0, "New York AM killzone open (7:00 AM New York, session opens 8:00 AM). Real move usually shows up now, not in your dreams."),
    ("London close killzone", 10, 0, "London close killzone. Reversals love this hour, chasing here is a donation."),
    ("New York PM killzone", 13, 30, "New York PM killzone open. Last proper push of the day, manage risk bro."),
    ("Asian killzone", 20, 0, "Asian killzone open. Slow range, build the map, do not force trades."),
]

# Design 6 card details per killzone. Colours match the dashboard
# killzone defaults; end is the New York close time (Asian closes at
# midnight, so its close lands on the next day).
KILLZONE_CARDS = {
    "Asian killzone": {
        "title": "ASIAN KILLZONE OPEN", "end": (0, 0),
        "color": (0x26, 0xC6, 0xDA),
        "note": "Slow range. Build the map, do not force trades."},
    "London killzone": {
        "title": "LONDON KILLZONE OPEN", "end": (5, 0),
        "color": (0xAB, 0x47, 0xBC),
        "note": "Asia range is bait until proven otherwise."},
    "New York AM killzone": {
        "title": "NY AM KILLZONE OPEN", "end": (10, 0),
        "color": (0x2E, 0xE6, 0x6B),
        "note": "Real move usually shows up now."},
    "London close killzone": {
        "title": "LONDON CLOSE KILLZONE OPEN", "end": (12, 0),
        "color": (0xFF, 0xA7, 0x26),
        "note": "Reversals love this hour. No chasing."},
    "New York PM killzone": {
        "title": "NY PM KILLZONE OPEN", "end": (16, 0),
        "color": (0xEC, 0x40, 0x7A),
        "note": "Last proper push. Manage risk."},
}


def _valid(day, hour, minute):
    # Forex closes Friday 5pm NY, so the Friday 8pm Asian killzone is
    # not a session at all. Weekends stay off (next is Monday London).
    return day.weekday() < 5 and not (
        day.weekday() == 4 and (hour, minute) >= (17, 0))


def due_killzone(now):
    """Killzone starting in this minute, or None. Weekdays, NY time in."""
    for name, hour, minute, line in KILLZONES:
        if (now.hour, now.minute) == (hour, minute) \
                and _valid(now, hour, minute):
            return name, line
    return None


def next_killzone(now):
    """(name, starts_at) for the next weekday killzone after now."""
    for add in range(8):
        day = now + _dt.timedelta(days=add)
        if day.weekday() >= 5:
            continue
        for name, hour, minute, _ in KILLZONES:
            if not _valid(day, hour, minute):
                continue
            starts = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if starts > now:
                return name, starts
    return None


def killzone_close_at(name, now):
    """When the killzone that opened at `now` closes, New York time."""
    hour, minute = KILLZONE_CARDS[name]["end"]
    closes = now.replace(hour=hour, minute=minute, second=0,
                         microsecond=0)
    if closes <= now:  # Asian 20:00 -> 00:00 next day
        closes += _dt.timedelta(days=1)
    return closes


def _clock(hour, minute):
    return _dt.time(hour, minute).strftime("%I:%M %p").lstrip("0")


def killzone_range_text(name):
    """'7:00 - 10:00 AM NY' style range, New York time only."""
    start = next((h, m) for n, h, m, _ in KILLZONES if n == name)
    end = KILLZONE_CARDS[name]["end"]
    first, last = _clock(*start), _clock(*end)
    if first[-2:] == last[-2:]:  # same AM/PM, say it once
        first = first[:-3]
    return f"{first} - {last} NY"


def killzone_closes_text(name, now):
    """'CLOSES 3h 00m' pill text from `now` until the close."""
    mins = max(0, int((killzone_close_at(name, now) - now)
                      .total_seconds() // 60))
    return "CLOSES %dh %02dm" % divmod(mins, 60)


def killzone_card_png(name, now):
    """Design 6 gradient glass card as PNG bytes.

    Gradient banner in the killzone colour fading right, dark glass
    body, New York range, note, and a closes-in pill. The live
    countdown itself is the embed's relative timestamp; the pill
    shows the full window at open.
    """
    import io
    from PIL import Image, ImageDraw, ImageFont
    card = KILLZONE_CARDS[name]
    color = card["color"]
    width, height, banner_h = 1200, 292, 92
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def font(size):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                size)
        except Exception:
            return ImageFont.load_default()

    def regular(size):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
        except Exception:
            return font(size)

    # Dark glass body with rounded corners.
    d.rounded_rectangle((0, 0, width - 1, height - 1), 28,
                        fill=(30, 31, 34, 255))
    # Gradient banner: killzone colour on the left, fading to a dark
    # tint of itself on the right, clipped to the rounded top.
    banner = Image.new("RGBA", (width, banner_h))
    bd = ImageDraw.Draw(banner)
    for x in range(width):
        t = x / (width - 1)
        bd.line((x, 0, x, banner_h),
                fill=tuple(int(c * (1 - 0.78 * t)) for c in color)
                + (255,))
    mask = Image.new("L", (width, banner_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width - 1, banner_h + 28), 28, fill=255)
    img.paste(banner, (0, 0), mask)
    d = ImageDraw.Draw(img)
    # Glass sheen along the top edge.
    d.line((28, 1, width - 28, 1), fill=(255, 255, 255, 70), width=2)
    # Bright banners (green, orange) take dark text, the rest white.
    lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    ink = (20, 22, 24, 255) if lum > 155 else (255, 255, 255, 255)
    d.text((44, 24), card["title"], font=font(46), fill=ink)
    # Range shrinks to fit before the pill (London Close is longest).
    pill_w = d.textlength(killzone_closes_text(name, now),
                          font=font(36)) + 56
    range_size = 54
    while range_size > 36 and d.textlength(
            killzone_range_text(name), font=font(range_size)) \
            > width - 44 - pill_w - 64:
        range_size -= 2
    d.text((44, banner_h + 34), killzone_range_text(name),
           font=font(range_size), fill=(255, 255, 255, 255))
    d.text((44, banner_h + 118), card["note"], font=regular(38),
           fill=(181, 186, 197, 255))
    # Closes pill, right side, outlined in the killzone colour.
    pill = killzone_closes_text(name, now)
    pw = d.textlength(pill, font=font(36)) + 56
    px, py = width - 44 - pw, banner_h + 40
    d.rounded_rectangle(
        (px, py, px + pw, py + 72), 36,
        fill=tuple(int(c * 0.22) for c in color) + (255,),
        outline=color + (255,), width=3)
    d.text((px + 28, py + 15), pill, font=font(36),
           fill=color + (255,))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def session_text(now) -> str:
    due = due_killzone(now)
    nxt = next_killzone(now)
    lines = [f"New York time {now:%H:%M}."]
    if due:
        lines.append(due[1])
    if nxt:
        mins = int((nxt[1] - now).total_seconds() // 60)
        lines.append(f"Next: {nxt[0]} at {nxt[1]:%H:%M} NY "
                     f"({'%dh %02dm' % divmod(mins, 60) if mins >= 60 else f'{mins}m'}).")
    lines.append("Killzones NY: London 02:00, NY AM 07:00, London close 10:00, "
                 "NY PM 13:30, Asian 20:00.")
    return "\n".join(lines)
