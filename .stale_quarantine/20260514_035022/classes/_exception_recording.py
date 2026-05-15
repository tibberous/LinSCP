#!/usr/bin/env python3
from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
import traceback
from pathlib import Path
from typing import Any

_EMPTY = ''
_RECORDING_DEPTH = 0
_SEEN_EXCEPTION_PRINT_KEYS: set[str] = set()
_SEEN_WARNING_KEYS: set[str] = set()
_DATABASE_IMPORT_UNAVAILABLE_REASON: str = ''


def _missing_module_name(error: BaseException | None) -> str:
    if not isinstance(error, ModuleNotFoundError):
        return _EMPTY
    try:
        return str(getattr(error, 'name', '') or '').strip()
    except Exception:
        return _EMPTY


def _warn_once(key: str, text: str) -> None:
    try:
        if key in _SEEN_WARNING_KEYS:
            return
        _SEEN_WARNING_KEYS.add(key)
        print(text, file=sys.stderr, flush=True)
    except Exception:  # swallow-ok
        pass


def _traceback_text(error: BaseException | None = None) -> str:
    try:
        if error is not None:
            tb = getattr(error, '__traceback__', None)
            return ''.join(traceback.format_exception(type(error), error, tb)).rstrip()
        exc_type, exc_value, exc_tb = sys.exc_info()
        if exc_type is not None:
            return ''.join(traceback.format_exception(exc_type, exc_value, exc_tb)).rstrip()
    except Exception:  # swallow-ok: recorder must never crash the app while reporting another exception
        pass
    return _EMPTY


def _fallback_path() -> Path:
    try:
        root = Path.cwd()
        logs = root / 'logs'
        logs.mkdir(parents=True, exist_ok=True)
        return logs / 'exceptions_fallback.jsonl'
    except Exception:  # swallow-ok: fallback path failure is terminal for file logging only
        return Path('exceptions_fallback.jsonl')


def _fallback_write(payload: dict[str, Any]) -> None:
    try:
        path = _fallback_path()
        print(f"[TRACE:file-io] action=append_jsonl path={path}", file=sys.stderr, flush=True)
        with path.open('a', encoding='utf-8', errors='replace') as handle:  # file-io-ok: emergency exception recorder fallback traces before writing
            handle.write(json.dumps(payload, ensure_ascii=False, default=str) + '\n')
    except Exception:  # swallow-ok: recorder fallback must not recurse forever
        pass


def _project_root() -> Path:
    try:
        return Path(__file__).resolve().parent.parent
    except Exception:  # swallow-ok: fallback for frozen/embedded recorders
        return Path.cwd().resolve()


def _sqlite_path() -> Path:
    # Prefer the same project/config database the FlatLine debugger reads, so
    # swallowed exceptions appear in cutiepy.db instead of a hidden home-folder DB.
    for name in ('FLATLINE_SQLITE_PATH', 'SQLITE_PATH', 'CUTIEPY_SQLITE_PATH'):
        raw = str(os.environ.get(name, '') or '').strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = _project_root() / path
            resolved = path.resolve()
            os.environ['FLATLINE_SQLITE_PATH'] = str(resolved)
            os.environ['SQLITE_PATH'] = str(resolved)
            return resolved
    root = _project_root()
    db_name = 'cutiepy.db'
    try:
        import configparser
        parser = configparser.ConfigParser(interpolation=None, )
        config_path = root / 'config.ini'
        if config_path.exists():
            parser.read(config_path, encoding='utf-8')
            configured = str(parser.get('sqlite', 'path', fallback=db_name) or db_name).strip()
            if configured:
                db_name = configured
    except Exception as error:  # swallow-ok: config parsing failure falls back to cutiepy.db
        _warn_once('recordException.config-sqlite-path', f'[WARNING:recordException.config] {type(error).__name__}: {error}; using cutiepy.db')
    path = Path(db_name).expanduser()
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    os.environ['FLATLINE_SQLITE_PATH'] = str(resolved)
    os.environ['SQLITE_PATH'] = str(resolved)
    return resolved


