"""Scheduled session posts: which pairs matter in which session."""

# New York hour the session opens -> (session name, relevant pairs)
SESSION_POSTS = {
    19: ("Asia open", ["USDJPY", "AUDUSD", "XAUUSD"]),
    3: ("London open", ["GBPUSD", "EURUSD", "XAUUSD"]),
    8: ("New York open", ["XAUUSD", "NAS100", "EURUSD"]),
}
