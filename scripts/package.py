"""Shared checks for staged files and deployment artifacts. Never print matched strings."""

import re
from pathlib import Path

from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
secrets = [
    v.encode()
    for k, v in dotenv_values(root / ".env", interpolate=False).items()
    if v and len(v) > 7 and re.search("KEY|SECRET|TOKEN|PASSWORD", k)
]
pattern = re.compile(
    rb"(?:(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{35}|gh[pousr]_[a-zA-Z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[\w-]{20,}\.eyJ[\w-]{20,}\.)"
)


def scan(name, data):
    p = Path(name)
    if (
        p.is_absolute()
        or ".." in p.parts
        or any(
            a in {".aws", ".aws-sam", ".git", "node_modules", ".venv", "__pycache__"}
            for a in p.parts
        )
        or (p.name.startswith(".env") and name != ".env.example")
        or p.suffix.lower()
        in (
            ".db",
            ".pem",
            ".pyc",
            ".key",
            ".zip",
            ".sqlite3",
            ".sqlite",
            ".log",
            ".p12",
            ".pfx",
        )
        or p.name.endswith(("-wal", "-shm", "-journal"))
        or p.name == "credentials"
    ):
        raise SystemExit("Unsafe filename excluded. Review input.")
    if pattern.search(data) or any(v in data for v in secrets):
        raise SystemExit("Sensitive content detected. Packaging stopped.")
