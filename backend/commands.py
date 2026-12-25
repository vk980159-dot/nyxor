"""
NYXOR command engine.

Every action is a hard-coded handler selected from a fixed intent table.
Free-form input is never passed to a shell: it is normalized, matched against
known patterns, and anything unmatched is routed to the AI agent, which can
only trigger whitelisted actions.
"""

from __future__ import annotations

import difflib
import logging
import os
import platform
import re
import shutil
import subprocess
import webbrowser
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ai_agent import handle_free_text

log = logging.getLogger("nyxor.commands")

ASSISTANT_NAME = "NYXOR"
MAX_INPUT_CHARS = 300
SYSTEM_ACTIONS_ENABLED = os.getenv("NYXOR_ALLOW_SYSTEM_ACTIONS", "1") == "1"

YOUTUBE_URL = "https://www.youtube.com"
GITHUB_URL = "https://github.com"
GOOGLE_SEARCH_URL = "https://www.google.com/search?q={query}"

# Per-OS launch candidates (argv lists). The first whose executable exists is used.
APP_LAUNCHERS: dict[str, dict[str, list[list[str]]]] = {
    "notepad": {
        "Windows": [["notepad.exe"]],
        "Darwin": [["open", "-a", "TextEdit"]],
        "Linux": [["gedit"], ["mousepad"], ["xed"], ["pluma"], ["kate"]],
    },
    "calculator": {
        "Windows": [["calc.exe"]],
        "Darwin": [["open", "-a", "Calculator"]],
        "Linux": [["gnome-calculator"], ["kcalc"], ["galculator"], ["mate-calc"]],
    },
}


@dataclass(frozen=True)
class CommandSpec:
    id: str
    example: str
    description: str


COMMAND_CATALOG: list[CommandSpec] = [
    CommandSpec("open_youtube", "Open YouTube", "Launches YouTube in your browser."),
    CommandSpec("search_google", "Search <query> on Google", "Opens Google results for the query."),
    CommandSpec("open_github", "Open GitHub", "Opens github.com."),
    CommandSpec("open_notepad", "Open Notepad", "Launches the system text editor."),
    CommandSpec("open_calculator", "Open Calculator", "Launches the system calculator."),
    CommandSpec("time", "What time is it?", "Tells the current local time."),
    CommandSpec("date", "What is today's date?", "Tells today's date."),
    CommandSpec("identity", "Who are you?", "Introduces NYXOR."),
    CommandSpec("help", "Help", "Lists every command NYXOR understands."),
    CommandSpec("ai", "Anything else, e.g. “Open YouTube and play Shape of You”", "Understood by the AI agent when set up."),
]


@dataclass
class Context:
    timezone: Optional[str] = None
    prefer_client_browser: bool = False


@dataclass
class CommandResult:
    ok: bool
    intent: str
    response: str
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Normalization & intent matching
# ---------------------------------------------------------------------------

_LEADING_FILLER = re.compile(
    r"^(?:(?:hey|hi|hello|ok|okay|nyxor|please|can you|could you|would you|will you)\s+)+"
)
_TRAILING_FILLER = re.compile(r"\s+(?:please|nyxor|thanks|thank you)$")


def normalize(text: str) -> str:
    """Lowercase, drop apostrophes and punctuation (Unicode-safe), strip filler words."""
    text = text.lower().replace("\u2019", "'").replace("'", "")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    previous = None
    while text != previous:
        previous = text
        text = _LEADING_FILLER.sub("", text)
        text = _TRAILING_FILLER.sub("", text)
    return text


_INTENT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("open_youtube", re.compile(r"(?:open|launch|start|go to|take me to) (?:the )?youtube")),
    ("open_github", re.compile(r"(?:open|launch|start|go to|take me to) (?:the )?github")),
    ("open_notepad", re.compile(r"(?:open|launch|start) (?:the )?notepad")),
    ("open_calculator", re.compile(r"(?:open|launch|start) (?:the )?calculator")),
    (
        "time",
        re.compile(
            r"what time(?: is it)?|what is the time|whats the time|tell me the time"
            r"|say the time|current time|time now"
        ),
    ),
    (
        "date",
        re.compile(
            r"(?:what is|whats|tell me|say) (?:the |todays |today s )?(?:date|day)(?: today)?"
            r"|what (?:date|day) is (?:it|today)|todays date|current date|what is today|date today"
        ),
    ),
    (
        "identity",
        re.compile(r"who are you|what is your name|whats your name|what are you called|who am i talking to"),
    ),
    (
        "help",
        re.compile(r"help|what can you do|what can i say|(?:list|show)(?: me)?(?: the)? commands|commands"),
    ),
]

_SEARCH_PATTERNS = [
    re.compile(r"(?:search|google|look up)(?: for)? (.+?) on google"),
    re.compile(r"(?:search|google|look up)(?: google)?(?: for)? (.+)"),
]


def _match_search(normalized: str) -> Optional[str]:
    for pattern in _SEARCH_PATTERNS:
        match = pattern.fullmatch(normalized)
        if match:
            query = match.group(1).strip()
            if query and query not in {"for", "google"}:
                return query
    return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now(tz_name: Optional[str]) -> datetime:
    if tz_name:
        try:
            return datetime.now(ZoneInfo(tz_name))
        except (ZoneInfoNotFoundError, ValueError):
            log.warning("Unknown timezone %r; falling back to server time", tz_name)
    return datetime.now().astimezone()


