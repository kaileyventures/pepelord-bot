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
            "presence": "your bad takes", "memory_size": 12,
            "typing": True, "dm_replies": True, "reply_to_bot": False,
            "chart_candles": 90, "chart_indicator": "none",
            "extra_instructions": "", "banned_words": "",
            "gifs": True, "gif_chance": 20, "learning": True,
            "nav_shape": "pill", "nav_pill": "none",
            "nav_anim": "elastic", "nav_labels": True, "nav_bar": "dark", "nav_icon": "green",
            "warmth": "normal", "emoji": "sometimes",
            "trading_focus": "balanced", "reaction_chance": 100,
            "ping_author": False, "chart_grid": True,
            "chart_wide": False, "chart_caption": "funny",
            "reply_delay": 0, "gif_mood": "all",
            "reaction_type": "emoji", "channel_lock": False,
            "quiet_hours": "off", "muted_users": "",
            "roast_target": "plan", "admin_mode": True,
            "catchphrase": "sometimes", "confidence": "balanced",
            "question_style": "direct",
            "language_mix": "english", "mood": "normal"}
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
    if settings.get("nav_pill") in ("panel", "outline"):
        settings["nav_pill"] = "none"  # owner: no pill background by default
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


PAGE = '<!doctype html><html lang="en"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n<meta name="robots" content="noindex,nofollow,noarchive">\n<meta name="theme-color" content="#111521">\n<title>PepeLord Admin · Tradingo</title>\n<link rel="icon" type="image/jpeg" href="/avatar.jpg">\n<link rel="apple-touch-icon" href="/avatar.jpg">\n<link rel="manifest" href="/manifest.json">\n<meta name="mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-title" content="PepeLord">\n<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n<meta name="description" content="Private admin dashboard for the PepeLord Tradingo Discord bot."><style>\n@font-face{font-family:Inter;src:url(/font.ttf) format("truetype");font-weight:100 900;font-display:swap}\n:root{--bg:#111521;--panel:#171d2e;--panel2:#1e263d;--line:#252e47;\n--ink:#edf1f5;--dim:#98a3b3;--green:#0fa35c;--bright:#2ee66b;--cyan:#26c6da;--pink:#e91e63;--r:16px}\n*{box-sizing:border-box;-webkit-tap-highlight-color:transparent;outline:none!important}\nbody{margin:0;color:var(--ink);\nbackground:var(--bg);\nfont:15px/1.5 Inter,system-ui,sans-serif;overscroll-behavior-y:none}\nbutton,input{font:inherit}button:focus,button:focus-visible,button:active{outline:none!important;box-shadow:none!important}button{cursor:pointer;touch-action:manipulation;user-select:none}\n.layout{display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100dvh}\n.side{border-right:1px solid var(--line);padding:28px 18px;position:sticky;top:0;\nheight:100dvh;display:flex;flex-direction:column;gap:28px;\nbackground:#131927}\n.brand{display:flex;align-items:center;gap:12px}\n.brand img{width:46px;height:46px;border-radius:50%;object-fit:cover;flex:none;\nborder:2px solid var(--bright)}\n.word{font-size:17px;font-weight:750;letter-spacing:-.02em;line-height:1.2;white-space:nowrap}\n.word .x{color:#9aa6b2;font-weight:400}.word .pl{color:var(--bright)}\n.brand .tag{color:var(--dim);font-size:12.5px}\nnav{display:flex;flex-direction:column;gap:4px}\nnav button{display:flex;align-items:center;gap:11px;background:transparent;border:0;\ncolor:var(--dim);text-align:left;padding:11px 12px;border-radius:11px;\nfont-weight:550;font-size:14.5px;transition:background .18s,color .18s}\nnav button svg{width:18px;height:18px;flex:none}\nnav button:hover{background:var(--panel);color:var(--ink)}\nnav button.on{background:var(--panel2);\ncolor:var(--ink);box-shadow:inset 2px 0 0 var(--cyan)}\nnav button.on svg{color:var(--cyan)}\n.side .foot{margin-top:auto;color:var(--dim);font-size:13px;line-height:1.65}\n.pill{display:inline-flex;align-items:center;gap:7px;background:var(--panel);\nborder:1px solid var(--line);border-radius:999px;padding:5px 12px;\nfont-size:13px;font-weight:600;color:var(--ink)}\n.dot{width:8px;height:8px;border-radius:50%;background:var(--green);\nbox-shadow:0 0 0 3px rgba(15,163,92,.18)}\n.dot.off{background:var(--pink);box-shadow:0 0 0 3px rgba(233,30,99,.18)}\nmain{padding:30px 40px 72px;max-width:1280px;width:100%;margin:0 auto}\n.hero{display:flex;align-items:center;justify-content:space-between;gap:20px;\nbackground:var(--panel);\nborder:1px solid var(--line);border-radius:22px;\npadding:26px 28px;margin-bottom:24px;box-shadow:0 8px 24px rgba(0,0,0,.25)}\n.hero h1{font-size:28px;font-weight:750;letter-spacing:-.025em;margin:0}\n.hero p{color:var(--dim);margin:4px 0 0;font-size:14px}\n.search{position:relative;flex:none;width:280px}\n.search svg{position:absolute;left:12px;top:50%;transform:translateY(-50%);\nwidth:17px;height:17px;color:var(--dim);pointer-events:none}\n.search input{width:100%;padding-left:37px;border-radius:12px}\nsection{display:none;animation:fade .28s ease}\nsection.on{display:block}\n@keyframes fade{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}\nsection>h2{font-size:13px;font-weight:650;letter-spacing:.12em;text-transform:uppercase;\ncolor:var(--dim);margin:0 0 12px}\n.panel{background:rgba(23,29,46,.92);border:1px solid var(--line);border-radius:var(--r);\noverflow:hidden;box-shadow:0 6px 18px rgba(0,0,0,.22)}\n.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;padding:18px}\n.stat{padding:18px;border:1px solid var(--line);border-radius:14px;position:relative;\nbackground:var(--panel2);overflow:hidden;\ntransition:transform .18s,border-color .18s}\n.stat:hover{transform:translateY(-2px);border-color:#36466e}\n.stat::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--cyan)}\n.stat:nth-child(4n+2)::before{background:var(--bright)}\n.stat:nth-child(4n+3)::before{background:#ffb020}\n.stat:nth-child(4n)::before{background:var(--pink)}\n.stat b{display:block;font-size:27px;font-weight:750;letter-spacing:-.02em;\nfont-variant-numeric:tabular-nums}\n.stat span{color:var(--dim);font-size:13px}\n.sess{display:flex;gap:8px;flex-wrap:wrap;padding:16px 20px;border-top:1px solid var(--line)}\n.sess span{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);\nbackground:var(--panel2);border-radius:999px;padding:6px 13px;font-size:13px;\nfont-weight:550;color:var(--dim)}\n.sess span::before{content:"";width:7px;height:7px;border-radius:50%;background:#5b6a84}\n.sess span.open{color:var(--bright);border-color:rgba(46,230,107,.45)}\n.sess span.open::before{background:var(--bright);box-shadow:0 0 0 3px rgba(46,230,107,.18)}\n.chips{display:flex;gap:8px;flex-wrap:wrap;padding:16px 20px;border-top:1px solid var(--line)}\n.chips span{background:var(--panel2);border-radius:999px;padding:6px 12px;font-size:13px}\n.chips .chips-label{background:transparent;color:var(--dim);font-size:11px;font-weight:650;\nletter-spacing:.09em;text-transform:uppercase;padding:6px 2px}\n.usage{padding:16px 20px;border-top:1px solid var(--line)}\n.usage .bars{display:flex;align-items:flex-end;gap:6px;height:110px;margin-top:10px}\n.usage .bar{flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;height:100%;justify-content:flex-end}\n.usage .bar i{display:block;width:100%;max-width:34px;border-radius:5px 5px 0 0;background:var(--green);min-height:3px}\n.usage .bar small{color:var(--dim);font-size:10.5px}\n.usage .legend{color:var(--dim);font-size:12.5px}\n.usage .uhead{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}\n.usage .useg{display:flex;background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:2px;gap:2px}\n.usage .useg button{background:transparent;color:var(--dim);border:0;border-radius:7px;padding:5px 12px;font-size:12.5px;font-weight:550}\n.usage .useg button.on{background:var(--green);color:#fff}\n.usage .ulegend{display:flex;gap:16px;color:var(--dim);font-size:12.5px;margin-top:8px}\n.usage .ulegend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}\n.usage svg{width:100%;height:auto;display:block;margin-top:6px}\n.quick{display:flex;gap:10px;padding:16px 20px;border-top:1px solid var(--line);flex-wrap:wrap}\n.feeds{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;\npadding:16px 20px;border-top:1px solid var(--line)}\n.feed{border:1px solid var(--line);border-radius:12px;padding:11px 14px;\nbackground:var(--panel2)}\n.feed small{display:block;color:var(--dim);font-size:11px;font-weight:650;\nletter-spacing:.09em;text-transform:uppercase;margin-bottom:3px}\n.feed b{font-size:14.5px;font-weight:650;display:inline-flex;align-items:center;gap:7px}\n.feed b::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--cyan)}\n.feed b.miss::before{background:var(--pink)}\n.set{color:var(--cyan)}.miss{color:var(--pink)}\n.row{display:flex;align-items:center;justify-content:space-between;gap:24px;\npadding:17px 22px;transition:background .15s}\n.row:hover{background:rgba(30,38,61,.45)}border-bottom:1px solid var(--line);min-height:74px}\n.row:last-child{border-bottom:0}.row.hide{display:none}\n.lbl{font-weight:600}.hint{color:var(--dim);font-size:13.5px;margin-top:2px;max-width:470px}\n.seg{display:flex;background:var(--bg);border:1px solid var(--line);\nborder-radius:11px;padding:3px;gap:3px;flex:none}\n.seg button{background:transparent;color:var(--dim);border:0;border-radius:8px;\npadding:8px 14px;font-weight:550;text-transform:capitalize;min-height:38px;\ntransition:background .18s,color .18s}\n.seg button:hover{color:var(--ink)}\n.seg button.on{background:var(--green);color:#fff}\n.btn{background:var(--panel2);color:var(--ink);border:1px solid var(--line);\nborder-radius:10px;padding:9px 16px;font-weight:550;min-height:40px;\ntransition:border-color .18s,transform .12s}\n.btn:hover{border-color:#3a4870}.btn:active{transform:scale(.97)}\n.btn.primary{background:var(--green);border-color:var(--green);color:#fff;width:100%}\n.btn.danger{color:var(--pink)}\ninput{background:var(--bg);color:var(--ink);border:1px solid var(--line);\nborder-radius:10px;padding:10px 12px;min-height:42px}\ninput:focus{outline:2px solid var(--cyan);outline-offset:1px;border-color:transparent}\ninput[type=number]{width:82px}input[type=text]{width:220px}\n.inline{display:flex;gap:8px;align-items:center;flex:none}\n.empty{display:none;color:var(--dim);text-align:center;padding:34px 16px}\n#msg{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom));\ntransform:translate(-50%,16px);background:#0d2b1c;color:#b9f0d4;\nborder:1px solid #175c3a;border-radius:11px;padding:11px 18px;font-size:14px;\nopacity:0;pointer-events:none;transition:.22s;z-index:20;max-width:92vw;text-align:center}\n#msg.show{opacity:1;transform:translate(-50%,0)}\n.loginwrap{min-height:100dvh;display:grid;place-items:center;padding:20px;\nbackground:var(--bg)}\n.login{width:min(408px,100%);background:var(--panel);border:1px solid var(--line);\nborder-radius:22px;padding:34px 30px 30px;animation:fade .3s ease;text-align:center;\nbox-shadow:0 24px 60px rgba(0,0,0,.45)}\n.login .brand{margin-bottom:8px;flex-direction:column;gap:12px}\n.login .brand img{width:74px;height:74px;border-width:3px}\n.login .word{font-size:21px}\n.login .tag{font-size:13px}\n.candles{display:flex;align-items:flex-end;justify-content:center;gap:5px;height:30px;margin:18px 0 4px}\n.candles i{width:7px;border-radius:2px;display:block}\n.login h1{font-size:23px;margin:14px 0 6px;letter-spacing:-.02em}\n.login p{color:var(--dim);margin:0 0 22px;font-size:14px}\n.login label{display:block;font-size:13px;font-weight:600;margin-bottom:8px;text-align:left}\n.pwwrap{position:relative;margin-bottom:14px}\n.pwwrap input{width:100%;padding-right:48px;min-height:50px;border-radius:12px;font-size:16px}\n.eye{position:absolute;right:6px;top:50%;transform:translateY(-50%);width:40px;height:40px;\ndisplay:grid;place-items:center;background:transparent;border:0;color:var(--dim);\nborder-radius:10px;touch-action:none;user-select:none;-webkit-user-select:none}\n.eye:active,.eye.on{color:var(--cyan)}\n.eye svg{width:21px;height:21px;pointer-events:none}\n.login .btn.primary{min-height:50px;font-size:16px;border-radius:12px}\n.err{display:none;background:rgba(233,30,99,.12);border:1px solid rgba(233,30,99,.45);\ncolor:#ff8fb8;border-radius:11px;padding:11px 14px;font-size:14px;margin-bottom:14px;text-align:left}\n.err.show{display:block;animation:shake .35s ease}\n@keyframes shake{0%,100%{transform:none}25%{transform:translateX(-6px)}75%{transform:translateX(6px)}}\n.login .foot{color:var(--dim);font-size:12.5px;margin-top:18px}\n.credit{color:var(--dim);font-size:12.5px;text-align:center;margin-top:22px}\n.credit a{color:var(--bright);text-decoration:none;font-weight:600}\n.side .credit{text-align:left;margin-top:14px}\n.bottomnav{display:none}\n@media(max-width:860px){\n.layout{display:block}\n.side{display:none}\nmain{padding:16px 16px calc(104px + env(safe-area-inset-bottom))}\n.hero{flex-direction:column;align-items:stretch;gap:16px;padding:20px;border-radius:18px}\n.hero .top{display:flex;align-items:center;gap:12px}\n.search{width:100%}.search input{width:100%}\n.stat b{font-size:21px}\n.row{flex-direction:column;align-items:stretch;gap:12px;padding:16px;min-height:0}\n.hint{max-width:none}\n.seg{width:100%}.seg button{flex:1;padding:9px 4px}\n.inline{width:100%}.inline input{flex:1;width:auto;min-width:0}\n.feeds{padding:14px 16px}\n.bottomnav{display:flex;flex-direction:row;position:fixed;left:14px;right:14px;\nbottom:calc(14px + env(safe-area-inset-bottom));z-index:15;\nbackground:rgba(23,29,46,.94);backdrop-filter:blur(16px);\nborder:1px solid var(--line);border-radius:999px;padding:6px;\nbox-shadow:0 16px 40px rgba(0,0,0,.5)}\n.bottomnav.shape-rounded{border-radius:22px}\n.bottomnav.shape-square{border-radius:10px}\n.bottomnav .slider{position:absolute;top:6px;bottom:6px;left:6px;\nwidth:calc((100% - 12px)/5);border-radius:999px;background:#232b3f;border:0;box-shadow:none;outline:none;\ntransition:transform .55s cubic-bezier(.34,1.45,.5,1);will-change:transform}\n.bottomnav.shape-rounded .slider{border-radius:16px}\n.bottomnav.shape-square .slider{border-radius:7px}\n.bottomnav.anim-smooth .slider{transition:transform .38s cubic-bezier(.4,0,.2,1)}\n.bottomnav.anim-none .slider{transition:none}\n.bottomnav.pill-none .slider{background:transparent;border:0;box-shadow:none}\n.bottomnav.pill-green .slider{background:rgba(46,230,107,.14);border-color:rgba(46,230,107,.35)}\n.bottomnav.pill-cyan .slider{background:rgba(38,198,218,.16)}\n.bottomnav.pill-pink .slider{background:rgba(233,30,99,.16)}\n.bottomnav button{position:relative;z-index:1;flex:1 1 0;min-width:0;background:transparent;border:0;color:var(--dim);\nborder-radius:999px;padding:8px 2px 7px;font-size:11px;font-weight:600;\ndisplay:flex;flex-direction:column;align-items:center;gap:3px;\ntransition:color .25s}\n.bottomnav button svg{width:20px;height:20px;transition:transform .35s cubic-bezier(.34,1.56,.64,1)}\n.bottomnav button.on{color:var(--ink)}\n.bottomnav button:focus,.bottomnav button:focus-visible{outline:none;box-shadow:none}\n.bottomnav.bar-black{background:rgba(8,10,14,.96)}\n.bottomnav.bar-grey{background:rgba(42,47,56,.96)}\n.bottomnav.icon-white button.on svg{color:#fff}\n.bottomnav.icon-cyan button.on svg{color:var(--cyan)}\n.bottomnav.icon-pink button.on svg{color:var(--pink)}\n.bottomnav button.on svg{color:var(--bright);transform:translateY(-1px) scale(1.12)}\n.bottomnav.labels-off button span{display:none}\n.bottomnav.labels-off button{padding:11px 2px}\n#msg{bottom:calc(104px + env(safe-area-inset-bottom))}\n}\n@media(max-width:1100px){.stats{grid-template-columns:repeat(2,1fr)}main{padding:24px 22px 64px}}\n@media(max-width:520px){.stats{gap:10px;padding:12px}.stat{padding:14px}.stat b{font-size:20px}\n.hero h1{font-size:23px}.feeds{grid-template-columns:1fr 1fr}}\n@media(min-width:861px){.hero .top{display:none}}\n</style></head><body>\n<div id="app">Loading…</div><div id="msg"></div>\n<script>\nconst $=id=>document.getElementById(id);\nconst ICONS={\nstatus:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/></svg>\',\npersonality:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M8.5 14.5c1 1.2 2.2 1.8 3.5 1.8s2.5-.6 3.5-1.8M9 9.5h.01M15 9.5h.01"/></svg>\',\nbehaviour:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 8h10M18 8h2M4 16h4M12 16h8"/><circle cx="16" cy="8" r="2.4"/><circle cx="10" cy="16" r="2.4"/></svg>\',\ncharts:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 17l5-6 4 3 6-8"/><path d="M15 6h3v3"/></svg>\',\nsession:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-3.5 4.5-5 8-5s6.5 1.5 8 5"/></svg>\',\nsearch:\'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>\'};\nconst TABS=[[\'status\',\'Status\'],[\'personality\',\'Personality\'],\n[\'behaviour\',\'Behaviour\'],[\'charts\',\'Charts\'],[\'session\',\'Session\']];\nlet tab=sessionStorage.getItem(\'tab\')||\'status\', query=\'\';\nasync function api(path,body){const r=await fetch(path,{method:body?\'POST\':\'GET\',\nheaders:{\'Content-Type\':\'application/json\'},\nbody:body?JSON.stringify(body):undefined});return r.json()}\nfunction seg(key,val,opts){return \'<div class="seg">\'+opts.map(o=>\n`<button class="${String(val)===String(o)?\'on\':\'\'}" onclick="set(\'${key}\',${typeof o===\'number\'?o:`\'${o}\'`})">${o}</button>`\n).join(\'\')+\'</div>\'}\nfunction tog(key,val){return \'<div class="seg">\'+\n`<button class="${val?\'on\':\'\'}" onclick="set(\'${key}\',true)">On</button>`+\n`<button class="${!val?\'on\':\'\'}" onclick="set(\'${key}\',false)">Off</button></div>`}\nfunction row(lbl,hint,ctl){const show=!query||\n(lbl+\' \'+hint).toLowerCase().includes(query);\nreturn `<div class="row${show?\'\':\' hide\'}"><div>\n<div class="lbl">${lbl}</div><div class="hint">${hint}</div></div>${ctl}</div>`}\nlet toastT;function toast(t){$(\'msg\').textContent=t;$(\'msg\').classList.add(\'show\');\nclearTimeout(toastT);toastT=setTimeout(()=>$(\'msg\').classList.remove(\'show\'),1900)}\nlet pendingSet=null,pendingT=null;\nasync function set(key,val){\nif(window.innerWidth<760){\n const id=key+\'=\'+val;\n if(pendingSet!==id){pendingSet=id;toast(\'Tap again to confirm this change\');\n  clearTimeout(pendingT);pendingT=setTimeout(()=>pendingSet=null,3000);return}\n pendingSet=null}\nawait api(\'/api/settings\',{[key]:val});\ntoast(\'Saved. Applies from the next reply.\');load()}\nfunction setUsage(t){try{localStorage.setItem(\'usageType\',t)}catch(e){}load()}\nasync function announce(){const v=$(\'announce\').value.trim();if(!v)return;const r=await api(\'/api/action\',{action:\'announce\',text:v});alert(r.ok?\'Sent to #general-chat\':\'Could not send\');if(r.ok)$(\'announce\').value=\'\'}\nasync function testReply(){const v=$(\'testq\').value.trim();if(!v)return;$(\'testout\').textContent=\'Thinking…\';const r=await api(\'/api/action\',{action:\'test_reply\',text:v});$(\'testout\').textContent=r.reply||\'No reply\'}\nasync function brainTest(){const b=$(\'braintest\'),o=$(\'brainout\');\nb.disabled=true;b.textContent=\'Testing…\';o.textContent=\'\';\nconst r=await api(\'/api/action\',{action:\'brain_test\'});\nb.disabled=false;b.textContent=\'Test brains\';\no.textContent=Object.entries(r.brains||{}).map(([n,v])=>\nn+\': \'+(v.ok?\'OK \'+v.ms+\'ms\':\'down (\'+v.note+\')\')).join(\' · \')}\nasync function act(a){await api(\'/api/action\',{action:a});toast(\'Done.\');load()}\nfunction go(t){const hadQuery=!!query;tab=t;query=\'\';\nsessionStorage.setItem(\'tab\',t);\nconst nav=document.querySelector(\'.bottomnav\');\nif(nav&&!hadQuery){\nconst i=TABS.findIndex(x=>x[0]===t);\nconst sl=nav.querySelector(\'.slider\');\nif(sl)sl.style.transform=\'translateX(\'+(i*100)+\'%)\';\ndocument.querySelectorAll(\'nav button\').forEach((b,j)=>\nb.classList.toggle(\'on\',TABS[j%5][0]===t));\ndocument.querySelectorAll(\'section\').forEach((s,j)=>\ns.classList.toggle(\'on\',TABS[j][0]===t));\nconst q=$(\'q\');if(q)q.value=\'\';\nwindow.scrollTo({top:0,behavior:\'smooth\'});return}\nload();window.scrollTo({top:0,behavior:\'smooth\'})}\nfunction find(q){query=q.trim().toLowerCase();load(true)}\nconst brand=`<div class="brand"><img src="/avatar.jpg" alt="PepeLord">\n<div><div class="word">Tradingo <span class="x">×</span>\n<span class="pl">PepeLord</span></div>\n<div class="tag">Admin dashboard</div></div></div>`;\nasync function load(keepFocus){const s=await api(\'/api/status\');\nif(s.login){$(\'app\').innerHTML=`<div class="loginwrap"><div class="login">\n${brand}<div class="candles"><i style="height:12px;background:#26c6da"></i><i style="height:18px;background:#26c6da"></i><i style="height:10px;background:#e91e63"></i><i style="height:22px;background:#26c6da"></i><i style="height:15px;background:#e91e63"></i><i style="height:26px;background:#26c6da"></i><i style="height:19px;background:#26c6da"></i><i style="height:13px;background:#e91e63"></i><i style="height:28px;background:#26c6da"></i></div>\n<h1>Welcome back</h1>\n<p>Admin only. Enter the dashboard password to manage PepeLord.</p>\n<div class="err" id="err"></div>\n<label for="pw">Password</label>\n<div class="pwwrap"><input type="password" id="pw" placeholder="Enter password" autocomplete="current-password">\n<button type="button" class="eye" id="eye" aria-label="Hold to show password"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg></button></div>\n<button class="btn primary" id="signin" onclick="login()">Sign in</button>\n<div class="foot">Hold the eye to peek at your password.</div>\n<div class="credit">Developed by <a href="https://yallahhabibi.is-a.dev/" target="_blank" rel="noopener">Yallah Habibi</a></div>\n</div></div>`;\nconst pw=$(\'pw\'),eye=$(\'eye\');\nconst show=v=>{pw.type=v?\'text\':\'password\';eye.classList.toggle(\'on\',v)};\neye.addEventListener(\'pointerdown\',e=>{e.preventDefault();show(true)});\n[\'pointerup\',\'pointerleave\',\'pointercancel\'].forEach(ev=>eye.addEventListener(ev,()=>show(false)));\npw.addEventListener(\'keydown\',e=>{if(e.key===\'Enter\')login()});\npw.addEventListener(\'input\',()=>$(\'err\').classList.remove(\'show\'));\npw.focus();return}\nconst st=s.settings;\nconst feed=(n,ok)=>`<div class="feed"><small>${n}</small><b class="${ok?\'set\':\'miss\'}">${ok?\'Connected\':\'Missing\'}</b></div>`;\nconst navBtns=TABS.map(([k,l])=>\n`<button class="${tab===k&&!query?\'on\':\'\'}" onclick="go(\'${k}\')">${ICONS[k]}<span>${l}</span></button>`).join(\'\');\nconst navCls=\'bottomnav shape-\'+(st.nav_shape||\'pill\')+\' anim-\'+(st.nav_anim||\'elastic\')\n+\' pill-\'+((st.nav_pill===\'outline\'?\'none\':st.nav_pill)||\'none\')+\' bar-\'+(st.nav_bar||\'dark\')+\' icon-\'+(st.nav_icon||\'green\')+(st.nav_labels===false?\' labels-off\':\'\');\nconst navIdx=Math.max(0,TABS.findIndex(x=>x[0]===tab));\nconst sec=(k,title,body)=>`<section class="${query||tab===k?\'on\':\'\'}">\n<h2>${title}</h2><div class="panel">${body}</div></section>`;\nconst txt=(key,id,val,max,ph)=>`<span class="inline">\n<input type="text" id="${id}" maxlength="${max}" placeholder="${ph}"\nvalue="${String(val||\'\').replaceAll(\'"\',\'&quot;\')}">\n<button class="btn" onclick="set(\'${key}\',$(\'${id}\').value)">Save</button></span>`;\nconst num=(key,id,val,min,max)=>`<span class="inline">\n<input type="number" id="${id}" min="${min}" max="${max}" value="${val}">\n<button class="btn" onclick="set(\'${key}\',+$(\'${id}\').value)">Save</button></span>`;\n$(\'app\').innerHTML=`<div class="layout">\n<aside class="side">${brand}<nav>${navBtns}</nav>\n<div class="foot"><span class="pill"><span class="dot${s.online?\'\':\' off\'}"></span>\n${s.online?\'Bot online\':\'Bot offline\'}</span><br><br>Up ${s.uptime} · ${s.latency} ms\n<div class="credit">Developed by <a href="https://yallahhabibi.is-a.dev/" target="_blank" rel="noopener">Yallah Habibi</a></div>\n</div></aside>\n<main><div class="hero"><div class="top">${brand}</div>\n<div><h1>Bot controls</h1>\n<p>${s.online?\'PepeLord is online\':\'PepeLord is offline\'} · changes apply live, no restart.</p></div>\n<div class="search">${ICONS.search}\n<input id="q" type="text" placeholder="Search controls…" value="${query.replaceAll(\'"\',\'&quot;\')}"\noninput="find(this.value)"></div></div>\n${sec(\'status\',\'Status\',`<div class="stats">\n<div class="stat"><b>${s.latency} ms</b><span>Discord latency</span></div>\n<div class="stat"><b>${s.uptime}</b><span>Uptime</span></div>\n<div class="stat"><b>${s.chats}</b><span>Remembered chats</span></div>\n<div class="stat"><b>${s.guilds}</b><span>Servers</span></div>\n<div class="stat"><b>${(s.stats||{}).replies||0}</b><span>Replies sent</span></div>\n<div class="stat"><b>${(s.stats||{}).charts||0}</b><span>Charts served</span></div>\n<div class="stat"><b>${(s.stats||{}).reactions||0}</b><span>Reactions</span></div>\n<div class="stat"><b>${(s.stats||{}).gifs||0}</b><span>GIFs dropped</span></div></div>\n<div class="sess" id="sess"></div>\n<div class="feeds">${feed(\'Gemini\',s.gemini)}${feed(\'Groq backup\',s.groq)}${feed(\'OpenRouter backup\',s.openrouter)}\n${feed(\'TwelveData\',s.twelvedata)}<div class="feed"><small>Mode</small><b class="set">${s.mode||st.mode}</b></div>\n<div class="feed"><small>Replies</small>${s.paused?\'<b class="miss">Paused</b>\':\'<b class="set">Replying</b>\'}</div>\n<div class="feed"><small>Learning</small><b class="set">${s.learn_seen||0} msgs · ${s.learned_users||0} people</b></div></div>\n${(s.hot_topics&&s.hot_topics.length)?\'<div class="chips"><span class="chips-label">Hot topics in chat</span>\'+s.hot_topics.map(([k,v])=>\'<span>\'+k.toUpperCase()+\' · \'+v+\' mention\'+(v>1?\'s\':\'\')+\'</span>\').join(\'\')+\'</div>\':\'\'}\n<div class="usage" id="usage"></div>\n<div class="quick"><button class="btn" onclick="set(\'paused\',${!st.paused})">${st.paused?\'Resume replies\':\'Pause replies\'}</button>\n<button class="btn" onclick="load()">Refresh status</button>\n<button class="btn" id="braintest" onclick="brainTest()">Test brains</button>\n<span id="brainout" class="legend"></span></div>`)}\n${sec(\'personality\',\'Personality\',\nrow(\'Sarcasm level\',\'Mild teasing, moderate wit, or full savage roast.\',\nseg(\'mode\',st.mode,[\'mild\',\'full\',\'savage\']))+\nrow(\'Reply length\',\'Short is one line under 20 words. Medium allows 2 to 3 sentences.\',\nseg(\'length\',st.length,[\'short\',\'medium\']))+\nrow(\'Slang\',\'How much chat slang slips into replies.\',\nseg(\'slang\',st.slang,[\'none\',\'light\',\'normal\']))+\nrow(\'Humble mode\',\'On: laughs off pokes and avoids fights. Off: roasts back straight away.\',\ntog(\'humble\',st.humble))+\nrow(\'Warmth\',\'How warm he sounds under the wit. Chill is deadpan, warm is encouraging.\',\nseg(\'warmth\',st.warmth||\'normal\',[\'chill\',\'normal\',\'warm\']))+\nrow(\'Emojis in replies\',\'How often an emoji rides along with a reply.\',\nseg(\'emoji\',st.emoji||\'sometimes\',[\'none\',\'sometimes\',\'often\']))+\nrow(\'Trading focus\',\'Which method he leans on first in trading answers.\',\nseg(\'trading_focus\',st.trading_focus||\'balanced\',[\'smc\',\'balanced\',\'priceaction\']))+\nrow(\'Roast target\',\'Roast the plan only, the person lightly, or both.\',seg(\'roast_target\',st.roast_target||\'plan\',[\'plan\',\'person\',\'both\']))+\nrow(\'Admin mode\',\'AJ and Crowley both get extra respect, no roasting them.\',tog(\'admin_mode\',st.admin_mode!==false))+\nrow(\'Catchphrase\',\'End replies with gg / skill issue style lines.\',seg(\'catchphrase\',st.catchphrase||\'sometimes\',[\'never\',\'sometimes\',\'often\']))+\nrow(\'Confidence\',\'Careful hedges, sure sounds direct. Never promises profit.\',seg(\'confidence\',st.confidence||\'balanced\',[\'careful\',\'balanced\',\'sure\']))+\nrow(\'Question style\',\'Direct answer, or ask timeframe/style first on trading questions.\',seg(\'question_style\',st.question_style||\'direct\',[\'direct\',\'ask\']))+\nrow(\'Language mix\',\'English only, or a little desi slang mixed in.\',seg(\'language_mix\',st.language_mix||\'english\',[\'english\',\'desi\']))+\nrow(\'Mood of day\',\'Set his mood: normal, happy, tired or savage.\',seg(\'mood\',st.mood||\'normal\',[\'normal\',\'happy\',\'tired\',\'savage\']))+\nrow(\'Extra instructions\',\'Anything else the bot must always follow, in your words.\',\ntxt(\'extra_instructions\',\'extra\',st.extra_instructions,300,\'e.g. call everyone trader\'))+\nrow(\'Banned words\',\'Words the bot must never use, comma separated.\',\ntxt(\'banned_words\',\'banned\',st.banned_words,200,\'word1, word2\')))}\n${sec(\'behaviour\',\'Behaviour\',\nrow(\'Self-learning\',\'Watch server chat and learn people, topics and slang over time. Replies only when tagged, learning is silent.\',tog(\'learning\',st.learning))+\nrow(\'Pause replies\',\'Bot stays online but says nothing.\',tog(\'paused\',st.paused))+\nrow(\'DM replies\',\'Answer people who message the bot directly.\',tog(\'dm_replies\',st.dm_replies))+\nrow(\'Reply without tag\',\'Also answer when someone replies to a bot message, no tag needed.\',\ntog(\'reply_to_bot\',st.reply_to_bot))+\nrow(\'Reactions\',\'Emoji reaction on messages that tag the bot.\',tog(\'reactions\',st.reactions))+\nrow(\'Funny GIFs\',\'Sometimes drop a Pepe GIF under the reply, matching the mood.\',tog(\'gifs\',st.gifs))+\nrow(\'GIF chance\',\'How often a GIF shows up with a reply.\',\nseg(\'gif_chance\',st.gif_chance,[10,20,35,50]))+\nrow(\'Typing indicator\',\'Show “PepeLord is typing…” while it thinks.\',tog(\'typing\',st.typing))+\nrow(\'Brain\',\'Auto tries Gemini first, Groq if it fails.\',\nseg(\'brain\',st.brain,[\'auto\',\'gemini\',\'groq\']))+\nrow(\'Rate limit\',\'Replies allowed per user per minute.\',\nnum(\'rate_limit\',\'rl\',st.rate_limit,1,30))+\nrow(\'Memory size\',\'Past messages remembered per person, per channel.\',\nnum(\'memory_size\',\'mem\',st.memory_size,0,24))+\nrow(\'Reaction chance\',\'How often a tagged message gets an emoji reaction.\',\nseg(\'reaction_chance\',st.reaction_chance??100,[25,50,75,100]))+\nrow(\'Ping author\',\'Ping the person when replying, so they get a notification.\',\ntog(\'ping_author\',!!st.ping_author))+\nrow(\'Reply delay\',\'Wait before answering, feels human. Seconds.\',seg(\'reply_delay\',st.reply_delay??0,[0,2,5]))+\nrow(\'GIF mood\',\'All moods, or funny GIFs only.\',seg(\'gif_mood\',st.gif_mood||\'all\',[\'all\',\'funny\']))+\nrow(\'Reaction type\',\'Emoji reaction, GIF under reply, or both.\',seg(\'reaction_type\',st.reaction_type||\'emoji\',[\'emoji\',\'gif\',\'both\']))+\nrow(\'Channel lock\',\'Only reply in #general-chat, ignore other channels.\',tog(\'channel_lock\',!!st.channel_lock))+\nrow(\'Quiet hours\',\'Night: no replies midnight to 6am New York.\',seg(\'quiet_hours\',st.quiet_hours||\'off\',[\'off\',\'night\']))+\nrow(\'Muted users\',\'Names or IDs the bot ignores, comma separated.\',txt(\'muted_users\',\'muted\',st.muted_users,300,\'name1, name2\'))+\nrow(\'Announce\',\'Send a message to #general-chat as the bot.\',\'<span class="inline"><input id="announce" maxlength="1500" placeholder="message to send"><button class="btn" onclick="announce()">Send</button></span>\')+\nrow(\'Test reply\',\'See what the bot would answer, without Discord.\',\'<span class="inline"><input id="testq" maxlength="500" placeholder="ask something"><button class="btn" onclick="testReply()">Test</button></span><div id="testout" class="legend"></div>\')+\nrow(\'Status text\',\'Shown under the bot name as Listening to …\',\ntxt(\'presence\',\'pres\',st.presence,60,\'your bad takes\')))}\n${sec(\'charts\',\'Charts\',\nrow(\'Charts\',\'/chart command and tagged chart requests.\',tog(\'charts\',st.charts))+\nrow(\'Default style\',\'Used when a tagged request names no style.\',\nseg(\'chart_style\',st.chart_style,[\'dark\',\'light\']))+\nrow(\'Default timeframe\',\'Used when a tagged request names no timeframe.\',\nseg(\'chart_tf\',st.chart_tf,[\'15m\',\'1h\',\'4h\',\'1d\']))+\nrow(\'Default candles\',\'How many candles a tagged chart shows.\',\nseg(\'chart_candles\',st.chart_candles,[50,90,150,200]))+\nrow(\'Default indicator\',\'Shown on tagged charts when none is named.\',\nseg(\'chart_indicator\',st.chart_indicator,[\'none\',\'ema\',\'rsi\',\'volume\']))+\nrow(\'Grid lines\',\'Background grid on tagged charts. The ng flag still wins.\',\ntog(\'chart_grid\',st.chart_grid!==false))+\nrow(\'Wide by default\',\'Tagged charts come ultra-wide with 150 candles.\',\ntog(\'chart_wide\',!!st.chart_wide))+\nrow(\'Chart caption\',\'Funny adds a line under the price. Plain is price only.\',\nseg(\'chart_caption\',st.chart_caption||\'funny\',[\'funny\',\'plain\'])))}\n${sec(\'session\',\'Session\',\nrow(\'Nav shape\',\'Mobile navigation bar corners: full pill, rounded or square.\',\nseg(\'nav_shape\',st.nav_shape||\'pill\',[\'pill\',\'rounded\',\'square\']))+\nrow(\'Nav pill colour\',\'Colour of the sliding pill behind the active tab.\',\nseg(\'nav_pill\',(st.nav_pill===\'outline\'?\'none\':st.nav_pill)||\'none\',[\'none\',\'panel\',\'green\',\'cyan\',\'pink\']))+\nrow(\'Nav animation\',\'How the pill slips from one tab to another.\',\nseg(\'nav_anim\',st.nav_anim||\'elastic\',[\'elastic\',\'smooth\',\'none\']))+\nrow(\'Nav labels\',\'Show tab names under the icons on mobile.\',\ntog(\'nav_labels\',st.nav_labels!==false))+\nrow(\'Nav bar colour\',\'Background of the whole mobile bar.\',\nseg(\'nav_bar\',st.nav_bar||\'dark\',[\'dark\',\'black\',\'grey\']))+\nrow(\'Active icon colour\',\'Colour of the icon on the tab you are on.\',\nseg(\'nav_icon\',st.nav_icon||\'green\',[\'green\',\'white\',\'cyan\',\'pink\']))+\nrow(\'Clear memory\',\'Forget every ongoing chat. Settings stay.\',\n\'<button class="btn danger" onclick=act("clear_memory")>Clear memory</button>\')+\nrow(\'Clear learning\',\'Forget everything learned from watching chat.\',\n\'<button class="btn danger" onclick=act("clear_learning")>Clear learning</button>\')+\nrow(\'Sign out\',\'End this dashboard session.\',\n\'<button class="btn" onclick=act("logout")>Sign out</button>\'))}\n<div class="empty" id="empty">No control matches that search.</div>\n</main></div>\n<nav class="${navCls}"><i class="slider" style="transform:translateX(${navIdx*100}%)"></i>${navBtns}</nav>`;\nconst uEl=$(\'usage\');if(uEl){\nconst MON=[\'Jan\',\'Feb\',\'Mar\',\'Apr\',\'May\',\'Jun\',\'Jul\',\'Aug\',\'Sep\',\'Oct\',\'Nov\',\'Dec\'];\nconst days=[];const today=new Date();\nfor(let i=13;i>=0;i--){const d=new Date(today);d.setDate(today.getDate()-i);\nconst key=d.toISOString().slice(0,10);const v=(s.usage||{})[key]||{};\ndays.push({key,label:d.getDate()+\' \'+MON[d.getMonth()],replies:v.replies||0,charts:v.charts||0})}\nconst max=Math.max(4,...days.map(d=>d.replies+d.charts));\nlet type=\'bars\';try{type=localStorage.getItem(\'usageType\')||\'bars\'}catch(e){}\nconst W=920,H=260,L=44,R=14,T=18,B=36,PW=W-L-R,PH=H-T-B;\nconst y=v=>T+PH-(v/max)*PH;\nlet grid=\'\';\nfor(let i=0;i<=4;i++){const v=Math.round(max*i/4),yy=y(v);\ngrid+=\'<line x1="\'+L+\'" y1="\'+yy+\'" x2="\'+(W-R)+\'" y2="\'+yy+\'" stroke="#252e47" stroke-width="1"/>\'\n+\'<text x="\'+(L-8)+\'" y="\'+(yy+4)+\'" fill="#98a3b3" font-size="11" text-anchor="end">\'+v+\'</text>\'}\nlet body=\'\';\nif(type===\'bars\'){const bw=PW/days.length;\ndays.forEach((d,i)=>{const x=L+i*bw+bw*0.22,w=bw*0.56;\nconst rh=(d.replies/max)*PH,ch=(d.charts/max)*PH;\nbody+=\'<rect x="\'+x+\'" y="\'+y(d.replies)+\'" width="\'+w+\'" height="\'+rh+\'" rx="3" fill="#0fa35c"><title>\'+d.label+\': \'+d.replies+\' replies, \'+d.charts+\' charts</title></rect>\'\n+(d.charts?\'<rect x="\'+x+\'" y="\'+y(d.replies+d.charts)+\'" width="\'+w+\'" height="\'+ch+\'" rx="3" fill="#26c6da"><title>\'+d.label+\': \'+d.charts+\' charts</title></rect>\':\'\')\n+((d.replies+d.charts)?\'<text x="\'+(x+w/2)+\'" y="\'+(y(d.replies+d.charts)-6)+\'" fill="#edf1f5" font-size="11" font-weight="600" text-anchor="middle">\'+(d.replies+d.charts)+\'</text>\':\'\')})}\nelse{const px=i=>L+PW*i/(days.length-1);\nconst line=k=>days.map((d,i)=>(i?\'L\':\'M\')+px(i).toFixed(1)+\' \'+y(d[k]).toFixed(1)).join(\' \');\nif(type===\'area\')body+=\'<path d="\'+line(\'replies\')+\' L\'+px(days.length-1)+\' \'+y(0)+\' L\'+px(0)+\' \'+y(0)+\' Z" fill="rgba(15,163,92,.25)"/>\';\nbody+=\'<path d="\'+line(\'replies\')+\'" fill="none" stroke="#2ee66b" stroke-width="2.5" stroke-linejoin="round"/>\'\n+\'<path d="\'+line(\'charts\')+\'" fill="none" stroke="#26c6da" stroke-width="2.5" stroke-linejoin="round"/>\'\n+days.map((d,i)=>\'<circle cx="\'+px(i)+\'" cy="\'+y(d.replies)+\'" r="3.5" fill="#2ee66b"><title>\'+d.label+\': \'+d.replies+\' replies</title></circle>\'\n+\'<circle cx="\'+px(i)+\'" cy="\'+y(d.charts)+\'" r="3.5" fill="#26c6da"><title>\'+d.label+\': \'+d.charts+\' charts</title></circle>\').join(\'\')}\nconst labels=days.map((d,i)=>{const x=type===\'bars\'?L+(i+0.5)*(PW/days.length):L+PW*i/(days.length-1);\nreturn \'<text x="\'+x+\'" y="\'+(H-12)+\'" fill="#98a3b3" font-size="10.5" text-anchor="middle">\'+d.label+\'</text>\'}).join(\'\');\nconst totR=days.reduce((a,d)=>a+d.replies,0),totC=days.reduce((a,d)=>a+d.charts,0);\nuEl.innerHTML=\'<div class="uhead"><span class="legend">Usage, last 14 days · \'+totR+\' replies · \'+totC+\' charts</span>\'\n+\'<span class="useg">\'+[\'bars\',\'line\',\'area\'].map(t=>\'<button class="\'+(type===t?\'on\':\'\')+\'" onclick="setUsage(\\\'\'+t+\'\\\')">\'+t[0].toUpperCase()+t.slice(1)+\'</button>\').join(\'\')+\'</span></div>\'\n+\'<svg viewBox="0 0 \'+W+\' \'+H+\'" role="img" aria-label="Usage chart">\'+grid+body+labels+\'</svg>\'\n+\'<div class="ulegend"><span><i style="background:#0fa35c"></i>Replies</span><span><i style="background:#26c6da"></i>Charts</span></div>\'}\nconst sessEl=$(\'sess\');if(sessEl){const now=new Date();\nconst ny=new Date(now.toLocaleString(\'en-US\',{timeZone:\'America/New_York\'}));\nconst utc=new Date(now.toLocaleString(\'en-US\',{timeZone:\'UTC\'}));\nconst mins=utc.getHours()*60+utc.getMinutes(), day=utc.getDay();\nconst wk=day>0&&day<6;\nconst S=[[\'Asia\',0,540],[\'London\',480,1020],[\'New York\',780,1320]];\nsessEl.innerHTML=\'<span class="open">New York \'+ny.toLocaleTimeString(\'en-US\',{hour:\'2-digit\',minute:\'2-digit\'})+\' UTC-5</span>\'\n+S.map(([n,a,b])=>{const open=wk&&mins>=a&&mins<b;\nreturn \'<span class="\'+(open?\'open\':\'\')+\'">\'+n+\' \'+(open?\'open\':\'closed\')+\'</span>\'}).join(\'\')}\nif(query&&!document.querySelector(\'.row:not(.hide)\'))$(\'empty\').style.display=\'block\';\nif(keepFocus){const q=$(\'q\');q.focus();\nq.setSelectionRange(q.value.length,q.value.length)}}\nasync function login(){const b=$(\'signin\');b.disabled=true;b.textContent=\'Checking…\';\nconst r=await api(\'/api/login\',{password:$(\'pw\').value});\nif(r.ok){load();return}\nb.disabled=false;b.textContent=\'Sign in\';\nconst e=$(\'err\');e.textContent=r.locked?\'Too many wrong tries. Wait a few minutes and try again.\':\'Wrong password. Check it and try again.\';\ne.classList.remove(\'show\');void e.offsetWidth;e.classList.add(\'show\');\n$(\'pw\').select()}\nload();\n</script></body></html>\n'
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
            "chats": len(bot.memory), "learned_users": len(getattr(bot, "learn_users", {}) or {}), "learn_seen": getattr(bot, "learn_seen", 0),
            "guilds": len(bot.guilds),
            "gemini": bool(bot.brain and bot.brain.gemini_key),
            "groq": bool(bot.brain and bot.brain.groq_key),
            "twelvedata": bool(os.getenv("TWELVEDATA_API_KEY", "").strip()),
            "oanda": bool(os.getenv("OANDA_API_TOKEN", "").strip()),
            "openrouter": bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
            "settings": bot.settings,
            "stats": getattr(bot, "stats", {}), "usage": getattr(bot, "usage", {}),
            "hot_topics": sorted((bot.learn_server_topics() if hasattr(bot, "learn_server_topics") else {}).items(), key=lambda x: -x[1])[:6],
            "mode": bot.settings.get("mode"), "paused": bot.settings.get("paused"),
        })

    attempts: dict[str, list[float]] = {}

    async def login(request):
        ip = request.remote or "?"
        now = time.time()
        tries = [t for t in attempts.get(ip, []) if now - t < 600]
        if len(tries) >= 8:
            return web.json_response({"ok": False, "locked": True}, status=429)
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
            elif key in ("paused", "reactions", "charts", "humble",
                         "typing", "dm_replies", "reply_to_bot", "gifs", "learning", "nav_labels"):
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
            elif key == "chart_candles" and int(value) in (50, 90, 150, 200):
                bot.settings[key] = int(value)
            elif key == "chart_indicator" and value in (
                    "none", "ema", "ema+rsi", "ema+volume", "rsi", "volume"):
                bot.settings[key] = value
            elif key == "gif_chance" and int(value) in (10, 20, 35, 50):
                bot.settings[key] = int(value)
            elif key == "extra_instructions":
                bot.settings[key] = str(value)[:300]
            elif key == "banned_words":
                bot.settings[key] = str(value)[:200]
            elif key == "nav_shape" and value in ("pill", "rounded", "square"):
                bot.settings[key] = value
            elif key == "nav_pill" and value in ("panel", "none", "green", "cyan", "pink"):
                bot.settings[key] = value
            elif key == "nav_anim" and value in ("elastic", "smooth", "none"):
                bot.settings[key] = value
            elif key == "nav_bar" and value in ("dark", "black", "grey"):
                bot.settings[key] = value
            elif key == "nav_icon" and value in ("green", "white", "cyan", "pink"):
                bot.settings[key] = value
            elif key == "warmth" and value in ("chill", "normal", "warm"):
                bot.settings[key] = value
            elif key == "emoji" and value in ("none", "sometimes", "often"):
                bot.settings[key] = value
            elif key == "trading_focus" and value in ("smc", "balanced", "priceaction"):
                bot.settings[key] = value
            elif key == "reaction_chance" and int(value) in (25, 50, 75, 100):
                bot.settings[key] = int(value)
            elif key in ("ping_author", "chart_grid", "chart_wide"):
                bot.settings[key] = bool(value)
            elif key == "chart_caption" and value in ("funny", "plain"):
                bot.settings[key] = value
            elif key == "reply_delay" and int(value) in (0, 2, 5):
                bot.settings[key] = int(value)
            elif key == "gif_mood" and value in ("all", "funny"):
                bot.settings[key] = value
            elif key == "reaction_type" and value in ("emoji", "gif", "both"):
                bot.settings[key] = value
            elif key == "channel_lock":
                bot.settings[key] = bool(value)
            elif key == "quiet_hours" and value in ("off", "night"):
                bot.settings[key] = value
            elif key == "muted_users":
                bot.settings[key] = str(value)[:300]
            elif key == "roast_target" and value in ("plan", "person", "both"):
                bot.settings[key] = value
            elif key == "admin_mode":
                bot.settings[key] = bool(value)
            elif key == "catchphrase" and value in ("never", "sometimes", "often"):
                bot.settings[key] = value
            elif key == "confidence" and value in ("careful", "balanced", "sure"):
                bot.settings[key] = value
            elif key == "question_style" and value in ("direct", "ask"):
                bot.settings[key] = value
            elif key == "language_mix" and value in ("english", "desi"):
                bot.settings[key] = value
            elif key == "mood" and value in ("normal", "happy", "tired", "savage"):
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
        elif data.get("action") == "clear_learning":
            bot.clear_learning()
        elif data.get("action") == "brain_test":
            results = await bot.brain.health() if bot.brain else {}
            return web.json_response({"ok": True, "brains": results})
        elif data.get("action") == "announce":
            text = str(data.get("text", ""))[:1500].strip()
            channel = bot.get_channel(784491310433828895)
            if not text or channel is None:
                return web.json_response({"ok": False, "error": "channel not found"})
            await channel.send(text)
            return web.json_response({"ok": True})
        elif data.get("action") == "test_reply":
            text = str(data.get("text", ""))[:500].strip()
            if not text:
                return web.json_response({"ok": False})
            reply = await bot.reply_to(0, None, 0, "Admin", text)
            return web.json_response({"ok": True, "reply": reply})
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
    app.router.add_get("/favicon.ico", lambda r: web.FileResponse(
        os.path.join(here, "assets", "avatar.jpg")))
    app.router.add_get("/manifest.json", lambda r: web.json_response({
        "name": "PepeLord Admin", "short_name": "PepeLord",
        "start_url": "/", "display": "standalone",
        "background_color": "#111521", "theme_color": "#111521",
        "icons": [{"src": "/avatar.jpg", "sizes": "1024x1024",
                   "type": "image/jpeg"}]}))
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
