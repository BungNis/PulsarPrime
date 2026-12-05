# spec:npc/background — a person's past and how they talk (was skill /ภูมิหลัง · npc/background · pc/background)
files: Actors/<id>/identity.json › about, notes · Actors/<id>/speech.json · fields.json rows: identity.json › about notes · speech.json › lang_gender narr register base alt alt_share call

about (identity.json) — the PAST only, 2–5 sentences in the story's language, under 1600 characters:
where they come from, what shaped them, what they think of where they live; a chronic illness or lasting condition and
the languages they speak when the author gives them (the engine has no other store for those). The value REPLACES the
saved one: Read it first, keep every fact, fold the new part in.
NOT in about: what they want (goals.json) · how they are / come across (persona.json faces) · how they talk (speech.json).
notes (identity.json) — free words for anything that fits no field (a habit, a quirk); a fact in notes is not also in about.

speech.json — only the parts the author gave or that follow plainly; leave out rather than guess:
| key | value |
|---|---|
| narr | ALWAYS set: how PROSE refers to them — the author's word, else from body sex (female → "เธอ" or "นาง" in an old-world story · male → "เขา") |
| lang_gender | m · f · n · mix — the gender of their SPEECH, never assumed from the body |
| register | สุภาพ · กันเอง · หยาบ · โบราณ |
| base | {"self": pronoun for self, "end": sentence ending or "", "freq": often · sometimes · never} |
| alt + alt_share | a second mode for a mixed speaker, share 0–1 |
| call | {"older": word, "younger": word, "peer": word, "<person id>": word} — the player character is "pc", never a name |

Good: `Set(Actors/<id>/speech.json, "", {"narr": "<เธอ|นาง|เขา>", "lang_gender": "f", "register": "กันเอง", "base": {"self": "<สรรพนาม>", "end": "<คำลงท้าย>", "freq": "often"}, "call": {"pc": "<คำเรียก>"}})`
Bad: about that lists personality traits · `"call": {"<a name>": "พี่"}` (a name, not an id) · speech invented when the author said nothing
