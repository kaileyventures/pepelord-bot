"""PepeLord - a sarcastic Discord bot for Tradingo.

Modular since 2026-12-28: config (settings), symbols (pairs/typos),
charts (candles/image), brain (prompt/providers), learn (lessons/facts),
news (calendar/market clock). This file is only the Discord side.
Names are re-exported here so dashboard and tests keep working.
"""

import asyncio
import collections
import contextlib
import datetime as _dt
import io as _io
import json
import os
import pathlib
import random
import re as _re

import aiohttp
import discord
from discord import app_commands

import dashboard
from brain import (  # noqa: F401
    admin_names_line, system_prompt, GIF_POOLS, pick_gif, clean_reply, fix_level_direction, vary_catchphrase, CATCHPHRASES, fallback_reply, parse_gemini, parse_groq, RateLimiter, save_usage, normalize_usage, USAGE_FILE, Brain, REACTION_RULES, DEFAULT_REACTIONS, pick_reaction, should_reply, quoted_context, roast_instruction, recent_context)
from charts import (  # noqa: F401
    fetch_candles, _TD_SYMBOLS, _TD_TF, _td_symbol, fetch_twelvedata, _OANDA_SYMBOLS, _OANDA_TF, _oanda_symbol, _parse_oanda, fetch_oanda, _OKX_TF, _COINBASE_TF, fetch_okx, fetch_coinbase, fetch_binance, _ema, _rsi, _vwap, _supertrend, _stoch, chart_font, render_chart_png, make_chart, last_price, _candles_for, make_compare, make_grid, render_compare_png)
from config import (  # noqa: F401
    log, BOT_NAME, NY_TZ, GEMINI_MODEL, GROQ_MODEL, DEFAULT_MODE, ALLOWED_CHANNELS, GUILD_ID, MODES, FALLBACKS, SETTINGS)
from learn import (  # noqa: F401
    LEARN_FILE, TOPIC_WORDS, SLANG_WORDS, _load_learn, LEARN, _learn_dirty, learn_observe, _save_learn, _CORRECTION, _FACT, learn_from_reply, learned_context)
from news import (  # noqa: F401
    _CAL_CACHE, fetch_calendar, format_calendar, HOLIDAYS, forex_open_at, market_status,
    NEWS_CHANNEL_ID, FOREX_CHAT_CHANNEL_ID, news_score, news_impact,
    news_channels, same_story, IMPACT_WARN_MIN, impact_card_png,
    result_card_png, result_verdict, market_reaction_text, currency_verdict,
    REACTION_SYMBOLS,
    extract_news_image, news_topic, clean_news_summary)
from scheduled import (EYEBROW, SESSION_POSTS, next_session_at,
                       session_card_png, session_embed)  # noqa: F401
from alerts import ALERTS_FILE, load_alerts, save_alerts, parse_alert, alert_fired  # noqa: F401
import prediction as _pred
from session_timer import (  # noqa: F401
    KILLZONE_CARDS, due_killzone, killzone_card_png,
    killzone_close_at, killzone_range_text, session_text)
from chart_roast import wants_roast, roast_prompt
from heatmap import (  # noqa: F401
    _HEAT_PAIRS, _heat_candles, _heat_source_line, make_heatmap,
    parse_heatmap_request)
from screenshot_chart import wants_live_chart, detect_prompt, parse_detected
from deez import has_deez, pick_deez
from trade_plan import compute_plan, plan_answer, plan_levels, plan_text, supply_demand
from symbols import (  # noqa: F401
    TIMEFRAMES, _KUCOIN_TF, _YAHOO_TF, _YAHOO_SYMBOLS, _INDEX_FUTURES, _CRYPTO, _FOREX_CCYS, _CCY_LETTER, _PAIR_ORDER, _ABBREV, _exact_symbol, _one_typo, _NOT_TYPOS, corrected_symbol, resolve_symbol, typo_note, fmt_price, is_crypto_symbol, parse_chart_request, is_trading_question, question_chart_request)


@contextlib.asynccontextmanager
async def _nullctx():
    yield


_BASE = pathlib.Path(__file__).resolve().parent
GIF_HISTORY_FILE = _BASE / "gif_history.json"
NEWS_SEEN_FILE = _BASE / "news_seen.json"
MAX_ALERTS_PER_USER = 10
_IMAGE_HOSTS = ("cdn.discordapp.com", "media.discordcdn.net")


def _clip(text, limit=1950):
    """Discord hard-caps messages at 2000 chars; never send over."""
    text = str(text or "")
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def _quiet_now(now=None):
    """Quiet hours in New York time, DST included (EDT is UTC-4)."""
    now = now or _dt.datetime.now(NY_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_dt.timezone.utc)
    return now.astimezone(NY_TZ).hour < 6


def _wants_grid_vs(prompt):
    """Grid/compare only on a chart command, not any 'vs'/'grid' chat.
    'gold vs btc which is better?' and 'explain grid trading' are
    questions for the brain, not chart orders."""
    low = (prompt or "").lower().strip()
    if "?" in low or _re.search(
            r"\b(explain|what|why|how|which|better|meaning|vs\s+\w+\s+which)\b", low):
        return False
    if _re.match(r"(chart|compare|grid)\b", low):
        return "grid" in low or " vs " in low
    if _re.search(r"\bchart\b.*\b(grid|vs)\b", low):
        return True
    # bare command: "eu grid 5 15 1h", "dxy vs eurusd 1h", short only
    return len(low.split()) <= 9 and bool(_re.match(
        r"[a-z][a-z0-9]{1,9}(\s+\d+(?:m|h)?)?\s+(grid|vs)\b", low))


def _alert_cap_reached(alerts, user_id, cap=MAX_ALERTS_PER_USER):
    return sum(1 for a in alerts if a.get("user") == user_id) >= cap


def _remove_fired_alerts(fresh, fired):
    """Drop only the fired alerts from a freshly loaded list, so an
    alert added while prices were fetching is never overwritten."""
    out = list(fresh)
    for f in fired:
        for i, a in enumerate(out):
            if all(a.get(k) == f.get(k)
                   for k in ("user", "channel", "symbol", "price", "dir")):
                del out[i]
                break
    return out


_SCHED_SENT_FILE = "scheduled_sent.json"


def _sched_sent_load():
    try:
        import json as _j
        return set(_j.load(open(_SCHED_SENT_FILE)))
    except Exception:
        return set()


def _sched_sent_save(sent):
    try:
        import json as _j
        _j.dump(sorted(sent)[-200:], open(_SCHED_SENT_FILE, "w"))
    except Exception:
        pass


async def _send_once(sent, key, send):
    """Mark seen only after a successful send, so a failed post is
    retried next cycle instead of being silently swallowed."""
    if key in sent:
        return False
    await send()
    sent.add(key) if isinstance(sent, set) else sent.__setitem__(key, True)
    return True


def _is_admin(interaction):
    perms = getattr(getattr(interaction, "user", None),
                    "guild_permissions", None)
    return bool(perms and getattr(perms, "administrator", False))


def _message_is_admin(message):
    """Message commands use real Discord permissions, never a
    display name. DMs have no guild role to check, so they fail."""
    if getattr(message, "guild", None) is None:
        return False
    perms = getattr(getattr(message, "author", None),
                    "guild_permissions", None)
    return bool(perms and getattr(perms, "administrator", False))


def _is_demo_news_command(prompt):
    return " ".join(str(prompt or "").lower().strip(" ?!.").split()) \
        == "demo news"


