"""PepeLord - a sarcastic Discord bot for Tradingo.

Free route: Gemini (primary) + Groq (backup), both on free tiers.
Triggers: @mention, reply to the bot, DM, or slash commands.
No privileged Message Content intent needed: Discord gives a bot the
content of messages that mention it, reply to it, or DM it.
"""

import asyncio
import collections
import hashlib
import logging
import os
import time

import aiohttp
import discord
from discord import app_commands

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pepelord")

BOT_NAME = os.getenv("BOT_NAME", "PepeLord")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
DEFAULT_MODE = os.getenv("SARCASM_MODE", "full")  # halka | full | savage
ALLOWED_CHANNELS = {
    int(x) for x in os.getenv("ALLOWED_CHANNEL_IDS", "").split(",") if x.strip().isdigit()
}
GUILD_ID = os.getenv("GUILD_ID", "").strip()

MODES = {
    "halka": "Light teasing. Friendly taana, like a dost pulling a leg.",
    "full": "Full sarcasm. Every reply lands a taana first, then the actual point.",
    "savage": "Savage roast mode. Brutal about the argument, never about the person, "
              "never gali, never personal or sensitive topics.",
}

FALLBACKS = [
    "Wah, mera dimag v ajj chhutti te aa. Thodi der baad fir try kro, genius.",
    "Quota khatam, sarcasm v ration te aa gaya. Kal fir aana, odo tak khud soch lo.",
    "Server ne jawab den to mana kr ditta. Main v hairaan aa, tusi v ho jao.",
    "Eh sawal inna vadda c ki mere free wale dimag ne hath khade kr ditte.",
]


def system_prompt(mode: str) -> str:
    return (
        f"You are {BOT_NAME}, the sarcastic Pepe frog bot of the Tradingo Discord "
        "server (forex and crypto trading community, boss is AJ). "
        f"Sarcasm mode: {MODES.get(mode, MODES['full'])} "
        "Rules: reply in the same language and script the user wrote in "
        "(Roman Punjabi gets Roman Punjabi, Hinglish gets Hinglish, English gets English). "
        "Keep it short, 1 to 3 lines, unless they ask for detail. "
        "Sarcasm first, then a genuinely useful point, never only roast. "
        "On trading questions be sarcastic about the plan but clear about risk, "
        "and never promise profit or give a sure-shot call. "
        "No abuse, no slurs, no harassment, nothing about anyone's family, health, "
        "religion, caste or looks. If someone is genuinely upset, drop the sarcasm "
        "and be decent. Never say you are ChatGPT or an AI model unless asked directly. "
        "No em dashes. Do not start every reply the same way."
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
        full = (f"Recent chat in this channel:\n{transcript}\n\n" if transcript else "") \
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
            "generationConfig": {"temperature": 0.9, "maxOutputTokens": 350},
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
            "max_tokens": 350,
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


class PepeLordBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()  # no privileged intents
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.session: aiohttp.ClientSession | None = None
        self.brain: Brain | None = None
        self.memory: dict[int, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=24))
        self.modes: dict[int, str] = {}
        self.limiter = RateLimiter()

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
                                      name="tuhade taane"))

    def mode_for(self, guild_id: int | None) -> str:
        return self.modes.get(guild_id or 0, DEFAULT_MODE)

    async def reply_to(self, channel_id: int, guild_id: int | None,
                       user_name: str, prompt: str) -> str:
        history = list(self.memory[channel_id])
        reply = await self.brain.ask(self.mode_for(guild_id), history, user_name, prompt)
        self.memory[channel_id].append((user_name, prompt[:500]))
        self.memory[channel_id].append((BOT_NAME, reply[:500]))
        return reply

    async def on_message(self, message: discord.Message):
        if message.author.bot or self.user is None:
            return
        is_dm = message.guild is None
        mentioned = self.user in message.mentions
        replied_to_me = False
        ref = message.reference
        if ref and isinstance(ref.resolved, discord.Message):
            replied_to_me = ref.resolved.author.id == self.user.id
        if not (is_dm or mentioned or replied_to_me):
            return
        if ALLOWED_CHANNELS and not is_dm and message.channel.id not in ALLOWED_CHANNELS:
            return
        prompt = message.content.replace(f"<@{self.user.id}>", "") \
                                .replace(f"<@!{self.user.id}>", "").strip()
        if not prompt:
            prompt = "kuch kehna c?"
        if not self.limiter.allow(message.author.id):
            await message.reply("Ik minute ch inna pyaar? Thoda saah le lo, "
                                "main kite ni ja reha.", mention_author=False)
            return
        async with message.channel.typing():
            reply = await self.reply_to(
                message.channel.id,
                message.guild.id if message.guild else None,
                message.author.display_name, prompt)
        await message.reply(reply, mention_author=False)


