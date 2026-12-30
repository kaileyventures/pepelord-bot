"""Chart Roast: roast the setup in the screenshot, then analyse it."""

# "roast AJ" is a person roast for the brain, not a chart roast.
import re as _re

# "roast this guy" is a person roast for the brain, not a chart roast:
# "roast this" only counts alone or with a chart-ish noun after it.
_ROAST_RE = _re.compile(
    r"\broast\s+(?:this|my)\s+(?:chart|setup|screenshot|image|pic)\b"
    r"|\broast\s+this\s*[.!?]*\s*$"
    r"|\bchart\s+roast\b|\brate\s+my\s+chart\b"
    r"|\b(?:analyse|analyze)\s+this\s+chart\b|\banalysis\s+of\s+this\b",
    _re.I)


def wants_roast(text: str) -> bool:
    return bool(_ROAST_RE.search(text or ""))


def roast_prompt(user: str, note: str = "") -> str:
    return (
        f"{user} sent this chart screenshot"
        + (f" and said: {note[:200]}" if note.strip() else "")
        + ". Reply in English only, casual chat style, moderate sarcasm. "
        "First one short roast line about the SETUP, never the person. "
        "Then proper analysis in short bullets: trend/structure you can "
        "actually see, key level, what confirms, what invalidates, risk. "
        "Name the symbol and timeframe only if readable in the image. "
        "If the image is unreadable or not a chart, say that honestly in "
        "one line and ask for a clearer screenshot. No sure-shot call, "
        "no profit promise, do not invent prices you cannot read.")
