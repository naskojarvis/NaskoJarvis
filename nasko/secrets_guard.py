"""Keeps Nasko's own secrets (API keys, tokens) from being read or mailed out by a tool."""
from __future__ import annotations

from pathlib import Path

from . import config

_NAMES = {".env", "google_token.json", "google_credentials.json", ".cache", ".spotify_cache",
          "remote_pin.txt", "remote_secret.txt", "learned.json", "meaning.db", "my_tools.json", "my_details.json", "snippets.json", "setups.json", "rules.json", "boost.json"}
_PRIVATE_DIRS = ("certs", "browser-profile", "agent-browser", "my_tools", "versions", "code_backups")   # keys and logged-in cookies inside data/


def is_secret_path(path: str | Path) -> bool:
    p = Path(path)
    try:
        p = p.resolve()
    except OSError:
        pass
    if p.name.lower() in _NAMES or p.name.lower().startswith(".env"):
        return True
    data = config.DATA_DIR.resolve()
    return any(data / d == p or data / d in p.parents for d in _PRIVATE_DIRS)
