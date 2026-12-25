import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from commands import COMMAND_CATALOG, normalize, process_command  # noqa: E402


def test_normalize_strips_filler_and_punctuation():
    assert normalize("Hey NYXOR, can you open YouTube please?") == "open youtube"


def test_identity_response_is_exact():
    result = process_command("Who are you?")
    assert result.ok
    assert result.intent == "identity"
    assert result.response == "I am NYXOR, your AI voice assistant."


def test_search_builds_encoded_google_url():
    result = process_command("search python tutorials on google", prefer_client_browser=True)
    assert result.ok
    assert result.intent == "search_google"
    assert result.data["url"].endswith("q=python+tutorials")
    assert result.data["browser_opened"] is False


def test_open_youtube_returns_url_for_client_when_requested():
    result = process_command("Open YouTube", prefer_client_browser=True)
    assert result.data["url"] == "https://www.youtube.com"


def test_time_and_date_are_spoken_responses():
    assert process_command("What time is it?").response.startswith("It is ")
    assert process_command("What is today's date?").response.startswith("Today is ")


def test_help_lists_every_catalog_command():
    result = process_command("help")
    assert result.intent == "help"
    assert len(result.data["commands"]) == len(COMMAND_CATALOG)


def test_unknown_command_is_friendly_and_suggests_help():
    result = process_command("make me a sandwich")
    assert result.ok is False
    assert result.intent == "unknown"
    assert "help" in result.response.lower()