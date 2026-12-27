"""Tool registry.

Write a normal Python function, decorate it with @tool, and Nasko can call it.
The function's type hints and docstring become the schema the AI sees:

    @tool()
    def add(a: int, b: int) -> str:
        '''Add two numbers.

        Args:
            a: First number.
            b: Second number.
        '''
        return str(a + b)
"""
from __future__ import annotations

import asyncio
import contextvars
import inspect
import json
import re
import types as pytypes
import typing
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Optional, Union

from .. import config, problems, verify

Confirm = Callable[[str], Awaitable[bool]]

# Lets tools that call other tools (routines, agent) reuse the same confirmation popup.
_CONFIRM: contextvars.ContextVar = contextvars.ContextVar("nasko_confirm", default=None)

_PY2SCHEMA = {str: "STRING", int: "INTEGER", float: "NUMBER", bool: "BOOLEAN"}


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., Any]
    properties: dict[str, dict]
    required: list[str]
    hints: dict[str, Any]
    confirm: Union[bool, Callable[[dict], Optional[str]]] = False
    category: str = "general"
    timeout: int = 0

    def declaration(self) -> dict:
        decl: dict[str, Any] = {"name": self.name, "description": self.description}
        if self.properties:
            decl["parameters"] = {"type": "OBJECT", "properties": self.properties, "required": self.required}
        return decl

    def confirm_text(self, kwargs: dict) -> Optional[str]:
        if self.confirm is True:
            return f"Allow Nasko to run '{self.name}' with {kwargs}?"
        if callable(self.confirm):
            return self.confirm(kwargs)
        return None


REGISTRY: dict[str, Tool] = {}


def _schema_for(tp: Any) -> dict:
    origin = typing.get_origin(tp)
    args = [a for a in typing.get_args(tp) if a is not type(None)]
    if origin in (Union, getattr(pytypes, "UnionType", None)) and args:
        return _schema_for(args[0])
    if origin in (list, typing.List):
        item = args[0] if args else str
        return {"type": "ARRAY", "items": {"type": _PY2SCHEMA.get(item, "STRING")}}
    return {"type": _PY2SCHEMA.get(tp, "STRING")}


def _parse_doc(doc: str | None) -> tuple[str, dict[str, str]]:
    doc = inspect.cleandoc(doc or "")
    desc, _, rest = doc.partition("Args:")
    params: dict[str, str] = {}
    for line in rest.splitlines():
        m = re.match(r"\s*(\w+)\s*:\s*(.+)", line)
        if m:
            params[m.group(1)] = m.group(2).strip()
    return " ".join(desc.split()), params


def tool(confirm: Union[bool, Callable[[dict], Optional[str]]] = False, category: str = "general", timeout: int = 0):
    """Register a function as an AI tool. confirm=True asks the user first;
    confirm=callable(kwargs) returns a question to ask, or None to skip asking."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        description, param_docs = _parse_doc(fn.__doc__)
        hints = typing.get_type_hints(fn)
        sig = inspect.signature(fn)
        props: dict[str, dict] = {}
        required: list[str] = []
        for pname, p in sig.parameters.items():
            schema = _schema_for(hints.get(pname, str))
            if pname in param_docs:
                schema["description"] = param_docs[pname]
            props[pname] = schema
            if p.default is inspect.Parameter.empty:
                required.append(pname)
        REGISTRY[fn.__name__] = Tool(fn.__name__, description, fn, props, required, hints, confirm, category, timeout)
        return fn

    return decorator


def is_available(t: "Tool") -> bool:
    """Integrations only show up for the AI once you've configured them in .env."""
    if t.category == "music":
        return bool(config.SPOTIFY_CLIENT_ID and config.SPOTIFY_CLIENT_SECRET)
    if t.category == "home":
        return bool(config.HA_URL and config.HA_TOKEN)
    if t.category == "google":
        return config.GOOGLE_CREDENTIALS.exists() or (config.DATA_DIR / "google_token.json").exists()
    if t.category == "email":   # Gmail app password OR Google OAuth
        return bool(config.GMAIL_ADDRESS and config.GMAIL_APP_PASSWORD) or config.GOOGLE_CREDENTIALS.exists() \
            or (config.DATA_DIR / "google_token.json").exists()
    if t.category == "network":
        return bool(config.WG_CONFIG)
    if t.category == "discord":
        return bool(config.DISCORD_BOT_TOKEN)
    if t.name.startswith("telegram_"):
        return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)
    return True


