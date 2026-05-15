#!/usr/bin/env python3
from __future__ import annotations

from ._exception_recording import recordException, installExceptionRecorderBuiltin
import sys
from typing import Any, Callable


def runQtBlockingCall(label: str, callback: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Trace and centralize Qt main-thread blocking calls that cannot run in child processes."""
    name = str(label or getattr(callback, '__name__', 'qt-call') or 'qt-call')
    try:
        print(f'[TRACE:qt-phase] enter label={name}', file=sys.stderr, flush=True)
    except Exception:
        recordException('classes/_qt_phase.py:14', None)
        pass
    try:
        result = callback(*args, **kwargs)
        try:
            print(f'[TRACE:qt-phase] complete label={name} result={result}', file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_qt_phase.py:20', None)
            pass
        return result
    except BaseException as error:
        recordException('classes/_qt_phase.py:23', error)
        try:
            print(f'[TRACE:qt-phase] fault label={name} {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_qt_phase.py:26', None)
            pass
        raise