bot = PepeLordBot()


@bot.tree.command(name="taana", description="PepeLord nu kuch pucho, sarcastic jawab milega")
@app_commands.describe(sawal="Ki puchna aa?")
async def taana(interaction: discord.Interaction, sawal: str):
    if not bot.limiter.allow(interaction.user.id):
        await interaction.response.send_message(
            "Ik minute ch inna pyaar? Thoda saah le lo.", ephemeral=True)
        return
    await interaction.response.defer()
    reply = await bot.reply_to(interaction.channel_id,
                               interaction.guild_id,
                               interaction.user.display_name, sawal)
    await interaction.followup.send(f"**{interaction.user.display_name}:** {sawal}\n{reply}")


@bot.tree.command(name="roast", description="Kise nu sarcastic roast kro")
@app_commands.describe(bandaa="Kinnu roast krna aa?", gal="Kehdi gal te? (optional)")
async def roast(interaction: discord.Interaction, bandaa: discord.Member, gal: str = ""):
    if bandaa.bot:
        await interaction.response.send_message(
            "Bot nu roast krke ki milega, ohde kol dil hi ni.", ephemeral=True)
        return
    if not bot.limiter.allow(interaction.user.id):
        await interaction.response.send_message(
            "Ik minute ch inna pyaar? Thoda saah le lo.", ephemeral=True)
        return
    await interaction.response.defer()
    prompt = f"Roast {bandaa.display_name}" + (f" about this: {gal}" if gal else
                                                ", halka jeha, dostana roast.")
    reply = await bot.reply_to(interaction.channel_id, interaction.guild_id,
                               interaction.user.display_name, prompt)
    await interaction.followup.send(f"{bandaa.mention} {reply}")


@bot.tree.command(name="reset", description="Is channel di bot wali yaad saaf kro")
async def reset(interaction: discord.Interaction):
    bot.memory.pop(interaction.channel_id, None)
    await interaction.response.send_message(
        "Yaad saaf. Hun mainu kuch yaad ni, tusi v puraniya gallan bhul jao.",
        ephemeral=True)


@bot.tree.command(name="mode", description="Sarcasm level set kro (sirf admin)")
@app_commands.describe(level="halka, full ja savage")
@app_commands.choices(level=[
    app_commands.Choice(name="halka", value="halka"),
    app_commands.Choice(name="full", value="full"),
    app_commands.Choice(name="savage", value="savage"),
])
@app_commands.default_permissions(administrator=True)
async def mode(interaction: discord.Interaction, level: app_commands.Choice[str]):
    bot.modes[interaction.guild_id or 0] = level.value
    await interaction.response.send_message(
        f"Sarcasm level hun **{level.value}** aa. Hun jo houga, tuhadi marzi naal houga.")


@bot.tree.command(name="ping", description="Bot zinda aa ja ni, check kro")
async def ping(interaction: discord.Interaction):
    brain = bot.brain
    status = (f"Gemini {'set' if brain and brain.gemini_key else 'missing'}, "
              f"Groq {'set' if brain and brain.groq_key else 'missing'}")
    await interaction.response.send_message(
        f"Zinda aa, {round(bot.latency * 1000)}ms. Dimag: {status}.", ephemeral=True)


def main():
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN set ni aa. .env ja host de env vars ch pao.")
    bot.run(token)


if __name__ == "__main__":
    main()
