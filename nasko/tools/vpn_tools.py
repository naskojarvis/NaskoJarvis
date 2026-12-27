"""WireGuard VPN on/off by voice. Set WG_CONFIG to your .conf file in .env.
On Windows, start NaskoJarvis as administrator for this to work."""
from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

import requests

from .. import config
from .registry import tool

_WG_WIN = r"C:\Program Files\WireGuard\wireguard.exe"


def _conf() -> Path:
    if not config.WG_CONFIG:
        raise RuntimeError("No VPN configured. Set WG_CONFIG=path\\to\\your.conf in .env (see README).")
    p = Path(config.WG_CONFIG)
    if not p.exists():
        raise RuntimeError(f"VPN config not found: {p}")
    return p


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin()) if config.IS_WINDOWS else True  # type: ignore[attr-defined]
    except Exception:
        return False


def _public_ip() -> str:
    try:
        return requests.get("https://api.ipify.org", timeout=6).text.strip()
    except requests.RequestException:
        return "unknown"


def _up(conf: Path) -> bool:
    if config.IS_WINDOWS:
        out = subprocess.run(["sc", "query", f"WireGuardTunnel${conf.stem}"], capture_output=True, text=True).stdout
        return "RUNNING" in out
    out = subprocess.run(["wg", "show", "interfaces"], capture_output=True, text=True).stdout
    return conf.stem in out.split()


@tool(category="network", timeout=40)
def vpn_connect() -> str:
    """Connect to the user's WireGuard VPN."""
    conf = _conf()
    if _up(conf):
        return f"The VPN is already connected. Public IP: {_public_ip()}."
    if config.IS_WINDOWS:
        if not _is_admin():
            return "I need administrator rights for that. Restart NaskoJarvis as administrator."
        cmd = [_WG_WIN, "/installtunnelservice", str(conf)]
    else:
        cmd = ["wg-quick", "up", str(conf)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return f"The VPN failed to start: {(res.stderr or res.stdout).strip()[:200]}"
    return f"VPN connected. Your public IP is now {_public_ip()}."


@tool(category="network", timeout=40)
def vpn_disconnect() -> str:
    """Disconnect the WireGuard VPN."""
    conf = _conf()
    if not _up(conf):
        return "The VPN is already off."
    if config.IS_WINDOWS:
        if not _is_admin():
            return "I need administrator rights for that. Restart NaskoJarvis as administrator."
        cmd = [_WG_WIN, "/uninstalltunnelservice", conf.stem]
    else:
        cmd = ["wg-quick", "down", str(conf)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return "VPN disconnected." if res.returncode == 0 else f"Couldn't disconnect: {(res.stderr or res.stdout).strip()[:200]}"


@tool(category="network", timeout=20)
def vpn_status() -> dict:
    """Check whether the VPN is on and what the public IP address is."""
    try:
        on = _up(_conf())
    except RuntimeError as exc:
        return {"error": str(exc)}
    return {"vpn_on": on, "public_ip": _public_ip()}
