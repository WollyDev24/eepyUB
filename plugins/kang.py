import asyncio
import io
import json
import re
from pathlib import Path

from PIL import Image, ImageOps
from pyrogram import Client, filters
from pyrogram.errors import RPCError, StickersetInvalid
from pyrogram.handlers import MessageHandler
from pyrogram.raw.functions.messages import GetStickerSet
from pyrogram.raw.types import InputStickerSetID, InputStickerSetShortName
from pyrogram.types import LinkPreviewOptions, Message

from .registry import command

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = BASE_DIR / ".kang_state.json"
STICKERS_BOT = "Stickers"
DEFAULT_EMOJI = "🤔"
MAX_STATIC_SIZE = 512 * 1024
MAX_STICKERS = {"static": 120, "animated": 50, "video": 50}
NEW_PACK_CMD = {
    "static": "/newpack",
    "animated": "/newanimated",
    "video": "/newvideo",
}

_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
_STICKERS_LOCK = asyncio.Lock()
_SHORT_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_PACK_URL_RE = re.compile(r"(?:https?://)?t\.me/addstickers/([A-Za-z0-9_]+)")


class _BotConversation:
    """Minimal async conversation helper for @Stickers on Kurigram."""

    def __init__(self, client: Client, chat: str, timeout: float = 25.0) -> None:
        self.client = client
        self.chat = chat
        self.timeout = timeout
        self._queue: asyncio.Queue[Message] = asyncio.Queue()
        self._handler: MessageHandler | None = None

    async def __aenter__(self) -> "_BotConversation":
        async def _on_reply(_c: Client, msg: Message) -> None:
            await self._queue.put(msg)

        self._handler = MessageHandler(
            _on_reply, filters.chat(self.chat) & filters.incoming
        )
        self.client.add_handler(self._handler, group=99)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._handler is not None:
            self.client.remove_handler(self._handler, group=99)

    async def send_message(self, text: str) -> Message:
        return await self.client.send_message(self.chat, text)

    async def send_document(self, doc) -> Message:
        return await self.client.send_document(self.chat, doc, force_document=True)

    async def get_response(self) -> Message:
        return await asyncio.wait_for(self._queue.get(), timeout=self.timeout)


def _load_state() -> dict:
    if not STATE_FILE.exists():
        return {"defaults": {}, "packs": {}}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("defaults", {})
            data.setdefault("packs", {})
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"defaults": {}, "packs": {}}


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _extract_short_name(token: str) -> str | None:
    match = _PACK_URL_RE.fullmatch(token.strip())
    if match:
        return match.group(1)
    if _SHORT_NAME_RE.fullmatch(token.strip()):
        return token.strip()
    return None


def _auto_short_name(user_id: int, kind: str, index: int) -> str:
    suffix = "" if kind == "static" else f"_{kind[:4]}"
    return f"u{user_id}_kang{suffix}_{index}"


def _auto_title(me, kind: str, index: int) -> str:
    name = (getattr(me, "first_name", None) or getattr(me, "username", None) or "User").strip()
    label = {"static": "Kang Pack", "animated": "Animated Kang", "video": "Video Kang"}[kind]
    return f"{name}'s {label} #{index}"


def _detect_kind_from_set(sticker_set_full) -> str:
    docs = getattr(sticker_set_full, "documents", None) or []
    if docs:
        mime = getattr(docs[0], "mime_type", "") or ""
        if mime == "application/x-tgsticker":
            return "animated"
        if mime == "video/webm":
            return "video"
    return "static"


def _prepare_static_sticker(raw_bytes: bytes) -> tuple[io.BytesIO, str]:
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        w, h = img.size
        if w <= 0 or h <= 0:
            raise ValueError("Invalid image dimensions.")
        if w >= h:
            new_w = 512
            new_h = max(1, round(h * 512 / w))
        else:
            new_h = 512
            new_w = max(1, round(w * 512 / h))
        if (w, h) != (new_w, new_h):
            img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        if buf.tell() <= MAX_STATIC_SIZE:
            buf.seek(0)
            buf.name = "sticker.png"
            return buf, "sticker.png"

        for quality in (95, 85, 75, 65):
            buf = io.BytesIO()
            img.save(buf, format="WEBP", quality=quality, method=6)
            if buf.tell() <= MAX_STATIC_SIZE:
                buf.seek(0)
                buf.name = "sticker.webp"
                return buf, "sticker.webp"

        raise ValueError("Image could not be compressed under 512 KB.")


