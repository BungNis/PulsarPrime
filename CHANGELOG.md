# Changelog

All notable changes to PulsarPrime. Written for players, not for the compiler.

---

## 2.23 — 2026-12-21

Two weeks after 2.0. The world got a map you can zoom from the galaxy down to a street, the app got a new look,
and the numbers on the character cards now move with the story.

### A new look
- **Menu** — a banner for the selected campaign with Play, Wingman, Details and Share; grid or list view; search.
- **Campaign page** — cover, title and your own synopsis up top; world and main character side by side.
- **Play screen** — clock, date and place in one bar that wraps when space runs out; Player character / People / World
  panels on the right edge, with a clear way into the map.
- **Settings** — Narrator and Auditor side by side, a key store, the URL filled in from the provider.
- **Wingman** — a story status panel that says what is missing and lets the Wingman fill it; a cleaner story book.
- Opening a campaign no longer waits on counting save files.

### Maps
- 3D galaxy, 3D star systems and 3D planet surfaces (minerals, climate, situations), drawn from the world data.
- Regional and local maps with routes and storms; roads appear as you zoom in.
- City plans: five tiers of streets, districts, lots, building types, slums, transport (spaceport, station, stops)
  and population sized to the city.
- Maps held: a character sees only as much as the maps they hold.
- Travel takes real time by distance and vehicle instead of jumping between places.

### A livelier world
- News and rumour spread, and people know different things.
- People in the same building may come to you on their own.
- A passer-by the narrator invents gets a real card once they matter; roll a new character who fits the world.
- Long time-skips play out as ordinary life, sleep included.

### The Wingman
- Asks through 12 topics before building, as pop-up choices you click or answer in your own words.
- Talks first and confirms before writing, the way a careful co-author would.
- Can research the web for fan fiction (asks every time, links its sources).
- Can tune the universe: galaxy size, density, travel lanes, hub stations and more.
- Session meter for tokens and cost; a thinking switch.

### Play
- Wounds cost HP and weigh on the mind; skills cost stamina by difficulty; relationships move from how people talk.
- Enemies without a card are still tracked.
- Automatic recap every 5 turns; the AI estimates how long an action takes.
- Clothing state (off, pulled up, back on) is tracked.
- Sound effects in the prose are kept to a sensible amount, and a guard stops the narrator if it starts repeating itself.

---

## 2.0 — 2026-12-05

A new engine underneath (v2) and a new way to build: the Wingman. This is the first public release of it.

### Build with the Wingman
- An AI co-author with its own tools writes the world and the cast straight into the campaign's data —
  places, factions, laws, money, jobs, people with looks, personality, speech, skills and routines.
- Talk first, build when you say so: every change waits on a card you confirm, and any round can be rolled back.
- The 📖 story book shows the whole campaign and what is still missing before the story can start.

### A world that runs on its own
- Every person has needs, a routine, plans and wants of their own, and lives on when you are not there.
- Time, places and who is where are kept by the machine, not by the model's memory.

### Share and import
- Share a **world** (no characters, plot or play) or a **whole campaign** (without your play) as `.ppcamp`,
  with or without the Wingman chat that built it. Import it as a new campaign.
- **Lock the world** to keep a save point; **Reset to the world** goes back to it.
- Share one character as a `.ppcard` with their picture, usable in any world. Bring it into another world with
  📎 — the Wingman proposes a home, a job and a routine that fit, and asks first.
- Characters can have a picture. A model that can see pictures describes the looks from one you attach;
  one that cannot asks you to describe them.

### Double-click to play
- **Windows**: `PulsarPrime.exe`, no Python needed · **Windows / Linux**: the `.py` package · **Linux**: an AppImage.
- The starter campaigns are gone from the download; a sample world (`.ppcamp`) is on the Releases page instead.

---

## 1.0.2 — 2026-09-06

The first release since 1.0.1 (2026-08-31). Everything below is about the world holding
together for longer, and about each turn costing less to play.

### Time actually means something now

- **Deadlines below one day.** "Meet me in four hours" used to round to nothing, because
  every countdown in the engine was measured in whole days. Deadlines are now tracked in
  minutes underneath while still reading as days where days are what matter — so both
  "tomorrow" and "in four hours" come due at the right moment.
- **Skipping months no longer freezes the clock.** A narration that covered seven months
  used to advance the clock by thirty minutes. Time skips are now judged against what the
  scene says happened, not against the turn counter.
