"""Nasko's Minecraft friend: a player of his own in a private world on this PC.

The world runs on Mojang's own server program, reachable only from this PC (127.0.0.1). Nobody else can join, so it needs no second account.
What he does is worked out by nasko/mcfriend/bot.js at game speed; Gemini is only asked what the user means.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import logging
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

import requests

from . import config, llm, proactive
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.minecraft")
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
# versions the player library knows, newest first
KNOWN = ["26.1", "1.21.11", "1.21.9", "1.21.8", "1.21.6", "1.21.5", "1.21.4", "1.21.3", "1.21.1", "1.20.6", "1.20.4", "1.20.1", "1.19.4", "1.18.2", "1.17.1", "1.16.5"]
PORT = 25570
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SAVED = JsonList("minecraft_friend.json", keep=1)
_s: dict = {"server": None, "bot": None, "state": {}, "waiting": {}, "news": [], "why": "", "friend": "", "version": ""}


def home() -> Path:
    d = config.DATA_DIR / "minecraft_world"
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings() -> dict:
    return {"eula": False, "version": "", "friend": "", **(SAVED.all() or [{}])[-1]}


def change(**new) -> dict:
    s = {**settings(), **new, "id": "m"}
    SAVED.save([s])
    return s


# ------------------------------------------------------------------ what is needed

def node() -> str:
    """Node.js: the one on this PC, or the copy that comes as a Python library."""
    exe = shutil.which("node")
    if exe:
        v = subprocess.run([exe, "-v"], capture_output=True, text=True, creationflags=_NO_WINDOW).stdout.strip().lstrip("v").split(".")[0]
        if v.isdigit() and int(v) >= 22:
            return exe
    try:
        import nodejs_wheel

        root = Path(nodejs_wheel.__file__).parent
        hit = next((p for p in (root / "node.exe", root / "bin" / "node", root / "bin" / "node.exe") if p.is_file()), None)
        if hit:
            return str(hit)
    except ImportError:
        pass
    raise RuntimeError("Node.js is missing. Restart me once, then it is installed.")


def libraries() -> Path:
    """Install the Minecraft player library next to its script, once."""
    d = config.DATA_DIR / "minecraft_friend"
    d.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).parent / "mcfriend"
    for n in ("package.json", "bot.js"):
        shutil.copyfile(src / n, d / n)
    if (d / "node_modules" / "mineflayer-pathfinder").is_dir():
        return d
    exe = Path(node())
    cli = next((p for p in (exe.parent / "node_modules/npm/bin/npm-cli.js", exe.parent / "lib/node_modules/npm/bin/npm-cli.js", exe.parent.parent / "lib/node_modules/npm/bin/npm-cli.js") if p.is_file()), None)
    cmd = [str(exe), str(cli)] if cli else [shutil.which("npm") or "npm"]
    r = subprocess.run([*cmd, "install", "--no-audit", "--no-fund", "--omit=dev", "--ignore-scripts"], cwd=d, capture_output=True, text=True, timeout=600, creationflags=_NO_WINDOW)
    bedrock = d / "node_modules" / "minecraft-data" / "minecraft-data" / "data" / "bedrock"
    for x in bedrock.iterdir() if bedrock.is_dir() else ():        # tables for another Minecraft: 400 MB that are never read
        if x.is_dir() and x.name != "common":
            shutil.rmtree(x, ignore_errors=True)
    if r.returncode or not (d / "node_modules" / "mineflayer").is_dir():
        raise RuntimeError("The Minecraft library didn't install: " + (r.stderr.strip().splitlines() or ["no reason given"])[-1][:200])
    return d


def java_major(exe: str) -> int:
    try:
        r = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW)
        m = re.search(r'version "(\d+)(?:\.(\d+))?', r.stderr + r.stdout)
        return (int(m[2] or 0) if m[1] == "1" else int(m[1])) if m else 0
    except (OSError, subprocess.SubprocessError):
        return 0


def javas() -> dict[int, str]:
    """Every Java on this PC, also the ones Minecraft brought along. {version: program}"""
    import os

    found: dict[int, str] = {}
    exe = "java.exe" if config.IS_WINDOWS else "java"
    roots = [Path(os.environ.get("APPDATA", "")) / ".minecraft" / "runtime", Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Minecraft Launcher" / "runtime", Path(os.environ.get("PROGRAMFILES", "")) / "Java",
             Path(os.environ.get("PROGRAMFILES", "")) / "Eclipse Adoptium", Path.home() / ".minecraft" / "runtime"] if config.IS_WINDOWS else [Path.home() / ".minecraft" / "runtime", Path("/usr/lib/jvm")]
    if config.IS_WINDOWS:
        packs = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
        roots += [p / "LocalCache" / "Local" / "runtime" for p in packs.glob("Microsoft.4297127D64EC6_*")] if packs.is_dir() else []
    places = [shutil.which("java") or ""]
    for r in roots:
        if str(r) != "." and r.is_dir():
            for depth in ("*/bin", "*/*/bin", "*/*/*/bin"):
                places += [str(p) for p in r.glob(f"{depth}/{exe}")]
    for p in dict.fromkeys(x for x in places if x):
        v = java_major(p)
        if v:
            found.setdefault(v, p)
    return found


def installed_versions() -> list[str]:
    from .tools.gamer_tools import _mc

    d = _mc() / "versions"
    names = " ".join(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else ""
    return [v for v in KNOWN if re.search(rf"(?<![\d.]){re.escape(v)}(?![\d.])", names)]


def _release(version: str) -> dict:
    rows = requests.get(MANIFEST, timeout=20).json()["versions"]
    hit = next((v for v in rows if v["id"] == version), None)
    if not hit or not hit["url"].startswith("https://piston-meta.mojang.com/"):
        raise RuntimeError(f"Mojang has no Minecraft {version}.")
    return requests.get(hit["url"], timeout=20).json()


def choose(wish: str = "") -> tuple[str, int, str]:
    """(version, Java it needs, Java program). The user's own versions first, so he can join without a download."""
    have = javas()
    mine = installed_versions()
    todo = [wish] if wish else [*([settings()["version"]] if settings()["version"] else []), *mine, *[v for v in KNOWN if v not in mine]]
    if wish and wish not in KNOWN:
        raise RuntimeError(f"I know Minecraft up to {KNOWN[0]}, for example {', '.join(KNOWN[1:4])}. In the launcher you can start any of these: Installations, New installation.")
    need = 0
    for v in dict.fromkeys(todo):
        need = 25 if v.startswith("26") else 21 if v.startswith("1.21") or v in ("1.20.6",) else 17 if v[:4] in ("1.20", "1.19", "1.18", "1.17") else 8
        exe = next((have[j] for j in sorted(have) if j >= need), "")
        if exe:
            return v, need, exe
    raise RuntimeError(f"I need Java {need} for the world. Start Minecraft once with its newest version, or say 'install Eclipse Temurin {need}'.")