async def _download_bytes(client: Client, replied: Message) -> bytes:
    buf = await client.download_media(replied, in_memory=True)
    if not buf:
        return b""
    buf.seek(0)
    return buf.read()


async def _extract_media(client: Client, replied: Message) -> tuple[io.BytesIO, str, str, str]:
    if not replied or not replied.media:
        raise ValueError("Reply to a sticker or image to kang it.")

    emoji = DEFAULT_EMOJI

    if replied.photo:
        raw = await _download_bytes(client, replied)
        if not raw:
            raise ValueError("Failed to download photo.")
        buf, _ = _prepare_static_sticker(raw)
        return buf, "static", emoji, "image"

    if replied.sticker:
        sticker = replied.sticker
        if sticker.emoji:
            emoji = sticker.emoji
        raw = await _download_bytes(client, replied)
        if not raw:
            raise ValueError("Failed to download sticker.")
        if sticker.is_animated:
            buf = io.BytesIO(raw)
            buf.name = "sticker.tgs"
            return buf, "animated", emoji, "animated sticker"
        if sticker.is_video:
            buf = io.BytesIO(raw)
            buf.name = "sticker.webm"
            return buf, "video", emoji, "video sticker"
        buf, _ = _prepare_static_sticker(raw)
        return buf, "static", emoji, "sticker"

    if replied.document:
        doc = replied.document
        mime = (doc.mime_type or "").lower()
        file_name = (doc.file_name or "").lower()
        if mime == "application/x-tgsticker" or file_name.endswith(".tgs"):
            raw = await _download_bytes(client, replied)
            if not raw:
                raise ValueError("Failed to download animated sticker.")
            buf = io.BytesIO(raw)
            buf.name = "sticker.tgs"
            return buf, "animated", emoji, "animated sticker"
        if mime == "video/webm" and file_name.endswith(".webm"):
            raw = await _download_bytes(client, replied)
            if not raw:
                raise ValueError("Failed to download video sticker.")
            buf = io.BytesIO(raw)
            buf.name = "sticker.webm"
            return buf, "video", emoji, "video sticker"
        if mime.startswith("image/"):
            raw = await _download_bytes(client, replied)
            if not raw:
                raise ValueError("Failed to download image.")
            buf, _ = _prepare_static_sticker(raw)
            return buf, "static", emoji, "image"

    raise ValueError("Unsupported media. Reply to a sticker or image.")


async def _fetch_pack_info(client: Client, short_name: str):
    try:
        return await client.invoke(
            GetStickerSet(
                stickerset=InputStickerSetShortName(short_name=short_name),
                hash=0,
            )
        )
    except StickersetInvalid:
        return None
    except RPCError:
        return None


async def _stickers_cancel(conv: _BotConversation) -> None:
    try:
        await conv.send_message("/cancel")
        await conv.get_response()
    except Exception:
        pass


def _resp_text(msg: Message) -> str:
    return (msg.text or msg.caption or "").strip()


async def _stickers_add(client: Client, short_name: str, file_buf: io.BytesIO, emoji: str) -> tuple[str, str]:
    file_buf.seek(0)
    async with _STICKERS_LOCK:
        async with _BotConversation(client, STICKERS_BOT, timeout=25) as conv:
            await _stickers_cancel(conv)
            await conv.send_message("/addsticker")
            resp = _resp_text(await conv.get_response())
            if "choose" not in resp.lower() and "pack" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message(short_name)
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "enough stickers" in text or "full" in text or "limit" in text:
                await _stickers_cancel(conv)
                return "full", resp
            if "invalid" in text or "not found" in text or "sorry" in text:
                await _stickers_cancel(conv)
                return "not_found", resp
            if "send me the sticker" not in text and "alright" not in text:
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_document(file_buf)
            resp = _resp_text(await conv.get_response())
            if "emoji" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message(emoji)
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "added" not in text and "there we go" not in text:
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message("/done")
            await conv.get_response()
            return "ok", ""


