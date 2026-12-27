"""Text shortcuts, filling in forms, scanning paper, subscriptions."""
from __future__ import annotations

import io
import json
import re
import time
from datetime import date, datetime, timedelta

from .. import camera, guard, popups, snippets
from ..store import JsonList
from .common import need_file, save_dir, stamp
from .registry import _CONFIRM, tool

# ------------------------------------------------------------------ text shortcuts


@tool(confirm=lambda a: (f"Make the text shortcut {a.get('key')}?\nTyping it anywhere becomes:\n{a.get('text')}\n\nFor this I look at the last letters you type. They are never saved or sent, and I skip password boxes."
                         if a.get("action") == "add" else None), category="input")
def text_shortcut(action: str, key: str = "", text: str = "") -> dict:
    """Text shortcuts that work in every program: type ;mail and it becomes the full address. {date} and {time} are filled in.

    Args:
        action: add, list or remove.
        key: What to type. It gets a ; in front if it doesn't start with a sign.
        text: What it becomes.
    """
    key = key.strip()
    if key and key[0].isalnum():
        key = ";" + key
    if action == "list":
        return {"shortcuts": [f"{s['key']} = {s['text'][:80]}" for s in snippets.SNIPPETS.all()]}
    if len(key) < 3 or " " in key:
        return {"error": "The shortcut needs at least two letters and no spaces, like ;mail."}
    old = next((s for s in snippets.SNIPPETS.all() if s["key"].lower() == key.lower()), None)
    if old:
        snippets.SNIPPETS.remove(old["id"])
    if action == "remove":
        if not snippets.SNIPPETS.all():
            snippets.stop()
        return {"result": "Removed."} if old else {"error": f"There is no {key}."}
    if not text:
        return {"error": "What should it become?"}
    snippets.SNIPPETS.add({"key": key, "text": text})
    snippets.start()
    return {"result": f"Done. Type {key} anywhere."}


# ------------------------------------------------------------------ my details, and filling in forms
DETAILS = JsonList("my_details.json", keep=1)
_NEVER = re.compile(r"password|passcode|\bpin\b|cvv|cvc|card.?n|iban|credit|debit|passport|\bid.?(card|number)|egn|егн|парола|карта|ssn|social.?sec|security.?code|captcha", re.I)


def details() -> dict:
    return {k: v for k, v in (DETAILS.all() or [{}])[-1].items() if k != "id"}


@tool(category="input")
def my_details(action: str = "list", name: str = "", value: str = "") -> dict:
    """The user's details for filling in forms: name, address, school, phone, birthday... Kept only on this PC. Never save passwords, card or ID numbers here.

    Args:
        action: list, set or forget.
        name: Which detail, e.g. 'full name' or 'school'.
        value: set: what it is.
    """
    d, key = details(), name.lower().strip()
    if action == "list":
        return {"details": d}
    if not key:
        return {"error": "Which detail?"}
    if action == "forget":
        d.pop(key, None)
    elif _NEVER.search(key) or re.fullmatch(r"[\d \-]{13,}", value):
        return {"error": "I don't keep passwords, card numbers or ID numbers. Use a password manager for those."}
    else:
        d[key] = value.strip()
    DETAILS.save([{"id": "d", **d}])
    return {"result": f"{'Forgot' if action == 'forget' else 'Saved'} {key}."}


