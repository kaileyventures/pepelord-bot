"""PepeLord admin dashboard.

Runs inside the bot process on the host's public port (SERVER_PORT).
Admin logs in with DASHBOARD_PASSWORD from the host variables.
Controls apply live, no restart: sarcasm level, pause, reactions,
charts, rate limit, memory clear. Settings persist to settings.json.
"""

import hashlib
import hmac
import json
import os
import time

from aiohttp import web

SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "settings.json")
DEFAULTS = {"mode": "full", "paused": False, "reactions": True,
            "charts": True, "rate_limit": 6, "length": "short",
            "slang": "light", "humble": True, "brain": "auto",
            "chart_style": "dark", "chart_tf": "1h",
            "presence": "your bad takes", "memory_size": 12}
STARTED = time.time()


def load_settings() -> dict:
    settings = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            saved = json.load(fh)
        for key in DEFAULTS:
            if key in saved:
                settings[key] = saved[key]
    except Exception:
        pass
    return settings


def save_settings(settings: dict) -> None:
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(settings, fh)
    except Exception:
        pass


def _password() -> str:
    return os.getenv("DASHBOARD_PASSWORD", "").strip()


def _token() -> str:
    return hmac.new(_password().encode(), b"pepelord-admin",
                    hashlib.sha256).hexdigest()


def _authed(request) -> bool:
    return bool(_password()) and hmac.compare_digest(
        request.cookies.get("pepelord_admin", ""), _token())


