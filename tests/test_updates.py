import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from shade.config import Settings, load_settings, save_settings
from shade.ui import app as app_module
from shade.ui.app import ShadeApp
from shade.updates import Release, is_newer, latest_release, parse_release, version_key

PAGE = "https://github.com/sibprojects/shade/releases/tag/v0.2.0"


def test_version_key():
    assert version_key("v0.2.0") == (0, 2, 0)
    assert version_key("1.10") == (1, 10)
    assert version_key("0.3.0rc1") == (0, 3, 0)
    assert version_key("dev") == ()


@pytest.mark.parametrize(
    ("latest", "current", "newer"),
    [
        ("0.2.0", "0.1.0", True),
        ("0.10.0", "0.9.0", True),  # numbers, not text
        ("1.0", "0.9.9", True),
        ("0.1.0", "0.1.0", False),
        ("0.1", "0.1.0", False),
        ("0.1.0", "0.2.0", False),  # a build newer than the release
        ("0.2.0", "dev", False),
        ("nightly", "0.1.0", False),
    ],
)
def test_is_newer(latest, current, newer):
    assert is_newer(latest, current) is newer


def test_parse_release():
    assert parse_release({"tag_name": "v0.2.0", "html_url": PAGE}) == Release("0.2.0", PAGE)
    with pytest.raises(ValueError):
        parse_release({"tag_name": "nightly"})
    with pytest.raises(ValueError):
        parse_release({"message": "Not Found"})


def _serve(status: int, body: bytes):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.update(self.headers)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/latest", seen, server


def test_latest_release_reads_github_answer():
    url, seen, server = _serve(200, json.dumps({"tag_name": "v0.2.0", "html_url": PAGE}).encode())
    with server:
        assert latest_release("0.1.0", url=url) == Release("0.2.0", PAGE)
    assert seen["User-Agent"] == "Shade/0.1.0"  # the only thing about the user that is sent


def test_latest_release_raises_when_there_is_none():
    url, _, server = _serve(404, b'{"message": "Not Found"}')
    with server, pytest.raises(OSError):
        latest_release("0.1.0", url=url)


class _App:
    def __init__(self):
        self.messages = []

    def notify(self, message, open_on_click=None):
        self.messages.append((message, open_on_click))


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(app_module, "app_version", lambda: "0.1.0")


def test_newer_release_is_reported_with_its_page(installed):
    app = _App()
    ShadeApp._on_update_checked(app, Release("0.2.0", PAGE), False)
    assert app.messages == [("Shade 0.2.0 is available (you have 0.1.0). Click to open the download page.", PAGE)]


def test_startup_check_is_quiet_unless_there_is_news(installed):
    app = _App()
    ShadeApp._on_update_checked(app, Release("0.1.0", PAGE), False)
    ShadeApp._on_update_checked(app, "timed out", False)
    assert app.messages == []


def test_check_from_the_menu_always_answers(installed):
    app = _App()
    ShadeApp._on_update_checked(app, Release("0.1.0", PAGE), True)
    ShadeApp._on_update_checked(app, "timed out", True)
    assert app.messages == [
        ("Shade 0.1.0 is the latest version.", None),
        ("Couldn't check for updates: timed out", None),
    ]


def test_check_runs_in_the_background(monkeypatch, installed):
    monkeypatch.setattr(app_module, "latest_release", lambda current: Release("0.2.0", PAGE))
    got = []
    done = threading.Event()

    class App:
        class update_checked:  # noqa: N801 (stands in for the signal)
            @staticmethod
            def emit(result, manual):
                got.append((result, manual))
                done.set()

    ShadeApp.check_for_updates(App(), manual=True)
    assert done.wait(5)
    assert got == [(Release("0.2.0", PAGE), True)]


def test_failed_check_becomes_a_message(monkeypatch, installed):
    def fail(current):
        raise OSError("no network")

    monkeypatch.setattr(app_module, "latest_release", fail)
    got = []
    done = threading.Event()

    class App:
        class update_checked:  # noqa: N801
            @staticmethod
            def emit(result, manual):
                got.append((result, manual))
                done.set()

    ShadeApp.check_for_updates(App())
    assert done.wait(5)
    assert got == [("no network", False)]


def test_click_on_the_message_opens_the_page(monkeypatch, qapp):
    opened = []
    monkeypatch.setattr(app_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))

    class App:
        _open_on_click = PAGE

    app = App()
    ShadeApp._on_message_clicked(app)
    assert opened == [PAGE]
    assert app._open_on_click is None


def test_click_on_a_file_message_still_opens_the_file(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(app_module.os, "startfile", lambda p: opened.append(Path(p)), raising=False)
    f = tmp_path / "notes.md"
    f.write_text("x")

    class App:
        _open_on_click = f

    ShadeApp._on_message_clicked(App())
    assert opened == [f.resolve()]


def test_setting_is_on_by_default_and_saved(tmp_path, qtbot):
    from shade.ui.settings_dialog import SettingsDialog

    assert Settings().check_updates is True
    path = tmp_path / "s.toml"
    save_settings(Settings(check_updates=False), path)
    assert load_settings(path).check_updates is False
    d = SettingsDialog(Settings(), {}, start_meter=False)
    qtbot.addWidget(d)
    d.check_updates.setChecked(False)
    assert d.result_settings().check_updates is False
