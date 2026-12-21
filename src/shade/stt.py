"""Speech-to-text with faster-whisper on a single worker thread."""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable

import numpy as np

from shade.languages import NO_SPACES, whisper_language
from shade.models import Source, Utterance

_JUNK = {
    "you",
    "thank you",
    "thanks for watching",
    "thank you for watching",
    "bye",
    "uh",
    "um",
    # What Whisper "hears" in silence in other languages (subtitle credits of its training data).
    "продолжение следует",
    "субтитры сделал dimatorzok",
    "субтитры создавал dimatorzok",
    "спасибо за просмотр",
    "untertitel der amazon-community",
    "untertitel im auftrag des zdf für funk, 2017",
    "sous-titres réalisés par la communauté d'amara.org",
    "sous-titrage st' 501",
    "subtítulos realizados por la comunidad de amara.org",
    "napisy stworzone przez społeczność amara.org",
}
# Chinese and Japanese ones (video credits, "thanks for watching", "like and subscribe"),
# measured on silence and noise; they come in many variants, so by their parts.
_JUNK_PARTS = re.compile(
    r"字幕志愿者|字幕由|中文字幕|优优独播剧场|打赏支持|明镜与点点|点赞|感谢观看|谢谢观看|"
    r"作詞|作曲|編曲|未经许可|不得翻唱|ご視聴ありがとうございました|チャンネル登録"
)
# Below this average log-probability a Chinese or Japanese line is invented from noise
# (measured: -1.1 to -2.4; real speech, even with noise, -0.4 or better). Whisper's own
# threshold for "unsure" is the same -1.0.
MIN_LOGPROB_NO_SPACES = -1.0


def is_junk(text: str) -> bool:
    """Empty output or a typical Whisper hallucination on silence/noise."""
    stripped = text.strip()
    if not re.search(r"\w", stripped):
        return True
    if _JUNK_PARTS.search(stripped):
        return True
    return stripped.lower().strip(".!?, 。！？，、…") in _JUNK


MAX_PROMPT_CHARS = 600


def _call_topic(profile_text: str) -> str:
    """Lines of the profile's '## This call' section, as one sentence-ish string."""
    lines, inside = [], False
    for line in profile_text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() == "this call"
            continue
        if inside and line.strip():
            lines.append(line.strip().lstrip("-*").strip())
    return " ".join(lines)


def build_stt_prompt(profile_text: str, recent: list[Utterance], language: str = "en") -> str | None:
    """Context for the speech model: the call topic from the profile plus the
    last two lines of the conversation. Helps with names and domain terms.
    The profile is in English, so in a call in another language only the last
    lines are used: an English prompt pulls Whisper towards English."""
    topic = _call_topic(profile_text)[: MAX_PROMPT_CHARS // 2] if language == "en" else ""
    tail = " ".join(u.text for u in recent[-2:])[-(MAX_PROMPT_CHARS // 2 - 1) :]
    prompt = " ".join(p for p in (topic, tail) if p).strip()
    return prompt or None


class Transcriber:
    def __init__(self, model: str, compute_type: str, device: str = "cuda") -> None:
        from shade.gpu import setup_cuda_dlls

        setup_cuda_dlls()
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device=device, compute_type=compute_type)

    def transcribe(self, audio: np.ndarray, prompt: str | None = None, language: str = "en") -> str:
        segments, info = self.model.transcribe(
            audio,
            language=whisper_language(language),
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt=prompt,
        )
        unsure_is_noise = info.language in NO_SPACES  # also when detected automatically
        kept = [s for s in segments if not (unsure_is_noise and s.avg_logprob < MIN_LOGPROB_NO_SPACES)]
        joiner = "" if info.language in NO_SPACES else " "
        return joiner.join(s.text.strip() for s in kept).strip()


class SttWorker:
    def __init__(
        self,
        transcriber,
        on_utterance: Callable[[Utterance], None],
        on_error: Callable[[str], None] | None = None,
        prompt_fn: Callable[[], str | None] | None = None,
        language: str = "en",
    ) -> None:
        self.transcriber = transcriber
        self.prompt_fn = prompt_fn
        self.language = language
        self.on_utterance = on_utterance
        self.on_error = on_error or (lambda msg: None)
        self._q: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="stt")
        self._thread.start()

    def submit(self, source: Source, audio: np.ndarray, start: float, end: float) -> None:
        self._q.put((source, audio, start, end))

    def stop(self) -> None:
        """Finish queued work, then stop."""
        self._q.put(None)
        self._thread.join()

    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            source, audio, start, end = item
            began = time.monotonic()
            try:
                kwargs = {}
                if self.prompt_fn is not None:
                    kwargs["prompt"] = self.prompt_fn()
                if self.language != "en":  # English is the transcriber's default
                    kwargs["language"] = self.language
                text = self.transcriber.transcribe(audio, **kwargs)
            except Exception as e:
                self.on_error(f"Speech recognition error: {e}")
                continue
            if is_junk(text):
                continue
            try:
                self.on_utterance(Utterance(source, text.strip(), start, end, time.monotonic() - began))
            except Exception as e:
                self.on_error(f"Transcript error: {e}")