- **Countdown accuracy pass.** Nine separate causes of drift between what a character
  promised and what the engine was counting were found and closed.
- **Off-screen plans follow the clock.** NPCs who are elsewhere now advance their plans as
  in-world time passes, instead of waiting for you to walk back into the room.

### Characters behave like people who exist

- **Life and death.** Characters who have died no longer get schedules written for them,
  no longer get pulled into scenes, and no longer show up on the roster as standing in a
  room. They can still be remembered, mourned, and talked about — which was the point.
- **A secrets registry.** What a character knows, and what they know that you don't, is now
  recorded on the character rather than re-derived by re-reading the whole history.
- **The player character can no longer leak into the NPC roster,** and characters who are
  born mid-story get a proper card of their own with a "new" badge on screen.
- **Author-set stats now survive "reset play".** Values you set by hand used to snap back
  to 50 when a campaign was reset, because relationships were never part of the saved
  baseline. They are now.

### On screen

- **Rebuilt right-hand drawer** — the character card went from 16 rows to 12, and a new
  clock tab collects the in-game time, the calendar, and every running countdown in one
  place.
- **The story panel's seven toolbar buttons collapsed into three,** opening one lane at a
  time instead of competing for the same strip of screen.

### Mature mode

- Moans and vocal reactions are now tied to the character's actual state rather than fired
  at random, roughly tripling how often they land where they belong. (Mature content
  remains off by default — see SECURITY.md.)

### Cost

- **About 23% less per turn in steady state, without dropping a single fact.**
  The worldbook was being re-ordered by scene relevance every turn. Measured across all
  campaigns, that ranking had never once actually dropped an entry — it only shuffled the
  lines, which destroyed the provider's prompt cache and made you pay full price for
  identical content. It now uses a stable order while everything fits, and only ranks by
  scene when there is genuinely not enough room.
- The Auditor's prompt was also putting its most-changing content first; the stable part is
  now first and large enough to actually be cached.
- Nine fields the model was filling in that no code ever read were removed from its
  response schema.

### Packaging

- `requirements.txt` now pins exact versions, matched to the bundled `vendor/` copies.
- Repository documentation rewritten from scratch: new README (English and Thai), this
  changelog, and a security and content notice.

---

## 1.0.1 — 2026-08-31

- First full Windows package: runs by double-click, with no executable file anywhere in the
  archive (Windows Smart App Control judges `.bat` the same way it judges `.exe`).
- The same package turned out to run unmodified on Linux, so the rules written for Windows
  bought cross-platform packaging for free.
- Fixed a crash on startup when the port was already taken.

---

<div dir="ltr">

# บันทึกการเปลี่ยนแปลง (ไทย)

## 1.0.2 — 6 กันยายน 2026

รุ่นแรกนับจาก 1.0.1 (31 สิงหาคม 2026) · ทั้งหมดข้างล่างนี้ว่าด้วยสองเรื่อง —
โลกในเกมอยู่ตัวได้นานขึ้น และแต่ละเทิร์นถูกลง

### เวลามีความหมายจริง ๆ แล้ว

- **เคาน์ดาวน์ที่เล็กกว่าหนึ่งวัน** — "อีกสี่ชั่วโมงเจอกัน" เคยปัดทิ้งทั้งหมด
  เพราะทั้งเครื่องนับเป็นวันเต็มอย่างเดียว ตอนนี้นับเป็นนาทีอยู่ข้างใต้
  แต่ยังอ่านเป็นวันในที่ที่วันคือหน่วยที่สำคัญ ⇒ ทั้ง "พรุ่งนี้" และ "อีกสี่ชั่วโมง" ถึงกำหนดตรงเวลา
- **ข้ามเวลาเป็นเดือนแล้วนาฬิกาไม่ค้างอีก** — บทที่เล่าข้ามไปเจ็ดเดือนเคยทำให้นาฬิกาเดินแค่ 30 นาที
- **ไล่ความแม่นของเคาน์ดาวน์ทั้งระบบ** — เจอและปิดต้นเหตุ 9 จุดที่ทำให้สิ่งที่ตัวละครสัญญาไว้
  ไม่ตรงกับสิ่งที่เครื่องนับ
- **แผนของคนนอกฉากเดินตามเวลาแล้ว** — NPC ที่อยู่ที่อื่นเดินแผนของตัวเองตามเวลาในโลก
  ไม่ใช่รอจนคุณเดินกลับเข้าห้อง

### ตัวละครทำตัวเหมือนคนที่มีตัวตนจริง

