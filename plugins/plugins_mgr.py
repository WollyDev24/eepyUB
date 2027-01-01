import asyncio
import html
import importlib
import logging
import math
import os
import py_compile
import re
import sys
import urllib.error
import urllib.request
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

from .inline import (
    callback_query,
    inline_query,
    is_helper_enabled,
    register_inline_module,
    send_inline,
    unregister_inline_module,
)
from .registry import command, get_commands, register_module, unregister_module

logger = logging.getLogger("userbot.plugins_mgr")

PLUGINS_DIR = Path(__file__).resolve().parent
SERVICE_NAME = "tg-userbot.service"
PAGE_SIZE = 6
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
PLUGINS_REPO_RAW = "https://raw.githubusercontent.com/WollyDev24/eepyUB-plugins/main/"

INFRA_FILES = {"__init__.py", "registry.py", "inline.py"}
PROTECTED_FILES = INFRA_FILES | {"help.py", "plugin.py", "plugins_mgr.py"}
NO_UNLOAD = {"__init__", "registry", "inline", "plugins_mgr", "help"}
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


def _fetch_remote_plugin_sync(stem: str) -> bytes | None:
    url = f"{PLUGINS_REPO_RAW}{stem}.py"
    req = urllib.request.Request(url, headers={"User-Agent": "eepyUB/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            if resp.status == 200:
                return resp.read(512_000)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    return None


async def _hot_load_plugin(stem: str, allow_remote: bool = True) -> tuple[str, list[str]]:
    """Compile-check and hot-load or hot-reload plugins/<stem>.py."""
    if not _STEM_RE.match(stem) or f"{stem}.py" in INFRA_FILES:
        raise ValueError(f"Invalid or protected plugin name: {stem}")

    py_path = PLUGINS_DIR / f"{stem}.py"
    disabled_path = PLUGINS_DIR / f"{stem}.py.disabled"
    source_note = ""

    if not py_path.is_file():
        if disabled_path.is_file():
            disabled_path.rename(py_path)
            source_note = " (re-enabled)"
        elif allow_remote:
            data = await asyncio.to_thread(_fetch_remote_plugin_sync, stem)
            if data is None:
                raise FileNotFoundError(
                    f"Plugin '{stem}.py' not found locally or in WollyDev24/eepyUB-plugins."
                )
            py_path.write_bytes(data)
            source_note = " (downloaded from eepyUB-plugins)"
        else:
            raise FileNotFoundError(f"Plugin '{stem}.py' not found locally.")

    # Compile-check before unloading any currently active version.
    py_compile.compile(str(py_path), doraise=True)

    mod_name = f"plugins.{stem}"
    was_loaded = mod_name in sys.modules
    if was_loaded:
        unregister_module(mod_name)
        unregister_inline_module(mod_name)
        sys.modules.pop(mod_name, None)

    importlib.invalidate_caches()
    importlib.import_module(mod_name)
    cmds = register_module(mod_name)
    inline_count = register_inline_module(mod_name)

    verb = "Reloaded" if was_loaded else "Loaded"
    if inline_count:
        source_note += f" (+{inline_count} inline)"
    return f"{verb}{source_note}", cmds


@command(
    name="load",
    pattern=r"^\.\s*load(?:\s+(\S+))?$",
    usage=".load <name>",
    description="Hot-load or reload a plugin (fetches from eepyUB-plugins if missing).",
)
async def load_plugin_handler(client: Client, message: Message) -> None:
    raw = (message.matches[0].group(1) or "").strip() if message.matches else ""
    stem = raw.removesuffix(".py").strip()
    if not stem:
        await message.edit_text(
            "💫 <code>Plugin Loader</code>\n\n"
            "<b>Usage:</b> <code>.load &lt;name&gt;</code>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    try:
        action, cmds = await _hot_load_plugin(stem, allow_remote=True)
    except Exception as exc:
        await message.edit_text(
            f"❌ <code>Load Failed</code>: <b>{html.escape(stem)}</b>\n\n"
            f"<blockquote>{html.escape(str(exc))}</blockquote>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    cmd_list = ", ".join(f"<code>{html.escape(c)}</code>" for c in cmds) if cmds else "<i>none</i>"
    await message.edit_text(
        f"✅ <b>{html.escape(action)}:</b> <code>{html.escape(stem)}.py</code>\n\n"
        f"<blockquote><b>Commands:</b> {cmd_list}</blockquote>",
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=_NO_PREVIEW,
    )


@command(
    name="reload",
    pattern=r"^\.\s*reload(?:\s+(\S+))?$",
    usage=".reload <name>",
    description="Hot-reload a plugin from disk without restarting.",
)
async def reload_plugin_handler(client: Client, message: Message) -> None:
    raw = (message.matches[0].group(1) or "").strip() if message.matches else ""
    stem = raw.removesuffix(".py").strip()
    if not stem:
        await message.edit_text(
            "💫 <code>Plugin Reloader</code>\n\n"
            "<b>Usage:</b> <code>.reload &lt;name&gt;</code>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    try:
        action, cmds = await _hot_load_plugin(stem, allow_remote=False)
    except Exception as exc:
        await message.edit_text(
            f"❌ <code>Reload Failed</code>: <b>{html.escape(stem)}</b>\n\n"
            f"<blockquote>{html.escape(str(exc))}</blockquote>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    cmd_list = ", ".join(f"<code>{html.escape(c)}</code>" for c in cmds) if cmds else "<i>none</i>"
    await message.edit_text(
        f"🔄 <b>{html.escape(action)}:</b> <code>{html.escape(stem)}.py</code>\n\n"
        f"<blockquote><b>Commands:</b> {cmd_list}</blockquote>",
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=_NO_PREVIEW,
    )


@command(
    name="unload",
    pattern=r"^\.\s*unload(?:\s+(\S+))?$",
    usage=".unload <name>",
    description="Hot-unload a plugin without restarting.",
)
async def unload_plugin_handler(client: Client, message: Message) -> None:
    raw = (message.matches[0].group(1) or "").strip() if message.matches else ""
    stem = raw.removesuffix(".py").strip()
    if not stem:
        await message.edit_text(
            "💫 <code>Plugin Unloader</code>\n\n"
            "<b>Usage:</b> <code>.unload &lt;name&gt;</code>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    if not _STEM_RE.match(stem) or stem in NO_UNLOAD:
        await message.edit_text(
            f"⚠️ <code>{html.escape(stem)}</code> is a core module and cannot be unloaded.",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
        return

    mod_name = f"plugins.{stem}"
    removed = unregister_module(mod_name)
    unregister_inline_module(mod_name)
    sys.modules.pop(mod_name, None)

    if removed:
        await message.edit_text(
            f"⏸️ <b>Unloaded:</b> <code>{html.escape(stem)}.py</code>\n\n"
            f"<i>Run <code>.load {html.escape(stem)}</code> to bring it back.</i>",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
    else:
        await message.edit_text(
            f"ℹ️ <code>{html.escape(stem)}</code> is not currently loaded.",
            parse_mode=enums.ParseMode.HTML,
            link_preview_options=_NO_PREVIEW,
        )
