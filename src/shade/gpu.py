"""CUDA DLL setup for faster-whisper and VRAM monitoring."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_dll_handles = []
CUDA_DIR = "cuda"  # folder with cuBLAS inside Shade.exe's _internal
# The only CUDA libraries the speech model needs (measured: without them it fails,
# with them alone it runs on the GPU). cuDNN comes with ctranslate2.
CUDA_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")


def setup_cuda_dlls() -> None:
    """Make cuBLAS/cuDNN from the nvidia-* wheels loadable. Call before importing faster_whisper."""
    if sys.platform != "win32":
        return
    bundled = Path(getattr(sys, "_MEIPASS", "")) / CUDA_DIR
    if getattr(sys, "frozen", False) and bundled.is_dir():
        # Shade.exe carries only cuBLAS: ctranslate2 brings its own cuDNN.
        _add_dll_dir(bundled)
        return
    try:
        import nvidia  # namespace package from the nvidia-*-cu12 wheels
    except ImportError:
        return
    for base in getattr(nvidia, "__path__", []):
        for bin_dir in Path(base).glob("*/bin"):
            _add_dll_dir(bin_dir)


def _add_dll_dir(path: Path) -> None:
    _dll_handles.append(os.add_dll_directory(str(path)))
    os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")


def vram_nearly_full(v: tuple[int, int] | None, limit: float = 0.9) -> bool:
    return bool(v) and v[1] > 0 and v[0] / v[1] > limit


def vram() -> tuple[int, int] | None:
    """(used, total) bytes on GPU 0, or None if NVML is unavailable."""
    try:
        import pynvml

        pynvml.nvmlInit()
        try:
            info = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0))
            return int(info.used), int(info.total)
        finally:
            pynvml.nvmlShutdown()
    except Exception:
        return None
