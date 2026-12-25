"""
One-time setup: saves your API keys in nyxor_config.json so you never type them again.
Run once from the project folder:  python setup_keys.py
"""

import getpass
import json
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parent / "nyxor_config.json"
KEYS = ["GEMINI_API_KEY", "YOUTUBE_API_KEY", "GNEWS_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"]


def main() -> None:
    data = {}
    if CONFIG_FILE.exists():
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))

    print("Har key paste karo aur Enter dabao. Khali chhodne par purani value rahegi.")
    print("Input chhupa rahega, isliye kuch dikhega nahi.\n")
    for key in KEYS:
        state = "set" if data.get(key) else "not set"
        value = getpass.getpass(f"{key} ({state}): ").strip()
        if value:
            data[key] = value

    model = input("Gemini model (Enter dabao default ke liye): ").strip()
    data["NYXOR_AI_MODEL"] = model or data.get("NYXOR_AI_MODEL") or "gemini-flash-latest"

    CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"\nSaved: {CONFIG_FILE}")
    print("Ye file private rakho. Ise kisi ko share mat karna.")


if __name__ == "__main__":
    main()