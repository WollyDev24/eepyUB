import asyncio
import html
import logging
import math
import os
import re
from pathlib import Path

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
from .registry import command, get_commands

logger = logging.getLogger("userbot.plugins_mgr")

PLUGINS_DIR = Path(__file__).resolve().parent
SERVICE_NAME = "tg-userbot.service"
PAGE_SIZE = 6
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)

INFRA_FILES = {"__init__.py", "registry.py", "inline.py"}
PROTECTED_FILES = INFRA_FILES | {"help.py", "plugin.py", "plugins_mgr.py"}
_STEM_RE = re.compile(r"^[A-Za-z0-9_]+$")

_STATUS_ICON = {
    "enabled": "🟢",
    "disabled": "⚪",
    "broken": "🔴",
}


def _discover_plugins() -> list[dict]:
    items: list[dict] = []
    for path in sorted(PLUGINS_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file():
            continue
        name = path.name
        if name in INFRA_FILES:
            continue
        if name.endswith(".py"):
            stem = name[:-3]
            status = "enabled"
        elif name.endswith(".py.disabled"):
            stem = name[:-12]
            status = "disabled"
        elif name.endswith(".py.broken"):
            stem = name[:-10]
            status = "broken"
        else:
            continue

        if not _STEM_RE.match(stem):
            continue

        items.append(
            {
                "stem": stem,
                "name": name,
                "path": path,
                "status": status,
                "protected": name in PROTECTED_FILES,
                "size": path.stat().st_size,
            }
        )
    return sorted(items, key=lambda p: p["stem"].lower())


def _find_plugin(stem: str) -> dict | None:
    if not _STEM_RE.match(stem):
        return None
    for item in _discover_plugins():
        if item["stem"] == stem:
            return item
    return None


def _commands_for_stem(stem: str) -> list[str]:
    result: list[str] = []
    for cmd in get_commands():
        mod = getattr(cmd.handler, "__module__", "")
        if mod.rsplit(".", 1)[-1] == stem:
            result.append(cmd.usage)
    return result


def _render_list(page: int = 1, notice: str = "", has_buttons: bool = True):
    items = _discover_plugins()
    total = len(items)
    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    page = max(1, min(page, total_pages))

    start = (page - 1) * PAGE_SIZE
    page_items = items[start : start + PAGE_SIZE]

    lines = [
        f"🧩 <code>Plugins</code> Manager — Page {page}/{total_pages} ({total} plugins)",
        "",
    ]
    if page_items:
        rows = [
            f"{_STATUS_ICON[p['status']]} <code>{html.escape(p['stem'])}</code> ({p['status']})"
            for p in page_items
        ]
        lines.append(f"<blockquote>{chr(10).join(rows)}</blockquote>")
    else:
        lines.append("<i>No plugins found.</i>")

    if notice:
        lines.extend(["", f"<i>{html.escape(notice)}</i>"])

    text = "\n".join(lines)
    if not has_buttons:
        return text, None

    kb: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for p in page_items:
        icon = _STATUS_ICON[p["status"]]
        row.append(InlineKeyboardButton(f"{icon} {p['stem']}", callback_data=f"pm:v:{p['stem']}"))
        if len(row) == 2:
            kb.append(row)
            row = []
    if row:
        kb.append(row)

    nav_row: list[InlineKeyboardButton] = []
    if total_pages > 1:
        prev_page = ((page - 2) % total_pages) + 1
        next_page = (page % total_pages) + 1
        nav_row.append(InlineKeyboardButton("◀️", callback_data=f"pm:l:{prev_page}"))
        nav_row.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="pm:noop"))
        nav_row.append(InlineKeyboardButton("▶️", callback_data=f"pm:l:{next_page}"))
    nav_row.append(InlineKeyboardButton("🔄 Restart", callback_data="pm:rs"))
    nav_row.append(InlineKeyboardButton("✖️", callback_data="pm:x"))
    kb.append(nav_row)

    return text, InlineKeyboardMarkup(kb)


def _render_detail(stem: str, notice: str = ""):
    item = _find_plugin(stem)
    if not item:
        return _render_list(1, notice=f"Plugin '{stem}' not found.", has_buttons=True)

    icon = _STATUS_ICON[item["status"]]
    cmds = _commands_for_stem(stem) if item["status"] == "enabled" else []
    cmd_text = ", ".join(html.escape(c) for c in cmds) if cmds else "none loaded"

    info_lines = [
        f"<b>File:</b> <code>{html.escape(item['name'])}</code>",
        f"<b>Status:</b> {icon} {item['status']}",
        f"<b>Size:</b> {item['size']} bytes",
        f"<b>Commands:</b> <code>{cmd_text}</code>",
    ]
    if item["protected"]:
        info_lines.append("<b>Protected:</b> Yes (core plugin)")

    lines = [
        f"🧩 <code>Plugin</code>: <b>{html.escape(stem)}</b>",
        "",
        f"<blockquote>{chr(10).join(info_lines)}</blockquote>",
    ]
    if notice:
        lines.extend(["", f"<i>{html.escape(notice)}</i>"])

    kb: list[list[InlineKeyboardButton]] = []
    if not item["protected"]:
        if item["status"] == "enabled":
            toggle_btn = InlineKeyboardButton("⏸️ Disable", callback_data=f"pm:t:{stem}")
        else:
            toggle_btn = InlineKeyboardButton("▶️ Enable", callback_data=f"pm:t:{stem}")
        kb.append([toggle_btn, InlineKeyboardButton("🗑️ Delete", callback_data=f"pm:d:{stem}")])

    kb.append(
        [
            InlineKeyboardButton("⬅️ Back", callback_data="pm:l:1"),
            InlineKeyboardButton("🔄 Restart", callback_data="pm:rs"),
        ]
    )
    return "\n".join(lines), InlineKeyboardMarkup(kb)


