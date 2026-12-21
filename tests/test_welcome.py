import pytest

from shade.config import Settings, load_settings, save_settings
from shade.ui import welcome
from shade.ui.provider_panel import provider_status
from shade.ui.welcome import WelcomeDialog, about_provider, ensure_env_line, needs_welcome

KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "XAI_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY")


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("shade.ui.provider_panel.find_claude", lambda path="": None)


def test_shown_while_the_model_has_no_key(monkeypatch):
    assert needs_welcome(Settings(provider="claude"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    assert not needs_welcome(Settings(provider="claude"))


def test_not_shown_when_turned_off():
    assert not needs_welcome(Settings(provider="claude", show_welcome=False))


def test_local_model_needs_no_key():
    assert not needs_welcome(Settings(provider="local"))


def test_claude_code_is_ready_when_installed(monkeypatch):
    assert needs_welcome(Settings(provider="claude_code"))
    monkeypatch.setattr("shade.ui.provider_panel.find_claude", lambda path="": "C:/bin/claude.exe")
    assert not needs_welcome(Settings(provider="claude_code"))


def test_provider_status_texts(monkeypatch):
    presets = Settings().presets
    assert provider_status("groq", presets) == (False, "GROQ_API_KEY is not set")
    monkeypatch.setenv("GROQ_API_KEY", "gsk")
    assert provider_status("groq", presets) == (True, "GROQ_API_KEY is set")
    assert provider_status("local", presets) == (True, "No API key needed")


def test_about_provider():
    presets = Settings().presets
    assert "subscription" in about_provider("claude_code", "Claude Code (subscription)", presets)
    assert "no key" in about_provider("local", "Local model (this PC)", presets)
    assert about_provider("groq", "Groq", presets) == "Groq: pay for what you use, with an API key."


def test_every_provider_has_a_page():
    keys = ["claude", "claude_code", *Settings().presets]
    assert all(welcome.KEY_PAGES.get(k, "").startswith("https://") for k in keys)


# ---- .env -----------------------------------------------------------------


def test_env_made_from_the_example(tmp_path):
    example = tmp_path / ".env.example"
    example.write_text("# Copy to .env\nANTHROPIC_API_KEY=\n# OPENAI_API_KEY=\n", encoding="utf-8")
    env = ensure_env_line("OPENAI_API_KEY", tmp_path / ".env", example)
    assert env.read_text(encoding="utf-8") == "# Copy to .env\nANTHROPIC_API_KEY=\nOPENAI_API_KEY=\n"


def test_env_without_an_example(tmp_path):
    env = ensure_env_line("GROQ_API_KEY", tmp_path / ".env", tmp_path / "missing")
    assert env.read_text(encoding="utf-8") == welcome.ENV_HEADER + "GROQ_API_KEY=\n"


def test_existing_key_is_left_alone(tmp_path):
    env = tmp_path / ".env"
    env.write_text("GROQ_API_KEY=gsk-secret", encoding="utf-8")
    ensure_env_line("GROQ_API_KEY", env)
    assert env.read_text(encoding="utf-8") == "GROQ_API_KEY=gsk-secret"


def test_missing_line_is_added_at_the_end(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=sk-1", encoding="utf-8")  # no newline at the end
    ensure_env_line("XAI_API_KEY", env)
    assert env.read_text(encoding="utf-8") == "OPENAI_API_KEY=sk-1\nXAI_API_KEY=\n"


# ---- the window -------------------------------------------------------------


def _dialog(qtbot, tmp_path, **kw):
    d = WelcomeDialog(Settings(**kw), env_path=tmp_path / ".env")
    qtbot.addWidget(d)
    return d


def test_window_shows_the_missing_key(qtbot, tmp_path):
    d = _dialog(qtbot, tmp_path, provider="claude")
    assert d.key() == "claude"
    assert d.status.text() == "✗ ANTHROPIC_API_KEY is not set"
    assert "console.anthropic.com" in d.link.text()
    assert not d.open_env.isHidden()


def test_key_saved_in_env_is_seen_on_check_again(qtbot, tmp_path):
    d = _dialog(qtbot, tmp_path, provider="groq")
    (tmp_path / ".env").write_text("GROQ_API_KEY=gsk-new\n", encoding="utf-8")
    d.check.click()
    assert d.status.text() == "✓ GROQ_API_KEY is set"
    assert d.open_env.isHidden()


def test_choosing_a_local_model_needs_nothing(qtbot, tmp_path):
    d = _dialog(qtbot, tmp_path, provider="claude")
    d.provider.setCurrentIndex(d.provider.findData("local"))
    assert d.status.text() == "✓ No API key needed"
    assert d.open_env.isHidden()
    assert "ollama.com" in d.link.text()


def test_open_env_adds_the_line_and_opens_notepad(qtbot, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(welcome, "open_in_notepad", opened.append)
    monkeypatch.setattr(welcome, "ENV_EXAMPLE", tmp_path / "none")
    d = _dialog(qtbot, tmp_path, provider="gemini")
    d.open_env.click()
    env = tmp_path / ".env"
    assert opened == [env]
    assert env.read_text(encoding="utf-8").endswith("GEMINI_API_KEY=\n")


def test_result_keeps_the_choice(qtbot, tmp_path):
    d = _dialog(qtbot, tmp_path, provider="claude")
    d.provider.setCurrentIndex(d.provider.findData("openai"))
    d.dont_show.setChecked(True)
    assert d.result_settings(accepted=True).provider == "openai"
    assert d.result_settings(accepted=True).show_welcome is False
    later = d.result_settings(accepted=False)  # "Later": model unchanged, only the startup choice
    assert later.provider == "claude"
    assert later.show_welcome is False


def test_setting_is_saved(tmp_path):
    path = tmp_path / "s.toml"
    assert Settings().show_welcome is True
    save_settings(Settings(show_welcome=False), path)
    assert load_settings(path).show_welcome is False