@tool(category="input", timeout=240)
async def fill_form() -> str:
    """Fill in the form that is open on screen with the user's saved details (my_details). Shows what goes where first, and never presses Send."""
    import asyncio

    d = details()
    if not d:
        return "I don't know your details yet. Ask for the full name, address, school and so on, and save them with my_details."
    from .vision_tools import _ask_model, _grab

    image, _ = await asyncio.to_thread(_grab)
    raw = await asyncio.to_thread(_ask_model, image, (
        "Find the EMPTY form fields in this screenshot that these details fit: " + ", ".join(d) + ". Skip fields for passwords, cards, bank, ID numbers, search boxes and captchas. JSON list only: "
        '[{"label": "the field\'s label", "detail": "one of the detail names, exactly", "point": [y, x]}] with the middle of the field, 0-1000. Empty list if there is no form.'), True)
    try:
        found = [f for f in json.loads(raw) if f.get("detail") in d and len(f.get("point", [])) == 2 and not _NEVER.search(str(f.get("label", "")))]
    except (ValueError, AttributeError, TypeError):
        found = []
    if not found:
        return "I can't see an empty form that fits your details."
    confirm = _CONFIRM.get() or popups.ask_user
    if not await confirm("Fill in this form? I won't press Send. Hands off the mouse for a moment.\n\n" + "\n".join(f"{f['label']}: {d[f['detail']]}" for f in found)):
        return "Okay, I left it alone."

    def work() -> int:
        import pyautogui

        from .input_tools import _BLOCKED, _pg, type_text

        pg, (w, h), n = _pg(), pyautogui.size(), 0
        time.sleep(0.4)
        for f in found:
            y, x = f["point"]
            px, py = int(x / 1000 * w), int(y / 1000 * h)
            if guard.is_own_window(guard.title_at(px, py)):
                continue
            pg.click(px, py)
            time.sleep(0.25)
            if type_text(d[f["detail"]].replace("\n", " ")) == _BLOCKED:
                break
            n += 1
        return n

    n = await asyncio.to_thread(work)
    return f"I filled in {n} of {len(found)} fields. Check them, then send it yourself."


# ------------------------------------------------------------------ paper scanner