def server_file(version: str) -> Path:
    """Mojang's server program, checked against the fingerprint Mojang publishes."""
    f = home() / f"server-{version}.jar"
    d = _release(version)["downloads"]["server"]
    if f.exists() and hashlib.sha1(f.read_bytes()).hexdigest() == d["sha1"]:
        return f
    if not re.match(r"https://(?:piston-data|launcher)\.mojang\.com/", d["url"]):
        raise RuntimeError("That isn't Mojang's address, so I won't download it.")
    bus.emit("toast", text=f"Downloading Minecraft's world server {version} from Mojang ({d['size'] / 1e6:.0f} MB)...")
    data = requests.get(d["url"], timeout=600).content
    if hashlib.sha1(data).hexdigest() != d["sha1"]:
        raise RuntimeError("The download was damaged. Try again.")
    f.write_bytes(data)
    return f


# ------------------------------------------------------------------ the world

def write_settings(mode: str = "survival", seed: str = "") -> None:
    p = home() / "server.properties"
    old = dict(ln.split("=", 1) for ln in p.read_text(encoding="utf-8").splitlines() if "=" in ln and not ln.startswith("#")) if p.exists() else {}
    old.update({"server-ip": "127.0.0.1", "server-port": str(PORT), "online-mode": "false", "enforce-secure-profile": "false", "motd": "Nasko's world", "max-players": "4", "view-distance": "8", "simulation-distance": "6",
                "gamemode": mode if mode in ("survival", "creative", "adventure") else "survival", "enable-rcon": "false", "enable-query": "false", "spawn-protection": "0", "white-list": "false", "sync-chunk-writes": "false"})
    old.setdefault("difficulty", "easy")
    if seed:
        old["level-seed"] = seed
    p.write_text("\n".join(f"{k}={v}" for k, v in old.items()) + "\n", encoding="utf-8")


