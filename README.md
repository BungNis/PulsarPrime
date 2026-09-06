<div align="center">

![PulsarPrime](docs/images/01-splash.png)

# PulsarPrime

**A local-first AI roleplaying game with a world that keeps running when you look away.**

Runs entirely on your own machine · Bring your own AI provider · No account, no hosted backend

[ไทย](README.th.md) · [Changelog](CHANGELOG.md) · [Security & content notice](SECURITY.md)

</div>

---

## What this is

PulsarPrime is a text roleplaying game you run on your own computer. You write what your
character does; an AI writes the story back. That part is not new.

What PulsarPrime tries to do differently is **keep the world honest**. Most AI roleplay
setups hold the entire world inside the conversation, so the world only exists as long as
the model remembers it — and the model forgets. Here, the world lives in files on your
disk: a clock, a calendar, a worldbook, a card for every character, their needs, their
routines, their secrets, and what they were doing while you were somewhere else. A second
AI reads every turn and writes those files. The storyteller AI is then handed the result
as facts it does not get to invent.

So when a character says they will meet you in four hours, something is actually counting.

## The three modes

|  |  |
|---|---|
| **Play** | Play the story. Free-form text, no menus to fight. |
| **World** | Build the setting together with the AI, then commit it into the campaign's worldbook. |
| **Character** | Build characters with the AI, then commit them into the NPC profiles Play mode uses. |

World and Character are not a separate authoring app — they write into the *same* campaign
data Play mode reads. Anything you build shows up in the next turn you play.

![Building a world with the Wingman](docs/images/07-wingman.png)

Each mode has two sides: **Manual**, where you write the setting by hand in Markdown, and
**Wingman**, where you describe what you want and the AI drafts it with you. Both end at
the same place — the campaign's structured canon.

![Manual editing](docs/images/06-edit-manual.png)

## Two AI cores, not one

PulsarPrime runs two model calls with different jobs, and you configure them separately.

- **Narrator (primary)** — the creative one. Writes the prose you read. Tuned for voice.
- **Auditor (secondary)** — the bookkeeper. Reads the same turn and answers structured
  questions: who moved where, what time passed, which promise came due, whose mood changed,
  what the world should now remember.

The Auditor's answers are written to disk and fed back to the Narrator on later turns as
established fact. This split is why a campaign can run for thousands of turns without the
story quietly contradicting itself: the part that remembers is not the part that improvises.

![Configuring both cores](docs/images/09-settings-dualcore.png)

You can point both at the same provider and key, or split them — a strong creative model
for the Narrator, a cheap fast one for the Auditor.

## What the world actually tracks

This is the part that took the most work, so it is worth being specific.

- **An in-game clock and calendar.** Time advances by what happened in the scene, not by
  turn count. The engine owns the rate; the model only reports what kind of action it was.
- **Deadlines that count down in real units.** "Meet me tomorrow" and "meet me in four
  hours" are both counted, in days and in minutes respectively, and both come due.
- **Character cards.** Appearance, age (computed live from the clock), body state, mood,
  where they are standing, and what they can do in the room they are in.
- **Needs.** Hunger, thirst, and the rest move on their own and get resolved on their own —
  characters eat when you skip a day.
- **Routines and off-screen plans.** NPCs have schedules tied to the clock and keep acting
  while you are elsewhere. When you walk back in, they have been somewhere.
- **A secrets registry.** What each character knows, and what they know that you don't.
- **Life and death.** A character who dies stops walking around — but can still be
  remembered, mourned, and talked about.
- **Semantic recall.** Long campaigns retrieve the relevant past instead of replaying all
  of it, so cost stays roughly flat as the story grows.

![The Play screen and its tools](docs/images/04-play-empty.png)

Alongside these: an optional **Story calendar**, a **Showrunner** that plans longer arcs,
**Web lookup** for fanfic settings (Fandom / AniList / Wikipedia), a **Check** panel for
inspecting what the engine believes, and a **Mature content** toggle that is off by default
(see [SECURITY.md](SECURITY.md)).

## Starter campaigns

Four campaigns ship with the app, already built and ready to open:

| Campaign | Language |
|---|---|
| `Modern Fantasy-EN` / `Modern Fantasy-TH` | English / Thai |
| `Space science fiction-EN` / `Space science fiction-TH` | English / Thai |

![The campaign menu](docs/images/02-menu.png)