def demo_news_messages(now=None):
    """DEMO High warning + result payloads for forex-chat.

    Image only, plus one countdown line on the warning (the live
    relative timestamp needs text). No embed, so nothing repeats
    what the card already shows. DEMO is in the content and the
    card image, so a test can never look like a real release."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_dt.timezone.utc)
    when = now + _dt.timedelta(minutes=IMPACT_WARN_MIN)
    title = "DEMO · USD Non-Farm Employment Change"
    forecast, previous, actual = "200K", "180K", "256K"
    note = "DEMO test only - not a real event."

    warning_file = discord.File(_io.BytesIO(impact_card_png(
        "High", title,
        f"DEMO · in {IMPACT_WARN_MIN} min · "
        f"{when.astimezone(NY_TZ):%H:%M} New York",
        forecast, previous)), filename="demo-impact-card.png")
    warning = f"{note} · Starts <t:{int(when.timestamp())}:R>"

    verdict_text = currency_verdict(
        "USD", "Non-Farm Employment Change", actual, forecast)
    reaction = "Demo move: Gold -0.42% · EURUSD -0.10% · GBPUSD -0.08%"
    result_file = discord.File(_io.BytesIO(result_card_png(
        "High", f"{title} result", actual, forecast, previous,
        reaction, verdict_text)), filename="demo-result-card.png")

    return [(warning, warning_file), (note, result_file)]


def killzone_message(name, now, design="timeline"):
    """Timeline code box text embed, live countdown, no image."""
    from session_timer import KILLZONE_CARDS, killzone_range_text
    card = KILLZONE_CARDS[name]
    closes = killzone_close_at(name, now)
    title = card["title"].replace(" KILLZONE OPEN", "").replace(" OPEN", "")
    if design == "terminal":
        desc = f"```\n> {title}_KILLZONE = OPEN\n{killzone_range_text(name)}\n```\nCloses <t:{int(closes.timestamp())}:R>"
    elif design == "open":
        desc = f"● **OPEN** · {killzone_range_text(name)}\nCloses <t:{int(closes.timestamp())}:R> · {card['note']}"
    elif design == "fields":
        desc = card['note']
    else:
        desc = None
    embed = discord.Embed(
        title=title,
        description=desc or (f"◆ **KILLZONE LIVE** ◆\n"
                     f"```\n{killzone_range_text(name)}\n"
                     f"▰▰▰▰▱▱▱▱▱▱\n```\n"
                     f"Closes <t:{int(closes.timestamp())}:R> · {card['note']}"),
        colour=discord.Colour.from_rgb(*card["color"]))
    embed.set_footer(text="Pepe Lord · New York time")
    return None, embed


def session_message(hour, now, design="timeline"):
    """Stylish session text embed, live countdown, no image."""
    s = session_embed(hour, now)
    nxt = next_session_at(hour, now)
    if design == "terminal":
        desc = f"```\n> {s['name']}_SESSION = OPEN\n{s['time']} NY · {s['focus']}\n```"
    elif design == "chain":
        desc = f"Asia ──● {s['name'].title()} ──○ {s['next_name']}\n{s['focus']}"
    elif design == "open":
        desc = f"● **OPEN** · {s['time']} NY\n{s['focus']}"
    elif design == "fields":
        desc = s['focus']
    else:
        desc = None
    embed = discord.Embed(
        title=f"{s['name']} SESSION",
        description=desc or (f"◆ **SESSION LIVE** ◆  ● OPEN\n"
                     f"```\n{s['time']} NY · {s['focus']}\n"
                     f"▰▰▰▰▱▱▱▱▱▱\n```"),
        colour=discord.Colour(s["color"]))
    embed.add_field(name="Next session", value=f"{s['next_name']} <t:{int(nxt.timestamp())}:R>", inline=True)
    embed.add_field(name="Next time", value=f"{s['next_time']} NY", inline=True)
    embed.set_footer(text="Pepe Lord · New York time")
    return None, embed


async def send_demo_news(channel, now=None):
    """Send the demo pair with every ping switched off."""
    for content, file in demo_news_messages(now):
        await channel.send(
            content, file=file,
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=False))
    return 2


class PepeLordBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True  # learn from server chat
        super().__init__(
            intents=intents,
            # Model/user text must never ping @everyone or a role.
            # The high-impact post opts back in explicitly.
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=True))
        self.tree = app_commands.CommandTree(self)
        self.session: aiohttp.ClientSession | None = None
        self.brain: Brain | None = None
        self.memory: dict[tuple[int, int], collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=24))
        self.modes: dict[int, str] = {}
        self.settings = dashboard.load_settings()
        SETTINGS.clear(); SETTINGS.update(self.settings); self.settings = SETTINGS
        if DEFAULT_MODE in MODES and not dashboard.os.path.exists(
                dashboard.SETTINGS_FILE):
            self.settings["mode"] = DEFAULT_MODE
        self.limiter = RateLimiter()
        self.dashboard_runner = None
        self.recent_reactions: dict[int, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=3))
        self.recent_gifs: dict[int, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=20))
        self.last_deez: dict[int, str] = {}
        self._deez_at: dict[tuple[int, int], float] = {}
        self._pred_lock = asyncio.Lock()
        try:  # GIF memory must survive restarts or repeats come back
            for cid, gifs in json.loads(
                    GIF_HISTORY_FILE.read_text()).items():
                self.recent_gifs[int(cid)].extend(gifs[-20:])
        except Exception:
            pass
        try:
            self.usage = normalize_usage(json.loads(USAGE_FILE.read_text()))
        except Exception:
            self.usage = {}
        self.stats = {k: sum(d.get(k, 0) for d in self.usage.values() if isinstance(d, dict)) for k in ("replies", "charts", "reactions", "gifs")}

    async def chart_opts(self, display=""):
        import datetime as _dt2
        closed = not forex_open_at(_dt2.datetime.now(NY_TZ))
        crypto = is_crypto_symbol(display)
        o = {"market_closed": closed and not crypto}
        o.update({k: self.settings.get(k) for k in
             ("chart_watermark", "chart_watermark_size", "chart_watermark_bottom", "chart_watermark_opacity", "chart_watermark_size_pct", "chart_sessions", "chart_size", "fib_levels", "kz_asian", "kz_london", "kz_nyam", "kz_ldnclose", "kz_nypm", "kz_tint", "kz_names", "ict_buob", "ict_beob", "ict_bubb", "ict_bebb", "ict_fvg", "ict_extend", "ict_max", "ict_labels", "smc_killzones", "smc_fvg", "smc_ob", "smc_bos", "smc_eq", "smc_premium", "smc_labels", "smc_max", "smc_killzones_opacity", "smc_fvg_opacity", "smc_ob_opacity", "smc_bos_opacity", "smc_eq_opacity", "smc_premium_opacity", "smc_labels_opacity", "wm_position", "wm_colour", "wm_rotation", "wm_shadow", "pair_wm", "pair_wm_design", "pair_wm_position", "pair_wm_size", "pair_wm_opacity", "pair_wm_colour")})
        if self.settings.get("chart_news"):
            try:
                import datetime as _dt
                ev = await fetch_calendar(self.session)
                o["news_times"] = [
                    (_dt.datetime.fromisoformat(str(e.get("date")).replace("Z", "+00:00")).timestamp(),
                     f"{e.get('country','')} {e.get('title','NEWS')}".strip()[:28],
                     str(e.get("impact", "")).lower())
                    for e in ev if str(e.get("impact", "")).lower() in ("high", "medium")]
            except Exception:
                o["news_times"] = []
        return o

    def bump(self, kind: str) -> None:
        self.stats[kind] = self.stats.get(kind, 0) + 1
        day = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
        if not isinstance(self.usage.get(day), dict):
            self.usage[day] = {}
        try:
            cur = int(self.usage[day].get(kind, 0))
        except (TypeError, ValueError):
            cur = 0
        self.usage[day][kind] = cur + 1
        # Trim in place: Brain holds this same dict, reassigning here
        # would split brain quota counts from what the dashboard reads.
        while len(self.usage) > 30:
            del self.usage[min(self.usage)]
        save_usage(self.usage)

    async def setup_hook(self):
        self.session = aiohttp.ClientSession()
        self.brain = Brain(self.session, self.usage)
        # Guild sync is instant; global sync can take up to an hour, which
        # hid the new /chart command. Default to the Tradingo server.
        guild_id = GUILD_ID if GUILD_ID.isdigit() else "784488286193451069"
        guild = discord.Object(id=int(guild_id))
        try:
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Synced commands: %s", [c.name for c in synced])
            # Clear global registrations: guild + global both synced
            # made every command show twice. Guild copy stays.
            self.tree.clear_commands(guild=None)
            global_synced = await self.tree.sync()
            log.info("Global commands cleared: %s",
                     [c.name for c in global_synced])
        except Exception:
            # A sync hiccup (rate limit, missing access) must not stop
            # the bot or dashboard from starting; commands already
            # registered keep working, next restart retries.
            log.exception("Command sync failed, starting anyway")
        for _attempt in range(6):
            try:
                await dashboard.start_dashboard(self)
                log.info("Admin dashboard started")
                break
            except Exception:
                if _attempt == 5:
                    log.exception("Dashboard failed to start")
                else:
                    # Old zero-downtime process may still hold the
                    # port; it gets killed at startup, retry a bit.
                    await asyncio.sleep(5)

    async def close(self):
        if self.dashboard_runner:
            await self.dashboard_runner.cleanup()
        if self.session:
            await self.session.close()
        await super().close()

    async def on_ready(self):
        log.info("Online as %s (%s)", self.user, self.user.id)
        self.apply_presence()
        if not getattr(self, "_news_task", None):
            self._news_task = asyncio.ensure_future(self.news_loop())
            self._impact_task = asyncio.ensure_future(self.impact_loop())
            self._alert_task = asyncio.ensure_future(self.alert_loop())
            self._sched_task = asyncio.ensure_future(self.scheduled_loop())
            self._pred_task = asyncio.ensure_future(self.prediction_loop())

    async def alert_loop(self):
        while True:
            try:
                alerts = load_alerts()
                if alerts and self.settings.get("price_alerts", True):
                    by_symbol = {}
                    for a in alerts:
                        by_symbol.setdefault(a["symbol"], []).append(a)
                    fired = []
                    for symbol, group in by_symbol.items():
                        price = await last_price(symbol)
                        for a in group:
                            if price is not None and alert_fired(a, price):
                                text = (f"{symbol} hit {fmt_price(price)}, "
                                        f"your alert was {fmt_price(a['price'])}. wake up bro.")
                                delivered = False
                                try:
                                    user = await self.fetch_user(a["user"])
                                    await user.send(text)
                                    delivered = True
                                except Exception:
                                    ch = self.get_channel(a["channel"])
                                    if ch:
                                        await ch.send(f"<@{a['user']}> {text}")
                                        delivered = True
                                if delivered:
                                    fired.append(a)
                    if fired:
                        # Reload before saving: alerts added/removed
                        # while we awaited prices must survive.
                        save_alerts(_remove_fired_alerts(load_alerts(), fired))
            except Exception:
                pass
            await asyncio.sleep(60)

    async def prediction_loop(self):
        while True:
            try:
                async with self._pred_lock:
                    await self._prediction_settle_once()
            except Exception:
                pass
            await asyncio.sleep(30)

    async def _prediction_settle_once(self):
        data = _pred.load()
        rnd = data.get("round")
        if rnd and rnd["ends_at"] <= _dt.datetime.now(
                _dt.timezone.utc).timestamp():
            price = await last_price("BTCUSD")
            done = _pred.settle(data, price)
            if done:
                _pred.save(data)
                rnd, winners = done
                ch = self.get_channel(rnd["channel"])
                if ch:
                    win = (", ".join(f"**{w}**" for w in winners)
                           if winners else "nobody, lol")
                    await ch.send(_clip(
                        f"BTC prediction done bro. {fmt_price(rnd['start_price'])} "
                        f"to {fmt_price(rnd['end_price'])}, it went {rnd['result']}. "
                        f"+{_pred.POINTS} pts: {win}.\n{_pred.board_text(data)}"))

    async def scheduled_loop(self):
        # Persisted across restarts: a deploy inside the 5 minute
        # session window must not repost the same session card.
        sent = _sched_sent_load()
        while True:
            try:
                now = _dt.datetime.now(NY_TZ)
                if self.settings.get("session_timer", True):
                    due = due_killzone(now)
                    slot = f"kz-{now.date()}-{now.hour}-{now.minute}"
                    ch = self.get_channel(FOREX_CHAT_CHANNEL_ID)
                    if due and ch and forex_open_at(now):
                        async def _send_killzone(ch=ch, due=due, now=now):
                            content, embed = killzone_message(due[0], now, self.settings.get("kz_design", "timeline"))
                            await ch.send(
                                embed=embed,
                                allowed_mentions=discord.AllowedMentions(
                                    everyone=False, roles=False,
                                    users=False))
                        await _send_once(sent, slot, _send_killzone)
                        _sched_sent_save(sent)
                if self.settings.get("sched_posts", True):
                    now = _dt.datetime.now(NY_TZ)
                    slot = f"session-{now.date()}-{now.hour}"
                    # Asia 7pm, London 3am, New York 8am NY time, weekdays.
                    # Design 2 bold banner card, live next countdown.
                    ch = self.get_channel(784490845143302175)
                    if (now.weekday() < 5 and now.hour in SESSION_POSTS
                            and now.minute < 5 and slot not in sent
                            and ch and forex_open_at(now)):
                            async def _send_session(ch=ch, now=now):
                                content, embed = session_message(
                                    now.hour, now, self.settings.get("ses_design", "timeline"))
                                await ch.send(
                                    embed=embed,
                                    allowed_mentions=discord.AllowedMentions(
                                        everyone=False, roles=False,
                                        users=False))
                            await _send_once(sent, slot, _send_session)
                            _sched_sent_save(sent)
            except Exception:
                pass
            await asyncio.sleep(30)

    async def impact_loop(self):
        import datetime as _d
        sent = {}
        while True:
            try:
                if self.session:
                    ch = self.get_channel(FOREX_CHAT_CHANNEL_ID)
                    now = _d.datetime.now(_d.timezone.utc)
                    events = await fetch_calendar(self.session)
                    # Around a warned event the 1h cache hides the
                    # actual, so force one fresh pull (throttled by
                    # the 60s loop) while a result is still pending.
                    for e in events:
                        try:
                            when0 = _d.datetime.fromisoformat(
                                str(e["date"]).replace("Z", "+00:00"))
                        except Exception:
                            continue
                        key0 = e["date"] + e.get("title", "")
                        mins0 = (when0 - now).total_seconds() / 60
                        if key0 in sent and not e.get("actual") \
                                and -45 <= mins0 <= -2:
                            events = await fetch_calendar(
                                self.session, force=True)
                            break
                    for e in events:
                        if e.get("impact") not in ("High", "Medium") or e.get("country") not in ("USD", "EUR", "GBP"):
                            continue
                        when = _d.datetime.fromisoformat(str(e["date"]).replace("Z", "+00:00"))
                        key = e["date"] + e.get("title", "")
                        mins = (when - now).total_seconds() / 60
                        if ch and IMPACT_WARN_MIN - 2 <= mins <= IMPACT_WARN_MIN + 2 and key not in sent:
                            high = e.get("impact") == "High"
                            # Image only + one countdown line. No
                            # embed: its title/fields repeated the
                            # card. The relative timestamp is the
                            # only part that needs text.
                            content = f"Starts <t:{int(when.timestamp())}:R>"
                            banner = discord.File(_io.BytesIO(impact_card_png(
                                e["impact"], f"{e['country']} {e.get('title','')}",
                                f"in {IMPACT_WARN_MIN} min · {when.astimezone(NY_TZ):%H:%M} New York",
                                e.get("forecast"), e.get("previous"))),
                                filename="impact-card.png")
                            # Price snapshot for the result card's
                            # "what changed" line. Failures leave
                            # gaps, the line then says pending.
                            snap = {}
                            for sym in REACTION_SYMBOLS:
                                try:
                                    px = await last_price(sym)
                                except Exception:
                                    px = None
                                if px:
                                    snap[sym] = px
                            sent[key + "prices"] = snap
                            if high:
                                # The one intentional @everyone in the bot.
                                await _send_once(sent, key, lambda: ch.send(
                                    "@everyone " + content, file=banner,
                                    allowed_mentions=discord.AllowedMentions(
                                        everyone=True, roles=False, users=False)))
                            else:
                                await _send_once(sent, key,
                                                 lambda: ch.send(content, file=banner))
                        # Hold the result until the actual lands,
                        # deadline 45 min after the event.
                        if ch and -45 <= mins <= -3 and sent.get(key + "done") is None and key in sent and (e.get("actual") or mins <= -40):
                            after = {}
                            for sym in REACTION_SYMBOLS:
                                try:
                                    px = await last_price(sym)
                                except Exception:
                                    px = None
                                if px:
                                    after[sym] = px
                            reaction = market_reaction_text(
                                sent.get(key + "prices"), after)
                            verdict_text = currency_verdict(
                                e.get("country"), e.get("title"),
                                e.get("actual"), e.get("forecast"))
                            # Image only: verdict, numbers and
                            # what-changed are all on the card.
                            card = discord.File(_io.BytesIO(result_card_png(
                                e["impact"],
                                f"{e['country']} {e.get('title','')} result",
                                e.get("actual"), e.get("forecast"),
                                e.get("previous"), reaction,
                                verdict_text)),
                                filename="result-card.png")
                            await _send_once(sent, key + "done",
                                             lambda: ch.send(file=card))
            except Exception:
                pass
            await asyncio.sleep(60)

    async def news_loop(self):
        """Major trading news into the news channel only. Feeds are
        full of filler, so every item must pass news_score, the same
        story from two feeds posts once, stale items never post, and
        at most 3 go out per 5-minute cycle, biggest first."""
        import xml.etree.ElementTree as ET
        from email.utils import parsedate_to_datetime
        feeds = [
            ("Crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
            ("Crypto", "https://cointelegraph.com/rss"),
            ("Markets", "https://feeds.marketwatch.com/marketwatch/topstories/"),
            ("Forex", "https://www.fxstreet.com/rss/news"),
        ]
        try:
            seen = set(json.loads(NEWS_SEEN_FILE.read_text()))
        except Exception:
            seen = set()
        first = not seen
        posted_titles = []
        while True:
            try:
                if self.settings.get("news_auto", True) and self.session:
                    channels = {cid: self.get_channel(cid) for cid in
                                (NEWS_CHANNEL_ID, FOREX_CHAT_CHANNEL_ID)}
                    if any(channels.values()):
                        candidates = []
                        terminal = set()  # decided against for good
                        for cat, url in feeds:
                            try:
                                async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=15),
                                        headers={"User-Agent": "Mozilla/5.0"}) as r:
                                    if r.status != 200: continue
                                    root = ET.fromstring(await r.text())
                                for item in root.iter("item"):
                                    title = (item.findtext("title") or "").strip()
                                    link = (item.findtext("link") or "").strip()
                                    if not title or link in seen: continue
                                    if first:
                                        terminal.add(link); continue
                                    try:
                                        when = parsedate_to_datetime(
                                            item.findtext("pubDate") or "")
                                        age_h = (_dt.datetime.now(_dt.timezone.utc)
                                                 - when).total_seconds() / 3600
                                        if age_h > 12:
                                            terminal.add(link); continue
                                    except Exception:
                                        pass
                                    summary = (item.findtext("description") or "")[:500]
                                    score = news_score(title, summary)
                                    if score < 3:
                                        terminal.add(link); continue
                                    if any(same_story(title, t) for t in posted_titles):
                                        terminal.add(link); continue
                                    if any(same_story(title, c[2]) for c in candidates):
                                        terminal.add(link); continue
                                    img = extract_news_image(item)
                                    candidates.append((score, cat, title, link, img,
                                                       clean_news_summary(summary)))
                            except Exception:
                                pass
                        candidates.sort(key=lambda c: -c[0])
                        for score, cat, title, link, img, summary in candidates[:3]:
                            topic = news_topic(title, cat)
                            impact = news_impact(score)
                            # Download the image bytes once: hotlinked
                            # covers often fail Discord's proxy (blocked
                            # host, webp, no extension) and show as
                            # nothing. Each channel gets its own File.
                            data = ext = None
                            if img:
                                try:
                                    async with self.session.get(
                                            img, timeout=aiohttp.ClientTimeout(total=10),
                                            headers={"User-Agent": "Mozilla/5.0"}) as ir:
                                        kind = ir.headers.get("Content-Type", "")
                                        raw = await ir.read()
                                    if ir.status == 200 and kind.startswith("image/") \
                                            and 0 < len(raw) <= 8 * 1024 * 1024:
                                        ext = kind.split("/")[1].split(";")[0].strip()
                                        ext = {"jpeg": "jpg"}.get(ext, ext) or "jpg"
                                        data = raw
                                except Exception:
                                    data = ext = None
                            sent_any = False
                            for cid in (NEWS_CHANNEL_ID,):
                                ch = channels.get(cid)
                                if not ch:
                                    continue
                                emb = discord.Embed(
                                    title=title[:256], url=link,
                                    color=0xE5484D if impact == "High"
                                    else 0xFFB74D,
                                    description=summary or None)
                                emb.set_author(
                                    name=f"{topic} · {cat} · {impact} impact")
                                file = None
                                if data:
                                    file = discord.File(
                                        _io.BytesIO(data),
                                        filename=f"news.{ext}")
                                    emb.set_image(
                                        url=f"attachment://news.{ext}")
                                elif img:
                                    emb.set_image(url=img)
                                try:
                                    await ch.send(embed=emb, file=file)
                                    sent_any = True
                                except Exception:
                                    pass
                            if not sent_any:
                                continue  # not seen: retry next cycle
                            seen.add(link)
                            posted_titles.append(title)
                        # Candidates past the top 3 stay unseen and get
                        # their chance next cycle, not dropped forever.
                        seen |= terminal
                        posted_titles = posted_titles[-50:]
                        NEWS_SEEN_FILE.write_text(
                            json.dumps(list(seen)[-500:]))
                        first = False
            except Exception:
                pass
            await asyncio.sleep(300)

    def apply_presence(self):
        asyncio.ensure_future(self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.listening,
                name=self.settings.get("presence", "your bad takes"))))

    @property
    def learn_users(self):
        return LEARN["users"]

    def learn_server_topics(self):
        return LEARN["server"].get("topics", {})

    @property
    def learn_lessons(self):
        return LEARN.get("lessons", [])

    @property
    def learn_facts(self):
        return LEARN.get("facts", {})

    @property
    def learn_seen(self):
        return LEARN["seen"]

    def clear_learning(self):
        LEARN.clear(); LEARN.update({"users": {}, "server": {"topics": {}, "slang": {}}, "seen": 0, "lessons": [], "facts": {}})
        _save_learn()  # atomic

    def _guard_blocked(self, user_id, user_name, channel_id, is_dm):
        """Paused/muted/channel/quiet guards, one copy for message,
        deez and slash paths so none of them bypass the others."""
        if self.settings.get("paused"):
            return True
        muted = [m.strip().lower() for m in str(
            self.settings.get("muted_users", "")).split(",") if m.strip()]
        if muted and (str(user_id) in muted
                      or str(user_name).lower() in muted):
            return True
        if is_dm:
            if not self.settings.get("dm_replies", True):
                return True
        else:
            if ALLOWED_CHANNELS and channel_id not in ALLOWED_CHANNELS:
                return True
            if (self.settings.get("channel_lock")
                    and channel_id != 784491310433828895):
                return True
        if self.settings.get("quiet_hours") == "night" and _quiet_now():
            return True
        return False

    def mode_for(self, guild_id: int | None) -> str:
        return self.modes.get(guild_id or 0, self.settings["mode"])

    async def reply_to(self, channel_id: int, guild_id: int | None,
                       user_id: int, user_name: str, prompt: str,
                       memory_prompt: str | None = None) -> str:
        # Memory is per person: each user has their own ongoing chat
        # with the bot in this channel, nobody else's words mixed in.
        key = (channel_id, user_id)
        if len(self.memory) > 1000:  # old chats out, RAM stays sane
            for old in list(self.memory)[:500]:
                del self.memory[old]
        history = list(self.memory[key])[-self.settings["memory_size"]:] if self.settings["memory_size"] else []
        prev = next((t for n, t in reversed(history) if n == BOT_NAME), "")
        learn_from_reply(user_id, user_name,
                         memory_prompt if memory_prompt is not None else prompt,
                         prev)
        learned = learned_context(user_id, user_name)
        trading_words = ("gold", "xau", "btc", "bitcoin", "eth", "crypto", "forex",
                         "eur", "gbp", "jpy", "nas", "nasdaq", "dow", "spx",
                         "market", "buy", "sell", "long", "short", "trade",
                         "trading", "chart", "price", "pips", "setup", "entry")
        clock = market_status() if any(w in prompt.lower() for w in trading_words) else ""
        reply = await self.brain.ask(self.mode_for(guild_id), history,
                                     user_name, clock + prompt,
                                     learned=learned)
        # Memory keeps the user's own words only: a live-price/context
        # prefix stored here would read as current price next turn.
        stored = memory_prompt if memory_prompt is not None else prompt
        self.memory[key].append((user_name, stored[:500]))
        self.memory[key].append((BOT_NAME, reply[:500]))
        return reply

    async def _download_image(self, url):
        if not url or not self.session:
            return None
        # SSRF guard: embed URLs are user-controlled, so only Discord's
        # own image CDN over https, and never follow a redirect off it.
        from urllib.parse import urlparse
        parsed = urlparse(str(url))
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (
                host in _IMAGE_HOSTS
                or (host.startswith("images-ext-")
                    and host.endswith(".discordapp.net"))):
            return None
        limit = 8 * 1024 * 1024
        try:
            async with self.session.get(
                    url, timeout=aiohttp.ClientTimeout(total=15),
                    allow_redirects=False) as resp:
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0]
                if resp.status != 200 or not ctype.startswith("image/"):
                    return None
                try:
                    if int(resp.headers.get("Content-Length") or 0) > limit:
                        return None
                except ValueError:
                    return None
                # Stream with a hard cap: size is checked while reading,
                # not after a giant body is already in RAM.
                chunks, total = [], 0
                async for chunk in resp.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > limit:
                        return None
                    chunks.append(chunk)
                data = b"".join(chunks)
        except Exception:
            return None
        if not data:
            return None
        return data, ctype

    async def _image_from_message(self, src):
        """First attachment or embed image on one message, or None."""
        for att in getattr(src, "attachments", []) or []:
            if (att.content_type or "").startswith("image/") \
                    and att.size <= 8 * 1024 * 1024:
                try:
                    return await att.read(), att.content_type
                except Exception:
                    return None
        for embed in getattr(src, "embeds", []) or []:
            for part in (getattr(embed, "image", None),
                         getattr(embed, "thumbnail", None)):
                url = getattr(part, "proxy_url", None) or getattr(part, "url", None)
                got = await self._download_image(url)
                if got:
                    return got
        return None

    async def _image_from(self, message):
        """Image here or on the replied-to (quoted) message, or None."""
        got = await self._image_from_message(message)
        if got:
            return got
        ref = message.reference.resolved if message.reference else None
        if ref is None and message.reference and message.reference.message_id:
            try:
                ref = await message.channel.fetch_message(
                    message.reference.message_id)
            except Exception:
                ref = None
        return await self._image_from_message(ref) if ref is not None else None

    async def _latest_channel_image(self, channel, limit=25):
        """Latest chart image in channel. Slash commands carry no reply
        reference in Discord, so reply + /chartroast lands here; the
        exact-chart routes are reply+tag and right-click > Apps."""
        try:
            async for msg in channel.history(limit=limit):
                got = await self._image_from_message(msg)
                if got:
                    return got, msg
        except Exception:
            pass
        return None, None

    async def _interaction_image(self, interaction, image=None, message=None):
        """Uploaded image if given, else target/replied message image,
        else latest channel image. Returns ((bytes, type), source_msg)."""
        if image is not None:
            if not (image.content_type or "").startswith("image/") \
                    or (getattr(image, "size", 0) or 0) > 8 * 1024 * 1024:
                return None, None
            try:
                return (await image.read(), image.content_type), None
            except Exception:
                return None, None
        target = message or getattr(interaction, "message", None)
        if target is not None:
            return await self._image_from(target), target
        return await self._latest_channel_image(interaction.channel)

    async def roast_image(self, guild_id, user_name, got, note=""):
        reply = await self.brain.ask_image(
            self.mode_for(guild_id), got[0], got[1],
            roast_prompt(user_name, note))
        return reply or ("My vision brain is out of quota rn bro, roast "
                         "postponed. Try again in a bit.")

    async def chart_roast_reply(self, message, prompt):
        got = await self._image_from(message)
        if not got:
            return ("Reply to the chart and tag me `roast this chart`, or "
                    "right-click / long-press the chart > Apps > "
                    "Roast this chart. No upload needed bro.")
        return await self.roast_image(
            message.guild.id if message.guild else None,
            message.author.display_name, got, prompt)

    async def screenshot_image_reply(self, got):
        seen = await self.brain.ask_image("full", got[0], got[1],
                                          detect_prompt())
        found = parse_detected(seen)
        if not found:
            return ("I cannot read the symbol off that screenshot bro. "
                    "Tell me the pair, like `chart gold 1h`, and I will "
                    "send the live one.")
        display, tf = found
        made = await make_chart(display, tf, opts=await self.chart_opts(display))
        if not made:
            return f"Read {display} {tf} off it, but live feed said no bro. Try again in a bit."
        display, tf, png, last, change = made
        self.bump("charts")
        return (f"That screenshot is {display} {tf}. Live one, "
                f"{fmt_price(last)} ({change:+.2f}%).",
                discord.File(_io.BytesIO(png), filename="chart.png"))

    async def screenshot_chart_reply(self, message, prompt):
        got = await self._image_from(message)
        if not got:
            return ("Reply to the chart and tag me `live chart`, or "
                    "right-click / long-press the chart > Apps > "
                    "Live chart from this. No upload needed bro.")
        return await self.screenshot_image_reply(got)

    async def prediction_reply(self, message, prompt):
        # Load-modify-save under one lock: two votes (or vote vs
        # settlement) must not overwrite each other.
        async with self._pred_lock:
            return await self._prediction_reply_locked(message, prompt)

    async def _prediction_reply_locked(self, message, prompt):
        low = prompt.lower()
        data = _pred.load()
        if "leaderboard" in low or "prediction points" in low:
            return _pred.board_text(data)
        if "start prediction" in low or "prediction start" in low:
            m = _re.search(r"(\d+)\s*(?:m|min)?\b", low.split("prediction", 1)[-1])
            price = await last_price("BTCUSD")
            if price is None:
                return "BTC feed is down rn bro, prediction cannot start."
            rnd = _pred.start_round(data, message.channel.id, price,
                                    int(m.group(1)) if m else 15)
            if not rnd:
                left = max(1, int((data["round"]["ends_at"]
                                   - _dt.datetime.now(_dt.timezone.utc).timestamp()) // 60))
                return f"One round already running bro, {left}m left. Vote: `predict up` or `predict down`."
            _pred.save(data)
            return (f"BTC prediction open bro. Now {fmt_price(price)}, "
                    f"{rnd['minutes']} min on the clock. Vote `predict up` "
                    f"or `predict down`, right call gets +{_pred.POINTS} pts.")
        m = _re.search(r"\bpredict\s+(up|down)\b", low)
        if m:
            if _pred.vote(data, message.author.id,
                          message.author.display_name, m.group(1)):
                _pred.save(data)
                return f"Locked in bro: BTC {m.group(1)}. No crying at settlement."
            return "No live round bro. Start one: `start prediction 15`."
        return None

    async def on_message(self, message: discord.Message):
        if message.author.bot or self.user is None:
            return
        if message.guild is not None:
            learn_observe(message.author.id, message.author.display_name,
                          message.content)
        is_dm = message.guild is None
        mentioned = self.user in message.mentions
        # Server rule: reply ONLY when the bot itself is mentioned.
        # Replying to a bot message while tagging someone else is
        # a chat with that person, not with the bot. Stay out.
        replied_to_bot = bool(message.reference and message.reference.resolved
                              and getattr(message.reference.resolved, "author", None) == self.user)
        if (has_deez(message.content) and not mentioned
                and self.settings.get("deez_replies", True)):
            # Proactive deez, but never a hijack: a mention means the
            # real question gets answered, and paused/muted/channel/
            # quiet guards all still win. Cooldown stops deez spam
            # turning the bot into a spam cannon.
            if self._guard_blocked(message.author.id,
                                   message.author.display_name,
                                   message.channel.id, is_dm):
                return
            import time as _t
            key = (message.channel.id, message.author.id)
            cooldown = int(self.settings.get("deez_cooldown", 60) or 0)
            if _t.time() - self._deez_at.get(key, 0) < cooldown:
                return
            self._deez_at[key] = _t.time()
            reply = pick_deez(avoid=self.last_deez.get(message.channel.id))
            self.last_deez[message.channel.id] = reply
            await message.reply(reply, mention_author=False)
            return
        if is_dm and not self.settings.get("dm_replies", True):
            return
        if not should_reply(is_dm, mentioned) and not (
                replied_to_bot and self.settings.get("reply_to_bot")):
            return
        if ALLOWED_CHANNELS and not is_dm and message.channel.id not in ALLOWED_CHANNELS:
            return
        if self.settings["paused"]:
            return
        muted = [m.strip().lower() for m in str(
            self.settings.get("muted_users", "")).split(",") if m.strip()]
        if muted and (str(message.author.id) in muted
                      or message.author.display_name.lower() in muted):
            return
        if (self.settings.get("channel_lock") and not is_dm
                and message.channel.id != 784491310433828895):
            return
        if self.settings.get("quiet_hours") == "night" and _quiet_now():
            return
        prompt = message.content.replace(f"<@{self.user.id}>", "") \
                                .replace(f"<@!{self.user.id}>", "").strip()
        if not prompt:
            prompt = "say something"
        _purge_m = _re.fullmatch(
            r"purge\s+(\d{1,3})(?:\s+<@!?(\d+)>)?", prompt.lower().strip(" ?!."))
        if _purge_m:
            if not _message_is_admin(message):
                await message.reply("admins only bro, purge stays locked.",
                                    mention_author=False)
                return
            _n = max(1, min(100, int(_purge_m.group(1))))
            _uid = int(_purge_m.group(2)) if _purge_m.group(2) else None
            try:
                _deleted, _old = await _purge(
                    message.channel, _n, user_id=_uid, before=message)
                await message.delete()
            except Exception:
                await message.reply(
                    "purge failed bro, check my Manage Messages permission here.",
                    mention_author=False)
                return
            _note = await message.channel.send(
                f"{_deleted} msgs purged bro."
                + (f" {_old} too old, Discord will not bulk delete those."
                   if _old else ""))
            await _note.delete(delay=5)
            return
        _demo = prompt.strip().lower()
        if _demo == "demo" or _demo.startswith("demo "):
            if not _message_is_admin(message):
                await message.reply("admins only bro, demo stays locked.", mention_author=False)
                return
            feature = _demo[4:].strip()
            now = _dt.datetime.now(NY_TZ)
            try:
                if feature in ("killzone", "kz"):
                    _, embed = killzone_message("London killzone", now, self.settings.get("kz_design", "timeline"))
                    await message.channel.send("DEMO test", embed=embed)
                elif feature == "session":
                    _, embed = session_message(3, now, self.settings.get("ses_design", "timeline"))
                    await message.channel.send("DEMO test", embed=embed)
                elif feature == "heatmap":
                    png, page, pages, total = await make_heatmap("forex", 1)
                    await message.channel.send("DEMO test heatmap", file=discord.File(_io.BytesIO(png), filename="heatmap.png"))
                elif feature == "sessions":
                    await message.channel.send("DEMO test\n" + session_text(now))
                elif feature == "alert":
                    emb = discord.Embed(title="DEMO price alert", description="XAUUSD hit 3,600.00 bro.", colour=0x2EE66B)
                    await message.channel.send("DEMO test", embed=emb)
                elif feature == "chart":
                    await message.reply("Demo chart bro: tag me `chart gold 1h smc` and I will send the live chart.", mention_author=False)
                elif feature == "news":
                    channel = self.get_channel(FOREX_CHAT_CHANNEL_ID)
                    await send_demo_news(channel)
                    await message.reply("Demo news sent to #forex-chat bro, no everyone ping.", mention_author=False)
                else:
                    await message.reply("Demo features bro: `demo killzone`, `demo session`, `demo news`, `demo heatmap`, `demo sessions`, `demo alert`, `demo chart`.", mention_author=False)
            except Exception:
                log.exception("Demo send failed")
                await message.reply("demo failed bro, check my permissions here.", mention_author=False)
            return
        if not self.limiter.allow(message.author.id, self.settings.get("rate_limit")):
            await message.reply("That much love in one minute? Breathe a little, "
                                "I am not going anywhere.", mention_author=False)
            return
        try:
            if (not self.settings["reactions"]
                    or self.settings.get("reaction_type", "emoji") == "gif"
                    or random.random() * 100 >= int(self.settings.get("reaction_chance", 100))):
                raise discord.HTTPException(None, "reactions off")
            emoji = pick_reaction(prompt, avoid=self.recent_reactions[message.channel.id])
            self.recent_reactions[message.channel.id].append(emoji)
            await message.add_reaction(emoji)
            self.bump("reactions")
        except discord.HTTPException:
            pass  # no Add Reactions permission here, reply still goes out
        if prompt.lower().strip(" ?!.") in ("help", "commands", "menu"):
            await message.reply(embed=help_embed(), mention_author=False)
            return
        heat = parse_heatmap_request(prompt)
        if heat:
            try:
                png, page, pages, total = await make_heatmap(*heat)
                await message.reply(
                    f"{heat[0]} heatmap page {page}/{pages}, {total} pairs best first. "
                    "green up red down, deeper = bigger move."
                    + (f" next: heatmap {heat[0]} {page % pages + 1}" if pages > 1 else ""),
                    file=discord.File(_io.BytesIO(png), filename="heatmap.png"),
                    mention_author=False)
            except Exception:
                await message.reply("heatmap feed is down rn bro, try again in a bit.", mention_author=False)
            return
        low_all = prompt.lower()
        if self.settings.get("prediction_game", True) and (
                "prediction" in low_all or _re.search(r"\bpredict\s+(up|down)\b", low_all)):
            txt = await self.prediction_reply(message, prompt)
            if txt:
                await message.reply(_clip(txt), mention_author=False)
                return
        if any(k in low_all for k in ("session timer", "killzone", "next session")):
            await message.reply(session_text(_dt.datetime.now(NY_TZ)),
                                mention_author=False)
            return
        if wants_roast(prompt) or wants_live_chart(prompt):
            async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
                if wants_roast(prompt):
                    txt = await self.chart_roast_reply(message, prompt)
                    await message.reply(txt[:1900], mention_author=False)
                    return
                got = await self.screenshot_chart_reply(message, prompt)
            if isinstance(got, tuple):
                await message.reply(got[0], file=got[1], mention_author=False)
                return
            if got:
                await message.reply(got, mention_author=False)
                return
        if any(k in prompt.lower() for k in ("economic calendar","calendar headlines","calendar this week","news headlines")):
            try:
                events = await fetch_calendar(self.session)
                await message.reply(_clip(format_calendar(events)), mention_author=False)
            except Exception:
                await message.reply("calendar feed is down rn bro, try again in a bit.", mention_author=False)
            return
        low_prompt = prompt.lower()
        if self.settings["charts"] and not is_trading_question(prompt) and _wants_grid_vs(prompt):
            tf_m = _re.search(r"\b(\d+(?:m|h)|1d|1w|1mo)\b", low_prompt)
            tf = tf_m.group(1) if tf_m else "1h"
            found = [(m.start(), m.group(1))
                     for m in _re.finditer(r"\b(\d+(?:m|h)|1d|1w|1mo)\b", low_prompt)]
            if "grid" in low_prompt:
                # bare numbers in a grid are minutes: eu 15 1h grid = 15m + 1h
                for m in _re.finditer(r"(?<![\w.])(\d{1,3})(?![\w.])", low_prompt):
                    tf_guess = {1:"1m",3:"3m",5:"5m",10:"10m",15:"15m",30:"30m",45:"45m",
                                60:"1h",120:"2h",180:"3h",240:"4h",360:"6h",720:"12h"}.get(int(m.group(1)))
                    if tf_guess:
                        found.append((m.start(), tf_guess))
            all_tfs = []
            for _, t in sorted(found):
                if t not in all_tfs:
                    all_tfs.append(t)
            toks = [t for t in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", prompt)
                    if t.lower() not in ("chart", "grid", "vs", "compare", "send", "show", "bro", "please", "the", "me")
                    and resolve_symbol(t, loose=True)]
            async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
                if "grid" in low_prompt and len(toks) >= 1 and (len(toks) >= 2 or len(all_tfs) >= 2):
                    items = ([(toks[0], t) for t in all_tfs[:6]]
                             if len(toks) == 1 else toks[:6])
                    made = await make_grid(items, tf, opts=await self.chart_opts(toks[0]))
                    if made:
                        names, png = made
                        await message.reply(f"{' · '.join(names)}, one screen bro.",
                            file=discord.File(_io.BytesIO(png), filename="grid.png"), mention_author=False)
                        self.bump("charts"); return
                elif " vs " in low_prompt and len(toks) >= 2:
                    made = await make_compare(toks[0], toks[1], tf,
                                              opts=await self.chart_opts(toks[0]))
                    if made:
                        name_a, name_b, png = made
                        await message.reply(f"{name_a} vs {name_b} {tf}, % change both lines bro.",
                            file=discord.File(_io.BytesIO(png), filename="compare.png"), mention_author=False)
                        self.bump("charts"); return
            await message.reply("compare/grid nahi banya bro, try: chart dxy vs eurusd 1h, or chart grid gold eurusd nas100 btc 1h.", mention_author=False)
            return
        if "alert" in prompt.lower() and not is_trading_question(prompt) and self.settings.get("price_alerts", True):
            low = prompt.lower()
            mine = [a for a in load_alerts() if a["user"] == message.author.id]
            if any(w in low for w in ("my alerts", "list alert", "show alert")):
                txt = ("\n".join(f"{a['symbol']} {a['dir']} {fmt_price(a['price'])}" for a in mine)
                       or "no alerts set bro. try: alert gold 3650")
                await message.reply(_clip(txt), mention_author=False)
                return
            if any(w in low for w in ("remove alert", "delete alert", "clear alert")):
                save_alerts([a for a in load_alerts() if a["user"] != message.author.id])
                await message.reply("your alerts are gone bro.", mention_author=False)
                return
            parsed_alert = parse_alert(prompt)
            if parsed_alert:
                display, target, direction = parsed_alert
                if _alert_cap_reached(mine, message.author.id):
                    await message.reply(
                        f"alert limit bro, max {MAX_ALERTS_PER_USER} per person. "
                        "remove one first: `remove alerts`.",
                        mention_author=False)
                    return
                if not direction:
                    now_price = await last_price(display)
                    direction = "above" if now_price is None or target >= now_price else "below"
                alerts = load_alerts()
                new_alert = {"user": message.author.id,
                             "channel": message.channel.id,
                             "symbol": display, "price": target,
                             "dir": direction}
                if any(all(a.get(k) == new_alert[k] for k in
                           ("user", "symbol", "price", "dir"))
                       for a in alerts):
                    await message.reply("that alert is already set bro.",
                                        mention_author=False)
                    return
                if len(alerts) >= 500:
                    await message.reply("alert list is full rn bro, try later.",
                                        mention_author=False)
                    return
                alerts.append(new_alert)
                save_alerts(alerts)
                await message.reply(
                    f"done bro. i will DM u when {display} goes {direction} {fmt_price(target)}.",
                    mention_author=False)
                return
        # Confirm, never guess: pending pair confirmation yes/no.
        _pending = getattr(self, "_pending_pair", {}).pop(
            (message.channel.id, message.author.id), None)
        if _pending and prompt.strip().lower() in ("yes", "yeah", "yep", "haan", "ok"):
            prompt = f"chart {_pending} 1h"
        elif _pending:
            _pending = None
        # Marked chart route, code only: "check gold 1h now",
        # "supply demand", "chart with markings". Never let the model
        # invent liquidity/fresh zone talk with no chart attached.
        _marked = None
        _low = prompt.lower()
        if self.settings["charts"] and _re.search(
                r"\b(check|analyse|analyze|markings?|supply|demand)\b", _low):
            _sym = None
            for _tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", prompt):
                if _tok.lower() in ("check", "analyse", "analyze", "now",
                                    "supply", "demand", "chart", "with",
                                    "markings", "marking", "your", "side",
                                    "yo", "bro", "please", "the", "no"):
                    continue
                if resolve_symbol(_tok):
                    _sym = _tok
                    break
            if not _sym:
                _sym = getattr(self, "_last_symbol", {}).get(
                    (message.channel.id, message.author.id))
            if _sym:
                _tfm = _re.search(r"\b(\d+\s*(?:m|h|d|w)|1mo)\b", _low)
                _marked = (_sym, _tfm.group(1).replace(" ", "") if _tfm
                           else self.settings.get("chart_tf", "1h"))
        if _marked:
            self._last_symbol = getattr(self, "_last_symbol", {})
            self._last_symbol[(message.channel.id, message.author.id)] = _marked[0]
            try:
                _opts = await self.chart_opts(_marked[0])
                _disp, _cand = await _candles_for(_marked[0], _marked[1], 90)
                _sd = supply_demand(_cand)
                if _sd:
                    _opts["plan_levels"] = [
                        (_sd["supply_hi"], "SUPPLY TOP", (233, 30, 99)),
                        (_sd["supply_lo"], "SUPPLY LOW", (233, 30, 99)),
                        (_sd["demand_hi"], "DEMAND TOP", (46, 230, 107)),
                        (_sd["demand_lo"], "DEMAND LOW", (46, 230, 107))]
                _made = await make_chart(
                    _marked[0], _marked[1], "none",
                    style=self.settings["chart_style"],
                    count=int(self.settings.get("chart_candles", 90)),
                    grid=self.settings.get("chart_grid", True),
                    wide=bool(self.settings.get("chart_wide")), opts=_opts)
            except Exception as e:
                print('marked chart error', repr(e), flush=True)
                _made = None
            if _made and _sd:
                _display, _tf, _png, _last, _change = _made
                _pos = ("inside supply" if _sd["supply_lo"] <= _last <= _sd["supply_hi"]
                        else "inside demand" if _sd["demand_lo"] <= _last <= _sd["demand_hi"]
                        else "between demand and supply, no zone test right now")
                _txt = (f"{_display} {_tf} marked bro. Live {fmt_price(_last)} "
                        f"({_change:+.2f}%), price is {_pos}. "
                        f"Supply {fmt_price(_sd['supply_lo'])} to "
                        f"{fmt_price(_sd['supply_hi'])}, demand "
                        f"{fmt_price(_sd['demand_lo'])} to "
                        f"{fmt_price(_sd['demand_hi'])}. "
                        f"Sell only on rejection in supply, buy only on "
                        f"rejection in demand, middle is no-trade area.")
                await message.reply(_clip(_txt),
                    file=discord.File(_io.BytesIO(_png), filename="chart.png"),
                    mention_author=False)
                self.bump("charts")
                self.bump("replies")
                return
        # Chart intent but pair unclear: ask, do not guess a pair
        # from a random word in the sentence.
        if (self.settings["charts"] and len(prompt.split()) > 4
                and _re.search(r"\b(chart|check|markings?)\b",
                               prompt.lower())):
            _cand = None
            for _tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", prompt):
                _c = corrected_symbol(_tok, loose=True)
                if _c:
                    _cand = _c
                    break
            if _cand:
                self._pending_pair = getattr(self, "_pending_pair", {})
                self._pending_pair[(message.channel.id,
                                    message.author.id)] = _cand
                await message.reply(
                    f"bro pair is not clear, u mean {_cand}? yes or no, "
                    f"or type the pair name.",
                    mention_author=False)
                self.bump("replies")
                return
        chart_req = parse_chart_request(prompt) if self.settings["charts"] else None
        if chart_req:
            self._last_symbol = getattr(self, "_last_symbol", {})
            self._last_symbol[(message.channel.id, message.author.id)] = chart_req[0]
        elif self.settings["charts"] and _re.fullmatch(
                r"\s*(\d+(m|h)+|1d|1w)\s*[.!?]*\s*", prompt.lower()):
            # "4h" on its own after a symbol means that symbol, 4h.
            # Never ask the timeframe back, never answer market closed.
            last = getattr(self, "_last_symbol", {}).get(
                (message.channel.id, message.author.id))
            if last:
                chart_req = parse_chart_request(last + " " + prompt.strip())
        if chart_req and self.settings.get("chart_cooldown"):
            import time as _t
            _last = getattr(self, "_chart_at", {}).get(message.author.id, 0)
            if _t.time() - _last < int(self.settings["chart_cooldown"]):
                await message.reply("easy bro, chart cooldown, wait a bit.", mention_author=False)
                return
            self._chart_at = getattr(self, "_chart_at", {})
            self._chart_at[message.author.id] = _t.time()
        if chart_req:
            async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
                try:
                    made = await make_chart(chart_req[0],
                                            chart_req[1] if chart_req[1] != "1h" or "1h" in prompt.lower() else self.settings["chart_tf"],
                                            chart_req[2] if chart_req[2] != "none" else self.settings.get("chart_indicator", "none"),
                                            style="light" if chart_req[4] else self.settings["chart_style"],
                                            count=150 if (chart_req[3] or self.settings.get("chart_wide")) else int(self.settings.get("chart_candles", 90)),
                                            grid=chart_req[5] and self.settings.get("chart_grid", True), wide=chart_req[3] or bool(self.settings.get("chart_wide")), opts=await self.chart_opts(chart_req[0]))
                except Exception as e:
                    print('chart error', repr(e), flush=True)
                    made = None
            if made:
                display, tf, png, last, change = made
                _pct = f" ({change:+.2f}%)" if self.settings.get("caption_pct", True) else ""
                note = typo_note(chart_req[0])
                cap = (f"{display} {tf}, {fmt_price(last)}{_pct}."
                       if self.settings.get("chart_caption") == "plain"
                       else f"{display} {tf}, {fmt_price(last)}{_pct}. here u go, now talk.")
                if note:
                    cap = note + " " + cap
                await message.reply(cap,
                    file=discord.File(_io.BytesIO(png), filename="chart.png"),
                    mention_author=False)
                self.bump("charts")
                return
            await message.reply("no chart for that symbol bro, try /chart gold 1h.",
                                mention_author=False)
            return
        # Trading question ("can we sell gold from 3588"): answer first.
        # Chart is made now only for its live price, attached after the
        # answer below, never sent instead of an answer.
        answer_chart = None
        price_context = ""
        q_req = question_chart_request(prompt) if self.settings["charts"] else None
        if not q_req and self.settings["charts"] and _re.search(
                r"\b(analyze|analyse|analysis|draw|sell areas?|buy areas?|"
                r"tp|sl|stop loss|take profit|entry|setup|levels?|zone|"
                r"areas?)\b", prompt.lower()):
            # Serious follow-up with no pair named ("analyze it fast",
            # "draw me sell areas"): same pair as last time, fresh
            # live price and chart, never old numbers from memory.
            _last = getattr(self, "_last_symbol", {}).get(
                (message.channel.id, message.author.id))
            if _last:
                q_req = parse_chart_request(
                    _last + " " + str(self.settings.get("chart_tf", "1h")))
        if q_req:
            self._last_symbol = getattr(self, "_last_symbol", {})
            self._last_symbol[(message.channel.id, message.author.id)] = q_req[0]
            cooldown = int(self.settings.get("chart_cooldown") or 0)
            import time as _t
            if not cooldown or _t.time() - getattr(self, "_chart_at", {}).get(message.author.id, 0) >= cooldown:
                try:
                    async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
                        _tf = q_req[1] if q_req[1] != "1h" or "1h" in prompt.lower() else self.settings["chart_tf"]
                        _opts = await self.chart_opts(q_req[0])
                        _side = ("sell" if _re.search(r"\b(sells?|short)\b", prompt.lower())
                                 else "buy" if _re.search(r"\b(buys?|long)\b", prompt.lower())
                                 else getattr(self, "_last_side", {}).get(
                                     (message.channel.id, message.author.id)))
                        _plan, _why, _user_level = None, "", None
                        if _side:
                            self._last_side = getattr(self, "_last_side", {})
                            self._last_side[(message.channel.id,
                                             message.author.id)] = _side
                            try:
                                _disp, _cand = await _candles_for(q_req[0], _tf, 90)
                                _plan, _why = compute_plan(_cand, _side)
                            except Exception:
                                _plan, _why = None, ""
                            _lvl = _re.search(
                                r"\b(\d+\.\d{2,}|\d{3,}(?:\.\d+)?)\b", prompt)
                            _user_level = float(_lvl.group(1)) if _lvl else None
                            if _plan:
                                _opts["plan_levels"] = plan_levels(_plan)
                            if _user_level:
                                _opts["plan_levels"] = (
                                    _opts.get("plan_levels") or []) + [
                                    (_user_level, "YOUR LEVEL",
                                     (38, 198, 218))]
                        answer_chart = await make_chart(
                            q_req[0], _tf,
                            q_req[2] if q_req[2] != "none" else self.settings.get("chart_indicator", "none"),
                            style="light" if q_req[4] else self.settings["chart_style"],
                            count=150 if (q_req[3] or self.settings.get("chart_wide")) else int(self.settings.get("chart_candles", 90)),
                            grid=q_req[5] and self.settings.get("chart_grid", True),
                            wide=q_req[3] or bool(self.settings.get("chart_wide")),
                            opts=_opts)
                except Exception as e:
                    print('answer chart error', repr(e), flush=True)
                    answer_chart = None
                if answer_chart:
                    self._chart_at = getattr(self, "_chart_at", {})
                    self._chart_at[message.author.id] = _t.time()
                    price_context = (
                        f"[live {answer_chart[0]} {answer_chart[1]} price "
                        f"{fmt_price(answer_chart[3])} ({answer_chart[4]:+.2f}%). "
                        f"Answer the trading question first, chart is attached "
                        f"after your answer. Do not invent another price.] ")
                    if _plan:
                        price_context += (
                            f"[code plan from the real {answer_chart[1]} chart, timeframe is {answer_chart[1]} not 4h or any other, use these exact "
                            f"numbers and no others: {plan_text(_plan, fmt_price)}. "
                            f"Zone, entry, SL, TP and RR are already checked. "
                            f"Do not change, round differently or add levels.] ")
                    if _user_level:
                        _where = ("inside the code zone" if _plan and
                                  _plan["zone_lo"] <= _user_level <= _plan["zone_hi"]
                                  else "outside the code zone" if _plan
                                  else "with no clean code zone right now")
                        _rel = ("above" if _user_level > answer_chart[3]
                                else "below" if _user_level < answer_chart[3]
                                else "at")
                        price_context += (
                            f"[user level {fmt_price(_user_level)} is {_rel} "
                            f"the live price. It is marked "
                            f"on the chart as YOUR LEVEL, live price is "
                            f"{fmt_price(answer_chart[3])}, that level is "
                            f"{_where}. Verdict first, fresh from this live "
                            f"chart: is their {_side or 'trade'} from "
                            f"{fmt_price(_user_level)} valid right now, yes "
                            f"or no and why, using only the live price and "
                            f"code plan numbers.] ")
                    elif _side and _why:
                        price_context += (
                            f"[code check: no clean {_side} plan right now, "
                            f"{_why}. Say that plainly and tell them to wait. "
                            f"Do not invent a zone, entry, SL or TP.] ")
        # If they tagged us ON someone else's message (reply-quote), that
        # quoted message IS the topic. Without it we answered blind and
        # AJ caught it: "I just tagged another persons message not my own".
        code_answer = ""
        if answer_chart and '_plan' in dir() and _plan and _side:
            code_answer = plan_answer(
                _plan, _side, answer_chart[3],
                _user_level if '_user_level' in dir() else None, fmt_price,
                logic_q=bool(_re.search(r"\blogic\b|\bwhy\b", prompt.lower())))
        # Recent channel chat so pronouns and follow-ups resolve:
        # memory is per person, so without this the bot had no idea
        # who "him" (the spammer) was and roasted a topic word instead.
        recent_lines = []
        if message.guild is not None:
            try:
                async for _m in message.channel.history(
                        limit=11, before=message):
                    _txt = (_m.content or "").strip()
                    if _txt:
                        recent_lines.append(
                            f"{_m.author.display_name}: {_txt}")
                recent_lines.reverse()
            except Exception:
                recent_lines = []
        ref = message.reference.resolved if message.reference else None
        if ref is None and message.reference and message.reference.message_id:
            try:
                ref = await message.channel.fetch_message(message.reference.message_id)
            except Exception:
                ref = None
        quote_ctx = ""
        if ref is not None and getattr(ref, "author", None) is not None:
            quote_ctx = quoted_context(
                message.author.display_name,
                ref.author.display_name,
                getattr(ref, "content", "") or "",
                ref_is_bot=(ref.author == self.user),
                ref_is_user=(ref.author.id == message.author.id))
        brain_prompt = (price_context + recent_context(recent_lines)
                        + quote_ctx + roast_instruction(prompt) + prompt)
        delay = int(self.settings.get("reply_delay", 0) or 0)
        if delay:
            await asyncio.sleep(delay)
        async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
            reply = code_answer or await self.reply_to(
                message.channel.id,
                message.guild.id if message.guild else None,
                message.author.id, message.author.display_name, brain_prompt,
                memory_prompt=prompt)
        if (not answer_chart and self.settings.get("gifs", True)
                and not any(w in (prompt + reply).lower() for w in
                            ("sad", "cry", "help me", "serious", "sorry", "died", "sick"))
                and (self.settings.get("reaction_type", "emoji") in ("gif", "both")
                     or random.random() < int(self.settings.get("gif_chance", 20)) / 100)):
            gif = pick_gif(prompt + " " + reply,
                           avoid=self.recent_gifs[message.channel.id],
                           mood=self.settings.get("gif_mood", "all"))
            self.recent_gifs[message.channel.id].append(gif)
            try:
                GIF_HISTORY_FILE.write_text(json.dumps(
                    {str(k): list(v) for k, v in self.recent_gifs.items()}))
            except Exception:
                pass
            reply = _clip(reply, 1950 - len(gif) - 1) + "\n" + gif
            self.bump("gifs")
        if answer_chart:
            display, tf, png, last, change = answer_chart
            _pct = f" ({change:+.2f}%)" if self.settings.get("caption_pct", True) else ""
            cap = f"{display} {tf}, {fmt_price(last)}{_pct}."
            text = reply + "\n\n" + cap if len(reply) + len(cap) < 1950 else reply
            await message.reply(_clip(text),
                file=discord.File(_io.BytesIO(png), filename="chart.png"),
                mention_author=bool(self.settings.get("ping_author", False)))
            self.bump("charts")
        else:
            await message.reply(_clip(reply), mention_author=bool(self.settings.get("ping_author", False)))
        self.bump("replies")


def help_embed():
    e = discord.Embed(title="Pepe Lord help",
        description="Tag me or DM me and just talk. Commands below if u want the fancy way.",
        color=0x2EE66B)
    e.add_field(name="Charts", inline=False,
        value="`/chart gold 1h` or tag me: `chart gold 1h`, `eu 15m`, even `guldd 4h`, typos still chart the real pair. Chart always comes, market open or closed.\nTimeframes: 1m 3m 5m 10m 15m 30m 45m 1h 2h 3h 4h 6h 12h 1d 1w 1mo, or any custom one like `17m`, `90m`, `5h`. After a chart just say `4h` for the same pair on 4h.\nFlags: nv no volume, w wide, v volume, r RSI, e EMA, l light, ng no grid.")
    e.add_field(name="Indicators", inline=False,
        value="Add the word, combos work: `chart gold 1h fib`, `chart gold 1h ict`, `chart eurusd 1h fib ict`, `chart gold 1h vwap supertrend`, `chart btc 15m rsi macd`, `chart gold 1h bos-ob`.\nfib = auto Fibonacci on the last swing. ict = HH LL HL LH + BOS + order block + breaker block + valid FVG + killzones. smc = order blocks, FVG, killzones. Also ema, bb, stoch. Default chart stays clean.")
    e.add_field(name="Grid and compare", inline=False,
        value="Grid up to 6 charts: `eu grid 5 15 30 1h 4h 1d` (bare number = minutes) or `chart grid gold eurusd gbpusd nas100 btc eth 1h`.\nCompare: `chart dxy vs eurusd 1h`, both pairs as % change on one chart.")
    e.add_field(name="Price alerts", inline=False,
        value="`alert gold 3650` or `eurusd alert below 1.08`, I DM u when price hits, once. `my alerts` lists them, `remove alerts` clears them.")
    e.add_field(name="/heatmap", inline=False, value="Every pair heatmap, today % change, best pairs first with pages. `/heatmap forex 2`, `/heatmap crypto 3`, or tag me: `heatmap`, `heatmap crypto 2`. Forex from OANDA, crypto live Binance pairs only, delisted ones drop off on their own.")
    e.add_field(name="/news", inline=False,
        value="Today's economic calendar, high and medium impact, New York time. Or tag me with `news`.")
    e.add_field(name="Demo news (admins only)", inline=False,
        value="Tag me in the server: `demo news`. I send a DEMO High impact warning + result to #forex-chat, without pinging everyone.")
    e.add_field(name="/ask question", inline=False, value="Ask anything, get a proper answer with an example. Tagging me works the same. Tell me a fact about u and I remember it.")
    e.add_field(name="/roast member [topic]", inline=False, value="Roast someone, sarcastically.")
    e.add_field(name="Chart Roast", inline=False,
        value="Reply to any chart and tag me: `roast this chart`. Or right-click / long-press the chart > Apps > Roast this chart. No upload needed. I roast the setup, then analyse structure, level, confirm/invalidate and risk. `/chartroast` also works, image optional.")
    e.add_field(name="Screenshot to Chart", inline=False,
        value="Reply to someone's chart and tag me: `live chart`. Or right-click / long-press it > Apps > Live chart from this. No upload needed. I read the symbol off it and send my live chart of the same pair. `/screenshotchart` also works, image optional.")
    e.add_field(name="BTC Prediction Game", inline=False,
        value="`start prediction 15` opens a 15 min round, `predict up` / `predict down` votes, right call +10 pts, `prediction leaderboard` shows points. Or `/predict`.")
    e.add_field(name="Session Timer", inline=False,
        value="Killzone starts (London, NY AM, London close, NY PM, Asian, NY time) post on weekdays. Tag me `killzone` or `/sessions` for the next one.")
    e.add_field(name="/ping", inline=False, value="Check if I am alive.")
    e.add_field(name="/reset", inline=False, value="Clear my memory for this channel.")
    e.add_field(name="/mode level", inline=False, value="Admins only. Sarcasm level: mild, full or savage.")
    e.add_field(name="Purge (admins only)", inline=False, value="Tag me `purge 15` or `/purge 15`: last 15 messages deleted, anyone's, max 100. `purge 15 @user` only that user. Pinned messages stay.")
    e.add_field(name="Trading questions", inline=False,
        value="Ask like `gold buy or sell?`, `can we sell gold from 3588` or `EURUSD setup?` I answer first, SMC/ICT style, chart attached after the answer, never chart-only. No sure-shot calls, ever.")
    e.set_footer(text="Tradingo x Pepe Lord")
    return e

async def _purge(channel, count, user_id=None, before=None):
    """Delete last `count` messages (any author, or one user).
    Pinned skipped, 14-day bulk limit respected. Returns
    (deleted, skipped_old). Admin check is the caller's job."""
    count = max(1, min(100, int(count)))
    cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=14)
    targets, skipped_old = [], 0
    async for m in channel.history(limit=500, before=before):
        if user_id and m.author.id != user_id:
            continue
        if m.pinned:
            continue
        if m.created_at < cutoff:
            skipped_old += 1
            continue
        targets.append(m)
        if len(targets) >= count:
            break
    deleted = 0
    if targets:
        try:
            await channel.delete_messages(targets)
            deleted = len(targets)
        except Exception:
            for m in targets:
                try:
                    await m.delete()
                    deleted += 1
                except Exception:
                    pass
    return deleted, skipped_old


