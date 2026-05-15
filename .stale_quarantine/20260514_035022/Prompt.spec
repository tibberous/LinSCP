# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(__file__).resolve().parent

def existing_file(name):
    path = ROOT / name
    return (str(path), name) if path.exists() else None

def existing_dir(name):
    path = ROOT / name
    return (str(path), name) if path.exists() else None

_datas = []
_binaries = []
_hiddenimports = []
for item in (
    existing_dir('assets'),
    existing_dir('debs'),
    existing_dir('vendor'),
):
    if item is not None:
        _datas.append(item)


# Qt WebEngine packaging hardening: blank installed panes are usually caused by
# missing Chromium resources, translations, helper process binaries, or hidden
# Qt modules. Keep this explicit so the EXE has the same WebEngine runtime as
# the dev interpreter.
try:
    _datas += collect_data_files('PySide6')
    _binaries += collect_dynamic_libs('PySide6')
    _hiddenimports += collect_submodules('PySide6.QtWebEngineCore')
    _hiddenimports += collect_submodules('PySide6.QtWebEngineWidgets')
    _hiddenimports += collect_submodules('PySide6.QtWebChannel')
except Exception:
    pass

_version = ROOT / 'build' / 'prompt_version_info.txt'
_icon = ROOT / 'icon.ico'

a = Analysis(
    [str(ROOT / 'prompt_app.py')],
    pathex=[str(ROOT)],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hiddenimports + [
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'PySide6.QtPrintSupport',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtWebChannel',
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Prompt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(_version) if _version.exists() else None,
    icon=[str(_icon)] if _icon.exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Prompt',
)
