"""Build dist/Shade (Shade.exe and its files) and dist/Shade-<version>-win64.zip.

    uv sync --group build
    uv run python scripts/build_exe.py          # with CUDA (NVIDIA GPU)
    uv run python scripts/build_exe.py --cpu    # without: dist/cpu/Shade, ...-win64-cpu.zip

The zip is what a GitHub release carries (.github/workflows/release.yml).
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
# Shipped next to Shade.exe.
EXTRAS = ("README.md", "LICENSE", ".env.example", "profiles/example.md")


def project_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def ico_bytes(pngs: list[tuple[int, bytes]]) -> bytes:
    """A Windows .ico holding PNG images (allowed since Vista)."""
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = len(header) + 16 * len(pngs)
    entries, data = b"", b""
    for size, png in pngs:
        side = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    return header + entries + data


def write_icon(path: Path) -> None:
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from shade.ui.icon import _draw

    _ = QApplication.instance() or QApplication([])
    pngs = []
    for size in ICON_SIZES:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        _draw(size).save(buf, "PNG")
        pngs.append((size, bytes(buf.data())))
    path.write_bytes(ico_bytes(pngs))


def version_info(version: str) -> str:
    """The file properties Windows shows for Shade.exe."""
    nums = tuple(int(n) for n in (version.split(".") + ["0", "0", "0"])[:4])
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('ProductName', 'Shade'),
      StringStruct('FileDescription', 'Shade - real-time call assistant'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('ProductVersion', '{version}'),
      StringStruct('OriginalFilename', 'Shade.exe'),
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"""


def build(cpu: bool = False) -> Path:
    version = project_version()
    dist = DIST / "cpu" if cpu else DIST
    BUILD.mkdir(exist_ok=True)
    write_icon(BUILD / "shade.ico")
    (BUILD / "version.txt").write_text(version_info(version), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            str(ROOT / "packaging" / "shade.spec"),
            "--noconfirm",
            "--clean",
            "--distpath",
            str(dist),
            "--workpath",
            str(BUILD / ("pyinstaller-cpu" if cpu else "pyinstaller")),
        ],
        check=True,
        env={**os.environ, "SHADE_CPU": "1" if cpu else "0"},
    )
    app = dist / "Shade"
    for name in EXTRAS:
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, app / name)
    archive = DIST / f"Shade-{version}-win64{'-cpu' if cpu else ''}.zip"
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, Path("Shade") / f.relative_to(app))
    print(f"Built {archive} ({archive.stat().st_size / 2**20:.0f} MB)")
    return archive


if __name__ == "__main__":
    build(cpu="--cpu" in sys.argv[1:])
