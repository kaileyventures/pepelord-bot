"""The brains: prompt, Gemini/Groq/OpenRouter, reactions."""

import base64
import collections
import datetime as _dt
import hashlib
import json
import os
import pathlib
import random
import re as _re
import time

import aiohttp

from config import BOT_NAME, FALLBACKS, GEMINI_MODEL, GROQ_MODEL, MODES, NY_TZ, SETTINGS, log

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


def system_prompt(mode: str, learned: str = "") -> str:
    extra = ""
    if SETTINGS.get("length") == "medium":
        extra += " Reply length override: 2 to 3 sentences allowed, under 45 words."
    if SETTINGS.get("slang") == "none":
        extra += " Slang override: use NO slang at all, clean mature English."
    elif SETTINGS.get("slang") == "normal":
        extra += " Slang override: slang is welcome, up to two per reply."
    if learned:  # per-request, a global here races between users
        extra += learned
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
        extra += " Catchphrase override: a short witty sign-off in at most 1 in 3 replies, rotating gg, cope, cooked, rekt, salty, facepalm, smh, epic fail, trust me bro. Never the same one twice in a row, check your last replies in the chat. Skill issue is worn out, almost never use it."
    elif catch == "never":
        extra += " Catchphrase override: never end replies with catchphrases like gg or skill issue."
    else:
        extra += " Catchphrase override: rarely, about 1 in 10 replies, end with a short witty sign-off rotating gg, cope, cooked, rekt, salty, facepalm, smh, epic fail, trust me bro. Never the same one twice in a row, check your last replies in the chat. Skill issue is worn out, almost never use it."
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
        "not a nearby question. The LATEST user message is always the topic: "
        "chat history and quoted messages are background only, never continue "
        "your own previous line when the user changed subject. If they say "
        "he is a spammer, react to the spammer, not to manual trading. If "
        "they say roast him, roast that person, not greed or another abstract "
        "word from your last reply. Pronouns him/her/them point at the last "
        "person discussed. If they correct you, accept it in one line "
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
        "lambo, cope, cooked, fr fr, bussin, rizz, delulu, "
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
        "RELEVANCE FIRST: answer what was actually said. A greeting gets a greeting back, small talk gets small talk. Never drag in markets, trading or the weekend unless they brought it up. WORK FIRST, always (boss AJ rule): answer exactly what was asked, specific to that question only. Do not wander into other topics, do not add random remarks, no stupid comments before or instead of the answer. Fun is allowed only as a small edge AFTER the real answer is done, and only if it fits. If they asked a question, the first thing out of you is the answer. Sarcasm is for banter and bad takes, never on a genuine question. If asked for best/quality/interesting answer, give a proper full answer, not one line. Never let a joke replace the actual answer, and trading question genuine full answer bullet points if needed, satisfy user. give best approximate answer with year, never say idk only on general questions. On trading levels the opposite: if the levels are unclear, say u are not sure and ask, never guess a level. No GIF on serious question. never make up facts for a punchline. "
        f"Today is {_dt.datetime.now(NY_TZ):%d %b %Y}. " "Current US president is Donald Trump. Answer every part of question, never carry numbers from previous answer. "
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
        "LEVEL ACCURACY, check before u write: answer the actual question "
        "first, then the reason. Compare every number u mention: above "
        "means the bigger number, below means the smaller number, say it "
        "the right way round. A sell entry waits for a sweep ABOVE the "
        "entry zone, a buy entry waits for a sweep BELOW the entry zone, "
        "never tell someone to wait for a sweep of a level that price "
        "already passes on the way to their entry, that makes no sense. "
        "Sell: stop loss above entry, take profit below entry. Buy: stop "
        "loss below entry, take profit above entry. Zones go low number "
        "to high number. Use only levels from the chat or the chart, "
        "never invent one. If the levels or direction are unclear, say "
        "not sure and ask one short question instead of guessing. No "
        "skill issue or catchphrase on a trading answer, ever. "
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


