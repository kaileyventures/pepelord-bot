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


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PepeLord Admin · Tradingo</title>
<meta name="robots" content="noindex,nofollow,noarchive"><style>
:root{--bg:#111521;--panel:#161c2c;--line:#232b40;--ink:#e9eef2;
--dim:#8b96a5;--green:#0fa35c;--cyan:#26c6da;--pink:#e91e63}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.45 -apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--cyan)}button{font:inherit;cursor:pointer}
.top{border-bottom:1px solid var(--line);padding:14px 20px;display:flex;
align-items:center;gap:14px}
.top img{width:40px;height:40px;border-radius:50%;object-fit:cover}
.word{font-size:19px;font-weight:700;letter-spacing:-.02em}
.word .x{color:#9aa6b2;font-weight:400}.word .pl{color:var(--green)}
.top .tag{color:var(--dim);font-size:12px;margin-top:1px}
.top .right{margin-left:auto;text-align:right;font-size:12px;color:var(--dim)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;
background:var(--green);margin-right:6px}.dot.off{background:var(--pink)}
.wrap{max-width:880px;margin:0 auto;padding:22px 20px 60px}
h2{font-size:12px;letter-spacing:.14em;text-transform:uppercase;
color:var(--dim);margin:26px 0 8px;font-weight:600}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:6px}
.row{display:flex;justify-content:space-between;align-items:center;gap:16px;
padding:13px 16px;border-bottom:1px solid var(--line)}
.row:last-child{border-bottom:0}.lbl{font-weight:600}.hint{color:var(--dim);
font-size:12.5px;margin-top:1px;max-width:420px}
.seg{display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden;
flex:none}.seg button{background:transparent;color:var(--dim);border:0;
padding:7px 13px;border-right:1px solid var(--line);text-transform:capitalize}
.seg button:last-child{border-right:0}.seg button:hover{color:var(--ink)}
.seg button.on{background:var(--green);color:#fff;font-weight:600}
.btn{background:transparent;color:var(--ink);border:1px solid var(--line);
border-radius:6px;padding:7px 14px}.btn:hover{border-color:var(--dim)}
.btn.danger{color:var(--pink);border-color:#4a2438}
input{background:var(--bg);color:var(--ink);border:1px solid var(--line);
border-radius:6px;padding:8px 10px;font:inherit}
input[type=number]{width:74px}input[type=text]{width:190px}
input:focus{outline:1px solid var(--cyan);border-color:var(--cyan)}
.stats{display:grid;grid-template-columns:repeat(4,1fr)}
.stat{padding:14px 16px;border-right:1px solid var(--line)}
.stat:last-child{border-right:0}
.stat b{display:block;font:600 19px ui-monospace,Menlo,monospace}
.stat span{color:var(--dim);font-size:12px}
.feeds{display:flex;gap:22px;padding:12px 16px;border-top:1px solid var(--line);
font-size:13px;color:var(--dim);flex-wrap:wrap}
.feeds b{color:var(--ink);font-weight:600}
.set{color:var(--cyan)}.miss{color:var(--pink)}
#msg{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);
background:#0d2b1c;color:#b9f0d4;border:1px solid #175c3a;border-radius:6px;
padding:9px 16px;font-size:13px;opacity:0;transition:opacity .2s;pointer-events:none}
#msg.show{opacity:1}
.login{max-width:380px;margin:12vh auto 0}
.candles{display:flex;gap:3px;align-items:flex-end;height:26px;margin-left:4px}
.candles i{width:5px;display:block}
@media(max-width:640px){.stats{grid-template-columns:1fr 1fr}
.stat{border-bottom:1px solid var(--line)}.row{flex-wrap:wrap}
input[type=text]{width:150px}}
</style></head><body>
<header class="top"><img src="/avatar.jpg" alt="">
<div><div class="word">Tradingo <span class="x">×</span>
<span class="pl">PepeLord</span></div>
<div class="tag">Admin dashboard</div></div>
<div class="candles" aria-hidden="true">
<i style="height:12px;background:var(--pink)"></i>
<i style="height:18px;background:var(--cyan)"></i>
<i style="height:9px;background:var(--pink)"></i>
<i style="height:22px;background:var(--cyan)"></i>
<i style="height:26px;background:var(--cyan)"></i></div>
<div class="right" id="topstat"></div></header>
<div class="wrap"><div id="app">Loading…</div></div><div id="msg"></div>
<script>
const $=id=>document.getElementById(id);
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',
headers:{'Content-Type':'application/json'},
body:body?JSON.stringify(body):undefined});return r.json()}
function seg(key,val,opts){return '<div class="seg">'+opts.map(o=>
`<button class="${val===o?'on':''}" onclick="set('${key}','${o}')">${o}</button>`
).join('')+'</div>'}
function tog(key,val){return '<div class="seg">'+
`<button class="${val?'on':''}" onclick="set('${key}',true)">On</button>`+
`<button class="${!val?'on':''}" onclick="set('${key}',false)">Off</button></div>`}
function row(lbl,hint,ctl){return `<div class="row"><div>
<div class="lbl">${lbl}</div><div class="hint">${hint}</div></div>${ctl}</div>`}
let toastT;function toast(t){$('msg').textContent=t;$('msg').classList.add('show');
clearTimeout(toastT);toastT=setTimeout(()=>$('msg').classList.remove('show'),1800)}
async function set(key,val){await api('/api/settings',{[key]:val});
toast('Saved. Applies from the next reply.');load()}
async function act(a){await api('/api/action',{action:a});toast('Done.');load()}
async function load(){const s=await api('/api/status');
if(s.login){$('topstat').innerHTML='';
$('app').innerHTML=`<div class="login"><h2>Sign in</h2><div class="panel">
${row('Admin password','The DASHBOARD_PASSWORD set in the host variables.',
'<span><input type="password" id="pw" placeholder="Password"> '+
'<button class="btn" onclick="login()">Sign in</button></span>')}
</div></div>`;$('pw').addEventListener('keydown',e=>{if(e.key==='Enter')login()});return}
const st=s.settings;
$('topstat').innerHTML=`<span class="dot${s.online?'':' off'}"></span>`+
(s.online?'Bot online':'Bot offline')+`<br>up ${s.uptime}`;
const feed=(n,ok)=>`<span>${n} <b class="${ok?'set':'miss'}">${ok?'set':'missing'}</b></span>`;
$('app').innerHTML=`
<h2>Status</h2><div class="panel"><div class="stats">
<div class="stat"><b>${s.latency} ms</b><span>Discord latency</span></div>
<div class="stat"><b>${s.uptime}</b><span>Uptime</span></div>
<div class="stat"><b>${s.chats}</b><span>Remembered chats</span></div>
<div class="stat"><b>${s.guilds}</b><span>Servers</span></div></div>
<div class="feeds">${feed('Gemini',s.gemini)}${feed('Groq backup',s.groq)}
${feed('TwelveData',s.twelvedata)}</div></div>
<h2>Personality</h2><div class="panel">
${row('Sarcasm level','Mild teasing, moderate wit, or full savage roast.',
seg('mode',st.mode,['mild','full','savage']))}
${row('Reply length','Short is one line under 20 words. Medium allows 2 to 3 sentences.',
seg('length',st.length,['short','medium']))}
${row('Slang','How much chat slang slips into replies.',
seg('slang',st.slang,['none','light','normal']))}
${row('Humble mode','On: laughs off pokes and avoids fights. Off: roasts back straight away.',
tog('humble',st.humble))}
</div>
<h2>Behaviour</h2><div class="panel">
${row('Pause replies','Bot stays online but says nothing.',
tog('paused',st.paused))}
${row('Reactions','Emoji reaction on messages that tag the bot.',
tog('reactions',st.reactions))}
${row('Brain','Auto tries Gemini first, Groq if it fails.',
seg('brain',st.brain,['auto','gemini','groq']))}
${row('Rate limit','Replies allowed per user per minute.',
`<span><input type="number" id="rl" min="1" max="30" value="${st.rate_limit}">
<button class="btn" onclick="set('rate_limit',+$('rl').value)">Save</button></span>`)}
${row('Memory size','Past messages remembered per person, per channel.',
`<span><input type="number" id="mem" min="0" max="24" value="${st.memory_size}">
<button class="btn" onclick="set('memory_size',+$('mem').value)">Save</button></span>`)}
${row('Status text','Shown under the bot name as Listening to …',
`<span><input type="text" id="pres" maxlength="60"
value="${st.presence.replaceAll('"','&quot;')}">
<button class="btn" onclick="set('presence',$('pres').value)">Save</button></span>`)}
</div>
<h2>Charts</h2><div class="panel">
${row('Charts','/chart command and tagged chart requests.',
tog('charts',st.charts))}
${row('Default style','Used when a tagged request names no style.',
seg('chart_style',st.chart_style,['dark','light']))}
${row('Default timeframe','Used when a tagged request names no timeframe.',
seg('chart_tf',st.chart_tf,['15m','1h','4h','1d']))}
</div>
<h2>Session</h2><div class="panel">
${row('Clear memory','Forget every ongoing chat. Settings stay.',
'<button class="btn danger" onclick=act("clear_memory")>Clear memory</button>')}
${row('Sign out','End this dashboard session.',
'<button class="btn" onclick=act("logout")>Sign out</button>')}
</div>`}
async function login(){const r=await api('/api/login',{password:$('pw').value});
if(r.ok)load();else toast('Wrong password.')}
load();
</script></body></html>"""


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
    app.router.add_get("/avatar.jpg", lambda r: web.FileResponse(
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "assets", "avatar.jpg")))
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
