"""PepeLord admin dashboard.

Runs inside the bot process on the host's public port (SERVER_PORT).
Admin logs in with DASHBOARD_PASSWORD from the host variables.
Controls apply live, no restart: sarcasm level, pause, reactions,
charts, rate limit, memory clear. Settings persist to settings.json.
"""

import asyncio
import hashlib
import hmac
import json
import math
import os
import re
import time

import aiohttp
from aiohttp import web

def merge_usage(dst: dict, src) -> dict:
    """Merge another host's usage counts in place, keeping the higher
    number per day and kind so a stale host can never lower counts.
    In place matters: Brain holds this same dict."""
    if isinstance(src, dict):
        for day, kinds in src.items():
            if not (isinstance(day, str) and isinstance(kinds, dict)):
                continue
            for kind, val in kinds.items():
                if isinstance(kind, str) and isinstance(val, int) and val >= 0:
                    cur = dst.setdefault(day, {})
                    cur[kind] = max(cur.get(kind, 0), val)
    while len(dst) > 30:
        del dst[min(dst)]
    return dst


SILLYDEV_SERVER = "775398fd"
ALTARE_SERVER = "f02bf670-f87c-4af4-9753-4ae424bff55e"


async def _power(host, signal):
    """Start/stop one host through its panel API. True on success."""
    async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)) as s:
        if host == "SillyDev":
            token = os.getenv("SILLYDEV_API_TOKEN", "").strip()
            r = await s.post(
                "https://sillydev.co.uk/panel/api/client/servers/"
                f"{SILLYDEV_SERVER}/power",
                json={"signal": signal},
                headers={"Authorization": f"Bearer {token}",
                         "Accept": "application/json"})
            return r.status in (200, 204)
        token = os.getenv("ALTARE_TOKEN", "").strip()
        head = {"Authorization": f"Bearer {token}"}
        r = await s.get("https://console.altare.gg/api/api-tokens/self",
                        headers=head)
        if r.status != 200:
            return False
        team = ((await r.json()).get("team") or {}).get("id", "")
        r = await s.post(
            f"https://console.altare.gg/api/tenants/{team}"
            f"/servers/{ALTARE_SERVER}/power",
            json={"signal": signal}, headers=head)
        return r.status in (200, 201, 202, 204)



SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "settings.json")
DEFAULTS = {"mode": "full", "paused": False, "reactions": True,
            "charts": True, "rate_limit": 6, "length": "short",
            "slang": "light", "humble": True, "brain": "auto",
            "chart_style": "dark", "chart_tf": "1h",
            "presence": "your bad takes", "memory_size": 12,
            "typing": True, "dm_replies": True, "reply_to_bot": False,
            "chart_candles": 90, "chart_indicator": "none",
            "extra_instructions": "", "banned_words": "",
            "gifs": True, "gif_chance": 20, "learning": True,
            "nav_shape": "pill", "nav_pill": "none",
            "nav_anim": "elastic", "nav_labels": True, "nav_bar": "dark", "nav_icon": "green",
            "warmth": "normal", "emoji": "sometimes",
            "trading_focus": "balanced", "reaction_chance": 100,
            "ping_author": False, "chart_grid": True,
            "chart_wide": False, "chart_caption": "funny",
            "reply_delay": 0, "gif_mood": "all",
            "reaction_type": "emoji", "channel_lock": False,
            "quiet_hours": "off", "muted_users": "",
            "roast_target": "plan", "admin_mode": True,
            "catchphrase": "sometimes", "confidence": "balanced",
            "question_style": "direct",
            "language_mix": "english", "mood": "normal", "nav_style": "glass", "nav_frost": False,
            "nav_frost_level": 50, "admin_names_aj": "AJ, AJ, AJ, Boss, Boss Man",
            "admin_names_crowley": "Crowley", "admin_name_freq": "sometimes",
            "chart_watermark": True, "chart_watermark_size": "normal", "chart_watermark_bottom": True, "news_auto": True, "chart_watermark_opacity": 40, "chart_watermark_size_pct": 100,
            "chart_sessions": False, "chart_size": "Sharp",
            "caption_pct": True, "chart_cooldown": 0, "chart_news": False, "price_alerts": True, "sched_posts": True,
            "session_timer": True, "prediction_game": True, "deez_replies": True,
            "kz_asian": "Asian|20:00|00:00|#26c6da|35|1", "kz_london": "London|02:00|05:00|#ab47bc|35|1",
            "kz_nyam": "NY AM|07:00|10:00|#2ee66b|35|1", "kz_ldnclose": "LDN Close|10:00|12:00|#ffa726|35|1",
            "kz_nypm": "NY PM|13:30|16:00|#ec407a|35|1", "kz_names": 1, "kz_tint": 7,
            "ict_buob": "#2ee66b|5|#2ee66b|45|16|#2ee66b|100|1", "ict_beob": "#ff5252|5|#ff5252|45|16|#ff5252|100|1",
            "ict_bubb": "#00bfa5|5|#00bfa5|45|16|#00bfa5|100|1", "ict_bebb": "#ff9100|5|#ff9100|45|16|#ff9100|100|1",
            "ict_fvg": "#ffffff|6|#ffffff|0|12|#ffffff|100|1", "ict_extend": 20, "ict_max": 6, "ict_labels": 1,
            "fib_levels": "0,0.5,0.62,0.705,0.79,0.886,1,1.1",
            "smc_killzones": True, "smc_fvg": True, "smc_ob": True,
            "smc_bos": True, "smc_eq": True, "smc_premium": False,
            "smc_labels": True, "smc_max": 3,
            "smc_killzones_opacity": 10, "smc_fvg_opacity": 15,
            "smc_ob_opacity": 15, "smc_bos_opacity": 80,
            "smc_eq_opacity": 85, "smc_premium_opacity": 70,
            "smc_labels_opacity": 100, "kz_design": "timeline", "ses_design": "timeline", "wm_position": "bottom-left", "wm_colour": "auto", "wm_rotation": "straight", "wm_shadow": False, "pair_wm": True, "pair_wm_design": "big-bottom", "pair_wm_position": "bottom-left", "pair_wm_size": 100, "pair_wm_opacity": 18, "pair_wm_colour": "auto"}
STARTED = time.time()


_ENUMS = {
    "mode": ("mild", "full", "savage"), "length": ("short", "medium"),
    "slang": ("none", "light", "normal"), "brain": ("auto", "gemini", "groq"),
    "chart_style": ("dark", "light"), "chart_tf": ("15m", "1h", "4h", "1d"),
    "nav_shape": ("pill", "rounded", "square"),
    "nav_pill": ("panel", "outline", "none", "green", "cyan", "pink"),
    "nav_anim": ("elastic", "smooth", "none"),
    "nav_bar": ("dark", "black", "grey"),
    "nav_icon": ("green", "white", "cyan", "pink"),
    "warmth": ("chill", "normal", "warm"),
    "emoji": ("none", "sometimes", "often"),
    "trading_focus": ("smc", "balanced", "priceaction"),
    "chart_caption": ("funny", "plain"),
    "chart_watermark_size": ("small", "normal", "large"),
    "chart_size": ("Fast", "Sharp", "Max 4K"), "gif_mood": ("all", "funny"),
    "reaction_type": ("emoji", "gif", "both"),
    "quiet_hours": ("off", "night"),
    "roast_target": ("plan", "person", "both"),
    "admin_name_freq": ("never", "sometimes", "often"),
    "catchphrase": ("never", "sometimes", "often"),
    "confidence": ("careful", "balanced", "sure"),
    "question_style": ("direct", "ask"), "language_mix": ("english", "desi"),
    "mood": ("normal", "happy", "tired", "savage"),
    "nav_style": ("glass", "liquid", "bubble"),
    "kz_design": ("timeline", "open", "fields", "terminal"),
    "ses_design": ("timeline", "open", "chain", "fields", "terminal"),
    "wm_position": ("bottom-left", "bottom-right", "center", "top-right"),
    "wm_colour": ("auto", "white", "black", "green", "grey"),
    "wm_rotation": ("straight", "diagonal"),
    "pair_wm_design": ("big-bottom", "right-vertical", "center", "top-right", "outline"),
    "pair_wm_position": ("bottom-left", "bottom-right", "center", "right"),
    "pair_wm_colour": ("auto", "white", "black", "green", "grey"),
}
_FREE = {"presence": 60, "extra_instructions": 300, "banned_words": 200,
         "muted_users": 300, "admin_names_aj": 200,
         "admin_names_crowley": 200}
_INT_SETS = {"chart_candles": (50, 90, 150, 200),
             "gif_chance": (10, 20, 35, 50),
             "reaction_chance": (25, 50, 75, 100),
             "chart_cooldown": (0, 15, 30, 60), "reply_delay": (0, 2, 5)}
_INT_RANGES = {"rate_limit": (1, 30), "memory_size": (0, 24),
               "nav_frost_level": (0, 100),
               "chart_watermark_size_pct": (50, 400),
               "chart_watermark_opacity": (0, 100), "kz_names": (0, 1),
               "kz_tint": (0, 100), "ict_extend": (0, 60),
               "ict_max": (1, 20), "ict_labels": (0, 1),
               "smc_max": (1, 6),
               "smc_killzones_opacity": (0, 100),
               "smc_fvg_opacity": (0, 100), "smc_ob_opacity": (0, 100),
               "smc_bos_opacity": (0, 100), "smc_eq_opacity": (0, 100),
               "smc_premium_opacity": (0, 100),
               "smc_labels_opacity": (0, 100), "pair_wm_size": (50, 400), "pair_wm_opacity": (0, 100)}
_HEX = re.compile(r"#[0-9a-fA-F]{6}$")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d$")


def _clean_setting(key, value, _normalize_fib=False):
    """One setting, cleaned, or ValueError. Shared by the settings
    endpoint, host sync and load, so a value the dashboard would never
    accept (wrong type, enum, kz/ict/fib shape, markup in a colour)
    cannot sneak in through sync or a hand-edited settings.json."""
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(key)
        return value
    if isinstance(default, int):
        if isinstance(value, bool):
            raise ValueError(key)
        if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
            value = int(value)
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int):
            raise ValueError(key)
        if key in _INT_SETS:
            if value not in _INT_SETS[key]:
                raise ValueError(key)
            return value
        lo, hi = _INT_RANGES[key]
        return max(lo, min(hi, value))
    if isinstance(default, float):
        if isinstance(value, bool):
            raise ValueError(key)
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(key)
        if not math.isfinite(value):
            raise ValueError(key)
        return max(0.1, min(20.0, value))
    if not isinstance(value, str):
        raise ValueError(key)
    if key == "chart_size":
        value = {"hd": "Fast", "fast": "Fast", "fhd": "Sharp",
                 "sharp": "Sharp", "4k": "Max 4K", "max": "Max 4K",
                 "max4k": "Max 4K"}.get(value.strip().lower(), value)
    if key in _ENUMS:
        if value not in _ENUMS[key]:
            raise ValueError(key)
        return value
    if key in _FREE:
        value = value[:_FREE[key]]
        return value or "your bad takes" if key == "presence" else value
    if key == "chart_indicator":
        parts = value.split("+")
        allowed = ("ema", "rsi", "volume", "bb", "macd", "vwap",
                   "supertrend", "fib", "ict", "smc", "stoch", "swing",
                   "bosob")
        if value != "none" and (not parts or len(set(parts)) != len(parts)
                                or any(x not in allowed for x in parts)):
            raise ValueError(key)
        return value
    if key.startswith("kz_"):
        a = value.split("|")
        if len(a) not in (5, 6) or not a[0].strip() or len(a[0]) > 24 \
                or any(c in a[0] for c in '<>"\'') \
                or not _TIME.match(a[1]) or not _TIME.match(a[2]) \
                or not _HEX.match(a[3]) \
                or not a[4].isdigit() or not 0 <= int(a[4]) <= 100 \
                or (len(a) == 6 and a[5] not in ("0", "1")):
            raise ValueError(key)
        return value
    if key.startswith("ict_"):
        a = value.split("|")
        if len(a) == 3:  # old hex|opacity|show
            ok = _HEX.match(a[0]) and a[1].isdigit() \
                and 0 <= int(a[1]) <= 100 and a[2] in ("0", "1")
        elif len(a) == 8:  # bg|op|outline|op|textsize|textcolor|op|show
            ok = all(_HEX.match(a[i]) for i in (0, 2, 5)) \
                and all(a[i].isdigit() and 0 <= int(a[i]) <= 100
                        for i in (1, 3, 6)) \
                and a[4].isdigit() and 8 <= int(a[4]) <= 40 \
                and a[7] in ("0", "1")
        else:
            ok = False
        if not ok:
            raise ValueError(key)
        return value
    if key == "fib_levels":
        try:
            nums = [float(x) for x in value.split(",") if x.strip()]
        except ValueError:
            raise ValueError(key)
        if not nums or len(nums) > 12 or any(
                not math.isfinite(n) or not -1 <= n <= 2 for n in nums):
            raise ValueError(key)
        return ",".join(str(n) for n in nums) if _normalize_fib else value
    raise ValueError(key)


def load_settings() -> dict:
    settings = dict(DEFAULTS)
    settings["_rev"] = 0
    try:
        with open(SETTINGS_FILE, "rb") as fh:
            raw = fh.read()
    except Exception:
        return settings
    try:
        saved = json.loads(raw)
        if not isinstance(saved, dict):
            raise ValueError("settings file is not an object")
    except Exception:
        # Keep the corrupt file: falling back to defaults and then
        # saving over it used to destroy whatever was recoverable.
        if raw.strip():
            backup = SETTINGS_FILE + ".corrupt"
            if os.path.exists(backup):
                backup += f".{int(time.time())}"
            try:
                with open(backup, "wb") as fh:
                    fh.write(raw)
            except Exception:
                pass
        return settings
    for key in DEFAULTS:
        if key in saved:
            try:
                settings[key] = _clean_setting(key, saved[key])
            except ValueError:
                pass  # one bad value keeps its default, rest still loads
    rev = saved.get("_rev")
    if isinstance(rev, int) and not isinstance(rev, bool) and rev >= 0:
        settings["_rev"] = rev
    return settings


def save_settings(settings: dict) -> bool:
    """Atomic save. False means the settings are only in memory, so a
    host switch must not trust this host to keep them."""
    try:
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(settings, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, SETTINGS_FILE)
        return True
    except Exception:
        return False


def _password() -> str:
    return os.getenv("DASHBOARD_PASSWORD", "").strip()


def _eq(a, b) -> bool:
    """compare_digest on bytes: str comparison raises on non-ASCII."""
    return hmac.compare_digest(str(a).encode(), str(b).encode())


def _sync_token() -> str:
    return hmac.new(_password().encode(), b"pepelord-sync",
                    hashlib.sha256).hexdigest()


def _token() -> str:
    """Login cookie value with its expiry baked in and signed, so a
    leaked cookie dies in 30 days instead of working forever."""
    exp = int(time.time()) + 30 * 24 * 3600
    sig = hmac.new(_password().encode(), f"pepelord-admin:{exp}".encode(),
                   hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _valid_token(value) -> bool:
    exp, dot, sig = str(value or "").partition(".")
    if not dot or not exp.isdigit() or not _password():
        return False
    exp = int(exp)
    if not time.time() < exp <= time.time() + 30 * 24 * 3600 + 60:
        return False
    want = hmac.new(_password().encode(), f"pepelord-admin:{exp}".encode(),
                    hashlib.sha256).hexdigest()
    return _eq(sig, want)


def _authed(request) -> bool:
    return bool(_password()) and _valid_token(
        request.cookies.get("pepelord_admin", ""))


HOST_URLS = {"SillyDev": "https://pepelord-admin.sillydev.app/",
             "Altare": "https://pepelord-backup.go.altare.global/"}


def _here() -> str:
    """Canonical host name, or '' when HOST_NAME is not set to a known
    host. Guessing here used to sync a host to itself and then stop
    the wrong one, so unknown means no switch and no push."""
    name = os.getenv("HOST_NAME", "").strip().lower()
    if name.startswith("silly"):
        return "SillyDev"
    if name.startswith("altare"):
        return "Altare"
    return ""


def _other(host: str) -> str:
    return "Altare" if host == "SillyDev" else "SillyDev"


def _settings_hash(settings: dict) -> str:
    clean = {k: settings.get(k, v) for k, v in DEFAULTS.items()}
    return hashlib.sha256(json.dumps(
        clean, sort_keys=True, default=str).encode()).hexdigest()


def _sync_payload(bot) -> dict:
    return {"settings": dict(bot.settings),
            "usage": getattr(bot, "usage", {}),
            "lessons": getattr(bot, "learn_lessons", []),
            "facts": getattr(bot, "learn_facts", {})}


def apply_sync(bot, data) -> tuple[bool, str]:
    """Apply settings pushed/pulled from the other host.

    A revision counter stops a stale host (old settings.json, delayed
    push, dashboard opened on the standby mid-switch) from overwriting
    newer settings. Equal revisions only apply when they carry the same
    values (the switch handover re-push) or this host is still at rev 0
    (first sync onto a fresh host): two hosts that both edited at the
    same revision must not silently overwrite each other.
    """
    if not isinstance(data, dict) or not isinstance(
            data.get("settings"), dict):
        return False, "bad payload"
    incoming = data["settings"]
    try:
        cleaned = {key: _clean_setting(key, incoming[key])
                   for key in DEFAULTS if key in incoming}
    except ValueError:
        return False, "bad payload"
    lessons = data.get("lessons") or []
    facts = data.get("facts") or {}
    if not isinstance(lessons, list) or not isinstance(facts, dict):
        return False, "bad payload"
    lessons = [x for x in lessons if isinstance(x, dict)
               and isinstance(x.get("text"), str) and x["text"].strip()]
    lessons = [{"text": x["text"][:500],
                "count": x["count"] if isinstance(x.get("count"), int)
                and not isinstance(x.get("count"), bool)
                and 0 < x["count"] < 1000 else 1,
                "user": str(x.get("user", ""))[:32]}
               for x in lessons[:50]]
    facts = {str(uid)[:32]: [f[:200] for f in vals[:20]
                             if isinstance(f, str)]
             for uid, vals in list(facts.items())[:200]
             if isinstance(vals, list)}
    rev = incoming.get("_rev")
    rev = rev if isinstance(rev, int) and not isinstance(rev, bool) \
        and rev >= 0 else 0
    current = bot.settings.get("_rev")
    current = current if isinstance(current, int) \
        and not isinstance(current, bool) and current >= 0 else 0
    if rev < current:
        return False, "stale"
    if rev == current and current > 0 and any(
            bot.settings.get(key) != value for key, value in cleaned.items()):
        return False, "stale"
    old_mode = bot.settings.get("mode")
    snapshot = dict(bot.settings)
    bot.settings.update(cleaned)
    bot.settings["_rev"] = rev
    if not save_settings(bot.settings):
        bot.settings.clear()
        bot.settings.update(snapshot)  # memory must match the file
        return False, "save failed"
    if bot.settings.get("mode") != old_mode and hasattr(bot, "modes"):
        bot.modes.clear()
    if hasattr(bot, "apply_presence"):
        try:
            bot.apply_presence()
        except Exception:
            pass
    if getattr(bot, "usage", None) is not None and data.get("usage"):
        merge_usage(bot.usage, data["usage"])
        bot.stats = {k: sum(day.get(k, 0) for day in bot.usage.values()
                            if isinstance(day, dict))
                     for k in ("replies", "charts", "reactions", "gifs")}
        try:
            with open("usage.json.tmp", "w", encoding="utf-8") as fh:
                json.dump(bot.usage, fh)
            os.replace("usage.json.tmp", "usage.json")
        except Exception:
            pass
    if lessons or facts:
        try:
            import bot as _botmod
            for _les in lessons:
                if _les["text"] not in [x.get("text") for x in
                                        _botmod.LEARN.setdefault("lessons", [])
                                        if isinstance(x, dict)]:
                    _botmod.LEARN["lessons"].append(_les)
            for _uid, _facts in facts.items():
                _mine = _botmod.LEARN.setdefault("facts", {}).setdefault(
                    str(_uid), [])
                for _f in _facts:
                    if _f not in _mine:
                        _mine.append(_f)
            _botmod._save_learn()
        except Exception:
            pass
    return True, "ok"


async def _post_sync(url, payload, headers):
    async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=4)) as s:
        async with s.post(url + "api/sync-settings", json=payload,
                          headers=headers) as r:
            try:
                body = await r.json()
            except Exception:
                body = {}
            return r.status, body