bot = PepeLordBot()


async def _slash_blocked(interaction) -> bool:
    """Slash commands obey the same guards as tagged messages."""
    if bot._guard_blocked(interaction.user.id,
                          interaction.user.display_name,
                          interaction.channel_id,
                          interaction.guild_id is None):
        await interaction.response.send_message(
            "not rn bro, I am paused or this channel is off limits.",
            ephemeral=True)
        return True
    return False


@bot.tree.command(name="help", description="All commands and how to use them")
async def help_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=help_embed())


@bot.tree.command(name="heatmap", description="All-pairs heatmap, today % change")
@app_commands.describe(market="forex (OANDA) or crypto (live Binance pairs)",
                       page="Page number, best pairs first")
@app_commands.choices(market=[
    app_commands.Choice(name="forex", value="forex"),
    app_commands.Choice(name="crypto", value="crypto")])
async def heatmap_cmd(interaction: discord.Interaction,
                      market: app_commands.Choice[str] = None, page: int = 1):
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    market = market.value if market else "forex"
    try:
        png, page, pages, total = await make_heatmap(market, max(1, page))
        await interaction.followup.send(
            f"{market} heatmap page {page}/{pages}, {total} pairs best first. "
            "green up red down, deeper = bigger move."
            + (f" next: /heatmap {market} {page % pages + 1}" if pages > 1 else ""),
            file=discord.File(_io.BytesIO(png), filename="heatmap.png"))
    except Exception:
        await interaction.followup.send("heatmap feed is down rn bro, try again in a bit.")


