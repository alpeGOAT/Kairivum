# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for Kairivum (Windows onedir bundle)."""

import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src" / "kairivum"

# Windows file properties (Details tab, Task Manager, SmartScreen), versioned
# from ``kairivum.__version__`` so the executable never drifts from the code.
VERSION = re.search(
    r'^__version__ = "([^"]+)"', (SRC / "__init__.py").read_text(encoding="utf-8"), re.M
).group(1)
_numeric = [int(part) for part in re.findall(r"\d+", VERSION.split(".dev")[0])][:4]
VERSION_TUPLE = tuple(_numeric + [0] * (4 - len(_numeric)))

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=VERSION_TUPLE, prodvers=VERSION_TUPLE),
    kids=[
        StringFileInfo([
            StringTable("040904B0", [
                StringStruct("CompanyName", "Kairivum"),
                StringStruct("FileDescription", "Kairivum"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "Kairivum"),
                StringStruct("LegalCopyright", "Copyright (c) 2026 Kairivum. MIT License."),
                StringStruct("OriginalFilename", "Kairivum.exe"),
                StringStruct("ProductName", "Kairivum"),
                StringStruct("ProductVersion", VERSION),
                StringStruct("Comments", "Minimalist Windows desktop countdown timer."),
            ])
        ]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

datas = [
    (str(SRC / "ui" / "styles.qss"), "kairivum/ui"),
    (str(SRC / "assets" / "branding"), "kairivum/assets/branding"),
    (str(SRC / "assets" / "sounds"), "kairivum/assets/sounds"),
    (str(ROOT / "LICENSE"), "."),
]

excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "tkinter",
    "unittest",
    "pytest",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "PySide6.QtMultimedia",
        "PySide6.QtNetwork",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kairivum",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(SRC / "assets" / "branding" / "kairivum.ico"),
    version=version_info,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Kairivum",
)