async def _push_sync(bot, url, attempts=1, delay=1.0, post=None) -> bool:
    """Push settings and verify the other host applied exactly these
    settings (revision + hash echo), not just that a request went out.
    401/409 will not fix themselves by retrying, so stop early. An edit
    made while pushing bumps the revision, so push again until the
    other host holds the current revision - otherwise the switch would
    stop this host and take the edit with it."""
    post = post or _post_sync
    for _round in range(10):
        payload = _sync_payload(bot)
        want_hash = _settings_hash(payload["settings"])
        want_rev = payload["settings"].get("_rev", 0)
        for attempt in range(attempts):
            try:
                status, body = await post(
                    url, payload, {"X-Sync-Token": _sync_token()})
                if status == 200 and isinstance(body, dict) \
                        and body.get("ok") \
                        and body.get("settings_rev") == want_rev \
                        and body.get("settings_hash") == want_hash:
                    if bot.settings.get("_rev", 0) == want_rev:
                        return True
                    break  # edited mid-push: push the new revision too
                if status in (401, 409):
                    return False
            except Exception:
                pass
            if attempt + 1 < attempts:
                await asyncio.sleep(delay)
        else:
            return False
    return bot.settings.get("_rev", 0) == want_rev


async def _pull_sync(bot, attempts=12, delay=5.0) -> bool:
    """On startup, take newer settings from the other host if it is up.
    Covers a wiped/redeployed settings.json and the switch window
    where this host starts before the old one pushes. The revision
    guard in apply_sync means this can never downgrade settings."""
    here = _here()
    if not here:
        return False
    url = HOST_URLS[_other(here)]
    for attempt in range(attempts):
        try:
            async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=4)) as s:
                async with s.get(url + "api/sync-settings",
                                 headers={"X-Sync-Token": _sync_token()}) as r:
                    if r.status == 200:
                        ok, _ = apply_sync(bot, await r.json())
                        return ok
                    if r.status == 401:
                        return False
        except Exception:
            pass
        if attempt + 1 < attempts:
            await asyncio.sleep(delay)
    return False


async def _stop(host) -> bool:
    for _ in range(3):
        try:
            if await _power(host, "stop"):
                return True
        except Exception:
            pass
        await asyncio.sleep(1)
    return False


async def _finish_switch(bot, here, other) -> bool:
    """Stop this host only after the other host proves it holds these
    exact settings. If sync never lands, stop the other host instead
    and stay here, rather than switching onto stale settings. Every
    failure path stops one host and checks the stop landed: two bots
    answering at once is the one outcome that must not happen."""
    if await _push_sync(bot, HOST_URLS[other], attempts=45, delay=1.0):
        if await _stop(here):
            return True
        await _stop(other)  # could not stop here: stay here, alone
        return False
    await _stop(other)
    return False


