"""Windows-only branches, run on any OS with fake winreg / pygetwindow modules."""
import sys
import types

from nasko import config
from nasko.tools import pc_tools as pc


def test_installed_apps_reads_the_registry(monkeypatch):
    class Key:
        def __init__(self, subkeys=None, values=None):
            self.subkeys, self.values = subkeys or {}, values or {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    apps = {"{1}": Key(values={"DisplayName": "7-Zip", "DisplayVersion": "24.01"}),
            "{2}": Key(values={"DisplayName": "Spotify"}),
            "{3}": Key(values={})}                                         # entry without a name is skipped
    root = Key(subkeys=apps)
    fake = types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, HKEY_CURRENT_USER=2)
    fake.OpenKey = lambda parent, path: root if isinstance(parent, int) else parent.subkeys[path]
    fake.QueryInfoKey = lambda k: (len(k.subkeys), 0, 0)
    fake.EnumKey = lambda k, i: list(k.subkeys)[i]

    def query(k, name):
        if name not in k.values:
            raise OSError
        return (k.values[name], 1)

    fake.QueryValueEx = query
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(config, "IS_WINDOWS", True)
    monkeypatch.setattr(config, "IS_MAC", False)
    out = pc.installed_apps("zip")
    assert out["apps"] == ["7-Zip 24.01"] and pc.installed_apps()["count"] == 2


def test_windows_notification_command(monkeypatch):
    calls = []
    monkeypatch.setattr(config, "IS_WINDOWS", True)
    monkeypatch.setattr(pc.subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    pc._os_notification("It's done", "Bob's report")
    cmd = calls[0][0][0]
    assert cmd[0] == "powershell" and "It''s done" in cmd[-1] and "Bob''s report" in cmd[-1]      # quotes escaped for PowerShell


def test_window_control(monkeypatch):
    log = []

    class W:
        title = "Untitled - Notepad"
        minimize = lambda self: log.append("min")
        maximize = lambda self: log.append("max")
        restore = lambda self: log.append("res")
        close = lambda self: log.append("close")

    monkeypatch.setitem(sys.modules, "pygetwindow", types.SimpleNamespace(getAllWindows=lambda: [W()]))
    assert pc.window_control("notepad", "minimize") == "Minimized 'Untitled - Notepad'." and log == ["min"]
    assert "Closed" in pc.window_control("NOTEPAD", "close")
    assert "No window" in pc.window_control("chrome", "close") and "must be" in pc.window_control("notepad", "explode")