async def _stickers_create(
    client: Client,
    short_name: str,
    title: str,
    file_buf: io.BytesIO,
    emoji: str,
    kind: str,
) -> tuple[str, str]:
    file_buf.seek(0)
    async with _STICKERS_LOCK:
        async with _BotConversation(client, STICKERS_BOT, timeout=25) as conv:
            await _stickers_cancel(conv)
            await conv.send_message(NEW_PACK_CMD[kind])
            resp = _resp_text(await conv.get_response())
            if "call it" not in resp.lower() and "name" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message(title)
            resp = _resp_text(await conv.get_response())
            if "sticker" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_document(file_buf)
            resp = _resp_text(await conv.get_response())
            if "emoji" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message(emoji)
            resp = _resp_text(await conv.get_response())
            if "publish" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message("/publish")
            resp = _resp_text(await conv.get_response())
            if "skip" in resp.lower() or "icon" in resp.lower():
                await conv.send_message("/skip")
                resp = _resp_text(await conv.get_response())

            if "short name" not in resp.lower() and "address" not in resp.lower():
                await _stickers_cancel(conv)
                return "error", resp

            await conv.send_message(short_name)
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "kaboom" in text or "published" in text or "addstickers" in text:
                return "ok", ""
            if "sorry" in text or "occupied" in text or "taken" in text:
                await _stickers_cancel(conv)
                return "taken", resp
            await _stickers_cancel(conv)
            return "error", resp


async def _stickers_del_sticker(client: Client, replied: Message) -> tuple[bool, str]:
    async with _STICKERS_LOCK:
        async with _BotConversation(client, STICKERS_BOT, timeout=25) as conv:
            await _stickers_cancel(conv)
            await conv.send_message("/delsticker")
            resp = _resp_text(await conv.get_response())
            if "send me the sticker" not in resp.lower():
                await _stickers_cancel(conv)
                return False, resp

            await replied.forward(STICKERS_BOT)
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "deleted" in text or "removed" in text:
                return True, resp
            await _stickers_cancel(conv)
            return False, resp


async def _stickers_edit_emoji(client: Client, replied: Message, new_emoji: str) -> tuple[bool, str]:
    async with _STICKERS_LOCK:
        async with _BotConversation(client, STICKERS_BOT, timeout=25) as conv:
            await _stickers_cancel(conv)
            await conv.send_message("/editsticker")
            resp = _resp_text(await conv.get_response())
            if "send me the sticker" not in resp.lower():
                await _stickers_cancel(conv)
                return False, resp

            await replied.forward(STICKERS_BOT)
            resp = _resp_text(await conv.get_response())
            if "emoji" not in resp.lower():
                await _stickers_cancel(conv)
                return False, resp

            await conv.send_message(new_emoji)
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "updated" in text or "edited" in text or "changed" in text or "done" in text:
                return True, resp
            await _stickers_cancel(conv)
            return False, resp


async def _stickers_del_pack(client: Client, short_name: str) -> tuple[bool, str]:
    async with _STICKERS_LOCK:
        async with _BotConversation(client, STICKERS_BOT, timeout=25) as conv:
            await _stickers_cancel(conv)
            await conv.send_message("/delpack")
            resp = _resp_text(await conv.get_response())
            if "choose" not in resp.lower() and "pack" not in resp.lower():
                await _stickers_cancel(conv)
                return False, resp

            await conv.send_message(short_name)
            resp = _resp_text(await conv.get_response())
            if "sure" not in resp.lower() and "confirm" not in resp.lower():
                await _stickers_cancel(conv)
                return False, resp

            await conv.send_message("Yes, I am totally sure.")
            resp = _resp_text(await conv.get_response())
            text = resp.lower()
            if "deleted" in text or "done" in text:
                return True, resp
            await _stickers_cancel(conv)
            return False, resp


def _record_pack(state: dict, short_name: str, title: str, kind: str, set_default: bool = False) -> None:
    state["packs"][short_name] = {"title": title, "kind": kind}
    if set_default or kind not in state["defaults"]:
        state["defaults"][kind] = short_name
    _save_state(state)


