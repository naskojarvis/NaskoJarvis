"""Quick facts from free services that need no key: routes, clocks, units, sky, IPs, parcels, NASA."""
from __future__ import annotations

import math
import re
import webbrowser
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import requests

from .. import calendar_store, config, popups
from .registry import tool

_UA = {"User-Agent": "NaskoJarvis/7 (personal assistant)"}


def _get(url: str, /, **params) -> dict:
    r = requests.get(url, params=params, headers=_UA, timeout=20)
    r.raise_for_status()
    return r.json()


def _place(name: str) -> dict:
    name = name.strip() or config.DEFAULT_CITY
    if not name:
        raise ValueError("Which place? (Or set DEFAULT_CITY in .env.)")
    hits = _get("https://geocoding-api.open-meteo.com/v1/search", name=name, count=1).get("results")
    if not hits:
        raise LookupError(f"I don't know a place called '{name}'.")
    return hits[0]


def _address(text: str) -> tuple[float, float, str]:
    hits = _get("https://nominatim.openstreetmap.org/search", q=text, format="json", limit=1)
    if not hits:
        raise LookupError(f"I can't find '{text}' on the map.")
    return float(hits[0]["lat"]), float(hits[0]["lon"]), hits[0]["display_name"]


@tool(category="info", timeout=60)
def directions(destination: str, start: str = "", mode: str = "car", open_map: bool = False) -> dict:
    """Distance and travel time between two places, without live traffic.

    Args:
        destination: Where to.
        start: Where from; empty uses the user's own city.
        mode: car, bike or foot.
        open_map: True to also open the route in Google Maps, which has live traffic.
    """
    a, b = start or config.DEFAULT_CITY, destination
    if not a:
        return {"error": "Where from? (Or set DEFAULT_CITY in .env.)"}
    if open_map:
        webbrowser.open(f"https://www.google.com/maps/dir/?api=1&origin={quote(a)}&destination={quote(b)}"
                        f"&travelmode={ {'bike': 'bicycling', 'foot': 'walking'}.get(mode, 'driving')}")
    (la, lo, na), (lb, lp, nb) = _address(a), _address(b)
    server = {"bike": "routed-bike", "foot": "routed-foot"}.get(mode, "routed-car")
    route = _get(f"https://routing.openstreetmap.de/{server}/route/v1/driving/{lo},{la};{lp},{lb}", overview="false")["routes"][0]
    mins = round(route["duration"] / 60)
    return {"from": na[:80], "to": nb[:80], "distance_km": round(route["distance"] / 1000, 1),
            "time": f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min", "note": "Without traffic."}


@tool(category="info", timeout=40)
def world_clock(places: str) -> dict:
    """The time now in one or more cities, and the difference from here.

    Args:
        places: Cities separated by commas.
    """
    from zoneinfo import ZoneInfo

    out, here = {}, datetime.now().astimezone()
    for name in [p.strip() for p in places.split(",") if p.strip()][:8]:
        try:
            p = _place(name)
        except LookupError as exc:
            out[name] = str(exc)
            continue
        there = here.astimezone(ZoneInfo(p["timezone"]))
        diff = (there.utcoffset() - here.utcoffset()).total_seconds() / 3600
        out[f"{p['name']}, {p.get('country', '')}"] = f"{there:%H:%M %A}, {diff:+g} h from here"
    return out


_UNITS = {
    "length": {"mm": .001, "cm": .01, "m": 1, "km": 1000, "in": .0254, "inch": .0254, "ft": .3048, "feet": .3048, "yd": .9144, "mi": 1609.344, "mile": 1609.344},
    "weight": {"mg": 1e-6, "g": .001, "kg": 1, "t": 1000, "oz": .028349523125, "lb": .45359237, "pound": .45359237, "st": 6.35029318},
    "volume": {"ml": .001, "l": 1, "liter": 1, "litre": 1, "tsp": .00492892, "tbsp": .0147868, "cup": .236588, "floz": .0295735, "pt": .473176, "gal": 3.785411784, "gallon": 3.785411784},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "kmh": 1 / 3.6, "mph": .44704, "kn": .514444, "knot": .514444},
    "area": {"m2": 1, "km2": 1e6, "ha": 1e4, "acre": 4046.8564224, "ft2": .09290304, "sqft": .09290304, "dka": 1000},
    "data": {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4},
    "time": {"s": 1, "min": 60, "h": 3600, "hour": 3600, "day": 86400, "week": 604800},
    "power": {"w": 1, "kw": 1000, "hp": 745.699872, "ps": 735.49875},
    "energy": {"j": 1, "kj": 1000, "cal": 4.184, "kcal": 4184, "wh": 3600, "kwh": 3.6e6},
    "pressure": {"pa": 1, "kpa": 1000, "bar": 1e5, "psi": 6894.757, "atm": 101325},
}


def _unit(u: str) -> str:
    u = u.lower().strip().replace("°", "").replace("²", "2").replace(" ", "")
    known = {k for t in _UNITS.values() for k in t} | {"c", "f", "k"}
    names = {"celsius": "c", "fahrenheit": "f", "kelvin": "k", "kilometers": "km", "kilometres": "km", "meters": "m", "metres": "m", "kilograms": "kg",
             "grams": "g", "ounces": "oz", "inches": "in", "foot": "ft", "seconds": "s", "minutes": "min"}
    return names.get(u) or (u if u in known else u[:-1] if u.endswith("s") and u[:-1] in known else u)


