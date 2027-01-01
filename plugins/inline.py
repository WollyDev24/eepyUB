import logging
from typing import Callable

from pyrogram import Client, filters
from pyrogram.handlers import CallbackQueryHandler, InlineQueryHandler
from pyrogram.types import ReplyParameters

logger = logging.getLogger("userbot.inline")

_helper_client: Client | None = None
_helper_username: str | None = None
_owner_id: int | None = None

_MODULE_INLINE_SPECS: dict[str, list[tuple[str, Callable]]] = {}
_MODULE_CALLBACK_SPECS: dict[str, list[tuple[str, Callable]]] = {}
_MODULE_LIVE_HANDLERS: dict[str, list[InlineQueryHandler | CallbackQueryHandler]] = {}


def inline_query(pattern: str):
    """Decorator to register an inline query handler on the helper bot."""

    def decorator(func: Callable) -> Callable:
        _MODULE_INLINE_SPECS.setdefault(func.__module__, []).append((pattern, func))
        return func

    return decorator


def callback_query(pattern: str | bytes):
    """Decorator to register a callback button handler on the helper bot."""
    pat_str = pattern.decode() if isinstance(pattern, bytes) else pattern

    def decorator(func: Callable) -> Callable:
        _MODULE_CALLBACK_SPECS.setdefault(func.__module__, []).append((pat_str, func))
        return func

    return decorator


def is_helper_enabled() -> bool:
    return bool(_helper_client and _helper_username)


def get_owner_id() -> int | None:
    return _owner_id


def register_inline_module(module_name: str) -> int:
    """Attach inline and callback handlers for module_name to the helper bot."""
    if _helper_client is None:
        return 0

    live = _MODULE_LIVE_HANDLERS.setdefault(module_name, [])
    count = 0

    for pattern, handler in _MODULE_INLINE_SPECS.get(module_name, ()):

        async def _wrapped_inline(client: Client, query, _h=handler, _p=pattern) -> None:
            sender_id = query.from_user.id if query.from_user else None
            if sender_id != _owner_id:
                logger.info("Ignoring inline query %r from non-owner %s", query.query, sender_id)
                return
            logger.info("Inline query %r from owner %s -> %s", query.query, sender_id, _p)
            await _h(client, query)

        h = InlineQueryHandler(_wrapped_inline, filters.regex(pattern))
        _helper_client.add_handler(h)
        live.append(h)
        count += 1

    for pattern, handler in _MODULE_CALLBACK_SPECS.get(module_name, ()):

        async def _wrapped_callback(client: Client, cb, _h=handler) -> None:
            sender_id = cb.from_user.id if cb.from_user else None
            if sender_id != _owner_id:
                await cb.answer("Not your bot!", show_alert=True)
                return
            await _h(client, cb)

        h = CallbackQueryHandler(_wrapped_callback, filters.regex(pattern))
        _helper_client.add_handler(h)
        live.append(h)
        count += 1

    return count


def unregister_inline_module(module_name: str) -> None:
    """Detach and forget all inline/callback handlers belonging to module_name."""
    if _helper_client is not None:
        for h in _MODULE_LIVE_HANDLERS.pop(module_name, []):
            try:
                _helper_client.remove_handler(h)
            except ValueError:
                pass
    else:
        _MODULE_LIVE_HANDLERS.pop(module_name, None)

    _MODULE_INLINE_SPECS.pop(module_name, None)
    _MODULE_CALLBACK_SPECS.pop(module_name, None)


def setup_helper(helper_client: Client, helper_username: str, owner_id: int) -> None:
    """Attach registered inline and callback handlers to the helper bot client."""
    global _helper_client, _helper_username, _owner_id
    _helper_client = helper_client
    _helper_username = helper_username
    _owner_id = owner_id

    modules = sorted(set(_MODULE_INLINE_SPECS.keys()) | set(_MODULE_CALLBACK_SPECS.keys()))
    inline_count = 0
    callback_count = 0
    for mod in modules:
        inline_count += len(_MODULE_INLINE_SPECS.get(mod, ()))
        callback_count += len(_MODULE_CALLBACK_SPECS.get(mod, ()))
        register_inline_module(mod)

    logger.info(
        "Attached %d inline handler(s) and %d callback handler(s) to @%s.",
        inline_count,
        callback_count,
        helper_username,
    )


async def send_inline(
    user_client: Client,
    chat_id: int | str,
    query: str,
    reply_to: int | None = None,
) -> bool:
    """Trigger the helper bot inline and post its first result into chat_id."""
    if not is_helper_enabled():
        logger.warning("send_inline skipped: helper not enabled (query=%r)", query)
        return False
    try:
        results = await user_client.get_inline_bot_results(_helper_username, query)
        if not results or not results.results:
            logger.warning(
                "send_inline got empty results for query %r from @%s",
                query,
                _helper_username,
            )
            return False
        reply_params = ReplyParameters(message_id=reply_to) if reply_to else None
        await user_client.send_inline_bot_result(
            chat_id,
            results.query_id,
            results.results[0].id,
            reply_parameters=reply_params,
        )
        return True
    except Exception as exc:
        logger.warning("Inline send failed for query %r: %s", query, exc, exc_info=True)
        return False
