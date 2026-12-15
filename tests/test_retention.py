"""Old session folders are deleted after N days, if the user turns it on; nothing else is touched."""

from datetime import datetime

from shade.config import Settings, load_settings, save_settings
from shade.retention import prune_sessions, session_started
from shade.ui.settings_dialog import SettingsDialog

NOW = datetime(2026, 12, 15, 12, 0)


def _session(root, name, file="transcript.md"):
    d = root / name
    d.mkdir(parents=True)
    if file:
        (d / file).write_text("x", encoding="utf-8")
    return d


def test_old_sessions_go_new_ones_stay(tmp_path):
    old = _session(tmp_path, "2026-11-01_09-00_interview")
    old_hints_only = _session(tmp_path, "2026-11-02_09-00_demo", file="hints.md")
    new = _session(tmp_path, "2026-12-10_09-00_interview")
    deleted = prune_sessions(tmp_path, 30, NOW)
    assert sorted(deleted) == [old, old_hints_only]
    assert not old.exists() and not old_hints_only.exists()
    assert new.exists()


def test_cutoff_is_exactly_n_days(tmp_path):
    just_kept = _session(tmp_path, "2026-11-15_12-00_a")  # exactly 30 days ago
    just_gone = _session(tmp_path, "2026-11-15_11-59_b")
    prune_sessions(tmp_path, 30, NOW)
    assert just_kept.exists() and not just_gone.exists()


def test_zero_days_keeps_everything(tmp_path):
    old = _session(tmp_path, "2020-01-01_09-00_old")
    assert prune_sessions(tmp_path, 0, NOW) == []
    assert old.exists()


def test_folders_shade_did_not_make_are_never_deleted(tmp_path):
    other = _session(tmp_path, "my-notes")
    no_files = _session(tmp_path, "2020-01-01_09-00_empty", file=None)
    other_files = _session(tmp_path, "2020-01-01_09-00_photos", file="photo.jpg")
    bad_date = _session(tmp_path, "2020-13-45_99-99_x")
    (tmp_path / "2020-01-01_09-00_file.md").write_text("x", encoding="utf-8")
    assert prune_sessions(tmp_path, 1, NOW) == []
    for d in (other, no_files, other_files, bad_date):
        assert d.exists()
    assert session_started(tmp_path / "2020-01-01_09-00_file.md") is None


def test_running_session_is_never_deleted(tmp_path):
    running = _session(tmp_path, "2026-11-01_09-00_long-call")
    assert prune_sessions(tmp_path, 1, NOW, active=running) == []
    assert running.exists()


def test_missing_sessions_folder_is_fine(tmp_path):
    assert prune_sessions(tmp_path / "nope", 30, NOW) == []


def test_setting_defaults_to_keep_and_round_trips(tmp_path):
    assert Settings().keep_sessions_days == 0
    path = tmp_path / "settings.toml"
    save_settings(Settings(keep_sessions_days=30), path)
    assert load_settings(path).keep_sessions_days == 30


def test_settings_dialog_edits_the_days(qtbot):
    d = SettingsDialog(Settings(), {"mic": [], "loopback": []})
    qtbot.addWidget(d)
    assert d.keep_sessions.text() == "Never"
    assert d.tabs.widget(1).isAncestorOf(d.keep_sessions)
    d.keep_sessions.setValue(14)
    assert d.result_settings().keep_sessions_days == 14
