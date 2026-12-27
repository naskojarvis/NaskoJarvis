import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("GEMINI_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_real_windows(monkeypatch, tmp_path_factory):
    """Tests never open windows, and never touch the real data folder."""
    from nasko import config, desktop

    opened = []
    monkeypatch.setattr(desktop, "open_window", lambda path, size=(0, 0): opened.append(path))
    monkeypatch.setattr(config, "BUDDY", False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path_factory.mktemp("data"))
    return opened


@pytest.fixture()
def events(monkeypatch):
    """Collect everything emitted on the event bus."""
    from nasko.events import bus

    got = []
    monkeypatch.setattr(bus, "emit", lambda type_, **d: got.append({"type": type_, **d}))
    return got


@pytest.fixture()
def tmpmem(tmp_path, monkeypatch):
    from nasko import memory

    monkeypatch.setattr(memory, "_LOG", tmp_path / "history.jsonl")
    monkeypatch.setattr(memory, "_SUMMARIES", tmp_path / "summaries.json")
    return memory
