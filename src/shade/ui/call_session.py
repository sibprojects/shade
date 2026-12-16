"""One call: audio sources, speech-to-text, the hint engine and the session files."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from shade.audio.capture import LoopbackSource, MicSource
from shade.audio.segmenter import Segmenter
from shade.audio.vad import SileroVad
from shade.config import Settings, auto_allowed, detection_by_rules
from shade.cost import CostMeter
from shade.detect import Detector, RuleDetector
from shade.engine import Engine
from shade.llm.factory import make_provider_or_unavailable
from shade.models import Status
from shade.session import SessionWriter
from shade.stt import SttWorker, build_stt_prompt
from shade.transcript import Transcript
from shade.ui.bridge import QtBridge


class Session:
    """Everything that lives for the duration of one call."""

    def __init__(self, settings: Settings, transcriber, profile: Path, bridge: QtBridge) -> None:
        # A provider that can't be built (e.g. missing key) still lets the session
        # transcribe; every hint then shows the reason in the hint area.
        status = lambda msg: bridge.emit_event(Status(msg))  # noqa: E731
        provider, self.provider_problem = make_provider_or_unavailable(settings, on_status=status)
        self.provider = provider
        start = time.monotonic()
        clock = lambda: time.monotonic() - start  # noqa: E731
        profile_text = profile.read_text(encoding="utf-8", errors="replace")
        self.writer = SessionWriter(Path(settings.sessions_dir), profile.stem, datetime.now())
        self.engine = Engine(
            provider=provider,
            detector=RuleDetector() if detection_by_rules(settings) else Detector(provider, on_error=status),
            transcript=Transcript(),
            writer=self.writer,
            cost=CostMeter(settings.prices),  # subscription answers are not charged (provider.billable)
            profile_text=profile_text,
            context_seconds=settings.context_seconds,
            on_event=bridge.emit_event,
            clock=clock,
            language=settings.call_language,
        )
        self.engine.set_auto(settings.auto_enabled and auto_allowed(settings))
        transcript = self.engine.transcript
        self.stt = SttWorker(
            transcriber,
            self.engine.on_utterance,
            on_error=status,
            # The call topic and the last lines help the speech model with terms.
            prompt_fn=lambda: build_stt_prompt(
                profile_text, [u for u in transcript.all() if u.source != "note"][-2:], settings.call_language
            ),
            language=settings.call_language,
        )
        self.sources = []
        for name, cls, device in (
            ("me", MicSource, settings.mic_device),
            ("them", LoopbackSource, settings.loopback_device),
        ):
            seg = Segmenter(name, SileroVad(), self.stt.submit, silence_ms=settings.vad_silence_ms)
            gain = settings.mic_gain if name == "me" else 1.0
            src = cls(device, on_error=status, clock=clock, gain=gain)
            src.start(seg.feed)
            self.sources.append(src)

    def stop(self) -> None:
        for s in self.sources:
            s.stop()
        self.stt.stop()
        self.engine.stop()
        close = getattr(self.provider, "close", None)
        if close is not None:
            close()  # e.g. Claude Code processes started in advance
        self.writer.close()
