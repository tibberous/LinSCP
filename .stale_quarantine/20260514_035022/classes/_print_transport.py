#!/usr/bin/env python3
from __future__ import annotations

"""One-for-one print/stdout/stderr transport for CutiePy/QDpie.

Everything that reaches ``print()``, ``sys.stdout.write()``, or
``sys.stderr.write()`` is mirrored to:
  1. the original console stream,
  2. root debug/cutiepy logs,
  3. logs/debug.log and logs/cutiepy.log,
  4. any registered custom terminal writer.

The FlatLine terminal should register a writer here instead of overriding
``print`` a second time.
"""

import builtins
import os
import sys
import threading  # thread-ok: guarded IO lock/stdin bridge, not app work
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.RLock()
_TLS = threading.local()

_ORIGINAL_PRINT = getattr(builtins, "_CUTIEPY_ORIGINAL_PRINT", builtins.print)
_ORIGINAL_STDOUT = getattr(builtins, "_CUTIEPY_ORIGINAL_STDOUT", getattr(sys, "__stdout__", sys.stdout))
_ORIGINAL_STDERR = getattr(builtins, "_CUTIEPY_ORIGINAL_STDERR", getattr(sys, "__stderr__", sys.stderr))

NEON_GREEN_1F1 = "\x1b[1;38;2;17;255;17m"
BOLD_BRIGHT_RED = "\x1b[1;38;2;255;17;17m"
ANSI_RESET = "\x1b[0m"


def statusWord(ok: bool, *, bang: bool = True) -> str:
    """Return a bold terminal status token for console/log/FlatLine output.

    SUCCESS is intentionally bold neon green #1F1 / RGB(17,255,17).
    FAILED stays bold bright red so failures remain obvious in PowerShell,
    Linux terminals, logs, and the FlatLine Terminal ANSI-to-HTML bridge.
    """
    word = "SUCCESS" if bool(ok) else "FAILED"
    suffix = "!" if bang else ""
    color = NEON_GREEN_1F1 if bool(ok) else BOLD_BRIGHT_RED
    return f"{color}{word}{suffix}{ANSI_RESET}"


def successWord(*, bang: bool = True) -> str:
    return statusWord(True, bang=bang)


def failedWord(*, bang: bool = True) -> str:
    return statusWord(False, bang=bang)


def printStatus(ok: bool, *, prefix: str = "", suffix: str = "", bang: bool = True, file: Any | None = None, flush: bool = True) -> None:
    text = f"{prefix}{statusWord(bool(ok), bang=bang)}{suffix}"
    builtins.print(text, file=file or sys.stdout, flush=flush)


def _root_dir() -> Path:
    raw = os.environ.get("CUTIEPY_ROOT_DIR") or os.environ.get("FLATLINE_ROOT_DIR") or ""
    if raw:
        try:
            return Path(raw).expanduser().resolve()
        except Exception:
            return Path(raw).expanduser()
    try:
        return Path(__file__).resolve().parent.parent
    except Exception:
        return Path.cwd()


def _log_paths(root: Path) -> list[Path]:
    # Root debug.log is the single canonical runtime log.  Older builds also
    # created cutiepy.log and logs/* mirrors; those generated files later got
    # absorbed/renamed and polluted repo handoffs.
    return [root / "debug.log"]


def _delete_generated_compliance_files(root: Path) -> int:
    deleted = 0
    try:
        for folder in (root, root / "logs"):
            if not folder.exists():
                continue
            for pattern in ("DEBUGGER_COMPLIANCE_DETECTOR*.txt", "debugger_compliance_detector*.txt", "*DEBUGGER_COMPLIANCE_DETECTOR*.txt", "*debugger_compliance_detector*.txt"):
                for path in folder.glob(pattern):
                    try:
                        if path.is_file():
                            path.unlink()
                            deleted += 1
                    except Exception:
                        pass
    except Exception:
        pass
    return deleted


def ensureRootDebugLog(root: Path | None = None) -> Path:
    target_root = Path(root).expanduser().resolve() if root is not None else _root_dir()
    path = target_root / "debug.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=True)
        _delete_generated_compliance_files(target_root)
        os.environ.setdefault("CUTIEPY_ROOT_DIR", str(target_root))
        os.environ.setdefault("CUTIEPY_DEBUG_LOG_PATH", str(path))
        os.environ.setdefault("CUTIEPY_RUNTIME_LOG_PATH", str(path))
    except Exception:
        pass
    return path


def looksInternalDiagnostic(text: str) -> bool:
    value = str(text or "").lstrip()
    prefixes = ("[TRACE:", "[DEBUG:", "[WEBENGINE:", "[HEARTBEAT", "[child:", "[WARN:child-output]", "[TRACE:application-lifecycle]", "[TRACE:qt-phase]")
    return value.startswith(prefixes)


def _safe_text(args: tuple[Any, ...], sep: str, end: str) -> str:
    try:
        return sep.join(str(a) for a in args) + end
    except Exception:
        return "<print transport stringify failed>" + end


