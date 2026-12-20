import subprocess
import sys
import uuid

import pytest

from shade.ui.single_instance import SingleInstance, default_name


@pytest.fixture
def name():
    return f"shade-test-{uuid.uuid4().hex[:8]}"


def test_default_name_is_per_user_and_safe(monkeypatch):
    monkeypatch.setattr("getpass.getuser", lambda: "Jane Doe\\x")
    assert default_name() == "shade-Jane_Doe_x"


def test_first_start_gets_the_lock_and_a_second_does_not(name, tmp_path, qapp):
    first = SingleInstance(name, tmp_path)
    assert first.acquire()
    try:
        assert not SingleInstance(name, tmp_path).acquire()
    finally:
        first.release()
    again = SingleInstance(name, tmp_path)
    assert again.acquire()  # released: the next start runs
    again.release()


def _second_start(name, tmp_path) -> subprocess.Popen:
    code = (
        "import sys\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from shade.ui.single_instance import SingleInstance\n"
        "app = QCoreApplication([])\n"
        f"s = SingleInstance({name!r}, r'{tmp_path}')\n"
        "if s.acquire():\n"
        "    print('got the lock'); sys.exit(2)\n"
        "print('answered' if s.show_running() else 'no answer')\n"
    )
    return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)


def test_second_start_shows_the_running_one(name, tmp_path, qtbot):
    running = SingleInstance(name, tmp_path)
    assert running.acquire()
    running.listen()
    try:
        with qtbot.waitSignal(running.activated, timeout=30000):
            second = _second_start(name, tmp_path)  # the running one keeps its event loop going
        qtbot.waitUntil(lambda: second.poll() is not None, timeout=30000)
        assert second.stdout.read().strip() == "answered"
        assert second.returncode == 0
    finally:
        running.release()


def test_second_start_gives_up_when_the_running_one_is_silent(name, tmp_path, qapp, monkeypatch):
    import shade.ui.single_instance as si

    monkeypatch.setattr(si, "RETRIES", 2)
    monkeypatch.setattr(si, "CONNECT_MS", 50)
    running = SingleInstance(name, tmp_path)
    assert running.acquire()  # locked, but not listening (still starting)
    try:
        assert not SingleInstance(name, tmp_path).show_running()
    finally:
        running.release()


def test_lock_of_a_crashed_shade_is_taken_over(name, tmp_path, qapp):
    code = (
        "import os\n"
        "from shade.ui.single_instance import SingleInstance\n"
        f"s = SingleInstance({name!r}, r'{tmp_path}')\n"
        "assert s.acquire()\n"
        "os._exit(1)  # dies holding the lock\n"
    )
    subprocess.run([sys.executable, "-c", code], timeout=60, check=False)
    assert (tmp_path / f"{name}.lock").exists()
    after = SingleInstance(name, tmp_path)
    assert after.acquire()
    after.release()
