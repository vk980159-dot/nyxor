"""Settings stored on this PC in data/settings.json. Only known keys with valid values are saved."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"

DEFAULTS = {
    "theme": "dark",
    "accent": "cyan",
    "bg": "grid",
    "name": "Vivek",
    "voice": True,
}

CHOICES = {
    "theme": {"dark", "light"},
    "accent": {"cyan", "violet", "green", "orange"},
    "bg": {"grid", "aurora", "plain"},
}

_lock = threading.Lock()


def load() -> dict:
    with _lock:
        try:
            stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
    result = dict(DEFAULTS)
    if isinstance(stored, dict):
        result.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return result


def save(updates: dict) -> dict:
    current = load()
    for key, value in updates.items():
        if key not in DEFAULTS:
            continue
        if key in CHOICES:
            if value not in CHOICES[key]:
                continue
        elif key == "name":
            value = str(value).strip()[:30] or DEFAULTS["name"]
        elif key == "voice":
            value = bool(value)
        current[key] = value

    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    return current