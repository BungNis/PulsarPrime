# spec:pc/identity — who the player character is (was skill /ตัวตน · pc/identity)
file: Actors/pc/identity.json · fields.json rows: identity.json › name sex age race role alias short about notes home

| key | value | read by | empty = |
|---|---|---|---|
| name | their name in the story's language | narrator · start gate 🔴 | ▶ refuses |
| sex | "male" or "female" — the BODY's (how they talk is speech.json) | looks.stage_sex · intim | male |
| age | integer years on story day 1 — ONLY when the author gives it, never invent | lifecycle · adult wall | "ไม่ระบุ" · adult content closed until a number is given |
| race | ascii id: one of the world's races (World/races.json) else "human" | races.body | walks as human |
| role | one short line of what they do in the world | narrator card | — |
| alias | what a stranger who does not know the name calls them | name mask | — |
| short | what the PROSE calls them once introduced (first name · nickname · rank) — only when named | narrator | first word of name |
| about | their PAST, 2–5 sentences (see spec:npc/background — same rules) | narrator card every turn | flat |
| home | a place id from World/places EXACTLY (`<id>`, never `place:<id>`) | scene.where | the opening place |

Rules
- Set key by key (`Set(Actors/pc/identity.json, name, "<name>")`) or the whole new file as one object — schema is added for you.
- Never blank a field the author did not mention; never put looks, speech or wants here.
- What they want → Actors/pc/goals.json · how they are → persona.json faces · how they talk → speech.json.

Good: `{"name": "<the name the author gave>", "sex": "male", "age": <int, only if given>, "race": "human", "role": "<one line>"}`
Bad: `"sex": "ชาย"` · `"age": "ยี่สิบเจ็ด"` · `"race": "มนุษย์"` (ascii id) · `"home": "place:<id>"`