@bot.tree.command(name="ask", description="Ask PepeLord something, get a sarcastic answer")
@app_commands.describe(question="What do you want to ask?")
async def ask(interaction: discord.Interaction, question: str):
    if await _slash_blocked(interaction):
        return
    if not bot.limiter.allow(interaction.user.id,
                             bot.settings.get("rate_limit")):
        await interaction.response.send_message(
            "That much love in one minute? Breathe a little.", ephemeral=True)
        return
    await interaction.response.defer()
    reply = await bot.reply_to(interaction.channel_id,
                               interaction.guild_id,
                               interaction.user.id,
                               interaction.user.display_name, question)
    await interaction.followup.send(_clip(
        f"**{interaction.user.display_name}:** {_clip(question, 500)}\n{reply}"))


@bot.tree.command(name="roast", description="Roast someone, sarcastically")
@app_commands.describe(member="Who gets roasted?", topic="About what? (optional)")
async def roast(interaction: discord.Interaction, member: discord.Member, topic: str = ""):
    if await _slash_blocked(interaction):
        return
    if member.bot:
        await interaction.response.send_message(
            "Roasting a bot? Bold. It does not even have feelings to hurt.", ephemeral=True)
        return
    if not bot.limiter.allow(interaction.user.id,
                             bot.settings.get("rate_limit")):
        await interaction.response.send_message(
            "That much love in one minute? Breathe a little.", ephemeral=True)
        return
    await interaction.response.defer()
    prompt = f"Roast {member.display_name}" + (f" about this: {topic}" if topic else
                                                ", light friendly roast.")
    reply = await bot.reply_to(interaction.channel_id, interaction.guild_id,
                               interaction.user.id,
                               interaction.user.display_name, prompt)
    await interaction.followup.send(_clip(f"{member.mention} {reply}"))