def flatten(img, corners: list[tuple[float, float]] | None):
    """Cut the page out of a photo, straighten it and make the paper white. corners: top left, top right, bottom right, bottom left, in pixels."""
    import numpy as np
    from PIL import Image, ImageFilter

    img = img.convert("RGB")
    if corners:
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = corners
        w = int(max(np.hypot(x1 - x0, y1 - y0), np.hypot(x2 - x3, y2 - y3)))
        h = int(max(np.hypot(x3 - x0, y3 - y0), np.hypot(x2 - x1, y2 - y1)))
        rows, rhs = [], []
        for (X, Y), (x, y) in zip([(0, 0), (w, 0), (w, h), (0, h)], corners):
            rows += [[X, Y, 1, 0, 0, 0, -x * X, -x * Y], [0, 0, 0, X, Y, 1, -y * X, -y * Y]]
            rhs += [x, y]
        img = img.transform((w, h), Image.PERSPECTIVE, np.linalg.solve(np.array(rows, float), np.array(rhs, float)).tolist(), Image.BICUBIC)
    if min(img.size) < 1000:
        k = 1400 / min(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    a = np.asarray(img, dtype=np.float32)
    small = img.resize((max(1, img.width // 8), max(1, img.height // 8)))
    paper = np.asarray(small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(12)).resize(img.size, Image.BILINEAR), dtype=np.float32)      # how bright empty paper is, at each spot
    flat = np.clip(a / np.maximum(paper, 30) * 255, 0, 255)
    return Image.fromarray(np.clip((flat - 60) * 255 / 175, 0, 255).astype("uint8")).filter(ImageFilter.UnsharpMask(2, 60, 3))


def _corners(jpeg: bytes, size: tuple[int, int]):
    from .vision_tools import _ask_model

    raw = _ask_model(jpeg, 'Find the sheet of paper (document, receipt, page) in this photo. JSON only: {"corners": [[y, x], [y, x], [y, x], [y, x]]} = top left, top right, bottom right, bottom left of the '
                           "paper as it should be read, 0-1000. {} if there is no paper.", as_json=True)
    try:
        pts = [(p[1] / 1000 * size[0], p[0] / 1000 * size[1]) for p in json.loads(raw)["corners"]]
        area = abs(sum(pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1] for i in range(4))) / 2
        return pts if len(pts) == 4 and area > 0.06 * size[0] * size[1] else None
    except (ValueError, KeyError, TypeError, IndexError):
        return None


@tool(category="documents", timeout=120)
async def scan_document(photo: str = "", add_to: str = "") -> str:
    """Scan paper into a clean, straight PDF: hold it up to the webcam, or use a photo. For more pages call it again with add_to.

    Args:
        photo: A photo of the page, or empty to use the webcam now.
        add_to: An earlier scan (PDF) to add this page to.
    """
    import asyncio

    from PIL import Image, ImageOps

    data = need_file(photo).read_bytes() if photo else await camera.capture()

    def work() -> str:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        img.thumbnail((3000, 3000))
        small = img.copy()
        small.thumbnail((1280, 1280))
        buf = io.BytesIO()
        small.save(buf, format="JPEG", quality=85)
        corners = _corners(buf.getvalue(), img.size)
        page = flatten(img, corners)
        out = io.BytesIO()
        page.save(out, format="PDF", resolution=200)
        from pypdf import PdfReader, PdfWriter

        writer, dest = PdfWriter(), save_dir("Pictures").parent.parent / "Documents" / "Nasko Scans" / f"scan_{stamp()}.pdf"
        if add_to:
            dest = need_file(add_to, {".pdf"})
            for p in PdfReader(str(dest)).pages:
                writer.add_page(p)
            from .. import undo

            undo.before_write(dest)
        for p in PdfReader(out).pages:
            writer.add_page(p)
        dest.parent.mkdir(parents=True, exist_ok=True)
        n = len(writer.pages)
        with dest.open("wb") as f:
            writer.write(f)
        return f"Saved {dest} ({n} page{'s' if n > 1 else ''})." + ("" if corners else " I couldn't find the paper's edges, so I kept the whole picture. A dark table behind it helps.")

    return await asyncio.to_thread(work)


# ------------------------------------------------------------------ subscriptions
SUBS = JsonList("subscriptions.json", keep=200)


def renew(start: str, every: str, today: date | None = None) -> date:
    """The next payment day on or after today."""
    today, first = today or date.today(), date.fromisoformat(start)
    if every == "week":
        return first if first >= today else today + timedelta(days=(first - today).days % 7)
    n, step = 0, 12 if every == "year" else 1
    while True:
        m = first.month - 1 + n * step
        y, m = first.year + m // 12, m % 12 + 1
        last = (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)).day
        d = date(y, m, min(first.day, last))
        if d >= today:
            return d
        n += 1


def monthly(s: dict) -> float:
    return s["price"] * {"week": 52 / 12, "year": 1 / 12}.get(s["every"], 1)


@tool(category="companion")
def subscriptions(action: str = "list", name: str = "", price: float = 0, currency: str = "EUR", every: str = "month", next_payment: str = "") -> dict:
    """What the user pays for regularly: Netflix, Spotify, phone... Shows the total and warns three days before a payment.

    Args:
        action: list, add or remove.
        name: What it is.
        price: How much each time.
        currency: EUR, USD, BGN...
        every: week, month or year.
        next_payment: The next (or any past) payment day, 'YYYY-MM-DD'.
    """
    items = SUBS.all()
    if action == "add":
        if not name or price <= 0:
            return {"error": "I need the name and the price."}
        every = {"weekly": "week", "yearly": "year", "annual": "year"}.get(every.lower(), every.lower())
        every = every if every in ("week", "month", "year") else "month"
        start = datetime.fromisoformat(next_payment).date().isoformat() if next_payment else date.today().isoformat()
        for s in items:
            if s["name"].lower() == name.lower():
                SUBS.remove(s["id"])
        SUBS.add({"name": name, "price": price, "currency": currency.upper(), "every": every, "start": start, "warned": ""})
        return {"result": f"{name}: {price:g} {currency.upper()} every {every}, next on {renew(start, every)}."}
    if action == "remove":
        hits = [s for s in items if name and name.lower() in s["name"].lower()]
        if len(hits) != 1:
            return {"error": "Which one? " + ", ".join(s["name"] for s in hits or items)}
        SUBS.remove(hits[0]["id"])
        return {"result": f"Removed {hits[0]['name']} from the list. That doesn't cancel it: do that on its website."}
    total: dict[str, float] = {}
    for s in items:
        total[s["currency"]] = total.get(s["currency"], 0) + monthly(s)
    return {"subscriptions": [f"{s['name']}: {s['price']:g} {s['currency']} a {s['every']}, next {renew(s['start'], s['every'])}" for s in sorted(items, key=lambda s: renew(s["start"], s["every"]))],
            "per_month": {c: round(v, 2) for c, v in total.items()}, "per_year": {c: round(v * 12, 2) for c, v in total.items()}}


def subs_tick(now: float) -> None:
    from .. import proactive

    for s in SUBS.all():
        due = renew(s["start"], s["every"])
        if 0 <= (due - date.today()).days <= 3 and s.get("warned") != due.isoformat():
            SUBS.update(s["id"], warned=due.isoformat())
            proactive.say(f"{s['name']} renews on {due:%A}: {s['price']:g} {s['currency']}. Still using it?")
            return
