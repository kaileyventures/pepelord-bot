<p align="center">
  <img src="assets/banner.jpg" alt="PepeLord, Tradingo Discord bot" width="100%">
</p>

<h1 align="center">PepeLord 🐸</h1>

<p align="center">
  <b>The sarcastic frog of the Tradingo Discord server.</b><br>
  You ask dumb stuff, he roasts you, then he actually answers. In that order.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/discord.py-2.x-5865F2?style=flat-square&logo=discord&logoColor=white" alt="discord.py">
  <img src="https://img.shields.io/badge/brain-Gemini%20%2B%20Groq-00C853?style=flat-square" alt="Gemini plus Groq">
  <img src="https://img.shields.io/badge/hosting-100%25%20free-FFC107?style=flat-square" alt="Free hosting">
  <img src="https://img.shields.io/badge/card-not%20required-e91e63?style=flat-square" alt="No card required">
</p>

---

## What is this?

PepeLord is a Discord bot built for **Tradingo**, a forex and crypto trading community. Mention him or DM him and he fires back. No mention, no reply, he stays out of other people's chats with a witty, sarcastic reply in casual chat English. Millennial slang included, book language banned.

> **You:** @PepeLord hey, is BTC going up or down today, tell me straight
>
> **PepeLord:** Oh wow, let me just grab my crystal ball and consult the magic 8-ball for your lazy ass, fr fr.
> btc is testing key resistance right now, so manage your risk tight cause it could violently reject or squeeze the shorts, trust me bro.

Sarcasm first, useful point second. He roasts the plan, never the person, and he never promises profit or gives a sure-shot call. If someone is genuinely upset, he drops the act and behaves like a decent frog.

## Features

| Feature | What it does |
|---|---|
| 🎯 **Mention or DM only** | He replies only when mentioned himself, never barges into chats between others |
| 🧠 **Two brains** | Gemini free tier first, Groq free tier as backup |
| 🛟 **Never silent** | Both providers down or out of quota? Canned sarcastic fallback replies keep him alive |
| 😂 **Reactions** | Tags him and he reacts to your message too, funny gets 😂, a trade gets 📈, rekt gets 💀 |
| 🎚️ **Sarcasm levels** | `mild`, `full` and `savage`, switchable by admins |
| 💬 **Per-person memory** | Remembers his ongoing chat with each person separately, so conversations continue where they left off |
| 🚦 **Rate limit** | 6 requests per minute per user, spam gets roasted, not answered |
| 🔒 **No privileged intents** | No Message Content intent, he only sees mentions, replies and DMs |
| 🎛️ **Admin dashboard** | Web controls for sarcasm level, pause, reactions, charts and rate limit |
| 📈 **Live charts** | Full HD candlestick charts on command, clean by default, indicators only when asked |
| 💸 **Totally free** | Free host, free LLM tiers, no credit card, not a single paisa |

## Commands

| Command | What happens |
|---|---|
| `/chart symbol [options]` | Live full HD chart, see Charts below |
| `/ask question` | Ask PepeLord anything, get a sarcastic answer |
| `/roast member [topic]` | Roast someone, sarcastically |
| `/mode level` | Set sarcasm level: `mild`, `full` or `savage` (admin only) |
| `/reset` | Clear the bot memory for this channel |
| `/ping` | Check if he is alive and which brains are set |

Or skip commands entirely and just mention him like a normal person. He prefers that, honestly.

## Charts

Ask by slash command or just tag him:

```text
/chart gold 1h
@PepeLord chart gold 1h nv w
@PepeLord chart BTC 15m v r
```

Default chart is clean candles, no indicator. Short flags in a tagged request:

| Flag | Meaning | Flag | Meaning |
|---|---|---|---|
| `nv` | no volume | `v` | volume on |
| `w` | wide chart, more history | `r` | RSI on |
| `e` | EMA on | `nr` | no RSI |
| `l` | light mode | `ng` | no grid |

<details>
<summary>Full chart options</summary>

| Option | Choices |
|---|---|
| Symbol | `gold`, `silver`, `oil`, `BTC`, `ETH`, `SOL`, any USDT coin, forex pairs like `EURUSD`, `NAS100`, `US30`, `SPX`, `DXY` |
| Timeframe | `1m` `5m` `15m` `30m` `1h` `4h` `1d` `1w` |
| Indicator | none (default), EMA, RSI, volume, Bollinger, MACD, and combos |
| Style | dark (default) or light |
| Kind | candles (default) or line |
| Candles | 50, 90 (default), 150, 200 |
| Grid | on (default) or off |

