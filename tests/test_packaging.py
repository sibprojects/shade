"""Shade.exe: the build script's pieces, the self-test and the frozen-app paths."""

import importlib.util
import os
import struct
import sys
from pathlib import Path

import shade
from shade import gpu, self_test

ROOT = Path(__file__).resolve().parent.parent


def _build_script():
    spec = importlib.util.spec_from_file_location("build_exe", ROOT / "scripts" / "build_exe.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_icon_file_holds_every_size(qapp, tmp_path):
    build = _build_script()
    path = tmp_path / "shade.ico"
    build.write_icon(path)
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, len(build.ICON_SIZES))
    sides = []
    for i in range(count):
        w, h, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert data[offset : offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert offset + size <= len(data)
        sides.append(w or 256)
    assert sides == list(build.ICON_SIZES)


def test_exe_version_comes_from_pyproject():
    build = _build_script()
    version = build.project_version()
    info = build.version_info(version)
    assert f"StringStruct('FileVersion', '{version}')" in info
    assert "filevers=(" in info and "'Shade.exe'" in info


def test_the_files_shipped_next_to_the_exe_exist():
    extras = _build_script().EXTRAS
    assert ".env.example" in extras
    for name in extras:
        assert (ROOT / name).is_file(), name


def test_self_test_writes_results_and_fails_on_any_failed_check(tmp_path, monkeypatch):
    def broken():
        raise ImportError("no module named x")

    out = tmp_path / "self-test.txt"
    monkeypatch.setattr(self_test, "CHECKS", [("good", lambda: "fine"), ("bad", broken)])
    assert self_test.run(out) == 1
    text = out.read_text(encoding="utf-8")
    assert "ok    good: fine" in text and "FAIL  bad: ImportError('no module named x')" in text
    assert text.rstrip().endswith("FAILED: 1")

    monkeypatch.setattr(self_test, "CHECKS", [("good", lambda: "fine")])
    assert self_test.run(out) == 0
    assert out.read_text(encoding="utf-8").rstrip().endswith("PASSED")


def test_self_test_checks_pass_from_source(qapp):
    by_name = dict(self_test.CHECKS)
    assert "shade.ui.app" in by_name["modules"]()
    assert "speech probability" in by_name["voice detection model"]()
    assert "mics" in by_name["audio devices"]()


def test_main_runs_the_self_test_next_to_the_exe(tmp_path, monkeypatch):
    exe = tmp_path / "Shade" / "Shade.exe"
    exe.parent.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "argv", [str(exe), "--self-test"])
    monkeypatch.setattr(self_test, "CHECKS", [("good", lambda: "fine")])
    cwd = os.getcwd()
    try:
        assert shade.main() == 0
        assert (exe.parent / "self-test.txt").is_file()  # the exe's folder, not where it was started
    finally:
        os.chdir(cwd)


def test_frozen_app_takes_cublas_from_its_own_folder(tmp_path, monkeypatch):
    (tmp_path / gpu.CUDA_DIR).mkdir()
    added = []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(gpu, "_add_dll_dir", added.append)
    monkeypatch.setattr(gpu, "_dlls_ready", False)
    gpu.setup_cuda_dlls()
    assert added == [tmp_path / gpu.CUDA_DIR]


def test_spec_bundles_exactly_the_cuda_dlls_the_app_expects():
    spec = (ROOT / "packaging" / "shade.spec").read_text(encoding="utf-8")
    for dll in gpu.CUDA_DLLS:
        assert dll in spec
