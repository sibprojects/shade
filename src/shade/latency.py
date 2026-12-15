"""How long each step of a hint took: for the session files and the status line.

An auto hint goes: the other side stops talking -> the pause is detected and the
audio waits its turn -> the speech model turns it into text -> the detector
decides it is a question -> the model's first words -> the full answer.
Other hints (hotkey, screenshot, buttons) start at the request.
"""

from __future__ import annotations

from statistics import median

from shade.models import Timing

# Column name -> label in hints.md. All values are seconds.
STEPS = {
    "pause_s": "pause + queue",
    "stt_s": "speech to text",
    "detect_s": "detect",
    "first_token_s": "model's first words",
    "answer_s": "rest of the answer",
    "first_words_s": "total to first words",
}
CSV_HEADER = "id,trigger,model,cancelled," + ",".join(STEPS) + "\n"


def steps(t: Timing) -> dict[str, float]:
    """The steps that happened, in order; a hint without speech has no pause/STT/detect."""
    out: dict[str, float] = {}
    if t.speech_end is not None and t.text_ready is not None:
        stt = t.stt_s or 0.0
        out["pause_s"] = max(0.0, t.text_ready - t.speech_end - stt)
        out["stt_s"] = stt
        out["detect_s"] = max(0.0, t.requested - t.text_ready)
    if t.first_token is not None:
        out["first_token_s"] = t.first_token - t.requested
        if t.done is not None:
            out["answer_s"] = t.done - t.first_token
        out["first_words_s"] = first_words(t)
    return out


def first_words(t: Timing) -> float | None:
    """From the end of the question (auto) or the request (others) to the first token."""
    if t.first_token is None:
        return None
    start = t.speech_end if t.speech_end is not None else t.requested
    return max(0.0, t.first_token - start)


def format_line(s: dict[str, float]) -> str:
    return " · ".join(f"{STEPS[k]} {v:.1f}s" for k, v in s.items())


def csv_row(hint_id: int, trigger: str, model: str, cancelled: bool, s: dict[str, float]) -> str:
    values = [f"{s[k]:.3f}" if k in s else "" for k in STEPS]
    return ",".join([str(hint_id), trigger, model.replace(",", " "), str(int(cancelled)), *values]) + "\n"


def summary(rows: list[tuple[str, dict[str, float]]]) -> str:
    """Median and slowest time to first words, per trigger, plus the median of each auto step."""
    by_trigger: dict[str, list[float]] = {}
    for trigger, s in rows:
        if "first_words_s" in s:
            by_trigger.setdefault(trigger, []).append(s["first_words_s"])
    if not by_trigger:
        return ""
    lines = ["# Latency", ""]
    for trigger, values in by_trigger.items():
        lines.append(
            f"- {trigger}: {len(values)} hints, time to first words median {median(values):.1f}s, "
            f"slowest {max(values):.1f}s"
        )
    auto = [s for trigger, s in rows if trigger == "auto" and "first_words_s" in s]
    if auto:
        parts = [f"{STEPS[k]} {median(s[k] for s in auto if k in s):.1f}s" for k in STEPS if k in auto[0]]
        lines.append(f"- auto, median of each step: {' · '.join(parts)}")
    return "\n".join(lines) + "\n"
