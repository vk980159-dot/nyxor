"""NYXOR dashboard API: live PC stats, weather, and guarded system actions."""

from __future__ import annotations

import logging
import os
import platform
import subprocess
import time
from urllib.parse import urlparse

import psutil
import requests
from flask import Blueprint, jsonify, request

log = logging.getLogger("nyxor.dashboard")
bp = Blueprint("dashboard", __name__)

# Shutdown is OFF unless you explicitly enable it.
ALLOW_SHUTDOWN = os.getenv("NYXOR_ALLOW_SHUTDOWN", "0") == "1"
LAT = float(os.getenv("NYXOR_LAT", "31.33"))   # default: Jalandhar
LON = float(os.getenv("NYXOR_LON", "75.58"))
WEATHER_TTL_S = 600
GB = 1024 ** 3

WEATHER_CODES = {
    0: "Clear Skies", 1: "Mostly Clear", 2: "Partly Cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Light Drizzle", 53: "Drizzle", 55: "Heavy Drizzle",
    61: "Light Rain", 63: "Rain", 65: "Heavy Rain", 71: "Light Snow", 73: "Snow",
    75: "Heavy Snow", 80: "Rain Showers", 81: "Rain Showers", 82: "Heavy Showers",
    95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm",
}

_weather_cache: dict = {"at": 0.0, "data": None}


def _gpu_percent() -> float | None:
    """GPU load via nvidia-smi (NVIDIA only). Returns None if unavailable."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2, check=True,
        ).stdout.strip().splitlines()
        return float(out[0]) if out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _same_origin() -> bool:
    """Blocks cross-site pages from triggering POST actions on this server."""
    origin = request.headers.get("Origin")
    return origin is None or urlparse(origin).netloc == request.host


def _shutdown_command() -> list[str] | None:
    system = platform.system()
    if system == "Windows":
        return ["shutdown", "/s", "/t", "30"]
    if system == "Linux":
        return ["shutdown", "-h", "+1"]
    return None


def _cancel_command() -> list[str] | None:
    system = platform.system()
    if system == "Windows":
        return ["shutdown", "/a"]
    if system == "Linux":
        return ["shutdown", "-c"]
    return None


def _run(cmd: list[str]) -> bool:
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=10, check=False)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        log.exception("Command failed: %s", cmd)
        return False


@bp.get("/api/system/stats")
def system_stats():
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    return jsonify(
        cpu=psutil.cpu_percent(interval=None),
        ram=mem.percent,
        ram_used_gb=round(mem.used / GB, 1),
        ram_total_gb=round(mem.total / GB, 1),
        gpu=_gpu_percent(),
        disk=disk.percent,
        disk_free_gb=round(disk.free / GB, 1),
        os=f"{platform.system()} {platform.release()}",
        host=platform.node(),
    )


@bp.get("/api/system/info")
def system_info():
    return jsonify(
        shutdown_enabled=ALLOW_SHUTDOWN,
        platform=platform.system(),
        system_actions=os.getenv("NYXOR_ALLOW_SYSTEM_ACTIONS", "1") == "1",
    )


@bp.post("/api/system/shutdown")
def shutdown():
    if not _same_origin():
        return jsonify(ok=False, response="Request blocked."), 403
    if not ALLOW_SHUTDOWN:
        return jsonify(
            ok=False,
            response="Shutdown is disabled. Set NYXOR_ALLOW_SHUTDOWN=1 on the server to enable it.",
        ), 403

    body = request.get_json(silent=True) or {}
    if body.get("confirm") != "SHUTDOWN":
        return jsonify(ok=False, response="Confirmation required."), 400

    cmd = _shutdown_command()
    if cmd is None:
        return jsonify(ok=False, response="Shutdown isn't supported on this OS."), 501
    if not _run(cmd):
        return jsonify(
            ok=False,
            response="Couldn't schedule the shutdown. On Linux it may need admin rights.",
        ), 500
    log.warning("Shutdown scheduled from dashboard")
    return jsonify(ok=True, response="Shutdown scheduled. Press Cancel to stop it.")


@bp.post("/api/system/cancel-shutdown")
def cancel_shutdown():
    if not _same_origin():
        return jsonify(ok=False, response="Request blocked."), 403
    cmd = _cancel_command()
    if cmd is None:
        return jsonify(ok=False, response="Cancel isn't supported on this OS."), 501
    if not _run(cmd):
        return jsonify(ok=False, response="No scheduled shutdown to cancel."), 500
    return jsonify(ok=True, response="Shutdown cancelled.")


@bp.get("/api/weather")
def weather():
    now = time.time()
    if _weather_cache["data"] and now - _weather_cache["at"] < WEATHER_TTL_S:
        return jsonify(_weather_cache["data"])
    try:
        resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": LAT,
                "longitude": LON,
                "current": "temperature_2m,weather_code,is_day",
                "timezone": "auto",
            },
            timeout=5,
        )
        resp.raise_for_status()
        current = resp.json()["current"]
        data = {
            "temp_c": round(current["temperature_2m"]),
            "condition": WEATHER_CODES.get(current["weather_code"], "Unknown"),
            "is_day": bool(current["is_day"]),
        }
    except (requests.RequestException, KeyError, ValueError):
        log.warning("Weather fetch failed", exc_info=True)
        if _weather_cache["data"]:
            return jsonify(_weather_cache["data"])
        return jsonify(error="Weather unavailable"), 503

    _weather_cache.update(at=now, data=data)
    return jsonify(data)