@bot.tree.command(name="reset", description="Clear the bot memory for this channel (admin only)")
@app_commands.default_permissions(administrator=True)
async def reset(interaction: discord.Interaction):
    if interaction.guild_id is not None and not _is_admin(interaction):
        await interaction.response.send_message(
            "admins only bro, memory stays.", ephemeral=True)
        return
    for key in [k for k in bot.memory if k[0] == interaction.channel_id]:
        bot.memory.pop(key, None)
    await interaction.response.send_message(
        "Memory cleared. I remember nothing now, you forget the old stuff too.",
        ephemeral=True)


@bot.tree.command(name="mode", description="Set the sarcasm level (admin only)")
@app_commands.describe(level="mild, full or savage")
@app_commands.choices(level=[
    app_commands.Choice(name="mild", value="mild"),
    app_commands.Choice(name="full", value="full"),
    app_commands.Choice(name="savage", value="savage"),
])
@app_commands.default_permissions(administrator=True)
async def mode(interaction: discord.Interaction, level: app_commands.Choice[str]):
    if interaction.guild_id is not None and not _is_admin(interaction):
        await interaction.response.send_message(
            "admins only bro.", ephemeral=True)
        return
    bot.modes[interaction.guild_id or 0] = level.value
    await interaction.response.send_message(
        f"Sarcasm level is now **{level.value}**. Whatever happens next, you asked for it.")