PAGE = '<!doctype html><html lang="en"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n<meta name="robots" content="noindex,nofollow,noarchive">\n<meta name="theme-color" content="#111521">\n<title>PepeLord Admin · Tradingo</title>\n<link rel="icon" type="image/jpeg" href="/avatar.jpg">\n<link rel="apple-touch-icon" href="/avatar.jpg">\n<link rel="manifest" href="/manifest.json">\n<meta name="mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-title" content="PepeLord">\n<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n<meta name="description" content="Private admin dashboard for the PepeLord Tradingo Discord bot."><style>\n@font-face{font-family:Inter;src:url(/font.ttf) format("truetype");font-weight:100 900;font-display:swap}\n:root{--bg:#111521;--panel:#171d2e;--panel2:#1e263d;--line:#252e47;\n--ink:#edf1f5;--dim:#98a3b3;--green:#0fa35c;--bright:#2ee66b;--cyan:#26c6da;--pink:#e91e63;--r:16px}\n*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}\nbody{margin:0;color:var(--ink);\nbackground:var(--bg);\nfont:15px/1.5 Inter,system-ui,sans-serif;overscroll-behavior-y:none}\nbutton,input{font:inherit}button:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}button{cursor:pointer;touch-action:manipulation;user-select:none}\n.layout{display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100dvh}\n.side{border-right:1px solid var(--line);padding:28px 18px;position:sticky;top:0;\nheight:100dvh;display:flex;flex-direction:column;gap:28px;\nbackground:#131927}\n.brand{display:flex;align-items:center;gap:12px}\n.brand img{width:46px;height:46px;border-radius:50%;object-fit:cover;flex:none;\nborder:2px solid var(--bright)}\n.word{font-size:17px;font-weight:750;letter-spacing:-.02em;line-height:1.2;white-space:nowrap}\n.word .x{color:#9aa6b2;font-weight:400}.word .pl{color:var(--bright)}\n.brand .tag{color:var(--dim);font-size:12.5px}\nnav{display:flex;flex-direction:column;gap:4px}\nnav button{display:flex;align-items:center;gap:11px;background:transparent;border:0;\ncolor:var(--dim);text-align:left;padding:11px 12px;border-radius:11px;\nfont-weight:550;font-size:14.5px;transition:background .18s,color .18s}\nnav button svg{width:18px;height:18px;flex:none}\nnav button:hover{background:var(--panel);color:var(--ink)}\nnav button.on{background:var(--panel2);\ncolor:var(--ink);box-shadow:inset 2px 0 0 var(--cyan)}\nnav button.on svg{color:var(--cyan)}\n.side .foot{margin-top:auto;color:var(--dim);font-size:13px;line-height:1.65}\n.pill{display:inline-flex;align-items:center;gap:7px;background:var(--panel);\nborder:1px solid var(--line);border-radius:999px;padding:5px 12px;\nfont-size:13px;font-weight:600;color:var(--ink)}\n.dot{width:8px;height:8px;border-radius:50%;background:var(--green);\nbox-shadow:0 0 0 3px rgba(15,163,92,.18)}\n.dot.off{background:var(--pink);box-shadow:0 0 0 3px rgba(233,30,99,.18)}\nmain{padding:16px 28px 48px;max-width:1280px;width:100%;margin:0 auto}\n.hero{display:flex;align-items:center;justify-content:space-between;gap:20px;\nbackground:var(--panel);\nborder:1px solid var(--line);border-radius:16px;\npadding:12px 16px;margin-bottom:12px}\n.hero h1{font-size:22px;font-weight:750;letter-spacing:-.025em;margin:0}\n.hero p{color:var(--dim);margin:3px 0 0;font-size:13.5px;display:flex;align-items:center;gap:7px;flex-wrap:wrap}\n.search{position:relative;flex:none;width:280px}\n.search svg{position:absolute;left:12px;top:50%;transform:translateY(-50%);\nwidth:17px;height:17px;color:var(--dim);pointer-events:none}\n.search input{width:100%;padding-left:37px;border-radius:12px}\nsection{display:none}\nsection.on{display:block}\n@keyframes fade{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}\nsection>h2{font-size:17px;font-weight:700;color:var(--ink);margin:0 0 8px}\n.panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);overflow:hidden}\n.stack{display:grid;gap:10px}\n.cardhead{display:flex;justify-content:space-between;align-items:baseline;gap:12px;padding:12px 16px 6px}\n.cardhead b{font-size:15.5px}\n.cardhead span{color:var(--dim);font-size:12px;white-space:nowrap}\n.score{display:grid;grid-template-columns:repeat(4,1fr);text-align:center;padding:8px 14px 2px}\n.score>div{padding:4px 2px}.score>div+div{border-left:1px solid var(--line)}\n.score b{display:block;font-size:26px;font-weight:750;letter-spacing:-.02em;font-variant-numeric:tabular-nums}\n.score span{color:var(--dim);font-size:12px}\n.scorefoot{display:flex;align-items:center;justify-content:center;gap:7px;color:var(--dim);\nfont-size:13px;padding:8px 14px 12px;flex-wrap:wrap;text-align:center}\n.sess{padding:6px 16px 12px}\n.sess .day{position:relative;height:64px;margin-top:20px}\n.sess .tseg{position:absolute;z-index:1;height:18px;border-radius:6px;font-size:11px;font-weight:700;padding:2px 8px;color:#0b0f18;overflow:hidden;white-space:nowrap}\n.sess .tseg.dim{filter:brightness(.42) saturate(.55)}\n.sess .now{position:absolute;z-index:2;top:-4px;bottom:8px;width:2px;background:var(--ink)}\n.sess .now span{position:absolute;z-index:2;top:-19px;left:5px;font-size:11px;color:var(--dim);white-space:nowrap;border:0;padding:0 4px;background:var(--panel);border-radius:4px}\n.sess .now span::before{display:none}\n.sess .now.flip span{left:auto;right:5px}\n.sess .hours{display:flex;justify-content:space-between;color:var(--dim);font-size:11px;margin-top:2px}\n.sess .sline{color:var(--dim);font-size:12.5px;margin-top:10px}\n.sess .sline b{color:var(--bright)}\n.chips{display:flex;gap:8px;flex-wrap:wrap;padding:12px 16px;border-top:1px solid var(--line)}\n.chips span{background:var(--panel2);border-radius:999px;padding:6px 12px;font-size:13px}\n.chips .chips-label{background:transparent;color:var(--dim);font-size:13px;font-weight:600;padding:6px 2px}\n.usage{padding:6px 16px 12px}\n.usage .bars{display:flex;align-items:flex-end;gap:6px;height:110px;margin-top:10px}\n.usage .bar{flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;height:100%;justify-content:flex-end}\n.usage .bar i{display:block;width:100%;max-width:34px;border-radius:5px 5px 0 0;background:var(--green);min-height:3px}\n.usage .bar small{color:var(--dim);font-size:11.5px}\n.usage .legend{color:var(--dim);font-size:12.5px}\n.usage .uhead{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}\n.qarow{display:flex;align-items:center;gap:12px;padding:10px 0;margin:0 16px;border-top:1px solid var(--line)}\n.qarow:first-of-type{border-top:0;padding-top:2px}\n.qat{flex:1}.qat b{font-size:15px}.qat p{color:var(--dim);font-size:12.5px;margin:2px 0 0}\n.psw{width:50px;height:29px;border-radius:99px;background:#2b3550;border:1px solid var(--line);position:relative;flex:none;padding:0;transition:background .25s}\n.psw i{position:absolute;left:3px;top:2px;width:23px;height:23px;border-radius:50%;background:var(--dim);transition:transform .25s cubic-bezier(.32,.72,.24,1),background .25s}\n.psw.on{background:var(--green)}.psw.on i{transform:translateX(21px);background:#fff}\n.qtest{padding:9px 18px;font-size:13.5px}\n.usage .useg{position:relative;display:flex;background:var(--bg);border:1px solid var(--line);border-radius:999px;padding:2px}\n.usage .useg::before{content:"";position:absolute;left:2px;top:2px;bottom:2px;width:calc((100% - 4px)/3);background:var(--green);border-radius:999px;transform:translateX(calc(var(--i,0)*100%));transition:transform .34s cubic-bezier(.32,.72,.24,1);will-change:transform}\n.usage .useg button{position:relative;z-index:1;flex:1;min-width:54px;text-align:center;background:transparent;color:var(--dim);border:0;border-radius:999px;padding:5px 12px;font-size:12.5px;font-weight:550;transition:color .25s}\n.usage .useg button.on{color:#fff}\n.usage .ulegend{display:flex;gap:16px;color:var(--dim);font-size:12.5px;margin-top:8px}\n.usage .ulegend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}\n.usage svg{width:100%;height:auto;display:block;margin-top:6px}\n.quick{display:flex;gap:10px;padding:8px 16px 12px;flex-wrap:wrap}\n.feeds{display:flex;flex-wrap:wrap;gap:8px;\npadding:16px 20px;border-top:1px solid var(--line)}\n.feed{border:1px solid var(--line);border-radius:999px;padding:9px 14px;background:var(--panel2);display:inline-flex;align-items:center;gap:8px}\n.feed small{color:var(--ink);font-size:14px;font-weight:650}\n.feed b{font-size:14px;font-weight:650;display:inline-flex;align-items:center;gap:7px}\n.feed b::before{content:"";width:8px;height:8px;border-radius:50%;background:#2ee66b}\n.feed b.miss::before{background:#e5484d}\n.set{color:var(--ink)}.miss{color:#e5484d}\n.row{display:flex;align-items:center;justify-content:space-between;gap:24px;\npadding:12px 18px;transition:background .15s;border-bottom:1px solid var(--line);min-height:56px}\n.row:hover{background:rgba(30,38,61,.45)}\n.row:last-child{border-bottom:0}.row.hide{display:none}\n.lbl{font-weight:600}.hint{color:var(--dim);font-size:13.5px;margin-top:2px;max-width:470px}\n.seg{position:relative;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;background:var(--bg);border:1px solid var(--line);\nborder-radius:999px;padding:3px;gap:3px;flex:none}\n.seg::before{content:"";position:absolute;left:3px;top:3px;bottom:3px;\nwidth:calc((100% - 6px - (var(--n,2) - 1)*3px)/var(--n,2));background:var(--green);\nborder-radius:999px;transform:translateX(calc(var(--i,0)*(100% + 3px)));\ntransition:transform .34s cubic-bezier(.32,.72,.24,1)}\n.seg button{position:relative;z-index:1;flex:1;background:transparent;color:var(--dim);border:0;border-radius:999px;\npadding:6px 12px;font-size:13.5px;font-weight:550;text-transform:capitalize;min-height:34px;white-space:nowrap;\ntransition:color .2s}\n.seg button:hover{color:var(--ink)}\n.seg button.on{color:#fff}\n.btn{background:var(--panel2);color:var(--ink);border:1px solid var(--line);\nborder-radius:999px;padding:9px 18px;font-weight:550;min-height:40px;\ntransition:border-color .18s,transform .12s}\n.btn:hover{border-color:#3a4870}.btn:active{transform:scale(.97)}\n.btn.primary{background:var(--green);border-color:var(--green);color:#fff;width:100%}\n.btn.danger{color:var(--pink)}\ninput{background:var(--bg);color:var(--ink);border:1px solid var(--line);\nborder-radius:10px;padding:10px 12px;min-height:42px}\ninput:focus{outline:2px solid var(--cyan);outline-offset:1px;border-color:transparent}\ninput[type=number]{width:82px}input[type=text]{width:220px}\n.inline{display:flex;gap:8px;align-items:center;flex:none}\n.empty{display:none;color:var(--dim);text-align:center;padding:34px 16px}\n#msg{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom));\ntransform:translate(-50%,16px);background:#0d2b1c;color:#b9f0d4;\nborder:1px solid #175c3a;border-radius:11px;padding:11px 18px;font-size:14px;\nopacity:0;pointer-events:none;transition:.22s;z-index:200;max-width:92vw;text-align:center}\n#msg.show{opacity:1;transform:translate(-50%,0)}\n.loginwrap{min-height:100dvh;display:grid;place-items:center;padding:20px;\nbackground:var(--bg)}\n.login{width:min(408px,100%);background:var(--panel);border:1px solid var(--line);\nborder-radius:22px;padding:34px 30px 30px;animation:fade .3s ease;text-align:center;\nbox-shadow:0 24px 60px rgba(0,0,0,.45)}\n.login .brand{margin-bottom:8px;flex-direction:column;gap:12px}\n.login .brand img{width:74px;height:74px;border-width:3px}\n.login .word{font-size:21px}\n.login .tag{font-size:13px}\n.candles{display:flex;align-items:flex-end;justify-content:center;gap:5px;height:30px;margin:18px 0 4px}\n.candles i{width:7px;border-radius:2px;display:block}\n.login h1{font-size:23px;margin:14px 0 6px;letter-spacing:-.02em}\n.login p{color:var(--dim);margin:0 0 22px;font-size:14px}\n.login label{display:block;font-size:13px;font-weight:600;margin-bottom:8px;text-align:left}\n.pwwrap{position:relative;margin-bottom:14px}\n.pwwrap input{width:100%;padding-right:48px;min-height:50px;border-radius:12px;font-size:16px}\n.eye{position:absolute;right:6px;top:50%;transform:translateY(-50%);width:40px;height:40px;\ndisplay:grid;place-items:center;background:transparent;border:0;color:var(--dim);\nborder-radius:10px;touch-action:none;user-select:none;-webkit-user-select:none}\n.eye:active,.eye.on{color:var(--cyan)}\n.eye svg{width:21px;height:21px;pointer-events:none}\n.login .btn.primary{min-height:50px;font-size:16px;border-radius:12px}\n.err{display:none;background:rgba(233,30,99,.12);border:1px solid rgba(233,30,99,.45);\ncolor:#ff8fb8;border-radius:11px;padding:11px 14px;font-size:14px;margin-bottom:14px;text-align:left}\n.err.show{display:block;animation:shake .35s ease}\n@keyframes shake{0%,100%{transform:none}25%{transform:translateX(-6px)}75%{transform:translateX(6px)}}\n.login .foot{color:var(--dim);font-size:12.5px;margin-top:18px}\n.credit{color:var(--dim);font-size:12.5px;text-align:center;margin-top:22px}\n.credit a{color:var(--bright);text-decoration:none;font-weight:600}\n.side .credit{text-align:left;margin-top:14px}\n.bottomnav{display:none}\n@media(max-width:860px){\n.layout{display:block}\n.side{display:none}\nmain{padding:16px 16px calc(132px + env(safe-area-inset-bottom))}\n.hero{flex-direction:column;align-items:stretch;gap:12px;padding:16px;border-radius:16px}\n.hero .top{display:flex;align-items:center;gap:12px}\n.search{width:100%}.search input{width:100%}\n.score b{font-size:19px}.score{padding:16px 8px 4px}\n.sess{padding:10px 12px 12px}.cardhead{padding:14px 16px 8px}.usage{padding:10px 12px 12px}.qarow{margin:0 16px}.hostbox{padding:0 16px 14px}\n.row{flex-direction:column;align-items:stretch;gap:10px;padding:12px 14px;min-height:0}\n.row .qtest{align-self:flex-end}\n.panel .grp{padding-left:16px;padding-right:16px}\n.hint{max-width:none}\n.seg{width:100%}.seg button{flex:1;padding:7px 4px}\n.inline{width:100%}.inline input{flex:1;width:auto;min-width:0}\n.feeds{padding:14px 16px}\n.bottomnav{display:flex;flex-direction:row;position:fixed;left:14px;right:14px;\nbottom:calc(14px + env(safe-area-inset-bottom));z-index:15;\nbackground:rgba(23,29,46,.97);transform:translateZ(0);will-change:transform;transition:transform .35s cubic-bezier(.32,.72,.24,1);\nborder:1px solid var(--line);border-radius:999px;padding:6px;\nbox-shadow:0 8px 24px rgba(0,0,0,.35)}\n.bottomnav.shape-rounded{border-radius:22px}\n.bottomnav.shape-square{border-radius:10px}\n.bottomnav .slider{position:absolute;top:6px;bottom:6px;left:6px;\nwidth:calc((100% - 12px)/5);border-radius:999px;background:#232b3f;border:0;box-shadow:none;outline:none;\ntransition:transform .5s cubic-bezier(.34,1.45,.5,1);will-change:transform}\n.bottomnav.shape-rounded .slider{border-radius:16px}\n.bottomnav.shape-square .slider{border-radius:7px}\n.bottomnav.anim-smooth .slider{transition:transform .38s cubic-bezier(.4,0,.2,1)}\n.bottomnav.anim-none .slider{transition:none}\n.bottomnav.pill-green .slider{background:rgba(46,230,107,.28);border-color:rgba(46,230,107,.35)}\n.bottomnav.pill-cyan .slider{background:rgba(38,198,218,.16)}\n.bottomnav.pill-pink .slider{background:rgba(233,30,99,.16)}\n.bottomnav button{position:relative;z-index:1;flex:1 1 0;min-width:0;background:transparent;border:0;color:var(--dim);\nborder-radius:999px;padding:8px 2px 7px;font-size:11px;font-weight:600;\ndisplay:flex;flex-direction:column;align-items:center;gap:3px;\ntransition:color .25s}\n.bottomnav button span{max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}\n.bottomnav button svg{width:20px;flex:none;height:20px;transition:transform .35s cubic-bezier(.34,1.56,.64,1)}\n.bottomnav button.on{color:var(--ink);background:transparent;box-shadow:none}\n.bottomnav button:focus-visible{outline:2px solid var(--cyan);outline-offset:-2px}\n.bottomnav.bar-black{background:rgba(8,10,14,.96)}\n.bottomnav.bar-grey{background:rgba(42,47,56,.96)}\n.bottomnav.icon-white button.on svg{color:#fff}\n.bottomnav.icon-cyan button.on svg{color:var(--cyan)}\n.bottomnav.icon-pink button.on svg{color:var(--pink)}\n.bottomnav button.on svg{color:var(--bright);transform:translateY(-1px) scale(1.12)}\n.bottomnav.labels-off button span{display:none}\n.bottomnav.labels-off button{padding:11px 2px}\n.bottomnav .bead,.bottomnav .skin{display:none}\n.bottomnav.style-glass .slider{background:rgba(46,230,107,.22);border:1px solid rgba(46,230,107,.45);box-shadow:none}\n\n.bottomnav.style-glass button span{transition:opacity .25s}\n.bottomnav.style-glass.min{transform:translateY(8px) scale(.96)}\n.bottomnav.style-glass.min button span{opacity:0}\n.bottomnav.style-bubble{padding:8px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.22);backdrop-filter:blur(10px);box-shadow:0 8px 24px rgba(0,0,0,.3)}\n.bottomnav.style-bubble .slider{top:8px;bottom:8px;left:8px;width:calc((100% - 16px)/5);background:rgba(255,255,255,.10);border:1px solid rgba(255,255,255,.45);box-shadow:none;transition:transform .55s cubic-bezier(.34,1.45,.5,1)}\n.bottomnav.style-bubble button{color:rgba(255,255,255,.75);padding:8px 4px 7px;overflow:hidden}\n.bottomnav.style-bubble button span{max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}\n.bottomnav.style-bubble button.on{color:#fff}\n.bottomnav.style-bubble button.on svg{color:#fff}\n.bottomnav.style-liquid.bar-black .skin path{fill:#161c2e}\n.bottomnav.style-liquid.bar-grey .skin path{fill:#2a2f38}\n.bottomnav.style-liquid.pill-cyan .bead{background:#26c6da}\n.bottomnav.style-liquid.pill-pink .bead{background:#e91e63}\n.bottomnav.style-liquid.shape-rounded .bead{border-radius:16px}\n.bottomnav.style-liquid.shape-square .bead{border-radius:8px}\n.bottomnav.style-liquid.icon-white button.on svg{color:#fff}\n.bottomnav.style-liquid.icon-cyan button.on svg{color:#26c6da}\n.bottomnav.style-liquid.icon-pink button.on svg{color:#e91e63}\n.bottomnav.style-bubble.bar-black{background:rgba(8,10,14,.55)}\n.bottomnav.style-bubble.bar-grey{background:rgba(42,47,56,.55)}\n.bottomnav.style-bubble.pill-green .slider{background:rgba(46,230,107,.18);border-color:rgba(46,230,107,.55)}\n.bottomnav.style-bubble.pill-cyan .slider{background:rgba(38,198,218,.18);border-color:rgba(38,198,218,.55)}\n.bottomnav.style-bubble.pill-pink .slider{background:rgba(233,30,99,.18);border-color:rgba(233,30,99,.55)}\n.bottomnav.style-bubble.icon-cyan button.on svg{color:#26c6da}\n.bottomnav.style-bubble.icon-pink button.on svg{color:#e91e63}\n.bottomnav.style-liquid{background:transparent!important;backdrop-filter:none!important;border:0;box-shadow:none;padding:0 36px;height:76px;border-radius:0}\n.bottomnav.style-liquid .slider{display:none!important}\n.bottomnav.style-liquid .skin{opacity:1;display:block;position:absolute;z-index:0;inset:0;width:100%;height:100%;overflow:visible}\n.bottomnav.style-liquid .bead{display:block;position:absolute;top:0;left:0;width:50px;height:50px;margin:-25px 0 0 -25px;border-radius:50%;background:linear-gradient(168deg,#7dffab,#2ee66b 62%);box-shadow:0 0 0 1px rgba(46,230,107,.5),0 10px 18px -7px rgba(0,0,0,.68),inset 0 0 0 1px rgba(255,255,255,.42);pointer-events:none;z-index:2}\n.bottomnav.style-liquid button{padding:0;height:76px;justify-content:center;z-index:3}\n.bottomnav.style-liquid button svg{transition:transform .45s cubic-bezier(.34,1.4,.5,1),color .3s}\n.bottomnav.style-liquid button.on svg{color:#0d1a10;transform:translateY(-38px) scale(1.05);position:relative;z-index:2}\n.bottomnav.style-liquid button span{position:absolute;bottom:9px;left:-12px;right:-12px;font-size:10px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--bright);opacity:0;transition:opacity .3s;text-align:center}\n.bottomnav.style-liquid button.on span{opacity:1}\n.bottomnav.style-liquid button.on{color:var(--dim);background:transparent;box-shadow:none}\n#msg{bottom:calc(104px + env(safe-area-inset-bottom))}\n}\n@media(max-width:1100px){main{padding:24px 22px 64px}}\n@media(max-width:860px){main{padding:16px 16px calc(176px + env(safe-area-inset-bottom))}}\n@media(max-width:520px){.score b{font-size:18px}\n.hero h1{font-size:23px}.feeds{grid-template-columns:1fr 1fr}}\n@media(min-width:861px){.hero .top{display:none}}\n.loader{min-height:100dvh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px}\n.loader .eyes{display:flex;gap:20px}\n.loader .eyes i{width:40px;height:40px;border-radius:50%;background:#2ee66b;position:relative;animation:blink 2.2s infinite;box-shadow:0 8px 24px rgba(0,0,0,.25)}\n.loader .eyes i::after{content:"";position:absolute;left:50%;top:50%;width:15px;height:15px;border-radius:50%;background:#0d1a10;transform:translate(-50%,-50%)}\n@keyframes blink{0%,92%,100%{transform:scaleY(1)}96%{transform:scaleY(.12)}}\n.loader .lt{font-size:15px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);animation:lpulse 1.4s ease-in-out infinite}\n.loader .lt b{color:var(--bright)}\n@keyframes lpulse{0%,100%{opacity:.45}50%{opacity:1}}\n.hostpanel{padding:10px 14px;display:flex;align-items:center;gap:12px}\n.hostlabel{font-size:13px;font-weight:700;flex:none}\n.hostbox{display:flex;align-items:center;gap:8px;margin-left:auto;min-width:0}\n.hostwrap{display:inline-flex;padding:3px}.hostwrap::before{left:3px;top:3px;bottom:3px;width:calc((100% - 6px)/2)}\n.hostwrap span{padding:4px 12px;font-size:12.5px;gap:6px;white-space:nowrap}.hostwrap span i{width:7px;height:7px}\n.navsec summary small{display:block;color:var(--dim);font-size:12.5px;font-weight:400;margin-top:2px}\n.navsec.danger summary{color:#ff5c8a}\n.navsec.danger summary:after{background:rgba(233,30,99,.14);color:#ff5c8a}\n.hostseg{display:inline-flex;align-items:center;gap:10px;flex-wrap:wrap}\n.segwrap{position:relative;display:inline-flex;background:var(--panel);border:1px solid var(--line);border-radius:999px;padding:4px}\n.segwrap::before{content:"";position:absolute;left:4px;top:4px;bottom:4px;width:calc((100% - 8px)/2);background:var(--panel2);border-radius:999px;transform:translateX(calc(var(--i,0)*100%));transition:transform .34s cubic-bezier(.32,.72,.24,1)}\n.segwrap span{position:relative;z-index:1;padding:8px 18px;border-radius:999px;color:var(--dim);font-weight:650;font-size:14px;display:inline-flex;align-items:center;gap:8px}\n.segwrap span i{width:8px;height:8px;border-radius:50%;background:#3a4358}\n.segwrap span.on{color:var(--ink)}\n.segwrap span.on i{background:var(--bright)}\n.switchbtn{position:relative;overflow:hidden;width:auto;border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-weight:650;font-size:12.5px;color:var(--ink);background:transparent;white-space:nowrap;transition:border-color .15s,color .15s}\n.switchbtn:hover{border-color:var(--bright);color:var(--bright)}\n.switchbtn:disabled{opacity:1;transform:none}\n.switchbtn i{position:absolute;inset:0;width:0;background:rgba(46,230,107,.25);transition:width .6s}\n.switchbtn b{position:relative}\n@media(max-width:520px){.hostpanel{padding:10px 12px;gap:8px}.hostlabel{display:none}.hostbox{margin-left:0;width:100%}.hostwrap{flex:1}.hostwrap span{flex:1;justify-content:center;padding:7px 8px}.switchbtn{padding:8px 12px}}\n.swov{position:fixed;inset:0;background:rgba(5,8,15,.82);display:flex;align-items:center;justify-content:center;z-index:99}\n.swcard{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:26px 30px;width:min(420px,90vw);text-align:center}\n.swcard h3{margin:0 0 6px}.swcard p{color:var(--dim);margin:0 0 18px;font-size:14px}\n.swbar{height:10px;border-radius:99px;background:var(--bg);overflow:hidden}\n.swbar i{display:block;height:100%;width:0;background:var(--bright);border-radius:99px;transition:width .6s}\n.navsec summary{cursor:pointer;padding:18px 20px;font-weight:800;font-size:16px;list-style:none;display:flex;align-items:center;gap:12px;background:transparent;border-bottom:1px solid var(--line)}.navsec summary::-webkit-details-marker{display:none}.navsec summary:after{content:\'⌄\';margin-left:auto;width:30px;height:30px;border-radius:50%;background:rgba(46,230,107,.16);color:var(--bright);display:flex;align-items:center;justify-content:center;font-size:18px;transition:transform .3s}.navsec[open] summary:after{transform:rotate(180deg)}\n.qmain .qrow{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:10px 0}\n.qmain b{font-size:19px}.qbar{height:12px;background:var(--panel2);border-radius:99px;overflow:hidden}\n.qbar i{display:block;height:100%;border-radius:99px}\n.qsub{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:14px}\n.qsub>div{border:1px solid var(--line);border-radius:12px;padding:10px 12px}\n.qsub .qbar{height:6px;margin-top:8px}\n.grp{padding:14px 18px 4px;font-size:15px;font-weight:800;color:var(--bright);letter-spacing:.02em}\n.btn.savebtn{border-color:var(--green);color:var(--bright)}\n.btn.danger{border-color:rgba(233,30,99,.55);background:rgba(233,30,99,.08)}\n.save{background:#2ee66b;color:#062b14;border:0;border-radius:999px;width:44px;height:44px;font-size:20px}\n/* modern controls: tick, choose, slider, scrollbar */\n*{scrollbar-width:thin;scrollbar-color:#2c3a5c transparent}\n::-webkit-scrollbar{width:6px;height:6px}\n::-webkit-scrollbar-track{background:transparent}\n::-webkit-scrollbar-thumb{background:#2c3a5c;border-radius:99px;border:2px solid var(--bg)}\n::-webkit-scrollbar-thumb:hover{background:#3a4c78}\nselect{appearance:none;-webkit-appearance:none;background:var(--panel2);color:var(--ink);\nborder:1px solid var(--line);border-radius:10px;padding:7px 32px 7px 11px;font:inherit;cursor:pointer;\nbackground-image:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'12\' height=\'8\'%3E%3Cpath d=\'M1 1l5 5 5-5\' fill=\'none\' stroke=\'%2398a3b3\' stroke-width=\'2\' stroke-linecap=\'round\'/%3E%3C/svg%3E");\nbackground-repeat:no-repeat;background-position:right 11px center}\nselect:focus-visible{outline:2px solid var(--cyan);outline-offset:1px}\ninput[type=number],input[type=text],input[type=time]{background:var(--panel2);color:var(--ink);\nborder:1px solid var(--line);border-radius:10px}\ninput[type=number]:focus,input[type=text]:focus,input[type=time]:focus{outline:2px solid var(--cyan);outline-offset:0;border-color:transparent}\n.inddrop{position:relative;min-width:210px}\n.inddrop>button{width:100%;display:flex;justify-content:space-between;align-items:center;gap:10px;background:var(--panel2);color:var(--ink);border:1px solid var(--line);border-radius:12px;padding:9px 13px;font-weight:600}\n.inddrop>button span{color:var(--dim);font-size:11px}\n.indmenu{position:absolute;right:0;top:calc(100% + 6px);z-index:60;width:260px;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:8px;box-shadow:0 18px 44px rgba(0,0,0,.45)}\n.indmenu input{width:100%;box-sizing:border-box;padding:8px 11px;margin-bottom:6px}\n.indlist{max-height:240px;overflow:auto;scrollbar-width:thin;scrollbar-color:#2c3a5c transparent}\n.indlist::-webkit-scrollbar{width:6px}\n.indlist::-webkit-scrollbar-thumb{background:#2c3a5c;border-radius:99px}\n.indlist button{width:100%;text-align:left;background:transparent;border:0;color:var(--ink);padding:8px 10px;border-radius:9px;font-size:13.5px}\n.indlist button:hover{background:var(--panel2)}\n.indlist button.on{color:var(--bright);font-weight:700}\n.indlist label{display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:9px;font-size:13.5px;cursor:pointer}\n.indlist label:hover{background:var(--panel2)}\n.indlist input{accent-color:var(--green);width:16px;height:16px;flex:none}\n.indapply{width:100%;margin-top:8px;background:var(--green);color:#fff;border:0;border-radius:10px;padding:9px;font-weight:700}\n</style></head><body>\n<div id="app"><div class="loader"><div class="eyes"><i></i><i></i></div><div class="lt">Pepe<b>Lord</b> loading</div></div></div><div id="msg"></div>\n<script>\nconst $=id=>document.getElementById(id);\nconst ICONS={\nstatus:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/></svg>\',\npersonality:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M8.5 14.5c1 1.2 2.2 1.8 3.5 1.8s2.5-.6 3.5-1.8M9 9.5h.01M15 9.5h.01"/></svg>\',\nbehaviour:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 8h10M18 8h2M4 16h4M12 16h8"/><circle cx="16" cy="8" r="2.4"/><circle cx="10" cy="16" r="2.4"/></svg>\',\ncharts:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 17l5-6 4 3 6-8"/><path d="M15 6h3v3"/></svg>\',\nict:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="5" width="18" height="6" rx="2"/><rect x="3" y="14" width="12" height="6" rx="2"/></svg>\',\nsession:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-3.5 4.5-5 8-5s6.5 1.5 8 5"/></svg>\',\nsearch:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>\'};\nconst TABS=[[\'status\',\'Status\'],[\'personality\',\'Personality\'],\n[\'behaviour\',\'Behaviour\'],[\'charts\',\'Charts\'],[\'session\',\'Session\']];\nlet tab=sessionStorage.getItem(\'tab\')||\'status\', query=\'\';\nconst esc=v=>String(v??\'\').replaceAll(\'&\',\'&amp;\').replaceAll(\'<\',\'&lt;\').replaceAll(\'"\',\'&quot;\');\nasync function api(path,body){try{const r=await fetch(path,{method:body?\'POST\':\'GET\',\nheaders:{\'Content-Type\':\'application/json\'},\nbody:body?JSON.stringify(body):undefined});return await r.json()}\ncatch(e){return{ok:false,error:\'Could not reach the dashboard. Check the connection and try again.\'}}}\nconst IND_OPTS=[["ema","EMA"],["rsi","RSI"],["volume","Volume"],["bb","Bollinger Bands"],["macd","MACD"],["vwap","VWAP"],["supertrend","Supertrend"],["fib","Fibonacci"],["ict","ICT"],["smc","SMC"],["stoch","Stochastic"],["swing","Swing / Zigzag"],["bosob","BOS-OB"]];\nfunction indDrop(val){\n const on=String(val||\'none\').split(\'+\').filter(v=>v&&v!==\'none\');\n const names=IND_OPTS.filter(o=>on.includes(o[0])).map(o=>o[1]);\n const label=names.length?names.join(\' + \'):\'None\';\n return \'<div class="inddrop"><button type="button" onclick="indToggle(event)"><span style="color:var(--ink);font-size:inherit;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">\'+label+\'</span><span>▾</span></button>\'\n +\'<div class="indmenu" id="indMenu" style="display:none" onclick="event.stopPropagation()">\'\n +\'<input type="text" placeholder="Search indicator..." oninput="indFilter(this.value)">\'\n +\'<div class="indlist">\'+IND_OPTS.map(o=>\'<label data-name="\'+o[1].toLowerCase()+\'"><input type="checkbox" value="\'+o[0]+\'" \'+(on.includes(o[0])?\'checked\':\'\')+\'>\'+o[1]+\'</label>\').join(\'\')+\'</div>\'\n +\'<button type="button" class="indapply" onclick="indApply()">Apply</button></div></div>\'}\nfunction indToggle(e){e.stopPropagation();const m=$(\'indMenu\');const open=m.style.display!==\'none\';\n m.style.display=open?\'none\':\'block\';\n if(!open){const i=m.querySelector(\'input[type=text]\');i.value=\'\';indFilter(\'\');i.focus();\n  document.onclick=()=>{m.style.display=\'none\';document.onclick=null}}}\nfunction indFilter(q){q=q.trim().toLowerCase();\n document.querySelectorAll(\'#indMenu .indlist label\').forEach(b=>b.style.display=b.dataset.name.includes(q)?\'\':\'none\')}\nasync function indApply(){\n const on=[...document.querySelectorAll(\'#indMenu input[type=checkbox]:checked\')].map(i=>i.value);\n $(\'indMenu\').style.display=\'none\';\n await set(\'chart_indicator\',on.length?on.join(\'+\'):\'none\');load()}\nfunction seg(key,val,opts){const i=Math.max(0,opts.findIndex(o=>String(o)===String(val)));\nreturn `<div class="seg" style="--n:${opts.length};--i:${i}">`+opts.map(o=>\n`<button class="${String(val)===String(o)?\'on\':\'\'}" onclick="set(\'${key}\',${typeof o===\'number\'?o:`\'${o}\'`},this)">${o}</button>`\n).join(\'\')+\'</div>\'}\nfunction tog(key,val){return `<div class="seg" style="--n:2;--i:${val?1:0}">`+\n`<button class="${!val?\'on\':\'\'}" onclick="set(\'${key}\',false,this)">Off</button>`+\n`<button class="${val?\'on\':\'\'}" onclick="set(\'${key}\',true,this)">On</button></div>`}\nfunction grp(t){return query?\'\':`<div class="grp">${t}</div>`}\nfunction row(lbl,hint,ctl){const show=!query||\n(lbl+\' \'+hint).toLowerCase().includes(query);\nreturn `<div class="row${show?\'\':\' hide\'}"><div>\n<div class="lbl">${lbl}</div><div class="hint">${hint}</div></div>${ctl}</div>`}\nlet toastT;function toast(t){$(\'msg\').textContent=t;$(\'msg\').classList.add(\'show\');\nclearTimeout(toastT);toastT=setTimeout(()=>$(\'msg\').classList.remove(\'show\'),1900)}\nasync function set(key,val,btn){if(btn){const seg=btn.parentElement;\nseg.style.setProperty(\'--i\',[...seg.children].indexOf(btn));\n[...seg.children].forEach(b=>b.classList.remove(\'on\'));btn.classList.add(\'on\')}\nconst prev=window._st?window._st[key]:undefined;\nconst r=await api(\'/api/settings\',{[key]:val});\nif(!r.ok||r.saved===false){toast(\'Not saved. \'+(r.error||\'Try again.\'));load();return}\nif(prev!==undefined&&prev!==val){\n const m=$(\'msg\');m.innerHTML=\'Saved. <button id="undoBtn" style="background:none;border:0;color:#2ee66b;font:inherit;font-weight:800;cursor:pointer;padding:0 2px">Undo</button>\';\n m.classList.add(\'show\');clearTimeout(toastT);\n toastT=setTimeout(()=>m.classList.remove(\'show\'),4000);\n $(\'undoBtn\').onclick=async()=>{const u=await api(\'/api/settings\',{[key]:prev});\n  toast(u.ok&&u.saved!==false?\'Undone.\':\'Undo failed.\');load()}}\nelse toast(\'Saved. Applies from the next reply.\');\nif(window._st){window._st[key]=val;if(window._st.settings)window._st.settings[key]=val}\n// Rebuilding the whole page after every tap is what made it feel laggy.\n// Only nav look and pause change what is on screen, so only those reload.\nif(key===\'kz_design\'||key===\'ses_design\'){const pv={timeline:\'LONDON ▰▰▰▰▱▱▱▱ 2:00-5:00 AM NY closes in 2h\',open:\'● OPEN LONDON 2:00-5:00 AM NY closes in 2h\',fields:\'OPEN 2:00 AM · CLOSE 5:00 AM · LEFT 2h\',terminal:\'> LONDON_KILLZONE = OPEN 2:00-5:00 NY\',chain:\'Asia ──● London ──○ New York\'};document.querySelectorAll(\'.row\').forEach(r=>{if(r.textContent.includes(\'Preview\')){const d=r.querySelector(\'.desc,p,small\');if(d)d.textContent=pv[val]||val}})}\nif(key.startsWith(\'nav_\')||key===\'paused\'){\n clearTimeout(window._setT);window._setT=setTimeout(load,380)}}\nfunction setUsage(t,el){try{localStorage.setItem(\'usageType\',t)}catch(e){}\nconst seg=el&&el.parentElement;if(!seg){load();return}\nseg.style.setProperty(\'--i\',[\'bars\',\'line\',\'area\'].indexOf(t));\nseg.querySelectorAll(\'button\').forEach(b=>b.classList.toggle(\'on\',b===el));\nclearTimeout(window._usageT);window._usageT=setTimeout(load,340)}\nasync function announce(){const v=$(\'announce\').value.trim();if(!v)return;const r=await api(\'/api/action\',{action:\'announce\',text:v});alert(r.ok?\'Sent to #general-chat\':\'Could not send\');if(r.ok)$(\'announce\').value=\'\'}\nasync function testReply(){const v=$(\'testq\').value.trim();if(!v)return;$(\'testout\').textContent=\'Thinking…\';const r=await api(\'/api/action\',{action:\'test_reply\',text:v});$(\'testout\').textContent=r.reply||\'No reply\'}\nasync function brainTest(){const b=$(\'braintest\'),o=$(\'brainout\');\nb.disabled=true;b.textContent=\'Testing…\';o.textContent=\'\';\nconst r=await api(\'/api/action\',{action:\'brain_test\'});\nb.disabled=false;b.textContent=\'Test\';\no.textContent=Object.entries(r.brains||{}).map(([n,v])=>\nn+\': \'+(v.ok?\'OK \'+v.ms+\'ms\':\'down (\'+v.note+\')\')).join(\' · \')}\nasync function act(a){const r=await api(\'/api/action\',{action:a});toast(r.ok?\'Done.\':\'Failed. \'+(r.error||\'Try again.\'));if(r.ok)load()}\nasync function switchHost(btn){btn.disabled=true;const label=btn.querySelector(\'b\'),fill=btn.querySelector(\'i\');label.textContent=\'Switching…\';const before=document.querySelector(\'.segwrap .on\')?.textContent.trim();let pct=8;fill.style.width=pct+\'%\';const r=await api(\'/api/action\',{action:\'switch_host\'});if(!r.ok){fill.style.width=\'0\';btn.disabled=false;label.textContent=btn.dataset.label||\'Switch\';alert(r.error||\'Switch failed\');return}const t0=Date.now();const iv=setInterval(async()=>{pct=Math.min(92,pct+7);fill.style.width=pct+\'%\';try{const s=await (await fetch(\'/api/status\',{cache:\'no-store\'})).json();if(s&&s.host&&s.host!==before){clearInterval(iv);fill.style.width=\'100%\';label.textContent=\'On \'+s.host;setTimeout(load,700)}if(s&&s.login){clearInterval(iv);load();return}}catch(e){}\nif(Date.now()-t0>120000){clearInterval(iv);fill.style.width=\'0\';btn.disabled=false;\nlabel.textContent=btn.dataset.label||\'Switch\';\nalert(\'Still switching after 2 minutes. Refresh, or open the other host dashboard to check.\')}} ,1000)}\nfunction dangerConfirm(action,title,msg){\n const old=$(\'dangerModal\');if(old)old.remove();\n const d=document.createElement(\'div\');d.id=\'dangerModal\';\n d.style.cssText=\'position:fixed;inset:0;z-index:99;background:rgba(5,8,14,.72);display:flex;align-items:center;justify-content:center;padding:20px\';\n d.innerHTML=\'<div style="background:var(--panel);border:1px solid var(--pink);border-radius:18px;padding:24px;max-width:380px;width:100%">\'\n +\'<div style="font-size:18px;font-weight:750;margin-bottom:8px">⚠️ \'+title+\'?</div>\'\n +\'<p style="color:var(--dim);margin:0 0 16px">\'+msg+\'</p>\'\n +\'<label style="font-size:13px;color:var(--dim)">Enter dashboard password to confirm</label>\'\n +\'<input id="dangerPw" type="password" autocomplete="current-password" style="width:100%;margin:6px 0 6px">\'\n +\'<div id="dangerErr" style="color:var(--pink);font-size:13px;min-height:18px"></div>\'\n +\'<div style="display:flex;gap:10px;margin-top:10px">\'\n +\'<button class="btn" id="dangerCancel" style="flex:1">Cancel</button>\'\n +\'<button class="btn danger" id="dangerGo" style="flex:1">\'+(action===\'switch_host\'?\'Yes, switch\':\'Yes, delete\')+\'</button></div></div>\';\n document.body.appendChild(d);\n $(\'dangerPw\').focus();\n $(\'dangerCancel\').onclick=()=>d.remove();\n d.onclick=e=>{if(e.target===d)d.remove()};\n $(\'dangerGo\').onclick=async()=>{\n  const r=await api(\'/api/action\',{action,password:$(\'dangerPw\').value});\n  if(r.ok){d.remove();toast(\'Done.\');load()}\n  else{$(\'dangerErr\').textContent=r.error||\'Wrong password. Nothing was deleted.\';$(\'dangerPw\').select()}};\n $(\'dangerPw\').onkeydown=e=>{if(e.key===\'Enter\')$(\'dangerGo\').click()}}\nfunction kzHexHsv(hex){const n=parseInt(hex.slice(1),16),r=(n>>16&255)/255,g=(n>>8&255)/255,b=(n&255)/255;\n const mx=Math.max(r,g,b),mn=Math.min(r,g,b),d=mx-mn;let h=0;\n if(d){if(mx===r)h=60*((g-b)/d%6);else if(mx===g)h=60*((b-r)/d+2);else h=60*((r-g)/d+4)}\n if(h<0)h+=360;return{h:Math.round(h),s:mx?d/mx:0,v:mx}}\nfunction kzHsv(h,s,v){const f=n=>{const k=(n+h/60)%6;return Math.round(255*(v-v*s*Math.max(0,Math.min(k,4-k,1))))};\n return \'#\'+[f(5),f(3),f(1)].map(x=>x.toString(16).padStart(2,\'0\')).join(\'\')}\nfunction kzPalette(key){\n const box=$(key+\'pal\'),open=box.style.display!==\'none\';\n document.querySelectorAll(\'[id$="pal"]\').forEach(b=>b.style.display=\'none\');\n if(open)return;\n const cur=$(key+\'h\').value,init=kzHexHsv(cur);\n const presets=[\'#2ee66b\',\'#26c6da\',\'#42a5f5\',\'#ab47bc\',\'#ec407a\',\'#ef5350\',\'#ffa726\',\'#ffee58\',\'#ffffff\',\'#90a4ae\'];\n box.innerHTML=\'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">\'\n +presets.map(c=>\'<button type="button" title="\'+c+\'" onclick="kzPick(&quot;\'+key+\'&quot;,&quot;\'+c+\'&quot;,1);kzPalette(&quot;\'+key+\'&quot;);kzPalette(&quot;\'+key+\'&quot;)" style="width:24px;height:24px;flex:0 0 24px;border-radius:50%;border:2px solid var(--line);background:\'+c+\';padding:0;cursor:pointer"></button>\').join(\'\')\n +\'</div><div id="\'+key+\'sq" style="position:relative;width:100%;height:120px;border-radius:12px;cursor:crosshair;touch-action:none;\'\n +\'background:linear-gradient(to top,#000,transparent),linear-gradient(to right,#fff,hsl(\'+init.h+\',100%,50%))">\'\n +\'<span id="\'+key+\'cur" style="position:absolute;width:9px;height:9px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px #0008;transform:translate(-50%,-50%);left:\'+(init.s*100)+\'%;top:\'+((1-init.v)*100)+\'%;pointer-events:none"></span></div>\'\n +\'<input type="range" min="0" max="360" value="\'+init.h+\'" id="\'+key+\'hue" style="width:100%;margin-top:10px;accent-color:var(--green)" oninput="kzHue(&quot;\'+key+\'&quot;)">\'\n +\'<div style="display:flex;gap:8px;align-items:center;margin-top:8px">\'\n +($(key+\'o\')?\'<span style="color:var(--dim);font-size:13px">Opacity</span>\'\n +\'<input type="range" min="0" max="100" value="\'+$(key+\'o\').value+\'" style="flex:1;accent-color:var(--green)" oninput="document.getElementById(&quot;\'+key+\'o&quot;).value=this.value">\':\'\')\n +\'<span style="color:var(--dim);font-size:13px">Hex</span>\'\n +\'<input type="text" id="\'+key+\'hex2" maxlength="7" value="\'+$(key+\'h\').value+\'" style="width:90px;padding:5px 9px;font-size:13px" \'\n +\'oninput="if(/^#[0-9a-fA-F]{6}$/.test(this.value))kzPick(&quot;\'+key+\'&quot;,this.value,1)"></div>\';\n box.style.display=\'block\';\n const sq=$(key+\'sq\'),move=e=>{const r=sq.getBoundingClientRect();\n  const x=Math.min(1,Math.max(0,(e.clientX-r.left)/r.width)),y=Math.min(1,Math.max(0,(e.clientY-r.top)/r.height));\n  sq.dataset.s=x;sq.dataset.v=1-y;\n  const cur=$(key+\'cur\');cur.style.left=(x*100)+\'%\';cur.style.top=(y*100)+\'%\';\n  kzPick(key,kzHsv(+$(key+\'hue\').value,x,1-y),1)};\n sq.dataset.s=init.s;sq.dataset.v=init.v;\n sq.onpointerdown=e=>{sq.setPointerCapture(e.pointerId);move(e);\n  sq.onpointermove=ev=>{if(ev.buttons)move(ev)}}}\nfunction kzHue(key){const h=+$(key+\'hue\').value,sq=$(key+\'sq\');\n sq.style.background=\'linear-gradient(to top,#000,transparent),linear-gradient(to right,#fff,hsl(\'+h+\',100%,50%))\';\n kzPick(key,kzHsv(h,+(sq.dataset.s||.8),+(sq.dataset.v||.8)),1)}\nfunction kzPick(key,c,keep){$(key+\'h\').value=c;const dot=$(key+\'c\');if(dot)dot.style.background=c;\n const h2=$(key+\'hex2\');if(h2&&h2.value!==c)h2.value=c;\n if(!keep){const pal=$(key+\'pal\');if(pal)pal.style.display=\'none\'}}\nfunction kzReset(){const defs={kz_asian:\'Asian|20:00|00:00|#26c6da|35|1\',kz_london:\'London|02:00|05:00|#ab47bc|35|1\',\n kz_nyam:\'NY AM|07:00|10:00|#2ee66b|35|1\',kz_ldnclose:\'LDN Close|10:00|12:00|#ffa726|35|1\',kz_nypm:\'NY PM|13:30|16:00|#ec407a|35|1\'};\n Object.entries(defs).forEach(([k,v])=>{const a=v.split(\'|\');\n  $(k+\'n\').value=a[0];$(k+\'s\').value=a[1];$(k+\'e\').value=a[2];$(k+\'h\').value=a[3];\n$(k+\'o\').value=a[4];$(k+\'v\').checked=true});\n toast(\'Defaults loaded. Tap Save all.\')}\nfunction kzTrade(){[\'kz_asian\',\'kz_ldnclose\',\'kz_nypm\'].forEach(k=>$(k+\'v\').checked=false);\n [\'kz_london\',\'kz_nyam\'].forEach(k=>$(k+\'v\').checked=true);\n toast(\'London + NY AM shown. Tap Save all.\')}\nasync function kzNames(){const st=window._st||{};\n await set(\'kz_names\',String(st.kz_names)===\'0\'?1:0);kzModal()}\nfunction kzTab(key){document.querySelectorAll(\'.kzrow\').forEach(r=>r.style.display=r.id===key+\'row\'?\'block\':\'none\');\n document.querySelectorAll(\'.kztab\').forEach(b=>{const on=b.dataset.k===key;\n  b.style.background=on?\'var(--green)\':\'\';b.style.color=on?\'#062b14\':\'\';\n  b.style.borderColor=on?\'var(--green)\':\'\';b.style.fontWeight=on?\'800\':\'\'})}\nfunction smcModal(){const st=window._st||{};const old=document.getElementById("smcModal");if(old)old.remove();\nconst parts=[["smc_killzones","Killzones","London, NY AM, NY PM boxes"],["smc_fvg","FVG zones","Fair value gap boxes"],["smc_ob","Order blocks","OB boxes"],["smc_bos","BOS / CHoCH","Break lines and labels"],["smc_eq","EQH / EQL","Equal highs and lows"],["smc_premium","Premium / Discount","Range labels"],["smc_labels","Labels","Text labels on chart"]];\nconst ops=[["smc_killzones_opacity","Killzones opacity"],["smc_fvg_opacity","FVG opacity"],["smc_ob_opacity","Order block opacity"],["smc_bos_opacity","BOS opacity"],["smc_eq_opacity","EQH / EQL opacity"],["smc_premium_opacity","Premium opacity"],["smc_labels_opacity","Labels opacity"]];\nlet h=\'<div id="smcModal" style="position:fixed;inset:0;background:#000a;z-index:60;display:flex;align-items:center;justify-content:center;padding:14px" onclick="if(event.target===this)this.remove()">\'\n+\'<div style="background:#141a2b;border:1px solid #26304d;border-radius:24px;padding:22px;max-width:560px;box-shadow:0 24px 60px #0009;width:100%;max-height:92vh;overflow:auto">\'\n+\'<div style="display:flex;justify-content:space-between;align-items:center"><b style="font-size:17px">SMC indicator</b>\'\n+\'<button class="btn" onclick="document.getElementById(\\\'smcModal\\\').remove()">Close</button></div>\';\nparts.forEach(([k,label,desc])=>{const on=k==="smc_premium"?!!st[k]:st[k]!==false;\nh+=\'<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 2px;border-bottom:1px solid #202943"><div><b>\'+label+\'</b><div style="color:var(--dim);font-size:12px">\'+desc+\'</div></div>\'+tog(k,on)+\'</div>\'});\nh+=\'<div style="padding:12px 0;border-bottom:1px solid var(--line)"><b>Max FVG zones</b><div style="margin-top:8px">\'+seg("smc_max",st.smc_max||3,[1,2,3,4,6])+\'</div></div>\';\nops.forEach(([k,label])=>{const v=st[k]??15;\nh+=\'<div style="padding:10px 0;border-bottom:1px solid var(--line)"><div style="display:flex;justify-content:space-between;align-items:center"><b>\'+label+\'</b>\'\n+\'<input type="number" min="0" max="100" value="\'+v+\'" id="\'+k+\'n" style="width:58px;padding:6px 8px;background:#0f1422;border:1px solid #26304d;border-radius:10px;color:var(--ink);text-align:center;font-weight:700" onchange="smcOp(\\\'\'+k+\'\\\',this.value)"></div>\'\n+\'<input type="range" min="0" max="100" value="\'+v+\'" id="\'+k+\'r" style="width:100%;accent-color:var(--green)" oninput="document.getElementById(\\\'\'+k+\'n\\\').value=this.value" onchange="smcOp(\\\'\'+k+\'\\\',this.value)"></div>\'});\nh+=\'<div style="display:flex;gap:10px;padding-top:14px"><button class="btn" style="flex:1;background:var(--green);color:#062b14;font-weight:800" onclick="smcSaveAll()">Save</button><button class="btn" style="flex:1" onclick="document.getElementById(\\\'smcModal\\\').remove()">Close</button></div><div id="smcSaved" style="color:var(--dim);font-size:12px;padding-top:8px">Changes save on tap. Save button saves everything again and syncs both hosts.</div></div></div>\';document.body.insertAdjacentHTML("beforeend",h)}\nasync function smcSaveAll(){const st=window._st||{};const keys=["smc_killzones","smc_fvg","smc_ob","smc_bos","smc_eq","smc_premium","smc_labels","smc_max","smc_killzones_opacity","smc_fvg_opacity","smc_ob_opacity","smc_bos_opacity","smc_eq_opacity","smc_premium_opacity","smc_labels_opacity"];for(const k of keys){const n=document.getElementById(k+"n");await set(k,n?parseInt(n.value)||0:st[k])}const e=document.getElementById("smcSaved");if(e)e.textContent="Saved and synced.";toast("SMC settings saved.")}\nasync function smcOp(k,v){v=Math.max(0,Math.min(100,parseInt(v)||0));const r=document.getElementById(k+"r"),n=document.getElementById(k+"n");if(r)r.value=v;if(n)n.value=v;await set(k,v)}\nfunction kzModal(){\n const st=window._st||{};\n const defs=[[\'kz_asian\',\'Asian killzone\',\'Asian|20:00|00:00|#26c6da|35\'],\n [\'kz_london\',\'London killzone\',\'London|02:00|05:00|#ab47bc|35\'],\n [\'kz_nyam\',\'New York AM killzone\',\'NY AM|07:00|10:00|#2ee66b|35\'],\n [\'kz_ldnclose\',\'London close killzone\',\'LDN Close|10:00|12:00|#ffa726|35\'],\n [\'kz_nypm\',\'New York PM killzone\',\'NY PM|13:30|16:00|#ec407a|35\']];\n const old=$(\'kzModal\');if(old)old.remove();\n const d=document.createElement(\'div\');d.id=\'kzModal\';\n d.style.cssText=\'position:fixed;inset:0;z-index:99;background:rgba(5,8,14,.72);display:flex;align-items:center;justify-content:center;padding:14px\';\n let rows=\'<div style="display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 4px">\'\n  +defs.map(([key,label,dflt],i)=>\'<button type="button" class="btn kztab" data-k="\'+key+\'" onclick="kzTab(&quot;\'+key+\'&quot;)" style="\'+(i===0?\'background:var(--green);color:#062b14;border-color:var(--green);font-weight:800\':\'\')+\'">\'+String(st[key]||dflt).split(\'|\')[0]+\'</button>\').join(\'\')+\'</div>\';\n const cols=[\'#26c6da\',\'#ab47bc\',\'#2ee66b\',\'#ffa726\',\'#ec407a\',\'#42a5f5\',\'#ffee58\',\'#ff5252\'];\n defs.forEach(([key,label,dflt],i)=>{\n  const a=String(st[key]||dflt).split(\'|\');\n  rows+=\'<div class="kzrow" id="\'+key+\'row" style="display:\'+(i===0?\'block\':\'none\')+\';padding:12px 0">\'\n  +\'<div style="display:flex;justify-content:space-between;align-items:center;gap:10px">\'\n  +\'<input type="text" id="\'+key+\'n" maxlength="24" value="\'+a[0].replaceAll(\'"\',\'&quot;\')+\'" title="Name" style="width:140px;padding:7px 10px;font-weight:700">\'\n  +\'<label style="display:flex;gap:5px;align-items:center;color:var(--dim);font-size:13px;cursor:pointer"><input type="checkbox" id="\'+key+\'v" \'+(a[5]!==\'0\'?\'checked\':\'\')+\' style="accent-color:var(--green)">Show</label></div>\'\n  +\'<div style="display:flex;gap:8px;align-items:center;margin-top:12px">\'\n  +\'<input type="time" id="\'+key+\'s" value="\'+a[1]+\'" title="Start, New York" style="padding:7px 9px;color-scheme:dark"><span style="color:var(--dim)">-</span>\'\n  +\'<input type="time" id="\'+key+\'e" value="\'+a[2]+\'" title="End, New York" style="padding:7px 9px;color-scheme:dark"></div>\'\n  +\'<input type="hidden" id="\'+key+\'h" value="\'+a[3]+\'">\'\n  +\'<div style="display:flex;gap:9px;margin-top:14px">\'\n  +cols.map(c=>\'<button type="button" title="\'+c+\'" onclick="kzPick(&quot;\'+key+\'&quot;,&quot;\'+c+\'&quot;)" style="width:26px;height:26px;border-radius:50%;border:2px solid var(--line);background:\'+c+\';padding:0;cursor:pointer"></button>\').join(\'\')+\'</div>\'\n  +\'<label style="display:flex;gap:10px;align-items:center;color:var(--dim);font-size:13px;margin-top:14px">Opacity <input type="range" id="\'+key+\'o" min="0" max="100" value="\'+a[4]+\'" style="flex:1" oninput="this.nextElementSibling.textContent=this.value"><b>\'+a[4]+\'</b></label>\'\n  +\'</div>\'});\n d.innerHTML=\'<div style="background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:18px;max-width:620px;width:100%;max-height:92vh;overflow:auto">\'\n +\'<div style="display:flex;justify-content:space-between;align-items:center"><b style="font-size:17px">ICT killzones</b>\'\n +\'<button class="btn" onclick="document.getElementById(&quot;kzModal&quot;).remove()">Close</button></div>\'\n +\'<p style="color:var(--dim);font-size:13px;margin:6px 0 8px">New York time.</p>\'\n +rows\n +\'<div style="display:flex;gap:14px;flex-wrap:wrap;margin-top:10px">\'\n +\'<button type="button" onclick="kzReset()" style="background:none;border:0;color:var(--dim);font-size:13px;cursor:pointer;padding:0">Reset</button>\'\n +\'<button type="button" onclick="kzTrade()" style="background:none;border:0;color:var(--dim);font-size:13px;cursor:pointer;padding:0">Trade sessions only</button>\'\n +\'<button type="button" onclick="kzNames()" style="background:none;border:0;color:var(--dim);font-size:13px;cursor:pointer;padding:0">Naam \'+(String(st.kz_names)===\'0\'?\'off\':\'on\')+\'</button></div>\'\n +\'<div style="display:flex;gap:6px;align-items:center;padding:12px 0 2px;flex-wrap:wrap"><span style="color:var(--dim);font-size:13px;flex:1">Tint opacity</span>\'\n +[0,2,4,7,12,20].map(v=>\'<button class="btn" onclick="set(&quot;kz_tint&quot;,\'+v+\')">\'+v+\'</button>\').join(\'\')\n +\'</div><button class="btn savebtn" id="kzSaveAll" style="width:100%;margin-top:12px">Save all</button></div>\';\n document.body.appendChild(d);fillSliders(d);\n d.onclick=e=>{if(e.target===d)d.remove()};\n $(\'kzSaveAll\').onclick=async e=>{\n const b=e.target;b.disabled=true;b.textContent=\'Saving...\';\n const body={};\n for(const [key] of defs)\n  body[key]=[$(\'\'+key+\'n\').value,$(\'\'+key+\'s\').value,$(\'\'+key+\'e\').value,$(\'\'+key+\'h\').value,$(\'\'+key+\'o\').value,$(\'\'+key+\'v\').checked?\'1\':\'0\'].join(\'|\');\n try{\n  const r=await api(\'/api/settings\',body);\n  if(!r.ok||r.saved===false)throw new Error(\'save failed\');\n  if(window._st)Object.assign(window._st,body);\n  d.remove();toast(\'Killzones saved and synced.\');load()}\n catch(err){b.disabled=false;b.textContent=\'Save all\';toast(\'Save failed. Try again.\')}}}\nconst ICT_DEFS=[[\'ict_buob\',\'Bu-OB\',\'#2ee66b|5|#2ee66b|45|16|#2ee66b|100|1\'],\n[\'ict_beob\',\'Be-OB\',\'#ff5252|5|#ff5252|45|16|#ff5252|100|1\'],\n[\'ict_bubb\',\'Bu-BB\',\'#00bfa5|5|#00bfa5|45|16|#00bfa5|100|1\'],\n[\'ict_bebb\',\'Be-BB\',\'#ff9100|5|#ff9100|45|16|#ff9100|100|1\'],\n[\'ict_fvg\',\'FVG\',\'#ffffff|6|#ffffff|0|12|#ffffff|100|1\']];\nfunction ictParse(v,dflt){let a=String(v||dflt).split(\'|\');\n if(a.length<8)a=[a[0],a[1],a[0],45,16,a[0],100,a[2]||1];return a}\nfunction ictReset(){ICT_DEFS.forEach(([k,,v])=>{const a=v.split(\'|\');\n ictSetColour(k,a[0]);\n $(k+\'bo\').value=a[1];$(k+\'bov\').textContent=a[1];$(k+\'oo\').value=a[3];$(k+\'oov\').textContent=a[3];\n $(k+\'ts\').value=a[4];$(k+\'tsv\').textContent=a[4];$(k+\'to\').value=a[6];$(k+\'tov\').textContent=a[6];\n $(k+\'v\').checked=true});\n ICT_DEFS.forEach(([k])=>ictPreview(k));\n $(\'ict_extend\').value=20;$(\'ict_max\').value=6;toast(\'Defaults loaded. Tap Save.\')}\nasync function ictLabels(){const st=window._st||{};\n await set(\'ict_labels\',String(st.ict_labels)===\'0\'?1:0);ictModal()}\nfunction ictColourBlock(key,label,a){\n const cols=[\'#2ee66b\',\'#26c6da\',\'#42a5f5\',\'#ab47bc\',\'#ec407a\',\'#ef5350\',\'#ffa726\',\'#ffee58\',\'#ffffff\',\'#90a4ae\'];\n return \'<input type="hidden" id="\'+key+\'h" value="\'+a[0]+\'">\'\n +\'<input type="hidden" id="\'+key+\'xh" value="\'+a[0]+\'">\'\n +\'<input type="hidden" id="\'+key+\'th" value="\'+a[0]+\'">\'\n +\'<div id="\'+key+\'prev" style="margin:10px 0;border:2px solid \'+a[0]+\';background:\'+a[0]+\'14;border-radius:10px;padding:12px;color:\'+a[0]+\';font-weight:700;font-size:\'+a[4]+\'px">\'+label+\' preview</div>\'\n +\'<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px">\'\n +cols.map(c=>\'<button type="button" title="\'+c+\'" onclick="ictSetColour(&quot;\'+key+\'&quot;,&quot;\'+c+\'&quot;)" style="width:28px;height:28px;flex:0 0 28px;border-radius:50%;border:2px solid var(--line);background:\'+c+\';padding:0;cursor:pointer"></button>\').join(\'\')\n +\'</div>\'}\nfunction ictSetColour(key,c){\n [key+\'h\',key+\'xh\',key+\'th\'].forEach(id=>$(id).value=c);\n $(key+\'dot\').style.background=c;ictPreview(key)}\nfunction ictAlpha(hex,pct){return hex+Math.round(pct/100*255).toString(16).padStart(2,\'0\')}\nfunction ictPreview(key){\n const c=$(key+\'h\').value,p=$(key+\'prev\');if(!p)return;\n p.style.background=ictAlpha(c,+$(key+\'bo\').value);\n p.style.borderColor=ictAlpha(c,+$(key+\'oo\').value);\n p.style.color=ictAlpha(c,+$(key+\'to\').value);\n p.style.fontSize=$(key+\'ts\').value+\'px\'}\nfunction ictSlider(id,label,val,max,key){\n return \'<div style="display:flex;align-items:center;gap:7px;padding:3px 0">\'\n +\'<span style="width:95px;font-size:13px;color:var(--dim)">\'+label+\'</span>\'\n +\'<input type="range" id="\'+id+\'" min="0" max="\'+max+\'" value="\'+val+\'" style="flex:1;accent-color:var(--green)" oninput="document.getElementById(&quot;\'+id+\'v&quot;).textContent=this.value;ictPreview(&quot;\'+key+\'&quot;)">\'\n +\'<span id="\'+id+\'v" style="width:26px;text-align:right;font-size:13px;color:var(--dim)">\'+val+\'</span></div>\'}\nfunction fillSliders(root){(root||document).querySelectorAll(\'input[type=range]\').forEach(r=>{\n const upd=()=>r.style.setProperty(\'--fill\',((r.value-r.min)/(r.max-r.min)*100)+\'%\');\n r.addEventListener(\'input\',upd);upd()})}\nfunction ictModal(){\n const st=window._st||{};\n const old=$(\'ictModal\');if(old)old.remove();\n const d=document.createElement(\'div\');d.id=\'ictModal\';\n d.style.cssText=\'position:fixed;inset:0;z-index:99;background:rgba(5,8,14,.72);display:flex;align-items:center;justify-content:center;padding:14px\';\n let rows=\'\';\n ICT_DEFS.forEach(([key,label,dflt])=>{\n  const a=ictParse(st[key],dflt);\n  rows+=\'<div style="border-bottom:1px solid var(--line)">\'\n  +\'<div style="display:flex;align-items:center;gap:8px;padding:9px 0;cursor:pointer" onclick="const e=document.getElementById(&quot;\'+key+\'body&quot;);e.style.display=e.style.display==&quot;none&quot;?&quot;block&quot;:&quot;none&quot;">\'\n  +\'<span id="\'+key+\'dot" style="width:14px;height:14px;border-radius:50%;background:\'+a[0]+\';flex:0 0 14px"></span>\'\n  +\'<b style="flex:1;font-size:14px">\'+label+\'</b><span style="color:var(--dim);font-size:12px">edit</span>\'\n  +\'<label style="color:var(--dim);font-size:12px;cursor:pointer" onclick="event.stopPropagation()"><input type="checkbox" id="\'+key+\'v" \'+(a[7]!==\'0\'?\'checked\':\'\')+\' style="accent-color:var(--green)"> Show</label></div>\'\n  +\'<div id="\'+key+\'body" style="display:none;padding:2px 0 12px">\'\n  +ictColourBlock(key,label,a)\n  +ictSlider(key+\'bo\',\'Background opacity\',a[1],100,key)\n  +ictSlider(key+\'oo\',\'Border opacity\',a[3],100,key)\n  +ictSlider(key+\'to\',\'Text opacity\',a[6],100,key)\n  +ictSlider(key+\'ts\',\'Text size\',a[4],40,key)\n  +\'</div></div>\'});\n d.innerHTML=\'<div style="background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:16px;max-width:520px;width:100%;max-height:92vh;overflow:auto">\'\n +\'<div style="display:flex;justify-content:space-between;align-items:center"><b style="font-size:17px">ICT zones</b>\'\n +\'<button class="btn" onclick="document.getElementById(&quot;ictModal&quot;).remove()">Close</button></div>\'\n +\'<p style="color:var(--dim);font-size:12px;margin:4px 0 6px">Tap a zone, then tap a colour. It sets background, outline and text together.</p>\'\n +rows\n +\'<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding-top:12px">\'\n +\'<label style="color:var(--dim);font-size:13px">Extend <input type="number" id="ict_extend" min="0" max="60" value="\'+(st.ict_extend||20)+\'" style="width:52px;padding:5px 6px"></label>\'\n +\'<label style="color:var(--dim);font-size:13px">Max <input type="number" id="ict_max" min="1" max="20" value="\'+(st.ict_max||6)+\'" style="width:48px;padding:5px 6px"></label>\'\n +\'<button class="btn" onclick="ictLabels()">Label \'+(String(st.ict_labels)===\'0\'?\'off\':\'on\')+\'</button>\'\n +\'<button class="btn" onclick="ictReset()">Reset</button>\'\n +\'<button class="btn savebtn" id="ictSaveAll" style="flex:1">Save</button></div></div>\';\n document.body.appendChild(d);fillSliders(d);ICT_DEFS.forEach(([k])=>ictPreview(k));\n d.onclick=e=>{if(e.target===d)d.remove()};\n $(\'ictSaveAll\').onclick=async e=>{\n const b=e.target;b.disabled=true;b.textContent=\'Saving...\';\n const body={ict_extend:$(\'ict_extend\').value,ict_max:$(\'ict_max\').value};\n for(const [key] of ICT_DEFS)\n  body[key]=[$(\'\'+key+\'h\').value,$(\'\'+key+\'bo\').value,$(\'\'+key+\'xh\').value,$(\'\'+key+\'oo\').value,\n   $(\'\'+key+\'ts\').value,$(\'\'+key+\'th\').value,$(\'\'+key+\'to\').value,$(\'\'+key+\'v\').checked?\'1\':\'0\'].join(\'|\');\n try{\n  const r=await api(\'/api/settings\',body);\n  if(!r.ok||r.saved===false)throw new Error(\'save failed\');\n  if(window._st)Object.assign(window._st,body);\n  d.remove();toast(\'ICT zones saved and synced.\');load()}\n catch(err){b.disabled=false;b.textContent=\'Save\';toast(\'Save failed. Try again.\')}}}\n\nfunction fibModal(){\n const st=window._st||{};\n const cur=String(st.fib_levels||\'0,0.5,0.62,0.705,0.79,0.886,1,1.1\').split(\',\').map(Number).filter(v=>!isNaN(v));\n let lv=[0,0.236,0.382,0.5,0.618,0.62,0.705,0.786,0.79,0.886,1,1.1,1.272,1.618]\n  .map(v=>[v,cur.includes(v)?1:0]);\n cur.forEach(v=>{if(!lv.some(x=>x[0]===v))lv.push([v,1])});\n lv.sort((a,b)=>a[0]-b[0]);\n const old=$(\'fibModal\');if(old)old.remove();\n const d=document.createElement(\'div\');d.id=\'fibModal\';\n d.style.cssText=\'position:fixed;inset:0;z-index:99;background:rgba(5,8,14,.72);display:flex;align-items:center;justify-content:center;padding:14px\';\n d.innerHTML=\'<div style="background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:16px;max-width:440px;width:100%;max-height:92vh;overflow:auto">\'\n +\'<div style="display:flex;justify-content:space-between;align-items:center"><b style="font-size:17px">Fib levels</b>\'\n +\'<button class="btn" onclick="document.getElementById(&quot;fibModal&quot;).remove()">Close</button></div>\'\n +\'<div id="fibList" style="margin-top:8px"></div>\'\n +\'<div style="display:flex;gap:8px;margin-top:12px"><input type="text" id="fibOwn" placeholder="Apna level likho, jiven 0.65" style="flex:1;padding:9px 12px">\'\n +\'<button class="btn" id="fibAdd">Add</button></div>\'\n +\'<button class="btn savebtn" id="fibSave" style="width:100%;margin-top:10px">Save</button></div>\';\n document.body.appendChild(d);\n const draw=()=>{$(\'fibList\').innerHTML=lv.map((x,i)=>\n  \'<div style="display:flex;justify-content:space-between;align-items:center;padding:6px 2px;border-bottom:1px solid var(--line)">\'\n  +\'<input type="text" value="\'+x[0]+\'" data-n="\'+i+\'" style="width:90px;background:transparent;border:0;color:var(--ink);font-size:14px;padding:4px 6px">\'\n  +\'<input type="checkbox" data-i="\'+i+\'" \'+(x[1]?\'checked\':\'\')+\' style="accent-color:var(--green);width:17px;height:17px"></div>\').join(\'\');\n  d.querySelectorAll(\'[data-i]\').forEach(c=>c.onchange=()=>lv[c.dataset.i][1]=c.checked?1:0);\n  d.querySelectorAll(\'[data-n]\').forEach(r=>r.onchange=()=>{const v=parseFloat(r.value);\n   if(!isNaN(v))lv[r.dataset.n][0]=v;draw()})};\n draw();\n $(\'fibAdd\').onclick=()=>{const v=parseFloat($(\'fibOwn\').value);\n  if(isNaN(v))return;lv.push([v,1]);lv.sort((a,b)=>a[0]-b[0]);$(\'fibOwn\').value=\'\';draw()};\n d.onclick=e=>{if(e.target===d)d.remove()};\n $(\'fibSave\').onclick=async e=>{const b=e.target;b.disabled=true;b.textContent=\'Saving...\';\n  const val=lv.filter(x=>x[1]).map(x=>x[0]).sort((a,b)=>a-b).join(\',\');\n  try{const r=await api(\'/api/settings\',{fib_levels:val});\n   if(!r.ok||r.saved===false)throw new Error(\'save failed\');\n   if(window._st)window._st.fib_levels=val;\n   d.remove();toast(\'Fib levels saved and synced.\');load()}\n  catch(err){b.disabled=false;b.textContent=\'Save\';toast(\'Save failed. Try again.\')}}}\n\nfunction go(t){tab=t;query=\'\';\nsessionStorage.setItem(\'tab\',t);\ndocument.querySelectorAll(\'.row.hide\').forEach(r=>r.classList.remove(\'hide\'));\ndocument.querySelectorAll(\'.grp\').forEach(g=>g.style.display=\'\');\nconst em=$(\'empty\');if(em)em.style.display=\'none\';\nconst nav=document.querySelector(\'.bottomnav\');\nif(nav){\nconst i=TABS.findIndex(x=>x[0]===t);\nconst sl=nav.querySelector(\'.slider\');\nif(sl)sl.style.transform=\'translateX(\'+(i*100)+\'%)\';\nif(nav.classList.contains(\'style-liquid\')){liquidPaint(nav);\nif(liq.slots){liq.target=liq.slots[i];liquidRun(nav)}}\nnav.classList.remove(\'min\');\ndocument.querySelectorAll(\'nav button\').forEach((b,j)=>\nb.classList.toggle(\'on\',TABS[j%5][0]===t));\ndocument.querySelectorAll(\'section\').forEach((s,j)=>\ns.classList.toggle(\'on\',TABS[j][0]===t));\nconst q=$(\'q\');if(q)q.value=\'\';\nwindow.scrollTo(0,0);return}\nload();window.scrollTo(0,0)}\nlet findT;function find(q){clearTimeout(findT);findT=setTimeout(()=>{\nquery=q.trim().toLowerCase();\ndocument.querySelectorAll(\'.grp\').forEach(g=>g.style.display=query?\'none\':\'\');\ndocument.querySelectorAll(\'details.navsec\').forEach(d=>{\n if(query)d.open=true;\n else if(d.classList.contains(\'danger\'))d.open=false;\n else d.open=sessionStorage.getItem(\'navsec\')===\'1\'});\nlet any=false;\ndocument.querySelectorAll(\'.row\').forEach(r=>{\n const show=!query||r.textContent.toLowerCase().includes(query);\n r.classList.toggle(\'hide\',!show);if(show)any=true});\ndocument.querySelectorAll(\'section\').forEach((sec,j)=>{\n sec.classList.toggle(\'on\',query?!!sec.querySelector(\'.row:not(.hide)\')\n  :TABS[j][0]===tab)});\ndocument.querySelectorAll(\'.bottomnav button\').forEach((b,j)=>\n b.classList.toggle(\'on\',!query&&TABS[j][0]===tab));\nconst em=$(\'empty\');if(em)em.style.display=query&&!any?\'block\':\'none\';\nif(query)window.scrollTo(0,0)},120)}\nconst brand=`<div class="brand"><img src="/avatar.jpg" alt="PepeLord">\n<div><div class="word">Tradingo <span class="x">×</span>\n<span class="pl">PepeLord</span></div>\n<div class="tag">Admin dashboard</div></div></div>`;\n\nlet liq={x:0,v:0,target:0,raf:0,last:0};\nfunction liquidPaint(nav){\n if(!liq.W)return;\n const W=liq.W,H=liq.H,slots=liq.slots;\n const skin=nav.querySelector(\'.skin\');skin.setAttribute(\'viewBox\',\'0 0 \'+W+\' \'+H);\n const q=Math.max(-1,Math.min(1,liq.v/1100)),mag=Math.abs(q),S=12;\n const sL=Math.max(S*.55,Math.min(S*2.1,S*(1+.06*mag+.4*q)));\n const sR=Math.max(S*.55,Math.min(S*2.1,S*(1+.06*mag-.4*q)));\n const R=18,rb=27,bx=liq.x;\n const reach=s=>Math.sqrt(Math.max((s+rb)**2-s*s,1));\n const wing=(s,side)=>{const L=s+rb,sx=bx+side*reach(s);\n  return{sx,tx:sx+((bx-sx)/L)*s,ty:s+((0-s)/L)*s}};\n const A=wing(sL,-1),B=wing(sR,1),n=v=>v.toFixed(2);\n const cl=v=>Math.max(R,Math.min(W-R,v));\n let sweep=((Math.atan2(A.ty,A.tx-bx)-Math.atan2(B.ty,B.tx-bx))*180)/Math.PI;\n while(sweep<0)sweep+=360;\n nav.querySelector(\'.skinfill\').setAttribute(\'d\',\n  \'M0 \'+R+\'A\'+R+\' \'+R+\' 0 0 1 \'+R+\' 0L\'+n(cl(A.sx))+\' 0\'+\n  \'A\'+n(sL)+\' \'+n(sL)+\' 0 0 1 \'+n(A.tx)+\' \'+n(A.ty)+\n  \'A\'+rb+\' \'+rb+\' 0 \'+(sweep>180?1:0)+\' 0 \'+n(B.tx)+\' \'+n(B.ty)+\n  \'A\'+n(sR)+\' \'+n(sR)+\' 0 0 1 \'+n(cl(B.sx))+\' 0L\'+(W-R)+\' 0\'+\n  \'A\'+R+\' \'+R+\' 0 0 1 \'+W+\' \'+R+\'L\'+W+\' \'+(H-R)+\'A\'+R+\' \'+R+\' 0 0 1 \'+(W-R)+\' \'+H+\n  \'L\'+R+\' \'+H+\'A\'+R+\' \'+R+\' 0 0 1 0 \'+(H-R)+\'Z\');\n const sx=1+.07*mag;\n nav.querySelector(\'.bead\').style.transform=\n  \'translate3d(\'+bx+\'px,0,0) scale(\'+sx+\',\'+(1/sx)+\')\'}\nfunction liquidRun(nav){\n if(liq.raf)return;liq.last=performance.now();\n const loop=now=>{liq.raf=0;\n  const dt=Math.min((now-liq.last)/1000,1/30);liq.last=now;\n  let step=dt;while(step>0){const hh=Math.min(step,1/240);\n   liq.v+=(-142*(liq.x-liq.target)-19.3*liq.v)*hh;liq.x+=liq.v*hh;step-=hh}\n  liquidPaint(nav);\n  if(Math.abs(liq.x-liq.target)>.05||Math.abs(liq.v)>.6)\n   liq.raf=requestAnimationFrame(loop);\n  else{liq.x=liq.target;liq.v=0;liquidPaint(nav)}};\n liq.raf=requestAnimationFrame(loop)}\nfunction liquidInit(){\n const nav=document.querySelector(\'.bottomnav.style-liquid\');\n if(!nav)return;\n const r=nav.getBoundingClientRect();\n liq.W=Math.round(r.width);liq.H=Math.round(r.height);\n liq.slots=[...nav.querySelectorAll(\'button\')].map(b=>{\n  const bb=b.getBoundingClientRect();return bb.left-r.left+bb.width/2});\n const i=Math.max(0,TABS.findIndex(x=>x[0]===tab));\n liquidPaint(nav);\n if(liq.slots){liq.x=liq.target=liq.slots[i];liq.v=0;liquidPaint(nav)}}\nlet resizeT;addEventListener(\'resize\',()=>{clearTimeout(resizeT);\nresizeT=setTimeout(liquidInit,120)});\nlet lastScroll=0,scrollTick=false;\naddEventListener(\'scroll\',()=>{\n if(scrollTick)return;scrollTick=true;\n requestAnimationFrame(()=>{scrollTick=false;\n  const nav=document.querySelector(\'.bottomnav.style-glass\');\n  if(!nav)return;\n  const y=scrollY,d=y-lastScroll;\n  if(y<=8)nav.classList.remove(\'min\');\n  else if(d>6)nav.classList.add(\'min\');\n  else if(d<-6)nav.classList.remove(\'min\');\n  if(Math.abs(d)>6||y<=8)lastScroll=y})},{passive:true});\n\nasync function load(keepFocus){const s=await api(\'/api/status\');\nif(!s.login&&!s.settings){$(\'app\').innerHTML=\'<div class="loginwrap"><div class="login">\'\n+\'<h1>Could not load</h1><p>\'+esc(s.error||\'The dashboard did not answer.\')+\'</p>\'\n+\'<button class="btn primary" onclick="load()">Try again</button></div></div>\';return}\nif(s.login){$(\'app\').innerHTML=`<div class="loginwrap"><div class="login">\n${brand}<div class="candles"><i style="height:12px;background:#26c6da"></i><i style="height:18px;background:#26c6da"></i><i style="height:10px;background:#e91e63"></i><i style="height:22px;background:#26c6da"></i><i style="height:15px;background:#e91e63"></i><i style="height:26px;background:#26c6da"></i><i style="height:19px;background:#26c6da"></i><i style="height:13px;background:#e91e63"></i><i style="height:28px;background:#26c6da"></i></div>\n<h1>Welcome back</h1>\n<p>Admin only. Enter the dashboard password to manage PepeLord.</p>\n<div class="err" id="err"></div>\n<label for="pw">Password</label>\n<div class="pwwrap"><input type="password" id="pw" placeholder="Enter password" autocomplete="current-password">\n<button type="button" class="eye" id="eye" aria-label="Hold to show password"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg></button></div>\n<button class="btn primary" id="signin" onclick="login()">Sign in</button>\n<div class="foot">Hold the eye to peek at your password.</div>\n<div class="credit">Developed by <a href="https://yallahhabibi.is-a.dev/" target="_blank" rel="noopener">Yallah Habibi</a></div>\n</div></div>`;\nconst pw=$(\'pw\'),eye=$(\'eye\');\nconst show=v=>{pw.type=v?\'text\':\'password\';eye.classList.toggle(\'on\',v)};\neye.addEventListener(\'pointerdown\',e=>{e.preventDefault();show(true)});\n[\'pointerup\',\'pointerleave\',\'pointercancel\'].forEach(ev=>eye.addEventListener(ev,()=>show(false)));\npw.addEventListener(\'keydown\',e=>{if(e.key===\'Enter\')login()});\npw.addEventListener(\'input\',()=>$(\'err\').classList.remove(\'show\'));\npw.focus();return}\nconst st=s.settings;window._st=st;\nconst feed=(n,ok)=>`<div class="feed"><b class="${ok?\'set\':\'miss\'}"></b><small>${n}${ok?\'\':\' offline\'}</small></div>`;\nconst navBtns=TABS.map(([k,l])=>\n`<button class="${tab===k&&!query?\'on\':\'\'}" onclick="go(\'${k}\')">${ICONS[k]}<span>${l}</span></button>`).join(\'\');\nconst navCls=\'bottomnav style-\'+([\'glass\',\'liquid\',\'bubble\'].includes(st.nav_style)?st.nav_style:\'glass\')+\' shape-\'+(st.nav_shape||\'pill\')+\' anim-\'+(st.nav_anim||\'elastic\')\n+\' pill-\'+((st.nav_pill===\'outline\'?\'none\':st.nav_pill)||\'none\')+\' bar-\'+(st.nav_bar||\'dark\')+\' icon-\'+(st.nav_icon||\'green\')+(st.nav_labels===false?\' labels-off\':\'\');\nconst navIdx=Math.max(0,TABS.findIndex(x=>x[0]===tab));\nconst sec=(k,title,body)=>{const parts=body.split(/(?=<div class="grp">)/).filter(x=>x.trim());\nreturn `<section class="${query||tab===k?\'on\':\'\'}"><h2>${title}</h2><div class="stack">`+\nparts.map(x=>`<div class="panel">${x}</div>`).join(\'\')+`</div></section>`};\nconst txt=(key,id,val,max,ph)=>`<span class="inline">\n<input type="text" id="${id}" maxlength="${max}" placeholder="${ph}"\nvalue="${esc(val||\'\')}">\n<button class="btn savebtn" onclick="set(\'${key}\',$(\'${id}\').value)">Save</button></span>`;\nconst kz=(key,id,val)=>{const a=String(val||\'\').split(\'|\');\nconst nm=a[0]||\'\',st0=a[1]||\'00:00\',en=a[2]||\'00:00\',col=a[3]||\'#26c6da\',op=a[4]||35,show=a[5]!==\'0\';\nreturn `<span class="inline" style="flex-wrap:wrap;gap:6px;align-items:center">\n<input type="text" id="${id}n" maxlength="24" value="${esc(nm)}" style="width:86px;padding:5px 9px;font-size:13px" title="Name">\n<input type="time" id="${id}s" value="${esc(st0)}" title="Start, New York" style="color-scheme:dark;width:102px;padding:5px 7px;font-size:13px">\n<input type="time" id="${id}e" value="${esc(en)}" title="End, New York" style="color-scheme:dark;width:102px;padding:5px 7px;font-size:13px">\n<input type="color" id="${id}c" value="${esc(col)}" title="Pick any colour" style="width:30px;height:30px;padding:0;border:none;border-radius:50%;cursor:pointer;background:none" oninput="$(\'${id}h\').value=this.value">\n<input type="text" id="${id}h" value="${esc(col)}" maxlength="7" style="width:70px;padding:5px 7px;font-size:13px" title="Hex colour" oninput="if(/^#[0-9a-fA-F]{6}$/.test(this.value))$(\'${id}c\').value=this.value">\n<input type="number" id="${id}o" min="0" max="100" value="${esc(op)}" style="width:50px;padding:5px 7px;font-size:13px" title="Band opacity">\n<label style="display:flex;gap:5px;align-items:center;color:var(--dim);font-size:13px;cursor:pointer"><input type="checkbox" id="${id}v" ${show?\'checked\':\'\'} style="width:17px;height:17px;accent-color:var(--green)">Show</label>\n<button class="btn savebtn" onclick="set(\'${key}\',[$(\'${id}n\').value,$(\'${id}s\').value,$(\'${id}e\').value,$(\'${id}h\').value,$(\'${id}o\').value,$(\'${id}v\').checked?\'1\':\'0\'].join(\'|\'))">Save</button></span>`};\nconst num=(key,id,val,min,max)=>`<span class="inline">\n<input type="number" id="${id}" min="${min}" max="${max}" value="${val}">\n<button class="btn savebtn" onclick="set(\'${key}\',+$(\'${id}\').value)">Save</button></span>`;\n$(\'app\').innerHTML=`<div class="layout">\n<aside class="side">${brand}<nav>${navBtns}</nav>\n<div class="foot"><span class="pill"><span class="dot${s.online?\'\':\' off\'}"></span>\n${s.online?\'Bot online\':\'Bot offline\'}</span>\n<div class="credit">Developed by <a href="https://yallahhabibi.is-a.dev/" target="_blank" rel="noopener">Yallah Habibi</a></div>\n</div></aside>\n<main><div class="hero"><div class="top">${brand}</div>\n<div><h1>Bot controls</h1>\n<p><span class="dot${s.online?\'\':\' off\'}"></span>${s.online?\'Online\':\'Offline\'} on ${s.host} · Both synced ✓</p></div>\n<div class="search">${ICONS.search}\n<input id="q" type="text" placeholder="Search controls…" value="${query.replaceAll(\'"\',\'&quot;\')}"\noninput="find(this.value)"></div></div>\n${`<section class="${query||tab===\'status\'?\'on\':\'\'}"><h2>Status</h2><div class="stack">\n<div class="panel"><div class="cardhead"><b>Bot health</b><span></span></div>\n<div class="score">\n<div><b>${s.latency}</b><span>ms latency</span></div>\n<div><b>${s.uptime}</b><span>uptime</span></div>\n<div><b>${(s.stats||{}).replies||0}</b><span>replies</span></div>\n<div><b>${(s.stats||{}).charts||0}</b><span>charts</span></div></div>\n<div class="scorefoot"><span class="dot${s.online?\'\':\' off\'}"></span>${s.guilds} server${s.guilds==1?\'\':\'s\'} · ${(s.stats||{}).reactions||0} reactions · ${(s.stats||{}).gifs||0} GIFs</div>\n${(s.hot_topics&&s.hot_topics.length)?\'<div class="chips"><span class="chips-label">Hot topics in chat</span>\'+s.hot_topics.map(([k,v])=>\'<span>\'+esc(String(k).toUpperCase())+\' · \'+(+v||0)+\' mention\'+(v>1?\'s\':\'\')+\'</span>\').join(\'\')+\'</div>\':\'\'}\n</div>\n<div class="panel"><div class="cardhead"><b>Market sessions</b><span>New York time</span></div>\n<div class="sess" id="sess"></div></div>\n<div class="panel"><div class="cardhead"><b>Brain quota today</b><span>reset ${(()=>{const n=new Date(),m=new Date(n);m.setUTCHours(24,0,0,0);const s=Math.floor((m-n)/1000);return Math.floor(s/3600)+\'h \'+Math.floor(s%3600/60)+\'m\'})()}</span></div>\n<div class="usage">${(()=>{const day=(s.usage||{})[new Date().toISOString().slice(0,10)]||{};const q=[[\'Gemini\',1000,\'gemini\',\'#2ee66b\',\'\'],[\'Groq\',1000,\'groq\',\'#26c6da\',\'backup\'],[\'OpenRouter\',50,\'openrouter\',\'#e91e63\',\'third\']].map(([n,tot,k,c,tag])=>({n,tot,c,tag,u:day[k]||0}));const bar=x=>\'<div class="qbar"><i style="background:\'+x.c+\';width:\'+(x.u?\'max(8px,\'+Math.min(100,x.u/x.tot*100)+\'%)\':\'0\')+\'"></i></div>\';const m=q[0];return \'<div class="qmain"><div class="qrow"><b>\'+m.n+\'</b><span>\'+m.u+\' / \'+m.tot+\' · <span class="legend">\'+(m.tot-m.u)+\' left</span></span></div>\'+bar(m)+\'</div><div class="qsub">\'+q.slice(1).map(x=>\'<div><b>\'+x.n+\'</b> <span class="legend">\'+x.tag+\'</span><div class="legend" style="margin-top:2px">\'+x.u+\' / \'+x.tot+\' · \'+(x.tot-x.u)+\' left</div>\'+bar(x)+\'</div>\').join(\'\')+\'</div>\'})()}<p class="legend">Charts still work if quota ends.</p></div></div>\n<div class="panel"><div class="cardhead"><b>Usage</b><span></span></div>\n<div class="usage" id="usage"></div></div>\n<div class="panel"><div class="cardhead"><b>Quick actions</b><span></span></div><div class="qarow"><div class="qat"><b>Pause replies</b><p>${st.paused?\'Replies are paused\':\'Replies are on\'}</p></div>\n<button class="psw${st.paused?\' on\':\'\'}" role="switch" aria-checked="${!!st.paused}" aria-label="Pause replies" onclick="set(\'paused\',${!st.paused})"><i></i></button></div>\n<div class="qarow"><div class="qat"><b>Test brains</b><p>Gemini, Groq and OpenRouter</p></div>\n<button class="btn qtest" id="braintest" onclick="brainTest()">Test</button></div>\n<div id="brainout" class="legend" style="padding:0 16px 14px"></div></div>\n</div></section>`}\n${sec(\'personality\',\'Personality\',grp(\'How he talks\')+\nrow(\'Sarcasm level\',\'Mild teasing, moderate wit, or full savage roast.\',\nseg(\'mode\',st.mode,[\'mild\',\'full\',\'savage\']))+\nrow(\'Reply length\',\'Short is one line under 20 words. Medium allows 2 to 3 sentences.\',\nseg(\'length\',st.length,[\'short\',\'medium\']))+\nrow(\'Slang\',\'Chat slang in replies.\',\nseg(\'slang\',st.slang,[\'none\',\'light\',\'normal\']))+\nrow(\'Humble mode\',\'On: laughs off pokes and avoids fights. Off: roasts back straight away.\',\ntog(\'humble\',st.humble))+\nrow(\'Warmth\',\'How warm he sounds under the wit. Chill is deadpan, warm is encouraging.\',\nseg(\'warmth\',st.warmth||\'normal\',[\'chill\',\'normal\',\'warm\']))+\nrow(\'Emojis in replies\',\'Emoji with a reply.\',\nseg(\'emoji\',st.emoji||\'sometimes\',[\'none\',\'sometimes\',\'often\']))+\ngrp(\'Trading and admins\')+row(\'Trading focus\',\'Which method he leans on first in trading answers.\',\nseg(\'trading_focus\',st.trading_focus||\'balanced\',[\'smc\',\'balanced\',\'priceaction\']))+\nrow(\'Roast target\',\'Roast the plan only, the person lightly, or both.\',seg(\'roast_target\',st.roast_target||\'plan\',[\'plan\',\'person\',\'both\']))+\nrow(\'Admin mode\',\'AJ and Crowley both get extra respect, no roasting them.\',tog(\'admin_mode\',st.admin_mode!==false))+\nrow(\'AJ names\',\'Comma separated, bot picks randomly. Repeat a name to make it come up more.\',txt(\'admin_names_aj\',\'ajnames\',st.admin_names_aj||\'AJ, AJ, AJ, Boss, Boss Man\',200,\'AJ\'))+\nrow(\'Crowley names\',\'Comma separated, bot picks randomly.\',txt(\'admin_names_crowley\',\'crnames\',st.admin_names_crowley||\'Crowley\',200,\'Crowley\'))+\nrow(\'Admin name use\',\'How often bot uses those names.\',seg(\'admin_name_freq\',st.admin_name_freq||\'sometimes\',[\'never\',\'sometimes\',\'often\']))+\ngrp(\'Rules\')+row(\'Catchphrase\',\'Rare rotating witty sign-off, never the same twice in a row.\',seg(\'catchphrase\',st.catchphrase||\'sometimes\',[\'never\',\'sometimes\',\'often\']))+\nrow(\'Confidence\',\'Careful hedges, sure sounds direct. Never promises profit.\',seg(\'confidence\',st.confidence||\'balanced\',[\'careful\',\'balanced\',\'sure\']))+\nrow(\'Question style\',\'Direct answer, or ask timeframe/style first on trading questions.\',seg(\'question_style\',st.question_style||\'direct\',[\'direct\',\'ask\']))+\nrow(\'Language mix\',\'English only, or a little desi slang mixed in.\',seg(\'language_mix\',st.language_mix||\'english\',[\'english\',\'desi\']))+\nrow(\'Mood of day\',\'Set his mood: normal, happy, tired or savage.\',seg(\'mood\',st.mood||\'normal\',[\'normal\',\'happy\',\'tired\',\'savage\']))+\nrow(\'Extra instructions\',\'Anything else the bot must always follow, in your words.\',\ntxt(\'extra_instructions\',\'extra\',st.extra_instructions,300,\'e.g. call everyone trader\'))+\nrow(\'Banned words\',\'Words the bot must never use, comma separated.\',\ntxt(\'banned_words\',\'banned\',st.banned_words,200,\'word1, word2\')))}\n${sec(\'behaviour\',\'Behaviour\',grp(\'Replies\')+\nrow(\'Self-learning\',\'Watch server chat and learn people, topics and slang over time. Replies only when tagged, learning is silent.\',tog(\'learning\',st.learning))+\nrow(\'Lessons learned\',((s.lessons&&s.lessons.length)?s.lessons.map(x=>esc(x)).join(\'<br>\'):\'No corrections yet. When someone says the bot got it wrong, the lesson lands here and is never repeated.\')+\'<br>\'+(s.facts_count||0)+\' personal facts remembered.\',\'<span></span>\')+\nrow(\'DM replies\',\'Answer people who message the bot directly.\',tog(\'dm_replies\',st.dm_replies))+\nrow(\'Reply without tag\',\'Also answer when someone replies to a bot message, no tag needed.\',\ntog(\'reply_to_bot\',st.reply_to_bot))+\ngrp(\'Reactions and GIFs\')+row(\'Reactions\',\'Emoji reaction on messages that tag the bot.\',tog(\'reactions\',st.reactions))+\nrow(\'Funny GIFs\',\'Sometimes drop a Pepe GIF under the reply, matching the mood.\',tog(\'gifs\',st.gifs))+\nrow(\'GIF chance\',\'How often a GIF shows up with a reply.\',\nseg(\'gif_chance\',st.gif_chance,[10,20,35,50]))+\nrow(\'Typing indicator\',\'Show “PepeLord is typing…” while it thinks.\',tog(\'typing\',st.typing))+\ngrp(\'Brain and limits\')+row(\'Brain\',\'Auto tries Gemini, Groq, OpenRouter. Free limits can run out for the day, then canned replies. Charts still work.\',\nseg(\'brain\',st.brain,[\'auto\',\'gemini\',\'groq\']))+\nrow(\'Rate limit\',\'Replies allowed per user per minute.\',\nnum(\'rate_limit\',\'rl\',st.rate_limit,1,30))+\nrow(\'Memory size\',\'Past messages remembered per person, per channel.\',\nnum(\'memory_size\',\'mem\',st.memory_size,0,24))+\nrow(\'Reaction chance\',\'How often a tagged message gets an emoji reaction.\',\nseg(\'reaction_chance\',st.reaction_chance??100,[25,50,75,100]))+\ngrp(\'Timing and channels\')+row(\'Ping author\',\'Ping the person when replying, so they get a notification.\',\ntog(\'ping_author\',!!st.ping_author))+\nrow(\'Reply delay\',\'Wait before answering, feels human. Seconds.\',seg(\'reply_delay\',st.reply_delay??0,[0,2,5]))+\nrow(\'GIF mood\',\'All moods, or funny GIFs only.\',seg(\'gif_mood\',st.gif_mood||\'all\',[\'all\',\'funny\']))+\nrow(\'Reaction type\',\'Emoji reaction, GIF under reply, or both.\',seg(\'reaction_type\',st.reaction_type||\'emoji\',[\'emoji\',\'gif\',\'both\']))+\nrow(\'Channel lock\',\'Only reply in #general-chat, ignore other channels.\',tog(\'channel_lock\',!!st.channel_lock))+\nrow(\'Quiet hours\',\'Night: no replies midnight to 6am New York.\',seg(\'quiet_hours\',st.quiet_hours||\'off\',[\'off\',\'night\']))+\nrow(\'Muted users\',\'Names or IDs the bot ignores, comma separated.\',txt(\'muted_users\',\'muted\',st.muted_users,300,\'name1, name2\'))+\ngrp(\'News and tools\')+row(\'Auto news\',\'Live forex, crypto and markets news in #news-.\',tog(\'news_auto\',st.news_auto!==false))+\nrow(\'Price alerts\',\'Members set alerts by chat, bot DMs them when price hits.\',tog(\'price_alerts\',st.price_alerts!==false))+\nrow(\'Scheduled posts\',\'Session open posts its relevant pairs: Asia, London, New York, weekdays.\',tog(\'sched_posts\',st.sched_posts!==false))+\nrow(\'Announce\',\'Send a message to #general-chat as the bot.\',\'<span class="inline"><input id="announce" maxlength="1500" placeholder="message to send"><button class="btn" onclick="announce()">Send</button></span>\')+\nrow(\'Try a reply\',\'See what the bot would answer, without Discord.\',\'<span class="inline"><input id="testq" maxlength="500" placeholder="ask something"><button class="btn" onclick="testReply()">Test</button></span><div id="testout" class="legend"></div>\')+\nrow(\'Status text\',\'Shown under the bot name as Listening to …\',\ntxt(\'presence\',\'pres\',st.presence,60,\'your bad takes\')))}\n${sec(\'charts\',\'Charts\',grp(\'Defaults\')+\nrow(\'Charts\',\'/chart command and tagged chart requests.\',tog(\'charts\',st.charts))+\nrow(\'Default style\',\'Used when a tagged request names no style.\',\nseg(\'chart_style\',st.chart_style,[\'dark\',\'light\']))+\nrow(\'Default timeframe\',\'Used when a tagged request names no timeframe.\',\nseg(\'chart_tf\',st.chart_tf,[\'15m\',\'1h\',\'4h\',\'1d\']))+\nrow(\'Default candles\',\'How many candles a tagged chart shows.\',\nseg(\'chart_candles\',st.chart_candles,[50,90,150,200]))+\nrow(\'Default indicator\',\'Shown on tagged charts when none is named.\',\nindDrop(st.chart_indicator))+ grp(\'SMC indicator\')+row(\'SMC customize\',\'Killzones, FVG, OB, BOS, EQH/EQL, premium, labels and opacity. All in one place.\',\'<button class="btn" onclick="smcModal()">Customize</button>\')+grp(\'Session / Killzone design\')+row(\'Killzone design\',\'Pick a design. Preview updates instantly. Save applies it.\',seg(\'kz_design\',st.kz_design,[\'timeline\',\'open\',\'fields\',\'terminal\']))+row(\'Session design\',\'Pick a design. Preview updates instantly. Save applies it.\',seg(\'ses_design\',st.ses_design,[\'timeline\',\'open\',\'chain\',\'fields\',\'terminal\']))+row(\'Preview\',({timeline:\'LONDON ▰▰▰▰▱▱▱▱ 2:00-5:00 AM NY closes in 2h\',open:\'● OPEN LONDON 2:00-5:00 AM NY closes in 2h\',fields:\'OPEN 2:00 AM · CLOSE 5:00 AM · LEFT 2h\',terminal:\'> LONDON_KILLZONE = OPEN 2:00-5:00 NY\',chain:\'Asia ──● London ──○ New York\'})[st.kz_design]||st.kz_design,\'<button class="btn" style="background:var(--green);color:#062b14;font-weight:800" onclick="toast(\\\'Design saved.\\\')">Save</button>\')+grp(\'Watermark\')+row(\'Watermark\',\'Black and white watermark bottom left.\',tog(\'chart_watermark_bottom\',st.chart_watermark_bottom!==false))+row(\'Watermark size\',\'Bottom left watermark.\',`<span class="inline"><input type="range" min="50" max="400" value="${st.chart_watermark_size_pct??100}" oninput="this.nextElementSibling.value=this.value"><input type="number" value="${st.chart_watermark_size_pct??100}" style="width:64px"><button class="save" onclick="set(\'chart_watermark_size_pct\',+this.previousElementSibling.value)">✓</button></span>`)+row(\'Watermark opacity\',\'How visible the bottom watermark is.\',`<span class="inline"><input type="range" min="0" max="100" value="${st.chart_watermark_opacity??40}" oninput="this.nextElementSibling.value=this.value;document.getElementById(\'wmprev\').style.opacity=this.value/100"><input type="number" min="0" max="100" value="${st.chart_watermark_opacity??40}" style="width:64px" oninput="this.previousElementSibling.value=this.value;document.getElementById(\'wmprev\').style.opacity=this.value/100"><button class="save" onclick="set(\'chart_watermark_opacity\',+this.previousElementSibling.value)">✓</button></span>`)+row(\'Watermark preview\',\'Live look on a chart background.\',`<span style="display:block;background:#111521;border:1px solid var(--line);border-radius:10px;padding:14px 16px;min-width:220px"><span id="wmprev" style="font-weight:800;filter:grayscale(1);opacity:${(+st.chart_watermark_opacity||40)/100}">Tradingo × <span style="color:#2ee66b">PepeLord</span></span></span>`)+row(\'Watermark position\',\'Where the watermark sits on the chart.\',seg(\'wm_position\',st.wm_position,[\'bottom-left\',\'bottom-right\',\'center\',\'top-right\']))+row(\'Watermark colour\',\'Auto follows the theme.\',seg(\'wm_colour\',st.wm_colour,[\'auto\',\'white\',\'black\',\'green\',\'grey\']))+row(\'Watermark rotation\',\'Straight or diagonal.\',seg(\'wm_rotation\',st.wm_rotation,[\'straight\',\'diagonal\']))+row(\'Watermark shadow\',\'Soft shadow behind the watermark.\',tog(\'wm_shadow\',st.wm_shadow))+grp(\'Pair watermark\')+row(\'Pair watermark\',\'Large XAU/USD 1h watermark on the chart.\',tog(\'pair_wm\',st.pair_wm))+row(\'Pair design\',\'Big bottom, right vertical, center, top-right ya outline.\',seg(\'pair_wm_design\',st.pair_wm_design,[\'big-bottom\',\'right-vertical\',\'center\',\'top-right\',\'outline\']))+row(\'Pair position\',\'Where the watermark sits.\',seg(\'pair_wm_position\',st.pair_wm_position,[\'bottom-left\',\'bottom-right\',\'center\',\'right\']))+row(\'Pair size\',\'50 to 400.\',`<span class="inline"><input type="range" min="50" max="400" value="${st.pair_wm_size??100}" oninput="this.nextElementSibling.value=this.value"><input type="number" value="${st.pair_wm_size??100}" style="width:64px"><button class="save" onclick="set(\'pair_wm_size\',+this.previousElementSibling.value)">✓</button></span>`)+row(\'Pair opacity\',\'How visible it is.\',`<span class="inline"><input type="range" min="0" max="100" value="${st.pair_wm_opacity??18}" oninput="this.nextElementSibling.value=this.value"><input type="number" value="${st.pair_wm_opacity??18}" style="width:64px"><button class="save" onclick="set(\'pair_wm_opacity\',+this.previousElementSibling.value)">✓</button></span>`)+row(\'Pair colour\',\'Auto follows the theme.\',seg(\'pair_wm_colour\',st.pair_wm_colour,[\'auto\',\'white\',\'black\',\'green\',\'grey\']))+grp(\'Look\')+row(\'Grid lines\',\'Background grid on tagged charts. The ng flag still wins.\',\ntog(\'chart_grid\',st.chart_grid!==false))+\nrow(\'Wide by default\',\'Tagged charts come ultra-wide with 150 candles.\',\ntog(\'chart_wide\',!!st.chart_wide))+\nrow(\'Chart caption\',\'Funny adds a line under the price. Plain is price only.\',\nseg(\'chart_caption\',st.chart_caption||\'funny\',[\'funny\',\'plain\']))+\nrow(\'Logo\',\'Tradingo x Pepe Lord logo top right on charts.\',tog(\'chart_watermark\',st.chart_watermark!==false))+\nrow(\'Logo size\',\'Top right logo.\',seg(\'chart_watermark_size\',st.chart_watermark_size||\'normal\',[\'small\',\'normal\',\'large\']))+\n+\n+\n+\nrow(\'Session shading\',\'Asia, London and New York colour behind candles.\',tog(\'chart_sessions\',!!st.chart_sessions))+\nrow(\'Chart quality\',\'Sharp is recommended. Max 4K for zoom/download.\',seg(\'chart_size\',st.chart_size||\'Sharp\',[\'Fast\',\'Sharp\',\'Max 4K\']))+\nrow(\'Caption change %\',\'Show change percent in the chart caption.\',tog(\'caption_pct\',st.caption_pct!==false))+\ngrp(\'ICT\')+\nrow(\'Fib levels\',st.fib_levels||\'0, 0.5, 0.62, 0.705, 0.79, 0.886, 1, 1.1\',\'<button class="btn" onclick="fibModal()">Open</button>\')+\nrow(\'Zones\',\'Bu-OB, Be-OB, Bu-BB, Be-BB, FVG\',\'<button class="btn" onclick="ictModal()">Open</button>\')+\nrow(\'Killzones\',\'Asian, London, NY AM, LDN Close, NY PM\',\'<button class="btn" onclick="kzModal()">Open</button>\')+\ngrp(\'Limits\')+row(\'Chart cooldown\',\'Seconds one user waits between tagged charts. 0 is off.\',seg(\'chart_cooldown\',+st.chart_cooldown||0,[0,15,30,60]))+\nrow(\'News marker\',\'Red line on charts at high impact news time.\',tog(\'chart_news\',!!st.chart_news)))}\n${`<section class="${query||tab===\'session\'?\'on\':\'\'}"><h2>Session</h2><div class="stack">\n<div class="panel hostpanel"><span class="hostlabel">Host</span><div class="hostbox"><span class="segwrap hostwrap" style="--i:${s.host===\'Altare\'?1:0}"><span class="${s.host!==\'Altare\'?\'on\':\'\'}"><i></i>SillyDev</span><span class="${s.host===\'Altare\'?\'on\':\'\'}"><i></i>Altare</span></span>\n<button class="switchbtn" data-label="Switch to ${s.host===\'Altare\'?\'SillyDev\':\'Altare\'}" onclick="switchHost(this)"><i></i><b>Switch to ${s.host===\'Altare\'?\'SillyDev\':\'Altare\'}</b></button></div></div>\n<div class="panel">`+\n\'<details class="navsec"\'+(query||sessionStorage.getItem(\'navsec\')===\'1\'?\' open\':\'\')+\' ontoggle="sessionStorage.setItem(\\\'navsec\\\',this.open?\\\'1\\\':\\\'0\\\')"><summary>Look: navigation bar</summary>\'+row(\'Nav style\',\'Mobile navigation: glass dock, liquid bead, or glass bubble.\',seg(\'nav_style\',[\'glass\',\'liquid\',\'bubble\'].includes(st.nav_style)?st.nav_style:\'glass\',[\'glass\',\'liquid\',\'bubble\']))+\nrow(\'Glass frost\',\'Frosted glass effect on the glass nav bar.\',tog(\'nav_frost\',!!st.nav_frost))+\nrow(\'Frost amount\',\'0 is clear, 100 is full frost.\',`<span class="inline"><input type="range" min="0" max="100" value="${+st.nav_frost_level||50}" oninput="this.nextElementSibling.textContent=this.value" onchange="set(\'nav_frost_level\',+this.value)"><b>${+st.nav_frost_level||50}</b></span>`)+\nrow(\'Nav shape\',\'Mobile navigation bar corners: full pill, rounded or square.\',\nseg(\'nav_shape\',st.nav_shape||\'pill\',[\'pill\',\'rounded\',\'square\']))+\nrow(\'Nav pill colour\',\'Colour of the sliding pill behind the active tab.\',\nseg(\'nav_pill\',(st.nav_pill===\'outline\'?\'none\':st.nav_pill)||\'none\',[\'none\',\'panel\',\'green\',\'cyan\',\'pink\']))+\nrow(\'Nav animation\',\'How the pill slips from one tab to another.\',\nseg(\'nav_anim\',st.nav_anim||\'elastic\',[\'elastic\',\'smooth\',\'none\']))+\nrow(\'Nav labels\',\'Show tab names under the icons on mobile.\',\ntog(\'nav_labels\',st.nav_labels!==false))+\nrow(\'Nav bar colour\',\'Background of the whole mobile bar.\',\nseg(\'nav_bar\',st.nav_bar||\'dark\',[\'dark\',\'black\',\'grey\']))+\nrow(\'Active icon colour\',\'Colour of the icon on the tab you are on.\',\nseg(\'nav_icon\',st.nav_icon||\'green\',[\'green\',\'white\',\'cyan\',\'pink\']))+\'</details>\'+\n\'<details class="navsec danger"\'+(query?\' open\':\'\')+\'><summary><span>Danger zone<small>Clear memory, clear learning</small></span></summary>\'+\nrow(\'Clear memory\',\'Forget every ongoing chat. Settings stay.\',\n\'<button class="btn danger qtest" onclick="dangerConfirm(\\\'clear_memory\\\',\\\'Clear memory\\\',\\\'Every ongoing chat will be forgotten. This cannot be undone.\\\')">Clear</button>\')+\nrow(\'Clear learning\',\'Forget everything learned from watching chat.\',\n\'<button class="btn danger qtest" onclick="dangerConfirm(\\\'clear_learning\\\',\\\'Clear learning\\\',\\\'Everything learned from watching chat will be forgotten. This cannot be undone.\\\')">Clear</button>\')+\'</details>\'+\nrow(\'Sign out\',\'End this dashboard session.\',\n\'<button class="btn qtest" onclick=act("logout")>Sign out</button>\')+`</div><div class="credit" style="text-align:center;padding:4px">Developed by <a href="https://yallahhabibi.is-a.dev/" target="_blank" rel="noopener">Yallah Habibi</a></div></div></section>`}\n<div class="empty" id="empty">No control matches that search.</div>\n</main></div>\n<nav class="${navCls}"${st.nav_frost?` style="--frost:${(.12+(+st.nav_frost_level||50)/100*.88).toFixed(2)};background:rgba(35,44,71,${(.08+(+st.nav_frost_level||50)/100*.92).toFixed(2)});backdrop-filter:blur(${((+st.nav_frost_level||50)/100*14).toFixed(0)}px)"`:\'\'}><svg class="skin" preserveAspectRatio="none"><path class="skinfill" fill="#232c47"/></svg><i class="bead"></i><i class="slider" style="transform:translateX(${navIdx*100}%)"></i>${navBtns}</nav>`;\nif(query)document.querySelectorAll(\'section\').forEach(s=>{if(!s.querySelector(\'.row:not(.hide)\'))s.classList.remove(\'on\')});\nliquidInit();\nconst uEl=$(\'usage\');if(uEl){\nconst MON=[\'Jan\',\'Feb\',\'Mar\',\'Apr\',\'May\',\'Jun\',\'Jul\',\'Aug\',\'Sep\',\'Oct\',\'Nov\',\'Dec\'];\nconst days=[];const today=new Date();\nconst start=new Date(\'2026-12-25T00:00:00\');const span=Math.min(13,Math.max(0,Math.floor((today-start)/86400000)));for(let i=span;i>=0;i--){const d=new Date(today);d.setDate(today.getDate()-i);\nconst key=d.toISOString().slice(0,10);const v=(s.usage||{})[key]||{};\ndays.push({key,label:d.getDate()+\' \'+MON[d.getMonth()],replies:v.replies||0,charts:v.charts||0})}\nconst max=Math.max(4,...days.map(d=>d.replies+d.charts));\nlet type=\'bars\';try{type=localStorage.getItem(\'usageType\')||\'bars\'}catch(e){}\nconst W=920,H=220,L=44,R=14,T=18,B=36,PW=W-L-R,PH=H-T-B;\nconst y=v=>T+PH-(v/max)*PH;\nlet grid=\'\';\nfor(let i=0;i<=4;i++){const v=Math.round(max*i/4),yy=y(v);\ngrid+=\'<line x1="\'+L+\'" y1="\'+yy+\'" x2="\'+(W-R)+\'" y2="\'+yy+\'" stroke="#252e47" stroke-width="1"/>\'\n+\'<text x="\'+(L-8)+\'" y="\'+(yy+4)+\'" fill="#98a3b3" font-size="11" text-anchor="end">\'+v+\'</text>\'}\nlet body=\'\';\nif(type===\'bars\'){const bw=PW/days.length;\ndays.forEach((d,i)=>{const w=Math.min(bw*0.56,46),x=L+i*bw+(bw-w)/2;\nconst rh=(d.replies/max)*PH,ch=(d.charts/max)*PH;\nbody+=\'<rect x="\'+x+\'" y="\'+y(d.replies)+\'" width="\'+w+\'" height="\'+rh+\'" rx="3" fill="#0fa35c"><title>\'+d.label+\': \'+d.replies+\' replies, \'+d.charts+\' charts</title></rect>\'\n+(d.charts?\'<rect x="\'+x+\'" y="\'+y(d.replies+d.charts)+\'" width="\'+w+\'" height="\'+ch+\'" rx="3" fill="#26c6da"><title>\'+d.label+\': \'+d.charts+\' charts</title></rect>\':\'\')\n+((d.replies+d.charts)?\'<text x="\'+(x+w/2)+\'" y="\'+(y(d.replies+d.charts)-6)+\'" fill="#edf1f5" font-size="11" font-weight="600" text-anchor="middle">\'+(d.replies+d.charts)+\'</text>\':\'\')})}\nelse{const px=i=>L+PW*i/(days.length-1);\nconst line=k=>days.map((d,i)=>(i?\'L\':\'M\')+px(i).toFixed(1)+\' \'+y(d[k]).toFixed(1)).join(\' \');\nif(type===\'area\')body+=\'<path d="\'+line(\'replies\')+\' L\'+px(days.length-1)+\' \'+y(0)+\' L\'+px(0)+\' \'+y(0)+\' Z" fill="rgba(15,163,92,.25)"/>\';\nbody+=\'<path d="\'+line(\'replies\')+\'" fill="none" stroke="#2ee66b" stroke-width="2.5" stroke-linejoin="round"/>\'\n+\'<path d="\'+line(\'charts\')+\'" fill="none" stroke="#26c6da" stroke-width="2.5" stroke-linejoin="round"/>\'\n+days.map((d,i)=>\'<circle cx="\'+px(i)+\'" cy="\'+y(d.replies)+\'" r="3.5" fill="#2ee66b"><title>\'+d.label+\': \'+d.replies+\' replies</title></circle>\'\n+\'<circle cx="\'+px(i)+\'" cy="\'+y(d.charts)+\'" r="3.5" fill="#26c6da"><title>\'+d.label+\': \'+d.charts+\' charts</title></circle>\').join(\'\')}\nconst labels=days.map((d,i)=>{const x=type===\'bars\'?L+(i+0.5)*(PW/days.length):L+PW*i/(days.length-1);\nreturn \'<text x="\'+x+\'" y="\'+(H-12)+\'" fill="#98a3b3" font-size="10.5" text-anchor="middle">\'+d.label+\'</text>\'}).join(\'\');\nconst totR=days.reduce((a,d)=>a+d.replies,0),totC=days.reduce((a,d)=>a+d.charts,0);\nuEl.innerHTML=\'<div class="uhead"><span class="legend">Usage since 25 Dec · \'+totR+\' replies · \'+totC+\' charts</span>\'\n+\'<span class="useg" style="--i:\'+[\'bars\',\'line\',\'area\'].indexOf(type)+\'">\'+[\'bars\',\'line\',\'area\'].map(t=>\'<button class="\'+(type===t?\'on\':\'\')+\'" onclick="setUsage(\\\'\'+t+\'\\\',this)">\'+t[0].toUpperCase()+t.slice(1)+\'</button>\').join(\'\')+\'</span></div>\'\n+\'<svg viewBox="0 0 \'+W+\' \'+H+\'" role="img" aria-label="Usage chart">\'+grid+body+labels+\'</svg>\'\n+\'<div class="ulegend"><span><i style="background:#0fa35c"></i>Replies</span><span><i style="background:#26c6da"></i>Charts</span></div>\'}\nconst sessEl=$(\'sess\');if(sessEl){const now=new Date();\n// Sessions on a New York day timeline. Each session still follows\n// its own city clock (Asia 9-18 Tokyo, London 8-17 London,\n// New York 8-17 New York), so winter/summer shifts on its own\n// and the bars move on the New York timeline by themselves.\nconst loc=tz=>{const d=new Date(now.toLocaleString(\'en-US\',{timeZone:tz}));\nreturn{day:d.getDay(),mins:d.getHours()*60+d.getMinutes(),md:(d.getMonth()+1)+\'-\'+d.getDate()}};\nconst ny=loc(\'America/New_York\');\nconst hol=ny.md===\'12-25\'?\'Christmas holiday\':ny.md===\'1-1\'?\'New Year holiday\':\'\';\nconst wknd=(ny.day===5&&ny.mins>=1020)||ny.day===6||(ny.day===0&&ny.mins<1020);\nconst S=[[\'Asia\',\'Asia/Tokyo\',540,1080,\'#26c6da\',0],[\'London\',\'Europe/London\',480,1020,\'#a855f7\',22],[\'New York\',\'America/New_York\',480,1020,\'#2ee66b\',44]];\nconst fmt=m=>Math.floor(m/60)+\'h \'+(m%60)+\'m\';\nconst clock=m=>{const h=Math.floor(m/60)%24,ap=h<12?\'AM\':\'PM\';return ((h+11)%12+1)+\':\'+String(m%60).padStart(2,\'0\')+\' \'+ap};\nconst zone=new Intl.DateTimeFormat(\'en-US\',{timeZone:\'America/New_York\',timeZoneName:\'short\'}).formatToParts(now).find(x=>x.type===\'timeZoneName\').value;\nlet segs=\'\',openNames=[],next=null;\nS.forEach(([n,tz,a,b,c,top])=>{const t=loc(tz),wk=t.day>0&&t.day<6;\nconst open=!hol&&!wknd&&wk&&t.mins>=a&&t.mins<b;\nif(open)openNames.push(n);\nif(!hol&&!wknd&&wk&&t.mins<a&&(!next||a-t.mins<next[1]))next=[n,a-t.mins,a];\nconst start=((ny.mins-(t.mins-a))%1440+1440)%1440,len=b-a;\nconst dim=hol||wknd||!open;\nconst piece=(l,w,label)=>\'<div class="tseg\'+(dim?\' dim\':\'\')+\'" style="left:\'+(l/1440*100)+\'%;width:\'+(w/1440*100)+\'%;top:\'+top+\'px;background:\'+c+(n===\'London\'?\';color:#fff\':\'\')+\'">\'+label+\'</div>\';\nsegs+=start+len<=1440?piece(start,len,n):piece(start,1440-start,n)+piece(0,start+len-1440,\'\')});\nconst line=hol?hol+\' · market closed\':wknd?\'Weekend · market opens Sunday 5 PM New York time\':\n(openNames.length?\'<b>\'+openNames.join(\' + \')+\' open</b>\':\'No session open\')+(next?\' · \'+next[0]+\' opens \'+clock(((ny.mins+next[1])%1440))+\' New York time (in \'+fmt(next[1])+\')\':\'\');\nsessEl.innerHTML=\'<div class="day"><div class="now\'+(ny.mins>1080?\' flip\':\'\')+\'" style="left:\'+(ny.mins/1440*100)+\'%"><span>now \'+clock(ny.mins)+\' \'+zone+\'</span></div>\'+segs+\'</div>\'\n+\'<div class="hours"><span>12 AM</span><span>6 AM</span><span>12 PM</span><span>6 PM</span><span>12 AM</span></div>\'\n+\'<div class="sline">\'+line+\'</div>\'}\nif(query&&!document.querySelector(\'.row:not(.hide)\'))$(\'empty\').style.display=\'block\';\nif(keepFocus){const q=$(\'q\');q.focus();\nq.setSelectionRange(q.value.length,q.value.length)}}\nasync function login(){const b=$(\'signin\');b.disabled=true;b.textContent=\'Checking…\';\nconst r=await api(\'/api/login\',{password:$(\'pw\').value});\nif(r.ok){load();return}\nb.disabled=false;b.textContent=\'Sign in\';\nconst e=$(\'err\');e.textContent=r.locked?\'Too many wrong tries. Wait a few minutes and try again.\':(r.error||\'Wrong password. Check it and try again.\');\ne.classList.remove(\'show\');void e.offsetWidth;e.classList.add(\'show\');\n$(\'pw\').select()}\nload();\n</script></body></html>\n'
def make_app(bot) -> web.Application:
    async def index(request):
        return web.Response(text=PAGE, content_type="text/html")

    async def status(request):
        if not _authed(request):
            return web.json_response({"login": True})
        secs = int(time.time() - STARTED)
        latency = getattr(bot, "latency", 0)
        latency = round(latency * 1000) if isinstance(
            latency, (int, float)) and math.isfinite(latency) \
            and latency > 0 else 0
        lessons = [x.get("text", "") for x in
                   getattr(bot, "learn_lessons", []) or []
                   if isinstance(x, dict) and isinstance(x.get("text"), str)]
        facts = getattr(bot, "learn_facts", {}) or {}
        topics = {}
        if hasattr(bot, "learn_server_topics"):
            try:
                raw_topics = bot.learn_server_topics() or {}
            except Exception:
                raw_topics = {}
            if isinstance(raw_topics, dict):
                topics = {str(k)[:40]: v for k, v in raw_topics.items()
                          if isinstance(v, (int, float))
                          and not isinstance(v, bool) and math.isfinite(v)}
        return web.json_response({
            "online": getattr(bot, "user", None) is not None
            and not bot.is_closed(),
            "uptime": f"{secs // 3600}h {secs % 3600 // 60}m",
            "latency": latency,
            "chats": len(getattr(bot, "memory", {}) or {}),
            "learned_users": len(getattr(bot, "learn_users", {}) or {}),
            "learn_seen": getattr(bot, "learn_seen", 0),
            "lessons": lessons[-8:],
            "facts_count": sum(len(v) for v in facts.values()
                               if isinstance(v, (list, dict)))
            if isinstance(facts, dict) else 0,
            "guilds": len(getattr(bot, "guilds", []) or []),
            "gemini": bool(getattr(bot, "brain", None)
            and bot.brain.gemini_key),
            "groq": bool(getattr(bot, "brain", None)
            and bot.brain.groq_key),
            "twelvedata": bool(os.getenv("TWELVEDATA_API_KEY", "").strip()),
            "oanda": bool(os.getenv("OANDA_API_TOKEN", "").strip()),
            "openrouter": bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
            "settings": bot.settings,
            "stats": getattr(bot, "stats", {}),
            "usage": getattr(bot, "usage", {}),
            "hot_topics": sorted(topics.items(),
                                 key=lambda x: -x[1])[:6],
            "version": os.getenv("COMMIT_SHA", "")[:7] or "live",
            "host": _here() or os.getenv("HOST_NAME", "").strip()
            or "unknown",
            "mode": bot.settings.get("mode"),
            "paused": bot.settings.get("paused"),
        })

    attempts: dict[str, list[float]] = {}

    async def login(request):
        ip = request.remote or "?"
        now = time.time()
        tries = [t for t in attempts.get(ip, []) if now - t < 600]
        attempts[ip] = tries
        if len(tries) >= 8:
            return web.json_response({"ok": False, "locked": True},
                                     status=429)
        try:
            data = await request.json()
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if _password() and _eq(data.get("password", ""), _password()):
            attempts.pop(ip, None)  # only failures count toward lockout
            resp = web.json_response({"ok": True})
            resp.set_cookie("pepelord_admin", _token(), httponly=True,
                            max_age=30 * 24 * 3600, samesite="Lax")
            return resp
        attempts[ip] = tries + [now]
        return web.json_response({"ok": False}, status=401)

    async def update(request):
        if not _authed(request):
            return web.json_response({"ok": False}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = None
        if not isinstance(data, dict) or not data:
            return web.json_response({"ok": False, "error": "bad request"},
                                     status=400)
        # Validate everything before touching anything: one bad value
        # used to leave the earlier keys half-applied and unsaved.
        cleaned = {}
        for key, value in data.items():
            if key not in DEFAULTS:
                return web.json_response(
                    {"ok": False, "error": f"unknown setting {key}"},
                    status=400)
            try:
                cleaned[key] = _clean_setting(key, value,
                                              _normalize_fib=True)
            except ValueError:
                return web.json_response(
                    {"ok": False, "error": f"bad value for {key}"},
                    status=400)
        snapshot = dict(bot.settings)
        bot.settings.update(cleaned)
        rev = snapshot.get("_rev")
        bot.settings["_rev"] = (rev if isinstance(rev, int)
                                and not isinstance(rev, bool)
                                and rev >= 0 else 0) + 1
        saved = save_settings(bot.settings)
        if not saved:
            bot.settings.clear()
            bot.settings.update(snapshot)
            return web.json_response(
                {"ok": False, "saved": False,
                 "error": "could not save settings",
                 "settings": bot.settings}, status=500)
        if "mode" in cleaned and hasattr(bot, "modes"):
            bot.modes.clear()
        if "presence" in cleaned and hasattr(bot, "apply_presence"):
            try:
                bot.apply_presence()
            except Exception:
                pass
        here = _here()
        if here:
            # Standby is normally off, so this is best-effort only.
            # The switch itself re-pushes and verifies before stopping
            # this host, which is what guarantees persistence.
            asyncio.create_task(_push_sync(
                bot, HOST_URLS[_other(here)], attempts=2, delay=2.0))
        return web.json_response({"ok": True, "saved": True,
                                  "settings": bot.settings})

    async def sync_settings(request):
        token = request.headers.get("X-Sync-Token", "")
        if not _password() or not (_eq(token, _sync_token())
                                   or _valid_token(token)):
            return web.json_response({"ok": False}, status=401)
        if request.method == "GET":
            return web.json_response(_sync_payload(bot))
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "bad payload"},
                                     status=400)
        ok, why = apply_sync(bot, data)
        if not ok:
            return web.json_response(
                {"ok": False, "error": why},
                status={"stale": 409, "bad payload": 400}.get(why, 500))
        return web.json_response({
            "ok": True, "settings_rev": bot.settings.get("_rev", 0),
            "settings_hash": _settings_hash(bot.settings)})

    async def action(request):
        if not _authed(request):
            return web.json_response({"ok": False}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = None
        if not isinstance(data, dict):
            return web.json_response({"ok": False, "error": "bad request"},
                                     status=400)
        resp = web.json_response({"ok": True})
        if data.get("action") in ("clear_memory", "clear_learning"):
            if not (_password() and _eq(data.get("password", ""),
                                        _password())):
                return web.json_response(
                    {"ok": False, "error": "wrong password"}, status=403)
            if data["action"] == "clear_memory":
                bot.memory.clear()
            elif data["action"] == "clear_learning":
                bot.clear_learning()
        elif data.get("action") == "switch_host":
            if not (os.getenv("SILLYDEV_API_TOKEN", "").strip()
                    and os.getenv("ALTARE_TOKEN", "").strip()):
                return web.json_response(
                    {"ok": False,
                     "error": "Host API tokens not set yet. "
                              "Nothing was switched."}, status=400)
            here = _here()
            if not here:
                return web.json_response(
                    {"ok": False,
                     "error": "HOST_NAME is not set to SillyDev or "
                              "Altare on this host. Nothing was "
                              "switched."}, status=400)
            other = _other(here)
            try:
                started = await _power(other, "start")
            except Exception:
                started = False
            if not started:
                return web.json_response(
                    {"ok": False,
                     "error": f"Could not start {other}. "
                              "Nothing was switched."}, status=502)
            # _finish_switch stops this host only after the other host
            # verifies it holds these exact settings; if sync fails it
            # stops the other host and this one keeps running.
            asyncio.create_task(_finish_switch(bot, here, other))
            return web.json_response(
                {"ok": True,
                 "message": f"Switching to {other}. "
                            "Give it a minute, then refresh."})
        elif data.get("action") == "brain_test":
            try:
                results = await bot.brain.health() if bot.brain else {}
            except Exception:
                return web.json_response(
                    {"ok": False, "error": "brain test failed"}, status=502)
            return web.json_response({"ok": True, "brains": results})
        elif data.get("action") == "announce":
            text = str(data.get("text", ""))[:1500].strip()
            if not text:
                return web.json_response(
                    {"ok": False, "error": "nothing to announce"},
                    status=400)
            channel = bot.get_channel(784491310433828895)
            if channel is None:
                return web.json_response(
                    {"ok": False, "error": "channel not found"},
                    status=502)
            try:
                await channel.send(text)
            except Exception:
                return web.json_response(
                    {"ok": False, "error": "could not send"}, status=502)
            return web.json_response({"ok": True})
        elif data.get("action") == "test_reply":
            text = str(data.get("text", ""))[:500].strip()
            if not text:
                return web.json_response({"ok": False}, status=400)
            try:
                reply = await bot.reply_to(0, None, 0, "Admin", text)
            except Exception:
                return web.json_response(
                    {"ok": False, "error": "test reply failed"},
                    status=502)
            return web.json_response({"ok": True, "reply": reply})
        elif data.get("action") == "logout":
            resp.del_cookie("pepelord_admin")
        else:
            return web.json_response(
                {"ok": False, "error": "unknown action"}, status=400)
        return resp

    @web.middleware
    async def private_headers(request, handler):
        resp = await handler(request)
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Frame-Options"] = "DENY"
        return resp

    app = web.Application(middlewares=[private_headers])
    app.router.add_get("/", index)
    here = os.path.dirname(os.path.abspath(__file__))
    app.router.add_get("/avatar.jpg", lambda r: web.FileResponse(
        os.path.join(here, "assets", "avatar.jpg")))
    app.router.add_get("/font.ttf", lambda r: web.FileResponse(
        os.path.join(here, "assets", "fonts", "Inter.ttf")))
    app.router.add_get("/favicon.ico", lambda r: web.FileResponse(
        os.path.join(here, "assets", "avatar.jpg")))
    app.router.add_get("/manifest.json", lambda r: web.json_response({
        "name": "PepeLord Admin", "short_name": "PepeLord",
        "start_url": "/", "display": "standalone",
        "background_color": "#111521", "theme_color": "#111521",
        "icons": [{"src": "/avatar.jpg", "sizes": "1024x1024",
                   "type": "image/jpeg"}]}))
    app.router.add_get("/robots.txt", lambda r: web.Response(
        text="User-agent: *\nDisallow: /\n"))
    app.router.add_get("/api/status", status)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/settings", update)
    app.router.add_post("/api/action", action)
    app.router.add_post("/api/sync-settings", sync_settings)
    app.router.add_get("/api/sync-settings", sync_settings)
    return app


async def start_dashboard(bot) -> None:
    port = int(os.getenv("SERVER_PORT") or os.getenv("PORT") or 8080)
    runner = web.AppRunner(make_app(bot))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    bot.dashboard_runner = runner
    asyncio.create_task(_pull_sync(bot))
