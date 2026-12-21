import sys

import pytest

from shade import gpu
from shade.config import Settings, stt_config
from shade.ui import app as app_module
from shade.ui.app import load_speech_model


@pytest.fixture(autouse=True)
def _fresh_gpu_state(monkeypatch):
    monkeypatch.setattr(gpu, "_cuda_devices", None)
    monkeypatch.setattr(gpu, "_cuda_off", False)
    monkeypatch.setattr(gpu, "setup_cuda_dlls", lambda: None)


def _cuda_count(monkeypatch, n):
    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: n)


def test_cpu_gets_the_small_model():
    assert stt_config(Settings(), "cpu") == ("small.en", "int8")
    assert stt_config(Settings(call_language="ru"), "cpu") == ("small", "int8")  # multilingual
    assert stt_config(Settings(provider="local"), "cpu") == ("small.en", "int8")


def test_gpu_settings_unchanged():
    assert stt_config(Settings()) == ("large-v3-turbo", "float16")
    assert stt_config(Settings(), "cuda") == ("large-v3-turbo", "float16")


def test_device_is_the_gpu_when_there_is_one(monkeypatch):
    _cuda_count(monkeypatch, 1)
    assert gpu.stt_device() == "cuda"


def test_device_is_the_cpu_without_a_gpu(monkeypatch):
    _cuda_count(monkeypatch, 0)
    assert gpu.stt_device() == "cpu"


def test_device_is_the_cpu_when_cuda_is_broken(monkeypatch):
    import ctranslate2

    def broken():
        raise RuntimeError("driver too old")

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", broken)
    assert gpu.stt_device() == "cpu"


def test_cpu_build_never_tries_the_gpu(monkeypatch, tmp_path):
    _cuda_count(monkeypatch, 1)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)  # no cuda/ inside
    assert gpu.cpu_build()
    assert gpu.stt_device() == "cpu"
    (tmp_path / gpu.CUDA_DIR).mkdir()
    assert not gpu.cpu_build()
    assert gpu.stt_device() == "cuda"


def test_disabled_cuda_stays_off(monkeypatch):
    _cuda_count(monkeypatch, 1)
    gpu.disable_cuda()
    assert gpu.stt_device() == "cpu"


class FakeTranscriber:
    def __init__(self, model, compute, device="cuda"):
        if device == "cuda" and model == "large-v3-turbo":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded\nmore")
        self.args = (model, compute, device)


def test_gpu_failure_falls_back_to_the_cpu(monkeypatch):
    monkeypatch.setattr(app_module, "Transcriber", FakeTranscriber)
    _cuda_count(monkeypatch, 1)
    config, t, problem = load_speech_model(("large-v3-turbo", "float16", "cuda"), Settings())
    assert config == ("small.en", "int8", "cpu")
    assert t.args == config
    assert problem == "Library cublas64_12.dll is not found or cannot be loaded"
    assert gpu.stt_device() == "cpu"  # so the app doesn't reload for the GPU again


def test_gpu_success_has_no_problem(monkeypatch):
    monkeypatch.setattr(app_module, "Transcriber", FakeTranscriber)
    config, t, problem = load_speech_model(("large-v3", "float16", "cuda"), Settings())
    assert config == ("large-v3", "float16", "cuda")
    assert problem is None


def test_cpu_failure_is_not_retried(monkeypatch):
    def fail(*args):
        raise RuntimeError("model download failed")

    monkeypatch.setattr(app_module, "Transcriber", fail)
    with pytest.raises(RuntimeError, match="download"):
        load_speech_model(("small.en", "int8", "cpu"), Settings())


def test_settings_note_only_on_the_cpu(qtbot):
    from shade.ui.settings_dialog import SettingsDialog

    on_gpu = SettingsDialog(Settings(), {}, start_meter=False)
    on_cpu = SettingsDialog(Settings(), {}, start_meter=False, speech_on_cpu=True)
    qtbot.addWidget(on_gpu)
    qtbot.addWidget(on_cpu)
    assert on_gpu.cpu_note.isHidden()
    assert not on_cpu.cpu_note.isHidden()
    assert "small.en" in on_cpu.cpu_note.text()


def test_spec_drops_cuda_for_the_cpu_build():
    spec = (app_module.Path(__file__).resolve().parents[1] / "packaging" / "shade.spec").read_text(encoding="utf-8")
    assert 'os.environ.get("SHADE_CPU") == "1"' in spec
    assert "CUDA = []" in spec
