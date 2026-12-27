"""Hand bigger jobs to the background runner, and ask quick thinking questions. Both use Gemini."""
from __future__ import annotations

import asyncio

from .registry import _CONFIRM, tool


@tool(category="brain", timeout=600)
async def do_task(goal: str, wait: bool = False) -> dict:
    """Run a bigger job in the background: research, write and send emails, organise files, run commands, edit or run
    code, multi-step PC work, anything that needs several steps. It works in the background and you'll be told when it's
    done, so keep chatting. Say a short line like 'Let me get on that.'

    Args:
        goal: The full goal in plain words with every detail needed (names, addresses, where to save results).
        wait: True only for quick jobs where the user wants the answer right now. Otherwise leave false.
    """
    from .. import tasks

    confirm = _CONFIRM.get()
    task = tasks.start(goal, confirm)
    if not wait:
        return {"started": True, "task_id": task.id,
                "note": "Running in the background. Tell the user briefly. You will get a [System] message when it finishes."}
    try:
        await asyncio.wait_for(asyncio.shield(task.handle), 240)  # type: ignore[arg-type]
    except asyncio.TimeoutError:
        return {"started": True, "task_id": task.id, "note": "Still running. You'll be told when it finishes."}
    return {"done": task.status == "done", "summary": task.result}


@tool(category="brain")
def task_status(task_id: str = "") -> dict:
    """See which background tasks are running or finished, and their results.

    Args:
        task_id: One task's id, or empty for all recent tasks.
    """
    from .. import tasks

    items = [tasks.describe(t) for t in tasks.TASKS.values() if not task_id or t.id == task_id]
    return {"tasks": items[-10:]} if items else {"tasks": [], "note": "No tasks yet."}


@tool(confirm=lambda a: "Cancel the running background task(s)?", category="brain")
def cancel_task(task_id: str = "") -> str:
    """Stop a running background task (or all of them).

    Args:
        task_id: Task id, or empty to stop all.
    """
    from .. import tasks

    return f"Cancelled {tasks.cancel(task_id)} task(s)."


@tool(category="brain", timeout=120)
async def ask_ai(question: str) -> dict:
    """Think, write or code without touching the PC: draft an email or essay, explain something hard, write a script,
    review text, plan, solve a puzzle. Returns the answer text.

    Args:
        question: The request with all needed details.
    """
    from .. import brain

    _, text = await brain.complete(question, "Answer clearly and concisely. Plain text, no markdown.", max_tokens=2000)
    return {"answer": text}
