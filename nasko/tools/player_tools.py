"""Voice control of Nasko's media player."""
from __future__ import annotations

import asyncio
import json
import webbrowser

from .. import config, llm, player as pl
from ..events import bus
from ..player import player
from .registry import tool

_COUNTRY = {"bulgaria": "BG", "българия": "BG", "germany": "DE", "france": "FR", "italy": "IT", "spain": "ES", "greece": "GR", "turkey": "TR", "uk": "GB", "england": "GB", "usa": "US", "serbia": "RS", "romania": "RO"}
SLEEPY = " Say at most three words about it. While music plays you go to sleep by yourself; the wake word still works."


def _after() -> None:
    """Music and an open microphone don't go together, so he says his line and stops listening."""
    if config.MUSIC_SLEEP:
        bus.emit("standby")


@tool(category="player", timeout=70)
async def play_song(what: str, kind: str = "song", when: str = "now") -> dict:
    """Play any song, artist, album, video, radio station, podcast, playlist or mood in Nasko's own player ('play Blinding Lights', 'пусни Азис', 'play sad songs', 'put on Radio 1').

    Args:
        what: What to play, as exact as the user said it. Empty for their most played songs.
        kind: song, mix (a mood, genre, artist or 'like this': several songs), video, radio, podcast, playlist (one of theirs) or file (on this PC).
        when: now, next or last (add to the queue).
    """
    k, q, when = kind.lower().strip(), what.strip(), when if when in ("now", "next", "last") else "now"
    if not q and k in ("song", "mix"):
        tracks = pl.fresh(await asyncio.to_thread(pl.favourites))
        if not tracks:
            return {"error": "Which song?"}
    elif k == "playlist" or (k in ("song", "mix") and pl._list(q) and q.lower() == pl._list(q)["name"].lower()):
        tracks = pl.fresh(pl.playlist(q))
        if not tracks:
            return {"error": "I have these playlists: " + (", ".join(x["name"] for x in pl.LISTS.all()) or "none yet")}
    elif k == "radio":
        code = _COUNTRY.get(q.lower())
        tracks = await asyncio.to_thread(pl.radio, "" if code else q, code or "")
        tracks = tracks or await asyncio.to_thread(pl.radio, "", "", q)
        tracks = tracks[:1] if not code else tracks[:10]
    elif k == "podcast":
        tracks = await asyncio.to_thread(pl.podcast, q)
    elif k == "file":
        tracks = await asyncio.to_thread(pl.own_files, q)
    elif k == "mix":
        about = q if not (player.now and q.lower() in ("like this", "similar", "more like this")) else f"songs like {player.now['artist']} - {player.now['title']}"
        tracks = await asyncio.to_thread(pl.suggest, about)
    else:
        hits = await asyncio.to_thread(pl.youtube, q, k == "video")
        tracks = hits[:1]
        if hits:
            player.spare[hits[0]["id"]] = hits[1:]
        else:
            webbrowser.open(pl.youtube_page(q))
            return {"result": f"I found nothing I may play here for '{q}', so I opened the search on YouTube."}
    if not tracks:
        return {"error": f"I found nothing for '{q}'."}
    shown = await player.start(tracks, when)
    t = tracks[0]
    if not shown:
        return {"error": "The player window didn't open. Is Chrome or Edge installed?"}
    if when == "now":
        _after()
    name = f"{t['title']}" + (f" by {t['artist']}" if t["artist"] else "")
    return {"result": f"{'Playing' if when == 'now' else 'Added'}: {name}" + (f" and {len(tracks) - 1} more" if len(tracks) > 1 else ""), "note": SLEEPY.strip() if when == "now" and config.MUSIC_SLEEP else ""}


@tool(category="player", timeout=30)
async def player_control(action: str, value: str = "") -> dict:
    """Control Nasko's player: pause, play, next, previous, volume, louder, quieter, seek, shuffle, repeat, endless (goes on with similar songs), like, clear, or what is playing.

    Args:
        action: play, pause, next, previous, volume, louder, quieter, seek, shuffle, repeat, endless, like, clear or status.
        value: volume: 0 to 100. seek: seconds. shuffle and endless: on or off. repeat: off, all or one.
    """
    if action.lower().strip() == "status":
        t = player.now
        return {"playing": f"{t['title']} by {t['artist'] or 'unknown'}" if t else "nothing", "paused": not player.playing, "next": [x["title"] for x in player.queue[player.at + 1:player.at + 5]], "volume": player.volume}
    return {"result": await player.command(action, value)}


@tool(confirm=lambda a: f"Delete the playlist '{a.get('name')}'?" if a.get("action") == "delete" else None, category="player", timeout=60)
async def playlist(action: str = "show", name: str = "", songs: str = "") -> dict:
    """The user's own playlists in Nasko's player: make one, add the current song or named songs, show or delete them.

    Args:
        action: show, make (from songs, a mood, or the current queue), add, remove or delete.
        name: The playlist's name.
        songs: make or add: song names separated by commas, or a wish like '20 songs for the gym'. Empty means the current song (add) or the queue (make). remove: the song.
    """
    a = action.lower().strip()
    if a == "show":
        hit = pl._list(name) if name else None
        return {"name": hit["name"], "songs": [f"{t['artist']} - {t['title']}".strip(" -") for t in hit["tracks"]][:60]} if hit else {"playlists": [f"{x['name']} ({len(x['tracks'])})" for x in pl.LISTS.all()] or "none yet"}
    if not name.strip():
        return {"error": "What is the playlist called?"}
    if a == "delete":
        hit = pl._list(name)
        if not hit:
            return {"error": "I don't have that playlist."}
        pl.LISTS.remove(hit["id"])
        await player.changed()
        return {"result": f"Deleted {hit['name']}."}
    if a == "remove":
        hit = pl._list(name)
        left = [t for t in hit["tracks"] if songs.lower().strip() not in f"{t['artist']} {t['title']}".lower()] if hit and songs.strip() else None
        if left is None or len(left) == len(hit["tracks"]):
            return {"error": "I don't see that song in there."}
        pl.LISTS.update(hit["id"], tracks=left)
        await player.changed()
        return {"result": f"Removed {len(hit['tracks']) - len(left)} from {hit['name']}."}
    if a in ("make", "add"):
        if songs.strip():
            d = json.loads(await asyncio.to_thread(llm.ask, f"The user wants these in a playlist: {songs[:2000]!r}. If they name songs, return exactly those. If it is a wish (mood, genre, number), choose fitting real, well-known songs, "
                                                            'at most 40. JSON: [{"title": "...", "artist": "..."}]', json_mode=True))
            d = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
            tracks = [pl.wish(str(x["title"]), str(x.get("artist", ""))) for x in d if isinstance(x, dict) and x.get("title")][:40]
        else:
            tracks = list(player.queue) if a == "make" else [player.now] if player.now else []
        if not tracks:
            return {"error": "Nothing is playing. Which songs?"}
        n = pl.keep(name, tracks)
        await player.changed()
        return {"result": f"{name} got {n} new song{'s' if n != 1 else ''}.", "songs": [t["title"] for t in tracks][:15]}
    return {"error": "I can show, make, add, remove or delete."}