def _help_text() -> str:
    return "\n".join(
        [
            "**Kang — Sticker & Image Stealer**",
            "",
            "**Stealing (reply to sticker or image):**",
            "• `.kang` — Steal into your default pack",
            "• `.kang <emoji>` — Steal with custom emoji(s)",
            "• `.kang <num|pack> [emoji]` — Steal into pack # or short name",
            "",
            "**Pack Management:**",
            "• `.kang packs` — List tracked packs & defaults",
            "• `.kang set <pack|url>` — Set default pack",
            "• `.kang new <short_name> [title]` — Create new pack (by reply)",
            "• `.kang del` — Delete replied sticker from your pack",
            "• `.kang emoji <emoji>` — Change replied sticker's emoji",
            "• `.kang delpack <pack> confirm` — Delete an entire pack",
            "• `.kang untrack <pack>` — Remove pack from local list",
            "• `.kang info` — Show replied sticker/pack details",
        ]
    )


async def _handle_packs(client: Client, message: Message) -> None:
    state = _load_state()
    packs = state.get("packs", {})
    defaults = state.get("defaults", {})
    if not packs:
        await message.edit_text("No tracked packs yet. Reply to a sticker or image with `.kang`, or run `.kang set <pack>`.")
        return

    lines = ["**Tracked Sticker Packs:**", ""]
    for short_name, meta in packs.items():
        kind = meta.get("kind", "static")
        title = meta.get("title", short_name)
        is_def = " ★" if defaults.get(kind) == short_name else ""
        info = await _fetch_pack_info(client, short_name)
        count_str = f"{info.set.count}/{MAX_STICKERS[kind]}" if info else "not found"
        lines.append(
            f"• [{title}](https://t.me/addstickers/{short_name}) (`{kind}`, {count_str}){is_def}"
        )
    lines.append("\n★ = default pack for that type")
    await message.edit_text("\n".join(lines), link_preview_options=_NO_PREVIEW)


async def _handle_set(client: Client, message: Message, arg: str) -> None:
    short_name = _extract_short_name(arg) if arg else None
    if not short_name:
        await message.edit_text("**Usage:** `.kang set <pack_short_name|url>`")
        return

    await message.edit_text(f"Checking `{short_name}`...")
    info = await _fetch_pack_info(client, short_name)
    if not info:
        await message.edit_text(f"**Not found:** Pack `{short_name}` does not exist.")
        return

    kind = _detect_kind_from_set(info)
    state = _load_state()
    _record_pack(state, short_name, info.set.title, kind, set_default=True)
    await message.edit_text(
        f"Default **{kind}** pack set to [{info.set.title}](https://t.me/addstickers/{short_name}) "
        f"(`{info.set.count}/{MAX_STICKERS[kind]}`).",
        link_preview_options=_NO_PREVIEW,
    )


async def _handle_untrack(message: Message, arg: str) -> None:
    short_name = _extract_short_name(arg) if arg else None
    if not short_name:
        await message.edit_text("**Usage:** `.kang untrack <pack_short_name|url>`")
        return

    state = _load_state()
    removed = state["packs"].pop(short_name, None)
    for kind, val in list(state["defaults"].items()):
        if val == short_name:
            del state["defaults"][kind]
    _save_state(state)

    if removed:
        await message.edit_text(f"Untracked `{short_name}` from local config.")
    else:
        await message.edit_text(f"`{short_name}` was not in your tracked packs.")


async def _handle_info(client: Client, message: Message) -> None:
    replied = message.reply_to_message
    if not replied or not replied.sticker:
        await message.edit_text("**Usage:** Reply to a sticker with `.kang info`.")
        return

    sticker = replied.sticker
    mime = sticker.mime_type or "unknown"
    kind = "animated" if sticker.is_animated else ("video" if sticker.is_video else "static")
    size_kb = (sticker.file_size or 0) / 1024
    dims = f"{sticker.width}x{sticker.height}" if sticker.width and sticker.height else ""

    lines = [
        "**Sticker Info:**",
        f"• **Type:** `{kind}` (`{mime}`)",
        f"• **Emoji:** {sticker.emoji or 'None'}",
        f"• **Size:** `{size_kb:.1f} KB`" + (f" (`{dims}`)" if dims else ""),
    ]

    if sticker.set_name:
        info = await _fetch_pack_info(client, sticker.set_name)
        if info:
            lines.append(
                f"• **Pack:** [{info.set.title}](https://t.me/addstickers/{info.set.short_name}) "
                f"(`{info.set.short_name}`, {info.set.count} stickers)"
            )

    await message.edit_text("\n".join(lines), link_preview_options=_NO_PREVIEW)


