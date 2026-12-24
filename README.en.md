<div align="center">

![PulsarPrime](docs/images/01-splash.png)

# PulsarPrime

**A local-first AI roleplaying game with a real map, a real clock, and a world that keeps running when you look away.**

Runs entirely on your own machine · Bring your own AI provider · No account, no hosted backend

### [⬇ Download PulsarPrime 2.26](https://github.com/BungNis/PulsarPrime/releases/latest)

Windows (double-click the `.exe`, no Python needed) · Linux (AppImage) · or the `.py` package · plus a sample world

[ภาษาไทย](README.md) · [Changelog](CHANGELOG.md) · [Security & content notice](SECURITY.md)

</div>

> **🆕 New in 2.23** (since 2.0)
> - **A new look across the app** — a menu with a campaign banner, a campaign page with a synopsis, a reworked play screen, both AI models side by side in Settings.
> - **Maps built from the world itself** — 3D galaxy → 3D star system → 3D planet surface → regional/local map → city plan with streets and districts.
> - **Real travel, no teleporting** — going somewhere takes time by distance and vehicle.
> - **A livelier world** — rumours spread, people in the same building come to you, a passer-by can become a real character.
> - **A smarter Wingman** — asks through every topic before building, pops up choices to click, can research the web (asks first), and can tune the universe in detail.
> - **Stats that follow the story** — wounds cost HP, skills cost stamina, talking moves relationships · the narrator no longer gets stuck repeating itself.

---

## What this is

PulsarPrime is a text roleplaying game that runs on your own computer. You type what your character does,
and an AI writes the story back — nothing new so far.

What PulsarPrime tries to do differently is **make the world tell the truth.**

Most AI roleplay tools keep the whole world inside the chat, so the world only exists as far as the model can
remember — and models forget. Here the world lives in files on your disk: the map, the clock, the calendar, a card
for every character, their hunger, routines, secrets, and what they are doing while you are somewhere else.
A second AI reads every turn and writes those files; only then does the storyteller receive the result,
as **facts it cannot make up.**

So when a character says "see you in four hours" — something actually counts.
And when they say "that city is on the far side of the planet" — it is there, on the map.

![Campaign menu](docs/images/v3-menu.en.png)

## A map you can zoom from the galaxy down to a street

![3D galaxy map](docs/images/v3-map.en.png)

The map is not an illustration. It is drawn from the world data the engine holds, so the storyteller refers to
the same places you see.

- **3D galaxy** — many stars laid out in spiral arms; rotate, zoom, search a system by name · "Our ship" jumps back to where you are
- **3D star system** — star, planets, orbits, stations and the lanes between systems
- **3D planet surface** — every world looks its own, with its own minerals, climate and situation
- **Regional and local maps** — cities, routes and storms; small roads appear as you zoom in
- **City plans** — five tiers of streets, districts, lots, building types, slums, spaceports, stations and stops, population sized to the city
- **Maps held** — a character sees only as much as the maps they hold, starting with the civilian map everyone has
- **Real travel** — moving takes time by distance and vehicle, and the clock follows; no jumping between scenes

## Build with the Wingman

![Building a world with the Wingman](docs/images/v3-wingman.en.png)

The **Wingman** is an AI co-author with its own tools. Tell it what you want — a world, a city, characters, a plot —
and it writes straight into the campaign's data: places, factions, laws, money, jobs, people with looks,
personality, speech, skills and routines.

- **Talks first, builds when you say so** — every change waits on a card you confirm, and any round can be rolled back
- **Asks before it builds** — a question set across 12 topics, popped up as choices to click, or type your own answer
- **Web research** for fan fiction (Wikipedia / AniList / Fandom) — it asks every time before searching, and links its sources
- **Universe settings** — galaxy size, density, travel lanes, hub stations and more, adjustable by just talking
- **A story status panel** on the right shows what is still missing before play can start, with a button to let the Wingman fill it
- A meter at the top shows the session's token use and cost

What it builds is **the same data** the play mode reads, so it shows up on the very next turn.
📖 The **story book** shows the whole campaign as an easy long read.

