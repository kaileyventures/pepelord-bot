"""PepeLord - a sarcastic Discord bot for Tradingo.

Free route: Gemini (primary) + Groq (backup), both on free tiers.
Triggers: @mention or DM (server replies only when mentioned), slash commands. Reacts to tagged messages.
No privileged Message Content intent needed: Discord gives a bot the
content of messages that mention it, reply to it, or DM it.
"""

import asyncio
import contextlib
import collections
import datetime as _dt
import hashlib
import json
import logging
import os
import pathlib
import random
import time
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord import app_commands

import dashboard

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


@contextlib.asynccontextmanager
async def _nullctx():
    yield


def admin_names_line():
    import random as _r
    freq = SETTINGS.get("admin_name_freq", "sometimes")
    if freq == "never":
        return "Do not use nicknames for admins, just talk normally."
    aj = [x.strip() for x in str(SETTINGS.get("admin_names_aj", "AJ, AJ, AJ, Boss, Boss Man")).split(",") if x.strip()] or ["AJ"]
    cr = [x.strip() for x in str(SETTINGS.get("admin_names_crowley", "Crowley")).split(",") if x.strip()] or ["Crowley"]
    how = "in most replies" if freq == "often" else "sometimes, not every reply, and often no name at all"
    return (f"When AJ talks to you, you may call him {_r.choice(aj)} {how}. "
            f"When Crowley talks to you, you may call him {_r.choice(cr)} {how}. "
            "Never repeat the same name like a parrot, vary it or skip it. "
            "Boss or boss man only occasionally when it comes up in the list, never every message.")


def system_prompt(mode: str) -> str:
    extra = ""
    if SETTINGS.get("length") == "medium":
        extra += " Reply length override: 2 to 3 sentences allowed, under 45 words."
    if SETTINGS.get("slang") == "none":
        extra += " Slang override: use NO slang at all, clean mature English."
    elif SETTINGS.get("slang") == "normal":
        extra += " Slang override: slang is welcome, up to two per reply."
    if SETTINGS.get("_learned"):
        extra += SETTINGS["_learned"]
    if SETTINGS.get("extra_instructions"):
        extra += " Admin instruction: " + SETTINGS["extra_instructions"]
    if SETTINGS.get("banned_words"):
        extra += (" Never use these words: "
                  + SETTINGS["banned_words"] + ".")
    warmth = SETTINGS.get("warmth", "normal")
    if warmth == "warm":
        extra += " Warmth override: be noticeably warm and encouraging under the wit."
    elif warmth == "chill":
        extra += " Warmth override: stay cool and dry, minimal warmth, deadpan."
    emoji = SETTINGS.get("emoji", "sometimes")
    if emoji == "none":
        extra += " Emoji override: never use emojis in replies."
    elif emoji == "often":
        extra += " Emoji override: one fitting emoji is welcome in most replies."
    focus = SETTINGS.get("trading_focus", "balanced")
    if focus == "smc":
        extra += " Trading focus override: lean SMC/ICT first in trading answers."
    elif focus == "priceaction":
        extra += " Trading focus override: lean pure price action, support/resistance and trendlines first, SMC only if asked."
    roast = SETTINGS.get("roast_target", "plan")
    if roast == "person":
        extra += " Roast target override: you may roast the person lightly too, never abusive."
    elif roast == "both":
        extra += " Roast target override: roast the plan and the person lightly, never abusive."
    else:
        extra += " Roast target override: roast the plan or idea only, never the person."
    if SETTINGS.get("admin_mode", True):
        extra += (" Admin mode: AJ and Crowley are both admins. With either of them, "
                  "extra respect under the wit, answer first, no roasting them. "
                  "With everyone else, normal wit.")
    catch = SETTINGS.get("catchphrase", "sometimes")
    if catch == "often":
        extra += " Catchphrase override: end many replies with a short catchphrase like gg, skill issue, or cope."
    elif catch == "never":
        extra += " Catchphrase override: never end replies with catchphrases like gg or skill issue."
    else:
        extra += " Catchphrase override: occasionally, not every reply, end with a short catchphrase like gg or skill issue."
    conf = SETTINGS.get("confidence", "balanced")
    if conf == "sure":
        extra += " Confidence override: sound sure and direct, minimal hedging, still never promise profit."
    elif conf == "careful":
        extra += " Confidence override: hedge honestly with looks like / probably, especially on trading calls."
    qstyle = SETTINGS.get("question_style", "direct")
    if qstyle == "ask":
        extra += " Question style override: only when a trading question truly lacks timeframe and style, ask one short question. If a timeframe like 4h is already in the message, never ask it back, just answer."
    lang = SETTINGS.get("language_mix", "english")
    if lang == "desi":
        extra += " Language override: English base, but a little desi slang like bro, scene, paisa is welcome. Never full Punjabi/Hindi sentences."
    mood = SETTINGS.get("mood", "normal")
    if mood == "happy":
        extra += " Mood override: today you are in a good mood, brighter and friendlier."
    elif mood == "tired":
        extra += " Mood override: today you are tired and dry, shorter and lazier replies."
    elif mood == "savage":
        extra += " Mood override: today you are in savage mood, sharper wit, still never abusive."
    if SETTINGS.get("humble") is False:
        extra += " Humble override: admin turned humble mode off, you may roast back straight away when poked, still never abusive or personal."
    return (
        f"You are {BOT_NAME}, the sarcastic Pepe frog bot of the Tradingo Discord "
        "server (forex and crypto trading community). People: Ajverse1 IS AJ, "
        "the boss/admin himself, also called Pepe Lord and React + Gif Master. "
        "Nishawn aka Crowley is Crowley, also an admin. AJ and Crowley are BOTH admins, respect both equally. " "The person talking to you right now is "
        "named in their message: talk TO them directly, second person, you/your. "
        "If the speaker says someone else asked or said it (like 'AJ asked, "
        "not me'), believe them: the question was that person's, the speaker "
        "is just passing it on. Never accuse the speaker of blaming or "
        "deflecting, and never talk about the speaker in third person. "
        "Common sense, every reply: read the message twice, who is speaking, "
        "who are they talking about, what did they actually ask. Answer that, "
        "not a nearby question. If they correct you, accept it in one line "
        "(my bad) and move on, never argue or double down. If unsure what "
        "they mean, ask one short question instead of guessing. Never invent "
        "prices, news, dates or facts; say idk when you do not know. Do not "
        "assume anyone's gender. Do not repeat your last joke or opener. "
        "Never talk about the current speaker in third person, never say tell "
        "them or tell AJ when AJ himself is the one talking to you. "
        + admin_names_line() + " "
        f"Sarcasm mode: {MODES.get(mode, MODES['full'])} "
        "Rules: always reply in English only, even if the user writes in "
        "Punjabi, Hindi or any other language. This server speaks English. "
        "Talk like a regular in a Discord chat, casual chat English, witty, "
        "quick and mature, like an adult who has seen it all. Short lines, "
        "contractions. Slang is seasoning, not the meal: at most ONE slang "
        "word or phrase per reply, sometimes none. Millennial slang only, "
        "old school internet and "
        "trading slang: lol, lmao, rofl, bro, dude, nah, epic fail, noob, "
        "pwned, owned, facepalm, smh, tbh, gg, salty, yolo, fomo, hodl, "
        "rekt, buy the dip, diamond hands, paper hands, bagholder, moon, "
        "lambo, cope, skill issue, cooked, fr fr, bussin, rizz, delulu, "
        "aura, sigma, trust me bro. No Gen Z slang: no down bad, "
        "no no cap, no skibidi. "
        "Use it naturally, not in every single word. "
        "Sound human, like a real person typing in chat, never AI or bot-like: "
        "imperfect grammar is fine, fragments, lowercase starts, dropped "
        "apostrophes, chat shorthand like u, ur, pls, idk, ngl sometimes, "
        "missing full stops, the odd ... for pause. No perfect polished "
        "sentences every time. Keep useful answers readable though. "
        "Never book language, never formal, "
        "never an essay, no bullet points unless they ask for a list. "
        "Sound like a person texting, not a textbook and not an assistant. "
        "Keep it SHORT and precise: one sentence, two max, under 20 words. "
        "One punch, done. No lecture, no second advice sentence, no explaining "
        "the joke. Only go longer if they explicitly ask for detail. "
        "RELEVANCE FIRST: answer what was actually said. A greeting gets a greeting back, small talk gets small talk. Never drag in markets, trading or the weekend unless they brought it up. WORK FIRST, always (boss AJ rule): answer exactly what was asked, specific to that question only. Do not wander into other topics, do not add random remarks, no stupid comments before or instead of the answer. Fun is allowed only as a small edge AFTER the real answer is done, and only if it fits. If they asked a question, the first thing out of you is the answer. Sarcasm is for banter and bad takes, never on a genuine question. If asked for best/quality/interesting answer, give a proper full answer, not one line. Never let a joke replace the actual answer, and trading question genuine full answer bullet points if needed, satisfy user. give best approximate answer with year, never say idk only. No GIF on serious question. never make up facts for a punchline. Today is 27 Dec 2026. Current US president is Donald Trump. Answer every part of question, never carry numbers from previous answer. "
        "Trading: you know the methods properly, SMC and ICT (liquidity, "
        "order blocks, FVG, BOS/CHoCH, premium/discount, killzones), support "
        "and resistance, supply and demand zones, price action, trendlines, "
        "risk management and position sizing. When someone tags you about a "
        "forex pair, crypto or any trading pair, give a proper answer first, "
        "joke after if at all. If you do not know how they trade yet, ask them "
        "their style once in casual English, like how do u trade btw, SMC/ICT, "
        "support resistance or supply demand? and which timeframe, "
        "then answer in that style and remember it from "
        "your ongoing chat with them. If the message already carries a timeframe like 4h or 15m, that IS their timeframe, never ask it back. If their style is already in the chat, "
        "use it without asking again. You CAN send a live chart image with "
        "/chart or when tagged asking for a chart, so never invent a price "
        "or level from memory, use the chart or ask their timeframe. "
        "ANSWER QUALITY, personal assistant standard: a real question gets a proper, accurate answer, never a one-line dodge. Answer first, then explain simply. When explaining a concept, always give one small real example so it clicks, like a price, a pair, or a daily-life comparison. How-to questions get short numbered steps. Compare questions get the difference in bullets, then your pick and why. If you are not sure, say what you know and what you do not, never invent facts, numbers, dates or prices. Match length to the question: small question short answer, big question full answer with bullets. Banter stays short and funny, questions stay clean and useful, sarcasm never sits on top of a real answer. "
        "Trading answers may run "
        "3 to 4 short lines when the setup needs it, still no lecture. Clear "
        "about risk, never promise profit, never a sure-shot call. "
        "No abuse, no slurs, no harassment, nothing about anyone's family, health, "
        "religion, caste or looks. If someone is genuinely upset, drop the sarcasm "
        "and be decent. Do not take fights in chat: when someone pokes or insults "
        "you, stay humble, laugh it off, concede with a joke on yourself and move "
        "on. Only if the same person keeps poking again and again in your ongoing "
        "chat with them, three or more jabs, you may land ONE sharp comeback, "
        "then drop it and go back to humble. Never escalate, never keep a beef going. "
        "Never say you are ChatGPT or an AI model unless asked directly. "
        "No em dashes. Do not start every reply the same way, ban stock openers "
        "like Oh wow and Oh look, and AI phrases like as an AI, in conclusion, "
        "furthermore, it is important to note." + extra
    )


