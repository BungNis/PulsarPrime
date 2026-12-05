# spec:npc/identity — who a person of the story is / making a new person (was skill /ตัวตน · npc/identity)
file: Actors/<id>/identity.json · fields.json rows: identity.json › id name sex age race role alias short about notes home

New person: pick `<id>` = short lowercase ascii (the romanized name) that no Actors/<id>/ folder has yet
(Glob Actors/*/identity.json first) · never `pc` · write `id` = the same id inside the file.

| key | value | read by | empty = |
|---|---|---|---|
| id | the folder id (new person only) | scene.actors | the folder name |
| name | their name in the story's language — never one another card already has unless it is the same person | narrator | — |
| sex | "male" or "female" — the BODY's | stage_sex · intim | — |
| age | integer on story day 1 — ONLY when given, never invent | lifecycle · adult wall | adult |
| race | ascii id from World/races.json else "human" | races.body | human |
| role | one short line: job or place in life ("เจ้าของโรงเตี๊ยมม้าเทา") | narrator | — |
| alias | what a stranger calls them (a look or a role: "หญิงผมแดงหลังเคาน์เตอร์") | name mask | a vague word |
| short | what the prose calls them once introduced — only when named | narrator | first word of name |
| about | their PAST — see spec:npc/background | narrator card in scene | flat |
| home | a place id from World/places EXACTLY (no `place:` prefix) | scene.where (where they are when nothing moved them) | nowhere |

Rules
- The six-slot minimum for a person = name + sex + a one-line about.
- A person the author mentions in passing still gets a card when they will appear; their looks go to looks.json (spec:pc/looks — same shape).
- Never put personality (persona.json faces), wants (goals.json) or speech here.

Good: `Set(Actors/<id>/identity.json, "", {"id": "<id>", "name": "<name>", "sex": "female", "race": "human", "role": "<one line>", "home": "<place id>"})`
Bad: `"home": "place:<id>"` · `"sex": "หญิง"` · a Thai id folder `Actors/<ชื่อไทย>/`
