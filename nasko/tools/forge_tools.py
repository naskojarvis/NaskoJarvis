"""Nasko writes his own tools.

He writes a small Python function, shows it to the user, and only after their OK tests and keeps it (data/my_tools). A kept tool always runs in
a separate process without Nasko's keys, only while its file is exactly what was approved, and asks every time if it can change something.
"""
from __future__ import annotations

import ast
import asyncio
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

from dotenv import dotenv_values

from .. import config, llm
from ..store import JsonList
from .common import quiet
from .registry import _CONFIRM, REGISTRY, Tool, tool

MINE = JsonList("my_tools.json", keep=200)
_TYPES = {"str": "STRING", "int": "INTEGER", "float": "NUMBER", "bool": "BOOLEAN"}
_PY = {"str": str, "int": int, "float": float, "bool": bool}
_READY = ("requests bs4 PIL psutil numpy pyperclip pyautogui pygetwindow openpyxl docx pypdf matplotlib soundcard cv2 pandas dateutil yaml").split()
# what a tool can do beyond reading and calculating, found in its code: {name used: plain words}
_RISKS = {"subprocess": "run programs", "system": "run programs", "popen": "run programs", "startfile": "open files or programs", "remove": "delete files",
          "unlink": "delete files", "rmtree": "delete folders", "rmdir": "delete folders", "rename": "move files", "move": "move files or the mouse",
          "write_text": "write files", "write_bytes": "write files", "save": "write files", "mkdir": "create folders", "makedirs": "create folders", "copy": "copy files or use the clipboard",
          "copyfile": "copy files", "post": "send data to a website", "put": "send data to a website", "patch": "send data to a website", "delete": "delete something online",
          "exec": "run code it builds itself", "eval": "run code it builds itself", "compile": "run code it builds itself", "__import__": "load hidden code",
          "import_module": "load hidden code", "getattr": "call things by name", "ctypes": "control Windows directly", "winreg": "read or change the registry", "pyautogui": "use the mouse and keyboard",
          "pynput": "use the mouse and keyboard", "keyboard": "use the keyboard", "smtplib": "send email", "socket": "open network connections", "webbrowser": "open web pages",
          "kill": "stop programs", "terminate": "stop programs", "open_w": "write files", "network": "contact websites", "pickle": "load hidden code", "multiprocessing": "run programs",
          "globals": "call things by name", "vars": "call things by name", "__dict__": "call things by name", "__builtins__": "call things by name", "__subclasses__": "call things by name"}
_NET = {"requests", "urllib", "http", "httpx", "aiohttp", "ftplib", "websockets"}

_PROMPT = """Write one Python tool for a personal voice assistant on {system}.

What it must do: {goal}
{extra}
Rules:
- One file. One public function named {name}, with type hints (only str, int, float, bool) and a docstring: one clear sentence, then "Args:" with one line per argument. Helpers start with _.
- It returns a short str with the result, ready to be spoken. Raise ValueError with a plain message when something is wrong.
- Use the standard library, and of other packages only these: {ready}. Never ask for input(), never print, no GUI, no API keys.
- Network calls need timeout=15. Never delete files. Finish within 60 seconds.
- First line: "# test: " and a JSON object with harmless example arguments that show it works.
Reply with the code only."""


