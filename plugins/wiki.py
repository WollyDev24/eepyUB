import asyncio
import html
import json
import urllib.error
import urllib.parse
import urllib.request

from pyrogram import Client, enums
from pyrogram.types import LinkPreviewOptions, Message

from .registry import command

_USER_AGENT = "eepyUB/1.0 (https://github.com/; personal userbot)"


def _http_get_json(url: str) -> dict | list:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wiki_sync(query: str) -> tuple[str, str, str]:
    slug = urllib.parse.quote(query.strip().replace(" ", "_"), safe="")
    try:
        data = _http_get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        search_url = (
            "https://en.wikipedia.org/w/api.php?"
            + urllib.parse.urlencode(
                {"action": "opensearch", "search": query, "limit": 1, "format": "json"}
            )
        )
        results = _http_get_json(search_url)
        if not results or len(results) < 2 or not results[1]:
            raise ValueError(f"No Wikipedia article found for '{query}'.")
        best_slug = urllib.parse.quote(results[1][0].replace(" ", "_"), safe="")
        data = _http_get_json(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{best_slug}"
        )

    title = data.get("title") or query
    extract = (data.get("extract") or "").strip()
    page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
    if not extract:
        raise ValueError(f"No summary available for '{title}'.")
    return title, extract, page_url


def _clean_ud_text(text: str) -> str:
    return text.replace("[", "").replace("]", "").strip()


def _dict_sync(term: str) -> tuple[str, str, str, int, int, str]:
    query = urllib.parse.urlencode({"term": term.strip()})
    data = _http_get_json(f"https://api.urbandictionary.com/v0/define?{query}")
    entries = data.get("list") or []
    if not entries:
        raise ValueError(f"No Urban Dictionary definition found for '{term}'.")

    top = entries[0]
    word = top.get("word") or term
    definition = _clean_ud_text(top.get("definition") or "")
    example = _clean_ud_text(top.get("example") or "")
    thumbs_up = int(top.get("thumbs_up") or 0)
    thumbs_down = int(top.get("thumbs_down") or 0)
    permalink = top.get("permalink") or ""

    if not definition:
        raise ValueError(f"Empty definition returned for '{term}'.")
    return word, definition, example, thumbs_up, thumbs_down, permalink


@command(
    name="wiki",
    pattern=r"^\.\s*wiki(?:\s+(.+))?$",
    usage=".wiki <query> | reply .wiki",
    description="Fetch a short Wikipedia summary.",
)
async def wiki_handler(client: Client, message: Message) -> None:
    query = (message.matches[0].group(1) or "").strip() if message.matches else ""
    if not query and message.reply_to_message:
        query = (message.reply_to_message.text or message.reply_to_message.caption or "").strip()

    if not query:
        await message.edit_text("**Usage:** `.wiki <query>` or reply to a message with `.wiki`.")
        return

    await message.edit_text(f"Searching Wikipedia for `{query}`...")
    try:
        title, extract, page_url = await asyncio.to_thread(_wiki_sync, query)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        await message.edit_text(f"**Wiki lookup failed:** `{exc}`")
        return

    if len(extract) > 1500:
        extract = extract[:1500].rstrip() + "..."

    footer = f"\n\n{page_url}" if page_url else ""
    await message.edit_text(f"**{title}**\n\n{extract}{footer}")


@command(
    name="dict",
    pattern=r"^\.\s*dict(?:\s+(.+))?$",
    usage=".dict <term> | reply .dict",
    description="Look up a term on Urban Dictionary.",
)
async def dict_handler(client: Client, message: Message) -> None:
    term = (message.matches[0].group(1) or "").strip() if message.matches else ""
    if not term and message.reply_to_message:
        term = (message.reply_to_message.text or message.reply_to_message.caption or "").strip()

    if not term:
        await message.edit_text("**Usage:** `.dict <term>` or reply to a message with `.dict`.")
        return

    await message.edit_text(f"Looking up `{term}` on Urban Dictionary...")
    try:
        word, definition, example, thumbs_up, thumbs_down, permalink = (
            await asyncio.to_thread(_dict_sync, term)
        )
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError) as exc:
        await message.edit_text(f"**Urban Dictionary lookup failed:** `{exc}`")
        return

    if len(definition) > 1500:
        definition = definition[:1500].rstrip() + "..."
    if len(example) > 500:
        example = example[:500].rstrip() + "..."

    safe_word = html.escape(word)
    safe_def = html.escape(definition)
    if permalink:
        safe_url = html.escape(permalink, quote=True)
        term_html = f'<a href="{safe_url}">{safe_word}</a>'
    else:
        term_html = f"<b>{safe_word}</b>"

    parts = [
        f"📖 <code>Urban</code> Definition for: {term_html}",
        "",
        f"<b>Meaning:</b>\n<blockquote>{safe_def}</blockquote>",
    ]
    if example:
        safe_example = html.escape(example)
        parts.extend(["", f"<b>Example:</b>\n<blockquote>{safe_example}</blockquote>"])

    await message.edit_text(
        "\n".join(parts),
        parse_mode=enums.ParseMode.HTML,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
