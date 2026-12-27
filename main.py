"""NaskoJarvis launcher.

  python main.py                 start and open the window
  python main.py --tray          start hidden in the system tray (no window until you open it)
  python main.py --install-autostart / --remove-autostart
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
import threading
import time

import uvicorn

from nasko import __version__, autostart, config, desktop, remote
from nasko.tools import REGISTRY, is_available

BANNER = r"""
  _  _   _   ___ _  _____        _   _      ___ _   _ ___
 | \| | /_\ / __| |/ / _ \    _ | | /_\ \ / / | | / __|
 | .` |/ _ \\__ \ ' < (_) |  | || |/ _ \ V /| |_| \__ \
 |_|\_/_/ \_\___/_|\_\___/    \__//_/ \_\_/  \___/|___/
"""

SERVERS: list[uvicorn.Server] = []


def disable_windows_ducking() -> None:
    """Windows lowers ALL other sound (music, YouTube, even Nasko's own voice) by up to 80% whenever an app opens
    the mic as a "communications" stream, which Chrome does when echo cancellation is on. Setting the preference
    to "Do nothing" (same as Sound > More sound settings > Communications) stops that."""
    if not config.IS_WINDOWS:
        return
    try:
        import winreg

        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Multimedia\Audio")
        winreg.SetValueEx(key, "UserDuckingPreference", 0, winreg.REG_DWORD, 3)  # 3 = do nothing
        winreg.CloseKey(key)
    except Exception as exc:  # never block startup over this
        print(f"  [!] Could not turn off Windows audio ducking automatically ({exc}). See README > Troubleshooting.")


def open_ui() -> None:
    desktop.open_main()


def already_running() -> bool:
    """Is another Nasko on our port? The same version: just show his window. An older one that knows how: ask it to leave."""
    import requests

    base = f"http://localhost:{config.PORT}"
    try:
        old = requests.get(f"{base}/api/info", timeout=2).json()
    except Exception:
        return False
    if old.get("name") != "NaskoJarvis":
        print(f"  [!] Another program is using port {config.PORT}. Set PORT=8770 in .env.")
        return True
    if old.get("version") == __version__:
        print("  Nasko is already running. Opening his window.")
        open_ui()
        return True
    with contextlib.suppress(Exception):
        if requests.post(f"{base}/api/quit", timeout=3).ok:
            time.sleep(4)
            return False
    import psutil

    for p in psutil.process_iter(["pid", "cmdline"]):       # versions before 7 can't be asked, so stop that one process
        try:
            if p.pid != os.getpid() and any(str(c).endswith("main.py") for c in p.info["cmdline"] or []) and p.cwd().rstrip("\\/") == str(config.ROOT):
                p.terminate()
                p.wait(5)
                time.sleep(1)
                return False
        except psutil.Error:
            continue
    print(f"  [!] Nasko {old.get('version')} is still running. Close its black console window, then start me again.")
    return True


def quit_app() -> None:
    for s in SERVERS:
        s.should_exit = True
    threading.Timer(2.0, lambda: os._exit(0)).start()


async def serve() -> None:
    cfgs = [uvicorn.Config("nasko.server:app", host=config.HOST, port=config.PORT, log_level="warning")]
    if remote.enabled():
        cert, key = remote.ensure_cert()
        cfgs.append(uvicorn.Config("nasko.server:app", host="0.0.0.0", port=config.REMOTE_PORT,
                                   ssl_certfile=cert, ssl_keyfile=key, log_level="warning"))
    for cfg in cfgs:
        server = uvicorn.Server(cfg)
        server.capture_signals = contextlib.nullcontext  # Ctrl+C is handled once, by us
        SERVERS.append(server)
    loop = asyncio.get_running_loop()

    def _handler(signum, frame):  # Ctrl+C / terminate: stop both servers cleanly, no scary tracebacks
        loop.call_soon_threadsafe(lambda: [setattr(s, "should_exit", True) for s in SERVERS])

    signal.signal(signal.SIGINT, _handler)
    with contextlib.suppress(Exception):
        signal.signal(signal.SIGTERM, _handler)
    await asyncio.gather(*(s.serve() for s in SERVERS))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tray", action="store_true", help="start in the system tray, no window")
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--install-autostart", action="store_true")
    ap.add_argument("--remove-autostart", action="store_true")
    args = ap.parse_args()

    if args.install_autostart or args.remove_autostart:
        autostart.set_enabled(args.install_autostart)
        print("NaskoJarvis will start with your computer." if args.install_autostart else "Autostart removed.")
        return

    windowless = sys.stdout is None
    if windowless:                      # started from the desktop icon or at log-in: messages go to a file
        sys.stdout = sys.stderr = open(config.DATA_DIR / "nasko.log", "w", encoding="utf-8", buffering=1)
    print(BANNER)
    if already_running():
        time.sleep(4)
        return
    disable_windows_ducking()
    on = sum(1 for t in REGISTRY.values() if is_available(t))
    print(f"  NaskoJarvis v{__version__}  |  {on} tools active  |  model: {config.LIVE_MODEL}")
    if not config.GEMINI_API_KEY:
        print("\n  [!] No API key found. Copy .env.example to .env and put your Gemini key in it:")
        print("      GEMINI_API_KEY=your_key_here   (free at https://aistudio.google.com/apikey)\n")
    print(f"  This PC:  http://localhost:{config.PORT}")
    if remote.enabled():
        print(f"  Phone:    {remote.url()}   PIN: {remote.pin()}   (same Wi-Fi; accept the certificate warning once)")
    print("  Ctrl+C to quit\n")
    if config.TELEGRAM_BOT_TOKEN:
        print("  Telegram remote control: on")
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    tray_mode = args.tray or config.TRAY
    if tray_mode or windowless:         # without a console the tray icon is how you quit him
        from nasko import tray

        tray.start(open_ui, quit_app)
    if not (tray_mode or args.no_window):
        threading.Thread(target=lambda: (time.sleep(1.4), open_ui()), daemon=True).start()
    asyncio.run(serve())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)