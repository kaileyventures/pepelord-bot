# Changelog

## 2027-01-01
### Fixed
- Reply context: the user's latest words are the instruction again, quoted messages are only reference. Before this, replying to the bot with "He's a spammer" got a reply about manual trading and "Roast him" roasted greed, because the quoted bot message was treated as the topic and per-person memory had no idea who "him" was. Recent channel chat now goes in as background so pronouns resolve to the last person discussed, and roast him/her/them roasts that person, never an abstract word from the bot's last reply

## 2026-12-31
### Fixed
- Serious trade answers now written by code, not the model: verdict, zone, entry, SL, TP, RR and TP logic come straight from the plan maths, so no invented FVG/liquidity/ICT stories
- TP logic honesty and chart label mess: plan context now states the real logic (zone is recent swing high/low area, SL beyond it, TP is range midpoint, not FVG/order block/liquidity) and the actual chart timeframe, so the bot stops inventing ICT reasons; plan/user-level labels on the chart stagger instead of overlapping
- Duplicate replies after Altare zero-downtime deploy: the old bot process stayed alive beside the new one and held the dashboard port, so host switch hit old code and errored. Startup now kills any other bot.py/run.py process (never its own parent chain, the first version killed the supervisor and the app exited 143) and dashboard start retries while the port frees
### Added
- Purge (admins only): tag `purge 15` or `/purge 15` deletes the last 15 messages in the channel, anyone's, max 100, `purge 15 @user` only that user; pinned messages stay, messages older than 14 days are skipped and reported, the confirmation note deletes itself after 5 seconds
### Fixed
- Serious trading follow-ups no longer mix numbers up: "analyze it fast" / "draw me sell areas" reuse the last pair with a fresh live price and chart, zone/entry/SL/TP are calculated in code from real candles (sell entry at zone top, buy at zone bottom, RR at least 1:1.5 or the bot says no clean trade and waits), the model must use those exact numbers, plan lines are drawn on the chart, a level the user names ("gold 3588 sells bn rea?") is marked YOUR LEVEL on the live chart and the verdict answers that exact level first from the fresh chart, Hinglish sell/buy phrasing routes to analysis not chart-only, decimal levels (EURUSD 1.0850) mark too and the chart range expands so the level line is visible, level above/below live price is stated from code, and a reply whose TP pays under 1.5x the risk has that TP stripped in code
### Removed
- Whale Alert removed: BTC big-move posts in crypto chat were spamming, the loop, settings, help and docs entries are gone