@inline_query(r"^pm:list:(\d+)$")
async def plugins_inline_handler(client: Client, query: InlineQuery) -> None:
    page = int(query.matches[0].group(1)) if query.matches else 1
    text, buttons = _render_list(page, has_buttons=True)
    result = InlineQueryResultArticle(
        title="Plugins Manager",
        input_message_content=InputTextMessageContent(
            text,
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        ),
        reply_markup=buttons,
    )
    await query.answer([result], cache_time=0, is_personal=True)


@callback_query(r"^pm:(.+)$")
async def plugins_callback_handler(client: Client, cb: CallbackQuery) -> None:
    raw = cb.matches[0].group(1) if cb.matches else ""
    if raw == "noop":
        await cb.answer()
        return

    if raw == "x":
        await cb.edit_message_text(
            "🧩 <code>Plugins</code> Manager closed.",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
            reply_markup=None,
        )
        await cb.answer()
        return

    if raw == "rs":
        under_systemd = bool(os.getenv("INVOCATION_ID"))
        if not under_systemd:
            await cb.answer("Not running under systemd; restart manually.", show_alert=True)
            return
        await cb.edit_message_text(
            f"🔄 Restarting <code>{SERVICE_NAME}</code>...",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
            reply_markup=None,
        )
        await cb.answer("Restarting...")
        proc = await asyncio.create_subprocess_exec(
            "systemctl",
            "--user",
            "restart",
            "--no-block",
            SERVICE_NAME,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.wait()
        return

    parts = raw.split(":", 1)
    action = parts[0]
    arg = parts[1] if len(parts) > 1 else ""

    if action == "l":
        page = int(arg) if arg.isdigit() else 1
        text, buttons = _render_list(page, has_buttons=True)
        await cb.edit_message_text(
            text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW, reply_markup=buttons
        )
        await cb.answer()
        return

    if action == "v":
        text, buttons = _render_detail(arg)
        await cb.edit_message_text(
            text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW, reply_markup=buttons
        )
        await cb.answer()
        return

    if action == "t":
        item = _find_plugin(arg)
        if not item:
            await cb.answer("Plugin not found.", show_alert=True)
            return
        if item["protected"]:
            await cb.answer("Core plugin cannot be disabled.", show_alert=True)
            return

        path: Path = item["path"]
        if item["status"] == "enabled":
            target = PLUGINS_DIR / f"{arg}.py.disabled"
            msg = "Disabled. Tap Restart to apply."
        else:
            target = PLUGINS_DIR / f"{arg}.py"
            msg = "Enabled. Tap Restart to apply."

        try:
            path.rename(target)
        except OSError as exc:
            await cb.answer(f"Failed: {exc}", show_alert=True)
            return

        text, buttons = _render_detail(arg, notice=msg)
        await cb.edit_message_text(
            text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW, reply_markup=buttons
        )
        await cb.answer(msg)
        return

    if action == "d":
        item = _find_plugin(arg)
        if not item:
            await cb.answer("Plugin not found.", show_alert=True)
            return
        if item["protected"]:
            await cb.answer("Core plugin cannot be deleted.", show_alert=True)
            return

        text = "\n".join(
            [
                f"🗑️ Delete plugin <b>{html.escape(arg)}</b>?",
                "",
                f"<blockquote>This permanently removes <code>{html.escape(item['name'])}</code>.</blockquote>",
            ]
        )
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Confirm Delete", callback_data=f"pm:dc:{arg}"),
                    InlineKeyboardButton("❌ Cancel", callback_data=f"pm:v:{arg}"),
                ]
            ]
        )
        await cb.edit_message_text(
            text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW, reply_markup=buttons
        )
        await cb.answer()
        return

    if action == "dc":
        item = _find_plugin(arg)
        if not item:
            await cb.answer("Plugin not found.", show_alert=True)
            return
        if item["protected"]:
            await cb.answer("Core plugin cannot be deleted.", show_alert=True)
            return

        try:
            item["path"].unlink()
        except OSError as exc:
            await cb.answer(f"Delete failed: {exc}", show_alert=True)
            return

        text, buttons = _render_list(
            1, notice=f"Deleted {item['name']}. Tap Restart to unload.", has_buttons=True
        )
        await cb.edit_message_text(
            text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW, reply_markup=buttons
        )
        await cb.answer("Deleted.")
        return

    await cb.answer()


@command(
    name="plugins",
    pattern=r"^\.\s*plugins$",
    usage=".plugins",
    description="Interactive plugin manager (enable, disable, delete, restart).",
)
async def plugins_handler(client: Client, message: Message) -> None:
    if is_helper_enabled():
        ok = await send_inline(
            client,
            message.chat.id,
            "pm:list:1",
            reply_to=message.reply_to_message_id,
        )
        if ok:
            await message.delete()
            return

    text, _ = _render_list(1, has_buttons=False)
    await message.edit_text(
        text, parse_mode=enums.ParseMode.HTML, link_preview_options=_NO_PREVIEW
    )