def _append_logs(text: str) -> None:
    try:
        root = _root_dir()
        for path in _log_paths(root):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8", errors="replace") as handle:
                    handle.write(text)
            except Exception:
                pass
    except Exception:
        pass


def _terminal_writers() -> list[Callable[[str], Any]]:
    writers: list[Callable[[str], Any]] = []
    seen: set[int] = set()
    try:
        for hook in list(getattr(builtins, "_CUTIEPY_CUSTOM_TERMINAL_WRITERS", []) or []):
            if callable(hook) and id(hook) not in seen:
                writers.append(hook)
                seen.add(id(hook))
    except Exception:
        pass
    for name in ("CUTIEPY_CUSTOM_TERMINAL_WRITE", "_CUTIEPY_CUSTOM_TERMINAL_WRITE", "FLATLINE_CUSTOM_TERMINAL_WRITE"):
        try:
            hook = getattr(builtins, name, None)
            if callable(hook) and id(hook) not in seen:
                writers.append(hook)
                seen.add(id(hook))
        except Exception:
            pass
    try:
        registry = getattr(builtins, "_GLOBAL_SHELL_ECHO_REGISTRY", None)
        if registry is not None and hasattr(registry, "write"):
            hook = getattr(registry, "write")
            if callable(hook) and id(hook) not in seen:
                writers.append(hook)
    except Exception:
        pass
    return writers


def _installInheritedTerminalWriterFromEnv() -> None:
    """Reattach the FlatLine terminal pipe after start.py execs cutiepy.py.

    The parent process can register a Python callback in memory, but os.execv
    replaces that process image before the child app starts.  To keep child
    output visible in the already-open FlatLine Terminal, start.py marks the
    terminal pipe FD inheritable and stores it in CUTIEPY_FLATLINE_TERMINAL_FD.
    The child print transport then rebuilds a writer for that FD here.
    """
    if getattr(builtins, "_CUTIEPY_INHERITED_TERMINAL_WRITER_INSTALLED", False):
        return
    raw = os.environ.get("CUTIEPY_FLATLINE_TERMINAL_FD") or os.environ.get("FLATLINE_TERMINAL_FD")
    if not raw:
        return
    try:
        fd = int(str(raw).strip())
        if fd < 0:
            return
    except Exception:
        return
    def _inherited_terminal_write(text: str) -> None:
        # Use low-level os.write instead of wrapping the inherited descriptor in
        # another Python text stream.  This survives the start.py -> cutiepy.py
        # os.execv boundary more reliably and avoids losing child output in the
        # FlatLine Terminal while still mirroring normal print()/stdout/stderr
        # to the real console and logs.
        try:
            data = str(text or "").encode("utf-8", "replace")
            if data:
                os.write(fd, data)
        except Exception:
            pass

    registerCustomTerminalWriter(_inherited_terminal_write)
    builtins._CUTIEPY_INHERITED_TERMINAL_WRITER_INSTALLED = True  # monkeypatch-ok: intentional print transport state
    try:
        _inherited_terminal_write("[TRACE:print-transport] child inherited FlatLine terminal writer active\n")
    except Exception:
        pass


def registerCustomTerminalWriter(writer: Callable[[str], Any] | None) -> None:
    """Register a custom terminal sink used by the central print bus."""
    if not callable(writer):
        return
    try:
        existing = list(getattr(builtins, "_CUTIEPY_CUSTOM_TERMINAL_WRITERS", []) or [])
    except Exception:
        existing = []
    if not any(id(item) == id(writer) for item in existing):
        existing.append(writer)
    builtins._CUTIEPY_CUSTOM_TERMINAL_WRITERS = existing  # monkeypatch-ok: intentional terminal writer registry
    # Legacy names retained for older modules that look up a single hook.
    builtins.CUTIEPY_CUSTOM_TERMINAL_WRITE = writer  # monkeypatch-ok: legacy terminal writer hook
    builtins._CUTIEPY_CUSTOM_TERMINAL_WRITE = writer  # monkeypatch-ok: legacy terminal writer hook
    builtins.FLATLINE_CUSTOM_TERMINAL_WRITE = writer  # monkeypatch-ok: legacy terminal writer hook


def unregisterCustomTerminalWriter(writer: Callable[[str], Any] | None = None) -> None:
    try:
        existing = list(getattr(builtins, "_CUTIEPY_CUSTOM_TERMINAL_WRITERS", []) or [])
        if writer is None:
            existing = []
        else:
            existing = [item for item in existing if id(item) != id(writer)]
        builtins._CUTIEPY_CUSTOM_TERMINAL_WRITERS = existing  # monkeypatch-ok: intentional terminal writer registry
        if not existing:
            for name in ("CUTIEPY_CUSTOM_TERMINAL_WRITE", "_CUTIEPY_CUSTOM_TERMINAL_WRITE", "FLATLINE_CUSTOM_TERMINAL_WRITE"):
                try:
                    delattr(builtins, name)  # monkeypatch-ok: unregister legacy terminal writer hook
                except Exception:
                    pass
    except Exception:
        pass


