import html
import platform
import time

import pyrogram
from pyrogram import Client, enums
from pyrogram.types import LinkPreviewOptions, Message

from .registry import command, get_commands

_START_TIME = time.monotonic()
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _format_uptime(seconds: float) -> str:
    total = int(seconds)
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes or not parts:
        parts.append(f"{minutes}m")
    if not days and not hours:
        parts.append(f"{secs}s")
    return " ".join(parts)


@command(
    name="about",
    pattern=r"^\.\s*about$",
    usage=".about",
    description="Show information about eepyUB.",
)
async def about_handler(client: Client, message: Message) -> None:
    me = await client.get_me()
    name = " ".join(
        p for p in [getattr(me, "first_name", ""), getattr(me, "last_name", "")] if p
    ).strip() or "Unknown"
    username = f"@{me.username}" if getattr(me, "username", None) else "(none)"

    info_lines = [
        f"<b>Account:</b> {html.escape(name)} ({html.escape(username)}, id=<code>{me.id}</code>)",
        f"<b>Bot Uptime:</b> <code>{_format_uptime(time.monotonic() - _START_TIME)}</code>",
        f"<b>Commands:</b> <code>{len(get_commands())}</code> (use <code>.help</code> to list)",
        f"<b>Kurigram:</b> <code>{pyrogram.__version__}</code>",
        f"<b>Python:</b> <code>{platform.python_version()}</code>",
    ]
    text = f"💫 <code>eepyUB</code>\n\n<blockquote>{chr(10).join(info_lines)}</blockquote>"
    await message.edit_text(
        text,
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=_NO_PREVIEW,
    )
