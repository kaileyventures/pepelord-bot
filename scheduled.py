"""Scheduled session posts: Design 2 Minimal Premium embed.

One clean embed per session open in forex-chat: SESSION OPEN eyebrow,
session title, then Markets / Focus / Next Session as three inline
columns, footer with the New York time. No chart, no image attached.
"""

# New York hour the session opens -> embed content
SESSIONS = {
    19: {
        "title": "Asia session started",
        "markets": "Tokyo · Sydney",
        "focus": "USDJPY · AUDUSD · NZDUSD",
        "next": "London · 3:00 AM",
        "color": 0x8B7CFF,
        "footer": "Pepe Lord · 7:00 PM New York",
    },
    3: {
        "title": "London session started",
        "markets": "London",
        "focus": "GBPUSD · EURUSD · XAUUSD",
        "next": "New York · 8:00 AM",
        "color": 0x2EE66B,
        "footer": "Pepe Lord · 3:00 AM New York",
    },
    8: {
        "title": "New York session started",
        "markets": "New York",
        "focus": "EURUSD · GBPUSD · XAUUSD",
        "next": "Asia · 7:00 PM",
        "color": 0xFFB020,
        "footer": "Pepe Lord · 8:00 AM New York",
    },
}

EYEBROW = "S E S S I O N   O P E N"

# Plain-text titles, kept for anything that only needs the words.
SESSION_POSTS = {hour: s["title"] + "." for hour, s in SESSIONS.items()}


def session_embed(hour):
    """Embed content for the session opening at this New York hour."""
    return SESSIONS[hour]
