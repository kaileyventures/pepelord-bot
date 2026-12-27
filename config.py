"""Shared settings and constants. One copy, every module reads this."""

import logging
import os
from zoneinfo import ZoneInfo



logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pepelord")

BOT_NAME = os.getenv("BOT_NAME", "PepeLord")
NY_TZ = ZoneInfo("America/New_York")  # EST winter, EDT summer, auto
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
DEFAULT_MODE = os.getenv("SARCASM_MODE", "full")  # mild | full | savage
ALLOWED_CHANNELS = {
    int(x) for x in os.getenv("ALLOWED_CHANNEL_IDS", "").split(",") if x.strip().isdigit()
}
GUILD_ID = os.getenv("GUILD_ID", "").strip()

MODES = {
    "mild": "Light teasing, friendly roast, like a friend pulling a leg.",
    "full": "Moderate sarcasm. Wit first, jab only when it earns its place.",
    "savage": "Savage roast mode. Brutal about the argument, never about the person, "
              "never abusive, never personal or sensitive topics.",
}

FALLBACKS = [
    "lol my brain just took the day off, try again in a bit genius",
    "quota's done bro, sarcasm is on rations today. come back tomorrow",
    "server said no to me. i'm shocked, you should be too",
    "that question was so big my free brain just quit on the spot",
]


SETTINGS: dict = {}