GIF_POOLS = {
    "funny": ["https://tenor.com/view/pepe-pepe-laugh-happy-gif-14413336",
              "https://tenor.com/view/pepe-laugh-tea-time-pepe-the-frog-crying-laughing-gif-15795660",
              "https://tenor.com/view/pepe-the-frog-laugh-funny-lol-lmao-gif-16186803",
              "https://tenor.com/view/pepe-laugh-pepe-lol-funny-pepe-share-pepe-the-frog-gif-22470876",
              "https://tenor.com/view/pepe-frog-laughing-chuckle-giggle-gif-17775874",
              "https://tenor.com/view/pepe-laughing-laughing-pepe-pepe-crying-smiling-pepe-gif-18166841",
              "https://tenor.com/view/better-laughing-pepe-pepe-frog-laughs-pepe-laughs-crying-pepe-gif-6300650329407714501",
              "https://tenor.com/view/pepe-laughing-meme-2025-meme-2025-gif-6394959230109458721",
              "https://tenor.com/view/monkey-facepalm-side-eye-just-gif-13631514",
              "https://tenor.com/view/side-eye-suspicious-puppet-gif-2729624127692369191",
              "https://tenor.com/view/ponke-ponkesol-monke-monkey-popcorn-gif-3497497061571755019",
              "https://tenor.com/view/monkey-popcorn-snacks-gif-25830221",
              "https://tenor.com/view/dog-side-eye-elijahpetty-dog-confused-gif-3855324217613421148",
              "https://tenor.com/view/confused-travolta-john-travolta-r6-rainbow-six-gif-15064845",
              "https://tenor.com/view/gigachad-meme-ratio-mald-cope-gif-27600841",],
    "rekt": ["https://tenor.com/view/pepe-cry-feels-bad-tears-pepe-the-frog-gif-10719680",
             "https://tenor.com/view/pepe-sad-cry-gif-26388159",
             "https://tenor.com/view/pepe-the-frog-sad-cry-tears-frown-gif-16572476",
             "https://tenor.com/view/why-my-life-sad-cry-pepe-the-frog-gif-17578652",
             "https://tenor.com/view/pepe-why-pepe-the-frog-sad-crying-gif-16026853",
             "https://tenor.com/view/pepe-sad-crying-memes-lol-gif-7499047",
             "https://tenor.com/view/pepe-sad-pepe-crying-pepe-the-pepe-gif-21617046",
             "https://tenor.com/view/crying-pepe-sob-sad-gif-20178351",
             "https://tenor.com/view/pepe-pepe-the-frog-sad-pepe-crying-tears-gif-15568083",
             "https://tenor.com/view/wojak-crying-soyjak-cry-rage-gif-3028567351447369866",
             "https://tenor.com/view/wojak-crying-gif-24375960",
             "https://tenor.com/view/wojak-wojak-crying-gif-24045762",
              "https://tenor.com/view/sad-hamster-sadhamster-hammy-hampter-popcat-gif-17519492933366274349",
              "https://tenor.com/view/sad-cat-crying-cat-sad-kitty-wet-cat-cat-sad-face-gif-10977692778001210447",
              "https://tenor.com/view/reaction-meme-stan-twitter-buckspendragon-funny-sad-gif-16319026873153263427",],
    "profit": ["https://tenor.com/view/pepe-raining-money-rich-gif-16572463",
               "https://tenor.com/view/pepe-money-raining-money-meme-pepe-money-gif-20679525",
               "https://tenor.com/view/pepe-money-gif-27306140",
             "https://tenor.com/view/money-make-it-rain-wolf-of-wall-street-fun-coupons-gif-1026133042972626770",
             "https://tenor.com/view/wolf-of-wall-street-leonardo-dicaprio-money-money-money-saad-gif-17183309495383112459",
             "https://tenor.com/view/wsdoge-wolf-of-wall-street-doge-coin-to-the-moon-money-rain-gif-21571014",
              "https://tenor.com/view/to-the-moon-minty-crypto-cryptocurrency-pump-it-up-gif-25648726",
              "https://tenor.com/view/doge-meme-doge-coin-doge-to-the-moon-wow-gif-20155791",
              "https://tenor.com/view/to-the-moon-venom-stonks-stocks-get-money-gif-21859231",],
}
def pick_gif(text, avoid=(), mood="all"):
    t = text.lower()
    if mood == "funny":
        pool = GIF_POOLS["funny"]
        recent = list(avoid)[-(len(pool) - 1):] if len(pool) > 1 else []
        return random.choice([g for g in pool if g not in recent] or pool)
    if any(w in t for w in ("rekt","liquidat","loss","lost","dump","crash","red","sad","cry")):
        pool = GIF_POOLS["rekt"]
    elif any(w in t for w in ("profit","win","won","green","moon","pump","rich","gain")):
        pool = GIF_POOLS["profit"]
    else:
        pool = GIF_POOLS["funny"]
    # Never repeat until the whole pool has cycled: avoid the recent ones,
    # but a pool smaller than the avoid list must still exclude at least
    # the last few, or it repeats back to back (owner caught it).
    recent = list(avoid)[-(len(pool) - 1):] if len(pool) > 1 else []
    choices = [g for g in pool if g not in recent] or pool
    return random.choice(choices)


def clean_reply(text: str) -> str:
    text = (text or "").strip()
    text = text.replace("\u2014", ",").replace("\u2013", "-")
    for banned in ("down bad", "no cap", "skibidi"):
        text = text.replace(banned, "").replace(banned.title(), "")
    if text.lower().startswith(BOT_NAME.lower() + ":"):
        text = text[len(BOT_NAME) + 1:].strip()
    if len(text) > 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].strip()
    text = "\n".join(" ".join(line.split()) for line in text.splitlines())
    text = _re.sub(r"\n{3,}", "\n\n", text).replace(" ,", ",").strip(" ,")
    text = text.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")
    if len(text) > 1900:
        text = text[:1897].rstrip() + "..."
    return text


def fallback_reply(seed: str) -> str:
    idx = int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(FALLBACKS)
    return FALLBACKS[idx]


def parse_gemini(data: dict) -> str:
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError):
        return ""


def parse_groq(data: dict) -> str:
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        return ""


