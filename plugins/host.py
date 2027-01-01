import os
import platform
import socket
from pathlib import Path

from pyrogram import Client
from pyrogram.types import Message

from .registry import command


def _get_os_name() -> str:
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        try:
            for line in os_release.read_text(encoding="utf-8").splitlines():
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return f"{platform.system()} {platform.release()}"


def _get_uptime() -> str:
    uptime_file = Path("/proc/uptime")
    if uptime_file.is_file():
        try:
            total_seconds = int(float(uptime_file.read_text(encoding="utf-8").split()[0]))
            days, remainder = divmod(total_seconds, 86400)
            hours, remainder = divmod(remainder, 3600)
            minutes, seconds = divmod(remainder, 60)
            parts: list[str] = []
            if days:
                parts.append(f"{days}d")
            if hours:
                parts.append(f"{hours}h")
            if minutes or not parts:
                parts.append(f"{minutes}m")
            if not days and not hours:
                parts.append(f"{seconds}s")
            return " ".join(parts)
        except (OSError, ValueError, IndexError):
            pass
    return "N/A"


def _get_memory() -> str:
    meminfo_file = Path("/proc/meminfo")
    if meminfo_file.is_file():
        try:
            values: dict[str, int] = {}
            for line in meminfo_file.read_text(encoding="utf-8").splitlines():
                if ":" in line:
                    key, rest = line.split(":", 1)
                    if key in ("MemTotal", "MemAvailable"):
                        values[key] = int(rest.strip().split()[0])
            total_kb = values.get("MemTotal")
            avail_kb = values.get("MemAvailable")
            if total_kb and avail_kb is not None:
                used_kb = total_kb - avail_kb
                used_gib = used_kb / (1024 * 1024)
                total_gib = total_kb / (1024 * 1024)
                pct = round((used_kb / total_kb) * 100)
                return f"{used_gib:.2f} / {total_gib:.2f} GiB ({pct}%)"
        except (OSError, ValueError, IndexError):
            pass
    return "N/A"


def _get_load() -> str:
    try:
        one, five, fifteen = os.getloadavg()
        return f"{one:.2f}, {five:.2f}, {fifteen:.2f}"
    except OSError:
        return "N/A"


@command(
    name="host",
    pattern=r"^\.\s*host$",
    usage=".host",
    description="Show host machine and system stats.",
)
async def host_handler(client: Client, message: Message) -> None:
    hostname = socket.gethostname()
    os_name = _get_os_name()
    kernel = platform.release()
    arch = platform.machine()
    py_ver = platform.python_version()
    uptime = _get_uptime()
    load = _get_load()
    memory = _get_memory()

    text = "\n".join(
        [
            "**Host Info**",
            "",
            f"**Hostname:** `{hostname}`",
            f"**OS:** `{os_name}`",
            f"**Kernel:** `{kernel}` (`{arch}`)",
            f"**Python:** `{py_ver}`",
            f"**Uptime:** `{uptime}`",
            f"**Load:** `{load}`",
            f"**Memory:** `{memory}`",
        ]
    )
    await message.edit_text(text)
