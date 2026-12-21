# PyInstaller spec for Shade.exe: one folder (a single-file exe would unpack
# about a gigabyte on every start). Build with: uv run python scripts/build_exe.py
# (add --cpu for the build without CUDA: the speech model then runs on the CPU).
# ruff: noqa

import glob
import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SITE = os.path.join(ROOT, ".venv", "Lib", "site-packages")

CPU_ONLY = os.environ.get("SHADE_CPU") == "1"

# Only cuBLAS from the nvidia wheels (see shade.gpu.CUDA_DLLS); cuDNN comes with ctranslate2.
CUDA = [
    (path, "cuda")
    for name in ("cublas64_12.dll", "cublasLt64_12.dll")
    for path in glob.glob(os.path.join(SITE, "nvidia", "cublas", "bin", name))
]
assert len(CUDA) == 2, "cuBLAS DLLs not found: run `uv sync` first"
if CPU_ONLY:
    CUDA = []  # no cuda/ folder: shade.gpu.cpu_build() is True

a = Analysis(
    [os.path.join(ROOT, "src", "shade", "__main__.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=CUDA + collect_dynamic_libs("ctranslate2") + collect_dynamic_libs("pyaudiowpatch"),
    datas=(
        collect_data_files("faster_whisper")  # the speech detection model (silero VAD)
        + copy_metadata("shade")  # the version in About
    ),
    hiddenimports=[
        "pynput.keyboard._win32",
        "pynput.mouse._win32",
    ],
    excludes=[
        "tkinter",
        "matplotlib",
        "IPython",
        "pytest",
        "nvidia",  # the whole wheels: cuBLAS is added above
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.Qt3DCore",
        "PySide6.QtMultimedia",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtPdf",
    ],
    noarchive=False,
)
# cuBLAS also comes back as a dependency of itself, under nvidia/: keep only cuda/.
# opengl32sw.dll is Qt's software OpenGL, which Shade does not use.
a.binaries = [
    b
    for b in a.binaries
    if not b[0].replace("\\", "/").startswith("nvidia/") and os.path.basename(b[0]) != "opengl32sw.dll"
]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Shade",
    console=False,  # a tray app: no console window
    icon=os.path.join(ROOT, "build", "shade.ico"),
    version=os.path.join(ROOT, "build", "version.txt"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Shade")
