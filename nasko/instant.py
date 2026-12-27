"""Instant commands: short, clear orders ("volume 40", "timer 10 minutes", "отвори spotify") are understood right here, without Gemini.

They work offline, cost nothing and are quick. Anything that isn't an exact fit is left for Gemini.
"""
from __future__ import annotations

import re
from typing import Awaitable, Callable

Confirm = Callable[[str], Awaitable[bool]]
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "a": 1, "an": 1,
        "една": 1, "един": 1, "две": 2, "два": 2, "три": 3, "четири": 4, "пет": 5, "десет": 10, "петнайсет": 15, "двайсет": 20, "трийсет": 30}
_UNIT = {"s": 1, "m": 60, "h": 3600, "с": 1, "м": 60, "ч": 3600}
_MINE = {"calendar": "calendar", "to-do list": "todo", "todo list": "todo", "to-dos": "todo", "todos": "todo", "music player": "player", "player": "player", "games": "arcade", "room": "room", "nasko's room": "room", "settings": "room", "стаята": "room", "настройките": "room", "плейъра": "player", "игрите": "arcade", "notes": "notes", "automations": "automations", "clipboard": "clipboard",
         "календара": "calendar", "календар": "calendar", "бележките": "notes", "бележки": "notes", "задачите": "todo"}
_N = r"(\d{1,3}|" + "|".join(sorted(_NUM, key=len, reverse=True)) + ")"
_U = r"(seconds?|secs?|minutes?|mins?|hours?|секунд\w*|минут\w*|час\w*)"


def _n(text: str) -> int:
    return int(text) if text.isdigit() else _NUM[text]


def _song(what: str) -> dict:
    """'the radio station X' and 'video X' are said in the wish itself."""
    m = re.match(r"(?:the )?(radio(?: station)?|video|podcast|playlist|радио) (.+)", what, re.I)
    if m:
        return {"what": m[2] if m[1].lower() not in ("радио", "radio") else what, "kind": {"радио": "radio", "radio station": "radio"}.get(m[1].lower(), m[1].lower())}
    if re.search(r"\b(?:songs|music|playlist|mix|hits|песни|музика|хитове)\b", what, re.I):
        return {"what": what, "kind": "mix"}
    return {"what": what}