@bot.tree.command(name="purge", description="Delete last N messages (admin only)")
@app_commands.describe(count="How many messages, max 100",
                       user="Only this user's messages (optional)")
@app_commands.default_permissions(administrator=True)
async def purge_cmd(interaction: discord.Interaction, count: int,
                    user: discord.Member = None):
    if interaction.guild_id is None or not _is_admin(interaction):
        await interaction.response.send_message(
            "admins only bro, purge stays locked.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        deleted, old = await _purge(
            interaction.channel, count,
            user_id=user.id if user else None)
    except Exception:
        await interaction.followup.send(
            "purge failed bro, check my Manage Messages permission here.",
            ephemeral=True)
        return
    await interaction.followup.send(
        f"{deleted} msgs purged bro."
        + (f" {old} too old, Discord will not bulk delete those." if old else ""),
        ephemeral=True)


@bot.tree.command(name="chart", description="Get a live chart, Alpha style")
@app_commands.describe(symbol="gold, BTC, EURUSD, XAUUSD, NAS100...",
                       timeframe="Candle timeframe")
@app_commands.choices(timeframe=[app_commands.Choice(name=t, value=t)
                                 for t in TIMEFRAMES])
@app_commands.describe(indicator="EMA, RSI, both or none",
                       style="Dark or light chart",
                       kind="Candles or line")