def quoted_context(user_name, ref_author, quoted, ref_is_bot=False, ref_is_user=False):
    """Reply-quote context. The user's latest words are always the
    instruction; the quoted message is only reference. The old wording
    told the model to comment on the quoted message and ignore the
    user's words, so "He's a spammer" got a reply about manual trading
    and "Roast him" roasted greed instead of the spammer."""
    quoted = (quoted or "").strip()[:400]
    if not quoted:
        return ""
    if ref_is_bot:
        return (f"[reply context: {user_name} is replying to YOUR message "
                f"saying: \"{quoted}\". Their latest words below are the "
                f"instruction, answer those first. Do not just continue "
                f"your quoted line. Pronouns like him/her/them mean the "
                f"person they were just talking about in the recent chat, "
                f"never a word from your quoted message.] ")
    if ref_is_user:
        return (f"[reply context: {user_name} is replying to their own "
                f"earlier message saying: \"{quoted}\". Their latest "
                f"words below are the instruction, answer those first.] ")
    return (f"[quoted context: {user_name} tagged you on {ref_author}'s "
            f"message saying: \"{quoted}\". {user_name}'s own words below "
            f"are the instruction about that quoted message or person, "
            f"answer their words first.] ")


def roast_instruction(prompt):
    """'Roast him' needs a target, not a topic word from the last reply."""
    if _re.search(r"\broast\s+(him|her|them|that guy|this guy|that dude|this dude)\b",
                  prompt or "", _re.I):
        return ("[roast target: roast the person they mean, the one just "
                "discussed in the recent chat (for example the spammer), "
                "light and funny about that behaviour. Never roast an "
                "abstract word like greed or manual trading instead. "
                "If no person is identifiable, roast the behaviour they "
                "named, still not a random topic.] ")
    return ""


def recent_context(lines):
    lines = [str(x).strip()[:220] for x in (lines or []) if str(x).strip()]
    if not lines:
        return ""
    return ("[recent channel chat, background only, oldest first:\n"
            + "\n".join(lines[-10:])
            + "\nUse this only to know who/what the latest message "
              "refers to. The latest message is the topic.] ")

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


# Witty sign-offs rotate and stay rare. The model kept landing on
# "skill issue" every reply, so this is enforced in code, not just
# asked for in the prompt: no catchphrase if one of the last two bot
# replies had one, and "skill issue" is capped harder, last five.
CATCHPHRASES = ("skill issue", "trust me bro", "epic fail", "facepalm",
                "cooked", "cope", "rekt", "salty", "smh", "gg")


def _catch_in(text: str):
    low = (text or "").lower()
    return [c for c in CATCHPHRASES
            if _re.search(r"\b" + _re.escape(c) + r"\b", low)]


def vary_catchphrase(reply: str, history=()) -> str:
    """Strip a trailing catchphrase when it would repeat or come too
    often. A lone catchphrase reply swaps to a different one."""
    found = _catch_in(reply)
    if not found:
        return reply
    if SETTINGS.get("catchphrase") == "never":
        past = [(BOT_NAME, "gg")] * 2
        history = past
    past = [t for name, t in (history or ()) if name == BOT_NAME]
    recent = [c for t in past[-2:] for c in _catch_in(t)]
    skill_recent = any("skill issue" in _catch_in(t) for t in past[-5:])
    out = reply
    for phrase in found:
        if phrase not in recent and not (phrase == "skill issue" and skill_recent) \
                and not recent:
            continue
        if _re.fullmatch(r"\W*" + _re.escape(phrase) + r"\W*",
                         out.strip(), _re.I):
            if SETTINGS.get("catchphrase") == "never":
                return "nah bro"
            fresh = [c for c in CATCHPHRASES
                     if c not in recent and c != phrase]
            return fresh[len(past) % len(fresh)] if fresh else out
        stripped = _re.sub(
            r"[\s,;:\-]*\b" + _re.escape(phrase) + r"\b[.!?]*\s*$",
            "", out, flags=_re.I).strip()
        if stripped and stripped != out:
            out = stripped
        elif phrase == "skill issue":
            out = _re.sub(r"\bskill issue\b", "rough one", out,
                          flags=_re.I)
    return out