def _sqlite_fallback_insert(payload: dict[str, Any]) -> int:
    try:
        path = _sqlite_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # raw-sql-ok: emergency crash recorder fallback used only when ORM/SQLAlchemy is unavailable.
        with sqlite3.connect(str(path)) as connection:  # raw-sql-ok
            # raw-sql-ok: schema mirrors data.DebuggerExceptionRecordOrm for debugger visibility.
            connection.execute("""
                CREATE TABLE IF NOT EXISTS exceptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created TEXT,
                    source TEXT,
                    context TEXT,
                    type_name TEXT,
                    message TEXT,
                    traceback_text TEXT,
                    source_context TEXT,
                    process TEXT,
                    pid INTEGER,
                    handled INTEGER DEFAULT 1,
                    processed INTEGER DEFAULT 0
                )
            """)
            # raw-sql-ok: localized fallback insert; normal path uses Database.InsertDebuggerException.
            cursor = connection.execute("""
                INSERT INTO exceptions (
                    created, source, context, type_name, message, traceback_text,
                    source_context, process, pid, handled, processed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(payload.get('created', '') or ''),
                str(payload.get('source', '') or ''),
                str(payload.get('context', '') or ''),
                str(payload.get('typeName', '') or ''),
                str(payload.get('message', '') or ''),
                str(payload.get('tracebackText', '') or ''),
                str(payload.get('sourceContext', '') or ''),
                str(payload.get('process', '') or ''),
                int(payload.get('pid', 0) or 0),
                int(payload.get('handled', 1) or 1),
                int(payload.get('processed', 0) or 0),
            ))
            connection.commit()
            return int(cursor.lastrowid or 0)
    except Exception as sqlite_error:  # swallow-ok: fallback failures still write JSONL below
        try:
            print(f"[WARNING:recordException.sqlite] {type(sqlite_error).__name__}: {sqlite_error}", file=sys.stderr, flush=True)
        except Exception:  # swallow-ok
            pass
        _fallback_write({**payload, 'sqlite_error': f'{type(sqlite_error).__name__}: {sqlite_error}'})
        return 0
    # Explicit fallthrough fallback for strict detector/runtime clarity.
    return 0


def _database_insert(payload: dict[str, Any]) -> int:
    global _DATABASE_IMPORT_UNAVAILABLE_REASON
    if os.environ.get('CUTIEPY_EXCEPTION_DB_IMPORTING') == '1':
        return _sqlite_fallback_insert(payload)
    if _DATABASE_IMPORT_UNAVAILABLE_REASON:
        return _sqlite_fallback_insert(payload)
    try:
        os.environ['CUTIEPY_EXCEPTION_DB_IMPORTING'] = '1'
        from data import Database  # local import avoids startup cycles
        os.environ.pop('CUTIEPY_EXCEPTION_DB_IMPORTING', None)
        database = Database.FromEnvironment()
        return int(database.InsertDebuggerException(payload) or 0)
    except Exception as database_error:  # swallow-ok: fallback to direct sqlite insert if ORM is unavailable
        os.environ.pop('CUTIEPY_EXCEPTION_DB_IMPORTING', None)
        reason = f'{type(database_error).__name__}: {database_error}'
        missing = _missing_module_name(database_error)
        if missing in {'sqlalchemy', 'pymysql', 'mysql', 'mysql.connector'} or 'SQLAlchemy is required but unavailable' in reason:
            _DATABASE_IMPORT_UNAVAILABLE_REASON = reason
        _warn_once(f'recordException.db:{reason}', f"[WARNING:recordException.db] {reason}; using sqlite/jsonl fallback for later exception rows")
        row_id = _sqlite_fallback_insert(payload)
        if not row_id:
            _fallback_write({**payload, 'database_error': reason})
        return int(row_id or 0)


def recordException(context: str, error: BaseException | None = None, *, includeTraceback: bool = True, handled: bool = True, source: str = 'cutiepy') -> int:
    """Trace an exception and persist it to the debugger exceptions table.

    This function is deliberately best-effort and must never raise. Every
    caught exception handler can call it safely before returning/degrading.
    """
    global _RECORDING_DEPTH
    if _RECORDING_DEPTH > 2:
        return 0
    _RECORDING_DEPTH += 1
    try:
        exc_type, exc_value, _exc_tb = sys.exc_info()
        error_value: BaseException | None = error if isinstance(error, BaseException) else None
        if error_value is None and isinstance(exc_value, BaseException):
            error_value = exc_value
        type_name = type(error_value).__name__ if error_value is not None else (getattr(exc_type, '__name__', 'Exception') if exc_type is not None else 'Exception')
        message = str(error_value if error_value is not None else exc_value or _EMPTY)
        trace_text = _traceback_text(error_value) if includeTraceback else _EMPTY
        payload = {
            'created': datetime.datetime.now(),
            'source': str(source or 'cutiepy'),
            'context': str(context or 'exception'),
            'typeName': str(type_name or 'Exception'),
            'message': str(message or _EMPTY),
            'tracebackText': str(trace_text or _EMPTY),
            'sourceContext': str(context or _EMPTY),
            'process': str(getattr(__import__('multiprocessing').current_process(), 'name', 'main') or 'main'),
            'pid': int(os.getpid() or 0),
            'handled': 1 if handled else 0,
            'processed': 0,
        }
        visible_duplicate = False
        try:
            missing_module = _missing_module_name(error_value)
            if missing_module:
                print_key = f'missing-module:{missing_module}'
                if print_key not in _SEEN_EXCEPTION_PRINT_KEYS:
                    _SEEN_EXCEPTION_PRINT_KEYS.add(print_key)
                    print(f"[TRACE:exception-recorded] context={payload['context']} type={payload['typeName']} missing_module={missing_module} message={payload['message']}", file=sys.stderr, flush=True)
                    if trace_text:
                        print(trace_text, file=sys.stderr, flush=True)
                else:
                    visible_duplicate = True
                    print(f"[TRACE:exception-recorded:suppressed] context={payload['context']} missing_module={missing_module} already reported once", file=sys.stderr, flush=True)
            else:
                print_key = f"{payload['context']}:{payload['typeName']}:{payload['message']}"
                if print_key not in _SEEN_EXCEPTION_PRINT_KEYS:
                    _SEEN_EXCEPTION_PRINT_KEYS.add(print_key)
                    print(f"[TRACE:exception-recorded] context={payload['context']} type={payload['typeName']} message={payload['message']}", file=sys.stderr, flush=True)
                    if trace_text:
                        print(trace_text, file=sys.stderr, flush=True)
                else:
                    visible_duplicate = True
                    print(f"[TRACE:exception-recorded:suppressed] context={payload['context']} type={payload['typeName']} duplicate already reported once", file=sys.stderr, flush=True)
        except Exception:  # swallow-ok: stdout/stderr may be unavailable during crash reporting
            pass
        row_id = _database_insert(payload)
        if row_id and not visible_duplicate:
            try:
                print(f"[TRACE:exception-db] id={row_id} context={payload['context']}", file=sys.stderr, flush=True)
            except Exception:  # swallow-ok
                pass
        return int(row_id or 0)
    except Exception as recorder_error:  # swallow-ok: never crash while trying to report another exception
        try:
            print(f"[WARNING:recordException] {type(recorder_error).__name__}: {recorder_error}", file=sys.stderr, flush=True)
        except Exception:  # swallow-ok
            pass
        return 0
    finally:
        _RECORDING_DEPTH = max(0, _RECORDING_DEPTH - 1)


def installExceptionRecorderBuiltin() -> None:
    try:
        import builtins
        setattr(builtins, 'recordException', recordException)  # nopatch: intentional global emergency exception recorder
    except Exception:  # swallow-ok
        pass


installExceptionRecorderBuiltin()
