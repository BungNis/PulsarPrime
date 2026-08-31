# PulsarPrime

PulsarPrime is a local-first AI roleplay game built around a three-mode writing loop:

- **Play**: play the story as a free-form AI roleplaying game.
- **World**: co-build world lore with AI, then commit it into the campaign worldbook.
- **Character**: co-build characters with AI, then commit them into NPC profiles used by Play mode.

The app runs on your own machine through a small Flask server and opens in your browser at `http://127.0.0.1:8091/pp/`. It does not include a built-in AI model. You provide your own API key for DeepSeek, OpenAI, OpenRouter, Groq, Ollama, or another OpenAI-compatible provider.

## Highlights

- Local web app: no account system and no hosted backend.
- Four starter campaigns included:
  - `Modern Fantasy-TH`
  - `Modern Fantasy-EN`
  - `Space science fiction-TH`
  - `Space science fiction-EN`
- Dual AI pipeline for narration and auditing/world-state capture.
- Long-memory campaign structure with worldbook, NPC profiles, turn logs, recall, and summaries.
- Build modes that write directly into the same campaign data used by Play mode.
- Per-campaign setup, settings, and save data under the project folder.
- Bundled `vendor/` dependencies for the packaged double-click release.

## Requirements

- Python 3.9 or newer.
- An API key for at least one supported AI provider, unless you use a local OpenAI-compatible endpoint such as Ollama.

For Windows users, Python 3.12 from Microsoft Store or python.org works. If installing from python.org, enable **Add python.exe to PATH** during installation.

## Quick Start

From the project folder:

```bash
python PulsarPrime.py
```

Then open:

```text
http://127.0.0.1:8091/pp/
```

On Windows, the packaged release is intended to run by double-clicking `PulsarPrime.py`. Keep the terminal window open while playing; closing it stops the local server. Save data is not deleted when the server stops.

## Setup AI Provider

Open the app, go to **Settings**, then fill in the provider URL, model name, and API key for Primary and Secondary. You may use the same key for both.

Default configuration is tuned for DeepSeek:

```text
https://api.deepseek.com/v1/chat/completions
deepseek-v4-flash
```

Other OpenAI-compatible providers can be used by changing the URL and model name in Settings.

## Project Structure

```text
PulsarPrime.py        # Local launcher; starts Flask and opens the browser
web/app.py           # Main Flask app and game engine wiring
web/engine/          # Extracted engine helpers
ui/app/              # Browser UI served under /pp/
Prompts/             # Narrator, Auditor, Codex, Summarizer, Tagger, and reference prompts
Config/              # Runtime settings and examples
Database/Campaigns/  # Starter campaigns and save data
vendor/              # Bundled Python dependencies for the packaged release
requirements.txt     # Minimal dependency list for non-vendored installs
```

## Data And Privacy

PulsarPrime stores campaign data locally in `Database/` next to `PulsarPrime.py`. It does not install a system service and does not write save data outside the project folder.

The only story content sent over the network is the prompt/context needed for the AI provider you configure. Your API key is stored locally in `Config/Settings.json` after you save it in Settings. Do not commit your personal settings or keys to a public repository.

`Config/Signature.json` is intentionally ignored by git. Use `Config/Signature.json.example` as a template if you need a local creator signature for checksum/HMAC validation.

## Backup And Migration

To back up your game, copy the `Database/` folder.

To move to another machine, copy the whole `PulsarPrime` folder. If using the packaged release, the bundled dependencies move with it.

## Development

Install dependencies into your own environment if you do not want to use `vendor/`:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python PulsarPrime.py
```

On Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python PulsarPrime.py
```

The server binds to `127.0.0.1:8091`. If port `8091` is already in use, close the other PulsarPrime terminal window or free the port before starting again.

## Troubleshooting

- **Double-click does nothing**: install Python 3.9+ and associate `.py` files with Python.
- **Missing `vendor/`**: the release was not extracted completely. Re-extract the full archive.
- **AI does not respond**: verify provider URL, model name, API key, and provider account balance.
- **First launch is slow**: campaign data may be migrating/preparing for the current version.
- **Browser did not open automatically**: open `http://127.0.0.1:8091/pp/` manually.

## License

PulsarPrime is licensed under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0).

You may use, copy, modify, and share this project for noncommercial purposes only. Commercial use, paid hosting, resale, paid redistribution, or use in a monetized product or service requires prior written permission from the copyright holder.

## Version

Current packaged version: **1.0.1**.
