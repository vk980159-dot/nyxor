"""
NYXOR AI agent: understands free-form speech with an LLM and runs ONLY
whitelisted actions. The model never runs shell commands or code.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Optional
from urllib.parse import quote_plus

from openai import OpenAI

import pc_control

log = logging.getLogger("nyxor.agent")

MODEL = os.getenv("NYXOR_AI_MODEL", "gpt-4.1-mini")
AI_ENABLED = bool(os.getenv("OPENAI_API_KEY")) and os.getenv("NYXOR_AI_FALLBACK", "1") == "1"

GOOGLE_URL = "https://www.google.com/search?q={q}"
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query={q}"

SITE_URLS = {
    "youtube": ("https://www.youtube.com", "YouTube"),
    "github": ("https://github.com", "GitHub"),
    "gmail": ("https://mail.google.com", "Gmail"),
    "spotify": ("https://open.spotify.com", "Spotify"),
    "wikipedia": ("https://www.wikipedia.org", "Wikipedia"),
    "maps": ("https://www.google.com/maps", "Google Maps"),
}

SYSTEM_PROMPT = (
    "You are the command router for NYXOR, a voice assistant. "
    "Pick exactly one tool for the user's request. "
    "Use web_search for requests to look something up in a browser, "
    "play_youtube for requests to play a song or video, "
    "open_site for requests to open one of the listed websites, "
    "open_app for requests to open one of the listed desktop apps, "
    "lock_screen for requests to lock this PC, "
    "answer_question for factual or current-information questions, "
    "and reply_only for small talk or anything else. "
    "Users may speak English, Hindi, or Hinglish."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Open a Google search for the query in the browser.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_youtube",
            "description": "Search YouTube for a song or video and open the results.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_site",
            "description": "Open one of the allowed websites.",
            "parameters": {
                "type": "object",
                "properties": {"site": {"type": "string", "enum": list(SITE_URLS)}},
                "required": ["site"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "answer_question",
            "description": "Answer a factual or current question using live web search.",
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open one of the allowed desktop apps on this PC.",
            "parameters": {
                "type": "object",
                "properties": {"app": {"type": "string", "enum": list(pc_control.APPS)}},
                "required": ["app"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_screen",
            "description": "Lock this PC's screen.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reply_only",
            "description": "Reply in text without taking any action.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
]

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


def _answer_with_web(question: str) -> str:
    """Live answer using OpenAI's web search tool."""
    resp = _get_client().responses.create(
        model=MODEL,
        tools=[{"type": "web_search"}],
        input=(
            "Answer the question in at most two short plain-text sentences. "
            "Reply in the same language as the question.\n\nQuestion: " + question
        ),
    )
    return (resp.output_text or "").strip() or "I couldn't find a clear answer."


def handle_free_text(text: str) -> Optional[dict]:
    """
    Returns a dict with keys: intent, response, and optionally url, label, query, ok.
    Returns None if the agent is disabled or fails, so the caller can fall back.
    """
    if not AI_ENABLED:
        return None

    try:
        completion = _get_client().chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text[:300]},
            ],
            tools=TOOLS,
            tool_choice="required",
        )
        call = completion.choices[0].message.tool_calls[0]
        name = call.function.name
        args = json.loads(call.function.arguments or "{}")
    except Exception:
        log.exception("Agent routing failed")
        return None

    log.info("agent tool=%s", name)

    if name == "web_search":
        query = str(args.get("query", "")).strip()[:200]
        if not query:
            return None
        return {
            "intent": "ai_search",
            "response": f"Searching Google for “{query}”.",
            "url": GOOGLE_URL.format(q=quote_plus(query)),
            "label": "Google results",
            "query": query,
        }

    if name == "play_youtube":
        query = str(args.get("query", "")).strip()[:200]
        if not query:
            return None
        return {
            "intent": "ai_play",
            "response": f"Finding “{query}” on YouTube.",
            "url": YOUTUBE_SEARCH_URL.format(q=quote_plus(query)),
            "label": "YouTube results",
            "query": query,
        }

    if name == "open_site":
        key = str(args.get("site", "")).lower()
        if key not in SITE_URLS:
            return None
        url, label = SITE_URLS[key]
        return {
            "intent": "ai_open_site",
            "response": f"Opening {label}.",
            "url": url,
            "label": label,
        }

    if name == "answer_question":
        question = str(args.get("question", "")).strip()[:300]
        if not question:
            return None
        try:
            answer = _answer_with_web(question)
        except Exception:
            log.exception("Web answer failed")
            return None
        return {"intent": "ai_answer", "response": answer}

    if name == "open_app":
        ok, msg = pc_control.open_app(str(args.get("app", "")))
        return {"intent": "pc_open_app", "response": msg, "ok": ok}

    if name == "lock_screen":
        ok, msg = pc_control.lock_screen()
        return {"intent": "pc_lock", "response": msg, "ok": ok}

    if name == "reply_only":
        text_out = str(args.get("text", "")).strip()[:500]
        return {"intent": "ai_reply", "response": text_out or "I'm here. What would you like me to do?"}

    return None