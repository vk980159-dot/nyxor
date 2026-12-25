"""
Loads API keys from nyxor_config.json (project root) into environment variables.
Keys already set in the environment win, so $env: in PowerShell still works.
"""

import json
import os
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parent.parent / "nyxor_config.json"
KEYS = [
    "GEMINI_API_KEY",
    "YOUTUBE_API_KEY",
    "GNEWS_API_KEY",
    "ADZUNA_APP_ID",
    "ADZUNA_APP_KEY",
    "NYXOR_AI_MODEL",
]


def load() -> None:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return
    for key in KEYS:
        value = data.get(key)
        if value and not os.getenv(key):
            os.environ[key] = str(value)


load()