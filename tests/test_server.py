import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from nasko import brain, config, server


@pytest.fixture()
def client(monkeypatch, tmpmem):
    async def noop(*a, **k):      # don't let start-up chores call real APIs
        return 0

    monkeypatch.setattr(brain, "summarize_pending", noop)
    monkeypatch.setattr(server.hotkey, "start", lambda: None)
    monkeypatch.setattr(server, "_started", False)
    with TestClient(server.app, base_url="http://localhost:8765") as c:
        yield c


def drain(ws, n=3):
    msgs = []
    for _ in range(n):
        try:
            msgs.append(json.loads(ws.receive_text()))
        except Exception:
            break
    return msgs


def test_info_reports_version_and_abilities(client):
    d = client.get("/api/info").json()
    assert d["version"] == "13.0.0"
    assert {"email", "pc", "brain"} <= set(d["categories"])
    assert "claude" not in d                               # Claude is gone; Gemini does everything


def test_session_announces_finished_task_and_reminder_and_logs_typed_text(tmpmem):
    spoken = []

    class FakeWS:
        async def send_text(self, t):
            pass

    async def go():
        s = server.ClientSession(FakeWS())
        s.bridge = type("B", (), {"send_text": staticmethod(lambda t: _rec(t))})()

        async def _rec(t):
            spoken.append(t)

        globals()["_rec"] = lambda t: _rec(t)
        await s._on_event({"type": "task_done", "id": "a", "goal": "email Ivan", "brain": "claude", "ok": True, "result": "Sent it."})
        await s._on_event({"type": "task_done", "id": "b", "goal": "x", "brain": "gemini", "ok": False, "result": "boom"})
        await s._on_event({"type": "reminder", "text": "call mum", "late": True, "was_due": "01 Dec 09:00"})
        await s.handle_text(json.dumps({"type": "text", "text": "what's up"}))
        s._unsub()

    asyncio.run(go())
    assert "Nasko finished the background task 'email Ivan'" in spoken[0] and "Sent it." in spoken[0]
    assert "failed" in spoken[1] and "boom" in spoken[1]
    assert "call mum" in spoken[2] and "PC was off" in spoken[2]
    assert spoken[3] == "what's up"
    assert [r["text"] for r in tmpmem.read_log()] == ["what's up"]


def test_foreign_websites_are_still_rejected(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example", "host": "localhost:8765"}) as ws:
            ws.receive_text()
