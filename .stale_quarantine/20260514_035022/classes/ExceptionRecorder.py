from __future__ import annotations
import sys
try:
    from ._exception_recording import recordException as _recordException
except Exception:
    _recordException = None

def recordException(context: str, error=None, **kwargs) -> int:  # noqa: N802
    try:
        if _recordException is not None:
            return int(_recordException(context, error, **kwargs) or 0)
    except Exception:
        pass
    try:
        detail = f"{type(error).__name__}: {error}" if error is not None else "<unknown>"
        print(f"[WARN:ExceptionRecorder] {context}: {detail}", file=sys.stderr, flush=True)
    except Exception:
        pass
    return 0
