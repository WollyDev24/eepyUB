import asyncio
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from pyrogram import Client
from pyrogram.types import Message

from .registry import command

_LANG_RE = re.compile(r"^[a-zA-Z]{2,3}(?:-[a-zA-Z]{2,4})?$")
_PAIR_RE = re.compile(
    r"^([a-zA-Z]{2,4}(?:-[a-zA-Z]{2,4})?)(?::|->)([a-zA-Z]{2,3}(?:-[a-zA-Z]{2,4})?)$"
)
_MOBILE_RESULT_RE = re.compile(
    r'<div[^>]*class="result-container"[^>]*>(.*?)</div>', re.DOTALL
)
_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _parse_lang_spec(token: str) -> tuple[str, str] | None:
    pair_match = _PAIR_RE.match(token)
    if pair_match:
        return pair_match.group(1), pair_match.group(2)
    if _LANG_RE.match(token):
        return "auto", token
    return None


def _parse_args(raw_args: str, is_reply: bool) -> tuple[str, str, str | None]:
    args = raw_args.strip()
    if not args:
        return "auto", "en", None

    parts = args.split(None, 1)
    lang_spec = _parse_lang_spec(parts[0])

    if len(parts) == 1:
        if is_reply and lang_spec is not None:
            return lang_spec[0], lang_spec[1], None
        return "auto", "en", args

    if lang_spec is not None:
        return lang_spec[0], lang_spec[1], parts[1].strip()
    return "auto", "en", args


def _http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read().decode("utf-8")


def _translate_google_mobile(text: str, source: str, target: str) -> tuple[str, str]:
    query = urllib.parse.urlencode({"sl": source, "tl": target, "q": text})
    body = _http_get(f"https://translate.google.com/m?{query}")
    match = _MOBILE_RESULT_RE.search(body)
    if not match:
        raise ValueError("No translation found in response")
    return html.unescape(match.group(1)).strip(), source


def _translate_lingva(text: str, source: str, target: str) -> tuple[str, str]:
    src = urllib.parse.quote(source, safe="")
    dst = urllib.parse.quote(target, safe="")
    q = urllib.parse.quote(text, safe="")
    data = json.loads(_http_get(f"https://lingva.ml/api/v1/{src}/{dst}/{q}"))
    translated = (data.get("translation") or "").strip()
    if not translated:
        raise ValueError("Empty Lingva response")
    detected = data.get("info", {}).get("detectedSource") or source
    return translated, detected


def _translate_google_gtx(text: str, source: str, target: str) -> tuple[str, str]:
    query = urllib.parse.urlencode(
        {"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}
    )
    payload = json.loads(
        _http_get(f"https://translate.googleapis.com/translate_a/single?{query}")
    )
    segments = payload[0] or []
    translated = "".join(part[0] for part in segments if part and part[0]).strip()
    if not translated:
        raise ValueError("Empty GTX response")
    detected = payload[2] if len(payload) > 2 and isinstance(payload[2], str) else source
    return translated, detected


def _translate_mymemory(text: str, source: str, target: str) -> tuple[str, str]:
    if source == "auto":
        raise ValueError("MyMemory requires an explicit source language")
    query = urllib.parse.urlencode({"q": text, "langpair": f"{source}|{target}"})
    data = json.loads(_http_get(f"https://api.mymemory.translated.net/get?{query}"))
    if data.get("responseStatus") != 200:
        raise ValueError(data.get("responseDetails") or "MyMemory error")
    translated = (data.get("responseData", {}).get("translatedText") or "").strip()
    if not translated:
        raise ValueError("Empty MyMemory response")
    return translated, source


_PROVIDERS = (
    _translate_google_mobile,
    _translate_lingva,
    _translate_google_gtx,
    _translate_mymemory,
)


def _translate_sync(text: str, source: str, target: str) -> tuple[str, str]:
    last_error: Exception | None = None
    for provider in _PROVIDERS:
        try:
            return provider(text, source, target)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError) as exc:
            last_error = exc
    raise RuntimeError(str(last_error) if last_error else "All providers failed")


@command(
    name="tr",
    pattern=r"(?s)^\.\s*tr(?:\s+(.*))?$",
    usage=".tr [lang] <text> | reply .tr [lang]",
    description="Translate text or a replied message (defaults to en).",
)
async def translate_handler(client: Client, message: Message) -> None:
    raw_args = (message.matches[0].group(1) or "") if message.matches else ""
    replied = message.reply_to_message
    source, target, text = _parse_args(raw_args, replied is not None)

    if text is None and replied:
        text = (replied.text or replied.caption or "").strip()

    if not text:
        await message.edit_text(
            "**Usage:** `.tr [lang] <text>` or reply to a message with `.tr [lang]`.\n"
            "Examples: `.tr es Hello world`, `.tr ja:en こんにちは`"
        )
        return

    await message.edit_text("Translating...")
    try:
        translated, detected = await asyncio.to_thread(
            _translate_sync, text, source, target
        )
    except RuntimeError as exc:
        await message.edit_text(f"**Translation failed:** `{exc}`")
        return

    await message.edit_text(f"**Translation** (`{detected}` → `{target}`)\n\n{translated}")