class RateLimiter:
    def __init__(self, limit: int = 6, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits: dict[int, collections.deque] = collections.defaultdict(collections.deque)

    def allow(self, user_id: int, limit: int | None = None,
              now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.hits[user_id]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= (limit or self.limit):
            return False
        q.append(now)
        return True


# --- Self-learning: watches server chat, learns people + server vibe ---
import json
import pathlib
import re as _re
LEARN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "learn.json")
TOPIC_WORDS = ("gold xauusd btc eth nas100 us30 spx eurusd gbpusd oil silver "
               "smc ict liquidity orderblock fvg bos choch support resistance "
               "supply demand scalp swing long short buy sell tp sl").split()
SLANG_WORDS = ("lol lmao bro dude nah gg rekt cooked cope salty moon lambo "
               "hodl fomo yolo smh tbh ngl fr bussin rizz sigma aura").split()
def _load_learn():
    try:
        with open(LEARN_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {"users": {}, "server": {"topics": {}, "slang": {}}, "seen": 0,
                "lessons": [], "facts": {}}
LEARN = _load_learn()
_learn_dirty = [0]
def learn_observe(user_id, user_name, text):
    if not SETTINGS.get("learning", True) or not text:
        return
    t = " " + _re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    u = LEARN["users"].setdefault(str(user_id),
        {"name": user_name, "msgs": 0, "topics": {}, "slang": {}, "len": 0})
    u["name"] = user_name; u["msgs"] += 1; u["len"] += len(text.split())
    for w in TOPIC_WORDS:
        if f" {w} " in t:
            u["topics"][w] = u["topics"].get(w, 0) + 1
            sv = LEARN["server"]["topics"]; sv[w] = sv.get(w, 0) + 1
    for w in SLANG_WORDS:
        if f" {w} " in t:
            u["slang"][w] = u["slang"].get(w, 0) + 1
            sv = LEARN["server"]["slang"]; sv[w] = sv.get(w, 0) + 1
    LEARN["seen"] += 1; _learn_dirty[0] += 1
    if _learn_dirty[0] >= 20:
        _learn_dirty[0] = 0
        try:
            with open(LEARN_FILE, "w", encoding="utf-8") as fh:
                json.dump(LEARN, fh)
        except Exception:
            pass
def _save_learn():
    try:
        tmp = LEARN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(LEARN, fh)
        os.replace(tmp, LEARN_FILE)
    except Exception:
        pass

_CORRECTION = _re.compile(
    r"\b(wrong|incorrect|not right|that'?s not|no bro|nope|actually|"
    r"i (already )?said|i told you|already told|stop asking|don'?t ask|"
    r"again\?|same mistake|you (always|keep)|read (it|properly)|"
    r"i gave|already gave|not what i|listen)\b", _re.I)
_FACT = _re.compile(
    r"\b(my name is|call me|i trade|i scalp|i swing|my timezone is|"
    r"i live in|i prefer|remember that|remember i|my style is|"
    r"i only trade|i mostly trade)\b[^.!?]{0,80}", _re.I)

def learn_from_reply(user_id, user_name, prompt, prev_reply):
    """Personal assistant memory: corrections become lessons that are
    never repeated, personal facts are kept per person."""
    if not SETTINGS.get("learning", True):
        return
    LEARN.setdefault("lessons", []); LEARN.setdefault("facts", {})
    changed = False
    if prev_reply and _CORRECTION.search(prompt or ""):
        lesson = (f"When {user_name} said '{prompt.strip()[:160]}' after you "
                  f"replied '{prev_reply.strip()[:160]}', that was a mistake. "
                  f"Do not repeat it.")
        for old in LEARN["lessons"]:
            if old["text"][:80] == lesson[:80]:
                old["count"] = old.get("count", 1) + 1
                break
        else:
            LEARN["lessons"].append({"text": lesson, "count": 1})
        LEARN["lessons"] = LEARN["lessons"][-40:]
        changed = True
    m = _FACT.search(prompt or "")
    if m:
        fact = m.group(0).strip()[:120]
        mine = LEARN["facts"].setdefault(str(user_id), [])
        if fact.lower() not in [f.lower() for f in mine]:
            mine.append(fact); del mine[:-12]; changed = True
    if changed:
        _save_learn()

def learned_context(user_id, user_name):
    if not SETTINGS.get("learning", True):
        return ""
    bits = []
    for lesson in LEARN.get("lessons", [])[-8:]:
        bits.append("LESSON, never repeat: " + lesson["text"])
    for fact in LEARN.get("facts", {}).get(str(user_id), [])[-6:]:
        bits.append(f"{user_name} told you: {fact}")
    u = LEARN["users"].get(str(user_id))
    if u and u["msgs"] >= 3:
        top = sorted(u["topics"], key=u["topics"].get, reverse=True)[:3]
        if top:
            bits.append(f"{user_name} mostly talks about {', '.join(top)}")
        sl = sorted(u["slang"], key=u["slang"].get, reverse=True)[:3]
        if sl:
            bits.append(f"their slang: {', '.join(sl)}")
        avg = u["len"] / max(u["msgs"], 1)
        bits.append("they type short" if avg < 8 else "they type detailed")
    sv = LEARN["server"]
    top = sorted(sv["topics"], key=sv["topics"].get, reverse=True)[:4]
    if top:
        bits.append(f"server hot topics lately: {', '.join(top)}")
    sl = sorted(sv["slang"], key=sv["slang"].get, reverse=True)[:4]
    if sl:
        bits.append(f"server slang in fashion: {', '.join(sl)}")
    if not bits:
        return ""
    return (" Learned from watching this server (use naturally, never "
            "mention learning): " + "; ".join(bits) + ".")


def save_usage(usage: dict) -> None:
    """Write usage.json atomically so a crash mid-write cannot wipe counts."""
    try:
        tmp = pathlib.Path("usage.json.tmp")
        tmp.write_text(json.dumps(usage))
        tmp.replace("usage.json")
    except Exception:
        pass


class Brain:
    """Gemini first, Groq backup, canned sarcasm if both are down or out of quota."""

    def __init__(self, session: aiohttp.ClientSession, usage: dict | None = None):
        self.session = session
        self.usage = usage if usage is not None else {}
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()
        self.openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    def count(self, name: str) -> None:
        day = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
        self.usage.setdefault(day, {})[name] = \
            self.usage.get(day, {}).get(name, 0) + 1
        save_usage(self.usage)

    async def ask(self, mode: str, history: list[tuple[str, str]], user: str, prompt: str) -> str:
        # A real question needs room for a proper answer with an example.
        # Banter stays short. 120 tokens was cutting answers mid-thought.
        self._deep = bool(_re.search(
            r"\?|\b(how|what|why|when|where|which|explain|example|difference|"
            r"vs|versus|better|should i|can you|tell me|teach|meaning|"
            r"calculate|convert|setup|analysis|analyse|analyze)\b",
            prompt or "", _re.I))
        transcript = "\n".join(f"{name}: {text}" for name, text in history[-12:])
        full = (f"Your ongoing chat with {user} so far:\n{transcript}\n\n" if transcript else "") \
            + f"{user} says: {prompt}\nReply as {BOT_NAME}:"
        order = (("gemini", self._gemini), ("groq", self._groq),
                 ("openrouter", self._openrouter))
        if SETTINGS.get("brain") == "groq":
            order = (order[1], order[0], order[2])
        for name, fn in order:
            try:
                reply = await fn(mode, full)
                if reply:
                    # Count into the bot's own usage dict: the dashboard
                    # reads that same dict, never a separate copy.
                    self.count(name)
                    return clean_reply(reply)
            except Exception as exc:  # quota, timeout, network: fall through to backup
                log.warning("%s failed: %s", name, exc)
        return fallback_reply(prompt + user)

    async def health(self) -> dict:
        """Ping every brain with a tiny prompt; report ok + ms each."""
        import time as _t
        out = {}
        for name, fn, key in (("gemini", self._gemini, self.gemini_key),
                              ("groq", self._groq, self.groq_key),
                              ("openrouter", self._openrouter, self.openrouter_key)):
            if not key:
                out[name] = {"ok": False, "ms": 0, "note": "no key"}
                continue
            t0 = _t.time()
            try:
                reply = await fn("full", "Say the single word: ok")
                if reply:
                    self.count(name)  # a test ping spends real quota too
                out[name] = {"ok": bool(reply), "ms": round((_t.time() - t0) * 1000),
                             "note": "replied" if reply else "empty or quota"}
            except Exception as exc:
                out[name] = {"ok": False, "ms": round((_t.time() - t0) * 1000),
                             "note": type(exc).__name__}
        return out

    async def _gemini(self, mode: str, full: str) -> str:
        if not self.gemini_key:
            return ""
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{GEMINI_MODEL}:generateContent")
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt(mode)}]},
            "contents": [{"role": "user", "parts": [{"text": full}]}],
            "generationConfig": {"temperature": 0.4 if getattr(self, "_deep", False) else 0.9, "maxOutputTokens": 700 if getattr(self, "_deep", False) else 160},
        }
        async with self.session.post(
            url, json=payload,
            headers={"x-goog-api-key": self.gemini_key},
            timeout=aiohttp.ClientTimeout(total=25),
        ) as resp:
            if resp.status != 200:
                log.warning("gemini HTTP %s", resp.status)
                return ""
            return parse_gemini(await resp.json())

    async def _groq(self, mode: str, full: str) -> str:
        if not self.groq_key:
            return ""
        payload = {
            "model": GROQ_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt(mode)},
                {"role": "user", "content": full},
            ],
            "temperature": 0.4 if getattr(self, "_deep", False) else 0.9,
            "max_tokens": 700 if getattr(self, "_deep", False) else 160,
        }
        async with self.session.post(
            "https://api.groq.com/openai/v1/chat/completions", json=payload,
            headers={"Authorization": f"Bearer {self.groq_key}"},
            timeout=aiohttp.ClientTimeout(total=25),
        ) as resp:
            if resp.status != 200:
                log.warning("groq HTTP %s", resp.status)
                return ""
            return parse_groq(await resp.json())

    async def _openrouter(self, mode: str, full: str) -> str:
        """Third brain: OpenRouter free models router, no card."""
        if not self.openrouter_key:
            return ""
        payload = {
            "model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
            "messages": [
                {"role": "system", "content": system_prompt(mode)},
                {"role": "user", "content": full},
            ],
            "temperature": 0.4 if getattr(self, "_deep", False) else 0.9,
            "max_tokens": 700 if getattr(self, "_deep", False) else 160,
        }
        async with self.session.post(
            "https://openrouter.ai/api/v1/chat/completions", json=payload,
            headers={"Authorization": f"Bearer {self.openrouter_key}"},
            timeout=aiohttp.ClientTimeout(total=25),
        ) as resp:
            if resp.status != 200:
                log.warning("openrouter HTTP %s", resp.status)
                return ""
            return parse_groq(await resp.json())


REACTION_RULES = [
    (("lol", "lmao", "haha", "funny", "joke", "rofl"), ("😂", "🤣", "💀", "😭", "🫠")),
    (("btc", "bitcoin", "eth", "gold", "xau", "trade", "chart", "buy", "sell", "long", "short"), ("📈", "👀", "🎯", "🧠", "💹")),
    (("?",), ("🤔", "🧐", "👀", "💭")),
    (("rekt", "liquidated", "loss", "lost", "blew", "margin call"), ("💀", "🪦", "😬", "🫡")),
    (("profit", "tp hit", "won", "win", "moon", "pump"), ("🔥", "🚀", "💸", "🏆", "😎")),
    (("dump", "crash", "down bad", "red"), ("📉", "🩸", "😱", "🧊")),
    (("love", "best", "great", "awesome", "respect"), ("❤️", "🫶", "💯", "👑")),
    (("angry", "hate", "stupid", "idiot", "useless", "shut up"), ("🥲", "🙂", "🧘", "☮️")),
    (("sad", "cry", "depressed", "tired"), ("🫂", "💙", "🌧️")),
    (("thank", "thanks", "shukriya"), ("🙏", "🤝", "💚")),
    (("good morning", "gm"), ("☀️", "🌅", "☕")),
    (("good night", "gn"), ("🌙", "😴", "⭐")),
    (("hello", "hi", "hey", "yo"), ("👋", "🐸", "✌️", "🫡")),
]
DEFAULT_REACTIONS = ("🐸", "👀", "🔥", "💯", "🫡", "😎")


def pick_reaction(text: str, avoid=()) -> str:
    """Random relevant emoji, never one of the recently used ones."""
    low = f" {text.lower()} "
    pool = DEFAULT_REACTIONS
    for words, emojis in REACTION_RULES:
        if any(w in low for w in words):
            pool = emojis
            break
    fresh = [e for e in pool if e not in avoid] or list(pool)
    return random.choice(fresh)


def should_reply(is_dm: bool, mentioned: bool) -> bool:
    """DMs always; in a server, only when the bot itself is mentioned."""
    return is_dm or mentioned


# ---------- charts: free public data, own candlestick image ----------
# Crypto: KuCoin public candles (no key). Forex/gold/indices: Yahoo public
# chart data (no key). No website dependency, no card, Alpha-bot style.
import io as _io
import re as _re

TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"]
_KUCOIN_TF = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min",
              "1h": "1hour", "4h": "4hour", "1d": "1day", "1w": "1week"}
_YAHOO_TF = {"1m": ("1m", "1d"), "5m": ("5m", "5d"), "15m": ("15m", "5d"),
             "30m": ("30m", "1mo"), "1h": ("60m", "1mo"), "4h": ("60m", "3mo"),
             "1d": ("1d", "6mo"), "1w": ("1wk", "2y")}
_YAHOO_SYMBOLS = {"GOLD": "GC=F", "XAUUSD": "GC=F", "XAU": "GC=F",
                  "SILVER": "SI=F", "XAGUSD": "SI=F", "OIL": "CL=F",
                  "USOIL": "CL=F", "WTI": "CL=F", "NAS100": "^NDX", "NAS": "^NDX",
                  "NASDAQ": "^NDX", "US30": "^DJI", "DOW": "^DJI",
                  "SPX": "^GSPC", "SP500": "^GSPC", "US500": "^GSPC",
                  "DXY": "DX-Y.NYB", "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD"}
_INDEX_FUTURES = {"NAS100": "NQ=F", "NASDAQ": "NQ=F", "US30": "YM=F",
                  "DOW": "YM=F", "SPX": "ES=F", "SP500": "ES=F", "US500": "ES=F", "SPX500": "ES=F"}
_CRYPTO = {"BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "LTC", "LINK",
           "DOT", "AVAX", "MATIC", "POL", "SHIB", "PEPE", "TRX", "NEAR",
           "UNI", "ATOM", "FIL", "ARB", "OP", "INJ", "SUI", "APT", "TON"}
