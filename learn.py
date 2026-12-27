"""Self-learning: topics, lessons from corrections, personal facts."""

import json
import os
import re as _re

from config import SETTINGS

LEARN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "learn.json")
TOPIC_WORDS = ("gold xauusd btc eth nas100 us30 spx eurusd gbpusd oil silver "
               "smc ict liquidity orderblock fvg bos choch support resistance "
               "supply demand scalp swing long short buy sell tp sl").split()
SLANG_WORDS = ("lol lmao bro dude nah gg rekt cooked cope salty moon lambo "
               "hodl fomo yolo smh tbh ngl fr bussin rizz sigma aura").split()
def _load_learn():
    try:
        with open(LEARN_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {"users": {}, "server": {"topics": {}, "slang": {}}, "seen": 0,
                "lessons": [], "facts": {}}
LEARN = _load_learn()
_learn_dirty = [0]
def learn_observe(user_id, user_name, text):
    if not SETTINGS.get("learning", True) or not text:
        return
    t = " " + _re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    u = LEARN["users"].setdefault(str(user_id),
        {"name": user_name, "msgs": 0, "topics": {}, "slang": {}, "len": 0})
    u["name"] = user_name; u["msgs"] += 1; u["len"] += len(text.split())
    for w in TOPIC_WORDS:
        if f" {w} " in t:
            u["topics"][w] = u["topics"].get(w, 0) + 1
            sv = LEARN["server"]["topics"]; sv[w] = sv.get(w, 0) + 1
    for w in SLANG_WORDS:
        if f" {w} " in t:
            u["slang"][w] = u["slang"].get(w, 0) + 1
            sv = LEARN["server"]["slang"]; sv[w] = sv.get(w, 0) + 1
    LEARN["seen"] += 1; _learn_dirty[0] += 1
    if _learn_dirty[0] >= 20:
        _learn_dirty[0] = 0
        try:
            with open(LEARN_FILE, "w", encoding="utf-8") as fh:
                json.dump(LEARN, fh)
        except Exception:
            pass
def _save_learn():
    try:
        tmp = LEARN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(LEARN, fh)
        os.replace(tmp, LEARN_FILE)
    except Exception:
        pass

_CORRECTION = _re.compile(
    r"\b(wrong|incorrect|not right|that'?s not|no bro|nope|actually|"
    r"i (already )?said|i told you|already told|stop asking|don'?t ask|"
    r"again\?|same mistake|you (always|keep)|read (it|properly)|"
    r"i gave|already gave|not what i|listen)\b", _re.I)
_FACT = _re.compile(
    r"\b(my name is|call me|i trade|i scalp|i swing|my timezone is|"
    r"i live in|i prefer|remember that|remember i|my style is|"
    r"i only trade|i mostly trade)\b[^.!?]{0,80}", _re.I)

def learn_from_reply(user_id, user_name, prompt, prev_reply):
    """Personal assistant memory: corrections become lessons that are
    never repeated, personal facts are kept per person."""
    if not SETTINGS.get("learning", True):
        return
    LEARN.setdefault("lessons", []); LEARN.setdefault("facts", {})
    changed = False
    if prev_reply and _CORRECTION.search(prompt or ""):
        lesson = (f"When {user_name} said '{prompt.strip()[:160]}' after you "
                  f"replied '{prev_reply.strip()[:160]}', that was a mistake. "
                  f"Do not repeat it.")
        for old in LEARN["lessons"]:
            if old["text"][:80] == lesson[:80]:
                old["count"] = old.get("count", 1) + 1
                break
        else:
            LEARN["lessons"].append({"text": lesson, "count": 1})
        LEARN["lessons"] = LEARN["lessons"][-40:]
        changed = True
    m = _FACT.search(prompt or "")
    if m:
        fact = m.group(0).strip()[:120]
        mine = LEARN["facts"].setdefault(str(user_id), [])
        if fact.lower() not in [f.lower() for f in mine]:
            mine.append(fact); del mine[:-12]; changed = True
    if changed:
        _save_learn()

def learned_context(user_id, user_name):
    if not SETTINGS.get("learning", True):
        return ""
    bits = []
    for lesson in LEARN.get("lessons", [])[-8:]:
        bits.append("LESSON, never repeat: " + lesson["text"])
    for fact in LEARN.get("facts", {}).get(str(user_id), [])[-6:]:
        bits.append(f"{user_name} told you: {fact}")
    u = LEARN["users"].get(str(user_id))
    if u and u["msgs"] >= 3:
        top = sorted(u["topics"], key=u["topics"].get, reverse=True)[:3]
        if top:
            bits.append(f"{user_name} mostly talks about {', '.join(top)}")
        sl = sorted(u["slang"], key=u["slang"].get, reverse=True)[:3]
        if sl:
            bits.append(f"their slang: {', '.join(sl)}")
        avg = u["len"] / max(u["msgs"], 1)
        bits.append("they type short" if avg < 8 else "they type detailed")
    sv = LEARN["server"]
    top = sorted(sv["topics"], key=sv["topics"].get, reverse=True)[:4]
    if top:
        bits.append(f"server hot topics lately: {', '.join(top)}")
    sl = sorted(sv["slang"], key=sv["slang"].get, reverse=True)[:4]
    if sl:
        bits.append(f"server slang in fashion: {', '.join(sl)}")
    if not bits:
        return ""
    return (" Learned from watching this server (use naturally, never "
            "mention learning): " + "; ".join(bits) + ".")


