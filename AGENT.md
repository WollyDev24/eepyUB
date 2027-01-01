# AGENT.md — eepyUB

Guide for AI agents and contributors working on **eepyUB** (`UserBotTG`).

## Project Overview

**eepyUB** is a personal Telegram userbot written in Python 3 using:
- `kurigram[fast]` (modern Pyrogram 2.x fork, with `kuricrypt` + `uvloop`)
- `python-dotenv` (`.env` loading)
- `pillow` (image processing for `.kang`)

Optional plugins live in a separate repo: [`WollyDev24/eepyUB-plugins`](https://github.com/WollyDev24/eepyUB-plugins).

Deployed as a persistent `systemd --user` service (`tg-userbot.service`) using `$REMOTE_HOST` (configured in `.env` or environment).

## Architecture & Layout

```text
eepyUB/
├── bot.py                # Entry point, config, secret chmod, plugin loader
├── plugins/
│   ├── __init__.py       # Re-exports registry API
│   ├── registry.py       # @command, @on_event, get_commands(), register_all()
│   ├── inline.py         # Optional helper bot (@inline_query, @callback_query, send_inline)
│   ├── about.py          # .about — eepyUB info & Kurigram version
│   ├── help.py           # .help — paginated help menu (buttons + .p/.n)
│   ├── host.py           # .host — shows host machine and system stats
│   ├── id.py             # .id / .whois
│   ├── kang.py           # .kang — sticker/image stealer & pack manager
│   ├── logs.py           # .logs — journalctl tail
│   ├── ping.py           # .ping — measures round-trip edit latency
│   ├── plugins_mgr.py    # .plugins / .load / .reload / .unload — plugin manager & hot-swap
│   ├── save.py           # .save / .quote
│   ├── sh.py             # .sh — shell runner
│   ├── translate.py      # .tr — translator
│   └── wiki.py           # .wiki / .dict — Wikipedia & Urban Dictionary
├── requirements.txt      # Python dependencies
├── .env.example          # Template for TG_API_ID, TG_API_HASH, TG_HELPER_BOT_TOKEN, REMOTE_HOST
├── .gitignore            # Excludes secrets, state files, optional plugins
├── deploy.sh             # Rsyncs code to server, updates deps if changed, restarts service
├── manage.sh             # Manage tg-userbot.service locally or over SSH
├── README.md             # User documentation
└── AGENT.md              # This file
```

- **`bot.py`**: Loads `.env` from `BASE_DIR`, validates `TG_API_ID` (int) and `TG_API_HASH`, enforces `0600` permissions on `.env` and `*.session*` before and after login, initializes Kurigram `Client("my_userbot_kuri", ..., parse_mode=enums.ParseMode.MARKDOWN)` inside `asyncio.run(main())`, auto-discovers non-underscore modules in `plugins/` (excluding `registry` and `inline`), optionally starts `helper_bot_kuri` if `TG_HELPER_BOT_TOKEN` is set, and runs `await idle()`.
- **`plugins/registry.py`**: Holds `_COMMANDS` dict, `_EXTRA_HANDLERS` list, and `CommandInfo` dataclass. Exposes `@command(name, pattern, usage, description)`, `@on_event(filter)`, `get_commands()`, and `register_all(client)`.
- **`plugins/inline.py`**: Optional inline helper bot support (locked to owner user ID). Exposes `@inline_query(pattern)`, `@callback_query(pattern)`, `is_helper_enabled()`, and `send_inline(client, chat_id, query, reply_to=None)`.
- **`deploy.sh`**: Syncs code via `rsync -avz` (without `--delete`, so server-installed optional plugins are preserved) to `$REMOTE_HOST:$REMOTE_DIR`.

## How to Add a Plugin

Create a new file `plugins/<name>.py` using Kurigram (`pyrogram` namespace) and `@command`:

```python
from pyrogram import Client, enums
from pyrogram.types import LinkPreviewOptions, Message

from .registry import command


@command(
    name="hello",
    pattern=r"^\.\s*hello$",
    usage=".hello",
    description="Reply with a greeting.",
)
async def hello_handler(client: Client, message: Message) -> None:
    await message.edit_text(
        "<b>Hello!</b>",
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
```

## Critical Rules & Gotchas

1. **Single session instance only**: Never run the local bot and the server service at the same time with the same `.session` file.
2. **Protect secrets**: Never commit, print, sync, or overwrite `.env`, `*.session*`, or `credentials.json`. Keep `chmod 600` on `.env` and `*.session*`.
3. **Kurigram (Pyrogram 2.x) conventions**:
   - Handlers take `(client: Client, message: Message)` (NOT Telethon's `(event)`).
   - Regex capture groups are on `message.matches[0]` (and `query.matches[0]` / `cb.matches[0]`).
   - Disable link previews with `link_preview_options=LinkPreviewOptions(is_disabled=True)`.
   - Inline keyboard buttons use `InlineKeyboardMarkup([[InlineKeyboardButton(...)]])` and `reply_markup=`.
   - `parse_mode` uses `enums.ParseMode.HTML` / `enums.ParseMode.MARKDOWN` / `enums.ParseMode.DISABLED`.
4. **Remote shell compatibility**: Pipe multi-line SSH commands into `bash -s`.
5. **Fresh server `.venv`**: Never copy the laptop's `.venv/` to the server.

## Verification & Deployment Workflow

```bash
# 1. Syntax check
.venv/bin/python -m py_compile bot.py plugins/*.py
bash -n deploy.sh manage.sh

# 2. Dry plugin discovery check (uses in_memory=True, creates no .session file)
.venv/bin/python -c "
import asyncio, bot, plugins
from pyrogram import Client, enums
bot.load_plugins()
print([c.name for c in plugins.get_commands()])
async def check():
    app = Client('dry', api_id=12345, api_hash='0'*32, in_memory=True, parse_mode=enums.ParseMode.MARKDOWN)
    plugins.register_all(app)
asyncio.run(check())
"

# 3. Deploy to server and inspect logs
./deploy.sh
./manage.sh logs 20
```
