import logging
import subprocess
import sys
import threading
import warnings
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QTimer, Signal

from shade import log as shade_log
from shade.models import HintError
from shade.ui import app as app_module
from shade.ui.app import ERROR_NOTICE_GAP_S, ShadeApp
from shade.ui.bridge import QtBridge


@pytest.fixture
def logfile(tmp_path):
    path = shade_log.setup(tmp_path / "shade.log", version="9.9.9")
    yield path
    shade_log.shutdown()


def _text(path: Path) -> str:
    for h in logging.getLogger().handlers:
        h.flush()
    return path.read_text(encoding="utf-8")


def test_setup_writes_the_version(logfile):
    assert shade_log.log_path() == logfile
    assert "Shade 9.9.9 started" in _text(logfile)


def test_uncaught_error_in_a_thread_is_logged_and_reported(logfile):
    got = []
    shade_log.on_error(got.append)

    def boom():
        raise RuntimeError("worker broke")

    t = threading.Thread(target=boom, name="stt-worker")
    t.start()
    t.join(5)
    text = _text(logfile)
    assert "Uncaught error in stt-worker" in text
    assert "RuntimeError: worker broke" in text
    assert "Traceback" in text
    assert got == ["RuntimeError: worker broke"]


def test_uncaught_error_in_a_qt_slot_is_logged_and_reported(logfile, qapp):
    got = []
    shade_log.on_error(got.append)

    class Sender(QObject):
        fired = Signal()

    def slot():
        raise ValueError("slot broke")

    sender = Sender()
    sender.fired.connect(slot)
    QTimer.singleShot(0, sender.fired.emit)
    QTimer.singleShot(50, qapp.quit)
    qapp.exec()
    assert "ValueError: slot broke" in _text(logfile)
    assert got == ["ValueError: slot broke"]


def test_error_without_a_message_is_named_by_its_type(logfile):
    got = []
    shade_log.on_error(got.append)
    sys.excepthook(KeyError, KeyError(), None)
    assert got == ["KeyError"]


def test_broken_listener_does_not_hide_the_error(logfile):
    def broken(message):
        raise OSError("tray gone")

    shade_log.on_error(broken)
    sys.excepthook(RuntimeError, RuntimeError("real problem"), None)
    text = _text(logfile)
    assert "RuntimeError: real problem" in text
    assert "Error listener failed" in text


def test_warnings_go_to_the_log(logfile):
    with warnings.catch_warnings():  # pytest records warnings itself: undo that here
        warnings.simplefilter("always")
        logging.captureWarnings(False)
        logging.captureWarnings(True)  # what setup did
        warnings.warn("old API", DeprecationWarning, stacklevel=1)
    assert "old API" in _text(logfile)


def test_failed_hint_is_logged(logfile, qapp):
    QtBridge().emit_event(HintError(3, "Claude: overloaded"))
    assert "Hint failed: Claude: overloaded" in _text(logfile)


def test_big_log_is_moved_aside_at_startup(tmp_path):
    path = tmp_path / "shade.log"
    path.write_bytes(b"x" * (shade_log.MAX_BYTES + 1))
    shade_log.setup(path)
    try:
        assert (tmp_path / "shade.log.1").stat().st_size == shade_log.MAX_BYTES + 1
        assert path.stat().st_size < 1000
    finally:
        shade_log.shutdown()


def test_shutdown_restores_the_hooks(tmp_path):
    shade_log.setup(tmp_path / "shade.log")
    shade_log.shutdown()
    assert sys.excepthook is sys.__excepthook__
    assert threading.excepthook is threading.__excepthook__
    assert shade_log.log_path() is None


def test_windowed_exe_without_stderr_can_still_warn(tmp_path):
    """A windowed exe has sys.stderr = None; after setup, writing to it must work."""
    code = (
        "import sys; sys.stderr = None; sys.stdout = None\n"
        "from shade import log\n"
        f"log.setup(r'{tmp_path / 'shade.log'}')\n"
        "sys.stderr.write('lib warning\\n'); print('to nowhere')\n"
        "raise RuntimeError('at the end')\n"
    )
    subprocess.run([sys.executable, "-c", code], check=False, timeout=60)
    text = (tmp_path / "shade.log").read_text(encoding="utf-8")
    assert "lib warning" in text
    assert "RuntimeError: at the end" in text


class _App:
    def __init__(self):
        self.messages = []
        self._last_error_notice = -ERROR_NOTICE_GAP_S

    def notify(self, message, open_on_click=None):
        self.messages.append((message, open_on_click))


def test_error_gives_one_tray_message_per_burst(logfile):
    app = _App()
    ShadeApp._on_error(app, "RuntimeError: a", now=100.0)
    ShadeApp._on_error(app, "RuntimeError: b", now=110.0)
    ShadeApp._on_error(app, "RuntimeError: c", now=100.0 + ERROR_NOTICE_GAP_S)
    assert app.messages == [
        ("Something went wrong: RuntimeError: a. Click to open the log.", logfile),
        ("Something went wrong: RuntimeError: c. Click to open the log.", logfile),
    ]


def test_open_log(logfile, monkeypatch):
    opened = []
    monkeypatch.setattr(app_module.os, "startfile", opened.append, raising=False)
    app = _App()
    ShadeApp.open_log(app)
    assert opened == [logfile]


def test_open_log_before_there_is_one(monkeypatch):
    app = _App()
    ShadeApp.open_log(app)
    assert app.messages == [("No log yet.", None)]


def test_tray_messages_are_logged(logfile):
    class Tray:
        def showMessage(self, *args):  # noqa: N802 (Qt name)
            pass

    class App:
        tray = Tray()

    ShadeApp.notify(App(), "Call notes ready: x.")
    assert "Tray: Call notes ready: x." in _text(logfile)


def test_library_chatter_stays_out(logfile):
    logging.getLogger("httpx2").info("HTTP Request: GET https://api.example.com/v1")
    logging.getLogger("httpx2").warning("retrying")
    text = _text(logfile)
    assert "HTTP Request" not in text
    assert "retrying" in text
