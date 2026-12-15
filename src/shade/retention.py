"""Old session folders are deleted after a number of days, if the user asks for it.

Transcripts hold what the other side said: they should not pile up forever.
Only folders Shade made are touched: a name like 2026-12-15_10-30_<profile>
and a transcript.md or hints.md inside.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

_SESSION_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2})_")
_SESSION_FILES = ("transcript.md", "hints.md")


def session_started(folder: Path) -> datetime | None:
    """When a Shade session folder was started, from its name; None for other folders."""
    m = _SESSION_NAME.match(folder.name)
    if not m or not folder.is_dir() or not any((folder / f).is_file() for f in _SESSION_FILES):
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d_%H-%M")
    except ValueError:
        return None


def prune_sessions(root: Path, keep_days: int, now: datetime, active: Path | None = None) -> list[Path]:
    """Delete session folders started more than `keep_days` days before `now`
    (0 keeps everything). The running session is never deleted. Returns what was deleted."""
    root = Path(root)
    if keep_days <= 0 or not root.is_dir():
        return []
    cutoff = now - timedelta(days=keep_days)
    active = active.resolve() if active is not None else None
    deleted = []
    for folder in sorted(root.iterdir()):
        started = session_started(folder)
        if started is None or started >= cutoff or folder.resolve() == active:
            continue
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            deleted.append(folder)
    return deleted
