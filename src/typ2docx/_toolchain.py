"""Resolve external executables without relying on the source checkout."""

import os
import re
import shutil
import subprocess
from pathlib import Path

from .model import ConfigurationError


def tool_version(executable: str) -> tuple[int, int, int]:
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, encoding="utf-8", check=True
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ConfigurationError(f"Cannot run {executable}: {exc}") from exc
    match = re.search(r"(?<!\d)(\d+)\.(\d+)(?:\.(\d+))?", result.stdout.partition("\n")[0])
    if not match:
        raise ConfigurationError(f"Could not read the version of {executable}.")
    return tuple(int(part or 0) for part in match.groups())


def resolve_tool(name: str, requested: str | None, minimum: tuple[int, int, int]) -> str:
    explicit = requested or os.environ.get(f"TYP2DOCX_{name.upper()}")
    if explicit:
        path = Path(explicit).expanduser()
        candidates = [str(path.resolve()) if path.is_file() else shutil.which(explicit)]
    else:
        candidates = [shutil.which(name)]
        if os.name == "nt" and (local := os.environ.get("LOCALAPPDATA")):
            user_tool = Path(local) / "typ2docx" / "bin" / f"{name}.exe"
            if user_tool.is_file():
                candidates.append(str(user_tool))
    found = []
    for executable in dict.fromkeys(candidates):
        if executable:
            version = tool_version(executable)
            if version >= minimum:
                return executable
            found.append(f"{executable} ({'.'.join(map(str, version))})")
    required = ".".join(map(str, minimum)).removesuffix(".0")
    details = f" Found: {', '.join(found)}." if found else ""
    raise ConfigurationError(
        f"{name} {required} or newer is required.{details} "
        f"Install it on PATH or set --{name} / TYP2DOCX_{name.upper()}."
    )
