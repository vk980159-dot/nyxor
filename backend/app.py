"""NYXOR Flask server: upgraded with Vision, Interruptible TTS, and System Monitoring."""
from __future__ import annotations

import config  # noqa: F401
import hmac
import logging
import os
from dataclasses import asdict

import psutil
from flask import Flask, jsonify, render_template, request, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from commands import COMMAND_CATALOG, process_command
from dashboard_api import bp as dashboard_bp
from settings_store import load as load_settings, save as save_settings
from speech import SpeechUnavailableError, transcribe
from tts import speak_async, stop_speaking
from vision import analyze_screen

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
STATIC_DIR = os.path.join(ROOT_DIR, "static")
TEMPLATE_DIR = os.path.join(ROOT_DIR, "templates")

MAX_AUDIO_BYTES = int(os.getenv("NYXOR_MAX_AUDIO_MB", "10")) * 1024 * 1024
CORS_ORIGINS = [o.strip() for o in os.getenv("NYXOR_CORS_ORIGINS", "*").split(",") if o.strip()]

API_TOKEN = os.getenv("NYXOR_API_TOKEN", "").strip()
OPEN_API_PATHS = {"/api/health"}

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("nyxor.app")

app = Flask(
    __name__,
    static_folder=STATIC_DIR,
    static_url_path="/static",
    template_folder=TEMPLATE_DIR,
)
app.config["MAX_CONTENT_LENGTH"] = MAX_AUDIO_BYTES + 512 * 1024
CORS(app, resources={r"/api/*": {"origins": CORS_ORIGINS}})
app.register_blueprint(dashboard_bp)


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------

@app.before_request
def require_api_token():
    if not API_TOKEN:
        return None
    if not request.path.startswith("/api/") or request.path in OPEN_API_PATHS:
        return None
    if request.method == "OPTIONS":
        return None
    given = request.headers.get("X-NYXOR-Token", "")
    if hmac.compare_digest(given, API_TOKEN):
        return None
    return (
        jsonify(
            ok=False,
            intent="error",
            error="unauthorized",
            response="Unauthorized. Enter your NYXOR access token.",
            transcript="",
            data={},
        ),
        401,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _error(code: str, message: str, status: int):
    return (
        jsonify(
            ok=False,
            intent="error",
            error=code,
            response=message,
            transcript="",
            data={},
        ),
        status,
    )


def _truthy(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _str_option(source, key: str) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    return str(value).strip()[:64] or None


def _transcribe_upload(audio):
    """Returns (transcript, error_response). Exactly one is None."""
    data = audio.read()
    if not data:
        return None, _error("empty_audio", "I didn't receive any audio. Please try again.", 400)
    if len(data) > MAX_AUDIO_BYTES:
        return None, _error("audio_too_large", "That recording is too long. Try a shorter command.", 413)

    try:
        transcript = transcribe(data, audio.filename or "recording.webm", audio.mimetype or "audio/webm")
    except SpeechUnavailableError as exc:
        log.warning("STT unavailable: %s", exc)
        return None, _error("stt_unavailable", str(exc), 503)
    except Exception:
        log.exception("Transcription failed")
        return None, _error("stt_failed", "I couldn't process that audio. Please try again.", 502)
    return transcript, None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return render_template("index.html")


@app.get("/service-worker.js")
def service_worker():
    response = send_from_directory(STATIC_DIR, "service-worker.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/settings")
def get_settings():
    return jsonify(load_settings())


@app.post("/api/settings")
def post_settings():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("bad_request", "Send a JSON object with the settings to change.", 400)
    return jsonify(save_settings(body))


@app.get("/api/health")
def health():
    return jsonify(status="ok", assistant="NYXOR", mode="jarvis")


@app.get("/api/system")
def system_stats():
    """Live system metrics for HUD / proactive alerts."""
    battery = psutil.sensors_battery()
    return jsonify(
        ok=True,
        cpu_percent=psutil.cpu_percent(interval=0.1),
        ram_percent=psutil.virtual_memory().percent,
        battery_percent=battery.percent if battery else None,
        power_plugged=battery.power_plugged if battery else True,
    )


@app.post("/api/stop")
def stop_audio():
    """Interrupts NYXOR while speaking (barge-in)."""
    stop_speaking()
    return jsonify(ok=True, status="stopped")


@app.post("/api/vision")
def screen_vision():
    """Captures the current screen and asks Gemini 2.5 Flash about it."""
    body = request.get_json(silent=True) or {}
    question = str(body.get("question", "What is on my screen? Give a concise answer.")).strip()
    tts_mode = _str_option(body, "tts") or "server"

    try:
        answer = analyze_screen(question)
    except RuntimeError as exc:
        return _error("vision_unavailable", str(exc), 503)
    except Exception:
        log.exception("Screen vision failed")
        return _error("vision_failed", "I couldn't analyze the screen right now.", 502)

    if tts_mode == "server":
        speak_async(answer)

    return jsonify(ok=True, intent="vision", response=answer, transcript=question, data={})


@app.get("/api/commands")
def list_commands():
    return jsonify(commands=[asdict(spec) for spec in COMMAND_CATALOG])


@app.post("/api/command")
def handle_command():
    """
    Accepts either:
      - JSON:      {"text": "...", "timezone": "...", "prefer_client_browser": bool, "tts": "browser"|"server"|"none"}
      - Multipart: audio=<blob>, plus the same optional fields as form values
    """
    audio = request.files.get("audio")
    if audio is not None:
        source = request.form
    else:
        body = request.get_json(silent=True)
        source = body if isinstance(body, dict) else {}

    timezone = _str_option(source, "timezone")
    prefer_client = _truthy(source.get("prefer_client_browser"))
    tts_mode = _str_option(source, "tts") or "browser"

    if audio is not None:
        transcript, error = _transcribe_upload(audio)
        if error is not None:
            return error
        transcript = transcript or ""
    else:
        transcript = str(source.get("text", "")).strip()
        if not transcript:
            return _error("missing_input", "Send either a 'text' field or an 'audio' file.", 400)

    # New voice command automatically stops previous speech
    stop_speaking()

    result = process_command(
        transcript,
        timezone=timezone,
        prefer_client_browser=prefer_client,
    )

    if tts_mode == "server":
        speak_async(result.response)

    payload = result.to_dict()
    payload["transcript"] = transcript
    return jsonify(payload)


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

@app.errorhandler(HTTPException)
def handle_http_error(exc: HTTPException):
    if request.path.startswith("/api/"):
        code = (exc.name or "error").lower().replace(" ", "_")
        return _error(code, exc.description or exc.name, exc.code or 500)
    return exc


@app.errorhandler(Exception)
def handle_unexpected(exc: Exception):
    if isinstance(exc, HTTPException):
        return handle_http_error(exc)
    log.exception("Unhandled server error")
    if request.path.startswith("/api/"):
        return _error("internal_error", "Something went wrong on my side. Please try again.", 500)
    return "Internal Server Error", 500


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    app.run(host=host, port=port, debug=debug)
