"""Tray application: owns the windows and runs sessions."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from shade import gpu
from shade import log as shade_log
from shade.audio.capture import list_devices
from shade.config import (
    DEFAULT_SETTINGS_PATH,
    Settings,
    auto_allowed,
    load_settings,
    save_settings,
    stt_config,
)
from shade.engine import QUICK_ACTIONS
from shade.llm.factory import make_provider_or_unavailable
from shade.models import HintError, Status
from shade.notes import has_speech, latest_session, start_notes
from shade.retention import prune_sessions, session_started
from shade.stt import Transcriber
from shade.ui.about import app_version, show_about
from shade.ui.bridge import QtBridge
from shade.ui.call_session import Session
from shade.ui.hotkeys import HotkeyManager
from shade.ui.icon import make_icon
from shade.ui.main_window import MainWindow
from shade.ui.overlay import Overlay
from shade.ui.profile_dialog import ProfileDialog
from shade.ui.region_select import RegionSelector
from shade.ui.session_export import export_session
from shade.ui.settings_dialog import SettingsDialog
from shade.ui.welcome import WelcomeDialog, needs_welcome
from shade.updates import Release, is_newer, latest_release

CAPTURE_WARNING = "Warning: window may be visible in screen sharing."
VRAM_WARNING = "GPU memory almost full — hints may lag."
NEXT_SESSION = "Applies to the next session."
EXPORT_FILTERS = "PDF (*.pdf);;Markdown (*.md)"
ERROR_NOTICE_GAP_S = 30  # one tray message for a burst of errors
AUTO_BLOCKED = (
    "Auto hints are off for Claude Code (subscription): ask with the hotkey, or turn them on in Settings → Model."
)

log = logging.getLogger(__name__)


def export_path(chosen_path: str, chosen_filter: str) -> Path:
    """The file name with the extension of the chosen type, if it has none."""
    out = Path(chosen_path)
    if out.suffix.lower() not in (".pdf", ".md"):
        out = out.with_name(out.name + (".md" if "Markdown" in chosen_filter else ".pdf"))
    return out


def load_speech_model(config: tuple[str, str, str], settings: Settings):
    """(config, Transcriber, GPU problem or None). When the GPU can't load the model
    (old driver, missing library), the CPU one is loaded instead and the GPU is not tried again."""
    try:
        return config, Transcriber(*config), None
    except Exception as e:
        if config[2] != "cuda":
            raise
        log.warning("Speech model failed on the GPU, using the CPU: %s", e)
        gpu.disable_cuda()
        cpu = (*stt_config(settings, "cpu"), "cpu")
        return cpu, Transcriber(*cpu), str(e).splitlines()[0] if str(e) else type(e).__name__


class ShadeApp(QObject):
    transcriber_ready = Signal(object)
    transcriber_failed = Signal(str)
    notes_done = Signal(object)  # Path of notes.md
    notes_failed = Signal(str)
    update_checked = Signal(object, bool)  # Release or an error message; asked from the menu
    error_caught = Signal(str)  # an uncaught error, from any thread

    def __init__(self, settings_path: Path = DEFAULT_SETTINGS_PATH) -> None:
        self.qapp = QApplication.instance() or QApplication(sys.argv)
        super().__init__()
        self.qapp.setQuitOnLastWindowClosed(False)
        self.qapp.setWindowIcon(make_icon())
        self.settings_path = settings_path
        self.settings = load_settings(settings_path)
        self.bridge = QtBridge()
        self.session: Session | None = None
        self.transcriber = None
        self.transcriber_config: tuple[str, str] | None = None
        self._loading = False
        self._vram_warned = False
        self.vram_timer = QTimer()
        self.vram_timer.setInterval(10_000)
        self.vram_timer.timeout.connect(self._check_vram)

        self.window = MainWindow(
            self.settings.window_theme,
            self.settings.window_font_size,
            self.settings.window_code_font_size,
            self.settings.window_transcript_font_size,
        )
        self.overlay = Overlay(
            self.settings.overlay_opacity,
            self.settings.click_through,
            self.settings.overlay_bg_color,
            self.settings.overlay_text_color,
            self.settings.overlay_font_size,
            self.settings.overlay_code_font_size,
            self.settings.overlay_transcript_font_size,
        )
        for view in (self.window.view, self.overlay.view):
            self.bridge.event.connect(view.handle)
        self.window.view.action_requested.connect(self.on_hotkey)  # buttons do what the hotkeys do
        for view in (self.window.view, self.overlay.view):
            view.note_submitted.connect(self.add_note)

        self.tray = QSystemTrayIcon(make_icon())
        self.tray.setToolTip("Shade — loading speech model…")
        self._build_menu()
        self.tray.show()

        self.region = RegionSelector()
        self.region.selected.connect(self._on_screenshot)
        self.hotkeys = HotkeyManager()
        self.hotkeys.triggered.connect(self.on_hotkey)
        self.hotkeys.error.connect(lambda msg: self.bridge.emit_event(Status(msg)))
        self.hotkeys.start(self.settings.hotkeys)

        self._open_on_click: Path | str | None = None  # file or web page a click on the tray message opens
        self.tray.messageClicked.connect(self._on_message_clicked)
        self.notes_done.connect(self._on_notes_done)
        self.notes_failed.connect(self.notify)
        self.transcriber_ready.connect(self._on_transcriber_ready)
        self.transcriber_failed.connect(self._on_transcriber_failed)
        self.update_checked.connect(self._on_update_checked)
        self._last_error_notice = -ERROR_NOTICE_GAP_S
        self.error_caught.connect(self._on_error)
        shade_log.on_error(self.error_caught.emit)
        self.load_transcriber()
        self.prune_old_sessions()
        if self.settings.check_updates:
            self.check_for_updates()
        if needs_welcome(self.settings):
            QTimer.singleShot(0, self.open_welcome)  # once the event loop runs

    # ---- hotkeys --------------------------------------------------------

    def on_hotkey(self, action: str) -> None:
        if action == "toggle_view":
            self.toggle_view()
        elif action == "toggle_overlay":
            self.toggle_overlay()
        elif action == "toggle_window":
            self.toggle_window()
        elif action == "click_through":
            self.overlay.set_click_through(not self.overlay.click_through)
            self.settings.click_through = self.overlay.click_through
            save_settings(self.settings, self.settings_path)
            state = "on" if self.overlay.click_through else "off"
            self.bridge.emit_event(Status(f"Click-through {state}"))
        elif action == "dismiss":
            # New topic: clear the answers on screen and stop sending them along.
            self.window.view.dismiss()
            self.overlay.view.dismiss()
            if self.session:
                self.session.engine.new_topic()
            self.bridge.emit_event(Status("New topic"))
        elif action == "toggle_auto":
            self.set_auto(not self.settings.auto_enabled)
            self.bridge.emit_event(Status(f"Auto hints {'on' if self.settings.auto_enabled else 'off'}"))
        elif not self.session:
            self.bridge.emit_event(Status("Start a session first."))
        elif action == "ask":
            self.session.engine.ask_now()
        elif action == "screenshot":
            self.region.start()
        elif action in QUICK_ACTIONS:
            self.session.engine.quick_action(action)
        elif action == "recap":
            self.session.engine.recap()

    def add_note(self, text: str, ask: bool) -> None:
        if not self.session:
            self.bridge.emit_event(Status("Start a session first."))
            return
        self.session.engine.add_note(text, ask)

    def _on_screenshot(self, png: bytes) -> None:
        if self.session:
            self.session.engine.ask_with_image(png)

    # ---- speech model ---------------------------------------------------

    def speech_config(self) -> tuple[str, str, str]:
        """Speech model, compute type and device for the current settings."""
        device = gpu.stt_device()
        return (*stt_config(self.settings, device), device)

    def load_transcriber(self) -> None:
        """(Re)load the speech model for the current provider in the background."""
        config = self.speech_config()
        if self._loading or config == self.transcriber_config:
            return
        self._loading = True
        self.transcriber = None
        self.tray.setToolTip(f"Shade — loading speech model ({config[0]})…")

        def work():
            try:
                self.transcriber_ready.emit(load_speech_model(config, self.settings))
            except Exception as e:
                log.exception("Speech model failed to load")
                self.transcriber_failed.emit(str(e))

        threading.Thread(target=work, daemon=True).start()

    def _on_transcriber_ready(self, result) -> None:
        self._loading = False
        self.transcriber_config, self.transcriber, gpu_problem = result
        on_cpu = self.transcriber_config[2] == "cpu"
        self.tray.setToolTip("Shade — ready" + (" (speech on the CPU)" if on_cpu else ""))
        if gpu_problem:
            self.notify(f"The GPU can't run the speech model ({gpu_problem}); using the CPU, which is slower.")
        self.load_transcriber()  # settings may have changed while loading

    def _on_transcriber_failed(self, message: str) -> None:
        self._loading = False
        self.tray.setToolTip("Shade — speech model failed")
        self.notify(f"Speech model failed to load: {message}")

    # ---- menu -------------------------------------------------------------

    def _build_menu(self) -> None:
        menu = QMenu()
        self.start_menu = menu.addMenu("Start session")
        self.start_menu.aboutToShow.connect(self._fill_profiles)
        self.stop_action = menu.addAction("Stop session", self.stop_session)
        self.stop_action.setEnabled(False)
        menu.addAction("Create profile…", self.create_profile)
        menu.addAction("Call notes for last session", self.notes_for_last_session)
        menu.addAction("Export session…", self.export_session)
        actions_menu = menu.addMenu("Quick actions")
        for name, (label, _, _) in QUICK_ACTIONS.items():
            actions_menu.addAction(label, lambda n=name: self.on_hotkey(n))
        actions_menu.addSeparator()
        actions_menu.addAction("What did I miss (recap)", lambda: self.on_hotkey("recap"))
        menu.addSeparator()
        self.auto_action = menu.addAction("Auto hints")
        self.auto_action.setCheckable(True)
        self.auto_action.setChecked(self.settings.auto_enabled)
        self.auto_action.toggled.connect(self.set_auto)
        view_menu = menu.addMenu("View")
        group = QActionGroup(view_menu)
        self.view_actions = {}
        for mode, label in (("window", "Window"), ("overlay", "Overlay")):
            a = QAction(label, view_menu, checkable=True)
            a.setChecked(self.settings.display_mode == mode)
            a.triggered.connect(lambda checked, m=mode: self.set_display_mode(m))
            group.addAction(a)
            view_menu.addAction(a)
            self.view_actions[mode] = a
        menu.addAction("Show", self.show_current_view)
        menu.addAction("Set up AI model…", self.open_welcome)
        menu.addAction("Settings…", self.open_settings)
        menu.addAction("Open sessions folder", self.open_sessions_folder)
        menu.addAction("Open log", self.open_log)
        menu.addAction("Check for updates", lambda: self.check_for_updates(manual=True))
        menu.addAction("About…", lambda: show_about(make_icon().pixmap(64, 64)))
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_current_view()

    def _fill_profiles(self) -> None:
        self.start_menu.clear()
        profiles = sorted(Path(self.settings.profiles_dir).glob("*.md"))
        for p in profiles:
            self.start_menu.addAction(p.stem, lambda p=p: self.start_session(p))
        if profiles:
            self.start_menu.addSeparator()
        self.start_menu.addAction("Browse…", self._browse_profile)

    def _browse_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            None, "Choose a call profile", self.settings.profiles_dir, "Markdown (*.md)"
        )
        if path:
            self.start_session(Path(path))

    # ---- actions ----------------------------------------------------------

    def notify(self, message: str, open_on_click: Path | str | None = None) -> None:
        log.info("Tray: %s", message)
        self._open_on_click = open_on_click
        self.tray.showMessage("Shade", message, QSystemTrayIcon.MessageIcon.Information, 4000)

    def _on_message_clicked(self) -> None:
        target, self._open_on_click = self._open_on_click, None
        if isinstance(target, str):  # a web page
            QDesktopServices.openUrl(QUrl(target))
        elif target is not None and target.exists():
            os.startfile(target.resolve())  # noqa: S606 (Windows only)

    def _on_error(self, message: str, now: float | None = None) -> None:
        """Tell about an uncaught error (the details are in shade.log); a burst gives one message."""
        now = time.monotonic() if now is None else now
        if now - self._last_error_notice < ERROR_NOTICE_GAP_S:
            return
        self._last_error_notice = now
        self.notify(f"Something went wrong: {message}. Click to open the log.", open_on_click=shade_log.log_path())

    def open_log(self) -> None:
        path = shade_log.log_path()
        if path is None or not path.exists():
            self.notify("No log yet.")
            return
        os.startfile(path)  # noqa: S606 (Windows only)

    # ---- updates ------------------------------------------------------------

    def check_for_updates(self, manual: bool = False) -> None:
        """Ask GitHub for the latest release in the background. At startup only a
        newer version is reported; from the menu every outcome is."""
        current = app_version()

        def work():
            try:
                result = latest_release(current)
            except (OSError, ValueError) as e:
                result = str(e)
            self.update_checked.emit(result, manual)

        threading.Thread(target=work, daemon=True).start()

    def _on_update_checked(self, result: Release | str, manual: bool) -> None:
        current = app_version()
        if isinstance(result, str):
            if manual:
                self.notify(f"Couldn't check for updates: {result}")
        elif is_newer(result.version, current):
            self.notify(
                f"Shade {result.version} is available (you have {current}). Click to open the download page.",
                open_on_click=result.url,
            )
        elif manual:
            self.notify(f"Shade {current} is the latest version.")

    # ---- call notes -------------------------------------------------------

    def write_notes(self, session_dir: Path) -> None:
        self.notify("Writing call notes…")
        start_notes(
            lambda: make_provider_or_unavailable(self.settings)[0],
            session_dir,
            self.notes_done.emit,  # signals: back on the UI thread
            self.notes_failed.emit,
            self.settings.call_language,
        )

    def _on_notes_done(self, path: Path) -> None:
        self.notify(f"Call notes ready: {path.parent.name}. Click to open.", open_on_click=path)

    def notes_for_last_session(self) -> None:
        last = latest_session(Path(self.settings.sessions_dir))
        if last is None or not has_speech(last):
            self.notify("No session with a transcript yet.")
            return
        self.write_notes(last)

    def start_session(self, profile: Path) -> None:
        if self.session:
            self.stop_session()
        if self.transcriber is None or self.transcriber_config != self.speech_config():
            self.load_transcriber()
            self.notify("Speech model is still loading — try again in a moment.")
            return
        self.session = Session(self.settings, self.transcriber, profile, self.bridge)
        self.prune_old_sessions()
        self.stop_action.setEnabled(True)
        self._vram_warned = False
        self.vram_timer.start()
        self.tray.setToolTip(f"Shade — session: {profile.stem}")
        self.show_current_view()
        self.bridge.emit_event(Status(f"Session started: {profile.stem}"))
        if self.settings.auto_enabled and not auto_allowed(self.settings):
            self.bridge.emit_event(Status(AUTO_BLOCKED))
        if self.session.provider_problem:
            self.bridge.emit_event(HintError(0, self.session.provider_problem))
            self.notify(self.session.provider_problem)

    def stop_session(self, write_notes: bool = True) -> None:
        if not self.session:
            return
        self.vram_timer.stop()
        session_dir = self.session.writer.dir
        self.session.stop()
        self.session = None
        self.stop_action.setEnabled(False)
        self.tray.setToolTip("Shade — ready")
        self.bridge.emit_event(Status("Session stopped."))
        if write_notes and self.settings.auto_notes and has_speech(session_dir):
            self.write_notes(session_dir)

    def set_auto(self, on: bool) -> None:
        self.settings.auto_enabled = on
        save_settings(self.settings, self.settings_path)
        if self.session:
            self.session.engine.set_auto(on and auto_allowed(self.settings))
        if on and not auto_allowed(self.settings):
            self.bridge.emit_event(Status(AUTO_BLOCKED))
        if self.auto_action.isChecked() != on:
            self.auto_action.setChecked(on)

    def current_view_widget(self):
        return self.overlay if self.settings.display_mode == "overlay" else self.window

    def show_current_view(self) -> None:
        other = self.window if self.settings.display_mode == "overlay" else self.overlay
        other.hide()
        w = self.current_view_widget()
        if w is self.window:
            self.window.bring_to_front()
        else:
            w.show()
            w.raise_()
        if not w.capture_ok:
            self.bridge.emit_event(Status(CAPTURE_WARNING))

    def set_display_mode(self, mode: str) -> None:
        self.settings.display_mode = mode
        save_settings(self.settings, self.settings_path)
        self.view_actions[mode].setChecked(True)
        self.show_current_view()

    def toggle_window(self) -> None:
        """Show or hide the hint window without touching the display mode setting."""
        if self.window.isVisible():
            self.window.hide()
        else:
            self.window.bring_to_front()

    def toggle_overlay(self) -> None:
        """Show or hide the overlay without touching the window mode setting."""
        if self.overlay.isVisible():
            self.overlay.hide()
        else:
            self.overlay.show()
            self.overlay.raise_()
            if not self.overlay.capture_ok:
                self.bridge.emit_event(Status(CAPTURE_WARNING))

    def toggle_view(self) -> None:
        self.set_display_mode("window" if self.settings.display_mode == "overlay" else "overlay")

    def _check_vram(self) -> None:
        if not self._vram_warned and gpu.vram_nearly_full(gpu.vram()):
            self._vram_warned = True
            self.bridge.emit_event(Status(VRAM_WARNING))

    def open_welcome(self) -> None:
        dialog = WelcomeDialog(self.settings)
        accepted = bool(dialog.exec())
        self.apply_settings(dialog.result_settings(accepted))

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, list_devices(), speech_on_cpu=gpu.stt_device() == "cpu")
        dialog.applied.connect(self.apply_settings)
        if dialog.exec():
            self.apply_settings(dialog.result_settings())

    def apply_settings(self, new: Settings) -> None:
        old = self.settings
        if new == old:
            return
        self.settings = new
        save_settings(new, self.settings_path)
        # Display and behavior apply now.
        self.window.apply_theme(new.window_theme)
        self.window.view.set_font_size(new.window_font_size)
        self.overlay.view.set_font_size(new.overlay_font_size)
        self.window.view.set_code_font_size(new.window_code_font_size)
        self.overlay.view.set_code_font_size(new.overlay_code_font_size)
        self.window.view.set_transcript_font_size(new.window_transcript_font_size)
        self.overlay.view.set_transcript_font_size(new.overlay_transcript_font_size)
        self.overlay.apply_style(new.overlay_bg_color, new.overlay_text_color, new.overlay_opacity)
        if new.click_through != self.overlay.click_through:
            self.overlay.set_click_through(new.click_through)
        self.set_auto(new.auto_enabled)
        if new.hotkeys != old.hotkeys:
            self.hotkeys.start(new.hotkeys)
        if new.display_mode != old.display_mode:
            self.set_display_mode(new.display_mode)
        if new.keep_sessions_days != old.keep_sessions_days:
            self.prune_old_sessions()
        # Provider, models and audio apply to the next session.
        session_keys = (
            "provider",
            "claude_model",
            "claude_effort",
            "claude_detector_model",
            "presets",
            "fallback_provider",
            "mic_device",
            "mic_gain",
            "loopback_device",
            "vad_silence_ms",
            "context_seconds",
            "prices",
            "stt_model",
            "call_language",
        )
        if self.session and any(getattr(old, k) != getattr(new, k) for k in session_keys):
            self.bridge.emit_event(Status(NEXT_SESSION))
        if not self.session:
            self.load_transcriber()

    def create_profile(self) -> None:
        """Write a profile from a CV and a job description with the answer model."""
        dialog = ProfileDialog(lambda: make_provider_or_unavailable(self.settings)[0], Path(self.settings.profiles_dir))
        dialog.saved.connect(lambda path: self.notify(f"Profile saved: {path.stem}. Start it from Start session."))
        dialog.exec()

    def prune_old_sessions(self) -> None:
        """Delete session folders older than the setting allows (never the running one)."""
        days = self.settings.keep_sessions_days
        active = self.session.writer.dir if self.session else None
        deleted = prune_sessions(Path(self.settings.sessions_dir), days, datetime.now(), active)
        if deleted:
            plural = "s" if len(deleted) > 1 else ""
            self.bridge.emit_event(Status(f"Deleted {len(deleted)} session{plural} older than {days} days."))

    def export_session(self) -> None:
        """Pick a session folder (the newest first), then a PDF or Markdown file."""
        root = Path(self.settings.sessions_dir)
        start = latest_session(root) or root
        folder = QFileDialog.getExistingDirectory(None, "Export which session?", str(start))
        if not folder:
            return
        folder = Path(folder)
        if session_started(folder) is None:
            self.notify(f"Not a Shade session folder: {folder.name}")
            return
        docs = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        out, chosen = QFileDialog.getSaveFileName(
            None, "Export session", str(docs / f"{folder.name}.pdf"), EXPORT_FILTERS
        )
        if out:
            self.export_session_to(folder, export_path(out, chosen))

    def export_session_to(self, folder: Path, out: Path) -> None:
        try:
            export_session(folder, out)
        except OSError as e:
            self.notify(f"Export failed: {e}")
            return
        self.notify(f"Exported: {out.name}. Click to open.", open_on_click=out)

    def open_sessions_folder(self) -> None:
        folder = Path(self.settings.sessions_dir)
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder.resolve())  # noqa: S606 (Windows only)

    def quit(self) -> None:
        self.hotkeys.stop()
        self.stop_session(write_notes=False)  # the app is closing: no time for notes
        self.tray.hide()
        self.qapp.quit()

    def run(self) -> int:
        return self.qapp.exec()
