"""Settings. Everything comes from the .env file next to main.py."""
from __future__ import annotations

import os
import platform
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DATA_DIR = Path(os.getenv("NASKO_DATA_DIR") or ROOT / "data")          # the tool check uses an empty one, so it can never touch yours
DATA_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    return default if raw is None or raw == "" else raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
LIVE_MODEL = os.getenv("LIVE_MODEL", "gemini-live-1").strip()
LIVE_FALLBACKS = [m.strip() for m in os.getenv("LIVE_FALLBACKS", "gemini-live-1,gemini-4-live,gemini-3.8-live").split(",") if m.strip()]   # tried in this order if it won't start
LIVE_FALLBACKS += [m for m in ("gemini-live-1", "gemini-4-live", "gemini-3.8-live", "gemini-3.1-flash-live-preview") if m not in LIVE_FALLBACKS]     # each has a free limit of its own
VISION_MODEL = os.getenv("VISION_MODEL", "gemini-3.5-flash-lite").strip()
USER_NAME = os.getenv("USER_NAME", "boss").strip() or "boss"
VOICE = os.getenv("VOICE", "Charon").strip() or "Charon"
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "").strip()
CONFIRM_DANGEROUS = _bool("CONFIRM_DANGEROUS", True)
SILENCE_MS = _int("SILENCE_MS", 700)
START_SENSITIVITY = os.getenv("START_SENSITIVITY", "high").strip().lower()   # high | low
END_SENSITIVITY = os.getenv("END_SENSITIVITY", "low").strip().lower()       # high | low
PREFIX_PADDING_MS = _int("PREFIX_PADDING_MS", 250)
OPEN_AS_APP = _bool("OPEN_AS_APP", True)
HOST = os.getenv("HOST", "127.0.0.1").strip()
PORT = _int("PORT", 8765)

VOICES = ["Charon", "Puck", "Kore", "Fenrir", "Aoede", "Orus", "Zephyr", "Leda", "Sulafat"]

SYSTEM = platform.system()  # "Windows", "Darwin", "Linux"
IS_WINDOWS = SYSTEM == "Windows"
IS_MAC = SYSTEM == "Darwin"
IS_LINUX = SYSTEM == "Linux"

TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-helium").strip()                   # thinking, writing, bigger jobs
FAST_MODEL = os.getenv("FAST_MODEL", "gemini-3.5-flash-lite").strip()           # small chores: summaries, captions, sorting
STRONG_MODEL = os.getenv("STRONG_MODEL", "gemini-3.8-flash").strip()             # does the bigger jobs when TEXT_MODEL is busy or over its limit
TEXT_FALLBACKS = [m.strip() for m in os.getenv("TEXT_FALLBACKS", "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.6-flash").split(",") if m.strip()]   # next best for big jobs, each with a free limit of its own
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()   # used when TEXT_MODEL is busy or over its limit
AGENT_MAX_STEPS = _int("AGENT_MAX_STEPS", 14)
THEME = os.getenv("THEME", "arc").strip()
WAKE_WORDS = [w.strip().lower() for w in os.getenv("WAKE_WORDS", "hey nasko,nasko,hey jarvis,jarvis").split(",") if w.strip()]
IDLE_SLEEP_MIN = _int("IDLE_SLEEP_MIN", 5)
HOTKEY = os.getenv("HOTKEY", "ctrl+alt+space").strip().lower()
MUSIC_SLEEP = _bool("MUSIC_SLEEP", True)            # stop listening after "play ...", so the song isn't taken for talking
MAGIC_KEY = os.getenv("MAGIC_KEY", "ctrl+alt+a").replace(" ", "").strip().lower()       # the menu for highlighted text, empty = off
TRAY = _bool("TRAY", False)

REMOTE_ACCESS = _bool("REMOTE_ACCESS", False)
REMOTE_PORT = _int("REMOTE_PORT", 8767)
REMOTE_PIN = os.getenv("REMOTE_PIN", "").strip()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "").strip()
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()
SPOTIFY_REDIRECT = os.getenv("SPOTIFY_REDIRECT", "http://127.0.0.1:8888/callback").strip()

HA_URL = os.getenv("HA_URL", "").strip()
HA_TOKEN = os.getenv("HA_TOKEN", "").strip()

WG_CONFIG = os.getenv("WG_CONFIG", "").strip()
GOOGLE_CREDENTIALS = Path(os.getenv("GOOGLE_CREDENTIALS", "") or DATA_DIR / "google_credentials.json")

# --- Gmail without Google Cloud: a Gmail "app password" (Google Account > Security > App passwords) ---
GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()

# Tools that may run WITHOUT a confirmation popup (comma separated tool names, or "all").
AUTO_APPROVE = {t.strip().lower() for t in os.getenv("AUTO_APPROVE", "").split(",") if t.strip()}