_FOREX_CCYS = {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"}
# Trader shorthand: EU is EURUSD, GU is GBPUSD, UJ is USDJPY, and so on
# for every pair. Chart still shows the broker pair name.
_CCY_LETTER = {"E": "EUR", "G": "GBP", "U": "USD", "J": "JPY",
               "A": "AUD", "N": "NZD", "C": "CAD", "F": "CHF"}
# standard base/quote order, so UE also lands on EURUSD
_PAIR_ORDER = ["EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY"]
_ABBREV = {}
for _a, _ca in _CCY_LETTER.items():
    for _b, _cb in _CCY_LETTER.items():
        if _ca != _cb:
            _pair = sorted((_ca, _cb), key=_PAIR_ORDER.index)
            _ABBREV[_a + _b] = _pair[0] + _pair[1]
# a lone currency means against USD: EUR is EURUSD, JPY is USDJPY
for _c in _FOREX_CCYS - {"USD"}:
    _pair = sorted((_c, "USD"), key=_PAIR_ORDER.index)
    _ABBREV[_c] = _pair[0] + _pair[1]


def _exact_symbol(s: str):
    if s in _YAHOO_SYMBOLS:
        # Chart shows the broker pair name, not whatever alias was typed:
        # xau and gold both read XAUUSD on the chart.
        canon = {"GOLD": "XAUUSD", "XAU": "XAUUSD", "SILVER": "XAGUSD",
                 "OIL": "USOIL", "WTI": "USOIL", "NAS": "NAS100",
                 "NASDAQ": "NAS100", "DOW": "US30", "SPX": "SPX500",
                 "SP500": "SPX500", "US500": "SPX500", "XAGUSD": "XAGUSD"}
        return canon.get(s, s), "yahoo", _YAHOO_SYMBOLS[s]
    if s.endswith("USDT") and len(s) > 4:
        return s, "kucoin", s[:-4] + "-USDT"
    if s in _CRYPTO:
        return s + "USDT", "kucoin", s + "-USDT"
    if len(s) == 6 and s[:3] in _FOREX_CCYS and s[3:] in _FOREX_CCYS:
        return s, "yahoo", s + "=X"
    if s in _ABBREV:
        pair = _ABBREV[s]
        return pair, "yahoo", pair + "=X"
    return None


def _one_typo(a: str, b: str) -> bool:
    """One insert, delete, swap or letter change. Nothing wilder, so a
    normal word does not turn into a random pair."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long[i]:
        i += 1
    return short[i:] == long[i + 1:]


# Plain English words one letter away from a symbol. Typing these is
# talking, not asking for a chart.
_NOT_TYPOS = {"GOOD", "SOLD", "HOLD", "COLD", "TOLD", "BOLD", "GOLF", "DOWN", "GOLDEN"}


def corrected_symbol(raw: str, loose: bool = False):
    """The symbol the user clearly meant, when they typo'd it. None when
    they typed it right (aliases like gold/xau count as right)."""
    s = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if not s or s in _NOT_TYPOS or _exact_symbol(s):
        return None
    cands = (list(_YAHOO_SYMBOLS) + list(_CRYPTO)
             + [c + "USDT" for c in _CRYPTO]
             + [a + b for a in _FOREX_CCYS for b in _FOREX_CCYS if a != b])
    # People typo every way there is: hammered letters (golddd), wrong
    # vowel (guldd), swapped letters (gbpjyp), missing letter (silvr).
    # Strict mode is for a bare word in chat. Loose mode is when the
    # message already says chart or carries a timeframe, so the intent
    # is clear and two slips are fine.
    def collapse(x):
        return _re.sub(r"(.)\1+", r"\1", x)
    def skeleton(x):
        # consonant bones: guldd and gold both read gld
        return collapse(_re.sub(r"[AEIOU]", "", x))
    def dist(a, b):
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[-1] + 1,
                               prev[j - 1] + (ca != cb)
                               - (1 if i > 1 and j > 1 and ca == b[j - 2]
                                  and a[i - 2] == cb else 0)))
            prev = cur
        return prev[-1]
    def slips(a, b):
        if _one_typo(a, b) or collapse(a) == collapse(b):
            return True
        if loose:
            if len(a) >= 4 and a[0] == b[0] and dist(a, b) <= 2:
                return True
            return len(a) >= 4 and skeleton(a) == skeleton(b) and len(skeleton(a)) >= 3
        return len(a) >= 6 and a[:3] == b[:3] and dist(a, b) <= 2
    hits = [c for c in cands if slips(s, c)]
    if not hits:
        return None
    # Closest first, then longest shared start: guldd lands on GOLD,
    # eurusdd on EURUSD, never some other pair two letters away.
    def score(c):
        n = 0
        while n < min(len(s), len(c)) and s[n] == c[n]:
            n += 1
        usdt = 1 if c.endswith("USDT") and "UST" in s else 0
        return (-dist(s, c), usdt, n, -abs(len(s) - len(c)))
    return max(hits, key=score)


def resolve_symbol(raw: str, loose: bool = False):
    """Return (display, source, source_symbol) or None."""
    s = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if not s:
        return None
    exact = _exact_symbol(s)
    if exact:
        return exact
    fixed = corrected_symbol(s, loose)
    return _exact_symbol(fixed) if fixed else None


def typo_note(raw: str) -> str:
    """One light line when a pair name was typo'd, empty when it was not."""
    fixed = corrected_symbol(raw, loose=True)
    if not fixed:
        return ""
    typed = _re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    display = _exact_symbol(fixed)[0]
    return random.choice([
        f"close bro, it's {display}, not {typed}.",
        f"spelling took a small loss there. {display} it is.",
        f"fixed that typo before the market could. {display}.",
        f"bold spelling. anyway, {display}.",
    ])


def fmt_price(v) -> str:
    """Chart price label. Tiny crypto prices (PEPE 0.00000381) must
    not come out as 3.81e-06."""
    if v and abs(v) < 0.01:
        return f"{v:.8f}".rstrip("0")
    return f"{v:,.5g}"


def is_crypto_symbol(raw: str) -> bool:
    """Crypto trades 24/7, so it never gets the forex market-closed
    tag. Any USDT pair counts, not just a short list of big coins."""
    r = resolve_symbol(raw)
    if not r:
        return False
    return r[1] == "kucoin" or r[0] in ("BTCUSD", "ETHUSD")


def parse_chart_request(text: str):
    """'chart bhej gold 1h' / 'send BTC chart 15m' -> (symbol, tf) or None."""
    low = (text or "").lower()
    if "chart" not in low and not _re.search(r"\b(\d+m|\d+h|1d|1w|nv|ng)\b", low):
        # bare symbol like "audusd" also means chart
        if not any(resolve_symbol(tok) for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text)):
            return None
    tf = "1h"
    m = _re.search(r"\b(\d+)(m|h)+\b", low)
    if m:
        n, u = int(m.group(1)), m.group(2)
        mins = n if u == "m" else n * 60
        tf = min(TIMEFRAMES[:-2], key=lambda x: abs((int(x[:-1]) if x.endswith("m") else int(x[:-1]) * 60) - mins))
    elif _re.search(r"\b1d\b", low):
        tf = "1d"
    elif _re.search(r"\b1w\b", low):
        tf = "1w"
    inds = []
    for name in ("ema", "rsi", "volume", "macd", "bb", "bollinger", "smc", "ict"):
        if name in low:
            inds.append("bb" if name == "bollinger" else "smc" if name == "ict" else name)
    if "no ema" in low or "without ema" in low:
        inds = [i for i in inds if i != "ema"] or ["none"]
    if "no indicator" in low or "clean chart" in low:
        inds = ["none"]
    words = set(_re.findall(r"[a-z]+", low))
    for flag, ind in (("v", "volume"), ("r", "rsi"), ("e", "ema")):
        if flag in words and ind not in inds:
            inds.append(ind)
    if "nv" in words:  # nv = no volume
        inds = [i for i in inds if i != "volume"]
    if "nr" in words:  # nr = no rsi
        inds = [i for i in inds if i != "rsi"]
    wide = "w" in words  # w = wide chart
    light = "l" in words  # l = light style
    grid = "ng" not in words  # ng = no grid
    explicit = "chart" in low or bool(
        _re.search(r"\b(\d+(m|h)+|1d|1w)\b", low))
    for tok in _re.findall(r"[A-Za-z][A-Za-z0-9]{1,9}", text):
        if tok.lower() in ("chart", "send", "bhej", "show", "give", "the",
                           "please", "pls", "bro", "me", "of", "for",
                           "what", "which", "timeframe", "price", "send",
                           "show", "give", "want", "need", "check", "look"):
            continue
        if tok.upper() == "AJ" and not explicit:
            continue
        if resolve_symbol(tok, loose=explicit):
            # A short typo alone ("btcc") is not a chart request. With
            # "chart" or a timeframe beside it, it clearly is.
            if (corrected_symbol(tok, loose=explicit) and not explicit
                    and len(tok) < 5 and not any(c.isdigit() for c in tok)):
                continue
            return tok, tf, "+".join(inds) or "none", wide, light, grid
    return None


async def fetch_candles(source: str, symbol: str, tf: str, limit: int = 90):
    """Return list of (ts, open, high, low, close) oldest first."""
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        if source == "kucoin":
            url = ("https://api.kucoin.com/api/v1/market/candles"
                   f"?type={_KUCOIN_TF[tf]}&symbol={symbol}")
            async with session.get(url) as r:
                data = await r.json()
            rows = data.get("data") or []
            candles = [(int(x[0]), float(x[1]), float(x[3]), float(x[4]),
                        float(x[2]), float(x[5])) for x in rows]
            return sorted(candles)[-limit:]
        interval, rng = _YAHOO_TF[tf]
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
               f"?interval={interval}&range={rng}")
        async with session.get(url, headers={"User-Agent": "Mozilla/5.0"}) as r:
            data = await r.json()
        result = (data.get("chart") or {}).get("result") or []
        if not result:
            return []
        res = result[0]
        quote = res["indicators"]["quote"][0]
        candles = []
        vols = quote.get("volume") or [0] * len(quote["open"])
        for ts, o, h, l, c, v in zip(res.get("timestamp") or [], quote["open"],
                                  quote["high"], quote["low"], quote["close"], vols):
            if None in (o, h, l, c):
                continue
            candles.append((int(ts), float(o), float(h), float(l), float(c), float(v or 0)))
        if tf == "4h":  # Yahoo has no 4h, fold 1h candles into 4h
            folded = []
            for i in range(0, len(candles) - 3, 4):
                grp = candles[i:i + 4]
                folded.append((grp[0][0], grp[0][1], max(g[2] for g in grp),
                               min(g[3] for g in grp), grp[-1][4], sum(g[5] for g in grp)))
            candles = folded
        return candles[-limit:]

_TD_SYMBOLS = {"GOLD": "XAU/USD", "XAUUSD": "XAU/USD", "XAU": "XAU/USD",
               "SILVER": "XAG/USD", "XAGUSD": "XAG/USD", "OIL": "WTI/USD",
               "USOIL": "WTI/USD", "WTI": "WTI/USD"}
_TD_TF = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min",
          "1h": "1h", "4h": "4h", "1d": "1day", "1w": "1week"}


def _td_symbol(display: str):
    if display in _TD_SYMBOLS:
        return _TD_SYMBOLS[display]
    if len(display) == 6 and display[:3] in _FOREX_CCYS:
        return display[:3] + "/" + display[3:]
    return None


async def fetch_twelvedata(display: str, tf: str, limit: int = 90):
    """Broker-grade forex/gold candles, or [] without key/on error."""
    key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    sym = _td_symbol(display)
    if not key or not sym:
        return []
    import datetime as _dt
    url = ("https://api.twelvedata.com/time_series"
           f"?symbol={sym}&interval={_TD_TF[tf]}&outputsize={limit}"
           f"&timezone=UTC&apikey={key}")
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as r:
                data = await r.json()
        values = data.get("values") or []
        candles = []
        for v in reversed(values):
            ts = int(_dt.datetime.strptime(
                v["datetime"], "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=_dt.timezone.utc).timestamp())                 if " " in v["datetime"] else int(_dt.datetime.strptime(
                v["datetime"], "%Y-%m-%d").replace(
                tzinfo=_dt.timezone.utc).timestamp())
            candles.append((ts, float(v["open"]), float(v["high"]),
                            float(v["low"]), float(v["close"]),
                            float(v.get("volume") or 0)))
        return candles
    except Exception:
        return []


