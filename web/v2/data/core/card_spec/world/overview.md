# spec:world/overview — the story's basics (was skill /ภาพรวม · world/overview)
file: Meta.json (+ World/rules/world.json for pace) · fields.json rows: — (a world file, not an actor card)

| key | value | read by | empty = |
|---|---|---|---|
| narration_lang | "Thai" or "English" EXACTLY (not th/en/ไทย) | the narrator's language · start gate 🔴 | ▶ refuses |
| narration_lang_set | true — write it together with narration_lang | marks "answered" | asked again |
| genre | 2–6 words, screen language ("แฟนตาซีผจญภัยระดับต่ำ") | narrator card | plays, flatter |
| tone | 2–6 words ("หม่นแต่มีหวัง") | narrator card | plays |
| era | 2–6 words naming period + tech level ("ปลายยุคกลาง ยังไม่มีดินปืน") | narrator card | plays |
| World/rules/world.json › pace | "calm" · "mid" · "hot" (off-screen activity · unsure = mid) | gate.pace | mid |
| mature | true / false — ONLY on the author's explicit word | intim.mature | off |

Rules
- `campaign_type` (oc/fanfic) is NOT the genre — never write it.
- Fill what the author said; a value already there that the message does not change stays as it is.
- mature: dark, violent or romantic themes are never a request for it. Turning it on is a big card (confirmed alone).
- A contradiction by the author themself (medieval + smartphones) → Ask with 2–3 options, first = your pick.

Good: `Set(Meta.json, narration_lang, "Thai")` + `Set(Meta.json, narration_lang_set, true)` + `Set(Meta.json, genre, "<แนวตามคำผู้เขียน>")`
Bad: `narration_lang: "th"` (the game reads Thai/English) · `campaign_type: "ไซไฟ"` · `genre: "unknown"`