## Two AI cores, not one

PulsarPrime calls the model twice per turn, for two different jobs, and you can configure each separately.

- **Narrator (primary)** — the creative one. Writes the prose you read; tuned for voice and style.
- **Auditor (secondary)** — the bookkeeper. Reads the same turn and answers structured questions:
  who moved where, how much time passed, who got hurt, which promise came due, whose relationship shifted.

The auditor's answers are written to disk and handed back to the narrator on later turns as settled fact.
That is why a campaign can run for a thousand turns without quietly contradicting itself —
**the part that remembers is not the part that improvises.**

Point both at the same provider, or split them — a strong writing model for the narrator, a cheap fast one for the auditor.

## What the world remembers

- **In-game clock and calendar** — time moves with what happens in the scene, not with the turn count · skip time, and on a long skip everyone lives their normal life up to that hour
- **Countdowns in real units** — "see you tomorrow" and "see you in four hours" are counted in different units, and both actually come due
- **Character cards** — looks, age (computed live from the clock), what they are wearing, body state, mood, where they stand
- **Stats that move with the story** — wounds cost HP and weigh on the mind, skills cost stamina by difficulty, getting along or quarrelling moves relationships
- **Body needs** — hunger, thirst, sleep and more tick on their own, and characters **look after themselves**
- **Routines and off-screen plans** — NPCs keep a schedule and short-term plans, and keep doing things while you are away
- **News** — what happens spreads as rumour, and not everyone knows the same
- **Passers-by become people** — someone the narrator invents mid-scene gets a card of their own once they matter · roll a new character who fits the world
- **A secret ledger** — who knows what, and who knows what you don't
- **Life and death** — the dead stop walking around, but can still be **talked about, missed and mourned**
- **Meaning-based memory** — only the relevant past is pulled in, with an automatic recap every 5 turns, so cost per turn stays fairly flat as the story grows
- **Branches** — fork the story into a tab and try another way, without touching the main line

While playing, the right-edge panels open **Player character · People · World** (map, clock, plot, news) at any time.
There is a per-campaign **mature content** switch that is off by default (see [SECURITY.md](SECURITY.md)).

![Campaign page](docs/images/v3-campaign.en.png)

## Download and run

