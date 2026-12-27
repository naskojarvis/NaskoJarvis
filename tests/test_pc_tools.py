import asyncio
import json
import os
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from nasko import config
from nasko.tools import doc_tools, file_tools, pc_tools as pc
from nasko.tools.registry import run_tool


def run(c):
    return asyncio.run(c)


def test_run_python_returns_output_and_errors():
    out = pc.run_python("print(sum(range(10)))\nimport sys; print('oops', file=sys.stderr)")
    assert out["exit_code"] == 0 and out["output"] == "45" and "oops" in out["errors"]
    assert "stopped" in pc.run_python("import time; time.sleep(5)", timeout_seconds=1)["error"]
    assert not list(config.DATA_DIR.glob("tmp*.py"))                      # temp scripts are cleaned up


def test_code_execution_asks_first_and_respects_no(tmp_path):
    marker = tmp_path / "ran.txt"
    code = f"open(r'{marker}', 'w').write('x')"
    asked = []

    async def answer(yes):
        async def confirm(q):
            asked.append(q)
            return yes
        return await run_tool("run_python", {"code": code}, confirm)

    res = run(answer(False))
    assert "declined" in res["error"] and not marker.exists()         # "no" means the code never ran
    assert "Run this Python code" in asked[0] and marker.name in asked[0]
    res = run(answer(True))
    assert res["exit_code"] == 0 and marker.exists()


def test_file_operations(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("hello needle world")
    (tmp_path / "sub").mkdir()
    assert "Copied" in pc.copy_path(str(a), str(tmp_path / "sub"))
    assert (tmp_path / "sub" / "a.txt").read_text() == "hello needle world"
    assert "Moved" in pc.move_path(str(a), str(tmp_path / "b.txt")) and not a.exists()
    info = pc.file_info(str(tmp_path / "b.txt"))
    assert info["type"] == "file" and len(info["sha256"]) == 64
    hits = pc.find_in_files("NEEDLE", str(tmp_path))["matches"]
    assert len(hits) == 2 and all("needle" in h.lower() for h in hits)
    assert pc.find_in_files("absent", str(tmp_path))["matches"] == []
    assert "biggest" in pc.folder_sizes(str(tmp_path))
    assert pc.make_folder(str(tmp_path / "x" / "y / z".replace(" ", ""))).startswith("Folder ready")


def test_zip_roundtrip_and_zip_slip_is_blocked(tmp_path):
    src = tmp_path / "docs"
    src.mkdir()
    (src / "n.txt").write_text("data")
    assert "Created docs.zip" in pc.zip_path(str(src))
    assert "Extracted" in pc.unzip_file(str(tmp_path / "docs.zip"), str(tmp_path / "out"))
    assert (tmp_path / "out" / "docs" / "n.txt").read_text() == "data"
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../../escaped.txt", "pwned")
    assert "Refusing" in pc.unzip_file(str(evil), str(tmp_path / "safe"))
    assert not (tmp_path.parent / "escaped.txt").exists() and not list((tmp_path / "safe").rglob("*.txt"))


def test_secret_files_are_protected(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-ant-secret")
    assert "secrets" in file_tools.read_text_file(str(env))["error"]
    assert "secrets" in file_tools.write_text_file(str(env), "AUTO_APPROVE=all")
    assert env.read_text() == "ANTHROPIC_API_KEY=sk-ant-secret"
    assert "secrets" in doc_tools.ask_document(str(env), "what is the key")
    with pytest.raises(PermissionError):
        pc.copy_path(str(env), str(tmp_path / "copy.txt"))
    with pytest.raises(PermissionError):
        pc.move_path(str(env), str(tmp_path / "moved.txt"))
    assert "sha256" not in pc.file_info(str(env))
    # zipping a folder silently leaves secrets out
    pc.zip_path(str(tmp_path))
    with zipfile.ZipFile(tmp_path.with_name(tmp_path.name + ".zip")) as zf:
        assert not any(n.endswith(".env") for n in zf.namelist())


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b'{"ok": true}' if self.path == "/api" else b"file-bytes" * 100
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture()
def web():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port
    srv.shutdown()


def test_download_and_http_request(web, tmp_path):
    out = pc.download_file(f"http://127.0.0.1:{web}/f.bin", str(tmp_path))
    assert "Downloaded f.bin" in out and (tmp_path / "f.bin").stat().st_size == 1000
    r = pc.http_request(f"http://127.0.0.1:{web}/api")
    assert r["status"] == 200 and json.loads(r["body"]) == {"ok": True}
    with pytest.raises(ValueError):
        pc.http_request("file:///etc/passwd")
    with pytest.raises(ValueError):
        pc.download_file("ftp://example.com/x")


def test_nasko_cannot_call_its_own_server():
    with pytest.raises(PermissionError):
        pc.http_request(f"http://localhost:{config.PORT}/api/info")
    with pytest.raises(PermissionError):
        pc.download_file(f"http://127.0.0.1:{config.REMOTE_PORT}/x")


def test_http_confirmation_rules(web):
    assert pc._http_question({"url": "https://example.com/x", "method": "GET"}) is None             # public GET: no popup
    assert "POST" in pc._http_question({"url": "https://example.com/x", "method": "POST"})          # writes always ask
    assert "your own network" in pc._http_question({"url": f"http://127.0.0.1:{web}/", "method": "GET"})   # LAN/loopback asks


def test_process_tools_and_protections():
    procs = pc.list_processes(limit=3)["processes"]
    assert len(procs) == 3 and procs[0].startswith("pid ")
    assert "Refusing" in pc.kill_process(str(os.getpid()))                    # can't kill Nasko itself
    assert "No process" in pc.kill_process("definitely-not-running.exe")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    assert "Ended 1" in pc.kill_process(str(child.pid), force=True)
    assert child.wait(timeout=5) != 0


def test_installed_apps_and_notify(events):
    assert "apps" in pc.installed_apps("zzzz-nothing")
    assert pc.desktop_notify("Hi", "there") == "Notification shown."
    assert any(e["type"] == "toast" and "Hi: there" in e["text"] for e in events)
