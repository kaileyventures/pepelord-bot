# PepeLord - Tradingo sarcastic Discord bot

Sarcastic replies on @mention, reply to the bot, DM, and slash commands
(`/ask`, `/roast`, `/reset`, `/mode`, `/ping`).
Always replies in English, the server language.
Channel memory of the last few interactions, so roasts can use context.

## Free route, no card, no paisa

- Brain 1: Google Gemini API free tier (key from Google AI Studio).
- Brain 2: Groq free plan (key from GroqCloud console), automatic backup
  when Gemini is out of quota or down.
- If both are down, the bot still replies with a canned sarcastic line
  instead of going silent.
- Host 1: SillyDev free bot hosting, 256 MB, no card, no renewals,
  no sleep. https://sillydev.co.uk/discord-bot-hosting
- Host 2 (standby, only if host 1 dies): Railway free plan, no card.
  Do not run both hosts at the same time with the same token, replies
  will come twice.

Honest limit: no free host and no free LLM can promise never down.
This setup removes every single point of failure we control: two brains,
auto restart on the host, a standby host with the same code, and a
fallback reply. Quota exhaustion makes replies canned for that day,
the bot itself stays online.

## Setup

1. Discord app: https://discord.com/developers/applications
   New Application, name it PepeLord. Bot tab, Add Bot, copy the token.
   No privileged intents needed. OAuth2 URL Generator: scopes `bot` and
   `applications.commands`, permissions: Send Messages, Read Message
   History, Use Slash Commands. Open the URL, add it to your server.
2. Gemini key: Google AI Studio, Get API key. Check the exact free
   model name on your rate limit page, set GEMINI_MODEL if it differs.
3. Groq key: GroqCloud console, API Keys. Check your limits page for
   the free model name, set GROQ_MODEL if it differs.
4. Host: create the free server on SillyDev (Python), upload bot.py, run.py and
   requirements.txt, set the environment variables from .env.example in
   the panel, start file: `run.py` (loads the host .env file, then starts bot.py).
5. Test in your server: mention the bot, reply to it, try /ask,
   /roast, /ping. /ping shows whether both brains are set.

Never paste the Discord token or API keys in chat or commit them.
Environment variables only. If a token leaks, reset it in the
Developer Portal straight away.

## Run tests

    pip install -r requirements.txt
    python -m unittest test_bot -v