PAGE = '<!doctype html><html lang="en"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n<meta name="robots" content="noindex,nofollow,noarchive">\n<meta name="theme-color" content="#111521">\n<title>PepeLord Admin · Tradingo</title><style>\n@font-face{font-family:Inter;src:url(/font.ttf) format("truetype");font-weight:100 900;font-display:swap}\n:root{--bg:#111521;--panel:#171d2e;--panel2:#1c2338;--line:#252e47;\n--ink:#edf1f5;--dim:#98a3b3;--green:#0fa35c;--cyan:#26c6da;--pink:#e91e63;\n--r:14px}\n*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}\nhtml{scroll-behavior:smooth}\nbody{margin:0;background:var(--bg);color:var(--ink);\nfont:15px/1.5 Inter,system-ui,sans-serif;overscroll-behavior-y:none}\nbutton,input{font:inherit}button{cursor:pointer;touch-action:manipulation;user-select:none}\n.layout{display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100dvh}\n.side{border-right:1px solid var(--line);padding:24px 18px;\nposition:sticky;top:0;height:100dvh;display:flex;flex-direction:column;gap:24px}\n.brand{display:flex;align-items:center;gap:12px}\n.brand img{width:44px;height:44px;border-radius:50%;object-fit:cover;flex:none}\n.word{font-size:17px;font-weight:750;letter-spacing:-.02em;line-height:1.2;white-space:nowrap}\n.word .x{color:#9aa6b2;font-weight:400}.word .pl{color:var(--green)}\n.brand .tag{color:var(--dim);font-size:12.5px}\nnav{display:flex;flex-direction:column;gap:4px}\nnav a{color:var(--dim);text-decoration:none;padding:10px 12px;border-radius:10px;\nfont-weight:550;font-size:14.5px}\nnav a:hover{background:var(--panel2);color:var(--ink)}\n.side .foot{margin-top:auto;color:var(--dim);font-size:13px;line-height:1.6}\n.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--green);margin-right:7px}\n.dot.off{background:var(--pink)}\nmain{padding:32px 36px 72px;max-width:1020px;width:100%;margin:0 auto}\n.head h1{font-size:26px;font-weight:750;letter-spacing:-.025em;margin:0}\n.head p{color:var(--dim);margin:6px 0 0}\nsection{margin-top:32px;scroll-margin-top:24px}\nsection>h2{font-size:13px;font-weight:650;letter-spacing:.12em;text-transform:uppercase;\ncolor:var(--dim);margin:0 0 12px}\n.panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);overflow:hidden}\n.stats{display:grid;grid-template-columns:repeat(4,1fr)}\n.stat{padding:20px;border-right:1px solid var(--line)}\n.stat:last-child{border-right:0}\n.stat b{display:block;font-size:24px;font-weight:700;letter-spacing:-.02em;\nfont-variant-numeric:tabular-nums}\n.stat span{color:var(--dim);font-size:13px}\n.feeds{display:flex;gap:28px;flex-wrap:wrap;padding:16px 20px;\nborder-top:1px solid var(--line);color:var(--dim);font-size:14px}\n.feeds b{font-weight:650}.set{color:var(--cyan)}.miss{color:var(--pink)}\n.row{display:flex;align-items:center;justify-content:space-between;gap:24px;\npadding:18px 20px;border-bottom:1px solid var(--line);min-height:76px}\n.row:last-child{border-bottom:0}\n.lbl{font-weight:600}.hint{color:var(--dim);font-size:13.5px;margin-top:2px;max-width:480px}\n.seg{display:flex;background:var(--bg);border:1px solid var(--line);\nborder-radius:11px;padding:3px;gap:3px;flex:none}\n.seg button{background:transparent;color:var(--dim);border:0;border-radius:8px;\npadding:8px 14px;font-weight:550;text-transform:capitalize;min-height:38px}\n.seg button:hover{color:var(--ink)}\n.seg button.on{background:var(--green);color:#fff}\n.btn{background:var(--panel2);color:var(--ink);border:1px solid var(--line);\nborder-radius:10px;padding:9px 16px;font-weight:550;min-height:40px}\n.btn:hover{border-color:#39466a}.btn:active{transform:scale(.98)}\n.btn.primary{background:var(--green);border-color:var(--green);color:#fff;width:100%}\n.btn.danger{color:var(--pink)}\ninput{background:var(--bg);color:var(--ink);border:1px solid var(--line);\nborder-radius:10px;padding:10px 12px;min-height:42px}\ninput:focus{outline:2px solid var(--cyan);outline-offset:1px;border-color:transparent}\ninput[type=number]{width:82px}input[type=text]{width:210px}\n.inline{display:flex;gap:8px;align-items:center;flex:none}\n#msg{position:fixed;left:50%;bottom:calc(22px + env(safe-area-inset-bottom));\ntransform:translate(-50%,16px);background:#0d2b1c;color:#b9f0d4;\nborder:1px solid #175c3a;border-radius:11px;padding:11px 18px;font-size:14px;\nopacity:0;pointer-events:none;transition:.22s;z-index:9;max-width:92vw;text-align:center}\n#msg.show{opacity:1;transform:translate(-50%,0)}\n.loginwrap{min-height:100dvh;display:grid;place-items:center;padding:20px}\n.login{width:min(400px,100%);background:var(--panel);border:1px solid var(--line);\nborder-radius:18px;padding:32px 28px}\n.login .brand{margin-bottom:26px}\n.login h1{font-size:22px;margin:0 0 6px;letter-spacing:-.02em}\n.login p{color:var(--dim);margin:0 0 22px;font-size:14px}\n.login label{display:block;font-size:13px;font-weight:600;margin-bottom:8px}\n.login input{width:100%;margin-bottom:14px}\n@media(max-width:860px){\n.layout{display:block}\n.side{position:sticky;top:0;z-index:5;height:auto;flex-direction:row;\nalign-items:center;gap:14px;padding:14px 16px calc(10px);\nbackground:rgba(17,21,33,.94);backdrop-filter:blur(12px);\nborder-right:0;border-bottom:1px solid var(--line);flex-wrap:wrap}\n.brand img{width:38px;height:38px}.word{font-size:16px}\nnav{flex-direction:row;order:3;width:100%;overflow-x:auto;gap:6px;\nscrollbar-width:none;padding-bottom:2px}\nnav::-webkit-scrollbar{display:none}\nnav a{padding:8px 13px;background:var(--panel);border:1px solid var(--line);\nborder-radius:999px;white-space:nowrap;font-size:13.5px}\n.side .foot{margin:0 0 0 auto;text-align:right;font-size:12.5px;line-height:1.45}\nmain{padding:24px 16px calc(64px + env(safe-area-inset-bottom))}\n.head h1{font-size:23px}\nsection{margin-top:26px;scroll-margin-top:118px}\n.stats{grid-template-columns:1fr 1fr}\n.stat{padding:16px;border-bottom:1px solid var(--line)}\n.stat:nth-child(2){border-right:0}.stat:nth-child(3),.stat:nth-child(4){border-bottom:0}\n.stat b{font-size:21px}\n.row{flex-direction:column;align-items:stretch;gap:12px;padding:16px;min-height:0}\n.hint{max-width:none}\n.seg{width:100%}.seg button{flex:1;padding:9px 6px}\n.inline{width:100%}.inline input{flex:1;width:auto;min-width:0}\n.feeds{gap:16px;padding:14px 16px}\n}\n</style></head><body>\n<div id="app">Loading…</div><div id="msg"></div>\n<script>\nconst $=id=>document.getElementById(id);\nasync function api(path,body){const r=await fetch(path,{method:body?\'POST\':\'GET\',\nheaders:{\'Content-Type\':\'application/json\'},\nbody:body?JSON.stringify(body):undefined});return r.json()}\nfunction seg(key,val,opts){return \'<div class="seg">\'+opts.map(o=>\n`<button class="${val===o?\'on\':\'\'}" onclick="set(\'${key}\',\'${o}\')">${o}</button>`\n).join(\'\')+\'</div>\'}\nfunction tog(key,val){return \'<div class="seg">\'+\n`<button class="${val?\'on\':\'\'}" onclick="set(\'${key}\',true)">On</button>`+\n`<button class="${!val?\'on\':\'\'}" onclick="set(\'${key}\',false)">Off</button></div>`}\nfunction row(lbl,hint,ctl){return `<div class="row"><div>\n<div class="lbl">${lbl}</div><div class="hint">${hint}</div></div>${ctl}</div>`}\nlet toastT;function toast(t){$(\'msg\').textContent=t;$(\'msg\').classList.add(\'show\');\nclearTimeout(toastT);toastT=setTimeout(()=>$(\'msg\').classList.remove(\'show\'),1900)}\nasync function set(key,val){await api(\'/api/settings\',{[key]:val});\ntoast(\'Saved. Applies from the next reply.\');load()}\nasync function act(a){await api(\'/api/action\',{action:a});toast(\'Done.\');load()}\nconst brand=`<div class="brand"><img src="/avatar.jpg" alt="">\n<div><div class="word">Tradingo <span class="x">×</span>\n<span class="pl">PepeLord</span></div>\n<div class="tag">Admin dashboard</div></div></div>`;\nasync function load(){const s=await api(\'/api/status\');\nif(s.login){$(\'app\').innerHTML=`<div class="loginwrap"><div class="login">\n${brand}<h1>Sign in</h1>\n<p>Admin only. Use the dashboard password set for this bot.</p>\n<label for="pw">Password</label>\n<input type="password" id="pw" placeholder="Enter password" autocomplete="current-password">\n<button class="btn primary" onclick="login()">Sign in</button>\n</div></div>`;\n$(\'pw\').addEventListener(\'keydown\',e=>{if(e.key===\'Enter\')login()});return}\nconst st=s.settings;\nconst feed=(n,ok)=>`<span>${n} <b class="${ok?\'set\':\'miss\'}">${ok?\'set\':\'missing\'}</b></span>`;\n$(\'app\').innerHTML=`<div class="layout">\n<aside class="side">${brand}\n<nav><a href="#status">Status</a><a href="#personality">Personality</a>\n<a href="#behaviour">Behaviour</a><a href="#charts">Charts</a>\n<a href="#session">Session</a></nav>\n<div class="foot"><span class="dot${s.online?\'\':\' off\'}"></span>${s.online?\'Bot online\':\'Bot offline\'}\n<br>Up ${s.uptime}</div></aside>\n<main><div class="head"><h1>Bot controls</h1>\n<p>Changes apply live, no restart needed.</p></div>\n<section id="status"><h2>Status</h2><div class="panel"><div class="stats">\n<div class="stat"><b>${s.latency} ms</b><span>Discord latency</span></div>\n<div class="stat"><b>${s.uptime}</b><span>Uptime</span></div>\n<div class="stat"><b>${s.chats}</b><span>Remembered chats</span></div>\n<div class="stat"><b>${s.guilds}</b><span>Servers</span></div></div>\n<div class="feeds">${feed(\'Gemini\',s.gemini)}${feed(\'Groq backup\',s.groq)}\n${feed(\'TwelveData\',s.twelvedata)}</div></div></section>\n<section id="personality"><h2>Personality</h2><div class="panel">\n${row(\'Sarcasm level\',\'Mild teasing, moderate wit, or full savage roast.\',\nseg(\'mode\',st.mode,[\'mild\',\'full\',\'savage\']))}\n${row(\'Reply length\',\'Short is one line under 20 words. Medium allows 2 to 3 sentences.\',\nseg(\'length\',st.length,[\'short\',\'medium\']))}\n${row(\'Slang\',\'How much chat slang slips into replies.\',\nseg(\'slang\',st.slang,[\'none\',\'light\',\'normal\']))}\n${row(\'Humble mode\',\'On: laughs off pokes and avoids fights. Off: roasts back straight away.\',\ntog(\'humble\',st.humble))}\n</div></section>\n<section id="behaviour"><h2>Behaviour</h2><div class="panel">\n${row(\'Pause replies\',\'Bot stays online but says nothing.\',tog(\'paused\',st.paused))}\n${row(\'Reactions\',\'Emoji reaction on messages that tag the bot.\',tog(\'reactions\',st.reactions))}\n${row(\'Brain\',\'Auto tries Gemini first, Groq if it fails.\',\nseg(\'brain\',st.brain,[\'auto\',\'gemini\',\'groq\']))}\n${row(\'Rate limit\',\'Replies allowed per user per minute.\',\n`<span class="inline"><input type="number" id="rl" min="1" max="30" value="${st.rate_limit}">\n<button class="btn" onclick="set(\'rate_limit\',+$(\'rl\').value)">Save</button></span>`)}\n${row(\'Memory size\',\'Past messages remembered per person, per channel.\',\n`<span class="inline"><input type="number" id="mem" min="0" max="24" value="${st.memory_size}">\n<button class="btn" onclick="set(\'memory_size\',+$(\'mem\').value)">Save</button></span>`)}\n${row(\'Status text\',\'Shown under the bot name as Listening to …\',\n`<span class="inline"><input type="text" id="pres" maxlength="60"\nvalue="${st.presence.replaceAll(\'"\',\'&quot;\')}">\n<button class="btn" onclick="set(\'presence\',$(\'pres\').value)">Save</button></span>`)}\n</div></section>\n<section id="charts"><h2>Charts</h2><div class="panel">\n${row(\'Charts\',\'/chart command and tagged chart requests.\',tog(\'charts\',st.charts))}\n${row(\'Default style\',\'Used when a tagged request names no style.\',\nseg(\'chart_style\',st.chart_style,[\'dark\',\'light\']))}\n${row(\'Default timeframe\',\'Used when a tagged request names no timeframe.\',\nseg(\'chart_tf\',st.chart_tf,[\'15m\',\'1h\',\'4h\',\'1d\']))}\n</div></section>\n<section id="session"><h2>Session</h2><div class="panel">\n${row(\'Clear memory\',\'Forget every ongoing chat. Settings stay.\',\n\'<button class="btn danger" onclick=act("clear_memory")>Clear memory</button>\')}\n${row(\'Sign out\',\'End this dashboard session.\',\n\'<button class="btn" onclick=act("logout")>Sign out</button>\')}\n</div></section>\n</main></div>`}\nasync function login(){const r=await api(\'/api/login\',{password:$(\'pw\').value});\nif(r.ok)load();else toast(\'Wrong password.\')}\nload();\n</script></body></html>\n'


