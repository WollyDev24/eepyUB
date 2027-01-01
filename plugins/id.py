from pyrogram import Client, enums
from pyrogram.errors import RPCError
from pyrogram.types import Chat, Message, User

from .registry import command


def _format_name(entity) -> str:
    if isinstance(entity, User):
        parts = [entity.first_name or "", entity.last_name or ""]
        return " ".join(p for p in parts if p).strip() or "Deleted Account"
    return getattr(entity, "title", None) or "Unknown"


@command(
    name="id",
    pattern=r"^\.\s*id$",
    usage=".id",
    description="Show chat, user, and replied message IDs.",
)
async def id_handler(client: Client, message: Message) -> None:
    sender_id = message.from_user.id if message.from_user else None
    lines = [
        "**IDs**",
        "",
        f"**Chat ID:** `{message.chat.id}`",
        f"**Your ID:** `{sender_id}`",
    ]

    replied = message.reply_to_message
    if replied:
        lines.append(f"**Replied Message ID:** `{replied.id}`")
        if replied.from_user:
            lines.append(f"**Replied User ID:** `{replied.from_user.id}`")
        elif replied.sender_chat:
            lines.append(f"**Replied Chat ID:** `{replied.sender_chat.id}`")
        if replied.forward_from:
            lines.append(f"**Forwarded From ID:** `{replied.forward_from.id}`")
        elif replied.forward_from_chat:
            lines.append(f"**Forwarded From ID:** `{replied.forward_from_chat.id}`")

    await message.edit_text("\n".join(lines))


@command(
    name="whois",
    pattern=r"^\.\s*whois(?:\s+(.+))?$",
    usage=".whois [username|id] | reply .whois",
    description="Show info about a user, chat, or channel.",
)
async def whois_handler(client: Client, message: Message) -> None:
    target = (message.matches[0].group(1) or "").strip() if message.matches else ""
    entity = None

    try:
        if target:
            lookup: int | str = int(target) if target.lstrip("-").isdigit() else target
            try:
                entity = await client.get_users(lookup)
            except RPCError:
                entity = await client.get_chat(lookup)
        elif message.reply_to_message:
            replied = message.reply_to_message
            entity = replied.from_user or replied.sender_chat or replied.chat
        else:
            entity = message.chat
    except (ValueError, RPCError) as exc:
        await message.edit_text(f"**Lookup failed:** `{exc}`")
        return

    if entity is None:
        await message.edit_text("**Lookup failed:** Could not resolve target.")
        return

    lines = ["**Whois**", "", f"**Name:** `{_format_name(entity)}`", f"**ID:** `{entity.id}`"]

    username = getattr(entity, "username", None)
    if username:
        lines.append(f"**Username:** @{username}")

    if isinstance(entity, User):
        kind = "Bot" if entity.is_bot else "User"
        lines.append(f"**Type:** `{kind}`")
        if getattr(entity, "dc_id", None):
            lines.append(f"**DC:** `{entity.dc_id}`")
        try:
            full_chat = await client.get_chat(entity.id)
            bio = (getattr(full_chat, "bio", None) or "").strip()
            if bio:
                lines.append(f"**Bio:** {bio}")
        except RPCError:
            pass
    elif isinstance(entity, Chat):
        chat_type = entity.type
        if chat_type == enums.ChatType.SUPERGROUP:
            kind = "Supergroup"
        elif chat_type == enums.ChatType.CHANNEL:
            kind = "Channel"
        elif chat_type == enums.ChatType.GROUP:
            kind = "Group"
        else:
            kind = str(chat_type.name).title() if chat_type else "Chat"
        lines.append(f"**Type:** `{kind}`")

    await message.edit_text("\n".join(lines))