async def _handle_del_sticker(client: Client, message: Message) -> None:
    replied = message.reply_to_message
    if not replied or not replied.sticker:
        await message.edit_text("**Usage:** Reply to a sticker in your pack with `.kang del`.")
        return

    await message.edit_text("Removing sticker...")
    ok, msg = await _stickers_del_sticker(client, replied)
    if ok:
        await message.edit_text("Sticker removed from pack.")
    else:
        await message.edit_text(f"**Delete failed:** {msg}")


async def _handle_edit_emoji(client: Client, message: Message, new_emoji: str) -> None:
    replied = message.reply_to_message
    if not replied or not replied.sticker or not new_emoji:
        await message.edit_text("**Usage:** Reply to a sticker in your pack with `.kang emoji <emoji>`.")
        return

    await message.edit_text(f"Updating emoji to {new_emoji}...")
    ok, msg = await _stickers_edit_emoji(client, replied, new_emoji)
    if ok:
        await message.edit_text(f"Sticker emoji updated to {new_emoji}.")
    else:
        await message.edit_text(f"**Emoji update failed:** {msg}")


async def _handle_del_pack(client: Client, message: Message, args: list[str]) -> None:
    if len(args) < 2 or args[1].lower() != "confirm":
        await message.edit_text("**Usage:** `.kang delpack <short_name|url> confirm`")
        return
    short_name = _extract_short_name(args[0])
    if not short_name:
        await message.edit_text("Invalid pack short name or URL.")
        return

    await message.edit_text(f"Deleting pack `{short_name}`...")
    ok, msg = await _stickers_del_pack(client, short_name)
    if ok:
        state = _load_state()
        state["packs"].pop(short_name, None)
        for kind, val in list(state["defaults"].items()):
            if val == short_name:
                del state["defaults"][kind]
        _save_state(state)
        await message.edit_text(f"Deleted pack `{short_name}`.")
    else:
        await message.edit_text(f"**Delete pack failed:** {msg}")


async def _handle_new_pack(client: Client, message: Message, args: list[str]) -> None:
    replied = message.reply_to_message
    if not replied or not args:
        await message.edit_text("**Usage:** Reply to a sticker/image with `.kang new <short_name> [title]`.")
        return
    short_name = _extract_short_name(args[0])
    if not short_name:
        await message.edit_text("Invalid short name. Use letters, numbers, and underscores (starting with a letter).")
        return

    await message.edit_text("Preparing media...")
    try:
        file_buf, kind, emoji, _ = await _extract_media(client, replied)
    except ValueError as exc:
        await message.edit_text(f"**Kang failed:** {exc}")
        return

    me = await client.get_me()
    title = " ".join(args[1:]).strip() or f"{getattr(me, 'first_name', 'User')}'s {short_name}"
    await message.edit_text(f"Creating pack `{short_name}`...")
    status, msg = await _stickers_create(client, short_name, title, file_buf, emoji, kind)
    if status != "ok":
        await message.edit_text(f"**Create failed:** {msg}")
        return

    state = _load_state()
    _record_pack(state, short_name, title, kind, set_default=True)
    await message.edit_text(
        f"Created [{title}](https://t.me/addstickers/{short_name}) and set as default **{kind}** pack!",
        link_preview_options=_NO_PREVIEW,
    )


def _parse_kang_target(tokens: list[str]) -> tuple[str | None, int | None, str | None]:
    short_name = None
    pack_index = None
    emoji_parts = []

    for tok in tokens:
        if tok.isdigit() and pack_index is None and short_name is None:
            pack_index = max(1, int(tok))
        elif short_name is None and pack_index is None and (_SHORT_NAME_RE.fullmatch(tok) or _PACK_URL_RE.fullmatch(tok)):
            short_name = _extract_short_name(tok)
        else:
            emoji_parts.append(tok)

    emoji = "".join(emoji_parts).strip() or None
    return short_name, pack_index, emoji


