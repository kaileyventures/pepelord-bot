"""BTC up/down prediction game: one live round, points, leaderboard."""

import json
import pathlib
import time

FILE = pathlib.Path(__file__).resolve().parent / "prediction.json"
POINTS = 10


def _num(v, default=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _normalize(data) -> dict:
    """Any hand-edited/corrupt shape becomes a safe empty game."""
    if not isinstance(data, dict):
        return {"round": None, "scores": {}}
    rnd = data.get("round")
    if not (isinstance(rnd, dict)
            and isinstance(rnd.get("votes"), dict)
            and _num(rnd.get("ends_at")) > 0
            and _num(rnd.get("start_price")) > 0):
        rnd = None
    else:
        rnd = {"channel": int(_num(rnd.get("channel"))),
               "start_price": _num(rnd["start_price"]),
               "ends_at": _num(rnd["ends_at"]),
               "minutes": max(1, int(_num(rnd.get("minutes"), 15))),
               "votes": {str(k): {"name": str(v.get("name", "?"))[:40],
                                   "dir": v.get("dir")}
                         for k, v in rnd["votes"].items()
                         if isinstance(v, dict)
                         and v.get("dir") in ("up", "down")}}
    scores = {}
    if isinstance(data.get("scores"), dict):
        for k, v in data["scores"].items():
            if isinstance(v, dict):
                scores[str(k)] = {
                    "name": str(v.get("name", "?"))[:40],
                    "points": int(_num(v.get("points"))),
                    "wins": int(_num(v.get("wins"))),
                    "played": int(_num(v.get("played")))}
    return {"round": rnd, "scores": scores}


def load(path=None) -> dict:
    try:
        return _normalize(json.loads(pathlib.Path(path or FILE).read_text()))
    except Exception:
        return {"round": None, "scores": {}}


def save(data: dict, path=None) -> None:
    path = pathlib.Path(path or FILE)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def start_round(data, channel, price, minutes=15, now=None):
    now = time.time() if now is None else now
    if data.get("round") and data["round"]["ends_at"] > now:
        return None
    minutes = max(1, min(1440, int(minutes or 15)))
    data["round"] = {"channel": int(channel), "start_price": float(price),
                     "ends_at": now + minutes * 60, "minutes": minutes,
                     "votes": {}}
    return data["round"]


def vote(data, user_id, name, direction, now=None) -> bool:
    now = time.time() if now is None else now
    rnd = data.get("round")
    if not rnd or rnd["ends_at"] <= now or direction not in ("up", "down"):
        return False
    rnd.setdefault("votes", {})[str(user_id)] = {"name": str(name)[:40], "dir": direction}
    return True


def settle(data, price, now=None):
    """Settle a due round. Returns (round, winners) or None."""
    now = time.time() if now is None else now
    rnd = data.get("round")
    if not rnd or rnd["ends_at"] > now or price is None:
        return None
    result = "up" if price > rnd["start_price"] else "down" if price < rnd["start_price"] else "flat"
    winners = []
    for uid, v in rnd["votes"].items():
        score = data["scores"].setdefault(
            uid, {"name": v["name"], "points": 0, "wins": 0, "played": 0})
        score["name"], score["played"] = v["name"], score["played"] + 1
        if v["dir"] == result:
            score["points"] += POINTS
            score["wins"] += 1
            winners.append(v["name"])
    rnd = {**rnd, "end_price": float(price), "result": result}
    data["round"] = None
    return rnd, winners


def leaderboard(data, limit=10) -> list:
    return sorted(data.get("scores", {}).values(),
                  key=lambda s: (-s["points"], -s["wins"], s["name"].lower()))[:limit]


def board_text(data) -> str:
    rows = leaderboard(data)
    if not rows:
        return "No prediction points yet bro. Start one: `start prediction 15`, then `predict up`."
    lines = ["**BTC prediction leaderboard**"]
    lines += [f"{i}. {r['name']} - {r['points']} pts ({r['wins']}/{r['played']} right)"
              for i, r in enumerate(rows, 1)]
    return "\n".join(lines)