They include the Wingman conversation that built them, so you can read how a world gets
made — not just the finished result. None of them has been played, so turn 1 is yours.

Story language is set per campaign, so a Thai campaign stays Thai even if the interface is
in English.

> The starter campaigns ship without cover art. The covers used during development were
> artwork by other people, which is fine to keep on your own machine and not ours to
> redistribute. Drop any image in a campaign's `PP_Page/` folder as `cover.jpg` and it
> becomes that campaign's cover.

![Creating a campaign](docs/images/05-new-campaign.png)

New campaigns start one of two ways: **Original world**, built from scratch with you, or
**Fanfic world**, where the app researches an existing setting first.

## Requirements

- **Python 3.9 or newer.** Windows users: Python 3.12 from the Microsoft Store or
  python.org both work. If you install from python.org, tick **Add python.exe to PATH**.
- **An API key** for any OpenAI-compatible provider — DeepSeek, OpenAI, OpenRouter, Groq,
  or a local endpoint such as Ollama.

There is no bundled model. The app is the game; the AI is yours to choose.

## Install and run

```bash
python PulsarPrime.py
```

Then open **<http://127.0.0.1:8091/pp/>** in your browser.

On Windows the packaged release is meant to be double-clicked. Keep the console window
open while you play — closing it stops the local server. Your saves are not affected.

Dependencies ship in `vendor/`, so the app runs with no install step. If you would rather
use your own environment:

```bash
pip install -r requirements.txt
```

## Point it at an AI provider

Open **Settings** and fill in URL, model, and API key for Primary (Narrator) and Secondary
(Auditor). The same key can serve both.

The defaults are tuned for DeepSeek:

```text
https://api.deepseek.com/v1/chat/completions
deepseek-v4-flash
```

Any OpenAI-compatible endpoint works by changing the URL and model name.

> **If your provider enables a reasoning/thinking mode by default, turn it off.** The
> Auditor is asked for structured output; reasoning traces make it slower and no more
> accurate here.

![Themes and interface language](docs/images/08-settings-theme.png)

Three themes (dark, light, cream) and an EN/TH interface, independent of story language.

## Project layout

```
PulsarPrime.py       launcher — starts the local server and opens the browser
web/app.py           the engine: Flask server, both AI cores, all /api/* endpoints
Prompts/             prompts for the Narrator and Auditor, split into part files
Config/              settings and model calibration (your keys live here, ignored by git)
Database/Campaigns/  campaign save data — the four starters, plus whatever you create
ui/app/              the front end: plain HTML, CSS, and JavaScript
vendor/              bundled dependencies, so the app runs without pip
```

### Two things people ask about the code

**Why is `vendor/` committed?** Because a packaged copy has to run on a fresh Windows
machine with nothing but Python installed — no `pip`, no network, no build step. The
versions in `requirements.txt` are pinned to exactly what is in `vendor/`, so both paths
give you the same app.

**Why is `web/app.py` one large file?** It grew that way as one engine with one owner, and
the whole project is designed to be copied as a single folder and run. Splitting it is a
real refactor with real regression risk against a codebase whose correctness is measured by
long live playthroughs. It is on the list; it is not a bug.

## Your data and your privacy

Everything lives in this folder. There is no account, no telemetry, and no server of ours.

The only thing that leaves your machine is the text of your story, sent to the AI provider
**you** configured, using **your** key. Your API keys stay in `Config/`, which is excluded
from git. If you share your campaign folder with someone, remember it contains everything
you wrote and everything the AI wrote back.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Double-clicking does nothing | Install Python 3.9+ and associate `.py` files with it |
| Page won't load | Open `http://127.0.0.1:8091/pp/` — opening the HTML file directly cannot work; the UI needs the server's origin |
| "AI offline" badge | Check the URL, model name, and key in Settings |
| Port already in use | Another copy is already running — close it, or use its window |
| Thai text looks like `à¸` in Notepad | Open the file in an editor that reads UTF-8 |

## License

[PolyForm Noncommercial License 1.0.0](LICENSE) — free to use, modify, and share for any
noncommercial purpose. Commercial use requires a separate arrangement.

Note that this is not an OSI-approved license, so GitHub will not display a standard
license badge for it. That is expected.

---

<div align="center">
<sub>PulsarPrime v1.0.2 · built for people who want the world to still be there tomorrow</sub>
</div>
