"""Scheduled session posts: Design 2 bold banner card.

One card image per session open in forex-chat: solid colour banner
(Asia cyan, London purple, New York green), session title, focus
pairs, next session. New York time only, no IST. The live countdown
to the next session is a Discord relative timestamp in the post.

Asia opens at 9am Tokyo, which is 7pm New York in winter (EST) and
8pm in summer (EDT) - Tokyo has no daylight saving. London 3am and
New York 8am New York time hold all year, both sides shift together.
"""

import datetime as _dt

from config import NY_TZ

SESSIONS = {
    19: {
        "title": "Asia session started",
        "markets": "Tokyo \u00b7 Sydney",
        "focus": "USDJPY \u00b7 AUDUSD \u00b7 XAUUSD",
        "next": "London \u00b7 3:00 AM",
        "color": 0x08A9C4, "name": "ASIA", "time": "7:00 PM", "next_name": "London", "next_time": "3:00 AM",
        "footer": "Pepe Lord \u00b7 7:00 PM New York",
    },
    3: {
        "title": "London session started",
        "markets": "London",
        "focus": "GBPUSD \u00b7 EURUSD \u00b7 XAUUSD",
        "next": "New York \u00b7 8:00 AM",
        "color": 0x9C27B0, "name": "LONDON", "time": "3:00 AM", "next_name": "New York", "next_time": "8:00 AM",
        "footer": "Pepe Lord \u00b7 3:00 AM New York",
    },
    8: {
        "title": "New York session started",
        "markets": "New York",
        "focus": "EURUSD \u00b7 GBPUSD \u00b7 XAUUSD",
        "next": "Asia \u00b7 7:00 PM",
        "color": 0x2EE66B, "name": "NEW YORK", "time": "8:00 AM", "next_name": "Asia", "next_time": "7:00 PM",
        "footer": "Pepe Lord \u00b7 8:00 AM New York",
    },
}

EYEBROW = "S E S S I O N   O P E N"


def asia_hour(now=None):
    """New York hour Asia opens on this date: 20 in EDT, 19 in EST."""
    now = now or _dt.datetime.now(NY_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=NY_TZ)
    return 20 if now.utcoffset() == _dt.timedelta(hours=-4) else 19


class _SessionPosts(dict):
    """Hour -> title, but the Asia hour follows the season, so the
    caller's `now.hour in SESSION_POSTS` fires once, at the right hour."""

    def __contains__(self, hour):
        if hour in (19, 20):
            return hour == asia_hour()
        return super().__contains__(hour)

    def __getitem__(self, hour):
        if hour == 20:
            return SESSIONS[19]["title"] + "."
        return super().__getitem__(hour)


SESSION_POSTS = _SessionPosts(
    {hour: s["title"] + "." for hour, s in SESSIONS.items()})


def session_embed(hour, now=None):
    """Embed content for the session opening at this New York hour."""
    summer = asia_hour(now) == 20
    if hour == 20:
        return {**SESSIONS[19], "time": "8:00 PM",
                "footer": "Pepe Lord \u00b7 8:00 PM New York"}
    embed = dict(SESSIONS[hour])
    if hour == 8 and summer:
        embed["next"] = "Asia \u00b7 8:00 PM"
        embed["next_time"] = "8:00 PM"
    return embed


def next_session_at(hour, now):
    """When the next session opens after this one, New York time."""
    nxt_hour = {19: 3, 20: 3, 3: 8, 8: asia_hour(now)}[hour]
    nxt = now.replace(hour=nxt_hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += _dt.timedelta(days=1)
    return nxt


def session_card_png(hour, now=None):
    """Design 2 bold banner session card as PNG bytes."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    s = session_embed(hour, now)
    color = ((s["color"] >> 16) & 255, (s["color"] >> 8) & 255,
             s["color"] & 255)
    width, height, banner_h = 1200, 470, 190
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

    d.rounded_rectangle((0, 0, width - 1, height - 1), 24,
                        fill=(30, 31, 34, 255))
    banner = Image.new("RGBA", (width, banner_h), color + (255,))
    mask = Image.new("L", (width, banner_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width - 1, banner_h + 24), 24, fill=255)
    img.paste(banner, (0, 0), mask)
    d = ImageDraw.Draw(img)
    ink = (10, 12, 14, 255)
    d.text((48, 28), "SESSION OPEN", font=font(40), fill=ink)
    d.text((48, 82), s["name"], font=font(84), fill=ink)
    tw = d.textlength(s["time"], font=font(64))
    d.text((width - 48 - tw, 96), s["time"], font=font(64), fill=ink)
    d.text((48, banner_h + 36), s["title"], font=font(56),
           fill=(255, 255, 255, 255))
    d.text((48, banner_h + 116), s["focus"], font=font(48),
           fill=color + (255,))
    d.text((48, banner_h + 192),
           f"Next session: {s['next_name']} \u00b7 {s['next_time']}",
           font=regular(42), fill=(219, 222, 225, 255))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
