#!/usr/bin/env python3
from __future__ import annotations

"""CutiePy language package bridge.

This package keeps the split bundle layout expected by the launcher while
re-exporting the legacy single-file ``languages.py`` symbols used by the app.
"""

import importlib.util
from pathlib import Path

_LEGACY_PATH = Path(__file__).resolve().parent.parent / "languages.py"
_spec = importlib.util.spec_from_file_location("_cutiepy_legacy_languages", _LEGACY_PATH)
_module = importlib.util.module_from_spec(_spec) if _spec and _spec.loader else None
if _module is not None and _spec and _spec.loader:
    _spec.loader.exec_module(_module)
    for _name, _value in vars(_module).items():
        if _name.startswith("__") and _name not in {"__all__", "__doc__"}:
            continue
        globals()[_name] = _value

try:
    CoreString
except NameError:
    class CoreString:
        EMPTY_STRING = ""
        SPACE = " "
        NEWLINE = "\n"

try:
    CutiePyCoreString
except NameError:
    CutiePyCoreString = CoreString

try:
    CutiePyDictKey
except NameError:
    class CutiePyDictKey:
        pass

__all__ = [name for name in globals() if not name.startswith("_")]
