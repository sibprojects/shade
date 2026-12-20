"""Shade: real-time call assistant for Windows."""

import os
import sys


def frozen() -> bool:
    """True in the built Shade.exe (PyInstaller), False when run from source."""
    return bool(getattr(sys, "frozen", False))


def main() -> int:
    if frozen():
        # Shade.exe is portable: settings, profiles, sessions and .env live
        # next to it, wherever it was started from.
        os.chdir(os.path.dirname(sys.executable))
    if "--self-test" in sys.argv[1:]:
        from shade.self_test import run

        return run()

    if frozen():
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")  # no console to draw them in

    from shade import log
    from shade.ui.about import app_version

    log.setup(version=app_version())

    from shade.env import load_env

    load_env()  # before any provider is created

    from shade.ui.app import ShadeApp

    return ShadeApp().run()
