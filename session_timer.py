"""Session timer: ICT killzone starts, New York time, weekdays only."""

import datetime as _dt

# (name, hour, minute, line) - same killzones the chart draws
KILLZONES = [
    ("London killzone", 2, 0, "London killzone open. Asia range is bait until proven otherwise bro."),
    ("New York AM killzone", 7, 0, "New York AM killzone open. Real move usually shows up now, not in your dreams."),
    ("London close killzone", 10, 0, "London close killzone. Reversals love this hour, chasing here is a donation."),
    ("New York PM killzone", 13, 30, "New York PM killzone open. Last proper push of the day, manage risk bro."),
    ("Asian killzone", 20, 0, "Asian killzone open. Slow range, build the map, do not force trades."),
]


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
