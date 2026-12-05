# spec:world/lore — the world book (was skill /สมุดโลก · world/lore)
file: World/lore.json {"entries": {<id>: {topic, title, text, by, core}}} · fields.json rows: — (a world file) · reader: web/v2/lore.py (the narrator reads it as text)

One entry = one idea a narrator can use (a rule, an event, a god, a custom), self-contained: what it is, how it works
or what happened, why it matters in a scene — concrete names, numbers, places · at most ~6 sentences. Split a long
expansion into several entries. Write ONE entry per card: `Set(World/lore.json, entries.<id>, {…whole entry…})`.

| key | value |
|---|---|
| id | short lowercase ascii snake_case naming the idea (`magic_cost`, `god_sun`) · an idea already there → its id exactly |
| topic | magic · history · society · org · people · tech · culture · race · creature · legend · place · religion · other (only when none fits) |
| title | short name, story's language |
| text | the entry, story's language (an update = the whole new text: old facts that still hold + the new ones) |
| by | "author" = the author stated it · "wingman" = you proposed it |
| core | true ONLY for a rule the narrator must keep in EVERY scene (how magic works · the one fact the world turns on) — at most 3 in the whole book, and their text together under 2400 characters |

NOT here (machine files of other cards): the map, coin values, calendar, faction numbers, items, jobs, laws, powers.
World truth vs one person's belief: when the save cannot tell → Ask; a belief goes to that person's about/persona, the truth here (+ a pointer in the card).

Good: `Set(World/lore.json, entries.<snake_id>, {"topic": "legend", "title": "<title>", "text": "<the entry>", "by": "author", "core": false})`
Bad: a second id for an idea already in the book · core on a minor fact · lore written as a whole-file Set that drops other entries
