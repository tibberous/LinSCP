#!/usr/bin/env python3
from __future__ import annotations

"""CutiePy RuntimeLog compatibility shim.

The canonical RuntimeLog lives in start.py after the TrioDesktop log-safety merge.
This module exists so older helper scripts that import runtime_log.Log still work.
"""

from pathlib import Path
from typing import Any
import os
import threading


class Log:
    buffer: list[str] = []
    bufferLineCount: int = 0
    bufferLimit: int = 30
    path: Path = Path(str(os.environ.get('CUTIEPY_RUNTIME_LOG_PATH') or os.environ.get('CUTIEPY_DEBUG_LOG_PATH') or os.environ.get('TRIO_RUNTIME_LOG_PATH') or os.environ.get('TRIO_DEBUG_LOG_PATH') or (Path(__file__).resolve().parent / 'debug.log'))).expanduser().resolve()
    _lock = threading.RLock()

    @classmethod
    def configure(cls, path: str | Path | None = None, *, buffer_limit: int | None = None, reset: bool = False) -> Path:
        if path is not None:
            cls.path = Path(path).expanduser().resolve()
        if buffer_limit is not None:
            cls.bufferLimit = max(1, int(buffer_limit or 30))
        for key in ('CUTIEPY_RUNTIME_LOG_PATH', 'CUTIEPY_DEBUG_LOG_PATH', 'CUTIEPY_LAUNCHER_DEBUG_LOG_PATH', 'TRIO_RUNTIME_LOG_PATH', 'TRIO_DEBUG_LOG_PATH', 'TRIO_LAUNCHER_DEBUG_LOG_PATH'):
            os.environ.setdefault(key, str(cls.path))
        cls.path.parent.mkdir(parents=True, exist_ok=True)
        if reset:
            cls.path.write_text('', encoding='utf-8')
            cls.buffer = []
            cls.bufferLineCount = 0
        return cls.path

    @classmethod
    def current_path(cls) -> Path:
        return cls.path

    @classmethod
    def _line_count(cls, text: str) -> int:
        return max(1, text.count('\n') + (0 if text.endswith('\n') else 1)) if text else 0

    @classmethod
    def log(cls, text: Any = '', *parts: Any, sep: str = ' ', end: str = '', channel: str = 'runtime', flush: bool = False) -> int:
        rendered = str(sep).join([str(text), *[str(p) for p in parts]]) if parts else str(text or '')
        if end:
            rendered += str(end)
        if not rendered:
            if flush:
                cls.flush(final=True)
            return 0
        with cls._lock:
            cls.buffer.append(rendered)
            cls.bufferLineCount += cls._line_count(rendered)
            should_flush = flush or cls.bufferLineCount >= cls.bufferLimit
        if should_flush:
            cls.flush(final=bool(flush))
        return len(rendered)

    @classmethod
    def warn(cls, text: Any = '', *parts: Any, **kwargs: Any) -> int:
        rendered = ' '.join([str(text or ''), *[str(p) for p in parts]]).strip()
        return cls.log(f'[WARN:log] {rendered}\n', flush=True, **kwargs)

    @classmethod
    def flush(cls, final: bool = False) -> int:
        with cls._lock:
            payload = ''.join(cls.buffer)
            cls.buffer = []
            cls.bufferLineCount = 0
        if not payload:
            return 0
        cls.path.parent.mkdir(parents=True, exist_ok=True)
        with cls.path.open('a', encoding='utf-8', errors='replace') as handle:
            written = handle.write(payload)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except Exception:
                pass
            return int(written or 0)

    @classmethod
    def flushAllLogs(cls, *args: Any, **kwargs: Any) -> int:
        return cls.flush(final=True)

    @classmethod
    def close(cls) -> None:
        cls.flushAllLogs()

    @classmethod
    def absorbSidecarLogs(cls, base_dir: str | Path | None = None, *, max_bytes_per_file: int = 8 * 1024 * 1024) -> int:
        deleted = 0
        try:
            root = Path(base_dir or cls.path.parent).expanduser().resolve()
            for folder in (root, root / 'logs'):
                if not folder.exists():
                    continue
                for pattern in ('DEBUGGER_COMPLIANCE_DETECTOR*.txt', 'debugger_compliance_detector*.txt', '*.log.absorbed-*', '.auto-deploy-child.*'):
                    for path in folder.glob(pattern):
                        try:
                            if path.is_file() and path.resolve() != cls.path.resolve():
                                path.unlink()
                                deleted += 1
                        except Exception:
                            pass
        except Exception:
            pass
        return deleted
