"""Smart home through Home Assistant (lights, plugs, scenes, climate, locks...).
Set HA_URL (e.g. http://homeassistant.local:8123) and HA_TOKEN (a long-lived access token) in .env."""
from __future__ import annotations

import difflib
import json
import time

import requests

from .. import config
from .registry import tool

_cache: dict = {"t": 0.0, "states": []}
_RISKY = ("lock", "door", "garage", "alarm", "gate", "oven", "heater")


def _need() -> None:
    if not (config.HA_URL and config.HA_TOKEN):
        raise RuntimeError("Home Assistant isn't set up. Add HA_URL and HA_TOKEN to .env (see README).")


def _ha(method: str, path: str, **kw):
    _need()
    resp = requests.request(method, config.HA_URL.rstrip("/") + path, timeout=10,
                            headers={"Authorization": f"Bearer {config.HA_TOKEN}"}, **kw)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def _states(force: bool = False) -> list[dict]:
    if force or time.time() - _cache["t"] > 30:
        _cache["states"], _cache["t"] = _ha("GET", "/api/states"), time.time()
    return _cache["states"]


def _name(s: dict) -> str:
    return s.get("attributes", {}).get("friendly_name") or s["entity_id"]


def _find(query: str, domain: str | None = None) -> dict:
    q = query.lower().strip()
    pool = [s for s in _states() if not domain or s["entity_id"].startswith(domain + ".")]
    for s in pool:
        if q == s["entity_id"].lower() or q == _name(s).lower():
            return s
    contains = [s for s in pool if q in _name(s).lower() or q in s["entity_id"].lower()]
    if contains:
        return sorted(contains, key=lambda s: len(_name(s)))[0]
    names = {_name(s).lower(): s for s in pool}
    close = difflib.get_close_matches(q, list(names), n=1, cutoff=0.55)
    if close:
        return names[close[0]]
    raise LookupError(f"No device called '{query}'.")


def _risky(a: dict) -> str | None:
    text = (a.get("name", "") + a.get("action", "")).lower()
    return f"{a.get('action', 'Change')} '{a.get('name')}'?" if any(w in text for w in _RISKY) else None


@tool(category="home")
def ha_list_devices(domain: str = "light") -> dict:
    """List smart-home devices of one type: light, switch, climate, cover, lock, scene, sensor, media_player.

    Args:
        domain: Device type.
    """
    rows = [f"{_name(s)}: {s['state']}" for s in _states(force=True) if s["entity_id"].startswith(domain + ".")]
    return {"domain": domain, "devices": rows[:40]}


@tool(category="home")
def ha_state(name: str) -> dict:
    """Get the state of a smart-home device or sensor (e.g. 'living room temperature').

    Args:
        name: Device name as the user says it.
    """
    s = _find(name)
    attrs = s.get("attributes", {})
    return {"name": _name(s), "state": s["state"], "unit": attrs.get("unit_of_measurement", "")}


@tool(confirm=_risky, category="home")
def ha_switch(name: str, action: str = "turn_on") -> str:
    """Turn a light, plug, fan, or switch on/off, open or close a cover, lock or unlock a lock.

    Args:
        name: Device name, e.g. 'bedroom light'.
        action: turn_on, turn_off, toggle, open, close, lock or unlock.
    """
    s = _find(name)
    domain = s["entity_id"].split(".")[0]
    action = action.lower().strip()
    service = {"open": "open_cover", "close": "close_cover"}.get(action, action)
    if domain not in ("cover", "lock"):
        domain_svc = "homeassistant"
        service = service if service in ("turn_on", "turn_off", "toggle") else "toggle"
    else:
        domain_svc = domain
    _ha("POST", f"/api/services/{domain_svc}/{service}", json={"entity_id": s["entity_id"]})
    _cache["t"] = 0
    return f"{_name(s)}: {action}."


@tool(category="home")
def ha_set_light(name: str, brightness_percent: int = -1, color: str = "", warmth_kelvin: int = 0) -> str:
    """Set a light's brightness, colour or warmth.

    Args:
        name: Light name.
        brightness_percent: 0 to 100, or -1 to leave unchanged.
        color: A colour name like red, blue, warm white. Empty to leave unchanged.
        warmth_kelvin: Colour temperature, e.g. 2700 warm to 6500 cool. 0 to leave unchanged.
    """
    s = _find(name, "light")
    data: dict = {"entity_id": s["entity_id"]}
    if brightness_percent >= 0:
        data["brightness_pct"] = min(100, brightness_percent)
    if color:
        data["color_name"] = color.lower().replace(" ", "")
    if warmth_kelvin:
        data["kelvin"] = warmth_kelvin
    _ha("POST", "/api/services/light/turn_on", json=data)
    return f"Updated {_name(s)}."


@tool(category="home")
def ha_scene(name: str) -> str:
    """Activate a smart-home scene (e.g. 'movie night').

    Args:
        name: Scene name.
    """
    s = _find(name, "scene")
    _ha("POST", "/api/services/scene/turn_on", json={"entity_id": s["entity_id"]})
    return f"Scene {_name(s)} activated."


@tool(category="home")
def ha_set_temperature(name: str, temperature: float) -> str:
    """Set a thermostat / air conditioner target temperature.

    Args:
        name: Climate device name.
        temperature: Target temperature.
    """
    s = _find(name, "climate")
    _ha("POST", "/api/services/climate/set_temperature", json={"entity_id": s["entity_id"], "temperature": temperature})
    return f"{_name(s)} set to {temperature}."


@tool(confirm=lambda a: f"Call Home Assistant service {a['service']}?", category="home")
def ha_call_service(service: str, entity_id: str = "", data_json: str = "{}") -> str:
    """Advanced: call any Home Assistant service, e.g. 'media_player.volume_set'.

    Args:
        service: domain.service, e.g. fan.set_percentage.
        entity_id: Target entity id (optional).
        data_json: Extra service data as a JSON string.
    """
    domain, _, name = service.partition(".")
    data = json.loads(data_json or "{}")
    if entity_id:
        data["entity_id"] = entity_id
    _ha("POST", f"/api/services/{domain}/{name}", json=data)
    return f"Called {service}."
