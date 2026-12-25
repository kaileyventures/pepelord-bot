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
<title>PepeLord Admin</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;
background:#111521;color:#e8f0ec;padding:20px}
.wrap{max-width:640px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}
.sub{color:#9aa6b2;font-size:13px;margin-bottom:18px}
.card{background:#1a2033;border:1px solid #2a3350;border-radius:14px;
padding:16px;margin-bottom:14px}
.row{display:flex;justify-content:space-between;align-items:center;
padding:10px 0;border-bottom:1px solid #232b45}
.row:last-child{border:0}.lbl{font-size:15px}.hint{color:#9aa6b2;font-size:12px}
.seg{display:flex;gap:6px}.seg button,.btn{background:#232b45;color:#e8f0ec;
border:1px solid #2a3350;border-radius:9px;padding:8px 14px;cursor:pointer;
font-size:14px}.seg button.on{background:#0fa35c;border-color:#0fa35c;color:#fff}
input[type=password],input[type=number],input[type=text]{background:#111521;color:#e8f0ec;
border:1px solid #2a3350;border-radius:9px;padding:9px 12px;font-size:15px}
input[type=number]{width:76px}.stat{display:grid;grid-template-columns:1fr 1fr;
gap:8px}.stat div{background:#111521;border-radius:10px;padding:10px}
.stat b{display:block;font-size:17px}.stat span{color:#9aa6b2;font-size:12px}
.ok{color:#26c6da}.bad{color:#e91e63}#msg{color:#26c6da;font-size:13px;
min-height:18px;margin-top:8px}
</style></head><body><div class="wrap">
<h1>🐸 PepeLord Admin</h1>
<div class="sub">Tradingo bot controls. Changes apply live, no restart.</div>
<div id="app">Loading…</div><div id="msg"></div></div>
<script>
const $=id=>document.getElementById(id);
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',
headers:{'Content-Type':'application/json'},
body:body?JSON.stringify(body):undefined});return r.json()}
function seg(key,val,opts){return '<div class="seg">'+opts.map(o=>
`<button class="${val===o?'on':''}" onclick="set('${key}','${o}')">${o}</button>`
).join('')+'</div>'}
function tog(key,val){return seg(key,String(val),['true','false'])
.replaceAll('>true<','>On<').replaceAll('>false<','>Off<')}
async function set(key,val){if(val==='true')val=true;if(val==='false')val=false;
await api('/api/settings',{[key]:val});$('msg').textContent='Saved ✓';load()}
async function act(a){await api('/api/action',{action:a});
$('msg').textContent='Done ✓';load()}
async function load(){const s=await api('/api/status');
if(s.login){$('app').innerHTML=`<div class="card"><div class="row">
<div><div class="lbl">Admin password</div>
<div class="hint">Set in host variables as DASHBOARD_PASSWORD</div></div></div>
<div class="row"><input type="password" id="pw" placeholder="Password">
<button class="btn" onclick="login()">Login</button></div></div>`;return}
$('app').innerHTML=`
<div class="card"><div class="stat">
<div><b class="${s.online?'ok':'bad'}">${s.online?'Online':'Offline'}</b><span>bot status</span></div>
<div><b>${s.uptime}</b><span>uptime</span></div>
<div><b>${s.latency} ms</b><span>discord latency</span></div>
<div><b>${s.chats}</b><span>remembered chats</span></div>
<div><b>${s.gemini?'Set':'Missing'}</b><span>Gemini brain</span></div>
<div><b>${s.groq?'Set':'Missing'}</b><span>Groq backup</span></div>
<div><b>${s.twelvedata?'Set':'Missing'}</b><span>TwelveData feed</span></div>
<div><b>${s.guilds}</b><span>servers</span></div></div></div>
<div class="card">
<div class="row"><div><div class="lbl">Sarcasm level</div>
<div class="hint">mild, full or savage</div></div>
${seg('mode',s.settings.mode,['mild','full','savage'])}</div>
<div class="row"><div><div class="lbl">Pause replies</div>
<div class="hint">bot stays online, stays silent</div></div>
${tog('paused',s.settings.paused)}</div>
<div class="row"><div><div class="lbl">Reactions</div>
<div class="hint">emoji react on tagged messages</div></div>
${tog('reactions',s.settings.reactions)}</div>
<div class="row"><div><div class="lbl">Charts</div>
<div class="hint">/chart and tagged chart requests</div></div>
${tog('charts',s.settings.charts)}</div>
<div class="row"><div><div class="lbl">Reply length</div>
<div class="hint">short one-liners or medium</div></div>
${seg('length',s.settings.length,['short','medium'])}</div>
<div class="row"><div><div class="lbl">Slang</div>
<div class="hint">none, light or normal</div></div>
${seg('slang',s.settings.slang,['none','light','normal'])}</div>
<div class="row"><div><div class="lbl">Humble mode</div>
<div class="hint">laugh off pokes, no fights</div></div>
${tog('humble',s.settings.humble)}</div>
<div class="row"><div><div class="lbl">Brain</div>
<div class="hint">auto = Gemini first, Groq backup</div></div>
${seg('brain',s.settings.brain,['auto','gemini','groq'])}</div>
<div class="row"><div><div class="lbl">Default chart style</div>
<div class="hint">for tagged chart requests</div></div>
${seg('chart_style',s.settings.chart_style,['dark','light'])}</div>
<div class="row"><div><div class="lbl">Default chart timeframe</div>
<div class="hint">when user names none</div></div>
${seg('chart_tf',s.settings.chart_tf,['15m','1h','4h','1d'])}</div>
<div class="row"><div><div class="lbl">Bot status text</div>
<div class="hint">shows as Listening to …</div></div>
<span><input type="text" id="pres" maxlength="60"
value="${s.settings.presence.replaceAll('"','&quot;')}">
<button class="btn" onclick="set('presence',$('pres').value)">Save</button>
</span></div>
<div class="row"><div><div class="lbl">Memory size</div>
<div class="hint">past messages remembered per person</div></div>
<span><input type="number" id="mem" min="0" max="24"
value="${s.settings.memory_size}">
<button class="btn" onclick="set('memory_size',+$('mem').value)">Save</button>
</span></div>
<div class="row"><div><div class="lbl">Rate limit</div>
<div class="hint">replies per user per minute</div></div>
<span><input type="number" id="rl" min="1" max="30"
value="${s.settings.rate_limit}">
<button class="btn" onclick="set('rate_limit',+$('rl').value)">Save</button>
</span></div></div>
<div class="card"><div class="row"><div><div class="lbl">Clear memory</div>
<div class="hint">forget every ongoing chat</div></div>
<button class="btn" onclick="act('clear_memory')">Clear</button></div>
<div class="row"><div><div class="lbl">Logout</div></div>
<button class="btn" onclick="act('logout')">Logout</button></div></div>`}
async function login(){const r=await api('/api/login',{password:$('pw').value});
if(r.ok)load();else $('msg').textContent='Wrong password'}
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

    async def login(request):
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

    app = web.Application()
    app.router.add_get("/", index)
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
