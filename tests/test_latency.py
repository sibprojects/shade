"""Latency of each hint: where the seconds go, in hints.md, latency.csv and the status line."""

import csv
import time
from datetime import datetime

import pytest

from shade.cost import CostMeter
from shade.engine import Engine
from shade.latency import steps, summary
from shade.models import HintDone, HintStarted, Timing, Usage, Utterance
from shade.session import SessionWriter
from shade.stt import SttWorker
from shade.transcript import Transcript
from shade.ui.hint_view import HintView

from engine_fakes import FakeProvider


def test_steps_of_an_auto_hint():
    t = Timing(requested=100.6, speech_end=99.0, text_ready=100.0, stt_s=0.4, first_token=101.8, done=104.8)
    assert steps(t) == pytest.approx(
        {
            "pause_s": 0.6,
            "stt_s": 0.4,
            "detect_s": 0.6,
            "first_token_s": 1.2,
            "answer_s": 3.0,
            "first_words_s": 2.8,
        }
    )


def test_steps_of_a_hotkey_hint_start_at_the_request():
    assert steps(Timing(requested=10.0, first_token=11.5, done=12.0)) == pytest.approx(
        {"first_token_s": 1.5, "answer_s": 0.5, "first_words_s": 1.5}
    )


def test_no_first_token_no_steps():
    assert steps(Timing(requested=10.0, done=11.0)) == {}


def test_summary_per_trigger_and_auto_steps():
    auto = {"pause_s": 0.6, "stt_s": 0.4, "detect_s": 0.6, "first_token_s": 1.2, "answer_s": 3.0, "first_words_s": 2.8}
    text = summary([("auto", auto), ("auto", {**auto, "first_words_s": 4.0}), ("hotkey", {"first_words_s": 1.0})])
    assert "- auto: 2 hints, time to first words median 3.4s, slowest 4.0s" in text
    assert "- hotkey: 1 hints, time to first words median 1.0s, slowest 1.0s" in text
    assert "speech to text 0.4s" in text
    assert summary([]) == ""


class _Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class _TimedProvider(FakeProvider):
    """Thinks 1.2 s before the first words, then 3 s for the rest."""

    def __init__(self, clock):
        super().__init__([])
        self.clock = clock

    def stream_answer(self, system, user_text, image_png, cancel):
        self.clock.now += 1.2
        yield "Shard"
        self.clock.now += 3.0
        yield " by user id."
        self.last_usage = Usage(100, 10)


class _SlowDetector:
    def __init__(self, clock):
        self.clock = clock

    def check(self, latest, recent):
        self.clock.now += 0.6
        return latest.text


def test_auto_hint_latency_reaches_the_files_and_the_event(tmp_path):
    clock = _Clock(100.0)
    events = []
    writer = SessionWriter(tmp_path, "Test", datetime(2026, 12, 15, 10, 0))
    engine = Engine(
        provider=_TimedProvider(clock),
        detector=_SlowDetector(clock),
        transcript=Transcript(),
        writer=writer,
        cost=CostMeter({}),
        profile_text="",
        context_seconds=180,
        on_event=events.append,
        clock=clock,
    )
    engine.on_utterance(Utterance("them", "How do you scale it?", 95.0, 99.0, stt_s=0.4))
    assert engine.wait_idle(5)
    engine.stop()
    writer.close()

    done = next(e for e in events if isinstance(e, HintDone))
    assert done.first_words_s == pytest.approx(2.8)

    hints = (writer.dir / "hints.md").read_text(encoding="utf-8")
    assert (
        "_latency: pause + queue 0.6s · speech to text 0.4s · detect 0.6s · model's first words 1.2s · "
        "rest of the answer 3.0s · total to first words 2.8s_" in hints
    )
    assert "- auto: 1 hints, time to first words median 2.8s" in (writer.dir / "latency.md").read_text(encoding="utf-8")

    rows = list(csv.DictReader((writer.dir / "latency.csv").open(encoding="utf-8")))
    assert len(rows) == 1
    assert rows[0]["trigger"] == "auto" and rows[0]["cancelled"] == "0"
    assert float(rows[0]["first_words_s"]) == pytest.approx(2.8)
    assert float(rows[0]["stt_s"]) == pytest.approx(0.4)


def test_stt_worker_measures_the_speech_model():
    class SlowTranscriber:
        def transcribe(self, audio):
            time.sleep(0.05)
            return "Hello there"

    got = []
    worker = SttWorker(SlowTranscriber(), got.append)
    worker.submit("them", None, 1.0, 2.0)
    worker.stop()
    assert got[0].stt_s >= 0.04
    assert got[0] == Utterance("them", "Hello there", 1.0, 2.0)  # the measurement is not part of equality


def test_status_line_shows_time_to_first_words(qtbot):
    v = HintView()
    qtbot.addWidget(v)
    v.handle(HintStarted(1, "auto", "q?"))
    v.handle(HintDone(1, "m", Usage(1, 1), 0.0, 0.0, 2.84))
    assert "first words 2.8s" in v.status_text()
    v.handle(HintStarted(2, "hotkey", "q2?"))
    assert "first words" not in v.status_text()  # the new hint has no measurement yet


def test_call_notes_leave_out_the_latency_lines(tmp_path):
    from shade.notes import build_notes_request

    (tmp_path / "transcript.md").write_text("[00:01] Them: How do you scale it?\n", encoding="utf-8")
    (tmp_path / "hints.md").write_text(
        "## [00:01] #1 (auto) — m\n**Q:** How?\nShard it.\n_tokens in/out: 1/1_\n_latency: detect 0.6s_\n\n",
        encoding="utf-8",
    )
    request = build_notes_request(tmp_path)
    assert "Shard it." in request and "_latency" not in request