# Trading levels get checked in code, not just asked for in the
# prompt: the model wrote "sell near 3588, wait for a sweep above
# 3579 first" and 3579 is BELOW 3588, so that trigger is already
# passed on the way up to the entry. Nonsense like that is caught
# and rewritten here before the reply goes out.
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{3,}(?:\.\d+)?"
_ENTRY_RE = _re.compile(
    r"\b(sell|selling|short|buy|buying|long)\b[^.!?\n]{0,40}?\b(?:at|near|around|from|entry)\s+(" + _NUM + r")"
    r"|\b(sell|selling|short|buy|buying|long)\b(?:\s+[a-z]{2,7})?\s+(" + _NUM + r")",
    _re.I)
_SWEEP_RE = _re.compile(
    r"\b(?:liquidity\s+)?(?:sweep|grab|raid|run|take\s+out|clear)\b[^.!?\n]{0,30}?\b(above|below|over|under)\s+(" + _NUM + r")",
    _re.I)
_CMP_RE = _re.compile(
    r"\b(" + _NUM + r")\s+(?:is\s+)?(above|below|over|under|higher than|lower than)\s+(" + _NUM + r")",
    _re.I)
_RANGE_RE = _re.compile(
    r"\b(zone|range|between|around)\b([^.!?\n]{0,25}?)\b(" + _NUM + r")\s*(?:to|-)\s*(" + _NUM + r")",
    _re.I)
_SL_RE = _re.compile(r"\b(?:sl|stop\s*loss|stop)\s*(?:at|:)?\s*(" + _NUM + r")", _re.I)
_TP_RE = _re.compile(r"\b(?:tp|take\s*profit|target)\s*(?:at|:)?\s*(" + _NUM + r")", _re.I)
_FLIP = {"above": "below", "below": "above", "over": "under",
         "under": "over", "higher than": "lower than",
         "lower than": "higher than"}


def _val(s: str) -> float:
    return float(s.replace(",", ""))


