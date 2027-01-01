import asyncio

from pyrogram import Client
from pyrogram.types import Message

from .registry import command

_MAX_OUTPUT_CHARS = 3600
_TIMEOUT_SECONDS = 30


@command(
    name="sh",
    pattern=r"(?s)^\.\s*sh(?:\s+(.*))?$",
    usage=".sh <command>",
    description="Run a shell command on the host machine.",
)
async def sh_handler(client: Client, message: Message) -> None:
    cmd = (message.matches[0].group(1) or "").strip() if message.matches else ""
    if not cmd:
        await message.edit_text("**Usage:** `.sh <command>`")
        return

    await message.edit_text(f"Running `{cmd}`...")
    try:
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=_TIMEOUT_SECONDS
        )
    except TimeoutError:
        proc.kill()
        await proc.wait()
        await message.edit_text(f"**Timed out** after {_TIMEOUT_SECONDS}s: `{cmd}`")
        return
    except OSError as exc:
        await message.edit_text(f"**Shell error:** `{exc}`")
        return

    out = stdout.decode("utf-8", errors="replace").strip()
    err = stderr.decode("utf-8", errors="replace").strip()
    combined = "\n".join(part for part in (out, err) if part) or "(no output)"

    if len(combined) > _MAX_OUTPUT_CHARS:
        combined = combined[:_MAX_OUTPUT_CHARS] + "\n... (truncated)"

    await message.edit_text(f"**Exit `{proc.returncode}`** — `{cmd}`\n```\n{combined}\n```")