@tool(category="info")
def convert_units(value: float, from_unit: str, to_unit: str) -> str:
    """Convert units: length, weight, volume, speed, area, data, time, power, energy, pressure, temperature. For money use convert_currency.

    Args:
        value: The number.
        from_unit: e.g. lb, km, F, gal.
        to_unit: e.g. kg, mi, C, l.
    """
    a, b = _unit(from_unit), _unit(to_unit)
    if a in ("c", "f", "k") and b in ("c", "f", "k"):
        c = value if a == "c" else (value - 32) / 1.8 if a == "f" else value - 273.15
        res = c if b == "c" else c * 1.8 + 32 if b == "f" else c + 273.15
        return f"{value:g} °{a.upper()} = {round(res, 2):g} °{b.upper()}"
    for table in _UNITS.values():
        if a in table and b in table:
            return f"{value:g} {from_unit} = {float(f'{value * table[a] / table[b]:.6g}'):g} {to_unit}"
    return f"I can't convert {from_unit} to {to_unit}."


def moon(day: date) -> tuple[str, int]:
    age = ((datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc) - datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)).total_seconds() / 86400) % 29.530588853
    names = ["New moon", "Waxing crescent", "First quarter", "Waxing gibbous", "Full moon", "Waning gibbous", "Last quarter", "Waning crescent"]
    return names[int(age / 29.530588853 * 8 + 0.5) % 8], round((1 - math.cos(2 * math.pi * age / 29.530588853)) * 50)


@tool(category="info", timeout=40)
def sun_and_moon(city: str = "") -> dict:
    """Sunrise, sunset and the moon phase today.

    Args:
        city: City, or empty for the user's own.
    """
    p = _place(city)
    d = _get("https://api.open-meteo.com/v1/forecast", latitude=p["latitude"], longitude=p["longitude"], daily="sunrise,sunset", timezone="auto", forecast_days=1)["daily"]
    phase, lit = moon(date.today())
    return {"place": p["name"], "sunrise": d["sunrise"][0][11:], "sunset": d["sunset"][0][11:], "moon": f"{phase}, {lit}% lit"}


@tool(category="info")
def days_until(what: str) -> str:
    """Count the days to a date or to an event in the calendar.

    Args:
        what: 'YYYY-MM-DD', or words from a calendar event's title.
    """
    today = date.today()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", what.strip()):
        day, name = date.fromisoformat(what.strip()), what.strip()
    else:
        now = datetime.now()
        hit = next((e for e in calendar_store.between(now, now + timedelta(days=370)) if what.lower() in e["title"].lower()), None)
        if not hit:
            return f"There's no '{what}' in your calendar in the next year. Give me a date."
        day, name = calendar_store.parse(hit["start"]).date(), hit["title"]
    n = (day - today).days
    return f"{name} is today!" if n == 0 else f"{n} days until {name} ({day:%A %d %B})." if n > 0 else f"{name} was {-n} days ago."


@tool(category="info", timeout=30)
def ip_info(address: str = "") -> dict:
    """Roughly where an IP address or website is, and who runs it.

    Args:
        address: IP or domain, or empty for this PC's own public address.
    """
    if address and not re.fullmatch(r"[\w.:\-]{3,100}", address):
        return {"error": "That isn't an IP address or domain."}
    d = _get(f"http://ip-api.com/json/{address}", fields="status,message,country,city,isp,org,query")
    return {k: v for k, v in d.items() if v and k != "status"} if d.get("status") == "success" else {"error": d.get("message", "Not found.")}


@tool(category="info")
def track_package(number: str) -> str:
    """Open live tracking for a parcel number (works for most couriers).

    Args:
        number: The tracking number.
    """
    n = re.sub(r"\s", "", number)
    if not re.fullmatch(r"[A-Za-z0-9\-]{6,40}", n):
        return "That doesn't look like a tracking number."
    webbrowser.open(f"https://parcelsapp.com/en/tracking/{n}")
    return "The tracking page is open."


@tool(confirm=lambda a: f"Send this link to is.gd to make it short? Anyone with the short link can open it.\n{a['url'][:300]}", category="info", timeout=30)
def shorten_url(url: str) -> dict:
    """Make a short link and copy it.

    Args:
        url: The long link.
    """
    import pyperclip

    if not url.startswith(("http://", "https://")):
        return {"error": "That isn't a web link."}
    d = _get("https://is.gd/create.php", format="json", url=url)
    if "shorturl" not in d:
        return {"error": d.get("errormessage", "It didn't work.")}
    pyperclip.copy(d["shorturl"])
    return {"short": d["shorturl"], "note": "Copied."}


@tool(category="info", timeout=40)
def nasa_picture(open_it: bool = True) -> dict:
    """NASA's astronomy picture of the day, with its story.

    Args:
        open_it: Show the picture in the browser.
    """
    try:
        d = _get("https://api.nasa.gov/planetary/apod", api_key="DEMO_KEY")
    except requests.RequestException:
        if open_it:
            webbrowser.open("https://apod.nasa.gov/apod/astropix.html")
        return {"result": "NASA's picture service isn't answering right now" + (", so I opened their page instead." if open_it else ". Their page is apod.nasa.gov.")}
    link = d.get("hdurl") or d.get("url", "")
    if open_it and link.startswith("https://"):
        webbrowser.open(link)
    return {"title": d.get("title"), "story": d.get("explanation", "")[:900]}


@tool(category="info", timeout=60)
def how_to(task: str) -> str:
    """A short step-by-step guide, shown on screen so the user can follow along.

    Args:
        task: What they want to do, e.g. 'tie a tie'.
    """
    from .. import llm

    steps = llm.ask(f"How to: {task}. Give at most 8 short numbered steps, plain text, then one common mistake to avoid. Mention safety if it matters.")
    popups.show(f"How to: {task}"[:100], steps)
    return "The steps are on screen. Read out only the first one and offer to go through them.\n" + steps[:1500]
