# spec:pc/looks — how a person looks (was skill /รูปพรรณ · pc/looks · the NPC room uses the same file shape)
file: Actors/<id>/looks.json (pc or any person) · fields.json rows: looks.json › height_cm skin hair eyes face beard signature build muscle note

| key | value | read by | empty = |
|---|---|---|---|
| height_cm | integer (cm) | looks.py → the race's word | — |
| skin | a few words | narrator | — |
| hair | OBJECT {color, cm: integer length, texture: ตรง·สลวย·หยักศก·หยิก·หยิกฟู·ยุ่ง, style} | narrator · dress | — |
| eyes | OBJECT {"l": {"color": "เทา"}, "r": {"color": "เทา"}} — same unless said | narrator | — |
| face | one short line | narrator | — |
| beard | words, only a body that has one | narrator | — |
| signature | LIST of 1–3 short phrases a stranger notices first, most striking first | name mask · narrator | — |
| build | ONE word: ผอมแห้ง · ผอม · สมส่วน · ท้วม · อ้วน | heft (weight) | สมส่วน |
| muscle | ONE word: กล้ามลีบ · ไร้กล้าม · ปกติ · มีกล้าม · กำยำ | heft (strength) | ปกติ |
| note | free words | narrator | — |

Rules
- Words in the story's language. A measured value stays a number.
- build/muscle only when said or plainly implied ("อ้วนพุ่งยื่น" → ท้วม/อ้วน · "แข็งแรงสมส่วน" → สมส่วน + มีกล้าม).
- NOT here: clothes (wardrobe/items) · scars (body/marks).
- The gate's "basic looks" = height_cm + one of hair/eyes/skin.

Good: `{"height_cm": <int>, "build": "<one list word>", "hair": {"color": "<…>", "cm": <int>, "texture": "<one list word>", "style": "<…>"}, "eyes": {"l": {"color": "<…>"}, "r": {"color": "<…>"}}, "signature": ["<…>", "<…>"]}`
Bad: `"hair": "<words>"` (string) · `"eyes": "<words>"` · `"signature": "<words>"` (not a list) · `"build": "slim"` (not a list word)