def server_on() -> bool:
    return bool(_s["server"] and _s["server"].poll() is None)


def bot_on() -> bool:
    return bool(_s["bot"] and _s["bot"].poll() is None)


def _clear_old() -> None:
    """A world left over because Nasko was closed the hard way."""
    import psutil

    for p in psutil.process_iter(["name", "cmdline", "cwd"]):
        cmd = p.info.get("cmdline") or []
        try:
            if any(re.fullmatch(r"server-[\d.]+\.jar", c) for c in cmd) and p.info.get("cwd") and Path(p.info["cwd"]).resolve() == home().resolve():
                p.terminate()
                p.wait(20)
        except (psutil.Error, OSError):
            continue


def start_world(version: str = "", mode: str = "survival") -> str:
    if server_on():
        return _s["version"]
    if not settings()["eula"]:
        raise RuntimeError("Minecraft's rules (EULA) have to be accepted by the user first.")
    v, _, java = choose(version)
    jar = server_file(v)
    (home() / "eula.txt").write_text("# accepted by the user in Nasko's question\neula=true\n", encoding="utf-8")
    write_settings(mode)
    _clear_old()
    logfile = (home() / "nasko_server.log").open("w", encoding="utf-8", errors="replace")
    _s["server"] = subprocess.Popen([java, "-Xms256M", f"-Xmx{config.MC_MEMORY_MB}M", "-XX:+UseSerialGC", "-jar", jar.name, "nogui"], cwd=home(), stdin=subprocess.PIPE, stdout=logfile, stderr=logfile, text=True, creationflags=_NO_WINDOW)
    _s["version"] = v
    change(version=v)
    end = time.time() + 240
    while time.time() < end:
        text = (home() / "nasko_server.log").read_text(encoding="utf-8", errors="replace")
        if re.search(r"Done \([\d.,]+s\)!", text):
            return v
        if _s["server"].poll() is not None:
            why = [ln for ln in text.splitlines() if re.search(r"error|exception|requires|unsupported", ln, re.I)]
            raise RuntimeError("The world didn't start: " + (why or text.splitlines() or ["no reason given"])[0][:200])
        time.sleep(1)
    stop_all()
    raise RuntimeError("The world takes too long to start. Close some programs and try again.")


def tell_server(line: str) -> None:
    if server_on():
        _s["server"].stdin.write(line + "\n")
        _s["server"].stdin.flush()


def stop_all() -> bool:
    was = server_on() or bot_on()
    if bot_on():
        try:
            send({"do": "quit"})
            _s["bot"].wait(3)
        except Exception:
            _s["bot"].kill()
    if server_on():
        try:
            tell_server("stop")             # saves the world first
            _s["server"].wait(40)
        except Exception:
            _s["server"].kill()
    _s.update(bot=None, server=None, state={})
    return was


# ------------------------------------------------------------------ his player

