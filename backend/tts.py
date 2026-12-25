"""
Optional server-side text-to-speech via pyttsx3 (desktop installs only).
Enabled with NYXOR_SERVER_TTS=1 and only used when a client requests tts="server".
The default voice path is the browser's Speech Synthesis API.
"""

from __future__ import annotations

import logging
import os
import threading

log = logging.getLogger("nyxor.tts")

_ENABLED = os.getenv("NYXOR_SERVER_TTS", "0") == "1"
_speak_lock = threading.Lock()
_current_engine = None  # the pyttsx3 engine that is speaking right now, if any


def speak_async(text: str) -> bool:
    if not _ENABLED or not text:
        return False
    threading.Thread(target=_speak, args=(text,), daemon=True).start()
    return True


def stop_speaking() -> bool:
    """Stop the current server-side speech. Returns True if something was stopped."""
    engine = _current_engine
    if engine is None:
        return False
    try:
        engine.stop()
    except Exception:
        log.exception("Stopping server-side TTS failed")
    return True


def _speak(text: str) -> None:
    global _current_engine
    try:
        import pyttsx3
    except ImportError:
        log.warning("pyttsx3 is not installed; server-side speech is unavailable")
        return

    with _speak_lock:
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            _current_engine = engine
            engine.say(text)
            engine.runAndWait()
        except Exception:
            log.exception("Server-side TTS failed")
        finally:
            _current_engine = None
            try:
                engine.stop()
            except Exception:
                pass