"""Spotify control (Web API). Needs SPOTIFY_CLIENT_ID/SECRET in .env and a Premium account."""
from __future__ import annotations

import time

from .. import config
from .registry import tool

_sp = None
SCOPE = ("user-modify-playback-state user-read-playback-state user-read-currently-playing "
         "playlist-read-private user-library-read")


def _client():
    global _sp
    if _sp is not None:
        return _sp
    if not (config.SPOTIFY_CLIENT_ID and config.SPOTIFY_CLIENT_SECRET):
        raise RuntimeError("Spotify isn't set up. Add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to .env (see README).")
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth

    auth = SpotifyOAuth(client_id=config.SPOTIFY_CLIENT_ID, client_secret=config.SPOTIFY_CLIENT_SECRET,
                        redirect_uri=config.SPOTIFY_REDIRECT, scope=SCOPE, open_browser=True,
                        cache_path=str(config.DATA_DIR / ".spotify_cache"))
    _sp = spotipy.Spotify(auth_manager=auth, requests_timeout=10)
    return _sp


def _device(sp) -> str | None:
    """Return an active device id, waking the first available one if needed."""
    devices = sp.devices().get("devices", [])
    for d in devices:
        if d.get("is_active"):
            return d["id"]
    if devices:
        sp.transfer_playback(devices[0]["id"], force_play=False)
        time.sleep(0.8)
        return devices[0]["id"]
    return None


def _no_device() -> str:
    return "No Spotify device is available. Open the Spotify app on this PC first (try open_app Spotify), then ask again."


@tool(category="music", timeout=40)
def spotify_play(query: str, kind: str = "track") -> str:
    """Search Spotify and play a song, album, playlist or artist.

    Args:
        query: What to play, e.g. 'Blinding Lights The Weeknd' or 'chill lofi'.
        kind: track, album, playlist or artist.
    """
    sp = _client()
    kind = kind if kind in ("track", "album", "playlist", "artist") else "track"
    res = sp.search(q=query, type=kind, limit=1)
    items = (res.get(kind + "s") or {}).get("items") or []
    items = [i for i in items if i]
    if not items:
        return f"Spotify has no {kind} matching '{query}'."
    item = items[0]
    dev = _device(sp)
    if not dev:
        return _no_device()
    if kind == "track":
        sp.start_playback(device_id=dev, uris=[item["uri"]])
        who = ", ".join(a["name"] for a in item["artists"])
        return f"Playing {item['name']} by {who}."
    sp.start_playback(device_id=dev, context_uri=item["uri"])
    return f"Playing the {kind} {item['name']}."


@tool(category="music")
def spotify_control(action: str) -> str:
    """Control Spotify playback.

    Args:
        action: One of pause, resume, next, previous, shuffle_on, shuffle_off, repeat_on, repeat_off.
    """
    sp = _client()
    dev = _device(sp)
    if not dev:
        return _no_device()
    act = action.lower().strip()
    if act in ("pause", "stop"):
        sp.pause_playback(device_id=dev)
    elif act in ("resume", "play"):
        sp.start_playback(device_id=dev)
    elif act == "next":
        sp.next_track(device_id=dev)
    elif act in ("previous", "back"):
        sp.previous_track(device_id=dev)
    elif act in ("shuffle_on", "shuffle_off"):
        sp.shuffle(act.endswith("on"), device_id=dev)
    elif act in ("repeat_on", "repeat_off"):
        sp.repeat("context" if act.endswith("on") else "off", device_id=dev)
    else:
        return "Unknown action."
    return f"Spotify: {act}."


@tool(category="music")
def spotify_now_playing() -> dict:
    """Say what is playing on Spotify right now."""
    cur = _client().current_playback()
    if not cur or not cur.get("item"):
        return {"playing": False}
    item = cur["item"]
    return {"playing": bool(cur.get("is_playing")), "track": item["name"],
            "artists": ", ".join(a["name"] for a in item.get("artists", [])), "album": item.get("album", {}).get("name", "")}


@tool(category="music")
def spotify_volume(level: int) -> str:
    """Set the Spotify app volume.

    Args:
        level: 0 to 100.
    """
    sp = _client()
    dev = _device(sp)
    if not dev:
        return _no_device()
    sp.volume(max(0, min(100, level)), device_id=dev)
    return f"Spotify volume {level}%."


@tool(category="music")
def spotify_queue(query: str) -> str:
    """Add a song to the Spotify queue.

    Args:
        query: Song to add.
    """
    sp = _client()
    items = (sp.search(q=query, type="track", limit=1).get("tracks") or {}).get("items") or []
    if not items:
        return f"No song found for '{query}'."
    dev = _device(sp)
    if not dev:
        return _no_device()
    sp.add_to_queue(items[0]["uri"], device_id=dev)
    return f"Queued {items[0]['name']}."
