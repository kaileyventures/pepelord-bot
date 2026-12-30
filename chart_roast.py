"""Chart Roast: roast the setup in the screenshot, then analyse it."""

# "roast AJ" is a person roast for the brain, not a chart roast.
ROAST_WORDS = ("roast this", "roast my chart", "rate my chart", "chart roast",
               "analyse this chart", "analyze this chart", "analysis of this")


def wants_roast(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in ROAST_WORDS)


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
