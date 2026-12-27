"""Background jobs: Gemini hands a task over, keeps talking, and is told when it's finished."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from . import brain, memory
from .events import bus

log = logging.getLogger("nasko.tasks")
Confirm = Callable[[str], Awaitable[bool]]


@dataclass
class Task:
    id: str
    goal: str
    status: str = "running"          # running | done | failed | cancelled
    brain: str = ""                  # gemini
    result: str = ""
    started: float = field(default_factory=time.time)
    finished: float = 0.0
    handle: asyncio.Task | None = None


TASKS: dict[str, Task] = {}
MAX_KEPT = 25


def _trim() -> None:
    finished = sorted((t for t in TASKS.values() if t.status != "running"), key=lambda t: t.finished)
    for t in finished[: max(0, len(finished) - MAX_KEPT)]:
        TASKS.pop(t.id, None)


async def execute(goal: str, confirm: Confirm | None = None, extra_system: str = "") -> tuple[str, str]:
    """Run now and wait. Used by Telegram, which needs the answer for its reply."""
    who, answer = await brain.run_task(goal, confirm, extra_system)
    memory.log_turn("nasko", f"[{who} task] {goal[:120]} -> {answer[:400]}", src="task")
    return who, answer


def start(goal: str, confirm: Confirm | None = None, work: Callable[[], Awaitable[tuple[str, str]]] | None = None) -> Task:
    """Run in the background. Emits 'task_done' when finished so Gemini can tell the user."""
    task = Task(id=uuid.uuid4().hex[:6], goal=goal)
    TASKS[task.id] = task

    async def job() -> None:
        try:
            task.brain, task.result = await (work() if work else execute(goal, confirm))
            task.status = "done"
        except asyncio.CancelledError:
            task.status, task.result = "cancelled", "Cancelled."
            raise
        except Exception as exc:  # never let a job kill the server
            log.exception("task failed")
            task.status, task.result = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            task.finished = time.time()
            bus.emit("task_done", id=task.id, goal=goal[:140], brain=task.brain or "none", ok=task.status == "done",
                     result=task.result[:1500])
            _trim()

    task.handle = asyncio.get_running_loop().create_task(job())
    return task


def describe(t: Task) -> dict:
    out = {"id": t.id, "goal": t.goal[:120], "status": t.status, "brain": t.brain or "pending"}
    if t.status == "running":
        out["running_for_s"] = int(time.time() - t.started)
    else:
        out["result"] = t.result[:600]
    return out


def cancel(task_id: str = "") -> int:
    n = 0
    for t in list(TASKS.values()):
        if t.status == "running" and (not task_id or t.id == task_id) and t.handle:
            t.handle.cancel()
            n += 1
    return n
