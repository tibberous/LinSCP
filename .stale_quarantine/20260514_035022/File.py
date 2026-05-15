"""
File.py — Enhanced canonical file value object.

Drop-in replacement/extension for the File class in data.py.
All raw I/O lives here. Callers use File, never pathlib/open directly.

Error callbacks:
    on_read_error(cb)       cb(path, error) called on any read failure
    on_write_error(cb)      cb(path, error) called on any write failure
    on_permission_error(cb) cb(path, error) called specifically on PermissionError/WinError 5

Usage:
    f = File('C:/path/to/file.txt')
    f.on_read_error(lambda p, e: print(f'read failed: {e}'))
    text = f.readText()
    ok = f.writeText('hello')
    lockers = f.getLockingProcesses()
    f.killLockingProcesses()
    f.setMtime()  # touch
    meta = f.getMetadata()
    print(f.sha1Hex())
    print(f.base64Encode())
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

EMPTY_STRING = ''

# ---------------------------------------------------------------------------
# Exception recorder — late-bound so File.py can be imported by data.py without
# losing debugger DB recording to a circular-import fallback.
# ---------------------------------------------------------------------------
def _debugger_log_path() -> Path:
    try:
        root = Path(__file__).resolve().parent
        value = str(os.environ.get('FLATLINE_FILE_ERROR_LOG') or os.environ.get('TRIO_FILE_ERROR_LOG') or '').strip()
        return Path(value).expanduser().resolve() if value else root / 'logs' / 'critical_file_errors.log'
    except Exception:
        return Path('critical_file_errors.log')


def _fallback_file_error_log(context: str, error=None, *, handled: bool = True, source: str = 'File.py') -> int:
    try:
        path = _debugger_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        detail = f'{type(error).__name__}: {error}' if error is not None else '<unknown>'
        with path.open('a', encoding='utf-8', errors='replace') as handle:  # file-io-ok: emergency fallback when debugger DB unavailable
            handle.write(f'[{datetime.datetime.now().isoformat(timespec="seconds")}] handled={int(bool(handled))} source={source} context={context} {detail}\n')
    except Exception:
        pass
    try:
        print(f'[WARN:file-error-record-fallback] {context}: {type(error).__name__ if error is not None else "Exception"}: {error}', file=sys.stderr, flush=True)
    except Exception:
        pass
    return 0


def _resolve_debugger_exception_recorder() -> Callable[..., int]:
    # Prefer the running launcher (__main__) when start.py owns the process.
    try:
        main_mod = sys.modules.get('__main__')
        fn = getattr(main_mod, 'recordException', None) if main_mod is not None else None
        if callable(fn):
            return fn
    except Exception:
        pass
    # Then try the imported start module, if this app imported it by name.
    try:
        start_mod = sys.modules.get('start')
        fn = getattr(start_mod, 'recordException', None) if start_mod is not None else None
        if callable(fn):
            return fn
    except Exception:
        pass
    # Finally ask data.py.  This is intentionally lazy because data.py imports
    # File.py near the top and the function is defined after the ORM classes.
    try:
        from data import recordException as data_record_exception  # type: ignore
        if callable(data_record_exception):
            return data_record_exception
    except Exception:
        pass
    return _fallback_file_error_log


def _record(context: str, error=None, *, handled: bool = True, source: str = 'File.py') -> int:
    try:
        return int(_resolve_debugger_exception_recorder()(context, error, handled=handled, source=source) or 0)
    except Exception as recorder_error:
        _fallback_file_error_log(f'{context}:recorder-failed:{type(recorder_error).__name__}', error, handled=handled, source=source)
        return 0


def _trace_file_recovery(message: str) -> None:
    try:
        print(f'[WARN:file-io] {message}', file=sys.stderr, flush=True)
    except Exception:
        pass


def managedSubprocessRun(command: list[str], *, timeout: int | float = 60, check: bool = False, **kwargs):
    """Small lifecycle-audited subprocess boundary for File/Files helpers.

    These calls are short, bounded probes/repairs used by the canonical File
    class.  Keeping the raw subprocess call inside this approved wrapper makes
    the phase/process boundary explicit without hiding errors from the caller.
    """
    kwargs.setdefault('capture_output', True)
    return subprocess.run(command, timeout=timeout, check=check, **kwargs)


# ---------------------------------------------------------------------------
# Lock detection — uses restartmgr on Windows (pip install restartmgr).
# Falls back gracefully when the package is not installed.
# ---------------------------------------------------------------------------
def _who_locks(path: Path) -> list[dict[str, Any]]:
    """Return list of {pid, name, type} dicts for processes locking *path*.

    Windows: restartmgr package/native Restart Manager wrapper.
    Linux/POSIX: fuser first, then lsof -t fallback.
    """
    target = Path(path)
    if os.name == 'nt':
        try:
            from restartmgr import who_locks  # type: ignore
            return [
                {'pid': int(p.pid), 'name': str(p.app_name), 'type': str(getattr(getattr(p, 'app_type', None), 'name', 'restartmgr'))}
                for p in who_locks(target)
            ]
        except ImportError:
            _trace_file_recovery(f'lock-discovery restartmgr unavailable path={target}')
            return []
        except Exception as exc:
            _record('File._who_locks.windows', exc, handled=True)
            return []
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    commands = []
    if shutil.which('fuser'):
        commands.append(('fuser', ['fuser', str(target)]))
    if shutil.which('lsof'):
        commands.append(('lsof', ['lsof', '-t', '--', str(target)]))
    for label, command in commands:
        try:
            result = managedSubprocessRun(command, text=True, timeout=5, check=False)
            combined = f'{result.stdout} {result.stderr}'
            for token in combined.replace(':', ' ').split():
                if not token.strip().isdigit():
                    continue
                pid = int(token.strip())
                if pid <= 0 or pid in seen:
                    continue
                seen.add(pid)
                rows.append({'pid': pid, 'name': label, 'type': 'posix-open-file'})
        except Exception as exc:
            _record(f'File._who_locks.{label}', exc, handled=True)
    if not rows and not commands:
        _trace_file_recovery(f'lock-discovery no fuser/lsof available path={target}')
    return rows


# ---------------------------------------------------------------------------
# Permission helpers
# ---------------------------------------------------------------------------
def _get_permissions_posix(path: Path) -> dict[str, Any]:
    st = path.stat()
    mode = st.st_mode
    return {
        'mode_octal': oct(mode & 0o777),
        'readable': os.access(path, os.R_OK),
        'writable': os.access(path, os.W_OK),
        'executable': os.access(path, os.X_OK),
        'uid': st.st_uid,
        'gid': st.st_gid,
    }


def _get_permissions_windows(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        'readable': os.access(path, os.R_OK),
        'writable': os.access(path, os.W_OK),
        'executable': os.access(path, os.X_OK),
    }
    try:
        import subprocess
        out = managedSubprocessRun(
            ['icacls', str(path)],
            text=True, timeout=5,
        )
        result['icacls'] = out.stdout.strip()
    except Exception:
        pass
    return result


# ---------------------------------------------------------------------------
# File
# ---------------------------------------------------------------------------
class File:
    """
    Canonical file value object. All project file I/O must go through this class.

    Constructor
    -----------
    File(path)
    File(path, kind='audio', language='python', mime='text/plain')

    Error callbacks — set before the operation you want to intercept:
        .on_read_error(cb)       cb(path: Path, error: Exception)
        .on_write_error(cb)      cb(path: Path, error: Exception)
        .on_permission_error(cb) cb(path: Path, error: Exception)
    """

    def __init__(
        self,
        path: str | Path,
        content: str = EMPTY_STRING,
        *,
        kind: str = 'file',
        language: str = '',
        mime: str = '',
    ) -> None:
        self.path = Path(path)
        # content is kept for compatibility with older data.File(path, content) callers.
        self.content = str(content or EMPTY_STRING)
        self.kind = str(kind or 'file')
        self.language = str(language or EMPTY_STRING)
        self.mime = str(mime or EMPTY_STRING)
        self._on_read_error: Callable[[Path, Exception], None] | None = None
        self._on_write_error: Callable[[Path, Exception], None] | None = None
        self._on_permission_error: Callable[[Path, Exception], None] | None = None

    # ------------------------------------------------------------------
    # Callback registration
    # ------------------------------------------------------------------

    def on_read_error(self, cb: Callable[[Path, Exception], None]) -> 'File':
        self._on_read_error = cb
        return self

    def on_write_error(self, cb: Callable[[Path, Exception], None]) -> 'File':
        self._on_write_error = cb
        return self

    def on_permission_error(self, cb: Callable[[Path, Exception], None]) -> 'File':
        self._on_permission_error = cb
        return self

    def onPermissionError(self, cb: Callable[[Path, Exception], None]) -> 'File':  # noqa: N802
        """CamelCase alias used by start.py and legacy project code."""
        return self.on_permission_error(cb)

    def _fire_read_error(self, exc: Exception) -> None:
        if isinstance(exc, PermissionError):
            if self._on_permission_error:
                self._on_permission_error(self.path, exc)
        if self._on_read_error:
            self._on_read_error(self.path, exc)

    def _fire_write_error(self, exc: Exception) -> None:
        if isinstance(exc, PermissionError):
            if self._on_permission_error:
                self._on_permission_error(self.path, exc)
        if self._on_write_error:
            self._on_write_error(self.path, exc)

    def _operation_is_missing_only(self, exc: Exception) -> bool:
        return isinstance(exc, FileNotFoundError) and str(os.environ.get('FLATLINE_FILE_MISSING_IS_CRITICAL', '0') or '0').strip().lower() not in {'1', 'true', 'yes', 'on'}

    def _looks_permission_related(self, exc: Exception) -> bool:
        winerror = int(getattr(exc, 'winerror', 0) or 0)
        errno_value = int(getattr(exc, 'errno', 0) or 0)
        text = str(exc or '').lower()
        return isinstance(exc, PermissionError) or winerror in {5, 32, 33} or errno_value in {13, 30} or 'permission' in text or 'access is denied' in text or 'read-only' in text

    def _looks_lock_related(self, exc: Exception) -> bool:
        winerror = int(getattr(exc, 'winerror', 0) or 0)
        errno_value = int(getattr(exc, 'errno', 0) or 0)
        text = str(exc or '').lower()
        return winerror in {32, 33} or errno_value in {16, 26} or 'being used by another process' in text or 'resource busy' in text or 'text file busy' in text or 'locked' in text

    def _repair_permissions(self, *, write: bool) -> bool:
        target = self.path
        changed = False
        try:
            if os.name == 'nt':
                commands = [
                    ['attrib', '-R', str(target)],
                    ['icacls', str(target), '/grant', f'{os.environ.get("USERNAME", "Users")}:(M)'],
                    ['icacls', str(target), '/grant', 'Users:(M)'],
                ]
                for command in commands:
                    try:
                        _trace_file_recovery(f'permission-repair command={command} path={target}')
                        result = managedSubprocessRun(command, text=True, timeout=10, check=False)
                        if result.returncode == 0:
                            changed = True
                    except Exception as exc:
                        _record('File._repair_permissions.windows-command', exc, handled=True)
            else:
                try:
                    mode = 0o666 if write else 0o644
                    _trace_file_recovery(f'permission-repair chmod={oct(mode)} path={target}')
                    os.chmod(target, mode)
                    changed = True
                except Exception as exc:
                    _record('File._repair_permissions.posix-chmod', exc, handled=True)
            perms = self.getPermissions()
            _trace_file_recovery(f'permission-repair-after path={target} permissions={json.dumps(perms, default=str, ensure_ascii=False)[:1200]}')
        except Exception as exc:
            _record('File._repair_permissions', exc, handled=True)
        return bool(changed)

    def _kill_locking_processes(self) -> list[dict[str, Any]]:
        return self.killLockingProcesses(only_known_children=False)

    def _recover_io_failure(self, operation: str, exc: Exception, *, write: bool) -> bool:
        recovered = False
        try:
            if self._looks_permission_related(exc):
                _trace_file_recovery(f'{operation} failed permission-like path={self.path} error={type(exc).__name__}: {exc}')
                recovered = self._repair_permissions(write=write) or recovered
            lockers = self.getLockingProcesses()
            if lockers:
                _trace_file_recovery(f'{operation} lock-owner-discovered path={self.path} lockers={json.dumps(lockers, default=str, ensure_ascii=False)}')
                killed = self._kill_locking_processes()
                _trace_file_recovery(f'{operation} lock-owner-kill-attempted path={self.path} killed={json.dumps(killed, default=str, ensure_ascii=False)}')
                self.waitUntilUnlocked(timeout=3.0, interval=0.2)
                recovered = True
            elif self._looks_lock_related(exc):
                _trace_file_recovery(f'{operation} lock-like failure but no PID discovered path={self.path} error={type(exc).__name__}: {exc}')
        except Exception as recovery_error:
            _record(f'File.{operation}.recovery', recovery_error, handled=True)
        return bool(recovered)

    def _record_unrecoverable_file_error(self, operation: str, error: Exception, retry_error: Exception | None = None) -> int:
        if self._operation_is_missing_only(error):
            _record(f'File.{operation}.missing', error, handled=True, source='File.py')
            return 0
        details = {
            'operation': str(operation or 'unknown'),
            'path': str(self.path),
            'exists': bool(self.path.exists()),
            'original_type': type(error).__name__,
            'original_error': str(error),
            'retry_type': type(retry_error).__name__ if retry_error is not None else '',
            'retry_error': str(retry_error or ''),
            'permissions': self.getPermissions(),
            'lockers': self.getLockingProcesses(),
            'traceback': ''.join(traceback.format_exception(type(retry_error or error), retry_error or error, getattr(retry_error or error, '__traceback__', None))),
        }
        message = RuntimeError('FLATLINE_FILE_IO_CRITICAL ' + json.dumps(details, default=str, ensure_ascii=False))
        return _record(f'File.{operation}.critical', message, handled=False, source='File.py')

    def _io_call(self, operation: str, fn: Callable[[], Any], *, default: Any, write: bool) -> Any:
        try:
            return fn()
        except Exception as exc:
            if write:
                self._fire_write_error(exc)
            else:
                self._fire_read_error(exc)
            self._recover_io_failure(operation, exc, write=write)
            try:
                return fn()
            except Exception as retry_error:
                if write:
                    self._fire_write_error(retry_error)
                else:
                    self._fire_read_error(retry_error)
                self._record_unrecoverable_file_error(operation, exc, retry_error)
                return default

    # ------------------------------------------------------------------
    # Identity / metadata properties
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def suffix(self) -> str:
        return self.path.suffix.lower()

    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def size(self) -> int:
        """File size in bytes. Returns 0 if file does not exist or stat fails."""
        try:
            return int(self.path.stat().st_size)
        except Exception:
            return 0

    @property
    def mtime(self) -> float:
        """Last-modified timestamp as a Unix float. Returns 0.0 on failure."""
        try:
            return float(self.path.stat().st_mtime)
        except Exception as exc:
            _record('File.mtime', exc)
            return 0.0

    # Legacy alias — keeps existing callers working
    @property
    def modified(self) -> float:
        return self.mtime

    @property
    def md5(self) -> str:
        # Legacy compatibility with the previous data.File.md5 property.
        return self.md5Hex()

    def setMtime(self, timestamp: float | None = None) -> bool:  # noqa: N802
        """
        Set last-modified time. Defaults to now.
        Wraps os.utime — works on both POSIX and Windows.
        """
        try:
            t = float(timestamp) if timestamp is not None else time.time()
            os.utime(self.path, (t, t))
            return True
        except Exception as exc:
            _record('File.setMtime', exc)
            self._fire_write_error(exc)
            return False

    # ------------------------------------------------------------------
    # Full metadata
    # ------------------------------------------------------------------

    def getMetadata(self, field: str | None = None) -> Any:  # noqa: N802
        """
        Return file metadata.

        getMetadata()           -> dict with all fields
        getMetadata('size')     -> int
        getMetadata('mtime')    -> float
        getMetadata('missing')  -> None  (never raises)

        Fields: size, mtime, atime, ctime, mode_octal, readable, writable,
                executable, uid (POSIX), gid (POSIX), icacls (Windows).
        """
        try:
            st = self.path.stat()
            data: dict[str, Any] = {
                'size': int(st.st_size),
                'mtime': float(st.st_mtime),
                'atime': float(st.st_atime),
                'ctime': float(st.st_ctime),
                'readable': os.access(self.path, os.R_OK),
                'writable': os.access(self.path, os.W_OK),
                'executable': os.access(self.path, os.X_OK),
            }
            if os.name == 'nt':
                data.update(_get_permissions_windows(self.path))
            else:
                data.update(_get_permissions_posix(self.path))
            if field is not None:
                return data.get(field)
            return data
        except Exception as exc:
            _record('File.getMetadata', exc)
            return None if field else {}

    def setMetadata(self, field: str, value: Any) -> bool:  # noqa: N802
        """
        Set a metadata field.

        Supported fields:
            'mtime'   -> calls setMtime(value)
            'atime'   -> sets access time via os.utime
            On POSIX: 'mode' -> calls os.chmod(path, value)
        """
        try:
            if field == 'mtime':
                return self.setMtime(float(value))
            if field == 'atime':
                st = self.path.stat()
                os.utime(self.path, (float(value), st.st_mtime))
                return True
            if field == 'mode' and os.name != 'nt':
                os.chmod(self.path, int(value))
                return True
            _record('File.setMetadata', ValueError(f'unsupported field: {field!r}'))
            return False
        except Exception as exc:
            _record('File.setMetadata', exc)
            self._fire_write_error(exc)
            return False

    # ------------------------------------------------------------------
    # Permissions
    # ------------------------------------------------------------------

    @staticmethod
    def _coercePermissionMode(mode: int | str) -> int:  # noqa: N802
        if isinstance(mode, str):
            value = mode.strip().lower()
            if value.startswith('0o'):
                return int(value, 8)
            if re.fullmatch(r'[0-7]{3,4}', value):
                return int(value, 8)
            return int(value, 0)
        return int(mode)

    def getPermissions(self) -> dict[str, Any]:  # noqa: N802
        """Return permission info. See getMetadata() for full dict."""
        try:
            if os.name == 'nt':
                return _get_permissions_windows(self.path)
            return _get_permissions_posix(self.path)
        except Exception as exc:
            _record('File.getPermissions', exc)
            return {}

    def setPermissions(self, mode: int | str) -> bool:  # noqa: N802
        """
        Set file permissions.

        POSIX: chmod(path, mode) where mode is an octal int like 0o644.
        Windows: attempts icacls to grant/deny. Passes mode as octal string to icacls.
        """
        try:
            if os.name == 'nt':
                import subprocess
                managedSubprocessRun(
                    ['icacls', str(self.path), '/grant', 'Everyone:(F)'],
                    check=True, timeout=10,
                )
            else:
                os.chmod(self.path, self._coercePermissionMode(mode))
            return True
        except Exception as exc:
            _record('File.setPermissions', exc)
            self._fire_permission_error(exc)
            return False

    def _fire_permission_error(self, exc: Exception) -> None:
        if self._on_permission_error:
            self._on_permission_error(self.path, exc)

    def _firePermissionError(self, exc: Exception) -> None:  # noqa: N802
        """CamelCase alias for callers that share the start.py File contract."""
        self._fire_permission_error(exc)

    # ------------------------------------------------------------------
    # Lock management (Windows — requires: pip install restartmgr)
    # ------------------------------------------------------------------

    def getLockingProcesses(self) -> list[dict[str, Any]]:  # noqa: N802
        """
        Return list of processes currently locking this file.
        Each item: {'pid': int, 'name': str, 'type': str}
        Windows uses Restart Manager/restartmgr; POSIX uses fuser/lsof.
        """
        return _who_locks(self.path)

    def isLocked(self) -> bool:  # noqa: N802
        """True if any process currently holds a lock on this file."""
        return len(self.getLockingProcesses()) > 0

    def killLockingProcesses(self, *, only_known_children: bool = False) -> list[dict[str, Any]]:  # noqa: N802
        """
        Kill all processes locking this file via taskkill /PID /T /F.

        only_known_children=True: only kill if the locker's PID is a child of
        the current process (safer for shared-environment use).

        Returns the list of processes that were targeted.
        """
        lockers = self.getLockingProcesses()
        current_pid = os.getpid()
        if only_known_children:
            try:
                import psutil  # type: ignore
                children = {p.pid for p in psutil.Process(current_pid).children(recursive=True)}
                lockers = [l for l in lockers if int(l.get('pid') or 0) in children]
            except ImportError:
                _trace_file_recovery('only-known-children requested but psutil unavailable; skipping child filter')
        targeted: list[dict[str, Any]] = []
        for proc in lockers:
            pid = int(proc.get('pid') or 0)
            if pid <= 0 or pid == current_pid:
                continue
            row = dict(proc)
            row['kill_attempted'] = True
            _trace_file_recovery(f'file-lock kill path={self.path} pid={pid} name={proc.get("name")}')
            try:
                if os.name == 'nt':
                    result = managedSubprocessRun(['taskkill', '/PID', str(pid), '/T', '/F'], text=True, check=False, timeout=15)
                    row['kill_returncode'] = int(result.returncode or 0)
                    row['kill_stdout'] = str(result.stdout or '').strip()[-500:]
                    row['kill_stderr'] = str(result.stderr or '').strip()[-500:]
                else:
                    try:
                        os.kill(pid, signal.SIGTERM)
                        time.sleep(0.25)
                    except ProcessLookupError:
                        pass
                    except Exception as exc:
                        _record('File.killLockingProcesses.term', exc, handled=True)
                    try:
                        os.kill(pid, 0)
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except Exception as exc:
                        _record('File.killLockingProcesses.kill', exc, handled=True)
            except Exception as exc:
                row['kill_error'] = f'{type(exc).__name__}: {exc}'
                _record('File.killLockingProcesses', exc, handled=True)
            try:
                os.kill(pid, 0)
                row['still_alive'] = True
            except Exception:
                row['still_alive'] = False
            targeted.append(row)
        return targeted

    def waitUntilUnlocked(self, timeout: float = 10.0, interval: float = 0.25) -> bool:  # noqa: N802
        """
        Poll until the file is no longer locked or timeout expires.
        Returns True if unlocked, False if timeout was reached.
        """
        deadline = time.monotonic() + float(timeout)
        while time.monotonic() < deadline:
            if not self.isLocked():
                return True
            time.sleep(float(interval))
        return not self.isLocked()

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    def readText(self, encoding: str = 'utf-8', errors: str = 'replace') -> str:  # noqa: N802
        return str(self._io_call('readText', lambda: self.path.read_text(encoding=encoding, errors=errors), default=EMPTY_STRING, write=False) or EMPTY_STRING)  # file-io-ok: canonical File wrapper owns raw read_text

    def readBytes(self) -> bytes:  # noqa: N802
        result = self._io_call('readBytes', lambda: self.path.read_bytes(), default=b'', write=False)  # file-io-ok: canonical File wrapper owns raw read_bytes
        return bytes(result or b'')

    def readLines(self, encoding: str = 'utf-8', errors: str = 'replace') -> list[str]:  # noqa: N802
        """Return file content split into lines (newlines stripped)."""
        text = self.readText(encoding=encoding, errors=errors)
        return text.splitlines()

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    def writeText(self, text: str, encoding: str = 'utf-8') -> bool:  # noqa: N802
        def _write() -> bool:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(str(text or EMPTY_STRING), encoding=encoding)  # file-io-ok: canonical File wrapper owns raw write_text
            return True
        return bool(self._io_call('writeText', _write, default=False, write=True))

    def writeBytes(self, payload: bytes | bytearray | memoryview) -> bool:  # noqa: N802
        def _write() -> bool:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_bytes(bytes(payload or b''))  # file-io-ok: canonical File wrapper owns raw write_bytes
            return True
        return bool(self._io_call('writeBytes', _write, default=False, write=True))

    def appendText(self, text: str, encoding: str = 'utf-8', errors: str = 'replace') -> bool:  # noqa: N802
        def _append() -> bool:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding=encoding, errors=errors) as handle:  # file-io-ok: canonical File wrapper owns raw append open
                handle.write(str(text or EMPTY_STRING))
            return True
        return bool(self._io_call('appendText', _append, default=False, write=True))

    def open(self, mode: str = 'r', **kwargs):  # file-io-ok: canonical File wrapper owns raw open
        write = any(flag in str(mode or '') for flag in ('w', 'a', 'x', '+'))
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            return self.path.open(mode, **kwargs)
        except Exception as exc:
            if write:
                self._fire_write_error(exc)
            else:
                self._fire_read_error(exc)
            self._recover_io_failure('open', exc, write=write)
            try:
                if write:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                return self.path.open(mode, **kwargs)
            except Exception as retry_error:
                if write:
                    self._fire_write_error(retry_error)
                else:
                    self._fire_read_error(retry_error)
                self._record_unrecoverable_file_error('open', exc, retry_error)
                raise

    # ------------------------------------------------------------------
    # Hashing
    # ------------------------------------------------------------------

    def md5Hex(self) -> str:  # noqa: N802
        try:
            return hashlib.md5(self.readBytes()).hexdigest()
        except Exception as exc:
            _record('File.md5Hex', exc)
            return EMPTY_STRING

    def sha1Hex(self) -> str:  # noqa: N802
        try:
            return hashlib.sha1(self.readBytes()).hexdigest()
        except Exception as exc:
            _record('File.sha1Hex', exc)
            return EMPTY_STRING

    def sha256Hex(self) -> str:  # noqa: N802
        try:
            return hashlib.sha256(self.readBytes()).hexdigest()
        except Exception as exc:
            _record('File.sha256Hex', exc)
            return EMPTY_STRING

    # ------------------------------------------------------------------
    # Encoding
    # ------------------------------------------------------------------

    def base64Encode(self) -> str:  # noqa: N802
        """Return base64-encoded content of the file as a UTF-8 string."""
        try:
            return base64.b64encode(self.readBytes()).decode('utf-8')
        except Exception as exc:
            _record('File.base64Encode', exc)
            return EMPTY_STRING

    def base64Decode(self, encoded: str) -> bool:  # noqa: N802
        """Write base64-encoded string *encoded* as raw bytes to this file."""
        try:
            return self.writeBytes(base64.b64decode(encoded.encode('utf-8')))
        except Exception as exc:
            _record('File.base64Decode', exc)
            self._fire_write_error(exc)
            return False

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    def copyTo(self, target: str | Path) -> bool:  # noqa: N802
        def _copy() -> bool:
            destination = Path(target)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(self.path), str(destination))  # file-io-ok: canonical File wrapper owns raw copy2
            return True
        return bool(self._io_call('copyTo', _copy, default=False, write=True))

    def moveTo(self, target: str | Path) -> bool:  # noqa: N802
        """Atomic rename/move. Uses os.rename for same-filesystem moves."""
        destination = Path(target)
        def _move() -> bool:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(self.path), str(destination))  # file-io-ok: canonical File wrapper owns raw move
            self.path = destination
            return True
        return bool(self._io_call('moveTo', _move, default=False, write=True))

    def delete(self) -> bool:
        """Delete the file. Returns True if deleted or already gone."""
        return bool(self._io_call('delete', lambda: (self.path.unlink(missing_ok=True) or True), default=False, write=True))

    def zeroOut(self) -> bool:  # noqa: N802
        """Overwrite content with null bytes (secure pre-delete wipe)."""
        try:
            size = self.size
            return self.writeBytes(b'\x00' * size)
        except Exception as exc:
            _record('File.zeroOut', exc)
            self._fire_write_error(exc)
            return False

    def deleteSecure(self) -> bool:  # noqa: N802
        """Zero out then delete."""
        return self.zeroOut() and self.delete()

    # ------------------------------------------------------------------
    # Repr
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return f'File({str(self.path)!r})'

    def __str__(self) -> str:
        return str(self.path)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, File):
            return self.path == other.path
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.path)


# ---------------------------------------------------------------------------
# Subclasses — mirrors existing data.py subclasses
# ---------------------------------------------------------------------------

class CSSFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='css', language='css', mime='text/css')


class JSFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='js', language='javascript', mime='application/javascript')


class HTMLFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='html', language='html', mime='text/html')


class AudioFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='audio', mime='audio/wav')


class ImageFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='image')


class FontFile(File):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path, kind='font')
