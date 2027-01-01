import html
import math
import re

from pyrogram import Client, enums
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    LinkPreviewOptions,
    Message,
)

from .inline import callback_query, inline_query, is_helper_enabled, send_inline
from .registry import CommandInfo, command, get_commands

PAGE_SIZE = 8
_HELP_PAGE_RE = re.compile(r"Help\s+Menu\s+—\s+Page\s+(\d+)/(\d+)")
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _format_entries(cmds: list[CommandInfo]) -> str:
    return "\n".join(
        f"<code>{html.escape(cmd.usage)}</code> — {html.escape(cmd.description)}"
        for cmd in cmds
    )


def _plugin_module(cmd: CommandInfo) -> str:
    mod = getattr(cmd.handler, "__module__", "")
    return mod.rsplit(".", 1)[-1].lower() if mod else ""


def _help_buttons(page: int, total_pages: int) -> InlineKeyboardMarkup:
    if total_pages > 1:
        prev_page = ((page - 2) % total_pages) + 1
        next_page = (page % total_pages) + 1
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("◀️", callback_data=f"help:p:{prev_page}"),
                    InlineKeyboardButton(f"{page}/{total_pages}", callback_data="help:noop"),
                    InlineKeyboardButton("▶️", callback_data=f"help:p:{next_page}"),
                    InlineKeyboardButton("✖️", callback_data="help:close"),
                ]
            ]
        )
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✖️ Close", callback_data="help:close")]]
    )


def _render_help_page(
    commands: list[CommandInfo], page: int, has_buttons: bool = False
) -> str:
    total = len(commands)
    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    start = (page - 1) * PAGE_SIZE
    page_cmds = commands[start : start + PAGE_SIZE]

    if has_buttons or total_pages == 1:
        footer = "Search: <code>.help &lt;query&gt;</code>"
    else:
        footer = "Reply <code>.p</code> / <code>.n</code> · <code>.help &lt;page|query&gt;</code>"

    return "\n".join(
        [
            f"📚 <code>Help</code> Menu — Page {page}/{total_pages} ({total} commands)",
            "",
            f"<blockquote>{_format_entries(page_cmds)}</blockquote>",
            "",
            footer,
        ]
    )


def _render_help_arg(arg: str, has_buttons: bool = False):
    commands = get_commands()

    if arg and not arg.isdigit():
        query = arg.lstrip(".").lower()
        matches = [
            cmd
            for cmd in commands
            if query in cmd.name.lower()
            or query in cmd.usage.lower()
            or query in cmd.description.lower()
            or query in _plugin_module(cmd)
        ]
        safe_q = html.escape(arg)
        if not matches:
            text = (
                f"📚 <code>Help</code> Search: <b>{safe_q}</b>\n\n"
                "<i>No matching commands found.</i>"
            )
        else:
            text = (
                f"📚 <code>Help</code> Search: <b>{safe_q}</b> ({len(matches)} match{'es' if len(matches) != 1 else ''})\n\n"
                f"<blockquote>{_format_entries(matches)}</blockquote>"
            )
        buttons = (
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("✖️ Close", callback_data="help:close")]]
            )
            if has_buttons
            else None
        )
        return text, buttons

    total_pages = max(1, math.ceil(len(commands) / PAGE_SIZE))
    page = int(arg) if arg else 1

    if page < 1 or page > total_pages:
        text = f"📚 <code>Help</code> Menu\n\n<i>Page {page} out of range (1–{total_pages}).</i>"
        buttons = (
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("✖️ Close", callback_data="help:close")]]
            )
            if has_buttons
            else None
        )
        return text, buttons

    text = _render_help_page(commands, page, has_buttons=has_buttons)
    buttons = _help_buttons(page, total_pages) if has_buttons else None
    return text, buttons


async def _turn_page(message: Message, delta: int) -> None:
    reply = message.reply_to_message
    if not reply or not reply.outgoing:
        return

    raw = reply.text or reply.caption or ""
    match = _HELP_PAGE_RE.search(raw)
    if not match:
        return

    commands = get_commands()
    total_pages = max(1, math.ceil(len(commands) / PAGE_SIZE))
    current = int(match.group(1))
    new_page = ((current - 1 + delta) % total_pages) + 1

    if new_page != current:
        await reply.edit_text(
            _render_help_page(commands, new_page, has_buttons=False),
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
    await message.delete()


@inline_query(r"^help:(.*)$")
async def help_inline_handler(client: Client, query: InlineQuery) -> None:
    arg = (query.matches[0].group(1) or "").strip() if query.matches else ""
    text, buttons = _render_help_arg(arg, has_buttons=True)
    result = InlineQueryResultArticle(
        title="Help Menu",
        input_message_content=InputTextMessageContent(
            text,
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        ),
        reply_markup=buttons,
    )
    await query.answer([result], cache_time=0, is_personal=True)


@callback_query(r"^help:(p:\d+|close|noop)$")
async def help_callback_handler(client: Client, cb: CallbackQuery) -> None:
    data = cb.matches[0].group(1) if cb.matches else ""
    if data == "noop":
        await cb.answer()
        return
    if data == "close":
        await cb.edit_message_text(
            "📚 <code>Help</code> Menu closed.",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
            reply_markup=None,
        )
        await cb.answer()
        return

    page = int(data.split(":", 1)[1])
    commands = get_commands()
    total_pages = max(1, math.ceil(len(commands) / PAGE_SIZE))
    page = max(1, min(page, total_pages))
    await cb.edit_message_text(
        _render_help_page(commands, page, has_buttons=True),
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=_NO_PREVIEW,
        reply_markup=_help_buttons(page, total_pages),
    )
    await cb.answer()


@command(
    name="help",
    pattern=r"^\.\s*help(?:\s+(.+))?$",
    usage=".help [page|query]",
    description="Show paginated help menu or search commands.",
)
async def help_handler(client: Client, message: Message) -> None:
    arg = (message.matches[0].group(1) or "").strip() if message.matches else ""
    if is_helper_enabled():
        ok = await send_inline(
            client,
            message.chat.id,
            f"help:{arg}",
            reply_to=message.reply_to_message_id,
        )
        if ok:
            await message.delete()
            return

    text, _ = _render_help_arg(arg, has_buttons=False)
    await message.edit_text(
        text,
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=_NO_PREVIEW,
    )


@command(
    name="n",
    pattern=r"^\.\s*n$",
    usage=".n",
    description="Next help page (reply to a help menu).",
)
async def help_next_handler(client: Client, message: Message) -> None:
    await _turn_page(message, 1)


@command(
    name="p",
    pattern=r"^\.\s*p$",
    usage=".p",
    description="Previous help page (reply to a help menu).",
)
async def help_prev_handler(client: Client, message: Message) -> None:
    await _turn_page(message, -1)
