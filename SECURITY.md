# Security, privacy, and content notice

## Where your data lives

PulsarPrime is local-first. There is no account system, no telemetry, and no server
operated by this project. Everything — settings, campaigns, characters, every turn you have
ever played — is a file inside the app's own folder.

| What | Where | Leaves your machine? |
|---|---|---|
| API keys | `Config/Keys/`, `Config/Settings.json` | **No.** Excluded from git. |
| Campaign saves, turn logs | `Database/Campaigns/` | **No.** |
| The text of your story | sent to the AI provider you configured | **Yes — this is the one thing that does.** |

The engine sends prompts to whichever OpenAI-compatible endpoint you set in Settings, using
your key. What that provider does with the text is governed by *their* policy, not ours.
If that matters for what you write, point the app at a local endpoint such as Ollama; the
app works the same way.

## If you share a campaign folder

A campaign folder contains the complete history of that story — everything you wrote and
everything the AI wrote back, including anything you would rather not hand to someone else.
Look before you zip.

## Reporting a vulnerability

Please open a **private security advisory** on this repository
(Security → Report a vulnerability) rather than a public issue. Include what you did, what
happened, and what you expected. A first reply should be expected within a few days; this
is a one-person project, so please allow reasonable time before any public disclosure.

Things worth reporting: anything that would let a campaign file, prompt, or web-lookup
result cause the app to write outside its own folder, execute code, or transmit data to a
destination the user did not configure.

Things that are known and not vulnerabilities: the local server binds to `127.0.0.1` with
no authentication by design (anyone already on your machine as your user can read the save
files directly anyway), and campaign data is stored as plain files with no encryption.

## Mature content

PulsarPrime includes an optional mature-content mode. It is **off by default** and must be
turned on deliberately, per session, from the Play screen.

- It is intended for **adults writing adult fiction about fictional adults.**
- All content is generated locally by the AI provider *you* chose and is subject to that
  provider's own usage policies — which may refuse, and which you agreed to when you got
  your key.
- Nothing is uploaded, shared, or published by this app.

If you are setting this up for someone else, or on a shared machine, leave the toggle off.

## A note on the bundled dependencies

`vendor/` contains pinned copies of Flask, Requests, and their dependencies so the packaged
release runs with no install step. They are unmodified upstream releases, and the versions
are listed in `requirements.txt`. Because they are vendored, they do **not** update when you
update your system Python packages — if a security release lands upstream, this repository
needs to ship a new version to pass it on.
