<div align="center">

![PulsarPrime](docs/images/01-splash.png)

# PulsarPrime

**A local-first AI roleplaying game with a world that keeps running when you look away.**

Runs entirely on your own machine · Bring your own AI provider · No account, no hosted backend

### [⬇ Download PulsarPrime 2.0](https://github.com/BungNis/PulsarPrime/releases/latest)

Windows (double-click the `.exe`, no Python needed) · Linux (AppImage) · or the `.py` package · plus a sample world

[ภาษาไทย](README.md) · [Changelog](CHANGELOG.md) · [Security & content notice](SECURITY.md)

</div>

> **🆕 New in 2.0**
> - **Wingman** — an AI co-author that builds the world and the cast straight into the campaign. It talks first, builds when you say so, and every change waits for you to confirm.
> - **A world that runs on its own** — everyone has needs, a routine, plans and wants of their own, and lives on when you are not in the scene.
> - **Share and import** — worlds or whole campaigns as `.ppcamp` · a character with their picture as `.ppcard`, usable in any world · SillyTavern cards too.
> - **Lock the world** to keep a save point, and reset back to it any time.
> - **Character pictures** — give a card a picture · a model that can see pictures describes the looks from it.
> - **Double-click to play** on Windows and Linux.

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

## Build it with the Wingman

![Building a world with the Wingman](docs/images/v2-wingman.en.png)

The **Wingman** is an AI co-author with its own tools. Tell it what you want — a world, a city, a cast,
a plot — and it drafts it straight into the campaign's data: places, factions, laws, money, jobs,
characters with looks, personality, speech, skills and routines. It talks first and builds only when
you say so; every change waits on a card you confirm, and any round can be rolled back.

What it builds is the *same* data Play mode reads, so it shows up in the very next turn.
The 📖 story book shows the whole campaign, and what is still missing before the story can start.

## Two AI cores, not one

PulsarPrime runs two model calls with different jobs, and you configure them separately.

- **Narrator (primary)** — the creative one. Writes the prose you read. Tuned for voice.
- **Auditor (secondary)** — the bookkeeper. Reads the same turn and answers structured
  questions: who moved where, what time passed, which promise came due, whose mood changed,
  what the world should now remember.

The Auditor's answers are written to disk and fed back to the Narrator on later turns as
established fact. This split is why a campaign can run for thousands of turns without the
story quietly contradicting itself: the part that remembers is not the part that improvises.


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

![The Play screen and its tools](docs/images/v2-play.en.png)

Alongside these: an optional **Story calendar**, a **Showrunner** that plans longer arcs,
**Web lookup** for fanfic settings (Fandom / AniList / Wikipedia), a **Check** panel for
inspecting what the engine believes, and a **Mature content** toggle that is off by default
(see [SECURITY.md](SECURITY.md)).

## Download and run

Pick the file for your computer from the **[Releases](https://github.com/BungNis/PulsarPrime/releases)** page:

| File | For | How |
|---|---|---|
| `PulsarPrime-<version>-windows.zip` | Windows, no Python needed | Extract, double-click `PulsarPrime.exe` |
| `PulsarPrime-<version>-python.zip` | Windows or Linux with Python 3.9+ | Extract, double-click `PulsarPrime.py` (Linux: `python3 PulsarPrime.py`) |
| `PulsarPrime-<version>-x86_64.AppImage` | Linux | Allow it to run as a program, then double-click |

A console window opens and your browser shows **<http://127.0.0.1:8091/pp/>**. Keep the window
open while you play — closing it stops the local server. Your saves are not affected.

![The campaign menu](docs/images/v2-menu.en.png)

> **Windows warns the first time you open the `.exe`.** It has no paid code-signing certificate, so
> SmartScreen says *"Windows protected your PC"* — click **More info → Run anyway**, once.
> If **Smart App Control** is on, Windows blocks unsigned programs with no way through: use the
> `-python.zip` instead (install Python from the Microsoft Store or python.org, then double-click
> `PulsarPrime.py`).

From source (this repository): `python PulsarPrime.py` — the libraries ship in `vendor/`, so there is
no install step. Or `pip install -r requirements.txt` into your own environment.

You need an **API key** for any OpenAI-compatible provider — DeepSeek, OpenAI, OpenRouter, Groq, or
a local endpoint such as Ollama. There is no bundled model: the app is the game; the AI is yours to choose.

## Share worlds and characters

![The share page](docs/images/v2-share.en.png)

| File | What it carries | Where |
|---|---|---|
| `.ppcamp` — a world | places, factions, laws, money, jobs, the opening and the cover · no characters, no plot, no play | the campaign's **Share** page |
| `.ppcamp` — a whole campaign | the world, every character, the plot · without your play | the campaign's **Share** page |
| `.ppcard` | one character and their picture, usable in **any** world (home, job, routine, items and relations stay behind) | **Share card** on a character card |

- **Import** a `.ppcamp` from **Create → Import a world**: keep the Wingman chat that built it, or take
  only the data and start the chat fresh. It always lands as a new campaign.
- **Lock the world** (Wingman, world room) to keep a save point. Later, **Reset to the world** (menu ⋮)
  takes the campaign back to that point — no characters, no plot, no play.
- **Bring a character in** with 📎 in the Wingman: a `.ppcard`, a SillyTavern card (`.json`/`.png`), or a
  picture. The Wingman proposes a home, a job and a routine that fit *this* world, and asks before it builds.
- A model that can **see pictures** (some on OpenRouter) describes the looks from an image you attach;
  if yours cannot, the app tells you and asks you to describe them instead.
- A shared file never carries your API key.

A sample world, `PulsarPrime-sample-world-scifi-space.ppcamp`, is on the Releases page — import it
and build your own characters in it.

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

![Themes and interface language](docs/images/v2-settings.en.png)

Three themes (dark, light, cream) and an EN/TH interface, independent of story language.

## Project layout

```
PulsarPrime.py       launcher — starts the local server and opens the browser
web/app.py           the engine: Flask server, both AI cores, all /api/* endpoints
Prompts/             prompts for the Narrator and Auditor, split into part files
Config/              settings and model calibration (your keys live here, ignored by git)
Database/Campaigns/  your campaigns (empty in a fresh copy)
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
| Double-clicking does nothing | `.py`: install Python 3.9+ and associate `.py` files with it · AppImage: allow it to run as a program |
| Windows blocks `PulsarPrime.exe` | SmartScreen: **More info → Run anyway** · Smart App Control: use the `-python.zip` |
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
