import asyncio

from pyrogram import Client
from pyrogram.types import Message

from .registry import command

_MAX_OUTPUT_CHARS = 3800


@command(
    name="logs",
    pattern=r"^\.\s*logs(?:\s+(\d+))?$",
    usage=".logs [lines]",
    description="Show recent tg-userbot.service journal logs.",
)
async def logs_handler(client: Client, message: Message) -> None:
    raw_lines = message.matches[0].group(1) if message.matches else None
    line_count = min(max(int(raw_lines), 1), 200) if raw_lines else 30

    try:
        proc = await asyncio.create_subprocess_exec(
            "journalctl",
            "--user",
            "-u",
            "tg-userbot.service",
            "-n",
            str(line_count),
            "--no-pager",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
    except (OSError, TimeoutError) as exc:
        await message.edit_text(f"**Logs failed:** `{exc}`")
        return

    output = (stdout or stderr).decode("utf-8", errors="replace").strip()
    if not output:
        await message.edit_text("No logs found.")
        return

    if len(output) > _MAX_OUTPUT_CHARS:
        output = "...\n" + output[-_MAX_OUTPUT_CHARS:]

    await message.edit_text(f"**Logs (last {line_count})**\n```\n{output}\n```")
