"""shade.log: what went wrong, for a windowed Shade.exe that has no console.

Errors nobody caught (in the UI thread, in worker threads, in Qt slots), Python
warnings, failed hints and the messages the tray shows go here; a hard crash in
native code leaves its stack here too. Never the transcript, hints or API keys.
"""

from __future__ import annotations

import contextlib
import faulthandler
import logging
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

LOG_FILE = Path("shade.log")
MAX_BYTES = 1_000_000  # at startup a bigger log becomes shade.log.1 (the one before is dropped)
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("shade")
_listeners: list[Callable[[str], None]] = []
_handler: logging.FileHandler | None = None


def on_error(listener: Callable[[str], None]) -> None:
    """Call listener(short message) on every uncaught error (from any thread)."""
    _listeners.append(listener)


def _report(exc_type, exc, tb, where: str) -> None:
    log.error("Uncaught error in %s", where, exc_info=(exc_type, exc, tb))
    message = f"{exc_type.__name__}: {exc}" if str(exc) else exc_type.__name__
    for listener in list(_listeners):
        try:
            listener(message)
        except Exception:  # a broken listener must not hide the error itself
            log.exception("Error listener failed")


def _excepthook(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    _report(exc_type, exc, tb, "the main thread")  # Qt slots end up here too


def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is SystemExit:
        return
    name = args.thread.name if args.thread else "a thread"
    _report(args.exc_type, args.exc_value, args.exc_traceback, name)


def setup(path: Path = LOG_FILE, version: str = "") -> Path:
    """Start logging to path and catch every uncaught error. Returns the log's path."""
    global _handler
    path = Path(path)
    if path.exists() and path.stat().st_size > MAX_BYTES:
        with contextlib.suppress(OSError):  # a running Shade has it open: keep appending
            os.replace(path, path.with_name(path.name + ".1"))
    if _handler is not None:
        shutdown()
    _handler = logging.FileHandler(path, encoding="utf-8")
    _handler.setFormatter(logging.Formatter(FORMAT))
    root = logging.getLogger()
    root.addHandler(_handler)
    root.setLevel(logging.WARNING)  # libraries: only problems (no request lines)
    log.setLevel(logging.INFO)  # Shade itself: also what it did
    logging.captureWarnings(True)
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
    faulthandler.enable(_handler.stream)  # native crashes: the stack of every thread
    if sys.stderr is None:  # windowed exe: libraries that print warnings would fail
        sys.stderr = _handler.stream
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 (for the whole run)
    log.info("Shade %s started", version or "?")
    return path.resolve()


def shutdown() -> None:
    """Undo setup (for tests)."""
    global _handler
    if _handler is None:
        return
    faulthandler.disable()
    if sys.stderr is _handler.stream:
        sys.stderr = None
    sys.excepthook = sys.__excepthook__
    threading.excepthook = threading.__excepthook__
    logging.getLogger().removeHandler(_handler)
    _handler.close()
    _handler = None
    _listeners.clear()


def log_path() -> Path | None:
    """The file being written, or None before setup."""
    return Path(_handler.baseFilename) if _handler is not None else None