def make_app(bot) -> web.Application:
    async def index(request):
        return web.Response(text=PAGE, content_type="text/html")

    async def status(request):
        if not _authed(request):
            return web.json_response({"login": True})
        secs = int(time.time() - STARTED)
        return web.json_response({
            "online": bot.user is not None and not bot.is_closed(),
            "uptime": f"{secs // 3600}h {secs % 3600 // 60}m",
            "latency": round(bot.latency * 1000) if bot.latency else 0,
            "chats": len(bot.memory),
            "guilds": len(bot.guilds),
            "gemini": bool(bot.brain and bot.brain.gemini_key),
            "groq": bool(bot.brain and bot.brain.groq_key),
            "twelvedata": bool(os.getenv("TWELVEDATA_API_KEY", "").strip()),
            "settings": bot.settings,
        })

    attempts: dict[str, list[float]] = {}

    async def login(request):
        ip = request.remote or "?"
        now = time.time()
        tries = [t for t in attempts.get(ip, []) if now - t < 600]
        if len(tries) >= 8:
            return web.json_response({"ok": False}, status=429)
        attempts[ip] = tries + [now]
        data = await request.json()
        if _password() and hmac.compare_digest(
                str(data.get("password", "")), _password()):
            resp = web.json_response({"ok": True})
            resp.set_cookie("pepelord_admin", _token(), httponly=True,
                            max_age=30 * 24 * 3600, samesite="Lax")
            return resp
        return web.json_response({"ok": False}, status=401)

    async def update(request):
        if not _authed(request):
            return web.json_response({"ok": False}, status=401)
        data = await request.json()
        for key, value in data.items():
            if key == "mode" and value in ("mild", "full", "savage"):
                bot.settings["mode"] = value
                bot.modes.clear()
            elif key in ("paused", "reactions", "charts", "humble"):
                bot.settings[key] = bool(value)
            elif key == "rate_limit":
                bot.settings[key] = max(1, min(30, int(value)))
            elif key == "memory_size":
                bot.settings[key] = max(0, min(24, int(value)))
            elif key == "length" and value in ("short", "medium"):
                bot.settings[key] = value
            elif key == "slang" and value in ("none", "light", "normal"):
                bot.settings[key] = value
            elif key == "brain" and value in ("auto", "gemini", "groq"):
                bot.settings[key] = value
            elif key == "chart_style" and value in ("dark", "light"):
                bot.settings[key] = value
            elif key == "chart_tf" and value in ("15m", "1h", "4h", "1d"):
                bot.settings[key] = value
            elif key == "presence":
                bot.settings[key] = str(value)[:60] or "your bad takes"
                bot.apply_presence()
        save_settings(bot.settings)
        return web.json_response({"ok": True, "settings": bot.settings})

    async def action(request):
        if not _authed(request):
            return web.json_response({"ok": False}, status=401)
        data = await request.json()
        resp = web.json_response({"ok": True})
        if data.get("action") == "clear_memory":
            bot.memory.clear()
        elif data.get("action") == "logout":
            resp.del_cookie("pepelord_admin")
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
    app.router.add_get("/robots.txt", lambda r: web.Response(
        text="User-agent: *\nDisallow: /\n"))
    app.router.add_get("/api/status", status)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/settings", update)
    app.router.add_post("/api/action", action)
    return app


async def start_dashboard(bot) -> None:
    port = int(os.getenv("SERVER_PORT") or os.getenv("PORT") or 8080)
    runner = web.AppRunner(make_app(bot))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    bot.dashboard_runner = runner
