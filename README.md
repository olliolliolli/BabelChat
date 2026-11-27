# BabelChat

Real-time chat translation for **WoW: Forever**: everyone writes in their own language in the
normal game chat, and every player with BabelChat reads all messages in *their* language.

It has two parts:

- **BabelWoW** (`addon/BabelWoW`) — the in-game addon. Welcome screen with the choice of language,
  marks players who also use BabelChat, saves the chat setup (tabs, colours) for the program,
  and passes new chat lines to the program (see *How the text gets out of the game*).
- **BabelChat** (`app/`) — a Windows program: a window in the look of the game chat that sits over
  it and shows every message with its translation. Translation is done **offline on the PC**
  with a small local language model (Gemma 3 4B via llama.cpp, on the PC's video card) that writes like players do, and Argos Translate / OpenNMT models as a fallback: no online services, no keys.

## What it does and does not do

The program **only reads the screen** and its own files:

- it does **not** read or change the game's memory, inject anything, or modify game files;
- it does **not** send keys, clicks or chat messages to the game — you type in the game chat yourself;
- it has **no** keyboard hooks.

The addon uses only the normal addon API. It sends no hidden whispers; players with BabelChat
announce their language once to their guild and group with a standard addon message.

## How the text gets out of the game

Addons cannot write files or talk to programs, and the game writes its own chat log
(`/chatlog`, `Logs/WoWChatLog.txt`) to disk only when it closes the file. So the addon draws each
new chat line as a thin strip of coloured squares at the top left corner of the screen
(`addon/BabelWoW/PixelLink.lua`), and the program reads that strip (`app/pixlink.py`) and decodes
it back to text. The strip carries only chat text — the same text the game's own chat log contains.

## Improving the translation

Every translated message goes to a journal (`%APPDATA%\BabelChat\translations.jsonl`) with each
step of the translator; bad translations can be marked with a right click. Corrections (slang,
words to keep, fixes, ready translations) go to `%APPDATA%\BabelChat\dictionary.json` and are
used within seconds.

## Building

`tools/build_bc.py` builds a single `BabelChat.exe` with PyInstaller. Not in this repository:
the game's Friz Quadrata fonts (Blizzard's; copied from the game client), `names.json`
(game names from the AllTheThings database) and the translation models (downloaded on first use).

## License

Copyright (c) 2026 DarthRev1. All rights reserved. The source is public to show how it works;
using or redistributing it needs the author's permission.
