import asyncio
import json
import time

from nasko import brain, memory, tasks


def run(c):
    return asyncio.run(c)


def seed(mem, rows):
    with open(mem._LOG, "w", encoding="utf-8") as fh:
        for ts, role, text in rows:
            fh.write(json.dumps({"ts": ts, "role": role, "text": text}, ensure_ascii=False) + "\n")


def test_noise_is_not_logged_and_old_format_still_reads(tmpmem):
    tmpmem.log_turn("user", ".")
    tmpmem.log_turn("user", "   ")
    tmpmem.log_turn("user", "Моят зъболекар е д-р Иванов")
    assert [r["text"] for r in tmpmem.read_log()] == ["Моят зъболекар е д-р Иванов"]   # unicode survives


def test_search_finds_old_chats_with_context(tmpmem):
    now = time.time()
    seed(tmpmem, [(now - 86400 * 9, "user", "I have a dentist appointment on Friday"),
                  (now - 86400 * 9 + 5, "nasko", "Noted, dentist on Friday."),
                  (now - 86400 * 3, "user", "play some jazz"),
                  (now - 100, "user", "what's the weather")])
    hits = tmpmem.search_history("dentist")
    assert len(hits) == 1 and any("Friday" in l for l in hits[0]["lines"]) and len(hits[0]["lines"]) >= 2
    assert tmpmem.search_history("dentist", days=2) == []           # outside the window
    assert tmpmem.search_history("quantum physics") == []
    assert [r["text"] for r in tmpmem.recent_turns(2)] == ["play some jazz", "what's the weather"]


def test_summaries_are_written_and_not_repeated(tmpmem, monkeypatch):
    now = time.time()
    seed(tmpmem, [(now - 7200 + i * 10, "user" if i % 2 == 0 else "nasko", f"line number {i} about my trip to Varna") for i in range(6)]
         + [(now - 60, "user", "hi"), (now - 50, "nasko", "hello")])      # a 2-line chat: too short to summarise
    seen = []

    async def fake_complete(prompt, system="", max_tokens=1500, notify=False, model=""):
        seen.append(prompt)
        return "claude", "The user planned a trip to Varna."

    monkeypatch.setattr(brain, "complete", fake_complete)
    assert run(brain.summarize_pending()) == 1
    assert "trip to Varna" in seen[0]
    assert tmpmem.recent_summaries(3)[0].endswith("The user planned a trip to Varna.")
    assert run(brain.summarize_pending()) == 0                       # already covered, nothing new
    tmpmem.log_turn("user", "a later message")
    # the short 'hi/hello' chat was skipped; the new message (within 30 min) joins it as one still-unsummarised group
    pending = tmpmem.unsummarized_groups(min_turns=1)
    assert len(pending) == 1 and [r["text"] for r in pending[0]] == ["hi", "hello", "a later message"]


def test_summary_failure_never_crashes(tmpmem, monkeypatch):
    now = time.time()
    seed(tmpmem, [(now - 500 + i, "user", f"message {i} here") for i in range(5)])

    async def boom(*a, **k):
        raise RuntimeError("offline")

    monkeypatch.setattr(brain, "complete", boom)
    assert run(brain.summarize_pending()) == 0 and tmpmem.recent_summaries() == []


def test_prompt_contains_memory(tmpmem, monkeypatch):
    from nasko import persona

    now = time.time()
    seed(tmpmem, [(now - 30, "user", "my sister is called Mia")])
    tmpmem.add_summary(now - 86400, now - 86300, "Talked about moving to Plovdiv.")
    prompt = persona.build_system_prompt()
    assert "my sister is called Mia" in prompt and "Talked about moving to Plovdiv." in prompt


def test_history_tools(tmpmem):
    from nasko.tools.history_tools import forget_chat_history, search_past_chats

    tmpmem.log_turn("user", "remember my locker code is blue seven")
    assert "locker" in json.dumps(search_past_chats("locker code"))
    assert "Nothing" in search_past_chats("zebra")["note"]
    assert "Erased 1" in forget_chat_history()
    assert tmpmem.read_log() == []


def test_background_task_reports_back(tmpmem, monkeypatch, events):
    async def fake_run_task(goal, confirm=None, extra_system=""):
        await asyncio.sleep(0.05)
        return "claude", "Saved the report to your Desktop."

    monkeypatch.setattr(brain, "run_task", fake_run_task)

    async def go():
        t = tasks.start("research cats and save a report")
        assert t.status == "running" and tasks.describe(t)["status"] == "running"
        await t.handle
        return t

    t = run(go())
    done = [e for e in events if e["type"] == "task_done"]
    assert t.status == "done" and done and done[0]["brain"] == "claude" and done[0]["ok"] and "Desktop" in done[0]["result"]
    assert any("claude task" in r["text"] for r in tmpmem.read_log())          # remembered in history too


def test_background_task_crash_is_reported_not_raised(monkeypatch, events, tmpmem):
    async def bad(goal, confirm=None, extra_system=""):
        raise ValueError("kaboom")

    monkeypatch.setattr(brain, "run_task", bad)

    async def go():
        t = tasks.start("x")
        await t.handle
        return t

    t = run(go())
    assert t.status == "failed" and any(e["type"] == "task_done" and not e["ok"] for e in events)


def test_reminders_persist_and_fire(tmp_path, monkeypatch, events):
    from nasko.tools import reminder_tools as rt

    monkeypatch.setattr(rt, "_FILE", tmp_path / "reminders.json")
    from datetime import datetime, timedelta

    future = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
    assert "remind you" in rt.remind_at(future, "call mum")
    assert "past" in rt.remind_at("2001-01-01 10:00", "old")
    assert "YYYY" in rt.remind_at("tomorrow", "x")
    assert len(rt.list_reminders()["reminders"]) == 1
    rt._save([{"id": "a1", "at": time.time() - 600, "text": "was missed"}] + rt._load())    # PC was off at 'a1' time
    rt._check()
    fired = [e for e in events if e["type"] == "reminder"]
    assert len(fired) == 1 and fired[0]["text"] == "was missed" and fired[0]["late"] is True
    assert len(rt.list_reminders()["reminders"]) == 1 and "Cancelled 1" in rt.cancel_reminder("mum")