def _folder() -> Path:
    d = config.DATA_DIR / "my_tools"
    d.mkdir(exist_ok=True)
    return d


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _slug(text: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")[:40].strip("_")


def inspect_code(code: str, name: str) -> dict:
    """Read the code without running it: its arguments, test, what it can do. Raises ValueError with what's wrong."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"line {exc.lineno}: {exc.msg}")
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if not fn:
        raise ValueError(f"there is no function called {name}")
    if not ast.get_docstring(fn):
        raise ValueError("the function has no docstring")
    if fn.args.vararg or fn.args.kwarg or fn.args.posonlyargs or fn.args.kwonlyargs:
        raise ValueError("use plain arguments only")
    props, required, hints = {}, [], {}
    first_default = len(fn.args.args) - len(fn.args.defaults)
    for i, a in enumerate(fn.args.args):
        kind = a.annotation.id if isinstance(a.annotation, ast.Name) else ""
        if kind not in _TYPES:
            raise ValueError(f"argument {a.arg} needs the type str, int, float or bool")
        props[a.arg], hints[a.arg] = {"type": _TYPES[kind]}, _PY[kind]
        if i < first_default:
            required.append(a.arg)
    from .registry import _parse_doc

    desc, docs = _parse_doc(ast.get_docstring(fn))
    for k, v in docs.items():
        if k in props:
            props[k]["description"] = v
    used, missing = set(), []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            names = [x.name for x in n.names] if isinstance(n, ast.Import) else [n.module or ""] + [x.name for x in n.names]
            roots = {x.split(".")[0] for x in ([y.name for y in n.names] if isinstance(n, ast.Import) else [n.module or ""])}
            used |= {p for x in names for p in x.split(".")}
            used |= {"network"} if roots & _NET else set()
            missing += [r for r in roots if r not in sys.stdlib_module_names and not importlib.util.find_spec(r)]
        elif isinstance(n, ast.Attribute):
            used.add(n.attr)
        elif isinstance(n, ast.Name):
            used.add(n.id)
        if isinstance(n, ast.Call) and (getattr(n.func, "id", "") == "open" or getattr(n.func, "attr", "") == "open"):
            modes = [x.value for x in [*n.args, *(k.value for k in n.keywords)] if isinstance(x, ast.Constant) and isinstance(x.value, str)]
            if any(re.fullmatch(r"[rwaxbt+]{1,3}", m) and set(m) & set("wax+") for m in modes) or any(not isinstance(x, ast.Constant) for x in n.args[1:]):
                used.add("open_w")
    if missing:
        raise ValueError(f"these packages aren't installed: {', '.join(sorted(set(missing)))}")
    if "nasko" in used:
        raise ValueError("it may not touch Nasko's own code")
    first = code.lstrip().splitlines()[0]
    try:
        test = json.loads(first.split("# test:", 1)[1]) if first.startswith("# test:") else {}
        test = test if isinstance(test, dict) else {}
    except ValueError:
        test = {}
    return {"description": desc, "properties": props, "required": required, "hints": hints, "test": {k: v for k, v in test.items() if k in props},
            "risks": sorted({_RISKS[u] for u in used if u in _RISKS} | ({"run programs"} if any(re.match(r"(exec|spawn)[lv]", u) for u in used) else set()))}


def _clean_env() -> dict:
    """The environment without Nasko's keys and passwords."""
    ours = set(dotenv_values(config.ROOT / ".env")) if (config.ROOT / ".env").exists() else set()
    return {k: v for k, v in os.environ.items() if k not in ours and not re.search(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|_PIN", k, re.I)}


def run_file(path: Path, name: str, args: dict, timeout: int = 90) -> str:
    res = quiet([sys.executable, "-I", str(Path(__file__).with_name("forge_run.py")), str(path), name], timeout, str(Path.home()),
                input=json.dumps(args), env={**_clean_env(), "PYTHONIOENCODING": "utf-8"})
    mark = res.stdout.rfind("@@NASKO@@")
    if mark < 0:
        raise RuntimeError((res.stderr.strip().splitlines() or ["it stopped without an answer"])[-1][:300])
    out = json.loads(res.stdout[mark + 9:])
    if not out["ok"]:
        raise RuntimeError(out["error"][:400])
    return out["result"] if isinstance(out["result"], str) else json.dumps(out["result"], default=str, ensure_ascii=False)


def register(item: dict) -> None:
    """Add a kept tool to the registry. Its code is read, not run."""
    path = _folder() / f"{item['name']}.py"
    code = path.read_text(encoding="utf-8")
    if _digest(code) != item["sha"]:
        raise ValueError("the file was changed after you approved it")
    info = inspect_code(code, item["name"])

    def call(**kwargs) -> str:
        if _digest(path.read_text(encoding="utf-8")) != item["sha"]:
            raise PermissionError("This tool's file was changed after you approved it, so I won't run it. Ask me to make it again.")
        return run_file(path, item["name"], kwargs)

    def question(kwargs: dict) -> str | None:
        return f"Run my own tool '{item['name']}'?\nIt can {', '.join(info['risks'])}.\n{json.dumps(kwargs, ensure_ascii=False)[:500]}" if info["risks"] else None

    REGISTRY[item["name"]] = Tool(item["name"], info["description"], call, info["properties"], info["required"], info["hints"], question, "my own tools", 100)


def load_all() -> None:
    for item in MINE.all():
        try:
            if item["name"] not in REGISTRY:
                register(item)
        except Exception:
            pass                # changed or missing: it stays listed, and can be made again


def _write(goal: str, name: str, extra: str) -> str:
    ready = [r for r in _READY if importlib.util.find_spec(r)]
    raw = llm.ask(_PROMPT.format(system=config.SYSTEM, goal=goal, name=name, ready=", ".join(ready), extra=extra), think="high")
    m = re.search(r"```(?:python)?\s*\n(.*?)```", raw, re.S)
    return (m[1] if m else raw).strip() + "\n"


async def _ask(question: str) -> bool:
    from .. import popups

    confirm = _CONFIRM.get() or popups.ask_user
    try:
        return await confirm(question, 300)         # long enough to read the code
    except TypeError:
        return await confirm(question)


@tool(category="my own tools", timeout=1200)
async def make_tool(goal: str, name: str = "", change: str = "") -> str:
    """Learn something new: write a new permanent tool when no existing one fits and the user will want it again ('learn to...', 'make yourself a tool that...').
    The user sees the code and approves it first. Also improves a tool Nasko made before.

    Args:
        goal: Exactly what the tool should do, what goes in and what comes out.
        name: Short name like 'bus_times'. To improve an own tool, its existing name.
        change: Improving: what should be different.
    """
    name = _slug(name or " ".join(goal.split()[:4]))
    old = next((m for m in MINE.all() if m["name"] == name), None)
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", name):
        return "Give it a short English name, like bus_times."
    if name in REGISTRY and not old:
        return f"I already have a built-in tool called {name}. Use that, or pick another name."
    extra = ""
    if old and (_folder() / f"{name}.py").exists():
        extra = f"\nImprove this existing version. Change: {change or goal}\n\n" + (_folder() / f"{name}.py").read_text(encoding="utf-8")
    draft = _folder() / f"_draft_{name}.py"
    problem = ""
    try:
        for _ in range(4):
            code = await asyncio.to_thread(_write, goal, name, extra)
            try:
                info = inspect_code(code, name)
            except ValueError as exc:
                problem, extra = str(exc), f"\nYour last version had a problem: {exc}. Fix it:\n\n{code}"
                continue
            can = f"It can {', '.join(info['risks'])}. It will ask you every time." if info["risks"] else "It only reads and calculates."
            if not await _ask(f"Keep a new tool: {name}?\n{info['description']}\n{can}\nI'll test it now with {json.dumps(info['test'], ensure_ascii=False)[:200]}\n\n----- the code -----\n{code}"):
                return "Okay, I didn't keep it."
            draft.write_text(code, encoding="utf-8")
            try:
                if any(r not in info["test"] for r in info["required"]):
                    raise RuntimeError("the '# test:' line is missing arguments")
                result = await asyncio.to_thread(run_file, draft, name, info["test"])
            except Exception as exc:
                problem, extra = str(exc), f"\nYour last version failed its test with: {exc}. Fix it:\n\n{code}"
                continue
            path = _folder() / f"{name}.py"
            path.write_text(code, encoding="utf-8")
            if old:
                MINE.remove(old["id"])
            item = MINE.add({"name": name, "goal": goal[:300], "sha": _digest(path.read_text(encoding="utf-8")), "ts": time.time()})
            register(item)
            return f"Learned it. The tool is called {name}: run it with use_tool. Its test gave: {result[:300]}"
        return f"I couldn't get it to work. The last problem: {problem[:300]}"
    finally:
        draft.unlink(missing_ok=True)


@tool(confirm=lambda a: f"Delete my own tool '{a.get('name')}'?" if a.get("action", "").lower() == "remove" else None, category="my own tools")
def my_tools(action: str = "list", name: str = "") -> dict:
    """The tools Nasko wrote himself: list them, show one's code, or remove one.

    Args:
        action: list, show or remove.
        name: Which tool (show, remove).
    """
    items = MINE.all()
    if action == "list":
        return {"my_tools": [f"{m['name']}: {m['goal'][:120]}" + ("" if m["name"] in REGISTRY else " (off: its file was changed)") for m in items]}
    item = next((m for m in items if m["name"] == name.lower().strip()), None)
    if not item:
        return {"error": f"I have no own tool called {name}."}
    path = _folder() / f"{item['name']}.py"
    if action == "show":
        from .. import popups

        popups.show(item["name"], path.read_text(encoding="utf-8"))
        return {"result": "It's on screen."}
    if action == "remove":
        MINE.remove(item["id"])
        REGISTRY.pop(item["name"], None)
        path.unlink(missing_ok=True)
        return {"result": f"Removed {item['name']}."}
    return {"error": "I can list, show or remove."}
