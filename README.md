# 💫 eepyUB

A modular personal Telegram userbot built with [Kurigram](https://github.com/kurigram-org/kurigram) (modern Pyrogram 2.x fork), featuring live plugin hot-swapping and optional inline helper bot menus.

**[Website](https://wolly.is-a.dev/eepyub/)** · **[Wiki](https://wolly.is-a.dev/eepyub/wiki)** · **[Optional Plugins](https://github.com/WollyDev24/eepyUB-plugins)**

> Optional plugins (`.afk`, `.ai`, `.moon`/`.port`, `.plugin`, `.np`, fun actions, animations) live in **[WollyDev24/eepyUB-plugins](https://github.com/WollyDev24/eepyUB-plugins)** and can be installed live with `.load <name>`.

## Core Commands

| Command | Description |
| --- | --- |
| `.about` | Show eepyUB info, uptime, command count, Kurigram & Python versions |
| `.help [page\|query]` | Paginated help menu (with clickable inline buttons + `.p`/`.n` fallback) |
| `.host` | Show host OS, kernel, uptime, load average, and memory usage |
| `.id` / `.whois [target]` | Show chat/user/message IDs and account/chat info |
| `.kang [emoji\|pack\|help]` | Steal stickers/images into your pack and manage packs |
| `.load <name>` | Hot-load a plugin live (auto-fetches from `eepyUB-plugins` if missing) |
| `.logs [lines]` | Show recent `tg-userbot.service` journal logs |
| `.ping` | Check round-trip edit latency |
| `.plugins` | Interactive inline plugin manager (enable, disable, delete, restart) |
| `.reload <name>` | Hot-reload a local plugin from disk without restarting |
| `.save` / `.quote` | Forward or copy replied message to Saved Messages |
| `.sh <cmd>` | Run a shell command on the host |
| `.tr [lang] <text>` | Translate text or a replied message |
| `.unload <name>` | Hot-unload a plugin live without restarting |
| `.wiki <query>` / `.dict <term>` | Wikipedia summary & Urban Dictionary lookup |

## Setup

```bash
git clone https://github.com/WollyDev24/eepyUB.git
cd eepyUB
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env
chmod 600 .env
# Fill in TG_API_ID and TG_API_HASH from https://my.telegram.org
# Optional: TG_HELPER_BOT_TOKEN from @BotFather (enable /setinline)
# Optional: REMOTE_HOST=user@your-server for deploy.sh / manage.sh

.venv/bin/python bot.py
```

## Optional Plugins

Install any plugin from **[WollyDev24/eepyUB-plugins](https://github.com/WollyDev24/eepyUB-plugins)** straight from Telegram — **no restart needed**:

```text
.load listenbrainz
.load moon
.load fun
```

To remove or update one live, use `.unload <name>` or `.reload <name>`. You can also copy `.py` files into `plugins/` manually.

## Writing a Plugin

Create `plugins/<name>.py` using `@command` (and optionally `@on_event` for passive listeners, which run in dispatcher group `1` so they never interfere with commands):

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

Load it immediately with `.load hello`! See [AGENT.md](AGENT.md) for full conventions.

## Systemd User Service

Create `~/.config/systemd/user/tg-userbot.service`:

```ini
[Unit]
Description=eepyUB — Personal Telegram Userbot (Kurigram)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/UserBotTG
EnvironmentFile=%h/UserBotTG/.env
ExecStart=%h/UserBotTG/.venv/bin/python %h/UserBotTG/bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

Then enable and start it:

```bash
systemctl --user daemon-reload
systemctl --user enable --now tg-userbot.service
```

Use `./manage.sh` (`status`, `start`, `stop`, `restart`, `logs`, `follow`, `deploy`, `pull`, `plugins`) to control the service locally or over SSH.

## License

Licensed under the [MIT License](LICENSE).
