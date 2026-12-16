"""`Shade.exe --self-test`: check that the built app has everything it needs, without
opening a window. Results go to self-test.txt next to the exe (a windowed exe has
no console); the exit code is 0 when every check passed.

The speech model on the GPU is checked only where there is an NVIDIA GPU and the
model is already downloaded (CI machines have neither).
"""

from __future__ import annotations

import importlib
import traceback
from collections.abc import Callable
from pathlib import Path

RESULT_FILE = "self-test.txt"
MODULES = ("shade.ui.app", "faster_whisper", "ctranslate2", "onnxruntime", "av")


def _modules() -> str:
    for name in MODULES:
        importlib.import_module(name)
    return ", ".join(MODULES)


def _vad() -> str:
    import numpy as np

    from shade.audio.vad import SileroVad

    p = SileroVad()(np.zeros(512, dtype=np.float32))
    return f"speech probability of silence {p:.3f}"


def _audio_devices() -> str:
    import pyaudiowpatch
    import sounddevice

    from shade.audio.capture import list_devices

    # Both PortAudio libraries start (list_devices hides failures: no devices is fine).
    sounddevice.query_devices()
    pyaudiowpatch.PyAudio().terminate()

    found = list_devices()
    return f"{len(found.get('mic', []))} mics, {len(found.get('loopback', []))} system audio"


def _whisper_on_gpu() -> str:
    import ctranslate2
    import numpy as np

    from shade.config import Settings, stt_config

    if ctranslate2.get_cuda_device_count() == 0:
        return "skipped: no CUDA GPU"
    model, compute = stt_config(Settings())
    from faster_whisper.utils import download_model

    try:
        download_model(model, local_files_only=True)
    except Exception:
        return f"skipped: {model} not downloaded yet"
    from shade.stt import Transcriber

    text = Transcriber(model, compute).transcribe(np.zeros(16000, dtype=np.float32))
    return f"{model} ran on the GPU ({text!r} for a second of silence)"


CHECKS: list[tuple[str, Callable[[], str]]] = [
    ("modules", _modules),
    ("voice detection model", _vad),
    ("audio devices", _audio_devices),
    ("speech model on GPU", _whisper_on_gpu),
]


def run(out: Path = Path(RESULT_FILE)) -> int:
    lines, failed = [], 0
    for name, check in CHECKS:
        try:
            lines.append(f"ok    {name}: {check()}")
        except Exception as e:
            failed += 1
            lines.append(f"FAIL  {name}: {e!r}\n{traceback.format_exc()}")
    lines.append("PASSED" if not failed else f"FAILED: {failed}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0
