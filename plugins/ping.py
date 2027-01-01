import time

from pyrogram import Client
from pyrogram.types import Message

from .registry import command


@command(
    name="ping",
    pattern=r"^\.\s*ping$",
    usage=".ping",
    description="Check bot responsiveness and edit latency.",
)
async def ping_handler(client: Client, message: Message) -> None:
    start = time.perf_counter()
    await message.edit_text("Pinging...")
    elapsed_ms = (time.perf_counter() - start) * 1000
    await message.edit_text(f"**Pong!** `{elapsed_ms:.2f} ms`")