# (pattern, tool, how to make its arguments from the match)
_RULES: list[tuple[str, str, Callable]] = [
    (rf"(?:set |turn |put )?(?:the )?volume (?:to |at )?{_N}(?: ?%| percent)?|(?:звук|звука|сила на звука) (?:на )?{_N}(?: ?%| процента)?", "set_volume", lambda m: {"level": _n(m[1] or m[2])}),
    (r"(?:turn (?:it|the volume) up|volume up|louder|усили(?: звука| го)?|по-?силно)", "change_volume", lambda m: {"delta": 10}),
    (r"(?:turn (?:it|the volume) down|volume down|quieter|намали(?: звука| го)?|по-?тихо)", "change_volume", lambda m: {"delta": -10}),
    (r"(?:mute(?: the (?:sound|pc|volume))?|заглуши|спри звука)", "set_mute", lambda m: {"muted": True}),
    (r"(?:unmute(?: the (?:sound|pc|volume))?|пусни звука)", "set_mute", lambda m: {"muted": False}),
    (rf"(?:set |put |turn )?(?:the )?(?:screen )?brightness (?:to |at )?{_N}(?: ?%| percent)?|яркост(?:та)? (?:на )?{_N}(?: ?%| процента)?", "set_brightness", lambda m: {"level": _n(m[1] or m[2])}),
    (rf"(?:set |start )?(?:a |an )?(?:timer|таймер)(?: for| за)? {_N} {_U}|(?:set |start )?(?:a |an )?{_N}[ -]{_U} timer|(?:сложи|пусни) таймер(?: за)? {_N} {_U}", "set_timer",
     lambda m: {"seconds": _n(m[1] or m[3] or m[5]) * _UNIT[(m[2] or m[4] or m[6])[0]]}),
    (r"(?:pause|play|resume|pause the music|play the music|stop the music|пауза|пусни музиката|спри музиката)", "media_control", lambda m: {"action": "play_pause"}),
    (r"(?:play|put on) (?!it\b|a game|with me|games?\b|chess|against|the music|some music|something|minecraft|roblox)(.{2,80})|(?:пусни|изпълни) (?:ми )?(?:песента|песен|парчето) (.{2,80})", "play_song", lambda m: _song(m[1] or m[2])),
    (r"(?:like|love) this song|харесвам тази песен|харесай (?:тази )?песента", "player_control", lambda m: {"action": "like"}),
    (r"(?:next|skip)(?: song| track| one)?|следваща(?:та)?(?: песен)?", "media_control", lambda m: {"action": "next"}),
    (r"(?:previous|last)(?: song| track)|предишна(?:та)?(?: песен)?", "media_control", lambda m: {"action": "previous"}),
    (r"(?:what(?:'s| is) the time|what time is it|колко е час(?:ът|а))", "get_datetime", lambda m: {}),
    (r"(?:take a |make a )?screenshot|(?:направи )?снимка на екрана", "save_screenshot", lambda m: {}),
    (r"(?:show (?:me )?(?:the |my )?desktop|покажи десктопа)", "show_desktop", lambda m: {}),
    (r"(?:lock (?:the |my )?(?:pc|computer|screen)|заключи (?:компютъра|екрана))", "power_action", lambda m: {"action": "lock"}),
    (r"(?:undo everything|върни всичко)", "undo_everything", lambda m: {}),
    (r"(?:translate (?:my |the |this )?screen|преведи (?:ми )?екрана)", "translate_screen", lambda m: {}),
    (r"(?:play (?:this|it)(?: game)? for me|you play(?: it| this)?|играй ти|изиграй (?:я|го|това)(?: вместо мен)?)", "play_for_me", lambda m: {}),
    (r"(?:stop playing|let go(?: of the (?:controls|keys))?|спри да играеш|пусни клавишите)", "play_along", lambda m: {"action": "stop"}),
    (r"(?:let(?:'s| us) )?play (?:a |some )?games?(?: with me)?|(?:хайде )?да играем", "play_game", lambda m: {}),
    (r"clip (?:that|it)|запази клипа?", "clip_that", lambda m: {}),
    (r"(?:turn )?(on|off)? ?game mode ?(on|off)?|геймърски режим", "game_mode", lambda m: {"action": m[1] or m[2] or "on"}),
    (r"stop (?:watching|looking at)(?: my screen)?|спри да гледаш(?: екрана)?", "watch_screen", lambda m: {"action": "stop"}),
    (r"(?:add|put) (.{2,80}) (?:to|on) (?:my |the )?(?:to-?do list|todos|to-dos)|добави (.{2,80}) (?:в|към) задачите", "add_todo", lambda m: {"text": m[1] or m[2]}),
    (r"(?:what(?:'s| is) |how much is |calculate |колко е |колко прави )?([\d(][\d\s.,+\-*/x×÷()^%]*\d\)?) ?(?:=|\?)?", "calculate", lambda m: {"expression": m[1].replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**").replace(",", ".")}),
    (r"(?:open|show)(?: me)? (?:my |the )?(calendar|to-do list|todo list|to-dos|todos|notes|automations|clipboard)|(?:отвори|покажи) (календара?|бележките|бележки|задачите)", "open_jarvis_app", lambda m: {"app": _MINE[m[1] or m[2]]}),
    (r"(?:open|launch|start|отвори|пусни) (?!a |an |the |my |some |up )([\w.+\- ]{2,28})", "open_app", lambda m: {"name": m[1]}),
]
_COMPILED = [(re.compile(p, re.I), t, f) for p, t, f in _RULES]
_POLITE = re.compile(r"^(?:(?:hey|ok|okay|hi|хей|ей) )?(?:nasko|nasco|jarvis|наско|джарвис)?[,!. ]*(?:please |can you |could you |моля )?|(?:,? (?:please|thanks|thank you|моля|now|for me))?[.!?]*$", re.I)


def parse(text: str) -> tuple[str, dict] | None:
    said = " ".join(_POLITE.sub("", " ".join(text.split())).split())
    if not said or len(said) > 110:
        return None
    for rx, tool, args in _COMPILED:
        m = rx.fullmatch(said)
        if not m:
            continue
        if tool == "calculate" and not re.search(r"[+\-*/x×÷^%]", m[1][1:]):
            return None
        if tool == "open_app" and (re.search(r"\b(?:and|then|with|in|on|for|to|и|с|в|на|за)\b", m[1], re.I) or re.search(r"\.(?:com|net|org|bg|io)\b", m[1], re.I)):
            return None                     # "open chrome and search for..." needs thinking
        return tool, args(m)
    return None


async def run(text: str, confirm: Confirm | None = None) -> dict | None:
    """Do it, if it's an instant command. Returns {ok, text, tool} or None."""
    from .tools import run_tool
    from .tools.registry import REGISTRY

    hit = parse(text)
    if not hit or hit[0] not in REGISTRY:
        return None
    name, args = hit
    res = await run_tool(name, args, confirm)
    if "error" in res:
        if name == "open_app":
            return None                     # maybe Gemini knows what was meant
        return {"ok": False, "text": str(res["error"]), "tool": name}
    out = res.get("result") if "result" in res else ", ".join(str(v) for v in res.values())
    return {"ok": True, "text": str(out)[:400], "tool": name}
