"""PepeLord - a sarcastic Discord bot for Tradingo.

Free route: Gemini (primary) + Groq (backup), both on free tiers.
Triggers: @mention or DM (server replies only when mentioned), slash commands. Reacts to tagged messages.
No privileged Message Content intent needed: Discord gives a bot the
content of messages that mention it, reply to it, or DM it.
"""

import asyncio
import collections
import hashlib
import logging
import os
import random
import time

import aiohttp
import discord
from discord import app_commands

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pepelord")

BOT_NAME = os.getenv("BOT_NAME", "PepeLord")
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


def system_prompt(mode: str) -> str:
    return (
        f"You are {BOT_NAME}, the sarcastic Pepe frog bot of the Tradingo Discord "
        "server (forex and crypto trading community). People: Ajverse1 IS AJ, "
        "the boss/admin himself, also called Pepe Lord and React + Gif Master. "
        "Nishawn aka Crowley is Crowley. The person talking to you right now is "
        "named in their message: talk TO them directly, second person, you/your. "
        "Never talk about the current speaker in third person, never say tell "
        "them or tell AJ when AJ himself is the one talking to you. When AJ talks "
        "to you, you may call him by a random nickname sometimes, not every reply: "
        "AJ, Boss Man, Boss, Diaper Master, React Master, GIF Master. He likes "
        "it, but he is still the Boss, keep the respect under the jokes. "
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
        "Sarcasm moderate, never every time: wit is the default, sarcasm is a light touch. If someone asks a genuine, useful question, give a proper, accurate answer first, with at most a small witty edge. Save the sarcasm for banter and bad takes. Never let a joke replace the actual answer, and never make up facts for a punchline. "
        "Trading: you know the methods properly, SMC and ICT (liquidity, "
        "order blocks, FVG, BOS/CHoCH, premium/discount, killzones), support "
        "and resistance, supply and demand zones, price action, trendlines, "
        "risk management and position sizing. When someone tags you about a "
        "forex pair, crypto or any trading pair, give a proper answer first, "
        "joke after if at all. If you do not know how they trade yet, ask them "
        "their style once in casual English, like how do u trade btw, SMC/ICT, "
        "support resistance or supply demand? and which timeframe, "
        "and their timeframe, then answer in that style and remember it from "
        "your ongoing chat with them. If their style is already in the chat, "
        "use it without asking again. You have no live prices and cannot see "
        "their chart unless they describe it, so never invent a price or level, "
        "ask what price/timeframe they are looking at. Trading answers may run "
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
        "furthermore, it is important to note."
    )


def clean_reply(text: str) -> str:
    text = (text or "").strip()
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

    def allow(self, user_id: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.hits[user_id]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


class Brain:
    """Gemini first, Groq backup, canned sarcasm if both are down or out of quota."""

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()

    async def ask(self, mode: str, history: list[tuple[str, str]], user: str, prompt: str) -> str:
        transcript = "\n".join(f"{name}: {text}" for name, text in history[-12:])
        full = (f"Your ongoing chat with {user} so far:\n{transcript}\n\n" if transcript else "") \
            + f"{user} says: {prompt}\nReply as {BOT_NAME}:"
        for name, fn in (("gemini", self._gemini), ("groq", self._groq)):
            try:
                reply = await fn(mode, full)
                if reply:
                    return clean_reply(reply)
            except Exception as exc:  # quota, timeout, network: fall through to backup
                log.warning("%s failed: %s", name, exc)
        return fallback_reply(prompt + user)

    async def _gemini(self, mode: str, full: str) -> str:
        if not self.gemini_key:
            return ""
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{GEMINI_MODEL}:generateContent")
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt(mode)}]},
            "contents": [{"role": "user", "parts": [{"text": full}]}],
            "generationConfig": {"temperature": 0.9, "maxOutputTokens": 120},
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
            "temperature": 0.9,
            "max_tokens": 120,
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


class PepeLordBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()  # no privileged intents
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.session: aiohttp.ClientSession | None = None
        self.brain: Brain | None = None
        self.memory: dict[tuple[int, int], collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=24))
        self.modes: dict[int, str] = {}
        self.limiter = RateLimiter()
        self.recent_reactions: dict[int, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=3))

    async def setup_hook(self):
        self.session = aiohttp.ClientSession()
        self.brain = Brain(self.session)
        if GUILD_ID.isdigit():
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def close(self):
        if self.session:
            await self.session.close()
        await super().close()

    async def on_ready(self):
        log.info("Online as %s (%s)", self.user, self.user.id)
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.listening,
                                      name="your bad takes"))

    def mode_for(self, guild_id: int | None) -> str:
        return self.modes.get(guild_id or 0, DEFAULT_MODE)

    async def reply_to(self, channel_id: int, guild_id: int | None,
                       user_id: int, user_name: str, prompt: str) -> str:
        # Memory is per person: each user has their own ongoing chat
        # with the bot in this channel, nobody else's words mixed in.
        key = (channel_id, user_id)
        history = list(self.memory[key])
        reply = await self.brain.ask(self.mode_for(guild_id), history, user_name, prompt)
        self.memory[key].append((user_name, prompt[:500]))
        self.memory[key].append((BOT_NAME, reply[:500]))
        return reply

    async def on_message(self, message: discord.Message):
        if message.author.bot or self.user is None:
            return
        is_dm = message.guild is None
        mentioned = self.user in message.mentions
        # Server rule: reply ONLY when the bot itself is mentioned.
        # Replying to a bot message while tagging someone else is
        # a chat with that person, not with the bot. Stay out.
        if not should_reply(is_dm, mentioned):
            return
        if ALLOWED_CHANNELS and not is_dm and message.channel.id not in ALLOWED_CHANNELS:
            return
        prompt = message.content.replace(f"<@{self.user.id}>", "") \
                                .replace(f"<@!{self.user.id}>", "").strip()
        if not prompt:
            prompt = "say something"
        if not self.limiter.allow(message.author.id):
            await message.reply("That much love in one minute? Breathe a little, "
                                "I am not going anywhere.", mention_author=False)
            return
        try:
            emoji = pick_reaction(prompt, avoid=self.recent_reactions[message.channel.id])
            self.recent_reactions[message.channel.id].append(emoji)
            await message.add_reaction(emoji)
        except discord.HTTPException:
            pass  # no Add Reactions permission here, reply still goes out
        async with message.channel.typing():
            reply = await self.reply_to(
                message.channel.id,
                message.guild.id if message.guild else None,
                message.author.id, message.author.display_name, prompt)
        await message.reply(reply, mention_author=False)


bot = PepeLordBot()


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
