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


_app_client: Client | None = None
_COMMANDS: dict[str, CommandInfo] = {}
_MODULE_COMMANDS: dict[str, set[str]] = {}
_MODULE_EXTRA: dict[str, list[tuple[object, Callable]]] = {}
_MODULE_HANDLERS: dict[str, list[tuple[MessageHandler, int]]] = {}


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
        _MODULE_COMMANDS.setdefault(func.__module__, set()).add(name)
        return func

    return decorator


def on_event(flt):
    """Decorator to register a non-command Pyrogram/Kurigram MessageHandler filter."""

    def decorator(func: Callable) -> Callable:
        _MODULE_EXTRA.setdefault(func.__module__, []).append((flt, func))
        return func

    return decorator


def get_commands() -> list[CommandInfo]:
    """Return all registered commands sorted alphabetically by name."""
    return sorted(_COMMANDS.values(), key=lambda cmd: cmd.name)


def register_module(module_name: str) -> list[str]:
    """Attach all handlers belonging to module_name to the active Kurigram client."""
    if _app_client is None:
        return []

    usages: list[str] = []
    live: list[tuple[MessageHandler, int]] = _MODULE_HANDLERS.setdefault(module_name, [])

    # Commands live in group 0; passive @on_event listeners live in group 1 so
    # they never swallow outgoing commands in Kurigram's per-group dispatch.
    for cmd_name in sorted(_MODULE_COMMANDS.get(module_name, ())):
        cmd = _COMMANDS.get(cmd_name)
        if not cmd:
            continue
        h = MessageHandler(cmd.handler, filters.me & filters.regex(cmd.pattern))
        _app_client.add_handler(h, group=0)
        live.append((h, 0))
        usages.append(cmd.usage)

    for flt, handler in _MODULE_EXTRA.get(module_name, ()):
        h = MessageHandler(handler, flt)
        _app_client.add_handler(h, group=1)
        live.append((h, 1))

    return usages


def unregister_module(module_name: str) -> bool:
    """Detach and forget all commands and event handlers belonging to module_name."""
    removed = False
    if _app_client is not None:
        for h, grp in _MODULE_HANDLERS.pop(module_name, []):
            try:
                _app_client.remove_handler(h, group=grp)
                removed = True
            except ValueError:
                pass
    else:
        _MODULE_HANDLERS.pop(module_name, None)

    for cmd_name in _MODULE_COMMANDS.pop(module_name, set()):
        _COMMANDS.pop(cmd_name, None)
        removed = True

    if _MODULE_EXTRA.pop(module_name, None):
        removed = True

    return removed


def register_all(client: Client) -> None:
    """Attach all registered command and event handlers to the Kurigram client."""
    global _app_client
    _app_client = client
    modules = sorted(set(_MODULE_COMMANDS.keys()) | set(_MODULE_EXTRA.keys()))
    for mod in modules:
        register_module(mod)