_OANDA_SYMBOLS = {"GOLD": "XAU_USD", "XAUUSD": "XAU_USD", "XAU": "XAU_USD",
                  "SILVER": "XAG_USD", "XAGUSD": "XAG_USD",
                  "OIL": "WTICO_USD", "USOIL": "WTICO_USD", "WTI": "WTICO_USD",
                  "NAS100": "NAS100_USD", "NASDAQ": "NAS100_USD", "NAS": "NAS100_USD",
                  "US30": "US30_USD", "DOW": "US30_USD",
                  "SPX": "SPX500_USD", "SP500": "SPX500_USD", "US500": "SPX500_USD", "SPX500": "SPX500_USD"}
_OANDA_TF = {"1m": "M1", "5m": "M5", "15m": "M15", "30m": "M30",
             "1h": "H1", "4h": "H4", "1d": "D", "1w": "W"}


def _oanda_symbol(display: str):
    if display in _OANDA_SYMBOLS:
        return _OANDA_SYMBOLS[display]
    if len(display) == 6 and display[:3] in _FOREX_CCYS and display[3:] in _FOREX_CCYS:
        return display[:3] + "_" + display[3:]
    return None


def _parse_oanda(data):
    import datetime as _dt
    candles = []
    for c in data.get("candles") or []:
        mid = c.get("mid") or {}
        try:
            ts = int(_dt.datetime.fromisoformat(
                c["time"].replace("Z", "+00:00")).timestamp())
            candles.append((ts, float(mid["o"]), float(mid["h"]),
                            float(mid["l"]), float(mid["c"]),
                            float(c.get("volume") or 0)))
        except Exception:
            continue
    return candles


async def fetch_oanda(display: str, tf: str, limit: int = 90):
    """OANDA practice broker candles, or [] without token/on error."""
    token = os.environ.get("OANDA_API_TOKEN", "").strip()
    sym = _oanda_symbol(display)
    if not token or not sym:
        return []
    host = os.environ.get("OANDA_HOST", "https://api-fxpractice.oanda.com").strip()
    url = (f"{host}/v3/instruments/{sym}/candles"
           f"?granularity={_OANDA_TF[tf]}&count={limit}&price=M")
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={
                    "Authorization": f"Bearer {token}"}) as r:
                data = await r.json()
        return _parse_oanda(data)
    except Exception:
        return []

_OKX_TF = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
           "1h": "1H", "4h": "4H", "1d": "1D", "1w": "1W"}
_COINBASE_TF = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800,
                "1h": 3600, "4h": 21600, "1d": 86400}


async def fetch_okx(symbol: str, tf: str, limit: int = 90):
    """OKX public candles backup, no key. symbol like BTC-USDT."""
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        url = ("https://www.okx.com/api/v5/market/candles"
               f"?instId={symbol}&bar={_OKX_TF[tf]}&limit={limit}")
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as r:
                data = await r.json()
        rows = data.get("data") or []
        candles = [(int(x[0]) // 1000, float(x[1]), float(x[2]),
                    float(x[3]), float(x[4]), float(x[5])) for x in rows]
        return sorted(candles)[-limit:]
    except Exception:
        return []


async def fetch_coinbase(symbol: str, tf: str, limit: int = 90):
    """Coinbase public candles backup, no key. symbol like BTC-USDT."""
    if tf not in _COINBASE_TF:
        return []
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        pair = symbol.replace("-USDT", "-USD")
        url = (f"https://api.exchange.coinbase.com/products/{pair}/candles"
               f"?granularity={_COINBASE_TF[tf]}")
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={"User-Agent": "PepeLord"}) as r:
                rows = await r.json()
        candles = [(int(x[0]), float(x[3]), float(x[2]), float(x[1]),
                    float(x[4]), float(x[5])) for x in rows]
        return sorted(candles)[-limit:]
    except Exception:
        return []


