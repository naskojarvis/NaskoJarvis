"""Web search, pages, weather, Wikipedia, currency and YouTube. No extra API keys needed."""
from __future__ import annotations

import re
import webbrowser
from urllib.parse import quote

import requests

from .. import config, guard
from .registry import tool

_UA = {"User-Agent": "Mozilla/5.0 (NaskoJarvis) AppleWebKit/537.36 Chrome/124 Safari/537.36",
       "Accept-Language": "en-US,en;q=0.8"}


def _ddgs():
    try:
        from ddgs import DDGS
    except ImportError:  # older package name
        from duckduckgo_search import DDGS  # type: ignore
    return DDGS()


@tool(category="web")
def web_search(query: str, max_results: int = 5) -> dict:
    """Search the web for current information, facts, prices, sports, anything recent.

    Args:
        query: What to search for.
        max_results: How many results (1-8).
    """
    n = max(1, min(8, max_results))
    try:
        rows = [{"title": r.get("title"), "snippet": r.get("body"), "url": r.get("href")} for r in _ddgs().text(query, max_results=n)]
    except Exception:                       # the search site found nothing or turned us away: ask Google through Gemini, then Wikipedia
        rows = []
    if rows:
        return {"query": query, "results": rows}
    try:
        from google.genai import types

        from .. import llm

        gemini = llm.client()
        res = llm.generate(gemini, model=config.FAST_MODEL, contents=f"Search the web and answer briefly with facts: {query}", config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]))
        meta = res.candidates[0].grounding_metadata if res.candidates else None
        if res.text and meta and meta.grounding_chunks:
            return {"query": query, "answer": res.text[:3000], "results": [{"title": c.web.title, "url": c.web.uri} for c in meta.grounding_chunks if c.web][:n]}
    except Exception:
        pass
    a = wiki_article(query, "bg" if re.search("[а-яА-Я]", query) else "en")
    return {"query": query, "results": [{"title": a["title"], "snippet": a["summary"][:700], "url": a["url"]}]} if a else {"error": "The search found nothing. Try fewer or other words."}


@tool(category="web")
def news_search(topic: str, max_results: int = 5) -> dict:
    """Get the latest news headlines on a topic.

    Args:
        topic: The news topic.
        max_results: How many stories (1-8).
    """
    rows = _ddgs().news(topic, max_results=max(1, min(8, max_results)))
    return {"topic": topic, "stories": [{"title": r.get("title"), "source": r.get("source"), "date": r.get("date"),
                                         "summary": r.get("body"), "url": r.get("url")} for r in rows]}


@tool(category="web")
def read_webpage(url: str, max_chars: int = 4000) -> dict:
    """Open a web page and read its text (to get details a search snippet doesn't have).

    Args:
        url: Page address.
        max_chars: Maximum characters of text to return.
    """
    from bs4 import BeautifulSoup

    if not url.startswith("http"):
        url = "https://" + url
    if guard.is_own_server(url):
        raise PermissionError("Refusing to call Nasko's own server.")
    resp = requests.get(url, headers=_UA, timeout=12)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for el in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"]):
        el.decompose()
    lines = [ln.strip() for ln in soup.get_text("\n").splitlines()]
    text = "\n".join(ln for ln in lines if len(ln) > 25)
    title = soup.title.string.strip() if soup.title and soup.title.string else url
    return {"title": title, "text": text[:max_chars]}