def declarations(exclude: Iterable[str] = ()) -> list[dict]:
    skip = set(exclude)
    return [t.declaration() for t in REGISTRY.values() if t.name not in skip and is_available(t)]


# Models pick badly from hundreds of tools, so they get these directly and look the rest up with find_tools.
CORE = set("""
open_app close_app open_url open_path open_jarvis_app show_popup go_to_sleep set_volume change_volume media_control power_action system_info
describe_screen click_on_screen look_through_camera read_selection type_text press_key hotkey focus_window
web_search read_webpage get_weather play_song player_control browser_control download_file
find_file list_directory read_text_file write_text_file delete_path move_path undo_file_action ask_document ask_documents create_document
calendar_agenda calendar_add calendar_update calendar_delete add_todo list_todos complete_todo add_note read_notes
remember recall search_past_chats follow_up remind_at set_timer schedule_task watch_for
gmail_send gmail_unread gmail_read gmail_reply whatsapp_send telegram_send
spotify_play spotify_control ha_switch
run_command run_python open_in_editor rewrite_text clipboard_action desktop_buddy focus_mode
do_task work_through task_status ask_ai find_tools use_tool
install_app add_rule pc_doctor self_repair
make_page build_app fix_page my_projects game_boost make_video edit_video video_studio show_where
watch_screen clip_that play_along play_for_me minecraft_friend learn_from_me point_at just_saw
""".split())


def core_declarations(exclude: Iterable[str] = ()) -> list[dict]:
    skip = set(exclude)
    return [d for d in declarations(skip) if d["name"] in CORE]


def other_tools() -> str:
    """Names of everything else, by topic, for the system prompt."""
    groups: dict[str, list[str]] = {}
    for t in REGISTRY.values():
        if t.name not in CORE and is_available(t):
            groups.setdefault(t.category, []).append(t.name)
    return "\n".join(f"{c}: {', '.join(sorted(n))}" for c, n in sorted(groups.items()))


def search_tools(query: str, limit: int = 6) -> list[dict]:
    words = [w.rstrip("s") for w in re.findall(r"\w{3,}", query.lower().replace("_", " "))]
    pool = [(t, t.name.replace("_", " "), f"{t.name.replace('_', ' ')} {t.category} {t.description}".lower())
            for t in REGISTRY.values() if is_available(t) and t.name not in ("find_tools", "use_tool")]
    rare = {w: 1 / (1 + sum(w in text for _, _, text in pool)) for w in words}       # "duplicate" says more than "file"
    scored = []
    for t, name, text in pool:
        score = 10 * (t.name == query.strip().lower()) + sum(rare[w] * (2 * (w in name) + (w in text)) for w in words)
        if score:
            scored.append((score, t.name))
    return [REGISTRY[n].declaration() for _, n in sorted(scored, key=lambda x: (-x[0], x[1]))[:limit]]


def unwrap(name: str, args: dict) -> tuple[str, dict]:
    """use_tool(name, args_json) -> the real call, so confirmations, time limits and the action list see the real tool."""
    if name != "use_tool":
        return name, args
    raw = args.get("args_json") or "{}"
    try:
        inner = raw if isinstance(raw, dict) else json.loads(raw)
    except ValueError:
        inner = None
    return (str(args.get("name", "")), inner) if isinstance(inner, dict) else ("use_tool", {})


