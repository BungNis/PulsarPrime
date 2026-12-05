# spec:world/opening — where and when the story starts + the opening scene (was skill /จุดเริ่มเรื่อง · world/opening)
file: World/opening.json {place, text, when, who} · fields.json rows: — (a world file) · readers: gate.evaluate (🔴 start) · v2_begin (turn 0)

| key | value | empty / wrong = |
|---|---|---|
| place | a place id that EXISTS: World/places/<id>/place.json with that `id` | 🔴 ▶ refuses |
| text | the opening scene, story's language | 🔴 |
| when | {"time": "HH:MM"} (24h, or a clock word the game knows like "เย็น") — no date here (the calendar holds it) | 08:00 · unreadable = 🔴 |
| who | [ids of the people the scene puts with the PC] (never "pc") | nobody placed |

Place: prefer one already on the map (Glob World/places/*/place.json). None fits → a new card first:
`Set(World/places/<id>/place.json, "", {"id": "<id>", "name": "…", "parent": <an existing place id or null>, "layer_name": "อาคาร", "about": "1–2 sentences"})`
— the smallest place the first scene happens in (a room or building, not a country).

Text
- A scene already written (in the author's message or your earlier reply) → copy it VERBATIM, every line and paragraph break.
- Else compose 3–6 sentences, past tense, THIRD person: the PC by name or he/she — NEVER "คุณ"/"you" for the PC in narration.
- Grounded in what the save holds (people, places, world book) — invent no new plot object or hook (a mysterious cargo, a secret signal, a prophecy): what the opening states becomes canon.
- End on a concrete moment and stop: never a closing question, never decide the player's action, thoughts or words.

Good: `{"place": "<place id>", "text": "<the scene, third person>", "when": {"time": "HH:MM"}, "who": ["<person id>"]}`
Bad: `"when": "02:00"` (must be an object) · `"place": "<a place NAME>"` (a name, not an id) · "คุณตื่นขึ้น…" · "คุณจะทำอย่างไร?"