_WMO = {0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
        51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "violent showers",
        95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


@tool(category="web")
def get_weather(city: str = "") -> dict:
    """Get the current weather and a 3-day forecast for a city.

    Args:
        city: City name. Leave empty to use the default city.
    """
    city = city.strip() or config.DEFAULT_CITY
    if not city:
        return {"error": "No city given and no DEFAULT_CITY is set in .env. Ask the user which city."}
    geo = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1}, timeout=10).json()
    if not geo.get("results"):
        return {"error": f"Couldn't find a place called '{city}'."}
    place = geo["results"][0]
    fc = requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"}).json()
    cur, day = fc["current"], fc["daily"]
    return {
        "place": f"{place['name']}, {place.get('country', '')}",
        "now": {"temp_c": cur["temperature_2m"], "feels_like_c": cur["apparent_temperature"],
                "humidity": cur["relative_humidity_2m"], "wind_kmh": cur["wind_speed_10m"],
                "sky": _WMO.get(cur["weather_code"], "unknown")},
        "forecast": [{"date": day["time"][i], "high_c": day["temperature_2m_max"][i], "low_c": day["temperature_2m_min"][i],
                      "rain_chance": day["precipitation_probability_max"][i], "sky": _WMO.get(day["weather_code"][i], "")}
                     for i in range(len(day["time"]))],
    }


@tool(category="web")
def wikipedia(topic: str) -> dict:
    """Get a short encyclopedia summary of a person, place, thing or concept.

    Args:
        topic: What to look up.
    """
    a = wiki_article(topic, "bg" if re.search("[а-яА-Я]", topic) else "en", 1800)
    return {"title": a["title"], "summary": a["summary"], "url": a["url"]} if a else {"error": f"Nothing on Wikipedia for '{topic}'."}


def wiki_article(topic: str, lang: str = "en", chars: int = 1800) -> dict | None:
    """The best matching article. Wikipedia turns away programs that pretend to be a browser: it wants to know who is asking."""
    from ..photos import UA

    r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", timeout=15, headers=UA, params={"action": "query", "generator": "search", "gsrsearch": topic, "gsrlimit": 1, "prop": "extracts|info", "inprop": "url",
                                                                                              "explaintext": 1, "format": "json", **({"exintro": 1} if chars < 2500 else {})})
    r.raise_for_status()
    pages = list(r.json().get("query", {}).get("pages", {}).values())
    return {"title": pages[0]["title"], "summary": pages[0].get("extract", "")[:chars], "url": pages[0].get("fullurl", f"https://{lang}.wikipedia.org/wiki/{quote(pages[0]['title'])}")} if pages else None


@tool(category="web")
def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    """Convert money between currencies using live rates.

    Args:
        amount: Amount to convert.
        from_currency: Three-letter code like USD.
        to_currency: Three-letter code like EUR.
    """
    src, dst = from_currency.upper().strip(), to_currency.upper().strip()
    data = requests.get(f"https://open.er-api.com/v6/latest/{src}", timeout=10).json()
    rate = (data.get("rates") or {}).get(dst)
    if not rate:
        return {"error": f"Couldn't get a rate for {src} to {dst}."}
    return {"amount": amount, "from": src, "to": dst, "rate": rate, "result": round(amount * rate, 2)}


def _normalize_url(url: str) -> str:
    return url if re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) else "https://" + url


@tool(category="web")
def open_url(url: str) -> str:
    """Open a website in the default browser.

    Args:
        url: Address like youtube.com or https://example.com/page.
    """
    full = _normalize_url(url)
    if not full.lower().startswith(("http://", "https://")):
        return "I only open normal web addresses."
    webbrowser.open(full)
    return f"Opened {url}."


@tool(category="web")
def play_youtube(query: str) -> str:
    """Open a video on the YouTube website. For playing songs or videos normally use play_song, Nasko's own player.

    Args:
        query: What to play, e.g. 'lofi hip hop' or 'Daft Punk Get Lucky'.
    """
    page = requests.get("https://www.youtube.com/results", params={"search_query": query}, headers=_UA, timeout=12).text
    m = re.search(r'"videoId":"([\w-]{11})"', page)
    if m:
        webbrowser.open(f"https://www.youtube.com/watch?v={m.group(1)}")
        return f"Playing '{query}' on YouTube."
    webbrowser.open("https://www.youtube.com/results?search_query=" + quote(query))
    return f"Opened YouTube results for '{query}'."


@tool(category="web")
def search_in_browser(query: str) -> str:
    """Open a Google search for the user to look at in their browser.

    Args:
        query: Search text.
    """
    webbrowser.open("https://www.google.com/search?q=" + quote(query))
    return f"Opened a Google search for '{query}'."
