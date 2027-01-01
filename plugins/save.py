from pyrogram import Client
from pyrogram.errors import ChatForwardsRestricted, RPCError
from pyrogram.types import Message

from .registry import command


@command(
    name="save",
    pattern=r"^\.\s*save$",
    usage="reply .save",
    description="Forward the replied message to Saved Messages.",
)
async def save_handler(client: Client, message: Message) -> None:
    replied = message.reply_to_message
    if not replied:
        await message.edit_text("**Usage:** Reply to a message with `.save`.")
        return

    try:
        await replied.forward("me")
    except ChatForwardsRestricted:
        await message.edit_text(
            "**Save failed:** Forwarding is restricted in this chat. Try `.quote` instead."
        )
        return
    except RPCError as exc:
        await message.edit_text(f"**Save failed:** `{exc}`")
        return

    await message.edit_text("Saved to **Saved Messages**.")


@command(
    name="quote",
    pattern=r"^\.\s*quote$",
    usage="reply .quote",
    description="Copy the replied message to Saved Messages without forward header.",
)
async def quote_handler(client: Client, message: Message) -> None:
    replied = message.reply_to_message
    if not replied:
        await message.edit_text("**Usage:** Reply to a message with `.quote`.")
        return

    sender = replied.from_user or replied.sender_chat
    sender_name = (
        " ".join(
            p for p in [getattr(sender, "first_name", ""), getattr(sender, "last_name", "")] if p
        ).strip()
        or getattr(sender, "title", None)
        or "Unknown"
    )

    body = (replied.text or replied.caption or "").strip()
    header = f"**Quote from {sender_name}:**"
    message_text = f"{header}\n\n{body}" if body else header

    try:
        if replied.media:
            await replied.copy("me", caption=message_text)
        else:
            await client.send_message("me", message_text)
    except RPCError as exc:
        await message.edit_text(f"**Quote failed:** `{exc}`")
        return

    await message.edit_text("Quoted to **Saved Messages**.")