def _coerce(value: Any, tp: Any) -> Any:
    args = [a for a in typing.get_args(tp) if a is not type(None)]
    if typing.get_origin(tp) in (Union, getattr(pytypes, "UnionType", None)) and args:
        tp = args[0]
    if tp is bool:
        return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "on")
    if tp is int:
        return int(float(value))
    if tp is float:
        return float(value)
    if tp is str:
        return str(value)
    return value


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > config.MAX_TOOL_CHARS:
        return value[: config.MAX_TOOL_CHARS] + " ...[truncated]"
    return value


async def run_tool(name: str, args: dict, confirm: Confirm | None = None) -> dict:
    name, args = unwrap(name, args or {})
    confirm = confirm or _CONFIRM.get()
    _CONFIRM.set(confirm)
    t = REGISTRY.get(name)
    if t is not None and not is_available(t):
        return {"error": f"{t.category} isn't set up yet. Tell the user to follow the README setup for it "
                         "(for email: GMAIL_ADDRESS + GMAIL_APP_PASSWORD in .env)."}
    if t is None:
        return {"error": f"Unknown tool '{name}'."}
    try:
        kwargs = {k: _coerce(v, t.hints.get(k, str)) for k, v in (args or {}).items() if k in t.properties}
        missing = [r for r in t.required if r not in kwargs]
        if missing:
            return {"error": f"Missing arguments: {', '.join(missing)}"}
    except (TypeError, ValueError) as exc:
        return {"error": f"Bad arguments: {exc}"}

    auto = "all" in config.AUTO_APPROVE or name.lower() in config.AUTO_APPROVE   # user opted this tool out of popups in .env
    if config.CONFIRM_DANGEROUS and t.confirm and not auto:
        try:
            question = await asyncio.to_thread(t.confirm_text, kwargs)
        except Exception as exc:      # e.g. the file it asks about doesn't exist
            return {"error": f"{type(exc).__name__}: {exc}"}
        if question:
            if confirm is None:
                return {"error": "This needs the user's OK and there is nobody to ask. Not done."}
            if not await confirm(question):
                return {"error": "The user declined this action. Do not retry it."}

    limit = t.timeout or config.TOOL_TIMEOUT
    was = await asyncio.to_thread(_look_before, name, kwargs)
    try:
        if inspect.iscoroutinefunction(t.func):
            result = await asyncio.wait_for(t.func(**kwargs), limit)
        else:
            result = await asyncio.wait_for(asyncio.to_thread(t.func, **kwargs), limit)
    except asyncio.TimeoutError:
        return {"error": f"'{name}' timed out after {limit}s."}
    except Exception as exc:  # tools must never crash the session
        problems.record(name, kwargs, exc)
        return {"error": f"{type(exc).__name__}: {exc}"}

    out = {k: _clip(v) for k, v in result.items()} if isinstance(result, dict) else {"result": _clip(result)}
    if config.CHECK_WORK and name in verify.CHECKS:
        try:
            out = await asyncio.wait_for(asyncio.to_thread(verify.after, name, kwargs, was, out), 15)
        except asyncio.TimeoutError:
            pass
    return out


def _look_before(name: str, kwargs: dict) -> object:
    try:
        return verify.before(name, kwargs) if config.CHECK_WORK and name in verify.CHECKS else None
    except Exception:
        return None


@tool(category="brain")
def find_tools(query: str) -> dict:
    """Find one of Nasko's many other tools by what it does. Then run it with use_tool.

    Args:
        query: What you need to do in a few English words, e.g. 'merge pdf' or 'wallpaper'.
    """
    found = search_tools(query)
    return {"tools": found} if found else {"error": "No tool for that. Try other words, or use run_python / browser_control / do_task."}


@tool(category="brain")
def use_tool(name: str, args_json: str = "{}") -> str:
    """Run a tool from find_tools or from the list of other tools.

    Args:
        name: The tool's exact name.
        args_json: Its arguments as a JSON object, e.g. {"path": "downloads/a.pdf"}.
    """
    return "args_json must be a JSON object. Look the tool up with find_tools."      # good calls are unwrapped before they get here