def _write_custom_terminal(text: str) -> None:
    if looksInternalDiagnostic(text):
        return
    for hook in _terminal_writers():
        try:
            hook(text)
        except Exception:
            pass


class _TransportStream:
    def __init__(self, name: str, original: Any):
        self.name = str(name or "stdout")
        self._original = original
        self.encoding = getattr(original, "encoding", "utf-8")
        self.errors = getattr(original, "errors", "replace")

    def write(self, text: Any) -> int:
        value = str(text if text is not None else "")
        _emit(value, original_stream=self._original, mirror_console=True, mirror_logs=True, mirror_terminal=True)
        return len(value)

    def flush(self) -> None:
        try:
            self._original.flush()
        except Exception:
            pass

    def isatty(self) -> bool:
        try:
            return bool(self._original.isatty())
        except Exception:
            return False

    def fileno(self) -> int:
        return self._original.fileno()

    def __getattr__(self, name: str):
        return getattr(self._original, name)


def _stream_original(file_obj: Any, fallback: Any) -> Any:
    if isinstance(file_obj, _TransportStream):
        return file_obj._original
    return fallback


def _emit(text: str, *, original_stream: Any | None, mirror_console: bool, mirror_logs: bool, mirror_terminal: bool) -> None:
    if not text:
        return
    # Prevent recursion if a terminal hook or original stream itself prints.
    if bool(getattr(_TLS, "active", False)):
        try:
            if mirror_console and original_stream is not None:
                original_stream.write(text)
                original_stream.flush()
        except Exception:
            pass
        return
    with _LOCK:
        _TLS.active = True
        try:
            if mirror_console and original_stream is not None:
                try:
                    original_stream.write(text)
                    original_stream.flush()
                except Exception:
                    pass
            if mirror_logs:
                _append_logs(text)
            if mirror_terminal:
                _write_custom_terminal(text)
        finally:
            _TLS.active = False


def installPrintTransport(root: str | os.PathLike[str] | None = None, *, replace_streams: bool = True) -> None:
    if root:
        try:
            os.environ["CUTIEPY_ROOT_DIR"] = str(Path(root).expanduser().resolve())
        except Exception:
            os.environ["CUTIEPY_ROOT_DIR"] = str(root)

    ensureRootDebugLog(_root_dir())
    _installInheritedTerminalWriterFromEnv()

    if not getattr(builtins, "_CUTIEPY_PRINT_TRANSPORT_INSTALLED", False):
        builtins._CUTIEPY_ORIGINAL_PRINT = _ORIGINAL_PRINT  # monkeypatch-ok: preserve original print for transport restore
        builtins._CUTIEPY_ORIGINAL_STDOUT = _ORIGINAL_STDOUT  # monkeypatch-ok: preserve original stdout for transport restore
        builtins._CUTIEPY_ORIGINAL_STDERR = _ORIGINAL_STDERR  # monkeypatch-ok: preserve original stderr for transport restore

        def transported_print(*args: Any, **kwargs: Any) -> None:
            sep = str(kwargs.pop("sep", " "))
            end = str(kwargs.pop("end", "\n"))
            flush = bool(kwargs.pop("flush", False))
            file_obj = kwargs.pop("file", None)
            # print() with an arbitrary file should still write to that file, but
            # console/stdout/stderr prints are routed through the central bus.
            text = _safe_text(args, sep, end)
            if file_obj is None or isinstance(file_obj, _TransportStream) or file_obj in (sys.stdout, sys.stderr, _ORIGINAL_STDOUT, _ORIGINAL_STDERR):
                target = _ORIGINAL_STDERR if file_obj in (sys.stderr, _ORIGINAL_STDERR) or (isinstance(file_obj, _TransportStream) and file_obj.name == "stderr") else _ORIGINAL_STDOUT
                _emit(text, original_stream=target, mirror_console=True, mirror_logs=True, mirror_terminal=True)
                if flush:
                    try:
                        target.flush()
                    except Exception:
                        pass
            else:
                try:
                    _ORIGINAL_PRINT(*args, sep=sep, end=end, file=file_obj, flush=flush, **kwargs)
                finally:
                    _append_logs(text)
                    _write_custom_terminal(text)

        builtins.print = transported_print  # monkeypatch-ok: intentional central print transport
        builtins._CUTIEPY_PRINT_TRANSPORT_INSTALLED = True  # monkeypatch-ok: print transport install flag

    if replace_streams:
        if not isinstance(sys.stdout, _TransportStream):
            sys.stdout = _TransportStream("stdout", _ORIGINAL_STDOUT)  # type: ignore[assignment]  # monkeypatch-ok: intentional stdout transport
        if not isinstance(sys.stderr, _TransportStream):
            sys.stderr = _TransportStream("stderr", _ORIGINAL_STDERR)  # type: ignore[assignment]  # monkeypatch-ok: intentional stderr transport


__all__ = [
    "installPrintTransport",
    "registerCustomTerminalWriter",
    "unregisterCustomTerminalWriter",
    "statusWord",
    "successWord",
    "failedWord",
    "printStatus",
    "ensureRootDebugLog",
    "looksInternalDiagnostic",
]
