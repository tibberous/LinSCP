#!/usr/bin/env python3
from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from ._exception_recording import recordException, installExceptionRecorderBuiltin
from ._fallbacks import FallbackContainer, EMPTY_STRING

DEBUGGER_ENV_PREFIXES = ("CUTIEPY", "TRIO", "PYENCODER", "FLATLINE")
CANONICAL_CHILD_SOURCE = "cutiepy.py"


def _env_value(name: str, default: str = EMPTY_STRING) -> str:
    """Read the debugger env contract with CutiePy first and legacy aliases after.

    Older branches used TRIO_DEBUGGER_* or PYENCODER_DEBUGGER_*.  CutiePy's
    launcher now sets all prefixes, but the child bridge must still read all of
    them so stale launchers or mixed branches do not silently disconnect the
    debugger.
    """
    suffix = str(name or EMPTY_STRING).strip().upper()
    if not suffix:
        return str(default or EMPTY_STRING)
    for prefix in DEBUGGER_ENV_PREFIXES:
        raw = os.environ.get(f"{prefix}_DEBUGGER_{suffix}")
        if raw not in (None, EMPTY_STRING):
            return str(raw or EMPTY_STRING)
    return str(default or EMPTY_STRING)


def _truthy(value: object) -> bool:
    return str(value or EMPTY_STRING).strip().lower() in {"1", "true", "yes", "y", "on", "debug", "enabled"}


def _source_name() -> str:
    return (_env_value("SOURCE") or _env_value("CHILD_SOURCE") or CANONICAL_CHILD_SOURCE).strip() or CANONICAL_CHILD_SOURCE


def _db_path() -> Path:
    raw = (
        _env_value("DB")
        or os.environ.get("CUTIEPY_SQLITE_PATH")
        or os.environ.get("FLATLINE_SQLITE_PATH")
        or os.environ.get("SQLITE_PATH")
        or "cutiepy.db"
    )
    path = Path(str(raw or "cutiepy.db")).expanduser()
    if not path.is_absolute():
        base = Path(os.environ.get("CUTIEPY_BASE_DIR") or os.environ.get("TRIO_BASE_DIR") or os.environ.get("PYENCODER_BASE_DIR") or os.getcwd())
        path = base / path
    return path.resolve()


class _NullDebugger:
    enabled = False
    source = CANONICAL_CHILD_SOURCE

    def beat(self, *args, **kwargs):
        return None

    def touchHeartbeat(self, *args, **kwargs):
        return None

    def touchProcessLoop(self, *args, **kwargs):
        return None

    def log(self, *args, **kwargs):
        return None

    def send(self, *args, **kwargs):
        return None

    def attachApp(self, *args, **kwargs):
        return None

    def persistFaultRow(self, *args, **kwargs):
        return False

    def buildLiveVarDump(self, reason: str = "VARDUMP") -> str:
        return json.dumps({"reason": reason, "debugger": "disabled"}, ensure_ascii=False)


