PulsarPrime — AI roleplay (free, every feature · bring your own API key)
========================================================================

■ Pick the file for your computer (from the Releases page)

  Windows without Python   → PulsarPrime-<version>-windows.zip
      Extract it, then double-click PulsarPrime.exe

  Windows / Linux with Python 3.9+ → PulsarPrime-<version>-python.zip
      Extract it, then double-click PulsarPrime.py
      (Linux: if double-click does not run it, open a terminal in the folder and type  python3 PulsarPrime.py)

  Linux                    → PulsarPrime-<version>-x86_64.AppImage
      Right-click > Properties > Permissions > tick "Allow executing file as program", then double-click
      (or  chmod +x PulsarPrime-*.AppImage  and run it) · your data is kept in a PulsarPrime-data folder beside the file

  A black window opens and your browser shows the game (http://127.0.0.1:8091/pp/).
  Keep the black window open while you play — closing it stops the game (saves are kept).

■ Windows warns the first time you open the .exe

  The .exe has no paid code-signing certificate, so Windows says "Windows protected your PC".
  Click "More info", then "Run anyway" — only once.
  If Smart App Control is on, Windows blocks the .exe with no way through
  → use the -python.zip instead: install Python (Microsoft Store or python.org) and double-click PulsarPrime.py

■ First run

  1. Menu > Settings > enter the URL, your API key and a model name (DeepSeek, OpenRouter, …).
     The key stays on your computer (Config/Settings.json) and goes only to the AI provider you chose.
  2. "Create" builds a world with the Wingman, or "Import" opens a .ppcamp someone shared.
  3. A model that can see pictures (some on OpenRouter) reads the looks from a picture you attach to the Wingman —
     if yours cannot, the app tells you and asks you to describe the looks instead.

■ Share / import

  .ppcamp  = a world (no characters) or a whole campaign (without your play) — the campaign's "Share" button
  .ppcard  = one character + picture, usable in any world — "Share card" on a character card · import with 📎 in the Wingman
  SillyTavern cards (.json / .png) import with 📎 too.
  A shared file never carries your API key.

■ Moving / updating

  All saves are in Database/Campaigns · your key is in Config/Settings.json.
  To update: extract the new version into a new folder, then copy Database/Campaigns and Config/Settings.json over from the old one.
