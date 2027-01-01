from dataclasses import dataclass
from typing import Callable

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler


@dataclass(frozen=True)
class CommandInfo:
    name: str
    pattern: str
    usage: str
    description: str
    handler: Callable


_COMMANDS: dict[str, CommandInfo] = {}
_EXTRA_HANDLERS: list[tuple[object, Callable]] = []


def command(name: str, pattern: str, usage: str, description: str):
    """Decorator to register an outgoing dot-command handler."""

    def decorator(func: Callable) -> Callable:
        _COMMANDS[name] = CommandInfo(
            name=name,
            pattern=pattern,
            usage=usage,
            description=description,
            handler=func,
        )
        return func

    return decorator


def on_event(flt):
    """Decorator to register a non-command Pyrogram/Kurigram MessageHandler filter."""

    def decorator(func: Callable) -> Callable:
        _EXTRA_HANDLERS.append((flt, func))
        return func

    return decorator


def get_commands() -> list[CommandInfo]:
    """Return all registered commands sorted alphabetically by name."""
    return sorted(_COMMANDS.values(), key=lambda cmd: cmd.name)


def register_all(client: Client) -> None:
    """Attach all registered command and event handlers to the Kurigram client."""
    for cmd in get_commands():
        client.add_handler(
            MessageHandler(cmd.handler, filters.me & filters.regex(cmd.pattern))
        )
    for flt, handler in _EXTRA_HANDLERS:
        client.add_handler(MessageHandler(handler, flt))
