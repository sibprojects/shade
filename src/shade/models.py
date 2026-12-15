"""Core data types shared by the engine, providers, session files and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Source = Literal["me", "them", "note"]  # note: typed by the user to the AI
Trigger = Literal["auto", "hotkey", "screenshot", "action", "recap", "typed"]


@dataclass(frozen=True)
class Utterance:
    source: Source
    text: str
    start: float  # seconds since session start
    end: float
    stt_s: float = field(default=0.0, compare=False)  # time the speech model took for it


@dataclass
class Timing:
    """When each step of one hint happened, in seconds since session start.
    The speech fields are set only for auto hints, which start from an utterance."""

    requested: float = 0.0  # the hint was started
    speech_end: float | None = None  # end of the question's audio
    text_ready: float | None = None  # its text reached the engine
    stt_s: float | None = None  # of that, time spent in the speech model
    first_token: float | None = None
    done: float | None = None


@dataclass
class HintRequest:
    id: int
    trigger: Trigger
    question: str
    context: list[Utterance]
    image_png: bytes | None = None
    # Earlier (question, answer) pairs of this call, oldest first, for follow-ups.
    previous: list[tuple[str, str]] = field(default_factory=list)
    label: str = ""  # shown instead of the question (quick actions)
    timing: Timing = field(default_factory=Timing)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0


@dataclass
class UtteranceAdded:
    u: Utterance


@dataclass
class HintStarted:
    id: int
    trigger: Trigger
    question: str


@dataclass
class HintDelta:
    id: int
    text: str


@dataclass
class HintDone:
    id: int
    model: str
    usage: Usage
    cost: float
    total_cost: float
    first_words_s: float | None = None  # end of the question (or the request) -> first token


@dataclass
class HintError:
    id: int
    message: str


@dataclass
class Status:
    message: str


Event = UtteranceAdded | HintStarted | HintDelta | HintDone | HintError | Status
