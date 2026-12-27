"""Text-mode agent: plans and runs many tool calls in a row to finish a bigger goal.
Used by the do_task tool (voice) and by the Telegram remote control."""
from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Awaitable, Callable

from google.genai import types

from . import config, evidence, lessons, llm
from .events import bus
from .tools.registry import core_declarations, other_tools, run_tool, unwrap

Confirm = Callable[[str], Awaitable[bool]]

SYSTEM = f"""You are NaskoJarvis working in the background on {config.USER_NAME}'s computer.
Finish the goal using the available tools, one or several at a time. Search the web when you need facts.
The user's home folder is {Path.home()}. Save results to files only if asked (default folder: the Desktop). Be efficient and don't repeat failed steps.
Presentations and pages about a topic: make_page. Apps and games: build_app. Repairs: fix_page. Photos: find_photos, never an address from memory.
Only say that something works, is fixed or was tested if a tool said "verified": true. If something failed, say so plainly.
When you're done, reply with a short plain-text summary of what you did and the result (no markdown)."""


async def run_agent(goal: str, confirm: Confirm | None = None, max_steps: int = 0, extra_system: str = "") -> str:
    max_steps = max_steps or config.AGENT_MAX_STEPS
    client = llm.client()
    cfg = types.GenerateContentConfig(
        system_instruction=SYSTEM + "\n\nRules the user taught you:\n" + lessons.for_prompt() + "\n\nMore tools, run through use_tool (find_tools shows their arguments):\n" + other_tools() + extra_system,
        tools=[types.Tool(function_declarations=core_declarations(exclude={"do_task", "ask_ai", "task_status", "cancel_task", "work_through"}))],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    contents: list[types.Content] = [types.Content(role="user", parts=[types.Part(text=goal)])]
    ledger, reviews = evidence.Ledger(), 0
    for _ in range(max_steps):
        resp = await llm.agenerate(client, model=config.TEXT_MODEL, contents=contents, config=cfg, think="low")
        if not resp.candidates or not resp.candidates[0].content:
            return "I didn't get an answer back from the model."
        content = resp.candidates[0].content
        calls = [p.function_call for p in (content.parts or []) if p.function_call]
        if not calls:
            doubt = await asyncio.to_thread(ledger.objection) if reviews < 2 else ""
            if doubt:
                reviews += 1
                contents += [content, types.Content(role="user", parts=[types.Part(text=doubt)])]
                continue
            return (resp.text or "Done.").strip()
        contents.append(content)
        replies: list[types.Part] = []
        for fc in calls:
            tid = uuid.uuid4().hex[:8]
            name, args = unwrap(fc.name or "", dict(fc.args or {}))
            bus.emit("tool", id=tid, name=name, args=args, status="running")
            result = await run_tool(name, args, confirm)
            ok = "error" not in result
            await asyncio.to_thread(ledger.add, name, args, result)
            bus.emit("tool", id=tid, name=name, status="done" if ok else "error",
                     result=str(result.get("error") or next(iter(result.values()), ""))[:200])
            replies.append(types.Part.from_function_response(name=fc.name or "", response=result))
        contents.append(types.Content(role="user", parts=replies))
    return "I ran out of steps before finishing. Ask me to continue and I'll pick it up."