- **ความเป็นและความตาย** — คนที่ตายแล้วจะไม่ถูกเขียนตารางชีวิตให้ ไม่ถูกพาเข้าฉาก
  และไม่ขึ้นในรายชื่อว่ากำลังยืนอยู่ในห้องไหน · แต่ยัง**ถูกจดจำ ไว้อาลัย และพูดถึงได้** ซึ่งคือประเด็นทั้งหมด
- **ทะเบียนความลับ** — ใครรู้อะไร และรู้อะไรที่คุณไม่รู้ ถูกบันทึกไว้ที่ตัวคน
  แทนที่จะย้อนอ่านประวัติทั้งเรื่องใหม่ทุกครั้ง
- **ตัวละครของผู้เล่นหลุดไปอยู่ในกอง NPC ไม่ได้อีกแล้ว** และตัวละครที่เกิดกลางเรื่อง
  ได้การ์ดของตัวเองพร้อมป้าย "ใหม่" บนหน้าจอ
- **ค่าที่ผู้เขียนตั้งเอง รอด "รีเซ็ตการเล่น" แล้ว** — เดิมค่าจะเด้งกลับไป 50
  เพราะค่าความสัมพันธ์ไม่เคยถูกเก็บเป็นค่าตั้งต้น ตอนนี้เก็บแล้ว

### บนหน้าจอ

- **จัดแถบขวาใหม่** — การ์ดตัวละครจาก 16 แถวเหลือ 12
  และมีแท็บนาฬิกาใหม่ที่รวมเวลาในเกม ปฏิทิน และเคาน์ดาวน์ทุกตัวไว้ที่เดียว
- **ปุ่มเจ็ดปุ่มบนแถบเรื่องยุบเหลือสาม** กางทีละลู่ แทนที่จะแย่งพื้นที่เดียวกัน

### โหมดผู้ใหญ่

- เสียงและปฏิกิริยาผูกกับสถานะจริงของตัวละคร แทนที่จะสุ่มยิง ทำให้ลงถูกที่ราวสามเท่าของเดิม
  (เนื้อหาผู้ใหญ่ยังปิดไว้เป็นค่าเริ่มต้น — อ่าน SECURITY.md)

### ค่าใช้จ่าย

- **ถูกลงราว 23% ต่อเทิร์นในช่วงคงตัว โดยไม่ตัดข้อมูลสักตัว**
  เดิมสมุดโลกถูกจัดลำดับใหม่ตามความเกี่ยวข้องกับฉากทุกเทิร์น · วัดทั้งเครื่องแล้วพบว่า
  การจัดลำดับนั้น**ไม่เคยตัดรายการไหนออกเลยสักครั้ง** มันแค่สลับลำดับบรรทัด
  ซึ่งทำให้แคชของผู้ให้บริการตายทั้งก้อน = จ่ายเต็มราคาให้เนื้อหาชุดเดิมเป๊ะ
  ตอนนี้ใช้ลำดับคงที่ตราบที่ยังใส่ได้หมด และจัดตามฉากเฉพาะตอนที่ที่ไม่พอจริง ๆ
- พรอมต์ของผู้ตรวจก็เคยเอาของที่เปลี่ยนบ่อยไว้หน้าสุด ตอนนี้ของที่นิ่งอยู่หน้าและใหญ่พอจะถูกแคชจริง
- ถอด 9 ช่องที่โมเดลกรอกให้ทุกเทิร์นแต่ไม่มีโค้ดไหนอ่านออกจากสคีมา

### การแพ็ก

- `requirements.txt` ปักเวอร์ชั่นตรงกับ `vendor/` ที่แถมมา
- เขียนเอกสารของ repo ใหม่ทั้งชุด: README (อังกฤษ+ไทย) บันทึกนี้ และหน้าความปลอดภัย/คำเตือนเนื้อหา

## 1.0.1 — 31 สิงหาคม 2026

- แพ็ก Windows ตัวเต็มรุ่นแรก ดับเบิลคลิกเล่นได้ โดย**ไม่มีไฟล์รันได้อยู่ในแพ็กเลยสักไฟล์**
  (Smart App Control ของ Windows ตัดสิน `.bat` แบบเดียวกับ `.exe`)
- กฎที่เขียนเพื่อ Windows ทำให้แพ็กเดียวกันรันบน Linux ได้ด้วยโดยไม่ต้องแก้อะไร
- แก้บั๊กหน้าต่างปิดหนีตอนพอร์ตถูกใช้อยู่

</div>
