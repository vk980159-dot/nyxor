"""
Server-side speech-to-text for uploaded audio. Backends, in priority order:
  1. OpenAI Whisper API     (when OPENAI_API_KEY is set)
  2. Local openai-whisper   (when the `whisper` package is installed)
If neither is available, SpeechUnavailableError is raised.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import tempfile
import threading
from typing import Any

log = logging.getLogger("nyxor.speech")


class SpeechUnavailableError(RuntimeError):
    """Raised when no speech-to-text backend can process audio."""


_local_model: Any = None
_model_lock = threading.Lock()


def transcribe(audio_bytes: bytes, filename: str = "recording.webm", mimetype: str = "audio/webm") -> str:
    if os.getenv("OPENAI_API_KEY"):
        return _transcribe_openai(audio_bytes, filename, mimetype)
    if importlib.util.find_spec("whisper") is not None:
        return _transcribe_local(audio_bytes, filename)
    raise SpeechUnavailableError(
        "Server-side transcription isn't configured, so audio can't be processed here. "
        "Please type your command or use a browser with built-in speech recognition."
    )


def _transcribe_openai(audio_bytes: bytes, filename: str, mimetype: str) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise SpeechUnavailableError("The 'openai' package is not installed on the server.") from exc

    client = OpenAI()  # reads OPENAI_API_KEY from the environment
    model = os.getenv("NYXOR_OPENAI_STT_MODEL", "whisper-1")
    result = client.audio.transcriptions.create(
        model=model,
        file=(filename, audio_bytes, mimetype),
    )
    return (result.text or "").strip()


def _transcribe_local(audio_bytes: bytes, filename: str) -> str:
    import whisper  # imported lazily: heavy dependency

    global _local_model
    with _model_lock:
        if _local_model is None:
            model_name = os.getenv("NYXOR_WHISPER_MODEL", "base")
            log.info("Loading local Whisper model '%s'", model_name)
            _local_model = whisper.load_model(model_name)

    suffix = os.path.splitext(filename)[1] or ".webm"
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(audio_bytes)

        language = os.getenv("NYXOR_STT_LANGUAGE", "en") or None
        with _model_lock:  # Whisper models are not safe for concurrent inference
            result = _local_model.transcribe(path, language=language, fp16=False)
        return (result.get("text") or "").strip()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass