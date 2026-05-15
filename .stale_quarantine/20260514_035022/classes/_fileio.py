#!/usr/bin/env python3
from __future__ import annotations

from ._exception_recording import recordException, installExceptionRecorderBuiltin
try:
    from File import File as CanonicalFile
except Exception:
    CanonicalFile = None
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any


def _traceFileIo(action: str, path: object, detail: str = "") -> None:
    try:
        if str(os.environ.get("CUTIEPY_TRACE_FILE_IO", "1") or "1").strip().lower() in {"0", "false", "no", "off"}:
            return
        text = f"[TRACE:file-io] action={action} path={path}"
        if detail:
            text += f" {detail}"
        print(text, file=sys.stderr, flush=True)
    except Exception:
        recordException('classes/_fileio.py:21', None)
        pass


def tracedReadText(path: str | Path, *args: Any, **kwargs: Any) -> str:
    target = Path(path)
    _traceFileIo("read_text", target)
    if CanonicalFile is not None:
        encoding = kwargs.pop("encoding", "utf-8")
        errors = kwargs.pop("errors", "replace")
        return CanonicalFile(target).readText(encoding=encoding, errors=errors)
    return target.read_text(*args, **kwargs)  # file-io-ok: fallback if canonical File import fails


def tracedWriteText(path: str | Path, data: str, *args: Any, **kwargs: Any) -> int:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _traceFileIo("write_text", target, f"chars={len(str(data))}")
    if CanonicalFile is not None:
        encoding = kwargs.pop("encoding", "utf-8")
        return len(str(data)) if CanonicalFile(target).writeText(str(data), encoding=encoding) else 0
    return target.write_text(data, *args, **kwargs)  # file-io-ok: fallback if canonical File import fails


def tracedOpen(path: str | Path, *args: Any, **kwargs: Any):
    target = Path(path)
    mode = str(args[0] if args else kwargs.get("mode", "r"))
    if any(flag in mode for flag in ("w", "a", "x", "+")):
        target.parent.mkdir(parents=True, exist_ok=True)
    _traceFileIo("open", target, f"mode={mode}")
    return target.open(*args, **kwargs)  # file-io-ok: centralized traced wrapper


def tracedCopy2(source: str | Path, destination: str | Path, *args: Any, **kwargs: Any):
    src = Path(source)
    dst = Path(destination)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _traceFileIo("copy2", src, f"dest={dst}")
    if CanonicalFile is not None:
        return str(dst) if CanonicalFile(src).copyTo(dst) else None
    return shutil.copy2(str(src), str(dst), *args, **kwargs)  # file-io-ok: fallback if canonical File import fails


def tracedMove(source: str | Path, destination: str | Path, *args: Any, **kwargs: Any):
    src = Path(source)
    dst = Path(destination)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _traceFileIo("move", src, f"dest={dst}")
    if CanonicalFile is not None:
        return str(dst) if CanonicalFile(src).moveTo(dst) else None
    return shutil.move(str(src), str(dst), *args, **kwargs)  # file-io-ok: fallback if canonical File import fails


def tracedZipFile(path: str | Path, *args: Any, **kwargs: Any):
    target = Path(path)
    _traceFileIo("zipfile", target)
    return zipfile.ZipFile(str(target), *args, **kwargs)  # file-io-ok: centralized traced wrapper
