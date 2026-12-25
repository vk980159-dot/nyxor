"""
NYXOR extra tools. Every public function returns a dict:
    {"ok": bool, "response": str, optional "url", optional "label"}

API keys are read from environment variables only, never written in code:
    GNEWS_API_KEY, ADZUNA_APP_ID, ADZUNA_APP_KEY, YOUTUBE_API_KEY
PC actions (volume, screenshot) only run when NYXOR_ALLOW_SYSTEM_ACTIONS=1.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests

log = logging.getLogger("nyxor.tools")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "notes.json"
SHOT_DIR = DATA_DIR / "screenshots"

HEADERS = {"User-Agent": "NYXOR/1.0 (personal voice assistant)"}
TIMEOUT = 8
_lock = threading.Lock()


def _ok(text: str, **extra) -> dict:
    return {"ok": True, "response": text, **extra}


def _fail(text: str) -> dict:
    return {"ok": False, "response": text}


def _get_json(url: str, params: dict | None = None) -> dict:
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def _short(text: str, sentences: int = 2, limit: int = 600) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:sentences])[:limit]


# ---------- Phase 1: no key needed ----------

def wikipedia_summary(topic: str) -> dict:
    topic = topic.strip()[:120]
    if not topic:
        return _fail("Kis topic ke bare mein batau?")
    try:
        data = _get_json(
            "https://en.wikipedia.org/api/rest_v1/page/summary/"
            + quote(topic.replace(" ", "_"))
        )
        extract = data.get("extract") or ""
        if not extract:
            return _fail(f"{topic} ke bare mein kuch nahi mila.")
        return _ok(_short(extract))
    except Exception:
        log.exception("Wikipedia lookup failed")
        return _fail("Wikipedia abhi reach nahi ho raha.")


def convert_currency(amount: str, base: str, target: str) -> dict:
    base = str(base).strip().upper()
    target = str(target).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", base) or not re.fullmatch(r"[A-Z]{3}", target):
        return _fail("Currency code 3 letters ka hona chahiye, jaise USD, INR, EUR.")
    try:
        value = float(amount)
        data = _get_json(f"https://open.er-api.com/v6/latest/{base}")
        rate = (data.get("rates") or {}).get(target)
        if rate is None:
            return _fail(f"{target} ka rate nahi mila.")
        return _ok(f"{value:g} {base} = {value * rate:,.2f} {target}")
    except Exception:
        log.exception("Currency conversion failed")
        return _fail("Currency rate abhi nahi mil raha.")


# ---------- Phase 2: free key needed ----------

def youtube_autoplay_url(query: str) -> str | None:
    """Return a watch URL with autoplay for the top result, or None if unavailable."""
    key = os.getenv("YOUTUBE_API_KEY")
    if not key or not query.strip():
        return None
    try:
        data = _get_json(
            "https://www.googleapis.com/youtube/v3/search",
            {"part": "snippet", "type": "video", "maxResults": 1,
             "q": query[:150], "key": key},
        )
        items = data.get("items") or []
        if not items:
            return None
        video_id = items[0]["id"]["videoId"]
        return f"https://www.youtube.com/watch?v={video_id}&autoplay=1"
    except Exception:
        log.exception("YouTube API lookup failed")
        return None


def top_news(count: int = 3) -> dict:
    key = os.getenv("GNEWS_API_KEY")
    if not key:
        return _fail("News ke liye GNEWS_API_KEY set karni hogi.")
    try:
        count = max(1, min(5, int(count)))
        data = _get_json(
            "https://gnews.io/api/v4/top-headlines",
            {"category": "general", "lang": "en", "country": "in",
             "max": count, "apikey": key},
        )
        titles = [a.get("title", "") for a in data.get("articles", [])[:count]]
        titles = [t for t in titles if t]
        if not titles:
            return _fail("Abhi koi headline nahi mili.")
        return _ok("Aaj ki headlines: " + " | ".join(titles))
    except Exception:
        log.exception("News lookup failed")
        return _fail("News abhi nahi mil rahi.")


def job_search(role: str, location: str = "") -> dict:
    app_id = os.getenv("ADZUNA_APP_ID")
    app_key = os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        return _fail("Job search ke liye ADZUNA_APP_ID aur ADZUNA_APP_KEY set karni hongi.")
    role = role.strip()[:100]
    if not role:
        return _fail("Kis role ki job dhoondhu?")
    params = {"app_id": app_id, "app_key": app_key, "what": role,
              "results_per_page": 3, "content-type": "application/json"}
    if location.strip():
        params["where"] = location.strip()[:100]
    try:
        data = _get_json("https://api.adzuna.com/v1/api/jobs/in/search/1", params)
        results = data.get("results") or []
        if not results:
            return _fail(f"{role} ke liye jobs nahi mili.")
        lines = []
        for j in results:
            company = (j.get("company") or {}).get("display_name", "Company")
            place = (j.get("location") or {}).get("display_name", "")
            lines.append(f"{j.get('title', 'Job')} at {company} ({place})")
        return _ok("Top jobs: " + " | ".join(lines))
    except Exception:
        log.exception("Job search failed")
        return _fail("Job search abhi nahi ho raha.")


# ---------- Notes, to-do and reminders (saved in data/notes.json) ----------

def _now() -> str:
    return datetime.now().strftime("%d %b %H:%M")


def _load() -> dict:
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("notes", [])
    data.setdefault("todos", [])
    data.setdefault("reminders", [])
    return data


def _save(data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, DATA_FILE)


def add_note(text: str) -> dict:
    text = text.strip()[:500]
    if not text:
        return _fail("Note mein kya likhu?")
    with _lock:
        data = _load()
        data["notes"].append({"text": text, "at": _now()})
        _save(data)
    return _ok("Note save ho gaya.")


def list_notes() -> dict:
    with _lock:
        notes = _load()["notes"][-5:]
    if not notes:
        return _fail("Abhi koi note nahi hai.")
    return _ok("Aapke notes: " + " | ".join(n["text"] for n in notes))


def add_todo(text: str) -> dict:
    text = text.strip()[:200]
    if not text:
        return _fail("To-do mein kya add karu?")
    with _lock:
        data = _load()
        data["todos"].append({"text": text, "done": False, "at": _now()})
        _save(data)
    return _ok(f"To-do add ho gaya: {text}")


def list_todos() -> dict:
    with _lock:
        open_items = [t["text"] for t in _load()["todos"] if not t.get("done")]
    if not open_items:
        return _fail("Aapka koi to-do pending nahi hai.")
    numbered = [f"{i}. {t}" for i, t in enumerate(open_items[:10], 1)]
    return _ok("Pending to-do: " + " | ".join(numbered))


def add_reminder(text: str, minutes: int) -> dict:
    text = text.strip()[:200]
    if not text:
        return _fail("Kis cheez ka reminder lagau?")
    try:
        minutes = max(1, min(10080, int(minutes)))
    except (TypeError, ValueError):
        return _fail("Kitne minute baad yaad dilaun?")
    due = time.time() + minutes * 60
    with _lock:
        data = _load()
        data["reminders"].append({"text": text, "due": due, "reported": False})
        _save(data)
    return _ok(f"Theek hai, {minutes} minute baad yaad dilaunga: {text}. Puchoge to bata dunga.")


def list_reminders() -> dict:
    now = time.time()
    with _lock:
        data = _load()
        due_now = [r for r in data["reminders"] if r["due"] <= now and not r.get("reported")]
        for r in due_now:
            r["reported"] = True
        _save(data)
    if due_now:
        return _ok("Reminder: " + " | ".join(r["text"] for r in due_now))
    upcoming = [r for r in data["reminders"] if r["due"] > now and not r.get("reported")]
    if not upcoming:
        return _fail("Abhi koi reminder set nahi hai.")
    parts = [f"{r['text']} ({int((r['due'] - now) // 60) + 1} min mein)" for r in upcoming[:5]]
    return _ok("Aage ke reminders: " + " | ".join(parts))


# ---------- PC actions (only with NYXOR_ALLOW_SYSTEM_ACTIONS=1) ----------

def _system_allowed() -> bool:
    return os.getenv("NYXOR_ALLOW_SYSTEM_ACTIONS", "0") == "1"


def volume_control(action: str, amount: int = 10) -> dict:
    if not _system_allowed():
        return _fail("Volume control band hai. NYXOR_ALLOW_SYSTEM_ACTIONS=1 set karo.")
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except ImportError:
        return _fail("Volume ke liye pycaw aur comtypes install karo.")
    try:
        step = max(1, min(100, int(amount))) / 100
    except (TypeError, ValueError):
        step = 0.1
    try:
        speakers = AudioUtilities.GetSpeakers()
        iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(iface, POINTER(IAudioEndpointVolume))
        current = vol.GetMasterVolumeLevelScalar()
        if action == "up":
            new = min(1.0, current + step)
            vol.SetMasterVolumeLevelScalar(new, None)
            return _ok(f"Volume {round(new * 100)} kar diya.")
        if action == "down":
            new = max(0.0, current - step)
            vol.SetMasterVolumeLevelScalar(new, None)
            return _ok(f"Volume {round(new * 100)} kar diya.")
        if action == "mute":
            vol.SetMute(1, None)
            return _ok("Mute kar diya.")
        if action == "unmute":
            vol.SetMute(0, None)
            return _ok("Unmute kar diya.")
        return _fail("Volume ke liye up, down, mute ya unmute bolo.")
    except Exception:
        log.exception("Volume control failed")
        return _fail("Volume badalne mein error aaya.")


def take_screenshot() -> dict:
    if not _system_allowed():
        return _fail("Screenshot band hai. NYXOR_ALLOW_SYSTEM_ACTIONS=1 set karo.")
    try:
        import pyautogui
    except ImportError:
        return _fail("Screenshot ke liye pyautogui install karo.")
    try:
        SHOT_DIR.mkdir(parents=True, exist_ok=True)
        path = SHOT_DIR / f"shot_{datetime.now():%Y%m%d_%H%M%S}.png"
        pyautogui.screenshot().save(path)
        return _ok(f"Screenshot save ho gaya: data/screenshots/{path.name}")
    except Exception:
        log.exception("Screenshot failed")
        return _fail("Screenshot lene mein error aaya.")