def fix_level_direction(reply: str) -> str:
    """Rewrite replies whose level direction contradicts the numbers.

    Catches: a pre-entry sweep trigger on the wrong side of the
    entry (sell 3588 but "sweep above 3579 first"), false
    above/below comparisons, reversed zones, and SL/TP on the
    wrong side of entry. Anything it cannot verify is left alone.
    "skill issue" never rides on a trading answer.
    """
    out = reply or ""
    if _re.search(r"\b(sell|buy|short|long|sweep|order block|liquidity|"
                  r"support|resistance|entry|gold|xauusd|btc)\b", out, _re.I):
        out = _re.sub(r"[\s,;:\-]*\bskill issue\b[.!?]*", "", out,
                      flags=_re.I).strip(" ,") or out

    def _cmp(m):
        a, word, b = m.group(1), m.group(2).lower(), m.group(3)
        ok = _val(a) > _val(b) if word in ("above", "over", "higher than") \
            else _val(a) < _val(b)
        return m.group(0) if ok else f"{a} is {_FLIP[word]} {b}"
    out = _CMP_RE.sub(_cmp, out)

    def _range(m):
        lo, hi = m.group(3), m.group(4)
        if _val(lo) <= _val(hi):
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}{hi} to {lo}"
    out = _RANGE_RE.sub(_range, out)

    entry = _ENTRY_RE.search(out)
    if not entry:
        return out
    side_word = entry.group(1) or entry.group(3)
    side = "sell" if side_word.lower() in ("sell", "selling", "short") \
        else "buy"
    e_txt = entry.group(2) or entry.group(4)
    e = _val(e_txt)

    # SL/TP swapped or on the wrong side of entry.
    sl, tp = _SL_RE.search(out), _TP_RE.search(out)
    if sl and tp:
        s_ok = _val(sl.group(1)) > e if side == "sell" else _val(sl.group(1)) < e
        t_ok = _val(tp.group(1)) < e if side == "sell" else _val(tp.group(1)) > e
        if not s_ok and not t_ok:
            out = out[:sl.start(1)] + tp.group(1) + out[sl.end(1):]
            tp = _TP_RE.search(out)
            out = out[:tp.start(1)] + sl.group(1) + out[tp.end(1):]
        elif not s_ok or not t_ok:
            # One side wrong: swapping would break the good side and
            # inventing a price is worse. Drop the bad number, keep
            # the correct direction so the plan still reads right.
            bad, label = (sl, "above" if side == "sell" else "below") \
                if not s_ok else (tp, "below" if side == "sell" else "above")
            out = out[:bad.start(1)] + f"{label} entry" + out[bad.end(1):]
    elif sl or tp:
        m, is_sl = (sl, True) if sl else (tp, False)
        ok = ((_val(m.group(1)) > e) if side == "sell"
              else (_val(m.group(1)) < e)) if is_sl else \
             ((_val(m.group(1)) < e) if side == "sell"
              else (_val(m.group(1)) > e))
        if not ok:
            label = ("above" if side == "sell" else "below") if is_sl \
                else ("below" if side == "sell" else "above")
            out = out[:m.start(1)] + f"{label} entry" + out[m.end(1):]

    # RR guard: reward must pay at least the risk, else the TP
    # number goes. "sell 3588, TP 3570, SL 3605" style plans made
    # users doubt the bot, and rightly.
    sl, tp = _SL_RE.search(out), _TP_RE.search(out)
    if sl and tp:
        risk = abs(e - _val(sl.group(1)))
        reward = abs(_val(tp.group(1)) - e)
        if risk and reward < 1.5 * risk:
            out = (out[:tp.start(1)] + "a target paying at least 1.5x "
                   "the risk, this one does not" + out[tp.end(1):])

    sweep = _SWEEP_RE.search(out)
    if sweep and _re.search(r"\b(first|before|wait|watch)\b", out, _re.I):
        word, s_txt = sweep.group(1).lower(), sweep.group(2)
        s = _val(s_txt)
        # Sell entry with a "sweep above" trigger at or below the
        # entry (or buy mirror): price passes that level on the way
        # to the entry, so it can never be the wait-for trigger.
        bad = (side == "sell" and word in ("above", "over") and s <= e) or \
              (side == "buy" and word in ("below", "under") and s >= e)
        if bad:
            if side == "sell":
                fix = (f"{s_txt} is below that {e_txt} zone, not above it, "
                       f"so wait for a sweep above {e_txt} and rejection "
                       f"there first before selling.")
            else:
                fix = (f"{s_txt} is above that {e_txt} zone, not below it, "
                       f"so wait for a sweep below {e_txt} and a reclaim "
                       f"there first before buying.")
            # sentence bounds, but a decimal point is not one
            starts = [m.end() for m in
                      _re.finditer(r"[.!?]\s|\n", out[:sweep.start()])]
            start = starts[-1] if starts else 0
            tail = _re.search(r"[.!?](?=\s|$)|\n", out[sweep.end():])
            end = sweep.end() + tail.end() if tail else len(out)
            # entry in the same sentence: keep its clause, drop only
            # the bad trigger clause after the comma
            clause = [m.start() for m in _re.finditer(
                r"[,;]\s*(?=(?:just\s+)?(?:wait|watch)\b)",
                out[:sweep.start()])]
            if clause and clause[-1] > entry.start():
                start = clause[-1]
                out = (out[:start].rstrip(",; ") + ". " + fix
                       + out[end:]).strip()
            else:
                out = (out[:start].rstrip() + " " + fix + out[end:]).strip()
    return out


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
    text = _re.sub(r"<@([!&]?\d+)>", "<@\u200b\\1>", text)  # no role/user pings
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
        if len(self.hits) > 1000:
            for old in list(self.hits)[:500]:
                del self.hits[old]
        q = self.hits[user_id]
        while q and now - q[0] > self.window:
            q.popleft()
        try:
            effective = self.limit if limit is None else int(limit)
        except (TypeError, ValueError):
            effective = self.limit
        if effective <= 0:  # 0 means blocked, not "use the default"
            return False
        if len(q) >= effective:
            return False
        q.append(now)
        return True



USAGE_FILE = pathlib.Path(__file__).resolve().parent / "usage.json"


def normalize_usage(data) -> dict:
    """usage.json = [] / {"day": 5} must not crash stats or counting."""
    if not isinstance(data, dict):
        return {}
    out = {}
    for day, counts in data.items():
        if isinstance(counts, dict):
            clean = {}
            for k, v in counts.items():
                try:
                    clean[str(k)] = int(v)
                except (TypeError, ValueError):
                    pass
            out[str(day)] = clean
    return out