class FlatLineDebuggerClient:
    """Small child-side debugger bridge used by CutiePy.

    The parent launcher owns the rich UI and sets CUTIEPY_DEBUGGER_* env vars.
    This client writes heartbeat/process/fault rows using the same child source
    name the parent polls.  It also reads TRIO_/PYENCODER_ aliases so mixed
    branches are noisy but still functional instead of silently disconnected.
    """

    def __init__(self) -> None:
        self.enabled = _truthy(_env_value("ENABLED", "0"))
        self.host = _env_value("HOST", "127.0.0.1")
        self.port = int(str(_env_value("PORT", "0") or "0").strip() or "0")
        self.token = _env_value("TOKEN")
        self.source = _source_name()
        self.db_path = _db_path()
        self.app: Any = None
        self.hook: Any = None

    def attachApp(self, app: Any = None, *args: Any, **kwargs: Any) -> "FlatLineDebuggerClient":
        self.app = app
        return self

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        self._ensure_schema(conn)
        return conn

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS heartbeat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created TEXT,
                heartbeat_microtime REAL,
                source TEXT,
                event_kind TEXT,
                reason TEXT,
                caller TEXT,
                phase TEXT,
                pid INTEGER,
                stack_trace TEXT,
                var_dump TEXT,
                process_snapshot TEXT,
                exec_code TEXT,
                exec_is_file INTEGER DEFAULT 0,
                cron_code TEXT,
                cron_is_file INTEGER DEFAULT 0,
                cron_interval_seconds REAL DEFAULT 0,
                processed INTEGER DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS faults (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created TEXT,
                source TEXT,
                reason TEXT,
                caller TEXT,
                stack_trace TEXT,
                var_dump TEXT,
                process_snapshot TEXT,
                worker TEXT,
                pid INTEGER,
                processed INTEGER DEFAULT 0
            )"""
        )
        conn.commit()

    def _phase(self) -> str:
        try:
            lifecycle = getattr(self.app, "applicationLifeCycle", None) or getattr(self.app, "applicationLifecycle", None)
            return str(getattr(lifecycle, "phase", EMPTY_STRING) or EMPTY_STRING)
        except Exception as error:
            recordException("classes/_debugger.py:_phase", error, handled=True)
            return EMPTY_STRING

    def _process_snapshot(self) -> str:
        try:
            app = self.app
            payload = {
                "pid": os.getpid(),
                "source": self.source,
                "phase": self._phase(),
                "enabled": self.enabled,
                "port": self.port,
            }
            if app is not None:
                payload["app_class"] = type(app).__name__
                payload["debugMode"] = bool(getattr(app, "debugMode", False))
            return json.dumps(payload, ensure_ascii=False, default=str)
        except Exception as error:
            recordException("classes/_debugger.py:_process_snapshot", error, handled=True)
            return EMPTY_STRING

    def _write_heartbeat(self, reason: str = "HEARTBEAT", event_kind: str = "heartbeat", caller: str = "DebuggerClient", stack_trace: str = EMPTY_STRING, var_dump: str = EMPTY_STRING, process_snapshot: str = EMPTY_STRING) -> bool:
        if not self.enabled:
            return False
        try:
            stamp = time.time()
            with self._connect() as conn:
                conn.execute(
                    """INSERT INTO heartbeat
                    (created, heartbeat_microtime, source, event_kind, reason, caller, phase, pid,
                     stack_trace, var_dump, process_snapshot, processed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        datetime.datetime.fromtimestamp(stamp).isoformat(sep=" "),
                        stamp,
                        self.source,
                        str(event_kind or "heartbeat"),
                        str(reason or "HEARTBEAT"),
                        str(caller or "DebuggerClient"),
                        self._phase(),
                        os.getpid(),
                        str(stack_trace or EMPTY_STRING),
                        str(var_dump or EMPTY_STRING),
                        str(process_snapshot or self._process_snapshot()),
                    ),
                )
                conn.commit()
            return True
        except Exception as error:
            recordException("classes/_debugger.py:_write_heartbeat", error, handled=True)
            return False

    def beat(self, reason: str = "HEARTBEAT", caller: str = EMPTY_STRING, *args: Any, **kwargs: Any) -> bool:
        if args and not caller:
            caller = str(args[0] or EMPTY_STRING)
        return self.touchHeartbeat(reason=reason, caller=caller or "DebuggerClient.beat")

    def touchHeartbeat(self, reason: str = "HEARTBEAT", caller: str = "DebuggerClient.touchHeartbeat", **kwargs: Any) -> bool:
        return self._write_heartbeat(reason=reason, event_kind="heartbeat", caller=caller, var_dump=str(kwargs.get("var_dump", EMPTY_STRING) or EMPTY_STRING))

    def touchProcessLoop(self, reason: str = "PROCESS", caller: str = "DebuggerClient.touchProcessLoop", **kwargs: Any) -> bool:
        return self._write_heartbeat(reason=reason, event_kind="process", caller=caller)

    def log(self, *args: Any, **kwargs: Any) -> bool:
        text = " ".join(str(item) for item in args if item is not None)
        return self._write_heartbeat(reason=text or "LOG", event_kind="process", caller="DebuggerClient.log")

    def send(self, *args: Any, **kwargs: Any) -> bool:
        return self.log(*args, **kwargs)

    def persistFaultRow(self, reason: str = EMPTY_STRING, caller: str = EMPTY_STRING, stack_trace: str = EMPTY_STRING, var_dump: str = EMPTY_STRING, process_snapshot: str = EMPTY_STRING, **kwargs: Any) -> bool:
        if not self.enabled:
            return False
        try:
            stamp = datetime.datetime.now().isoformat(sep=" ")
            with self._connect() as conn:
                conn.execute(
                    """INSERT INTO faults
                    (created, source, reason, caller, stack_trace, var_dump, process_snapshot, worker, pid, processed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        stamp,
                        self.source,
                        str(reason or kwargs.get("message") or "Child fault"),
                        str(caller or kwargs.get("context") or "DebuggerClient.persistFaultRow"),
                        str(stack_trace or kwargs.get("traceback_text") or EMPTY_STRING),
                        str(var_dump or EMPTY_STRING),
                        str(process_snapshot or self._process_snapshot()),
                        str(kwargs.get("worker") or "child"),
                        os.getpid(),
                    ),
                )
                conn.commit()
            return True
        except Exception as error:
            recordException("classes/_debugger.py:persistFaultRow", error, handled=True)
            return False

    def buildLiveVarDump(self, reason: str = "VARDUMP") -> str:
        return json.dumps(
            {
                "reason": reason,
                "source": self.source,
                "enabled": self.enabled,
                "host": self.host,
                "port": self.port,
                "pid": os.getpid(),
                "phase": self._phase(),
                "db_path": str(self.db_path),
            },
            ensure_ascii=False,
            default=str,
        )


class Debugger(FallbackContainer):
    class DebuggerBridge:
        _instance: Any = _NullDebugger()

        @classmethod
        def get(cls):
            return cls._instance

        @classmethod
        def set(cls, value):
            cls._instance = value or _NullDebugger()
            return cls._instance

        @classmethod
        def active(cls) -> bool:
            current = cls.get()
            return bool(getattr(current, "enabled", False))

    class DebuggerHook:
        def __init__(self, debugger: Any = None, *args: Any, **kwargs: Any):
            self.debugger = debugger
            self.args = args
            self.kwargs = kwargs

        def executeCommand(self, text: str = EMPTY_STRING, file_path: str = EMPTY_STRING, **kwargs: Any) -> dict[str, Any]:
            source_path = str(file_path or EMPTY_STRING).strip()
            label = source_path or "inline"
            try:
                code = str(text or EMPTY_STRING)
                if source_path:
                    code = Path(source_path).read_text(encoding="utf-8")
                namespace: dict[str, Any] = {"__name__": "__flatline_debugger__"}
                exec(code, namespace, namespace)
                return {"ok": True, "label": label, "source_path": source_path, "text": "ok", "traceback_text": EMPTY_STRING}
            except Exception as error:
                return {
                    "ok": False,
                    "label": label,
                    "source_path": source_path,
                    "text": EMPTY_STRING,
                    "error": f"{type(error).__name__}: {error}",
                    "traceback_text": traceback.format_exc(),
                }

    @staticmethod
    def runEarlyCliInfo(*args, **kwargs):
        return False

    @staticmethod
    def headlessSqlWriteVerification(*args, **kwargs):
        return True


_client = FlatLineDebuggerClient()
if _client.enabled:
    Debugger.DebuggerBridge.set(_client)

(DebuggerBridge, DebuggerHook, runEarlyCliInfo, headlessSqlWriteVerification) = (
    getattr(Debugger, name) for name in ("DebuggerBridge", "DebuggerHook", "runEarlyCliInfo", "headlessSqlWriteVerification")
)