Charts are 1920x1080 PNG, wide flag makes 2560x1080. Forex and metals use live spot data from TwelveData with Yahoo as fallback, indices use spot index data, crypto uses KuCoin. No futures prices.

</details>

## How it stays free and online

```text
Discord mention / DM / slash command
                │
                ▼
        PepeLord (bot.py)
                │
      ┌─────────┴─────────┐
      ▼                   ▼
 Gemini free tier    Groq free tier
   (primary)           (backup)
      └─────────┬─────────┘
                ▼
     both down? canned sarcasm
```

- **Host:** [SillyDev](https://sillydev.co.uk/discord-bot-hosting) free Python bot hosting, 256 MB, no card, no renewals, crash auto-restart. Railway free is the standby route if the host ever dies. Never run both hosts on the same token, replies will duplicate.
- **Brain 1:** Gemini Flash-Lite free tier via Google AI Studio.
- **Brain 2:** Groq free tier, kicks in automatically when Gemini fails or runs out of quota.
- **Fallback:** built-in sarcastic one-liners, so the bot answers even when both providers are down.

No free setup can promise literally zero downtime, anyone saying that is selling something. This setup just removes every single point of failure that can be removed for free.

## Setup your own

1. **Discord app:** create an application and bot at the [Discord Developer Portal](https://discord.com/developers/applications). Leave privileged intents off. Invite it with scopes `bot` + `applications.commands` and permissions Send Messages, Read Message History, Add Reactions, Use Slash Commands.
2. **Gemini key:** create a free API key in [Google AI Studio](https://aistudio.google.com/api-keys).
3. **Groq key:** create a free API key in [GroqCloud](https://console.groq.com/keys). Optional, but recommended as backup.
4. **Host:** create a free Python server on SillyDev, deploy this repo, set the start file to `run.py` (it loads the host `.env` file, then starts `bot.py`).
5. **Variables:** set these in the host panel, never commit real values:

   | Variable | Required | Notes |
   |---|---|---|
   | `DISCORD_TOKEN` | ✅ | Your bot token |
   | `GEMINI_API_KEY` | ✅ | Primary brain |
   | `GROQ_API_KEY` | Recommended | Backup brain |
   | `TWELVEDATA_API_KEY` | Recommended | Live spot forex/metals chart data, Yahoo fallback without it |
   | `DASHBOARD_PASSWORD` | Recommended | Admin dashboard login password |
   | `BOT_NAME` | Optional | Defaults to `PepeLord` |
   | `SARCASM_MODE` | Optional | `mild`, `full` (default) or `savage` |
   | `GUILD_ID` | Optional | Slash commands appear instantly in that server |
   | `ALLOWED_CHANNEL_IDS` | Optional | Comma separated, bot only replies in these channels |
   | `GEMINI_MODEL` | Optional | Override if the free model name changes |
   | `GROQ_MODEL` | Optional | Override if the free model name changes |

6. Start the server and look for `Online as PepeLord` in the console. Then go get roasted.

### Run locally

```bash
pip install -r requirements.txt
# set the variables above in your environment, then:
python bot.py
```

### Tests

```bash
python -m unittest test_bot
```

## Project layout

```text
pepelord-bot/
├── assets/
│   ├── banner.jpg      # the frog himself
│   ├── avatar.jpg      # bot display picture
│   ├── wordmark-*.png  # Tradingo x PepeLord chart logo
│   └── fonts/Inter.ttf # chart font
├── bot.py              # the bot
├── dashboard.py        # admin web dashboard
├── run.py              # loads host .env, then starts bot.py
├── test_bot.py         # unit tests
├── requirements.txt
├── Procfile
└── .env.example        # variable names, no real values
```

## Rules he lives by

- English only, casual chat style, witty. Never book language, never an essay.
- Millennial slang freely: lol, lmao, epic fail, noob, pwned, facepalm, smh, gg, salty, yolo, fomo, hodl, rekt, buy the dip, lambo, cope, skill issue, cooked, fr fr, bussin, rizz, delulu, aura, sigma.
- No abuse, no slurs, no harassment, nothing about family, health, religion, caste or looks.
- Trading questions get sarcasm about the plan and a clear word on risk. Never a profit promise.

---

<p align="center">
  Built for Tradingo. Developed by <a href="https://yallahhabibi.is-a.dev/">Yallah Habibi</a> 🐸
</p>