def _open_web(url: str, label: str, intent: str, ctx: Context, extra: Optional[dict] = None) -> CommandResult:
    """
    Open a URL in the host's default browser. If the host cannot open a browser
    (headless server) or the client asked for client-side opening (mobile),
    browser_opened is False and the frontend opens the link instead.
    """
    browser_opened = False
    if SYSTEM_ACTIONS_ENABLED and not ctx.prefer_client_browser:
        try:
            browser_opened = bool(webbrowser.open_new_tab(url))
        except webbrowser.Error:
            log.warning("Could not open a browser for %s", url, exc_info=True)

    data: dict = {"url": url, "browser_opened": browser_opened}
    if extra:
        data.update(extra)
    return CommandResult(True, intent, f"Opening {label}.", data)


def _launch_first_available(app_key: str) -> bool:
    system = platform.system()
    for argv in APP_LAUNCHERS[app_key].get(system, []):
        if shutil.which(argv[0]) is None:
            continue
        kwargs = {} if system == "Windows" else {"start_new_session": True}
        try:
            subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
            log.info("Launched %s via %s", app_key, argv[0])
            return True
        except OSError:
            log.exception("Failed to launch %s with %s", app_key, argv)
    return False


def _launch(app_key: str, label: str, intent: str) -> CommandResult:
    if not SYSTEM_ACTIONS_ENABLED:
        return CommandResult(False, intent, f"Launching {label} is disabled on this server.")
    if _launch_first_available(app_key):
        return CommandResult(True, intent, f"Opening {label}.")
    return CommandResult(False, intent, f"I couldn't find {label} on this system.")


# ---------------------------------------------------------------------------
# Intent handlers
# ---------------------------------------------------------------------------

def _time(ctx: Context) -> CommandResult:
    now = _now(ctx.timezone)
    text = f"It is {now.strftime('%I:%M %p').lstrip('0')}."
    return CommandResult(True, "time", text, {"iso": now.isoformat()})


def _date(ctx: Context) -> CommandResult:
    now = _now(ctx.timezone)
    text = f"Today is {now:%A}, {now:%B} {now.day}, {now.year}."
    return CommandResult(True, "date", text, {"iso": now.isoformat()})


def _identity() -> CommandResult:
    return CommandResult(True, "identity", f"I am {ASSISTANT_NAME}, your AI voice assistant.")


def _help() -> CommandResult:
    commands = [asdict(spec) for spec in COMMAND_CATALOG]
    return CommandResult(
        True,
        "help",
        "Here is what I can do. Just say any of these:",
        {"commands": commands},
    )


def _unknown(text: str, normalized: str) -> CommandResult:
    examples = {spec.example: normalize(spec.example) for spec in COMMAND_CATALOG if spec.id != "ai"}
    close = difflib.get_close_matches(normalized, list(examples.values()), n=2, cutoff=0.6)
    suggestions = [example for example, norm in examples.items() if norm in close]
    message = f"Sorry, I didn't understand “{text}”. Say “help” to hear what I can do."
    return CommandResult(False, "unknown", message, {"suggestions": suggestions})


def _dispatch(intent: str, ctx: Context) -> CommandResult:
    if intent == "open_youtube":
        return _open_web(YOUTUBE_URL, "YouTube", intent, ctx)
    if intent == "open_github":
        return _open_web(GITHUB_URL, "GitHub", intent, ctx)
    if intent == "open_notepad":
        return _launch("notepad", "Notepad", intent)
    if intent == "open_calculator":
        return _launch("calculator", "Calculator", intent)
    if intent == "time":
        return _time(ctx)
    if intent == "date":
        return _date(ctx)
    if intent == "identity":
        return _identity()
    if intent == "help":
        return _help()
    raise ValueError(f"No handler for intent {intent!r}")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def process_command(
    raw_text: str,
    *,
    timezone: Optional[str] = None,
    prefer_client_browser: bool = False,
) -> CommandResult:
    ctx = Context(timezone=timezone, prefer_client_browser=prefer_client_browser)
    text = (raw_text or "").strip()[:MAX_INPUT_CHARS]
    normalized = normalize(text)

    if not normalized:
        return CommandResult(False, "empty", "I didn't catch anything. Could you say that again?")

    query = _match_search(normalized)
    if query is not None:
        label = f"Google results for “{query}”"
        log.info("intent=search_google")
        return _open_web(
            GOOGLE_SEARCH_URL.format(query=quote_plus(query)),
            label,
            "search_google",
            ctx,
            {"query": query},
        )

    for intent, pattern in _INTENT_PATTERNS:
        if pattern.fullmatch(normalized):
            log.info("intent=%s", intent)
            return _dispatch(intent, ctx)

    log.info("intent=unknown, trying AI agent")
    agent_out = handle_free_text(text)
    if agent_out is not None:
        if agent_out.get("url"):
            return _open_web(
                agent_out["url"],
                agent_out["label"],
                agent_out["intent"],
                ctx,
                {"query": agent_out.get("query")},
            )
        return CommandResult(
            agent_out.get("ok", True),
            agent_out["intent"],
            agent_out["response"],
        )

    return _unknown(text, normalized)