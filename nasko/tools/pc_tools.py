"""Deeper control of the PC: run code, move/zip files, processes, windows, downloads, web requests, notifications.

Every tool that changes something asks first (see the popup) unless you list it in AUTO_APPROVE in .env.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import ParseResult, urlparse

import psutil
import requests

from .. import config, guard, undo
from ..events import bus
from ..secrets_guard import is_secret_path
from .file_tools import _SKIP_DIRS, _fmt_size, _resolve
from .registry import tool

_PROTECTED_PROCS = {"system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
                    "lsass.exe", "svchost.exe", "dwm.exe", "init", "systemd", "launchd", "kernel_task"}


def _no_secrets(*paths: Path) -> None:
    for p in paths:
        if is_secret_path(p):
            raise PermissionError(f"Refusing to touch {p.name}: it holds Nasko's secrets (API keys / tokens).")


def _tail(text: str | None, n: int) -> str:
    return (text or "").strip()[-n:]


# ============================================================================== run code

@tool(confirm=lambda a: f"Run this Python code on your PC?\n\n{a['code'][:600]}", category="pc", timeout=330)
def run_python(code: str, timeout_seconds: int = 60) -> dict:
    """Write and run a Python script on this PC and get its printed output. Good for calculations, data work,
    file processing, automation, anything easier in code. Print whatever you want to see.

    Args:
        code: Complete Python source code.
        timeout_seconds: Give up after this many seconds (max 300).
    """
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8", dir=config.DATA_DIR) as fh:
        fh.write(code)
        script = fh.name
    try:
        res = subprocess.run([sys.executable, script], capture_output=True, text=True, cwd=str(Path.home()),
                             timeout=max(1, min(300, timeout_seconds)), env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return {"exit_code": res.returncode, "output": _tail(res.stdout, 4000), "errors": _tail(res.stderr, 2000)}
    except subprocess.TimeoutExpired:
        return {"error": f"The script ran longer than {timeout_seconds}s and was stopped."}
    finally:
        try:
            os.unlink(script)
        except OSError:
            pass


@tool(confirm=lambda a: f"Run this PowerShell script?\n\n{a['script'][:600]}", category="pc", timeout=200)
def run_powershell(script: str, timeout_seconds: int = 60) -> dict:
    """Run a PowerShell script (Windows, or PowerShell 7 elsewhere) and return its output. Use this for Windows
    admin tasks: services, registry, installed software, event logs, scheduled tasks, winget installs.

    Args:
        script: The PowerShell commands.
        timeout_seconds: Give up after this many seconds (max 180).
    """
    exe = "powershell" if config.IS_WINDOWS else shutil.which("pwsh")
    if not exe:
        return {"error": "PowerShell isn't available on this system. Use run_command instead."}
    res = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True,
                         timeout=max(1, min(180, timeout_seconds)))
    return {"exit_code": res.returncode, "output": _tail(res.stdout, 4000), "errors": _tail(res.stderr, 2000)}


# =============================================================================== files

@tool(category="files")
def file_info(path: str) -> dict:
    """Get details about a file or folder: size, dates, type, and a SHA-256 fingerprint for files under 100 MB.

    Args:
        path: File or folder path.
    """
    p = _resolve(path)
    if not p.exists():
        return {"error": f"'{p}' doesn't exist."}
    st = p.stat()
    info = {"path": str(p), "type": "folder" if p.is_dir() else "file", "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "created": datetime.fromtimestamp(st.st_ctime).strftime("%Y-%m-%d %H:%M")}
    if p.is_file():
        info["size"] = _fmt_size(st.st_size)
        if st.st_size < 100 * 1024 * 1024 and not is_secret_path(p):
            h = hashlib.sha256()
            with p.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            info["sha256"] = h.hexdigest()
    else:
        info["items"] = sum(1 for _ in p.iterdir())
    return info


@tool(category="files")
def make_folder(path: str) -> str:
    """Create a folder (and any missing parents).

    Args:
        path: Folder path to create.
    """
    p = _resolve(path)
    existed = p.exists()
    p.mkdir(parents=True, exist_ok=True)
    if not existed:
        undo.record("folder", p)
    return f"Folder ready: {p}"


def _dest_for(src: Path, dest: str) -> Path:
    d = _resolve(dest)
    return d / src.name if d.is_dir() else d


def _copy_question(a: dict) -> str | None:
    src = _resolve(a["source"])
    dst = _dest_for(src, a["destination"])
    if dst.exists():
        return f"Copy over the existing {dst}?"
    if guard.risky_write(dst) or (src.is_dir() and any(part in str(dst).lower() for part in ("startup", "autostart", "launchagents"))):
        return f"Copy something that can run code to {dst}?"
    return None


@tool(confirm=_copy_question, category="files", timeout=300)
def copy_path(source: str, destination: str) -> str:
    """Copy a file or folder. If the destination is an existing folder, the item is copied into it.

    Args:
        source: What to copy.
        destination: Where to copy it (a folder or a new file/folder path).
    """
    src = _resolve(source)
    if not src.exists():
        return f"'{src}' doesn't exist."
    dst = _dest_for(src, destination)
    _no_secrets(src, dst)
    if src.is_dir():
        _no_secrets(*(f for f in src.rglob("*") if f.is_file()))
    dst.parent.mkdir(parents=True, exist_ok=True)
    fresh = not dst.exists()
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)
    if fresh:
        undo.record("copy", dst)
    return f"Copied {src.name} to {dst}."


@tool(confirm=lambda a: f"Move '{a['source']}' to '{a['destination']}'?" + (" This replaces what's there." if _dest_for(_resolve(a["source"]), a["destination"]).exists() else ""),
      category="files", timeout=300)
def move_path(source: str, destination: str) -> str:
    """Move or rename a file or folder.

    Args:
        source: What to move.
        destination: New location or new name.
    """
    src = _resolve(source)
    if not src.exists():
        return f"'{src}' doesn't exist."
    if src == Path.home() or len(src.parts) <= 2:
        return "Refusing to move a top-level location."
    dst = _dest_for(src, destination)
    _no_secrets(src, dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    replaced = dst.exists()
    shutil.move(str(src), str(dst))
    if not replaced:
        undo.record("move", dst, src)
    return f"Moved {src.name} to {dst}."


@tool(category="files", timeout=60)
def find_in_files(text: str, root: str = "~", extensions: str = "", limit: int = 15) -> dict:
    """Search INSIDE files for some text (like grep). Good for finding which document or code file mentions something.

    Args:
        text: The text to look for (case-insensitive).
        root: Folder to search, default is the home folder.
        extensions: Optional comma-separated file types to check, e.g. 'py,txt,md'. Empty = common text files.
        limit: Max matches.
    """
    base = _resolve(root)
    wanted = {("." + e.strip().lstrip(".").lower()) for e in extensions.split(",") if e.strip()} or \
        {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".html", ".css", ".log", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".sql", ".bat", ".ps1", ".sh"}
    needle, hits, deadline = text.lower(), [], time.time() + 25
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            path = Path(dirpath) / name
            if path.suffix.lower() not in wanted or is_secret_path(path):
                continue
            try:
                if path.stat().st_size > 2_000_000:
                    continue
                for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if needle in line.lower():
                        hits.append(f"{path}:{n}: {line.strip()[:140]}")
                        break
            except OSError:
                continue
            if len(hits) >= limit:
                return {"matches": hits}
        if time.time() > deadline:
            return {"matches": hits, "note": "Stopped after 25 seconds, narrow the folder or file types."}
    return {"matches": hits}


@tool(category="files", timeout=60)
def folder_sizes(path: str = "~", limit: int = 10) -> dict:
    """Show which sub-folders take the most disk space (to find what's eating storage).

    Args:
        path: Folder to inspect.
        limit: How many of the biggest to list.
    """
    base = _resolve(path)
    if not base.is_dir():
        return {"error": f"'{base}' is not a folder."}
    deadline, sizes, partial = time.time() + 40, [], False
    for child in base.iterdir():
        total = 0
        if child.is_file():
            try:
                total = child.stat().st_size
            except OSError:
                continue
        elif child.is_dir() and child.name not in _SKIP_DIRS:
            for dirpath, _, files in os.walk(child):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(dirpath, f))
                    except OSError:
                        pass
                if time.time() > deadline:
                    partial = True
                    break
        sizes.append((total, child.name + ("/" if child.is_dir() else "")))
        if time.time() > deadline:
            partial = True
            break
    sizes.sort(reverse=True)
    return {"path": str(base), "biggest": [f"{n}: {_fmt_size(s)}" for s, n in sizes[:max(1, limit)]],
            "note": "Partial: ran out of time." if partial else ""}


@tool(confirm=lambda a: (f"Overwrite {a.get('destination') or a['path'] + '.zip'}?" if _resolve(a.get("destination") or a["path"] + ".zip").exists() else None),
      category="files", timeout=300)
def zip_path(path: str, destination: str = "") -> str:
    """Compress a file or folder into a .zip.

    Args:
        path: What to compress.
        destination: Optional .zip path. Default is next to the original.
    """
    src = _resolve(path)
    if not src.exists():
        return f"'{src}' doesn't exist."
    out = _resolve(destination) if destination else src.with_name(src.name + ".zip")
    _no_secrets(src, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        if src.is_dir():
            for f in src.rglob("*"):
                if f.is_file() and f.resolve() != out.resolve() and not is_secret_path(f):
                    zf.write(f, f.relative_to(src.parent))
        else:
            zf.write(src, src.name)
    return f"Created {out.name} ({_fmt_size(out.stat().st_size)})."


@tool(confirm=lambda a: f"Extract '{a['path']}' into {a.get('destination') or 'a folder next to it'}?", category="files", timeout=300)
def unzip_file(path: str, destination: str = "") -> str:
    """Extract a .zip archive.

    Args:
        path: The .zip file.
        destination: Folder to extract into. Default is a new folder next to the zip.
    """
    src = _resolve(path)
    if not src.is_file() or src.suffix.lower() != ".zip":
        return f"'{src}' isn't a .zip file."
    dest = _resolve(destination) if destination else src.with_suffix("")
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    with zipfile.ZipFile(src) as zf:
        if sum(i.file_size for i in zf.infolist()) > 5 * 1024**3:
            return "That archive would expand to more than 5 GB. Refusing."
        for info in zf.infolist():           # zip-slip guard: nothing may land outside the destination
            target = (dest / info.filename).resolve()
            if root != target and root not in target.parents:
                return f"Refusing to extract: '{info.filename}' tries to escape the folder."
        zf.extractall(dest)
        count = len(zf.infolist())
    return f"Extracted {count} item(s) into {dest}."


# ============================================================================= internet

def _host_is_private(host: str) -> bool:
    try:
        for fam, _, _, _, addr in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(addr[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return True
    except (socket.gaierror, ValueError):
        return False
    return False


def _check_url(url: str) -> ParseResult:
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Only normal http(s) addresses are allowed.")
    if guard.is_own_server(url.strip()):
        raise PermissionError("Refusing to call Nasko's own server.")
    return u


def _http_question(a: dict) -> str | None:
    try:
        u = _check_url(a["url"])
    except Exception:
        return None  # the tool itself will explain the problem
    method = a.get("method", "GET").upper()
    if method != "GET" or _host_is_private(u.hostname or ""):
        where = "a device on your own network" if _host_is_private(u.hostname or "") else u.hostname
        return f"Send a {method} request to {where}?\n{a['url'][:200]}"
    return None


@tool(confirm=_http_question, category="pc", timeout=60)
def http_request(url: str, method: str = "GET", headers_json: str = "", body: str = "") -> dict:
    """Call a web API or fetch raw data over HTTP. Use read_webpage for normal web pages instead.

    Args:
        url: Full http(s) address.
        method: GET, POST, PUT, PATCH or DELETE.
        headers_json: Optional headers as a JSON object, e.g. {"Authorization": "Bearer ..."}.
        body: Optional request body (JSON text for APIs).
    """
    _check_url(url)
    method = method.upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        return {"error": "Method must be GET, POST, PUT, PATCH or DELETE."}
    headers = json.loads(headers_json) if headers_json.strip() else {}
    headers = {k: v for k, v in headers.items() if k.lower() not in ("host", "origin")}
    resp = requests.request(method, url, headers=headers, data=body.encode("utf-8") if body else None, timeout=30)
    text = resp.text
    try:
        text = json.dumps(resp.json(), ensure_ascii=False)
    except ValueError:
        pass
    return {"status": resp.status_code, "content_type": resp.headers.get("content-type", ""), "body": text[:5000]}


@tool(confirm=lambda a: f"Download {a['url'][:200]}\nto {a.get('destination') or 'your Downloads folder'}?", category="pc", timeout=600)
def download_file(url: str, destination: str = "") -> str:
    """Download a file from the internet to this PC.

    Args:
        url: Direct link to the file.
        destination: Folder or full file path. Default is the Downloads folder.
    """
    u = _check_url(url)
    name = Path(u.path).name or "download"
    dest = _resolve(destination) if destination else Path.home() / "Downloads"
    if dest.is_dir() or not destination or destination.rstrip("/\\") != destination:
        dest = dest / name
    _no_secrets(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit, got = 1024**3, 0
    from ..photos import UA

    with requests.get(url, stream=True, timeout=30, headers=UA if (u.hostname or "").endswith((".wikimedia.org", ".wikipedia.org")) else None) as resp:
        if resp.status_code in (403, 404, 410) and re.search(r"\.(jpe?g|png|webp|gif)", url, re.I):
            return f"That picture address doesn't work ({resp.status_code}). Don't guess another one: use find_photos to get real, working photos."
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for chunk in resp.iter_content(1 << 16):
                got += len(chunk)
                if got > limit:
                    fh.close()
                    dest.unlink(missing_ok=True)
                    return "The file is bigger than 1 GB, so I stopped."
                fh.write(chunk)
    return f"Downloaded {dest.name} ({_fmt_size(got)}) to {dest.parent}."


# ============================================================================ processes

@tool(category="system", timeout=30)
def list_processes(sort_by: str = "memory", limit: int = 12) -> dict:
    """List running processes with their id (pid), memory and CPU use.

    Args:
        sort_by: 'memory' or 'cpu'.
        limit: How many to list.
    """
    procs = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    time.sleep(0.4)
    rows = []
    for p in procs:
        try:
            rows.append((p.cpu_percent(None), p.memory_info().rss, p.pid, p.info["name"] or "?"))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    rows.sort(key=lambda r: r[0] if sort_by.lower().startswith("c") else r[1], reverse=True)
    return {"processes": [f"pid {pid}: {name} - {cpu:.0f}% CPU, {rss / 1_048_576:.0f} MB" for cpu, rss, pid, name in rows[:max(1, limit)]]}


@tool(confirm=lambda a: f"{'Force-kill' if a.get('force') else 'End'} process '{a['target']}'?", category="system")
def kill_process(target: str, force: bool = False) -> str:
    """End a process by its pid (number) or exact name. Use list_processes to find the pid.

    Args:
        target: A pid like 4312, or a process name like notepad.exe.
        force: Kill immediately instead of asking it to close politely.
    """
    t = target.strip()
    victims = []
    for p in psutil.process_iter(["pid", "name"]):
        name = (p.info["name"] or "").lower()
        if (t.isdigit() and p.pid == int(t)) or (not t.isdigit() and name == t.lower()):
            victims.append(p)
    if not victims:
        return f"No process matches '{target}'."
    done = 0
    for p in victims:
        name = (p.info["name"] or "").lower()
        if p.pid in (os.getpid(), os.getppid()) or name in _PROTECTED_PROCS:
            return f"Refusing to end '{p.info['name']}': it's essential or it's Nasko itself."
        try:
            p.kill() if force else p.terminate()
            done += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
            return f"Couldn't end it: {exc}. It may need administrator rights."
    return f"Ended {done} process(es) matching '{target}'."


@tool(confirm=lambda a: (f"Close the window '{a['title']}'?" if a.get("action", "").lower() == "close" else None), category="input")
def window_control(title: str, action: str) -> str:
    """Minimise, maximise, restore or close a window by part of its title (Windows).

    Args:
        title: Part of the window title.
        action: minimize, maximize, restore or close.
    """
    try:
        import pygetwindow as gw
    except Exception:
        return "Window control only works on Windows."
    wins = [w for w in gw.getAllWindows() if title.lower() in w.title.lower() and w.title.strip()]
    if not wins:
        return f"No window matches '{title}'."
    w, act = wins[0], action.lower().strip()
    ops = {"minimize": w.minimize, "maximize": w.maximize, "restore": w.restore, "close": w.close}
    if act not in ops:
        return "Action must be minimize, maximize, restore or close."
    ops[act]()
    return f"{act.capitalize()}d '{w.title}'." if act != "close" else f"Closed '{w.title}'."


# =============================================================================== system

@tool(category="system", timeout=40)
def installed_apps(filter: str = "", limit: int = 30) -> dict:
    """List installed programs, optionally filtered by name.

    Args:
        filter: Part of a program name, or empty for all.
        limit: Max entries.
    """
    names: set[str] = set()
    if config.IS_WINDOWS:
        import winreg

        for hive, path in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
            try:
                with winreg.OpenKey(hive, path) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                                name = winreg.QueryValueEx(sub, "DisplayName")[0]
                                try:
                                    name += f" {winreg.QueryValueEx(sub, 'DisplayVersion')[0]}"
                                except OSError:
                                    pass
                                names.add(name)
                        except OSError:
                            continue
            except OSError:
                continue
    elif config.IS_MAC:
        names.update(p.stem for p in Path("/Applications").glob("*.app"))
    else:
        out = subprocess.run(["dpkg-query", "-W", "-f=${Package} ${Version}\\n"], capture_output=True, text=True).stdout if shutil.which("dpkg-query") else ""
        names.update(line.strip() for line in out.splitlines() if line.strip())
    q = filter.lower().strip()
    found = sorted(n for n in names if not q or q in n.lower())
    return {"count": len(found), "apps": found[:max(1, limit)]}


def _os_notification(title: str, message: str) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if config.IS_WINDOWS:
        t, m = title.replace("'", "''"), message.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms;$n=New-Object System.Windows.Forms.NotifyIcon;"
              "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
              f"$n.ShowBalloonTip(6000,'{t}','{m}','Info');Start-Sleep 7;$n.Dispose()")
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps], creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif config.IS_MAC:
        t, m = title.replace('"', "'"), message.replace('"', "'")
        subprocess.Popen(["osascript", "-e", f'display notification "{m}" with title "{t}"'])
    elif shutil.which("notify-send"):
        subprocess.Popen(["notify-send", title, message])


@tool(category="app")
def desktop_notify(title: str, message: str) -> str:
    """Show a pop-up notification on the PC (and in the Nasko window).

    Args:
        title: Short heading.
        message: The notification text.
    """
    bus.emit("toast", text=f"{title}: {message}", sticky=True)
    try:
        _os_notification(title, message)
    except Exception:
        pass
    return "Notification shown."