@app_commands.choices(
    indicator=[app_commands.Choice(name=n, value=v) for n, v in
               [("None (default)", "none"), ("EMA", "ema"),
                ("EMA + RSI", "ema+rsi"), ("EMA + Volume", "ema+volume"),
                ("EMA + RSI + Volume", "ema+rsi+volume"),
                ("RSI only", "rsi"), ("Volume only", "volume"),
                ("Bollinger Bands", "bb"), ("EMA + Bollinger", "ema+bb"),
                ("MACD", "macd"), ("EMA + MACD", "ema+macd"),
                ("SMC / ICT", "smc"), ("SMC + EMA", "smc+ema"),
                ("VWAP", "vwap"), ("Supertrend", "supertrend"), ("Fibonacci", "fib"), ("ICT", "ict"),
                ("Stochastic", "stoch"), ("EMA + VWAP", "ema+vwap"), ("BOS-OB", "bosob"),
                ("All indicators", "ema+rsi+volume+bb+macd")]],
    style=[app_commands.Choice(name=n, value=v) for n, v in
           [("Dark", "dark"), ("Light", "light")]],
    kind=[app_commands.Choice(name=n, value=v) for n, v in
          [("Candles", "candles"), ("Line", "line")]],
    candles=[app_commands.Choice(name=n, value=v) for n, v in
             [("50 candles", 50), ("90 candles (default)", 90),
              ("150 candles", 150), ("200 candles", 200)]],
    grid=[app_commands.Choice(name=n, value=v) for n, v in
          [("Grid on (default)", "on"), ("Grid off", "off")]])
