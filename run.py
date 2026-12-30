# SillyDev stores host variables in a .env file, so load it before bot.py.
import os
import pathlib

_BASE = pathlib.Path(__file__).resolve().parent
os.chdir(_BASE)  # state files (alerts/usage/...) live beside the code
env_file = _BASE / ".env"
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

import bot  # noqa: E402,F401  (bot.py starts on import guard below)

if __name__ == "__main__":
    bot.main()
