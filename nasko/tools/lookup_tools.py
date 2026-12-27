"""Translate, define, and quick market prices."""
from __future__ import annotations

from .. import config
from .registry import tool

_UA = {"User-Agent": "NaskoJarvis/6"}


@tool(category="web", timeout=60)
def translate_text(text: str, to_language: str) -> dict:
    """Translate text into another language.

    Args:
        text: The text to translate.
        to_language: The target language, e.g. 'English', 'Bulgarian', 'Japanese'.
    """
    from .. import llm

    out = llm.ask(f"Translate the following into {to_language}. Return only the translation, nothing else.\n\n{text}")
    return {"translation": out.strip()}


@tool(category="web", timeout=60)
def define_word(word: str) -> dict:
    """Define a word or explain a phrase, with an example.

    Args:
        word: The word or phrase.
    """
    from .. import llm

    out = llm.ask(f"Define '{word}' in one or two plain sentences, then give one short example. Be concise.")
    return {"definition": out.strip()}


@tool(category="web", timeout=40)
def crypto_price(coin: str = "bitcoin", currency: str = "usd") -> dict:
    """Current price of a cryptocurrency.

    Args:
        coin: Coin id or name, e.g. bitcoin, ethereum, solana.
        currency: Currency, e.g. usd, eur, bgn.
    """
    import requests

    cur = currency.lower()
    r = requests.get("https://api.coingecko.com/api/v3/simple/price",
                     params={"ids": coin.lower(), "vs_currencies": cur, "include_24hr_change": "true"},
                     headers=_UA, timeout=20)
    data = r.json()
    if not data:
        return {"error": f"I don't know a coin called '{coin}'."}
    row = next(iter(data.values()))
    change = row.get(f"{cur}_24h_change")
    return {"coin": coin, "price": row.get(cur), "currency": cur.upper(),
            "change_24h": f"{change:+.1f}%" if change is not None else "?"}


@tool(category="web", timeout=40)
def stock_price(symbol: str) -> dict:
    """Latest price for a stock or index symbol (e.g. AAPL, MSFT, ^SPX).

    Args:
        symbol: The ticker symbol.
    """
    import requests

    sym = {"^SPX": "^GSPC", "SP500": "^GSPC", "NASDAQ": "^IXIC", "DOW": "^DJI"}.get(symbol.upper().strip(), symbol.upper().strip())
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": "5d", "interval": "1d"}, headers=_UA, timeout=20)
    rows = (r.json().get("chart") or {}).get("result") if r.ok or r.status_code == 404 else None
    if not rows:
        return {"error": f"No price for '{symbol}'. Use its short symbol, like AAPL or MSFT, or ^SPX for the S&P 500." if r.status_code == 404 else "The price service isn't answering right now. Try web_search."}
    m = rows[0]["meta"]
    closes = [c for c in rows[0]["indicators"]["quote"][0].get("close", []) if c is not None]
    price, before = m["regularMarketPrice"], closes[-2] if len(closes) > 1 else None
    return {"symbol": sym, "name": m.get("shortName", ""), "price": round(price, 2), "currency": m.get("currency"), "change_since_the_day_before": f"{(price / before - 1) * 100:+.1f}%" if before else None}