async def chart(interaction: discord.Interaction, symbol: str,
                timeframe: app_commands.Choice[str] = None,
                indicator: app_commands.Choice[str] = None,
                style: app_commands.Choice[str] = None,
                kind: app_commands.Choice[str] = None,
                candles: app_commands.Choice[int] = None,
                grid: app_commands.Choice[str] = None):
    tf = timeframe.value if timeframe else "1h"
    ind = indicator.value if indicator else "none"
    sty = style.value if style else "dark"
    count = candles.value if candles else 90
    grd = (grid.value == "on") if grid else True
    wide = False
    # people type the whole thing in symbol: "btc 1h nv w" - parse it like a tag
    if " " in (symbol or "").strip():
        parsed = parse_chart_request("chart " + symbol)
        if parsed:
            symbol, ptf, pind, wide, light, pgrid = parsed
            if not timeframe:
                tf = ptf
            if not indicator:
                ind = pind
            if light and not style:
                sty = "light"
            if not grid:
                grd = pgrid
            if wide and not candles:
                count = 150
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    try:
        made = await make_chart(symbol, tf, ind, sty,
                                kind.value if kind else "candles",
                                count, grd, wide, opts=await bot.chart_opts(symbol))
    except Exception:
        made = None
    if not made:
        await interaction.followup.send(
            "no chart found bro. try gold, BTC, ETH, EURUSD, GBPJPY, NAS100, "
            "oil type symbols.")
        return
    display, tf, png, last, change = made
    note = typo_note(symbol)
    await interaction.followup.send(
        (note + " " if note else "")
        + f"{display} {tf}, {fmt_price(last)}" + (f" ({change:+.2f}%)" if bot.settings.get("caption_pct", True) else "") + ". here u go, now talk.",
        file=discord.File(_io.BytesIO(png), filename="chart.png"))
    bot.bump("charts")


@bot.tree.command(name="news", description="Today's economic calendar, New York time")
async def news(interaction: discord.Interaction):
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    try:
        events = await fetch_calendar(bot.session)
        await interaction.followup.send(_clip(format_calendar(events)))
    except Exception:
        await interaction.followup.send("calendar feed is down rn bro, try again in a bit.")


@bot.tree.command(name="ping", description="Check if the bot is alive")
async def ping(interaction: discord.Interaction):
    brain = bot.brain
    status = (f"Gemini {'set' if brain and brain.gemini_key else 'missing'}, "
              f"Groq {'set' if brain and brain.groq_key else 'missing'}")
    await interaction.response.send_message(
        f"Alive, {round(bot.latency * 1000)}ms. Brain: {status}.", ephemeral=True)


async def _roast_interaction(interaction, image=None, note="", message=None):
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    got, src = await bot._interaction_image(interaction, image, message)
    if not got:
        await interaction.followup.send(
            "Reply to the chart and tag me `roast this chart`, or "
            "right-click / long-press the chart > Apps > Roast this "
            "chart. No upload needed bro.")
        return
    reply = await bot.roast_image(interaction.guild_id,
                                  interaction.user.display_name, got, note)
    # Slash has no reply reference, so say which chart was picked.
    prefix = (f"Roasting this chart: {src.jump_url}\n"
              if src is not None and message is None and image is None
              and getattr(src, "jump_url", None) else "")
    await interaction.followup.send((prefix + reply)[:1900])


async def _screenshot_interaction(interaction, image=None, message=None):
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    got, src = await bot._interaction_image(interaction, image, message)
    if not got:
        await interaction.followup.send(
            "Reply to the chart and tag me `live chart`, or "
            "right-click / long-press the chart > Apps > Live chart "
            "from this. No upload needed bro.")
        return
    out = await bot.screenshot_image_reply(got)
    if isinstance(out, tuple):
        prefix = (f"From this chart: {src.jump_url}\n"
                  if src is not None and message is None and image is None
                  and getattr(src, "jump_url", None) else "")
        await interaction.followup.send(_clip(prefix + out[0]), file=out[1])
    else:
        await interaction.followup.send(out[:1900])


@bot.tree.command(name="chartroast",
                  description="Roast + analyse a chart (no upload needed)")
@app_commands.describe(
    image="Optional, skip it and I use the latest chart in this channel",
    note="Anything to add? (optional)")
async def chartroast_cmd(interaction: discord.Interaction,
                         image: discord.Attachment | None = None,
                         note: str = ""):
    await _roast_interaction(interaction, image, note)


@bot.tree.command(name="screenshotchart",
                  description="Live chart from a screenshot (no upload needed)")
@app_commands.describe(
    image="Optional, skip it and I use the latest chart in this channel")
async def screenshotchart_cmd(interaction: discord.Interaction,
                              image: discord.Attachment | None = None):
    await _screenshot_interaction(interaction, image)


@bot.tree.context_menu(name="Roast this chart")
async def roast_context(interaction: discord.Interaction,
                        message: discord.Message):
    await _roast_interaction(interaction, message=message)


@bot.tree.context_menu(name="Live chart from this")
async def live_context(interaction: discord.Interaction,
                       message: discord.Message):
    await _screenshot_interaction(interaction, message=message)


@bot.tree.command(name="predict", description="BTC up/down prediction game")
@app_commands.describe(action="start, up, down or leaderboard",
                       minutes="Round length when starting (default 15)")
@app_commands.choices(action=[
    app_commands.Choice(name="start", value="start"),
    app_commands.Choice(name="up", value="up"),
    app_commands.Choice(name="down", value="down"),
    app_commands.Choice(name="leaderboard", value="leaderboard")])
async def predict_cmd(interaction: discord.Interaction,
                      action: app_commands.Choice[str], minutes: int = 15):
    if await _slash_blocked(interaction):
        return
    await interaction.response.defer()
    prompt = {"start": f"start prediction {minutes}",
              "leaderboard": "prediction leaderboard"}.get(
                  action.value, f"predict {action.value}")

    class _Msg:  # reuse the mention path, same rules, one code path
        author = interaction.user
        channel = interaction.channel
    await interaction.followup.send(_clip(
        await bot.prediction_reply(_Msg(), prompt) or "Try /predict start."))


@bot.tree.command(name="sessions", description="Killzone session timer, New York time")
async def sessions_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(
        session_text(_dt.datetime.now(NY_TZ)))


def kill_other_bot_processes(proc_root="/proc"):
    """Altare zero-downtime deploy leaves the old bot process alive
    beside the new one: duplicate replies, dashboard port held by
    old code. Kill any other python bot.py/run.py process."""
    import signal
    killed = []
    # Never kill ourselves or our own parent chain: the first
    # version killed the supervisor and the app exited 143.
    protected = {os.getpid()}
    _pid = os.getpid()
    for _ in range(10):
        try:
            with open(os.path.join(proc_root, str(_pid), "stat")) as f:
                _ppid = int(f.read().rsplit(") ", 1)[1].split()[1])
        except Exception:
            break
        if _ppid <= 1 or _ppid in protected:
            break
        protected.add(_ppid)
        _pid = _ppid
    try:
        entries = os.listdir(proc_root)
    except Exception:
        return killed
    for name in entries:
        if not name.isdigit() or int(name) in protected:
            continue
        try:
            with open(os.path.join(proc_root, name, "cmdline"), "rb") as f:
                cmd = f.read().decode("utf-8", "ignore")
        except Exception:
            continue
        args = [a for a in cmd.split("\x00") if a]
        if args and "python" in args[0] and any(
                a.endswith(("bot.py", "run.py")) for a in args[1:]):
            try:
                os.kill(int(name), signal.SIGTERM)
                killed.append(int(name))
            except Exception:
                pass
    return killed


def main():
    _killed = kill_other_bot_processes()
    if _killed:
        log.info("Killed old bot process(es): %s", _killed)
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Put it in the host env vars.")
    bot.run(token)


if __name__ == "__main__":
    main()