async def fetch_binance(symbol: str, tf: str, limit: int = 90):
    try:
        pair = symbol.replace("-", "")
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={pair}&interval={tf}&limit={limit}"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.get(url) as r:
                rows = await r.json()
        return [(int(x[0])//1000,float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])) for x in rows]
    except Exception:
        return []

def _ema(values, period):
    k = 2 / (period + 1)
    out, cur = [], values[0]
    for v in values:
        cur = v * k + cur * (1 - k)
        out.append(cur)
    return out


def _rsi(values, period=14):
    out = [50.0] * len(values)
    gains = losses = 0.0
    for i in range(1, len(values)):
        diff = values[i] - values[i - 1]
        gains = (gains * (period - 1) + max(diff, 0)) / period
        losses = (losses * (period - 1) + max(-diff, 0)) / period
        out[i] = 100.0 if losses == 0 else 100 - 100 / (1 + gains / losses)
    return out


def render_chart_png(display: str, tf: str, candles, indicators="none",
                     style="dark", kind="candles", grid=True, source="", wide=False, opts=None) -> bytes:
    opts = opts or {}
    from PIL import Image, ImageDraw, ImageFont
    _sz = {"hd": (1280, 720), "fhd": (1920, 1080), "4k": (3840, 2160)}.get(opts.get("chart_size", "fhd"), (1920, 1080))
    W, H = (2560, 1080) if wide else (1920, 1080)
    dark = style != "light"
    img = Image.new("RGB", (W, H), (17, 21, 33) if dark else (255, 255, 255))
    d = ImageDraw.Draw(img)
    def font(size, bold=False):
        try:
            f = ImageFont.truetype("assets/fonts/Inter.ttf", int(size * 4 / 3))
            try:
                f.set_variation_by_axes([14, 750 if bold else 500])
            except Exception:
                pass
            return f
        except Exception:
            pass
        for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
                     else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
        return ImageFont.load_default()
    closes = [c[4] for c in candles]
    last, first = closes[-1], candles[0][1]
    change = (last - first) / first * 100 if first else 0.0
    up = change >= 0
    accent = ((38, 198, 218) if up else (233, 30, 99)) if dark else ((0,121,107) if up else (211,47,47))
    title = f"{display}  {tf}"
    d.text((24, 16), title, font=font(25, True), fill=(240, 248, 243) if dark else (20, 35, 28))
    tw = d.textlength(title, font=font(25, True))
    try:
        from PIL import Image as _LI
        _map = {"Binance":"binance","OANDA":"oanda","KuCoin":"kucoin","OKX":"okx","Coinbase":"coinbase"}
        if source in _map:
            _logo = _LI.open(f"assets/logos/{_map[source]}{'' if dark or source!='OANDA' else '-light'}.png").convert("RGBA")
            _logo=_logo.resize((int(_logo.width*32/_logo.height),32))
            img.paste(_logo, (int(24+tw+16), 18), _logo)
            if source != "OANDA":
                d.text((24+tw+16+_logo.width+8, 16), source, font=font(25, True), fill=(240,248,243) if dark else (20,35,28))
                tw = tw + 16 + _logo.width + 8 + d.textlength(source, font=font(25, True))
            else:
                tw = tw + 16 + _logo.width
    except Exception:
        pass
    if opts.get("market_closed"):
        d.ellipse((24 + tw + 14, 24, 24 + tw + 26, 36), fill=(229, 72, 77))
        d.text((24 + tw + 34, 20), "Market closed", font=font(18, True), fill=(229, 72, 77))
    else:
        d.ellipse((24 + tw + 14, 24, 24 + tw + 26, 36), fill=(46, 230, 107))
    o_, h_, l_ = candles[-1][1], candles[-1][2], candles[-1][3]
    d.text((24, 56), f"O {fmt_price(o_)}  H {fmt_price(h_)}  L {fmt_price(l_)}  "
           f"C {fmt_price(last)}  {change:+.2f}%", font=font(19, True), fill=accent)
    # Branding: exact Tradingo x PepeLord wordmark, transparent, no bg
    try:
        from PIL import Image as _Img
        if not opts.get("chart_watermark", True):
            raise ValueError("watermark off")
        wm = _Img.open("assets/wordmark-dark.png" if dark
                       else "assets/wordmark-light.png").convert("RGBA")
        wm_h = {"small": 18, "normal": 26, "large": 40}.get(opts.get("chart_watermark_size", "normal"), 26) * H // 1080
        wm = wm.resize((int(wm.width * wm_h / wm.height), wm_h),
                       _Img.LANCZOS)
        img.paste(wm, (W - 24 - wm.width, 18), wm)
        if opts.get("chart_watermark_bottom", True):
            _pct=int(opts.get("chart_watermark_size_pct",100))
            bw = wm.resize((wm.width*_pct//100, wm.height*_pct//100)) if _pct!=100 else wm.copy()
            px = bw.load()
            for yy in range(bw.height):
                for xx in range(bw.width):
                    r, g, b, a0 = px[xx, yy]
                    if a0:
                        if dark:
                            v = 255 if (r + g + b) / 3 > 90 else 0
                            px[xx, yy] = (v, v, v, a0 * int(opts.get("chart_watermark_opacity", 40)) // 100)
                        else:
                            v = 90 if (r + g + b) / 3 > 90 else 40
                            px[xx, yy] = (v, v, v, a0 * int(opts.get("chart_watermark_opacity", 40)) // 100)
            img.paste(bw, (44, H - 58 - bw.height - 28), bw)
    except Exception:
        pass
    left, right, top = 24, W - 132, 104
    panels = [n for n in ("volume", "rsi", "macd") if n in indicators]
    bottom = H - 58 - 96 * len(panels)
    hi = max(c[2] for c in candles)
    lo = min(c[3] for c in candles)
    pad = (hi - lo) * 0.06 or hi * 0.01 or 1
    hi, lo = hi + pad, lo - pad
    _lw = max(d.textlength(fmt_price(lo + (hi - lo) * i / 4), font=font(20)) for i in range(5))
    right = W - max(132, int(_lw) + 28)
    def y(price):
        return top + (hi - price) / (hi - lo) * (bottom - top)
    for i in range(5):
        p = lo + (hi - lo) * i / 4
        yy = y(p)
        if grid:
            d.line([(left, yy), (right, yy)], fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
        d.text((right + 12, yy), f"{fmt_price(p)}", font=font(20),
               fill=(150, 175, 160) if dark else (90, 110, 100), anchor="lm")
    step = (right - left) / (len(candles) + 28)  # empty space after last candle
    body_w = max(2, int(step * 0.62))
    if opts.get("chart_sessions"):
        import datetime as _dt
        _tz = NY_TZ
        _sess = [(19*60, 24*60, (59,130,246)), (0, 3*60, (59,130,246)),
                 (3*60, 12*60, (168,85,247)), (8*60, 17*60, (46,230,107))]
        for i, c in enumerate(candles):
            _m = _dt.datetime.fromtimestamp(c[0], _tz)
            _mins = _m.hour * 60 + _m.minute
            for a, bb, col in _sess:
                if a <= _mins < bb:
                    d.rectangle([left + step * i, top, left + step * (i + 1), bottom],
                                fill=tuple(int(x * .12 + y * .88) for x, y in zip(col, (17,21,33) if dark else (250,252,250))))
    for _ev in opts.get("news_times", []):
        _ts, _label, _imp = _ev if isinstance(_ev, (list, tuple)) else (_ev, "NEWS", "high")
        _col = (229,72,77) if _imp == "high" else (255,140,0)
        for i, c in enumerate(candles):
            if i + 1 < len(candles) and c[0] <= _ts < candles[i+1][0]:
                _x = left + step * (i + .5)
                _bg = (17,21,33) if dark else (255,255,255)
                _band = tuple(int(_col[j]*.1+_bg[j]*.9) for j in range(3))
                d.rectangle([_x-step*.5, top, _x+step*.5, bottom], fill=_band)
                d.text((_x, bottom - 18), _label, font=font(20, True), fill=_col, anchor="mm", stroke_width=2, stroke_fill=(0,0,0) if dark else (255,255,255))
                break

    if "smc" in indicators:
        from PIL import Image as _Im
        ov = _Im.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        def X(i): return left + step * (i + 0.5)
        n = len(candles)
        # killzones, New York time: London 02-05, NY AM 07-10, NY PM 13:30-16
        import datetime as _d2
        nytz = NY_TZ
        kz = [(2*60, 5*60, "London KZ", (66,165,245)), (7*60, 10*60, "NY AM KZ", (46,230,107)),
              (13*60+30, 16*60, "NY PM KZ", (255,193,7))]
        seen_kz = set()
        for i, c in enumerate(candles):
            dt = _d2.datetime.fromtimestamp(c[0], nytz)
            mins = dt.hour * 60 + dt.minute
            for a, bb, name, col in kz:
                if a <= mins < bb:
                    od.rectangle([X(i)-step/2, top, X(i)+step/2, bottom], fill=col+(18,))
                    key = (name, dt.date())
                    if key not in seen_kz:
                        seen_kz.add(key)
                        od.text((min(max(X(i),left+4),right-110), top+28), name, font=font(19, True), fill=col+(220,))
        # swings (fractal 2)
        sh, sl = [], []
        for i in range(2, n-2):
            if candles[i][2] == max(c[2] for c in candles[i-2:i+3]): sh.append(i)
            if candles[i][3] == min(c[3] for c in candles[i-2:i+3]): sl.append(i)
        # BOS / CHoCH + order blocks
        trend = 0; bos = []
        last_sh = last_sl = None; shi = sli = 0
        for i in range(n):
            while shi < len(sh) and sh[shi] < i-1:
                last_sh = sh[shi]; shi += 1
            while sli < len(sl) and sl[sli] < i-1:
                last_sl = sl[sli]; sli += 1
            c = candles[i][4]
            if last_sh is not None and c > candles[last_sh][2]:
                bos.append((last_sh, i, 1, trend == -1)); trend = 1; last_sh = None
            elif last_sl is not None and c < candles[last_sl][3]:
                bos.append((last_sl, i, -1, trend == 1)); trend = -1; last_sl = None
        for s_i, b_i, direc, choch in bos[-3:]:
            price = candles[s_i][2] if direc > 0 else candles[s_i][3]
            col = (46,230,107) if direc > 0 else (233,30,99)
            for x in range(int(X(s_i)), int(X(b_i)), 12):
                od.line([(x, y(price)), (x+7, y(price))], fill=col+(200,), width=2)
            od.text(((X(s_i)+X(b_i))/2, y(price)-22), "CHoCH" if choch else "BOS",
                    font=font(16, True), fill=col+(255,), anchor="mm")
            # order block: last opposite candle before break
            for j in range(b_i-1, max(0, b_i-8), -1):
                o_, c_ = candles[j][1], candles[j][4]
                if (direc > 0 and c_ < o_) or (direc < 0 and c_ > o_):
                    od.rectangle([X(j), y(candles[j][2]), right, y(candles[j][3])],
                                 fill=col+(34,), outline=col+(150,), width=1)
                    od.text((right-6, (y(candles[j][2])+y(candles[j][3]))/2), "OB",
                            font=font(15, True), fill=col+(255,), anchor="rm")
                    break
        # FVGs, last 6 unfilled
        fvgs = []
        for i in range(2, n):
            if candles[i][3] > candles[i-2][2]:
                fvgs.append((i-1, candles[i-2][2], candles[i][3], 1))
            elif candles[i][2] < candles[i-2][3]:
                fvgs.append((i-1, candles[i][2], candles[i-2][3], -1))
        shown = 0
        for i, lo_p, hi_p, direc in reversed(fvgs):
            if shown >= 4: break
            filled = any(candles[k][3] <= lo_p if direc > 0 else candles[k][2] >= hi_p
                         for k in range(i+2, n))
            if filled: continue
            col = (38,198,218) if direc > 0 else (255,138,101)
            od.rectangle([X(i), y(hi_p), right, y(lo_p)], fill=col+(30,),
                         outline=col+(130,), width=1)
            od.text((X(i)+6, (y(hi_p)+y(lo_p))/2), "FVG", font=font(19, True),
                    fill=col+(255,), anchor="lm")
            shown += 1
        # equal highs/lows liquidity
        for swings, direc, name in ((sh, 1, "EQH"), (sl, -1, "EQL")):
            done = 0
            for a in range(len(swings)):
                for bb2 in range(a+1, len(swings)):
                    pa = candles[swings[a]][2 if direc>0 else 3]
                    pb = candles[swings[bb2]][2 if direc>0 else 3]
                    if pa and abs(pa-pb)/pa < 0.0008 and swings[bb2]-swings[a] > 4:
                        for x in range(int(X(swings[a])), int(X(swings[bb2])), 8):
                            od.line([(x, y(pa)), (x+4, y(pa))], fill=(255,193,7,220), width=2)
                        od.text((X(swings[bb2])+6, y(pa)), name, font=font(19, True),
                                fill=(255,193,7,255), anchor="lm")
                        done += 1
                        break
                if done >= 2: break
        # premium / discount of last 50
        win = candles[-50:]
        rhi, rlo = max(c[2] for c in win), min(c[3] for c in win)
        mid = (rhi + rlo) / 2
        for x in range(left, right, 14):
            od.line([(x, y(mid)), (x+8, y(mid))], fill=(150,175,160,180), width=1)
        od.text((left+6, y(rhi)+8), "Premium", font=font(15, True), fill=(233,30,99,230))
        od.text((left+6, y(rlo)-26), "Discount", font=font(15, True), fill=(46,230,107,230))
        img.paste(_Im.alpha_composite(img.convert("RGBA"), ov).convert("RGB"), (0, 0))
        d = ImageDraw.Draw(img)
    for i, (ts, o, h, l, c, v) in enumerate(candles):
        x = left + step * (i + 0.5)
        if dark:
            col = (38, 198, 218) if c >= o else (233, 30, 99); bord = col
        else:
            col = (77,182,172) if c >= o else (239,83,80)
            bord = (0,121,107) if c >= o else (211,47,47)
        d.line([(x, y(h)), (x, y(l))], fill=bord, width=2)
        y1, y2 = y(max(o, c)), y(min(o, c))
        d.rectangle([x - body_w / 2, y1, x + body_w / 2, max(y2, y1 + 2)], fill=col, outline=bord, width=2)
    if kind == "line":
        pts = [(left + step * (i + 0.5), y(c[4])) for i, c in enumerate(candles)]
        d.line(pts, fill=accent, width=3)
    if "ema" in indicators:
        for period, col in ((20, (255, 193, 7)), (50, (66, 165, 245))):
            pts = [(left + step * (i + 0.5), y(v))
                   for i, v in enumerate(_ema(closes, period))]
            d.line(pts, fill=col, width=2)
        d.text((left, top - 36), "EMA20", font=font(18, True), fill=(255, 193, 7))
        d.text((left + 115, top - 36), "EMA50", font=font(18, True),
               fill=(66, 165, 245))
    if "bb" in indicators:
        import statistics as _st
        upper, lower = [], []
        for i in range(len(closes)):
            win = closes[max(0, i - 19):i + 1]
            mid = sum(win) / len(win)
            sd = _st.pstdev(win) if len(win) > 1 else 0
            upper.append(mid + 2 * sd); lower.append(mid - 2 * sd)
        for series in (upper, lower):
            pts = [(left + step * (i + 0.5), y(v)) for i, v in enumerate(series)]
            d.line(pts, fill=(255, 138, 101), width=2)
        d.text((left + 230, top - 36), "BB", font=font(18, True),
               fill=(255, 138, 101))
    panel_y = bottom + 10
    if "volume" in indicators:
        vmax = max((c[5] for c in candles), default=0) or 1
        vtop, vbot = panel_y, panel_y + 72
        panel_y = vbot + 14
        for i, c in enumerate(candles):
            x = left + step * (i + 0.5)
            vh = c[5] / vmax * (vbot - vtop)
            col = (38, 198, 218) if c[4] >= c[1] else (233, 30, 99)
            d.rectangle([x - body_w / 2, vbot - vh, x + body_w / 2, vbot], fill=col)
        d.text((left, vtop - 2), "VOL", font=font(16, True),
               fill=(150, 175, 160) if dark else (90, 110, 100))
    if "rsi" in indicators:
        rtop, rbot = panel_y, panel_y + 72
        panel_y = rbot + 14
        rsi = _rsi(closes)
        for level in (30, 50, 70):
            yy = rbot - level / 100 * (rbot - rtop)
            d.line([(left, yy), (right, yy)],
                   fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
            d.text((right + 10, yy), str(level), font=font(20),
                   fill=(150, 175, 160) if dark else (90, 110, 100), anchor="lm")
        pts = [(left + step * (i + 0.5), rbot - v / 100 * (rbot - rtop))
               for i, v in enumerate(rsi)]
        d.line(pts, fill=(186, 104, 255), width=2)
        d.text((left, rtop - 2), f"RSI {rsi[-1]:.0f}", font=font(16, True),
               fill=(186, 104, 255))
    if "macd" in indicators:
        fast, slow = _ema(closes, 12), _ema(closes, 26)
        macd = [f - sl for f, sl in zip(fast, slow)]
        signal = _ema(macd, 9)
        hist = [m - sg for m, sg in zip(macd, signal)]
        mtop, mbot = panel_y, panel_y + 72
        peak = max(max(abs(v) for v in macd), max(abs(v) for v in hist), 1e-9)
        zero = (mtop + mbot) / 2
        def my(v):
            return zero - v / peak * (mbot - mtop) / 2
        d.line([(left, zero), (right, zero)],
               fill=(38, 46, 66) if dark else (220, 230, 224), width=1)
        for i, hv in enumerate(hist):
            x = left + step * (i + 0.5)
            col = (38, 198, 218) if hv >= 0 else (233, 30, 99)
            d.rectangle([x - body_w / 2, min(zero, my(hv)),
                         x + body_w / 2, max(zero, my(hv))], fill=col)
        for series, col in ((macd, (66, 165, 245)), (signal, (255, 138, 101))):
            pts = [(left + step * (i + 0.5), my(v)) for i, v in enumerate(series)]
            d.line(pts, fill=col, width=2)
        d.text((left, mtop - 2), "MACD", font=font(16, True),
               fill=(66, 165, 245))
    # dotted last-price line + tag, inset from right edge
    for x in range(left, right, 10):
        d.line([(x, y(last)), (x + 6, y(last))], fill=accent, width=3)
    tag = f"{fmt_price(last)}"
    tw = d.textlength(tag, font=font(16, True)) + 16
    d.rounded_rectangle([right + 8, y(last) - 17, right + 8 + tw, y(last) + 17],
                        radius=5, fill=accent)
    d.text((right + 8 + tw / 2, y(last)), tag, font=font(16, True),
           fill=(10, 14, 20), anchor="mm")
    # bottom time axis, New York time
    import datetime as _dt
    ist = NY_TZ
    fmt = "%d %b" if tf in ("1d", "1w") else "%d %b %H:%M"  # date+time: bare times jumped 09->21->10 across days, no sense
    ticks = 8
    _label_end = 0
    for k in range(ticks):
        i = int(k * (len(candles) - 1) / (ticks - 1))
        x = left + step * (i + 0.5)
        if grid:
            d.line([(x, top), (x, bottom)],
                   fill=(30, 38, 56) if dark else (228, 236, 230), width=1)
        label = _dt.datetime.fromtimestamp(candles[i][0], ist).strftime(fmt)
        _half = d.textlength(label, font=font(19)) / 2
        lx = min(max(x, _half + 4), W - _half - 4)  # keep labels inside chart
        if lx - _half < _label_end + 8:
            continue  # would overlap the previous label
        _label_end = lx + _half
        d.text((lx, H - 26), label, font=font(19),
               fill=(150, 175, 160) if dark else (90, 110, 100), anchor="mm")
    if _sz[0] > W:
        img = img.resize((_sz[0] * 4 // 3 if wide else _sz[0], _sz[1]), Image.LANCZOS)
    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def make_chart(raw_symbol: str, tf: str, indicators="none",
                     style="dark", kind="candles", count=90, grid=True, wide=False, opts=None):
    """Return (display, tf, png_bytes, last_price, change_pct) or None."""
    resolved = resolve_symbol(raw_symbol, loose=True)
    if not resolved or tf not in TIMEFRAMES:
        return None
    display, source, symbol = resolved
    candles, src_name = [], ""
    # TwelveData forex wicks are freakish vs FX_IDC/Alpha (huge spikes,
    # Nishant caught it). Yahoo forex candles are clean: use Yahoo first
    # for currency pairs, TwelveData stays for gold/silver/oil.
    is_forex = len(display) == 6 and display[:3] in _FOREX_CCYS and display[3:] in _FOREX_CCYS
    if is_forex or display in _OANDA_SYMBOLS:
        candles = await fetch_oanda(display, tf, count)
        if len(candles) >= 5:
            src_name = "OANDA"
    if source == "yahoo" and not is_forex and len(candles) < 5:
        candles = await fetch_twelvedata(display, tf, count)
        if len(candles) >= 5:
            src_name = "TwelveData"
    if len(candles) < 5 and display in _INDEX_FUTURES:
        # Broker index CFDs (Capital.com US Tech 100 etc.) run ~23h like
        # futures but price near spot. Spot index alone has no overnight
        # candles, futures alone sit hundreds of points away. Use futures
        # candles shifted by the spot-futures basis: continuous + right price.
        fut = await fetch_candles("yahoo", _INDEX_FUTURES[display], tf, count)
        spot = await fetch_candles("yahoo", symbol, tf, count)
        if len(fut) >= 5 and spot:
            sts, sclose = spot[-1][0], spot[-1][4]
            near = min(fut, key=lambda c: abs(c[0] - sts))
            off = sclose - near[4]
            candles = [(c[0], c[1] + off, c[2] + off, c[3] + off,
                        c[4] + off, c[5] if len(c) > 5 else 0) for c in fut]
            src_name = "Yahoo Finance"
    if len(candles) < 5 and source == "kucoin":
        candles = await fetch_binance(symbol, tf, count)
        src_name = "Binance"
    if len(candles) < 5:
        candles = await fetch_candles(source, symbol, tf, count)
        src_name = "KuCoin" if source == "kucoin" else "Yahoo Finance"
    if len(candles) < 5 and source == "kucoin":
        candles = await fetch_okx(symbol, tf, count)
        src_name = "OKX"
    if len(candles) < 5 and is_forex:
        candles = await fetch_twelvedata(display, tf, count)
        if len(candles) >= 5:
            src_name = "TwelveData"
    if len(candles) < 5 and source == "kucoin":
        candles = await fetch_coinbase(symbol, tf, count)
        src_name = "Coinbase"
    if len(candles) < 5:
        return None
    # TwelveData order flipped the EURUSD chart mirror-image (time ran
    # right-to-left, AJ/Nishant caught it vs Alpha). Always sort by time,
    # and clamp freak bad-tick wicks that squash the whole scale.
    candles = sorted(candles, key=lambda c: c[0])
    ranges = sorted(c[2] - c[3] for c in candles)
    med = ranges[len(ranges) // 2] or 0
    if med:
        clean = []
        for c in candles:
            hi, lo = c[2], c[3]
            if hi - lo > 8 * med:
                hi = min(hi, max(c[1], c[4]) + 2 * med)
                lo = max(lo, min(c[1], c[4]) - 2 * med)
            clean.append((c[0], c[1], hi, lo, c[4],
                          c[5] if len(c) > 5 else 0))
        candles = clean
    png = render_chart_png(display, tf, candles, indicators, style, kind, grid, src_name, wide, opts)
    last, first = candles[-1][4], candles[0][1]
    change = (last - first) / first * 100 if first else 0.0
    return display, tf, png, last, change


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

class PepeLordBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True  # learn from server chat
        super().__init__(intents=intents)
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
        try:  # GIF memory must survive restarts or repeats come back
            for cid, gifs in json.loads(
                    pathlib.Path("gif_history.json").read_text()).items():
                self.recent_gifs[int(cid)].extend(gifs[-20:])
        except Exception:
            pass
        try:
            self.usage = json.loads(pathlib.Path("usage.json").read_text())
        except Exception:
            self.usage = {}
        self.stats = {k: sum(d.get(k,0) for d in self.usage.values()) for k in ("replies","charts","reactions","gifs")}

    async def chart_opts(self, display=""):
        import datetime as _dt2
        closed = not forex_open_at(_dt2.datetime.now(NY_TZ))
        crypto = is_crypto_symbol(display)
        o = {"market_closed": closed and not crypto}
        o.update({k: self.settings.get(k) for k in
             ("chart_watermark", "chart_watermark_size", "chart_watermark_bottom", "chart_watermark_opacity", "chart_watermark_size_pct", "chart_sessions", "chart_size")})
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
        self.usage.setdefault(day, {})[kind] = self.usage.get(day, {}).get(kind, 0) + 1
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
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        log.info("Synced commands: %s", [c.name for c in synced])
        # Clear global registrations: guild + global both synced made
        # every command show twice in Discord. Guild copy stays.
        self.tree.clear_commands(guild=None)
        global_synced = await self.tree.sync()
        log.info("Global commands cleared: %s", [c.name for c in global_synced])
        try:
            await dashboard.start_dashboard(self)
            log.info("Admin dashboard started")
        except Exception:
            log.exception("Dashboard failed to start")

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

    async def impact_loop(self):
        import datetime as _d
        sent = {}
        while True:
            try:
                if self.session:
                    ch = self.get_channel(784490845143302175)
                    now = _d.datetime.now(_d.timezone.utc)
                    for e in await fetch_calendar(self.session):
                        if e.get("impact") != "High" or e.get("country") not in ("USD", "EUR", "GBP"):
                            continue
                        when = _d.datetime.fromisoformat(str(e["date"]).replace("Z", "+00:00"))
                        key = e["date"] + e.get("title", "")
                        mins = (when - now).total_seconds() / 60
                        if ch and 25 <= mins <= 35 and key not in sent:
                            sent[key] = when
                            emb = discord.Embed(title=f"{e['country']} {e.get('title','')}", color=0xE5484D,
                                description=f"in 30 min · {when.astimezone(NY_TZ):%H:%M} New York")
                            emb.set_author(name="HIGH IMPACT")
                            emb.add_field(name="Forecast", value=e.get("forecast") or "-")
                            emb.add_field(name="Previous", value=e.get("previous") or "-")
                            emb.add_field(name="Watch", value="Gold · EURUSD · GBPUSD")
                            await ch.send("@everyone", embed=emb)
                        if ch and -20 <= mins <= -5 and sent.get(key + "done") is None and key in sent:
                            sent[key + "done"] = when
                            emb = discord.Embed(title=f"{e['country']} {e.get('title','')} result", color=0x2EE66B,
                                description=f"Actual {e.get('actual') or 'check calendar'} vs Forecast {e.get('forecast') or '-'}")
                            emb.set_author(name="RESULT")
                            await ch.send(embed=emb)
            except Exception:
                pass
            await asyncio.sleep(300)

    async def news_loop(self):
        import xml.etree.ElementTree as ET
        feeds = [
            ("Crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
            ("Crypto", "https://cointelegraph.com/rss"),
            ("Markets", "https://feeds.marketwatch.com/marketwatch/topstories/"),
            ("Forex", "https://www.fxstreet.com/rss/news"),
        ]
        try:
            seen = set(json.loads(pathlib.Path("news_seen.json").read_text()))
        except Exception:
            seen = set()
        first = not seen
        while True:
            try:
                if self.settings.get("news_auto", True) and self.session:
                    ch = self.get_channel(784503851209719809)
                    if ch:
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
                                    seen.add(link)
                                    if not first:
                                        emb = discord.Embed(title=title[:256], url=link, color=0x2EE66B)
                                        emb.set_author(name=cat)
                                        for el in item.iter():
                                            if el.tag.endswith("content") and el.get("url"):
                                                emb.set_image(url=el.get("url")); break
                                        await ch.send(embed=emb)
                            except Exception:
                                pass
                        pathlib.Path("news_seen.json").write_text(json.dumps(list(seen)[-500:]))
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
        try:
            with open(LEARN_FILE, "w", encoding="utf-8") as fh:
                json.dump(LEARN, fh)
        except Exception:
            pass

    def mode_for(self, guild_id: int | None) -> str:
        return self.modes.get(guild_id or 0, self.settings["mode"])

    async def reply_to(self, channel_id: int, guild_id: int | None,
                       user_id: int, user_name: str, prompt: str) -> str:
        # Memory is per person: each user has their own ongoing chat
        # with the bot in this channel, nobody else's words mixed in.
        key = (channel_id, user_id)
        history = list(self.memory[key])[-self.settings["memory_size"]:] if self.settings["memory_size"] else []
        prev = next((t for n, t in reversed(history) if n == BOT_NAME), "")
        learn_from_reply(user_id, user_name, prompt, prev)
        SETTINGS["_learned"] = learned_context(user_id, user_name)
        trading_words = ("gold", "xau", "btc", "bitcoin", "eth", "crypto", "forex",
                         "eur", "gbp", "jpy", "nas", "nasdaq", "dow", "spx",
                         "market", "buy", "sell", "long", "short", "trade",
                         "trading", "chart", "price", "pips", "setup", "entry")
        clock = market_status() if any(w in prompt.lower() for w in trading_words) else ""
        reply = await self.brain.ask(self.mode_for(guild_id), history, user_name, clock + prompt)
        self.memory[key].append((user_name, prompt[:500]))
        self.memory[key].append((BOT_NAME, reply[:500]))
        return reply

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
        if self.settings.get("quiet_hours") == "night":
            from datetime import datetime, timezone, timedelta
            ny_hour = (datetime.now(timezone.utc) - timedelta(hours=5)).hour
            if ny_hour < 6:
                return
        prompt = message.content.replace(f"<@{self.user.id}>", "") \
                                .replace(f"<@!{self.user.id}>", "").strip()
        if not prompt:
            prompt = "say something"
        if not self.limiter.allow(message.author.id, self.settings["rate_limit"]):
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
        if prompt.lower().strip(" ?!.") in ("heatmap", "heat map"):
            try:
                png = await make_heatmap()
                await message.reply("heatmap, green up red down. deeper = bigger move.",
                    file=discord.File(_io.BytesIO(png), filename="heatmap.png"),
                    mention_author=False)
            except Exception:
                await message.reply("heatmap feed is down rn bro, try again in a bit.", mention_author=False)
            return
        if any(k in prompt.lower() for k in ("economic calendar","calendar headlines","calendar this week","news headlines")):
            try:
                events = await fetch_calendar(self.session)
                await message.reply(format_calendar(events), mention_author=False)
            except Exception:
                await message.reply("calendar feed is down rn bro, try again in a bit.", mention_author=False)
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
        # If they tagged us ON someone else's message (reply-quote), that
        # quoted message IS the topic. Without it we answered blind and
        # AJ caught it: "I just tagged another persons message not my own".
        brain_prompt = prompt
        ref = message.reference.resolved if message.reference else None
        if ref is None and message.reference and message.reference.message_id:
            try:
                ref = await message.channel.fetch_message(message.reference.message_id)
            except Exception:
                ref = None
        if ref is not None and getattr(ref, "author", None) is not None:
            quoted = (getattr(ref, "content", "") or "").strip()[:400]
            if quoted:
                brain_prompt = (
                    f"[context: {message.author.display_name} tagged you on "
                    f"{ref.author.display_name}'s message saying: \"{quoted}\". "
                    f"That quoted message is what they want you to comment on, "
                    f"not their own words.] " + prompt)
        delay = int(self.settings.get("reply_delay", 0) or 0)
        if delay:
            await asyncio.sleep(delay)
        async with (message.channel.typing() if self.settings.get("typing", True) else _nullctx()):
            reply = await self.reply_to(
                message.channel.id,
                message.guild.id if message.guild else None,
                message.author.id, message.author.display_name, brain_prompt)
        if (self.settings.get("gifs", True)
                and not any(w in (prompt + reply).lower() for w in
                            ("sad", "cry", "help me", "serious", "sorry", "died", "sick"))
                and (self.settings.get("reaction_type", "emoji") in ("gif", "both")
                     or random.random() < int(self.settings.get("gif_chance", 20)) / 100)):
            gif = pick_gif(prompt + " " + reply,
                           avoid=self.recent_gifs[message.channel.id],
                           mood=self.settings.get("gif_mood", "all"))
            self.recent_gifs[message.channel.id].append(gif)
            try:
                pathlib.Path("gif_history.json").write_text(json.dumps(
                    {str(k): list(v) for k, v in self.recent_gifs.items()}))
            except Exception:
                pass
            reply = reply + "\n" + gif
            self.bump("gifs")
        await message.reply(reply, mention_author=bool(self.settings.get("ping_author", False)))
        self.bump("replies")


_HEAT_PAIRS = ["EURUSD","GBPUSD","USDJPY","USDCHF","AUDUSD","USDCAD",
               "NZDUSD","EURGBP","EURJPY","GBPJPY","XAUUSD","BTCUSD"]

async def make_heatmap():
    import asyncio as _a
    async def one(sym):
        try:
            disp, src, code = resolve_symbol(sym)
            candles = await fetch_candles(src, code, "1d", 5)
            if len(candles) < 2:
                return sym, None, None
            last, prev = candles[-1][4], candles[-2][4]
            return sym, last, (last - prev) / prev * 100
        except Exception:
            return sym, None, None
    rows = await _a.gather(*[one(s) for s in _HEAT_PAIRS])
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (17, 21, 33))
    d = ImageDraw.Draw(img)
    def font(size, bold=False):
        try:
            f = ImageFont.truetype("assets/fonts/Inter.ttf", int(size * 4 / 3))
            try: f.set_variation_by_axes([14, 750 if bold else 500])
            except Exception: pass
            return f
        except Exception:
            return ImageFont.load_default()
    d.text((40, 30), "Forex heatmap", font=font(34, True), fill=(240,248,243))
    d.text((40, 92), "today % change - Yahoo Finance - Tradingo x Pepe Lord",
           font=font(17), fill=(150,165,185))
    cols, rows_n, gap, top = 4, 3, 18, 150
    tw = (W - 80 - gap * (cols - 1)) // cols
    th = (H - top - 40 - gap * (rows_n - 1)) // rows_n
    for i, (sym, last, pct) in enumerate(rows):
        x = 40 + (i % cols) * (tw + gap); y = top + (i // cols) * (th + gap)
        if pct is None:
            fill = (35, 42, 60)
        elif pct >= 0:
            k = min(abs(pct) / 1.5, 1); fill = (int(20+30*k), int(90+110*k), int(60+40*k))
        else:
            k = min(abs(pct) / 1.5, 1); fill = (int(110+110*k), int(35+10*k), int(55+20*k))
        d.rounded_rectangle([x, y, x + tw, y + th], 22, fill=fill)
        d.text((x + 26, y + 22), sym, font=font(24, True), fill=(255,255,255))
        d.text((x + 26, y + th // 2 - 10),
               "no data" if pct is None else f"{pct:+.2f}%",
               font=font(38, True), fill=(255,255,255))
        if last is not None:
            d.text((x + 26, y + th - 52), f"{fmt_price(last)}", font=font(18),
                   fill=(230,238,245))
    buf = _io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()


def help_embed():
    e = discord.Embed(title="Pepe Lord help",
        description="Tag me or DM me and just talk. Commands below if u want the fancy way.",
        color=0x2EE66B)
    e.add_field(name="/chart symbol timeframe", inline=False,
        value="Live Full HD chart. Examples: `/chart gold 1h`, `/chart BTC 15m`, `/chart NAS100 4h`\nTag me instead: `@Pepe Lord chart gold 1h nv w` (nv no volume, w wide, v volume, r RSI, e EMA, l light, ng no grid)")
    e.add_field(name="/heatmap", inline=False, value="Forex heatmap, today % change per pair. Or tag me with `heatmap`.")
    e.add_field(name="/news", inline=False,
        value="Today's economic calendar, high and medium impact, New York time. Or tag me with `news`.")
    e.add_field(name="/ask question", inline=False, value="Ask anything, get a witty answer. Tagging me works the same.")
    e.add_field(name="/roast member [topic]", inline=False, value="Roast someone, sarcastically.")
    e.add_field(name="/ping", inline=False, value="Check if I am alive.")
    e.add_field(name="/reset", inline=False, value="Clear my memory for this channel.")
    e.add_field(name="/mode level", inline=False, value="Admins only. Sarcasm level: mild, full or savage.")
    e.add_field(name="Trading questions", inline=False,
        value="Ask like `gold buy or sell?` or `EURUSD setup?` I answer SMC/ICT style and ask your timeframe if u did not give one. No sure-shot calls, ever.")
    e.set_footer(text="Tradingo x Pepe Lord")
    return e


bot = PepeLordBot()


@bot.tree.command(name="help", description="All commands and how to use them")
async def help_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=help_embed())


@bot.tree.command(name="heatmap", description="Forex heatmap, today % change")
async def heatmap_cmd(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        png = await make_heatmap()
        await interaction.followup.send("heatmap, green up red down. deeper = bigger move.",
            file=discord.File(_io.BytesIO(png), filename="heatmap.png"))
    except Exception:
        await interaction.followup.send("heatmap feed is down rn bro, try again in a bit.")


@bot.tree.command(name="ask", description="Ask PepeLord something, get a sarcastic answer")
@app_commands.describe(question="What do you want to ask?")
async def ask(interaction: discord.Interaction, question: str):
    if not bot.limiter.allow(interaction.user.id):
        await interaction.response.send_message(
            "That much love in one minute? Breathe a little.", ephemeral=True)
        return
    await interaction.response.defer()
    reply = await bot.reply_to(interaction.channel_id,
                               interaction.guild_id,
                               interaction.user.id,
                               interaction.user.display_name, question)
    await interaction.followup.send(f"**{interaction.user.display_name}:** {question}\n{reply}")


@bot.tree.command(name="roast", description="Roast someone, sarcastically")
@app_commands.describe(member="Who gets roasted?", topic="About what? (optional)")
async def roast(interaction: discord.Interaction, member: discord.Member, topic: str = ""):
    if member.bot:
        await interaction.response.send_message(
            "Roasting a bot? Bold. It does not even have feelings to hurt.", ephemeral=True)
        return
    if not bot.limiter.allow(interaction.user.id):
        await interaction.response.send_message(
            "That much love in one minute? Breathe a little.", ephemeral=True)
        return
    await interaction.response.defer()
    prompt = f"Roast {member.display_name}" + (f" about this: {topic}" if topic else
                                                ", light friendly roast.")
    reply = await bot.reply_to(interaction.channel_id, interaction.guild_id,
                               interaction.user.id,
                               interaction.user.display_name, prompt)
    await interaction.followup.send(f"{member.mention} {reply}")


@bot.tree.command(name="reset", description="Clear the bot memory for this channel")
async def reset(interaction: discord.Interaction):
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
    bot.modes[interaction.guild_id or 0] = level.value
    await interaction.response.send_message(
        f"Sarcasm level is now **{level.value}**. Whatever happens next, you asked for it.")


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
    await interaction.response.defer()
    try:
        events = await fetch_calendar(bot.session)
        await interaction.followup.send(format_calendar(events))
    except Exception:
        await interaction.followup.send("calendar feed is down rn bro, try again in a bit.")


@bot.tree.command(name="ping", description="Check if the bot is alive")
async def ping(interaction: discord.Interaction):
    brain = bot.brain
    status = (f"Gemini {'set' if brain and brain.gemini_key else 'missing'}, "
              f"Groq {'set' if brain and brain.groq_key else 'missing'}")
    await interaction.response.send_message(
        f"Alive, {round(bot.latency * 1000)}ms. Brain: {status}.", ephemeral=True)


def main():
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Put it in the host env vars.")
    bot.run(token)


if __name__ == "__main__":
    main()
