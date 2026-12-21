"""First start: pick the AI model for hints and give Shade its key.

Shown at startup while the chosen provider is not ready (its key is not set, or
Claude Code is not installed), unless turned off. Keys are typed into .env in
Notepad, never into Shade: this window only adds the empty `NAME=` line.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from shade.config import Settings
from shade.env import DEFAULT_ENV_PATH, load_env
from shade.ui.provider_panel import ProviderStore, key_env, provider_status

ENV_EXAMPLE = Path(".env.example")
ENV_HEADER = "# API keys for Shade. Variables already set in the environment take precedence.\n"

# Where to get a key (or the program) for each provider.
KEY_PAGES = {
    "claude": "https://console.anthropic.com/settings/keys",
    "claude_code": "https://claude.com/claude-code",
    "openai": "https://platform.openai.com/api-keys",
    "grok": "https://console.x.ai",
    "groq": "https://console.groq.com/keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "gemini": "https://aistudio.google.com/apikey",
    "local": "https://ollama.com/download",
    "network": "https://ollama.com/download",
}


def about_provider(key: str, label: str, presets: dict[str, dict]) -> str:
    if key == "claude":
        return "Claude through the Anthropic API: pay for what you use, with an API key."
    if key == "claude_code":
        return "Your Claude Pro or Max subscription, through the installed Claude Code. No key needed."
    if not key_env(key, presets):
        return f"{label}: runs on Ollama or LM Studio, no key needed. Check its address in Settings → Model."
    return f"{label}: pay for what you use, with an API key."


def needs_welcome(s: Settings) -> bool:
    return s.show_welcome and not provider_status(s.provider, s.presets, s.cc_path)[0]


def ensure_env_line(name: str, path: Path = DEFAULT_ENV_PATH, example: Path = ENV_EXAMPLE) -> Path:
    """Make sure .env exists and has a `name=` line to type the key after.
    Never writes a key: only the empty line (or uncomments `# name=`)."""
    if not path.exists():
        if example.is_file():
            shutil.copyfile(example, path)
        else:
            path.write_text(ENV_HEADER, encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    if re.search(rf"^\s*{re.escape(name)}\s*=", text, re.MULTILINE):
        return path
    commented = re.compile(rf"^\s*#\s*({re.escape(name)}\s*=.*)$", re.MULTILINE)
    if commented.search(text):
        text = commented.sub(r"\1", text, count=1)
    else:
        text = text + ("" if text.endswith("\n") or not text else "\n") + f"{name}=\n"
    path.write_text(text, encoding="utf-8")
    return path


def open_in_notepad(path: Path) -> None:
    subprocess.Popen(["notepad.exe", str(path.resolve())])  # noqa: S603, S607 (Windows Notepad)


class WelcomeDialog(QDialog):
    def __init__(self, settings: Settings, env_path: Path = DEFAULT_ENV_PATH, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to Shade")
        self.setMinimumWidth(520)
        self._settings = settings
        self._env_path = env_path
        self.store = ProviderStore(settings)

        intro = QLabel(
            "<b>Shade needs an AI model for its hints.</b><br>"
            "Choose one. Keys stay in the <code>.env</code> file next to Shade: "
            "they are never written into settings, logs or sessions."
        )
        intro.setWordWrap(True)

        self.provider = QComboBox()
        for label, key in self.store.choices():
            self.provider.addItem(label, key)
        index = self.provider.findData(settings.provider)
        self.provider.setCurrentIndex(max(index, 0))

        self.about = QLabel()
        self.about.setWordWrap(True)
        self.status = QLabel()
        self.status.setObjectName("status")
        self.link = QLabel()
        self.link.setOpenExternalLinks(True)
        self.link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)

        self.open_env = QPushButton("Open .env")
        self.open_env.setToolTip("Opens .env in Notepad with a line for this key: paste the key, save, come back")
        self.open_env.clicked.connect(self._open_env)
        self.check = QPushButton("Check again")
        self.check.clicked.connect(self.refresh)
        row = QHBoxLayout()
        row.addWidget(self.open_env)
        row.addWidget(self.check)
        row.addStretch(1)

        self.dont_show = QCheckBox("Don't show this at startup")
        self.dont_show.setChecked(not settings.show_welcome)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Use this model")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Later")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addSpacing(6)
        layout.addWidget(self.provider)
        layout.addWidget(self.about)
        layout.addWidget(self.link)
        layout.addWidget(self.status)
        layout.addLayout(row)
        layout.addSpacing(6)
        layout.addWidget(self.dont_show)
        layout.addWidget(buttons)

        self.provider.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def key(self) -> str:
        return self.provider.currentData()

    def ready(self) -> bool:
        return provider_status(self.key(), self.store.presets, self._settings.cc_path)[0]

    def refresh(self, *_) -> None:
        """Reload .env (a key may have been saved since) and show the provider's state."""
        load_env(self._env_path)
        key = self.key()
        self.about.setText(about_provider(key, self.provider.currentText(), self.store.presets))
        page = KEY_PAGES.get(key)
        what = "Install it" if key == "claude_code" else ("Get it" if key_env(key, self.store.presets) else "Download")
        self.link.setText(f'{what}: <a href="{page}">{page}</a>' if page else "")
        self.link.setVisible(bool(page))
        ready, text = provider_status(key, self.store.presets, self._settings.cc_path)
        self.status.setText(("✓ " if ready else "✗ ") + text)
        self.open_env.setVisible(bool(key_env(key, self.store.presets)) and not ready)

    def _open_env(self) -> None:
        open_in_notepad(ensure_env_line(key_env(self.key(), self.store.presets), self._env_path))

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        # Back from Notepad: the key may be saved now.
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refresh()
        super().changeEvent(event)

    def result_settings(self, accepted: bool) -> Settings:
        """The settings after the window: the chosen model (if accepted) and the startup choice."""
        changes = {"show_welcome": not self.dont_show.isChecked()}
        if accepted:
            changes["provider"] = self.key()
        return replace(self._settings, **changes)
