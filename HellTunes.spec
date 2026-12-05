# -*- mode: python ; coding: utf-8 -*-
"""Empaqueta Hell Tunes en una carpeta ejecutable para Windows.

Uso:  python -m PyInstaller --noconfirm --clean HellTunes.spec

Se usa --onedir (no --onefile): arranca más rápido y deja ver los recursos.
Las canciones, sonidos e imagen se copian sin cachés ni ajustes personales.
"""

import os
from pathlib import Path

ROOT = Path(SPECPATH)
ASSETS = ROOT / "assets"


def _is_user_data(path: Path) -> bool:
    return path.name.startswith(".") or "__pycache__" in path.parts


datas = []
if (ASSETS / "Boss.png").is_file():
    datas.append((str(ASSETS / "Boss.png"), "assets"))
for sub in ("sounds", "songs"):
    folder = ASSETS / sub
    if not folder.is_dir():
        continue
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or _is_user_data(path):
            continue
        relative = path.relative_to(folder)
        # PyInstaller interpreta el segundo valor como carpeta de destino.
        destination = os.path.join("assets", sub, str(relative.parent))
        datas.append((str(path), destination))

icon = ASSETS / "helltunes.ico"

a = Analysis(
    ["Main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc", "doctest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HellTunes",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon) if icon.is_file() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="HellTunes",
)
