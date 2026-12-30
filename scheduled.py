"""Scheduled session posts: Design 2 Minimal Premium embed.

One clean embed per session open in forex-chat: SESSION OPEN eyebrow,
session title, then Markets / Focus / Next Session as three inline
columns, footer with the New York time. No chart, no image attached.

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
        "focus": "USDJPY \u00b7 AUDUSD \u00b7 NZDUSD",
        "next": "London \u00b7 3:00 AM",
        "color": 0x8B7CFF,
        "footer": "Pepe Lord \u00b7 7:00 PM New York",
    },
    3: {
        "title": "London session started",
        "markets": "London",
        "focus": "GBPUSD \u00b7 EURUSD \u00b7 XAUUSD",
        "next": "New York \u00b7 8:00 AM",
        "color": 0x2EE66B,
        "footer": "Pepe Lord \u00b7 3:00 AM New York",
    },
    8: {
        "title": "New York session started",
        "markets": "New York",
        "focus": "EURUSD \u00b7 GBPUSD \u00b7 XAUUSD",
        "next": "Asia \u00b7 7:00 PM",
        "color": 0xFFB020,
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
        return {**SESSIONS[19],
                "footer": "Pepe Lord \u00b7 8:00 PM New York"}
    embed = dict(SESSIONS[hour])
    if hour == 8 and summer:
        embed["next"] = "Asia \u00b7 8:00 PM"
    return embed