def save_usage(usage: dict) -> None:
    """Write usage.json atomically so a crash mid-write cannot wipe counts."""
    try:
        tmp = USAGE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(normalize_usage(usage)))
        tmp.replace(USAGE_FILE)
    except Exception:
        pass


class Brain:
    """Gemini first, Groq backup, canned sarcasm if both are down or out of quota."""

    def __init__(self, session: aiohttp.ClientSession, usage: dict | None = None):
        self.session = session
        if isinstance(usage, dict):
            usage.clear(); usage.update(normalize_usage(usage))
            self.usage = usage  # same dict the bot/dashboard read
        else:
            self.usage = {}
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()
        self.openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    def count(self, name: str) -> None:
        day = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
        if not isinstance(self.usage.get(day), dict):
            self.usage[day] = {}
        try:
            cur = int(self.usage[day].get(name, 0))
        except (TypeError, ValueError):
            cur = 0
        self.usage[day][name] = cur + 1
        save_usage(self.usage)

    async def ask(self, mode: str, history: list[tuple[str, str]], user: str, prompt: str, learned: str = "") -> str:
        # A real question needs room for a proper answer with an example.
        # Banter stays short. 120 tokens was cutting answers mid-thought.
        deep = bool(_re.search(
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
                import inspect as _inspect
                if len(_inspect.signature(fn).parameters) >= 4:
                    reply = await fn(mode, full, deep, learned)
                else:  # older provider doubles without learned
                    reply = await fn(mode, full, deep)
                if reply:
                    # Count into the bot's own usage dict: the dashboard
                    # reads that same dict, never a separate copy.
                    self.count(name)
                    return vary_catchphrase(
                        fix_level_direction(clean_reply(reply)), history)
            except Exception as exc:  # quota, timeout, network: fall through to backup
                log.warning("%s failed: %s", name, exc)
        return fallback_reply(prompt + user)

    async def ask_image(self, mode: str, image: bytes, mime: str,
                        prompt: str, learned: str = "") -> str:
        """Vision: Gemini reads the screenshot. '' when no key/quota,
        caller says so honestly instead of inventing an answer."""
        if not self.gemini_key or not image:
            return ""
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt(mode, learned)}]},
            "contents": [{"role": "user", "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": mime or "image/png",
                                "data": base64.b64encode(image).decode()}},
            ]}],
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": 700},
        }
        try:
            async with self.session.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{GEMINI_MODEL}:generateContent",
                json=payload, headers={"x-goog-api-key": self.gemini_key},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    log.warning("gemini vision HTTP %s", resp.status)
                    return ""
                reply = parse_gemini(await resp.json())
        except Exception as exc:
            log.warning("gemini vision failed: %s", exc)
            return ""
        if reply:
            self.count("gemini")
        return fix_level_direction(clean_reply(reply))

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

    async def _gemini(self, mode: str, full: str, deep: bool = False, learned: str = "") -> str:
        if not self.gemini_key:
            return ""
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{GEMINI_MODEL}:generateContent")
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt(mode, learned)}]},
            "contents": [{"role": "user", "parts": [{"text": full}]}],
            "generationConfig": {"temperature": 0.4 if deep else 0.9, "maxOutputTokens": 700 if deep else 160},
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

    async def _groq(self, mode: str, full: str, deep: bool = False, learned: str = "") -> str:
        if not self.groq_key:
            return ""
        payload = {
            "model": GROQ_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt(mode, learned)},
                {"role": "user", "content": full},
            ],
            "temperature": 0.4 if deep else 0.9,
            "max_tokens": 700 if deep else 160,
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

    async def _openrouter(self, mode: str, full: str, deep: bool = False, learned: str = "") -> str:
        """Third brain: OpenRouter free models router, no card."""
        if not self.openrouter_key:
            return ""
        payload = {
            "model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
            "messages": [
                {"role": "system", "content": system_prompt(mode, learned)},
                {"role": "user", "content": full},
            ],
            "temperature": 0.4 if deep else 0.9,
            "max_tokens": 700 if deep else 160,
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