# Conversation memory
MEMORY_TURNS_IN_PROMPT = _int("MEMORY_TURNS_IN_PROMPT", 12)      # raw recent lines shown to Gemini on wake-up
MEMORY_SUMMARIES_IN_PROMPT = _int("MEMORY_SUMMARIES_IN_PROMPT", 6)

TOOL_TIMEOUT = 60          # seconds a single tool may run
MAX_TOOL_CHARS = 6000      # longest result sent back to the model
# --- v4 ------------------------------------------------------------------------------------------
CALENDAR_BACKEND = os.getenv("CALENDAR_BACKEND", "auto").strip().lower()      # auto | local
CLIPBOARD_HISTORY = _bool("CLIPBOARD_HISTORY", True)                           # kept in memory only, never saved
BROWSER_HEADLESS = _bool("BROWSER_HEADLESS", False)
EVENT_ALERT_MIN = _int("EVENT_ALERT_MIN", 10)                                  # popup this long before an event, 0 = off

DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
DISCORD_CHANNEL_ID = os.getenv("DISCORD_CHANNEL_ID", "").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
VIRUSTOTAL_KEY = os.getenv("VIRUSTOTAL_KEY", "").strip()

# --- v7 ------------------------------------------------------------------------------------------
BUDDY = _bool("BUDDY", True)                                                   # the little Nasko on your desktop
BUDDY_SIZE = os.getenv("BUDDY_SIZE", "medium").strip().lower()                 # small | medium | large
PRESENCE = _bool("PRESENCE", True)                                             # daily greeting and break reminders
BREAK_AFTER_MIN = _int("BREAK_AFTER_MIN", 120)                                 # suggest a break after this long, 0 = off
FOLLOW_UPS = _bool("FOLLOW_UPS", True)                                         # notice "I'll do X later" and ask about it

# --- v8 ------------------------------------------------------------------------------------------
WATCH_EVERY_SEC = max(1, _int("WATCH_EVERY_SEC", 3))                           # live screen watching: seconds between pictures
WATCH_CHECK_SEC = max(20, _int("WATCH_CHECK_SEC", 45))                         # how often he looks for problems by himself
WATCH_ALWAYS = _bool("WATCH_ALWAYS", True)                                      # start watching together with Nasko
WATCH_LOOKS_PER_DAY = _int("WATCH_LOOKS_PER_DAY", 100)                         # looks at the window in front while he sleeps
WATCH_LOOK_EVERY_SEC = max(60, _int("WATCH_LOOK_EVERY_SEC", 180))
WATCH_ALWAYS_EVERY_SEC = max(3, _int("WATCH_ALWAYS_EVERY_SEC", 12))           # always on: a picture this often, plus one whenever the user starts to speak
LIVE_MEMORY = max(32_000, _int("LIVE_MEMORY", 64_000))                         # tokens he keeps in mind during a conversation
OBS_PASSWORD = os.getenv("OBS_PASSWORD", "").strip()
OBS_PORT = _int("OBS_PORT", 4455)
TWITCH_CHANNEL = os.getenv("TWITCH_CHANNEL", "").strip().lower().lstrip("#")
EMBED_MODEL = os.getenv("EMBED_MODEL", "gemini-embedding-2").strip()           # finding files by meaning

# --- v12 -----------------------------------------------------------------------------------------
SAFETY_BACKUP = _bool("SAFETY_BACKUP", True)                                   # daily copies of Desktop and Documents, with older versions
BACKUP_GB = max(1, _int("BACKUP_GB", 5))                                       # the most it may use
COACH_EVERY_SEC = max(5, _int("COACH_EVERY_SEC", 12))                          # coaching in a game: how often he looks

# --- v13 -----------------------------------------------------------------------------------------
PLAY_THINK_SEC = max(8, _int("PLAY_THINK_SEC", 20))                            # while he plays: how often the best model rethinks the plan
MC_MEMORY_MB = max(700, _int("MC_MEMORY_MB", 1200))                            # memory for the private Minecraft world
LIGHT_MODE = _bool("LIGHT_MODE", True)                                         # makes himself small while a game is in front
CHECK_WORK = _bool("CHECK_WORK", True)                                         # looks after a job whether it really worked
WEEKLY_TEST = _bool("WEEKLY_TEST", True)                                       # tries all his tools once a week while nobody is there
TRANSLATE_KEY = os.getenv("TRANSLATE_KEY", "ctrl+alt+t").replace(" ", "").strip().lower()       # the text on screen in the user's language
SCREEN_LANGUAGE = os.getenv("SCREEN_LANGUAGE", "Bulgarian").strip()