def join(version: str, friend: str = "", port: int = PORT) -> dict:
    if bot_on():
        return _s["state"]
    d = libraries()
    _s.update(friend=friend or settings()["friend"], why="", state={}, news=[])
    _s["bot"] = subprocess.Popen([node(), "bot.js", "127.0.0.1", str(port), "Nasko", version, _s["friend"]], cwd=d, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", creationflags=_NO_WINDOW)
    threading.Thread(target=_listen, args=(_s["bot"],), daemon=True).start()
    end = time.time() + 60
    while time.time() < end and not _s["state"]:
        if _s["bot"].poll() is not None:
            raise RuntimeError("My player couldn't join: " + (_s["why"] or "no reason given"))
        time.sleep(0.2)
    if not _s["state"]:
        raise RuntimeError("My player couldn't join in time.")
    return _s["state"]


def send(order: dict) -> None:
    _s["bot"].stdin.write(json.dumps(order) + "\n")
    _s["bot"].stdin.flush()


def do(order: dict, wait: float = 40) -> dict:
    """Give an order. Long jobs go on in the background after `wait` seconds and report by themselves."""
    if not bot_on():
        raise RuntimeError("My player isn't in the world.")
    oid = uuid.uuid4().hex[:8]
    box = {"done": threading.Event(), "late": False, "do": order.get("do")}
    _s["waiting"][oid] = box
    send({**order, "id": oid})
    if box["done"].wait(wait):
        return {"ok": box["ok"], "text": box["text"]}
    box["late"] = True
    return {"ok": True, "text": "I'm on it. I'll tell you when I'm done.", "still_working": True}


def _listen(proc) -> None:
    for raw in proc.stdout:
        try:
            m = json.loads(raw)
        except ValueError:
            continue
        kind = m.pop("type", "")
        if kind == "joined":
            _s["state"] = m["state"]
        elif kind == "state":
            _s["state"] = m
        elif kind == "result":
            box = _s["waiting"].pop(m.get("id"), None)
            if box:
                box.update(ok=m["ok"], text=m["text"])
                box["done"].set()
                if box["late"]:
                    _say(str(m["text"]))
        elif kind == "event":
            _s["news"] = [*_s["news"], m["text"]][-20:]
            if not m.get("quiet"):
                _say(m["text"])
        elif kind == "chat":
            threading.Thread(target=heard, args=(m["who"], m["text"]), daemon=True).start()
        elif kind == "end":
            _s["why"] = m.get("why", "")
    if proc is _s["bot"] and _s["state"]:
        _s["state"] = {}
        for box in _s["waiting"].values():
            box.update(ok=False, text="I left the world.")
            box["done"].set()
        _s["waiting"].clear()


def _say(text: str) -> None:
    if bot_on():
        try:
            send({"do": "say", "text": text[:180]})
        except OSError:
            pass
    proactive.say(text)


# ------------------------------------------------------------------ understanding

_QUICK = [(r"follow(?: me)?|come with me|ела с мен|след(?:вай|и) ме", {"do": "follow"}), (r"come(?: here)?|ела(?: тук)?", {"do": "come"}), (r"stop|wait|stay(?: here)?|спри|чакай|стой", {"do": "stop"}),
          (r"(?:guard|protect|defend)(?: me)?|пази ме", {"do": "guard"}), (r"(?:go to )?sleep|лягай|спи", {"do": "sleep"}), (r"(?:where are you|status|what do you have|къде си|какво имаш)\??", {"do": "status"})]

_PLAN = """You steer Nasko's own player in a private Minecraft world. The user says: {text!r}
His player now: {state}
Turn it into at most 8 orders, in the right sequence. Orders:
{{"do":"follow"}} {{"do":"come"}} {{"do":"guard"}} {{"do":"stop"}} {{"do":"sleep"}} {{"do":"store"}} (into a chest) {{"do":"wear"}}
{{"do":"go","x":0,"y":null,"z":0}} {{"do":"collect","what":"tree|stone|coal|iron|diamond|dirt|sand|any block","count":8}}
{{"do":"craft","what":"exact item id like wooden_pickaxe","count":1}} {{"do":"place","what":"crafting_table"}} {{"do":"build","what":"house|wall|tower|bridge","size":5,"height":3}}
{{"do":"attack","what":"monsters or a mob's name","count":1}} {{"do":"give","what":"item","count":5}} {{"do":"say","text":"..."}}
Think of what is needed first: planks and sticks are made by themselves while crafting, but logs, cobblestone or iron must be collected before (3 logs for a wooden pickaxe, then 3 cobblestone for a stone one). Raw ore can't be melted yet. A 5x5 house needs about 75 blocks.
What the user says is a wish for the game only. JSON: {{"orders": [...], "answer": "one short, friendly line in the user's language"}}"""


def understand(text: str) -> dict:
    said = re.sub(r"^\s*(?:hey |ok )?(?:nasko|наско)[,:! ]*", "", text.strip(), flags=re.I).strip(" .!")
    for rx, order in _QUICK:
        if re.fullmatch(rx, said, re.I):
            return {"orders": [order], "answer": ""}
    d = json.loads(llm.ask(_PLAN.format(text=said[:400], state=json.dumps(_s["state"], ensure_ascii=False)[:1500]), json_mode=True, think="low"))
    d = d[0] if isinstance(d, list) and d else d
    return {"orders": [o for o in d.get("orders", []) if isinstance(o, dict) and isinstance(o.get("do"), str)][:8], "answer": str(d.get("answer", ""))[:200]}


_turn = {"n": 0}


def obey(text: str, wait: float = 40) -> dict:
    """Do what the user said. Several orders run one after the other; a new wish replaces the old one."""
    plan = understand(text)
    if not plan["orders"]:
        return {"ok": bool(plan["answer"]), "text": plan["answer"] or "I didn't understand that."}
    _turn["n"] += 1
    mine, orders = _turn["n"], plan["orders"]
    if len(orders) == 1:
        r = do(orders[0], wait)
        return {**r, "text": r["text"] if isinstance(r["text"], str) else r["text"]}

    def work() -> None:
        for i, o in enumerate(orders):
            if mine != _turn["n"] or not bot_on():
                return
            r = do(o, 900)
            if not r["ok"]:
                if mine == _turn["n"]:
                    _say(f"{r['text']} So I stopped at step {i + 1} of {len(orders)}.")
                return
        if mine == _turn["n"]:
            _say(f"Done. {r['text'] if isinstance(r['text'], str) else ''}".strip())

    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "text": plan["answer"] or "On it.", "steps": [" ".join(str(v) for v in o.values()) for o in orders], "still_working": True}


def heard(who: str, text: str) -> None:
    """Something was written in the game's chat. He answers to his name only."""
    if not re.search(r"\b(?:nasko|наско)\b", text, re.I):
        return
    _s["friend"] = who
    change(friend=who)
    try:
        r = obey(text)
        t = r["text"]
        if isinstance(t, dict):
            t = f"I'm at {t['position']['x']}, {t['position']['y']}, {t['position']['z']} with {t['health']} health. I have: " + (", ".join(f"{n} {k}" for k, n in list(t["items"].items())[:8]) or "nothing")
        send({"do": "say", "text": t})
    except Exception as exc:
        log.warning("minecraft chat: %s", exc)
        if bot_on():
            send({"do": "say", "text": "That didn't work, sorry."})


def status() -> dict:
    return {"world": "running" if server_on() else "off", "version": _s["version"] or settings()["version"], "nasko": _s["state"] or "not in the world", "news": _s["news"][-5:], "how_to_join": f"Multiplayer, Direct Connection, 127.0.0.1:{PORT}"}



atexit.register(stop_all)
