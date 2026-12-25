"""
Whitelisted PC actions NYXOR can run. Nothing here accepts free-form input:
an app name must be a key in APPS, and lock uses a fixed command per OS.
"""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess

log = logging.getLogger("nyxor.pc")
ENABLED = os.getenv("NYXOR_ALLOW_SYSTEM_ACTIONS", "1") == "1"
HOME = os.path.expanduser("~")

APPS: dict[str, dict[str, list[str]]] = {
    "notepad": {
        "Windows": ["notepad.exe"],
        "Darwin": ["open", "-a", "TextEdit"],
        "Linux": ["gedit"],
    },
    "calculator": {
        "Windows": ["calc.exe"],
        "Darwin": ["open", "-a", "Calculator"],
        "Linux": ["gnome-calculator"],
    },
    "explorer": {
        "Windows": ["explorer.exe"],
        "Darwin": ["open", HOME],
        "Linux": ["xdg-open", HOME],
    },
    "vscode": {
        "Windows": ["cmd", "/c", "code"],
        "Darwin": ["open", "-a", "Visual Studio Code"],
        "Linux": ["code"],
    },
}

LOCK_COMMANDS: dict[str, list[str]] = {
    "Windows": ["rundll32.exe", "user32.dll,LockWorkStation"],
    "Darwin": ["pmset", "displaysleepnow"],
    "Linux": ["loginctl", "lock-session"],
}


def open_app(name: str) -> tuple[bool, str]:
    key = (name or "").strip().lower()
    if not ENABLED:
        return False, "Desktop actions are turned off on this PC."
    if key not in APPS:
        return False, f"I can't open {name}. Allowed apps are: {', '.join(APPS)}."

    system = platform.system()
    argv = APPS[key].get(system)
    if not argv:
        return False, f"{key} isn't supported on {system}."
    if shutil.which(argv[0]) is None:
        return False, f"I couldn't find {key} on this PC."

    try:
        subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=(system != "Windows"),
        )
    except OSError:
        log.exception("Failed to start %s", key)
        return False, f"Couldn't start {key}."
    log.info("Opened app: %s", key)
    return True, f"Opening {key}."


def lock_screen() -> tuple[bool, str]:
    if not ENABLED:
        return False, "Desktop actions are turned off on this PC."
    argv = LOCK_COMMANDS.get(platform.system())
    if not argv:
        return False, "Locking isn't supported on this OS."
    try:
        result = subprocess.run(argv, capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        log.exception("Lock failed")
        return False, "Couldn't lock the screen."
    if result.returncode != 0:
        return False, "Couldn't lock the screen."
    log.info("Screen locked")
    return True, "Screen locked."