## 2026-12-30
### Improved
- News channel posts major trading news only: rate decisions, CPI/NFP/GDP, crashes, ETF rulings, big hacks, tariffs and war shocks pass; price predictions, technical analysis, analyst opinions, meme/NFT/airdrop filler and routine forex articles are blocked, the same story from two feeds posts once, stale items never post, max 3 per 5 minutes
- Session start is one Minimal Premium embed in forex-chat (Asia violet, London green, New York amber: SESSION OPEN, Markets / Focus / Next Session columns), the 3 charts with the same caption every session are gone
- Heatmap ordering is best first now: BTCUSDT always top, ETHUSDT second, then each coin by USD 24h volume, quote variants after, stablecoin pairs last; forex puts gold and the majors first, then crosses, then the rest A-Z
- Heatmap now covers every pair with pages (48 tiles per page): forex/metal list comes live from OANDA account instruments, crypto list from Binance exchangeInfo with only TRADING spot pairs, so delisted pairs are removed automatically within a minute. Tag `heatmap crypto 3` or `/heatmap crypto 3` for later pages; forex candles are fetched only for the page shown
- Heatmap data: forex and gold from OANDA, BTC from Binance, Yahoo only as a fallback and the image labels the actual feed per tile, so it never claims OANDA/Binance when fallback data was used. OANDA token stays in server env only
- Dashboard host section redesigned as one tiny row: small SillyDev/Altare pill and small switch button on desktop, mobile hides the label and stretches the pill with a proper tap target; pill colours unchanged
### Fixed
- Host switch no longer lands on stale dashboard settings: the switch now pushes settings to the other host and verifies the exact revision and settings hash came back before stopping the current host, retrying while the other host boots; if sync never lands it stops the other host and stays put instead of switching onto old settings. Settings carry a revision counter so a stale host or delayed push can never overwrite newer settings, a starting host pulls newer settings from the other host, settings.json saves atomically, an unset/unknown HOST_NAME blocks the switch instead of guessing, and price alerts, scheduled posts, whale settings and fib levels now actually save and sync
- Chart grid covers the whole plot now: vertical grid lines continue past the last candle to the price axis at the time-tick spacing, with a plot border, instead of stopping at the last candle and leaving the right side blank; the axis label behind the last-price tag no longer shows through
- Catchphrases rotate and stay rare: `skill issue` no longer ends every reply. Prompt pool widened and frequency cut (sometimes is about 1 in 10, often at most 1 in 3), plus a code guard strips a trailing catchphrase if either of the last two replies had one and caps `skill issue` over the last five, so the same line never repeats back to back
- Trading questions answer first: `can we sell gold from 3588`, `gold buy or sell?` and `EURUSD setup?` no longer get a chart-only reply just because a pair was named. The bot answers with the live price in context and attaches the chart after the answer; chart-only replies are only for actual chart asks (`chart gold 1h`, `eu 15m`), and a sentence naming a pair goes to the brain
- Chart Roast and Screenshot to Chart no longer need an upload: reply to any chart and tag `roast this chart` / `live chart`, or right-click / long-press the chart > Apps > Roast this chart / Live chart from this. `/chartroast` and `/screenshotchart` image is optional now, skipped image uses the latest chart in the channel (Discord slash commands carry no reply reference, so the reply says which chart was picked), embed images work too
### Added
- Chart Roast: attach a chart screenshot and tag the bot `roast this chart` or `/chartroast`, setup gets roasted then analysed (structure, level, confirm/invalidate, risk), vision brain reads the real image
- Screenshot to Chart (`live chart`, `/screenshotchart`): symbol and timeframe read off a screenshot, live chart of the same pair sent back, unreadable screenshots ask instead of guessing
- BTC Prediction Game (`start prediction 15`, `predict up/down`, `prediction leaderboard`, `/predict`): timed up/down rounds, +10 points for a right call, persistent leaderboard
- Whale Alert: BTC move of 1%+ in 15 min posts once in the crypto chat channel (`899530443064479794`, `whale_channel` default) with a 30 min cooldown, threshold and window are settings
- Session Timer: ICT killzone starts post on weekdays in New York time, `killzone` or `/sessions` shows the next one
- Deez Replies: saying `deez` anywhere gets a proactive random witty roast from 100 lines, no mention needed, never the same line twice in a row in a channel (`deez_replies` setting, on by default)

## 2026-12-28
### Improved
- Killzones popup simple, one killzone at a time, all editable
- Dashboard groups as separate cards with proper space, like Status
- Dashboard group headings separated with clear space
- ICT settings inside Charts, separate ICT tab removed
- New BOS-OB chart indicator, BOS and CHoCH breaks with OB and BB zones
- Fib levels open as a tick list, numbers editable and your own level can be added
- ICT has its own dashboard section now, fib levels, zones and killzones together
- Default indicator is now a searchable modern dropdown with every bot indicator and combo
- Indicators can be turned on and off in the dropdown, multiple at once
### Fixed
- Killzone tab shows saved name, top buttons separated
- ICT zone preview updates live with background, border and text opacity sliders
- ICT zones popup is simple now, one colour tap sets background, outline and text
- Whole dashboard is more compact, less empty space in cards and rows
- Dashboard pill buttons are smaller now
- ICT zones Save now saves every zone in one go and syncs once
- Killzone and ICT popups now reopen with the saved settings, unticked Show stays unticked
- Killzones Save all now saves every killzone in one go and syncs once, instead of five separate saves racing each other
- Market sessions now line sits on top of the session bars
- Dashboard pill buttons: long labels like Sometimes and Balanced now fit inside the green pill, every option the same width
### Added
- ICT zones fully editable in a dashboard popup: background, outline and text colour, each opacity, text size, show/hide, extend candles, max zones, labels on/off, Reset. Modern dropdown and thin scrollbar; slider and tick box kept original
- Killzone box only as tall as the session high to low, H/L dashed lines marked, zones lighter and capped
- ICT killzones fully editable in a dashboard popup: name, New York time, colour picker (presets, square, hue slider, hex), opacity, show/hide, tint opacity, names on/off, Reset and trade-only buttons
- Price alerts: tag the bot, get a DM when price hits
- Scheduled posts: Asia, London and New York open post their relevant pairs on weekdays
- Best indicators only: VWAP, Supertrend, Stochastic, auto-Fibonacci with dashboard-editable levels, ICT indicator (zigzag HH/LL/HL/LH, BOS, order blocks, breaker blocks, valid FVG, killzones)
- Any custom timeframe you type (17m, 90m, 5h) charts exactly that timeframe
- README How to use section: charts, indicators, grid, compare, alerts, news, all with examples
- Compare chart (dxy vs eurusd) and 2x2 grid chart, one symbol across timeframes too, bare 15 means 15m in a grid, grid text not squeezed, grid clean no OHLC repeat, up to 6 charts
### Improved
- README and roadmap brought up to date with the modular code and current data feeds
- Deep audit fixes: brain question mode per request, env example complete, Procfile run.py, dead code and duplicate font removed, memory caps, dashboard tests
- Modular code: config, symbols, charts, brain, learn, news modules, bot.py is Discord only
- Proper answers: questions get room, examples, bullets kept, accuracy over banter
- Personal assistant learning: corrections become lessons never repeated, personal facts remembered
- Pair shorthand charts the real pair: EU, GU, UJ, GJ and every other combo

