"""
NYXOR AI agent: understands free-form speech with an LLM and runs ONLY
whitelisted actions. The model never runs shell commands or code.

Provider: Google Gemini (free key, GEMINI_API_KEY) if set,
otherwise OpenAI (OPENAI_API_KEY).
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Optional
from urllib.parse import quote_plus

from openai import OpenAI

import extra_tools as xt
import pc_control

log = logging.getLogger("nyxor.agent")

GEMINI_KEY = os.getenv("GEMINI_API_KEY")
OPENAI_KEY = os.getenv("OPENAI_API_KEY")

if GEMINI_KEY:
    API_KEY = GEMINI_KEY
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
    DEFAULT_MODEL = "gemini-2.5-flash"
    USING_GEMINI = True
else:
    API_KEY = OPENAI_KEY
    BASE_URL = None
    DEFAULT_MODEL = "gpt-4.1-mini"
    USING_GEMINI = False

MODEL = os.getenv("NYXOR_AI_MODEL", DEFAULT_MODEL)
AI_ENABLED = bool(API_KEY) and os.getenv("NYXOR_AI_FALLBACK", "1") == "1"

GOOGLE_URL = "https://www.google.com/search?q={q}"
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query={q}"
YOUTUBE_CHANNEL_FILTER = "&sp=EgIQAg%3D%3D"  # YouTube's "Channel" result filter

# Common shortcuts. Any other website name still works (see _site_url).
SITE_URLS = {
    "youtube": ("https://www.youtube.com", "YouTube"),
    "github": ("https://github.com", "GitHub"),
    "gmail": ("https://mail.google.com", "Gmail"),
    "spotify": ("https://open.spotify.com", "Spotify"),
    "wikipedia": ("https://www.wikipedia.org", "Wikipedia"),
    "maps": ("https://www.google.com/maps", "Google Maps"),
}

_DOMAIN_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")

SYSTEM_PROMPT = (
    "You are NYXOR, a friendly personal voice assistant for Vivek. "
    "Pick exactly one tool for the user's request. "
    "Tools: web_search (Google search in browser), play_youtube (play a song or video; "
    "it auto-plays if possible), open_youtube_channel (open a channel by name), "
    "open_site (open any website by name or domain), open_app (only listed desktop apps), "
    "lock_screen, answer_question (factual questions, answered from knowledge), "
    "wikipedia_summary (what is X), convert_currency (amount and two currency codes), "
    "top_news (today's headlines), job_search (job role and optional city), "
    "add_note and list_notes, add_todo and list_todos, "
    "add_reminder (text and minutes from now) and list_reminders, volume_control "
    "(up, down, mute, unmute), take_screenshot, and reply_only for small talk, greetings, "
    "explanations, or anything else. "
    "Users may speak English, Hindi, or Hinglish. Reply in the same language mix the user used. "
    "Greetings and questions like 'how are you' must be answered with reply_only. "
    "Never open an app or site for a greeting or small talk. "
    "When the user asks you to explain a topic (for example Python, Flask, REST API, or a concept), "
    "use reply_only and explain step by step in simple words, with a short example. "
    "Keep it under about 8 lines unless the user asks for more detail. "
    "If the user says only 'explain' without naming a topic, ask which topic they mean. "
    "If the user asks for live or today's information (weather, scores, prices now), "
    "use web_search so they can see the latest results."
)

TOOLS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": "Open a Google search for the query in the browser.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}},
                       "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "play_youtube",
        "description": "Play a song or video on YouTube. Auto-plays the top result when possible.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}},
                       "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "open_youtube_channel",
        "description": "Open the YouTube channel results for a channel name the user says.",
        "parameters": {"type": "object", "properties": {"channel": {"type": "string"}},
                       "required": ["channel"]}}},
    {"type": "function", "function": {
        "name": "open_site",
        "description": ("Open any website the user names, such as 'netflix', 'amazon.in', "
                        "or a full URL. Pass the name as the user said it."),
        "parameters": {"type": "object", "properties": {"site": {"type": "string"}},
                       "required": ["site"]}}},
    {"type": "function", "function": {
        "name": "open_app",
        "description": "Open one of the allowed desktop apps on this PC.",
        "parameters": {"type": "object",
                       "properties": {"app": {"type": "string", "enum": list(pc_control.APPS)}},
                       "required": ["app"]}}},
    {"type": "function", "function": {
        "name": "lock_screen",
        "description": "Lock this PC's screen.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "answer_question",
        "description": "Answer a factual question in a short sentence or two.",
        "parameters": {"type": "object", "properties": {"question": {"type": "string"}},
                       "required": ["question"]}}},
    {"type": "function", "function": {
        "name": "wikipedia_summary",
        "description": "Get a short Wikipedia summary of a topic, person, or concept.",
        "parameters": {"type": "object", "properties": {"topic": {"type": "string"}},
                       "required": ["topic"]}}},
    {"type": "function", "function": {
        "name": "convert_currency",
        "description": "Convert an amount from one currency to another, using 3-letter codes.",
        "parameters": {"type": "object", "properties": {
            "amount": {"type": "string"},
            "base": {"type": "string", "description": "From currency code, e.g. USD"},
            "target": {"type": "string", "description": "To currency code, e.g. INR"}},
            "required": ["amount", "base", "target"]}}},
    {"type": "function", "function": {
        "name": "top_news",
        "description": "Read out today's top news headlines.",
        "parameters": {"type": "object", "properties": {"count": {"type": "integer"}}}}},
    {"type": "function", "function": {
        "name": "job_search",
        "description": "Find job listings for a role, optionally in a city.",
        "parameters": {"type": "object", "properties": {
            "role": {"type": "string"}, "location": {"type": "string"}},
            "required": ["role"]}}},
    {"type": "function", "function": {
        "name": "add_note",
        "description": "Save a note the user dictates.",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                       "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "list_notes",
        "description": "Read back the latest saved notes.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "add_todo",
        "description": "Add an item to the to-do list.",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                       "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "list_todos",
        "description": "Read back the pending to-do items.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "add_reminder",
        "description": "Set a reminder for some minutes from now.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}, "minutes": {"type": "integer"}},
            "required": ["text", "minutes"]}}},
    {"type": "function", "function": {
        "name": "list_reminders",
        "description": "Tell the user which reminders are due or upcoming.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "volume_control",
        "description": "Change system volume: up, down, mute, or unmute.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["up", "down", "mute", "unmute"]},
            "amount": {"type": "integer", "description": "Percent step, default 10"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "take_screenshot",
        "description": "Take a screenshot of this PC's screen and save it.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "reply_only",
        "description": ("Reply in text without taking any action. Use for greetings, small talk, "
                        "and explanations of topics."),
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                       "required": ["text"]}}},
]

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60, max_retries=1)
    return _client


def _site_url(raw: str) -> tuple[str, str]:
    """
    Turn whatever the user said into an http(s) URL and a label.
    - Known shortcut (youtube, github...) -> its fixed URL.
    - Full URL or domain (amazon.in, https://x.com) -> that URL.
    - Any other name -> Google search for "<name> official site".
    Only http/https links are ever produced.
    """
    name = raw.strip().lower()
    if not name:
        return "", ""
    if name in SITE_URLS:
        return SITE_URLS[name]
    if name.startswith(("http://", "https://")):
        return name, name
    bare = re.sub(r"^www\.", "", name).strip("/ ")
    if _DOMAIN_RE.match(bare) and " " not in bare:
        return "https://" + bare, bare
    query = raw.strip()[:150] + " official site"
    return GOOGLE_URL.format(q=quote_plus(query)), raw.strip()


def _answer_question(question: str) -> str:
    """Short factual answer. Live web search only when using OpenAI."""
    if not USING_GEMINI:
        try:
            resp = _get_client().responses.create(
                model=MODEL,
                tools=[{"type": "web_search"}],
                input=(
                    "Answer the question in at most two short plain-text sentences. "
                    "Reply in the same language as the question.\n\nQuestion: " + question
                ),
            )
            text = (resp.output_text or "").strip()
            if text:
                return text
        except Exception:
            log.exception("OpenAI web answer failed, using plain answer")
    completion = _get_client().chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": "Answer in at most two short sentences. "
                                          "Reply in the same language as the question."},
            {"role": "user", "content": question},
        ],
    )
    return (completion.choices[0].message.content or "").strip() or "Mujhe iska jawab nahi mila."


def _from_extra(intent: str, r: dict) -> dict:
    out = {"intent": intent, "response": r["response"], "ok": r.get("ok", True)}
    if r.get("url"):
        out["url"] = r["url"]
        out["label"] = r.get("label", "Link")
    return out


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
                {"role": "user", "content": text[:500]},
            ],
            tools=TOOLS,
            tool_choice="auto",
        )
        message = completion.choices[0].message
        if not message.tool_calls:
            plain = (message.content or "").strip()[:1200]
            if not plain:
                return None
            return {"intent": "ai_reply", "response": plain}
        call = message.tool_calls[0]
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
        auto_url = xt.youtube_autoplay_url(query)
        if auto_url:
            return {"intent": "ai_play", "response": f"“{query}” chala raha hoon.",
                    "url": auto_url, "label": "YouTube", "query": query}
        return {
            "intent": "ai_play",
            "response": f"Finding “{query}” on YouTube.",
            "url": YOUTUBE_SEARCH_URL.format(q=quote_plus(query)),
            "label": "YouTube results",
            "query": query,
        }

    if name == "open_youtube_channel":
        channel = str(args.get("channel", "")).strip()[:150]
        if not channel:
            return None
        return {
            "intent": "ai_play",
            "response": f"Opening the YouTube channel “{channel}”.",
            "url": YOUTUBE_SEARCH_URL.format(q=quote_plus(channel)) + YOUTUBE_CHANNEL_FILTER,
            "label": "YouTube channel",
            "query": channel,
        }

    if name == "open_site":
        url, label = _site_url(str(args.get("site", "")))
        if not url:
            return None
        return {"intent": "ai_open_site", "response": f"Opening {label}.",
                "url": url, "label": label}

    if name == "open_app":
        ok, msg = pc_control.open_app(str(args.get("app", "")))
        return {"intent": "pc_open_app", "response": msg, "ok": ok}

    if name == "lock_screen":
        ok, msg = pc_control.lock_screen()
        return {"intent": "pc_lock", "response": msg, "ok": ok}

    if name == "answer_question":
        question = str(args.get("question", "")).strip()[:300]
        if not question:
            return None
        try:
            answer = _answer_question(question)
        except Exception:
            log.exception("Answer failed")
            return None
        return {"intent": "ai_answer", "response": answer}

    if name == "wikipedia_summary":
        return _from_extra("ai_info", xt.wikipedia_summary(str(args.get("topic", ""))))

    if name == "convert_currency":
        return _from_extra("ai_info", xt.convert_currency(
            str(args.get("amount", "1")), str(args.get("base", "")), str(args.get("target", ""))))

    if name == "top_news":
        return _from_extra("ai_info", xt.top_news(args.get("count", 3)))

    if name == "job_search":
        return _from_extra("ai_info", xt.job_search(
            str(args.get("role", "")), str(args.get("location", ""))))

    if name == "add_note":
        return _from_extra("ai_note", xt.add_note(str(args.get("text", ""))))

    if name == "list_notes":
        return _from_extra("ai_note", xt.list_notes())

    if name == "add_todo":
        return _from_extra("ai_todo", xt.add_todo(str(args.get("text", ""))))

    if name == "list_todos":
        return _from_extra("ai_todo", xt.list_todos())

    if name == "add_reminder":
        return _from_extra("ai_reminder", xt.add_reminder(
            str(args.get("text", "")), args.get("minutes", 0)))

    if name == "list_reminders":
        return _from_extra("ai_reminder", xt.list_reminders())

    if name == "volume_control":
        return _from_extra("pc_volume", xt.volume_control(
            str(args.get("action", "")), args.get("amount", 10)))

    if name == "take_screenshot":
        return _from_extra("pc_screenshot", xt.take_screenshot())

    if name == "reply_only":
        text_out = str(args.get("text", "")).strip()[:1200]
        return {"intent": "ai_reply",
                "response": text_out or "I'm here. What would you like me to do?"}

    return None