async def _steal_media(client: Client, message: Message, tokens: list[str]) -> None:
    replied = message.reply_to_message
    if not replied:
        await message.edit_text("**Usage:** Reply to a sticker or image with `.kang` (see `.kang help`).")
        return

    await message.edit_text("`Kanging...`")

    try:
        file_buf, kind, default_emoji, source_label = await _extract_media(client, replied)
    except (ValueError, OSError) as exc:
        await message.edit_text(f"**Kang failed:** {exc}")
        return

    explicit_pack, pack_index, custom_emoji = _parse_kang_target(tokens)
    emoji = custom_emoji or default_emoji
    me = await client.get_me()
    state = _load_state()

    if explicit_pack:
        target_pack = explicit_pack
        info = await _fetch_pack_info(client, target_pack)
        if info:
            pack_kind = _detect_kind_from_set(info)
            if pack_kind != kind:
                await message.edit_text(
                    f"**Type mismatch:** `{target_pack}` is a **{pack_kind}** pack, "
                    f"but replied media is **{kind}**."
                )
                return
            status, msg = await _stickers_add(client, target_pack, file_buf, emoji)
            if status != "ok":
                await message.edit_text(f"**Kang failed:** {msg}")
                return
            _record_pack(state, target_pack, info.set.title, kind)
            title = info.set.title
        else:
            title = f"{getattr(me, 'first_name', 'User')}'s {target_pack}"
            status, msg = await _stickers_create(client, target_pack, title, file_buf, emoji, kind)
            if status != "ok":
                await message.edit_text(f"**Kang failed:** {msg}")
                return
            _record_pack(state, target_pack, title, kind)
    else:
        index = pack_index or 1
        target_pack = None if pack_index else state["defaults"].get(kind)

        while True:
            if not target_pack:
                target_pack = _auto_short_name(me.id, kind, index)

            info = await _fetch_pack_info(client, target_pack)
            if info:
                pack_kind = _detect_kind_from_set(info)
                if pack_kind != kind or info.set.count >= MAX_STICKERS[kind]:
                    if pack_index:
                        await message.edit_text(f"**Pack `{target_pack}` is full or wrong type.**")
                        return
                    index += 1
                    target_pack = None
                    continue

                status, msg = await _stickers_add(client, target_pack, file_buf, emoji)
                if status == "full" and not pack_index:
                    index += 1
                    target_pack = None
                    continue
                if status != "ok":
                    await message.edit_text(f"**Kang failed:** {msg}")
                    return
                title = info.set.title
                _record_pack(state, target_pack, title, kind, set_default=(pack_index is None))
                break
            else:
                title = _auto_title(me, kind, index)
                status, msg = await _stickers_create(client, target_pack, title, file_buf, emoji, kind)
                if status == "taken" and not pack_index:
                    index += 1
                    target_pack = None
                    continue
                if status != "ok":
                    await message.edit_text(f"**Kang failed:** {msg}")
                    return
                _record_pack(state, target_pack, title, kind, set_default=(pack_index is None))
                break

    await message.edit_text(
        f"Kanged {source_label} {emoji} to [{title}](https://t.me/addstickers/{target_pack})!",
        link_preview_options=_NO_PREVIEW,
    )


@command(
    name="kang",
    pattern=r"^\.\s*kang(?:\s+([\s\S]+))?$",
    usage=".kang [emoji|pack|help]",
    description="Steal stickers/images into your pack and manage packs.",
)
async def kang_handler(client: Client, message: Message) -> None:
    raw_args = (message.matches[0].group(1) or "").strip() if message.matches else ""
    tokens = raw_args.split() if raw_args else []
    sub = tokens[0].lower() if tokens else ""

    if sub == "help":
        await message.edit_text(_help_text())
    elif sub in ("packs", "list"):
        await _handle_packs(client, message)
    elif sub == "set":
        await _handle_set(client, message, tokens[1] if len(tokens) > 1 else "")
    elif sub == "untrack":
        await _handle_untrack(message, tokens[1] if len(tokens) > 1 else "")
    elif sub == "info":
        await _handle_info(client, message)
    elif sub in ("del", "rm", "remove"):
        await _handle_del_sticker(client, message)
    elif sub == "emoji":
        await _handle_edit_emoji(client, message, "".join(tokens[1:]).strip())
    elif sub == "delpack":
        await _handle_del_pack(client, message, tokens[1:])
    elif sub in ("new", "create"):
        await _handle_new_pack(client, message, tokens[1:])
    else:
        await _steal_media(client, message, tokens)
