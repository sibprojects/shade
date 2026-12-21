"""CUDA DLL setup for faster-whisper, GPU or CPU for speech, and VRAM monitoring."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_dll_handles = []
_dlls_ready = False
_cuda_devices: int | None = None  # counted once
_cuda_off = False  # the speech model failed on the GPU: CPU from now on
CUDA_DIR = "cuda"  # folder with cuBLAS inside Shade.exe's _internal
# The only CUDA libraries the speech model needs (measured: without them it fails,
# with them alone it runs on the GPU). cuDNN comes with ctranslate2.
CUDA_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")


def setup_cuda_dlls() -> None:
    """Make cuBLAS/cuDNN from the nvidia-* wheels loadable. Call before importing faster_whisper."""
    global _dlls_ready
    if sys.platform != "win32" or _dlls_ready:
        return
    _dlls_ready = True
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


def cpu_build() -> bool:
    """Shade.exe built without the CUDA libraries (the smaller download)."""
    return bool(getattr(sys, "frozen", False)) and not (Path(getattr(sys, "_MEIPASS", "")) / CUDA_DIR).is_dir()


def stt_device() -> str:
    """Where the speech model runs: "cuda" with an NVIDIA GPU, else "cpu"."""
    global _cuda_devices
    if _cuda_off or cpu_build():
        return "cpu"
    if _cuda_devices is None:
        setup_cuda_dlls()
        try:
            import ctranslate2

            _cuda_devices = ctranslate2.get_cuda_device_count()
        except Exception:  # no driver, broken install: the CPU still works
            _cuda_devices = 0
    return "cuda" if _cuda_devices > 0 else "cpu"


def disable_cuda() -> None:
    """The GPU is there but the speech model can't use it (old driver, missing DLL)."""
    global _cuda_off
    _cuda_off = True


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
