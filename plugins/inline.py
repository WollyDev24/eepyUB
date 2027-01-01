import logging
from typing import Callable

from pyrogram import Client, filters
from pyrogram.handlers import CallbackQueryHandler, InlineQueryHandler
from pyrogram.types import ReplyParameters

logger = logging.getLogger("userbot.inline")

_helper_client: Client | None = None
_helper_username: str | None = None
_owner_id: int | None = None

_INLINE_HANDLERS: list[tuple[str, Callable]] = []
_CALLBACK_HANDLERS: list[tuple[str, Callable]] = []


def inline_query(pattern: str):
    """Decorator to register an inline query handler on the helper bot."""

    def decorator(func: Callable) -> Callable:
        _INLINE_HANDLERS.append((pattern, func))
        return func

    return decorator


def callback_query(pattern: str | bytes):
    """Decorator to register a callback button handler on the helper bot."""
    pat_str = pattern.decode() if isinstance(pattern, bytes) else pattern

    def decorator(func: Callable) -> Callable:
        _CALLBACK_HANDLERS.append((pat_str, func))
        return func

    return decorator


def is_helper_enabled() -> bool:
    return bool(_helper_client and _helper_username)


def get_owner_id() -> int | None:
    return _owner_id


def setup_helper(helper_client: Client, helper_username: str, owner_id: int) -> None:
    """Attach registered inline and callback handlers to the helper bot client."""
    global _helper_client, _helper_username, _owner_id
    _helper_client = helper_client
    _helper_username = helper_username
    _owner_id = owner_id

    for pattern, handler in _INLINE_HANDLERS:

        async def _wrapped_inline(client: Client, query, _h=handler, _p=pattern) -> None:
            sender_id = query.from_user.id if query.from_user else None
            if sender_id != _owner_id:
                logger.info("Ignoring inline query %r from non-owner %s", query.query, sender_id)
                return
            logger.info("Inline query %r from owner %s -> %s", query.query, sender_id, _p)
            await _h(client, query)

        helper_client.add_handler(
            InlineQueryHandler(_wrapped_inline, filters.regex(pattern))
        )

    for pattern, handler in _CALLBACK_HANDLERS:

        async def _wrapped_callback(client: Client, cb, _h=handler) -> None:
            sender_id = cb.from_user.id if cb.from_user else None
            if sender_id != _owner_id:
                await cb.answer("Not your bot!", show_alert=True)
                return
            await _h(client, cb)

        helper_client.add_handler(
            CallbackQueryHandler(_wrapped_callback, filters.regex(pattern))
        )

    logger.info(
        "Attached %d inline handler(s) and %d callback handler(s) to @%s.",
        len(_INLINE_HANDLERS),
        len(_CALLBACK_HANDLERS),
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
