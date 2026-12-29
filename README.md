# NYXOR

A personal voice and text assistant for Windows, built with Flask and a plain HTML/CSS/JavaScript interface. NYXOR runs on your own machine at `http://127.0.0.1:5000`, listens to typed or spoken commands, and opens apps and websites, plays music on YouTube, looks up information, and shows live system status.

![NYXOR dashboard](docs/screenshot.png)
<img width="1917" height="1078" alt="image" src="https://github.com/user-attachments/assets/7060f07c-722e-4d69-a2cd-c375c4857c49" />

## Features

**Working now**
- Live dashboard: CPU, RAM, and disk usage, plus GPU when an NVIDIA GPU is present (shows N/A otherwise)
- Date, time, and weather (Open-Meteo)
- Typed commands and voice input through the browser's Web Speech API
- Opening whitelisted Windows apps (Notepad, Calculator, File Explorer, VS Code)
- Opening websites by name or domain (only http and https links)
- Notes, to-do list, and reminders (stored locally in `data/`)
- Wikipedia summaries and currency conversion
- Appearance settings (theme, accent colour, background)
- Typed desktop search tool (`desktop_search/`)

**In progress**
- AI replies for free-form questions (Google Gemini, with OpenAI as an optional fallback). Not yet verified end to end.
- YouTube autoplay of the top search result (needs a YouTube Data API key)
- Confirmation gate (`backend/confirm_gate.py`): every risky action asks for approval first. Written and self-tested; not yet connected to the routes.

**Planned**
- Background service that starts at Windows sign-in, with a tray icon and offline wake word
- Reminder notifications
- Voice input for the desktop search tool
- Screen vision (a placeholder route exists; the feature is not built yet)
- Optional local AI through Ollama (needs more RAM or a stronger processor)
- Automated tests with pytest

## Tech stack

- **Backend:** Python, Flask, flask-cors, requests, psutil
- **Frontend:** HTML, CSS, vanilla JavaScript, service worker
- **AI:** Google Gemini via its OpenAI-compatible endpoint (`gemini-flash-latest`), OpenAI as fallback
- **Data services:** YouTube Data API v3, GNews, Adzuna, Wikipedia REST API, Open-Meteo, open.er-api.com
- **Storage:** local JSON files in `data/`

## Project structure

```
nyxor/
  backend/        Flask app, command router, AI agent, tools, settings
  static/         CSS, JavaScript, icons, service worker
  templates/      index.html
  desktop_search/ typed desktop search tool
  tests/          tests (to be expanded)
  requirements.txt
```

## Setup (Windows)

1. Install Python 3.11 or newer, with "Add python.exe to PATH" ticked.
2. Clone the repository and open the folder in PowerShell.
3. Create and activate a virtual environment:
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
4. Install the dependencies:
   ```powershell
   python -m pip install -r requirements.txt
   ```
5. Set your API keys as Windows user environment variables (Start, then "Edit environment variables for your account"). Never put keys in code or in files that are committed. Names used by NYXOR:
   - `GEMINI_API_KEY` (AI replies)
   - `NYXOR_AI_MODEL` (for example `gemini-flash-latest`)
   - `YOUTUBE_API_KEY` (optional, autoplay)
   - `GNEWS_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` (optional, news and jobs)
   - `NYXOR_LAT`, `NYXOR_LON` (optional, weather location)
   - `NYXOR_ALLOW_SYSTEM_ACTIONS=1` (optional, enables volume and screenshot)
   - `NYXOR_ALLOW_SHUTDOWN=1` (optional, enables the shutdown action)
6. Open a new PowerShell window (variables are loaded only in new windows) and run:
   ```powershell
   python backend\app.py
   ```
7. Open `http://127.0.0.1:5000` in your browser.

## Security design

- No shell command is built from user or AI text.
- Applications open only from a fixed whitelist.
- Only http and https links are opened, and the code builds them.
- API keys are read from environment variables and are never stored in the repository.
- `data/`, `.env`, `.venv/`, and `nyxor_config.json` are listed in `.gitignore`.
- Risky actions (shutdown, volume, screenshot) need an explicit setting. The confirmation gate will require approval for each action.

## Known limitations

- Windows only.
- The Gemini path does not use live web search. Questions about current events may be out of date.
- Reminders are announced only when asked; there is no background notification yet.
- The AI features need a valid API key. Without one, rule-based commands still work.
- GPU statistics need an NVIDIA GPU and `nvidia-smi`.

## Status

Active development. Built as a personal project and a second-year academic project.

## License

Not yet chosen.
