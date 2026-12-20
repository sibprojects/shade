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

    from PySide6.QtWidgets import QApplication

    from shade.ui.single_instance import SingleInstance

    qapp = QApplication(sys.argv)  # noqa: F841 (ShadeApp uses it; kept for the whole run)
    instance = SingleInstance()
    if not instance.acquire():
        answered = instance.show_running()
        log.log.info("Shade is already running%s: this start quits", "" if answered else " but did not answer")
        return 0

    from shade.ui.app import ShadeApp

    app = ShadeApp()
    instance.activated.connect(app.show_current_view)
    instance.listen()
    try:
        return app.run()
    finally:
        instance.release()
