from datetime import datetime

import pytest

from shade.cost import CostMeter
from shade.engine import Engine
from shade.session import SessionWriter
from shade.transcript import Transcript
from shade.ui import ui_state

from engine_fakes import FakeDetector


@pytest.fixture(autouse=True)
def _isolated_window_state(tmp_path):
    """Window positions/sizes go to a temp file, never to the user's registry."""
    ui_state.use_file(tmp_path / "ui-state.ini")
    yield
    ui_state.use_file(None)


@pytest.fixture(autouse=True)
def _no_real_microphone(monkeypatch):
    """The settings dialog's level meter must not open the real microphone in tests:
    a stream left open by a dialog that is never closed crashes the run on exit."""
    from shade.audio.capture import MicSource

    monkeypatch.setattr(MicSource, "start", lambda self, on_audio: setattr(self, "_on_audio", on_audio))


@pytest.fixture
def make_engine(tmp_path):
    """Builds engines with a fake detector and a fixed clock; stops them after the test."""
    engines = []

    def _make(provider, detector=None, now=100.0):
        events = []
        writer = SessionWriter(tmp_path, "Test", datetime(2026, 11, 9, 10, 0))
        engine = Engine(
            provider=provider,
            detector=detector or FakeDetector(),
            transcript=Transcript(),
            writer=writer,
            cost=CostMeter({"fake-model": [1.0, 2.0]}),
            profile_text="I am a tester.",
            context_seconds=180,
            on_event=events.append,
            clock=lambda: now,
        )
        engines.append(engine)
        return engine, events, writer

    yield _make
    for e in engines:
        e.stop()
