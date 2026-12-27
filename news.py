"""Economic calendar and the New York market clock."""

import datetime as _dt

import aiohttp

from config import NY_TZ

_CAL_CACHE = {"at": 0, "events": []}

async def fetch_calendar(session):
    import time as _time
    if _time.time() - _CAL_CACHE["at"] < 3600 and _CAL_CACHE["events"]:
        return _CAL_CACHE["events"]
    try:
        async with session.get(
                "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                timeout=aiohttp.ClientTimeout(total=15)) as resp:
            events = await resp.json(content_type=None)
        if not isinstance(events, list) or not events:
            raise ValueError("empty calendar feed")
    except Exception:
        # Backup feed, same calendar via PipAtlas cache, no key.
        async with session.get(
                "https://pipatlas.com/api/calendar",
                timeout=aiohttp.ClientTimeout(total=15)) as resp:
            data = await resp.json(content_type=None)
        events = [{"title": e.get("name", ""), "country": e.get("currency", ""),
                   "date": e.get("date", ""), "impact": e.get("impact", ""),
                   "forecast": e.get("forecast", ""),
                   "previous": e.get("previous", "")}
                  for e in (data.get("events") or [])]
        if not events and _CAL_CACHE["events"]:
            return _CAL_CACHE["events"]  # stale cache beats an error
    _CAL_CACHE.update(at=_time.time(), events=events)
    return events

def format_calendar(events, now=None):
    ny = NY_TZ
    now = now or _dt.datetime.now(ny)
    today = now.date()
    rows = []
    for e in events:
        try:
            when = _dt.datetime.fromisoformat(e["date"]).astimezone(ny)
        except Exception:
            continue
        if when.date() != today or e.get("impact") not in ("High", "Medium"):
            continue
        dot = "🔴" if e["impact"] == "High" else "🟠"
        extra = ""
        if e.get("forecast") or e.get("previous"):
            extra = f" (F {e.get('forecast') or '-'} · P {e.get('previous') or '-'})"
        rows.append((when, f"{dot} {when:%H:%M} {e.get('country','')} {e.get('title','')}{extra}"))
    rows.sort(key=lambda r: r[0])
    head = f"**Economic calendar · {today:%a %d %b} · New York {now:%Z}**"
    if not rows:
        return head + "\nNo high or medium impact events today. Quiet market, enjoy it while it lasts."
    return head + "\n" + "\n".join(r[1] for r in rows[:15]) + \
        "\nRed is high impact. Size down around it, trust me bro."



HOLIDAYS = {(12, 25): "Christmas", (1, 1): "New Year"}

def forex_open_at(ny) -> bool:
    """NY local time in, forex open or not out. Fri 5pm to Sun 5pm NY
    closed, Christmas and New Year closed. NY_TZ handles EST/EDT."""
    if (ny.month, ny.day) in HOLIDAYS:
        return False
    wd, mins = ny.weekday(), ny.hour * 60 + ny.minute  # Mon=0 .. Sun=6
    return not (wd == 5 or (wd == 6 and mins < 17 * 60)
                or (wd == 4 and mins >= 17 * 60))

def market_status() -> str:
    """Forex/metals/indices close Fri 5pm NY to Sun 5pm NY. Crypto 24/7."""
    import datetime as _dt
    ny = _dt.datetime.now(NY_TZ)
    when = ny.strftime("%a %d %b %H:%M %Z") + " New York"
    if forex_open_at(ny):
        return (f"[market clock: {when}. Forex, gold and indices are OPEN. "
                f"Crypto trades 24/7.] ")
    why = HOLIDAYS.get((ny.month, ny.day))
    closed_for = f"for {why}" if why else "for the weekend, they reopen Sunday 5pm New York"
    return (f"[market clock: {when}. Forex, gold and indices are CLOSED "
            f"{closed_for}. Only crypto trades 24/7. If asked about "
            f"forex/gold/indices now, say market is closed, last price is "
            f"the last close, no live move happening. Never talk like "
            f"forex is moving right now.] ")