Pick the file for your machine from the **[Releases](https://github.com/BungNis/PulsarPrime/releases)** page:

| File | For | How to open |
|---|---|---|
| `PulsarPrime-<version>-windows.zip` | Windows, no Python needed | Unzip, double-click `PulsarPrime.exe` |
| `PulsarPrime-<version>-python.zip` | Windows or Linux with Python 3.9+ | Unzip, double-click `PulsarPrime.py` (Linux: `python3 PulsarPrime.py`) |
| `PulsarPrime-<version>-x86_64.AppImage` | Linux | Make it executable, then double-click |

A black window opens and your browser goes to **<http://127.0.0.1:8091/pp/>** by itself.
Keep the black window open while you play — closing it stops the local server (your saves are kept).

> **Windows warns the first time you open the `.exe`**, because it is not signed with a paid certificate.
> SmartScreen shows *"Windows protected your PC"* — click **More info → Run anyway** once.
> If **Smart App Control** is on, Windows blocks unsigned programs with no way through:
> use `-python.zip` instead (install Python from the Microsoft Store or python.org, then double-click `PulsarPrime.py`).

From the source in this repo: `python PulsarPrime.py` — the libraries ship in `vendor/`, nothing to install.
Or `pip install -r requirements.txt` into your own environment.

You need an **AI key** from a provider with an OpenAI-compatible API — DeepSeek, OpenAI, OpenRouter, Groq,
or a local endpoint such as Ollama. No model ships with the app: the app is the game, the AI is your choice.

## Point it at an AI provider

![Settings](docs/images/v3-settings.en.png)

Open **Settings**, pick a provider and paste a key (the URL fills itself) for both the **Narrator** and the
**Auditor**, side by side. One key for both is fine · keep several keys in the **key store** and switch between them.

The defaults are set for DeepSeek:

```text
https://api.deepseek.com/v1/chat/completions
deepseek-v4-flash
```

Any other OpenAI-compatible provider works — just change the URL and the model name.

> **If your provider turns on reasoning ("thinking") by default, turn it off for the auditor.**
> The auditor is asked for structured answers; step-by-step thinking makes it slower without making it more accurate here.

Three themes (dark, light, cream) and a Thai/English interface, separate from the story's language.

## Share worlds and characters

| File | Contains | Where |
|---|---|---|
| `.ppcamp` — world | places, factions, laws, money, jobs, opening and cover · no characters, plot or play | the **Share** button on the menu banner or the campaign page |
| `.ppcamp` — whole campaign | the world, every character, the plot · not your play | same place |
| `.ppcard` | one character with their picture, usable in **any world** | the **Share card** button on a character card |

- **Import** a `.ppcamp` with **Import** on the menu · it always arrives as a new campaign
- **Lock the world** to keep a save point · later **Reset to the world** takes the campaign back to it
- **Bring a character in** with 📎 in the Wingman: a `.ppcard`, a SillyTavern card (`.json`/`.png`) or a picture · the Wingman proposes a home, a job and a routine that fit *this* world, and asks before creating
- Shared files never carry your API key

A sample **sci-fi space** world (`PulsarPrime-sample-world-scifi-space.ppcamp`) is on the Releases page —
a galaxy with star systems and 28 places. Import it and let the Wingman help you make your own character there.
The sample's story text is in Thai; ask the Wingman to work in English and it will.

## Project layout

```
PulsarPrime.py       launcher — starts the local server, opens the browser
web/app.py           the engine: Flask server, both AI cores, every /api/*
web/v2/              v2 systems: NPCs, stats, time, map/universe, Wingman, sharing
Prompts/             narrator and auditor prompts, split into per-section files
Config/              settings (your keys live here · git ignores them)
Database/Campaigns/  your campaigns (an empty folder in a fresh download)
ui/app/              the interface: plain HTML/CSS/JavaScript, no framework · 3D maps drawn with WebGL
vendor/              bundled libraries, so it runs without pip
```

### Two things people ask about the code

**Why is `vendor/` committed?** Because the shipped packages must run on a fresh Windows machine that has only
Python — no `pip`, no network, no build step. `requirements.txt` pins exactly what is in `vendor/`, so both routes
give the same app.

**Why is `web/app.py` one big file?** It grew that way as a single engine with a single owner, and the whole project
is meant to **copy as one folder and run.** New systems already live in `web/v2/`; the rest will follow — it is not a bug.

## Your data

Everything stays in this folder. No account, no telemetry, no server of ours.

The only thing that leaves your machine is **the story text**, sent to the AI provider **you** configured, with
**your** key · the Wingman searches the web only when you allow it · keys live in `Config/`, which git ignores.
If you share a campaign folder, remember it holds everything you wrote and everything the AI wrote back.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Double-click does nothing | `.py`: install Python 3.9+ and associate `.py` with it · AppImage: make it executable |
| Windows blocks `PulsarPrime.exe` | SmartScreen: **More info → Run anyway** · Smart App Control: use `-python.zip` |
| The page does not load | Open `http://127.0.0.1:8091/pp/` — opening the HTML file directly does not work, the UI needs the server's origin |
| "AI offline" badge | Check the key, provider and model name in Settings |
| The 3D map does not show | The browser needs WebGL · the "Old place tree" view still works |
| Port already in use | Another copy is running — close it, or use that window |
| Thai shows as `à¸` in Notepad | Open it with an editor that reads UTF-8 |

## License

[PolyForm Noncommercial License 1.0.0](LICENSE) — free to use, change and share **for noncommercial purposes.**
Commercial use needs a separate agreement.

Note: this license is not OSI-approved, so GitHub does not show a standard license badge — that is expected.

---

<div align="center">
<sub>PulsarPrime 2.26 · a personal project, for people who want the world in their story to still be there tomorrow</sub>
</div>
