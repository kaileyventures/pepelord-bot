"""Scheduled session posts: one compact embed per session open.

No chart spam: the embed only says which session started, which markets
opened and which pairs are in focus. Nothing else is attached.
"""

# New York hour the session opens -> embed content
SESSIONS = {
    19: {
        "title": "🌅 Asia session started",
        "description": "**Tokyo · Sydney** are open.\n"
                       "Focus: `USDJPY`  `AUDUSD`  `NZDUSD`",
        "color": 0x8B7CFF,
        "footer": "Pepe Lord · 7:00 PM New York",
    },
    3: {
        "title": "🌍 London session started",
        "description": "**London** is open.\n"
                       "Focus: `GBPUSD`  `EURUSD`  `XAUUSD`",
        "color": 0x2EE66B,
        "footer": "Pepe Lord · 3:00 AM New York",
    },
    8: {
        "title": "🗽 New York session started",
        "description": "**New York** is open.\n"
                       "Focus: `EURUSD`  `GBPUSD`  `XAUUSD`",
        "color": 0xFFB020,
        "footer": "Pepe Lord · 8:00 AM New York",
    },
}

# Plain-text titles, kept for anything that only needs the words.
SESSION_POSTS = {hour: s["title"].split(" ", 1)[1] + "."
                 for hour, s in SESSIONS.items()}


def session_embed(hour):
    """Embed content for the session opening at this New York hour."""
    return SESSIONS[hour]
