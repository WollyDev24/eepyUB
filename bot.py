import asyncio
import importlib
import logging
import os
import pkgutil
import sys
from pathlib import Path

from dotenv import load_dotenv
from pyrogram import Client, enums, idle

from plugins import get_commands, register_all
from plugins.inline import setup_helper

BASE_DIR = Path(__file__).resolve().parent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("userbot")


def secure_secret_files() -> None:
    """Enforce 0600 permissions on .env and any session files."""
    targets: list[Path] = [BASE_DIR / ".env", *BASE_DIR.glob("*.session*")]
    for path in targets:
        if path.is_file():
            try:
                path.chmod(0o600)
            except OSError as exc:
                logger.warning("Could not chmod 600 %s: %s", path.name, exc)


def load_config() -> tuple[int, str]:
    """Load and validate Telegram API credentials from .env."""
    env_path = BASE_DIR / ".env"
    if env_path.is_file():
        load_dotenv(env_path)

    raw_api_id = os.getenv("TG_API_ID", "").strip()
    api_hash = os.getenv("TG_API_HASH", "").strip()

    if not raw_api_id or not api_hash:
        logger.error(
            "Missing TG_API_ID or TG_API_HASH. Copy .env.example to .env and fill in your credentials from https://my.telegram.org."
        )
        sys.exit(1)

    try:
        api_id = int(raw_api_id)
    except ValueError:
        logger.error("TG_API_ID must be an integer, got %r.", raw_api_id)
        sys.exit(1)

    return api_id, api_hash


def load_plugins() -> None:
    """Auto-discover and import plugin modules from plugins/."""
    plugins_dir = BASE_DIR / "plugins"
    for module_info in pkgutil.iter_modules([str(plugins_dir)]):
        name = module_info.name
        if name.startswith("_") or name in ("registry", "inline"):
            continue
        importlib.import_module(f"plugins.{name}")
        logger.info("Loaded plugin: plugins.%s", name)


async def main() -> None:
    api_id, api_hash = load_config()
    secure_secret_files()

    app = Client(
        str(BASE_DIR / "my_userbot_kuri"),
        api_id=api_id,
        api_hash=api_hash,
        parse_mode=enums.ParseMode.MARKDOWN,
    )

    load_plugins()
    register_all(app)
    logger.info("Registered %d command(s).", len(get_commands()))

    await app.start()
    secure_secret_files()

    me = await app.get_me()
    username = f"@{me.username}" if getattr(me, "username", None) else "(no username)"
    logger.info("Userbot connected as %s %s (id=%s).", me.first_name, username, me.id)

    helper: Client | None = None
    helper_token = os.getenv("TG_HELPER_BOT_TOKEN", "").strip()
    if helper_token:
        helper = Client(
            str(BASE_DIR / "helper_bot_kuri"),
            api_id=api_id,
            api_hash=api_hash,
            bot_token=helper_token,
            parse_mode=enums.ParseMode.MARKDOWN,
        )
        await helper.start()
        secure_secret_files()
        helper_me = await helper.get_me()
        setup_helper(helper, helper_me.username, me.id)
        logger.info(
            "Helper bot connected as @%s (id=%s).", helper_me.username, helper_me.id
        )
    else:
        logger.info("TG_HELPER_BOT_TOKEN not set; running without inline helper bot.")

    try:
        await idle()
    finally:
        if helper is not None:
            await helper.stop()
        await app.stop()


if __name__ == "__main__":
    asyncio.run(main())