## 2026-12-27
### Added
- Auto news in #news- with real images
- High impact USD/EUR/GBP alerts in forex-chat, 30 min before and result after
- Bottom watermark with opacity slider and live preview
- Market closed red dot, green dot when open
- Chart controls: logo, session shading, size, caption %, cooldown, news marker
- Admin names control in dashboard
- Settings sync between both hosts
### Improved
- Modular code: config, symbols, charts, brain, learn, news modules, bot.py is Discord only
- Proper answers: questions get room, examples, bullets kept, accuracy over banter
- Personal assistant learning: corrections become lessons never repeated, personal facts remembered
- Pair shorthand charts the real pair: EU, GU, UJ, GJ and every other combo
- Nav elastic bounce back, lag fixes stay
- Smarter typo catch: guldd with a timeframe charts XAUUSD, timeframe-only reply reuses last symbol
- Dashboard buttery: no page rebuild per tap or search key, nav blur and layout work cut
- Hammered letters count too (golddd), chart still sent when market is closed
- Typo in a pair name gets caught, correct broker pair charted with one light line
- Every option switch slides one pill smoothly, no jump
- Every button is a pill now, one shape across the dashboard
- Session redesign: host card with plain switch button, danger zone collapsed
- Dashboard tidy: one Off/On order, pause in one place, filler lines removed, charts grouped
- Quick actions: pause is a switch, refresh button removed, test brains beside its label
- Usage Bars/Line/Area green pill slides smoothly between options
- Status is separate cards now: Bot health, Market sessions, Brain quota, Usage, Quick actions, each with its own heading
- Sessions are a New York day timeline now, now marker and next session line below
- Market clock follows New York winter/summer time on its own, Christmas and New Year closed
- Session cards: New York time card dropped, only the three sessions
- Status stats are one scoreboard strip now, remembered chats tile dropped
- Brain quota section: main brain big, backup brains small below
- Dashboard cleanup: smaller header, green online dot, grouped Personality and Behaviour controls, Save buttons marked, nav look settings closed by default, danger zone separated
### Fixed
- Deep audit fixes: brain question mode per request, env example complete, Procfile run.py, dead code and duplicate font removed, memory caps, dashboard tests
- Chart title shows the broker pair name (XAUUSD), not the typed alias (xau/gold)
- Host switch finishes inside the button, no reload into the plain switching page
- Brain test pings count toward quota, usage counts sync between hosts and save atomically
- Brain quota counts again after the first reply or chart, the shared count book was splitting in two
- Usage bars stay a sane width in the first days instead of one giant block
- Crypto charts showed Market closed on weekends: only five big coins were exempt, now every USDT pair is, crypto is 24/7
- Tiny prices like PEPE showed as 3.81e-06, now written out in full
- Brain quota stayed at 0: replies counted into a file the dashboard never read, and the next stats save wiped it. Now counted in the shared usage the dashboard shows
- Stale sarcasm mode test, all 12 tests pass again
- Chart not showing for simple requests like eurusd 30m
- Watermark and font missing on Altare
- Saved admin names disappearing after restart
- Clean black-white watermark, no background box

## 2026-12-26
### Added
- Dual host SillyDev + Altare, one-click switch, one dashboard link
- /help and /heatmap
- Dashboard nav styles glass, liquid, bubble
### Fixed
- GIF repeats, relevance of replies, liquid nav bead

## 2026-12-25
### Added
- Bot live in Tradingo, charts, SMC/ICT, economic calendar
