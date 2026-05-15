#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import os, sys
import multiprocessing as _cprocess
import time, subprocess as _cutiepy_process_module, weakref, re, signal, sqlite3, json
from pathlib import Path
from typing import Callable

EMPTY_STRING = ''
DEFAULT_PROCESS_TTL_SECONDS = 30.0




def _fallbackProcessDbPath() -> Path:
    return Path(os.environ.get('CUTIEPY_SQLITE_PATH') or (Path.cwd() / 'sqlite.db'))

def _ensureFallbackProcessTables() -> None:
    try:
        path = _fallbackProcessDbPath()
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(path)) as connection:  # raw-sql-ok: centralized process fallback used before ORM is available
            for table in ('processes', 'debugger_processes'):
                # raw-sql-ok: centralized process table fallback used before ORM is available.
                connection.execute(f"""CREATE TABLE IF NOT EXISTS {table} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created TEXT,
                    name TEXT,
                    phase_key TEXT,
                    daemon INTEGER,
                    pid INTEGER,
                    native_id INTEGER,
                    subprocess_pid INTEGER,
                    spawned_at REAL,
                    start_microtime REAL,
                    ttl_seconds REAL,
                    status TEXT,
                    exited_at REAL,
                    runtime_seconds REAL,
                    error TEXT,
                    details TEXT,
                    meta_json TEXT
                )""")
            connection.commit()
    except Exception:
        recordException('classes/_process.py:45', None)
        pass

def _fallbackInsertProcessRows(proc) -> dict[str, int]:
    try:
        _ensureFallbackProcessTables()
        now = time.time()
        created = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now)) + f'.{int((now % 1) * 1000000):06d}'
        ids: dict[str, int] = {}
        with sqlite3.connect(str(_fallbackProcessDbPath())) as connection:  # raw-sql-ok: centralized process fallback used before ORM is available
            for table in ('processes', 'debugger_processes'):
                cursor = connection.execute(  # raw-sql-ok: centralized process fallback used before ORM is available
                    f"INSERT INTO {table} (created,name,phase_key,daemon,pid,native_id,subprocess_pid,spawned_at,start_microtime,ttl_seconds,status,details,meta_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (created, str(getattr(proc, 'name', 'Process') or 'Process'), str(getattr(proc, 'phaseKey', '') or ''), int(bool(getattr(proc, 'daemon', False))), getattr(proc, 'processPid', None), getattr(proc, 'nativeId', None), getattr(proc, 'subprocessPid', None), now, now, getattr(proc, 'ttlSeconds', None), 'starting', '', json.dumps({'class': 'Process'})),
                )
                ids[table] = int(cursor.lastrowid or 0)
            connection.commit()
        return ids
    except Exception:
        recordException('classes/_process.py:63', None)
        return {}

def _fallbackUpdateProcessRows(ids: dict, status: str, *, proc=None, error: str = '') -> None:
    if not ids:
        return
    try:
        now = time.time()
        with sqlite3.connect(str(_fallbackProcessDbPath())) as connection:  # raw-sql-ok: centralized process fallback used before ORM is available
            for table, row_id in dict(ids).items():
                if table not in {'processes', 'debugger_processes'} or not row_id:
                    continue
                row = connection.execute(f"SELECT spawned_at FROM {table} WHERE id=?", (int(row_id),)).fetchone()  # raw-sql-ok: centralized process fallback used before ORM is available
                spawned = float(row[0] or now) if row else now
                pid = getattr(proc, 'processPid', None) if proc is not None else None
                subpid = getattr(proc, 'subprocessPid', None) if proc is not None else None
                connection.execute(  # raw-sql-ok: centralized process fallback used before ORM is available
                    f"UPDATE {table} SET status=?, pid=COALESCE(?, pid), subprocess_pid=COALESCE(?, subprocess_pid), exited_at=?, runtime_seconds=?, error=COALESCE(?, error) WHERE id=?",
                    (str(status or 'done'), pid, subpid or pid, None if str(status) == 'running' else now, max(0.0, now - spawned), error or None, int(row_id)),
                )
            connection.commit()
    except Exception:
        recordException('classes/_process.py:84', None)
        pass

def lifecycleSubprocessRun(*args, **kwargs):
    command = args[0] if args else kwargs.get('args')
    timeout_value = kwargs.get('timeout')
    pseudo = type('SubprocessRecord', (), {})()
    pseudo.name = 'Subprocess'
    pseudo.phaseKey = 'app-subprocess'
    pseudo.daemon = False
    for attrName in ('processPid', 'nativeId', 'subprocessPid'):
        setattr(pseudo, attrName, None)
    pseudo.ttlSeconds = float(timeout_value) if timeout_value is not None else None
    ids = _fallbackInsertProcessRows(pseudo)
    try:
        result = _cutiepy_process_module.run(*args, **kwargs)
        pseudo.subprocessPid = None
        _fallbackUpdateProcessRows(ids, 'complete' if int(getattr(result, 'returncode', 0) or 0) == 0 else 'errored', proc=pseudo, error='' if int(getattr(result, 'returncode', 0) or 0) == 0 else f'exit code {int(getattr(result, "returncode", 0) or 0)}')
        return result
    except BaseException as error:
        recordException('classes/_process.py:103', error)
        _fallbackUpdateProcessRows(ids, 'errored', proc=pseudo, error=f'{type(error).__name__}: {error}')
        raise


def lifecycleSubprocessPopen(*args, **kwargs):
    child = _cutiepy_process_module.Popen(*args, **kwargs)
    current = getattr(Process, '_currentProcess', None) if 'Process' in globals() else None
    pid = int(getattr(child, 'pid', 0) or 0) or None
    pseudo = type('SubprocessRecord', (), {})()
    pseudo.name = 'Subprocess'
    pseudo.phaseKey = 'app-subprocess'
    pseudo.daemon = False
    pseudo.processPid = pid
    pseudo.nativeId = None
    pseudo.subprocessPid = pid
    pseudo.ttlSeconds = None
    ids = _fallbackInsertProcessRows(pseudo)
    _fallbackUpdateProcessRows(ids, 'running', proc=pseudo)
    try:
        setattr(child, '_cutiepy_db_row_ids', ids)
    except Exception:
        recordException('classes/_process.py:124', None)
        pass
    if current is not None:
        try:
            current.subprocessPid = pid or current.subprocessPid
            if getattr(current, 'dbRowId', None) is not None and Process._exitHook is not None:
                Process._exitHook(current, 'running', None)
        except Exception:
            recordException('classes/_process.py:131', None)
            pass
    return child


def lifecycleSubprocessCall(*args, **kwargs):
    return _cutiepy_process_module.call(*args, **kwargs)




def _processSerializationError(error: BaseException) -> bool:
    text = f'{type(error).__name__}: {error}'.lower()
    return any(token in text for token in ('pickle', 'pickling', 'serialize', 'serializing', 'forkingpickler', "can\'t pickle", 'cannot pickle'))


def _runProcessTargetInChild(target, name: str, result_queue=None):
    try:
        if not callable(target):
            raise TypeError(f'process target is not callable for {name!r}')
        result = target()
        if result_queue is not None:
            try:
                result_queue.put_nowait(('ok', result))
            except Exception:
                pass
        return result
    except BaseException as error:
        recordException('classes/_process.py:152', error)
        if result_queue is not None:
            try:
                result_queue.put_nowait(('error', f'{type(error).__name__}: {error}'))
            except Exception:
                pass
        try:
            import traceback
            print(f'[TRACE:process-exception] name={name} {type(error).__name__}: {error}\n{traceback.format_exc()}', file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_process.py:156', None)
            pass
        raise

def _default_process_error_hook(process, error=None) -> None:
    recordException(f'Process.{getattr(process, "name", "unknown")}.onError', error)


def _default_process_exception_hook(process, error=None) -> None:
    recordException(f'Process.{getattr(process, "name", "unknown")}.onException', error)


def _default_process_fault_hook(process, error=None) -> None:
    recordException(f'Process.{getattr(process, "name", "unknown")}.onFault', error)


def _default_process_timeout_hook(process, error=None) -> None:
    recordException(f'Process.{getattr(process, "name", "unknown")}.onTimeout', error)


def _truthyEnv(name: str) -> bool:
    return str(os.environ.get(name, '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}


def _bestMultiprocessingContext():
    try:
        methods = set(_cprocess.get_all_start_methods())
        if _truthyEnv('CUTIEPY_FORCE_SPAWN') and 'spawn' in methods:
            return _cprocess.get_context('spawn')
        if os.name != 'nt' and 'fork' in methods:
            return _cprocess.get_context('fork')
    except Exception:
        recordException('classes/_process.py:171', None)
        pass
    return _cprocess.get_context()


def _spawnRequiresPickle(context) -> bool:
    try:
        method = str(context.get_start_method() or '').lower()
    except Exception:
        recordException('classes/_process.py:179', None)
        method = ''
    return os.name == 'nt' or method == 'spawn' or _truthyEnv('CUTIEPY_STRICT_PROCESS_SERIALIZATION')


def _spawnSerializationFailure(target, name: str, context) -> BaseException | None:
    if not _spawnRequiresPickle(context):
        return None
    try:
        from multiprocessing.reduction import ForkingPickler
        ForkingPickler.dumps((target, name))
        return None
    except BaseException as error:
        recordException('classes/_process.py:191', error)
        return error


class Process:
    """Managed application OS process wrapper with lifecycle callbacks and termination."""

    _registry: list[weakref.ref] = []
    _registryLock = _cprocess.RLock()
    _spawnHook: 'Callable[[Process], None] | None' = None
    _exitHook: 'Callable[[Process, str, str | None], None] | None' = None
    _errorHook: 'Callable[[Process, Exception], None] | None' = None
    _lifecycleController = None
    _phaseStartInProgress = False
    _currentProcess = None
    _mpContext = _bestMultiprocessingContext()

    @classmethod
    def liveProcesses(cls) -> list['Process']:
        with cls._registryLock:
            live = [ref() for ref in cls._registry]
            cls._registry = [ref for ref, proc in zip(cls._registry, live) if proc is not None and proc.isAlive()]
            return [proc for proc in live if proc is not None and proc.isAlive()]
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return []

    @classmethod
    def dumpRegistry(cls) -> list[dict]:
        return [
            {'name': proc.name, 'runtime': round(proc.runtime or 0, 2), 'processPid': proc.processPid, 'nativeId': proc.nativeId, 'subprocessPid': proc.subprocessPid, 'alive': proc.isAlive()}
            for proc in cls.liveProcesses()
        ]

    def __init__(self, target: Callable, name: str = '', daemon: bool = True, ttl: float | None = DEFAULT_PROCESS_TTL_SECONDS, phaseKey: str = EMPTY_STRING):
        self._target = target
        self.name = name or (target.__name__ if callable(target) and hasattr(target, '__name__') else 'Process')
        self.daemon = daemon
        self.phaseKey = str(phaseKey or EMPTY_STRING)
        self.ttlSeconds = float(ttl) if ttl is not None else None
        self.dbRowId: int | None = None
        self.dbRowIds: dict[str, int] = {}
        self._process = None
        self._startTime: float | None = None
        for attrName in ('processPid', 'nativeId', 'subprocessPid'):
            setattr(self, attrName, None)
        self._stopEvent = self._mpContext.Event()
        self._result = None
        self._error = None
        self.disabledReason = EMPTY_STRING
        self.status = 'pending'
        # Use a multiprocessing Queue so child processes can post results back.
        # _spawnAsThread replaces this with a threading queue when falling back.
        self._result_queue = self._mpContext.Queue(maxsize=1)
        self._result_queue_thread = None  # set by _spawnAsThread
        for _callbackListName in ('_onStart', '_onStop', '_onComplete', '_onError', '_onException', '_onFault', '_onTimeout'):
            setattr(self, _callbackListName, [])
        self._onError.append(_default_process_error_hook)
        self._onException.append(_default_process_exception_hook)
        self._onFault.append(_default_process_fault_hook)
        self._onTimeout.append(_default_process_timeout_hook)

    @property
    def pid(self) -> int | None:
        return self.subprocessPid if self.subprocessPid is not None else self.processPid

    @pid.setter
    def pid(self, value: int | None):
        self.processPid = value

    def onStart(self, fn: Callable) -> 'Process':
        self._onStart.append(fn); return self
    def onStop(self, fn: Callable) -> 'Process':
        self._onStop.append(fn); return self
    def onComplete(self, fn: Callable) -> 'Process':
        self._onComplete.append(fn); return self
    def onError(self, fn: Callable) -> 'Process':
        self._onError.append(fn); return self
    def onException(self, fn: Callable) -> 'Process':
        self._onException.append(fn); return self
    def onFault(self, fn: Callable) -> 'Process':
        self._onFault.append(fn); return self
    def onTimeout(self, fn: Callable) -> 'Process':
        self._onTimeout.append(fn); return self

    @property
    def runtime(self) -> float | None:
        return (time.monotonic() - self._startTime) if self._startTime else None

    @property
    def startTime(self) -> float | None:
        return self._startTime

    def isExpired(self, now: float | None = None) -> bool:
        if self.ttlSeconds is None or not self.isAlive() or self._startTime is None:
            return False
        return float((now if now is not None else time.monotonic()) - self._startTime) >= float(self.ttlSeconds)

    def isAlive(self) -> bool:
        if self._process and self._process.is_alive():
            return True
        t = getattr(self, '_thread_fallback', None)
        return bool(t and t.is_alive())

    @property
    def stopRequested(self) -> bool:
        return self._stopEvent.is_set()

    def _runInChild(self):
        Process._currentProcess = self
        self.processPid = os.getpid()
        self.nativeId = None
        for fn in self._onStart:
            try: fn(self)
            except Exception:
                recordException('classes/_process.py:291', None)
                pass
        try:
            self._result = self._target()
            for fn in self._onComplete:
                try: fn(self)
                except Exception:
                    recordException('classes/_process.py:296', None)
                    pass
            if Process._exitHook is not None:
                try: Process._exitHook(self, 'complete', None)
                except Exception:
                    recordException('classes/_process.py:299', None)
                    pass
            _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'complete', proc=self)
        except Exception as error:
            recordException('classes/_process.py:301', error)
            self._error = error
            if Process._exitHook is not None:
                try: Process._exitHook(self, 'errored', f'{type(error).__name__}: {error}')
                except Exception:
                    recordException('classes/_process.py:305', None)
                    pass
            _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'errored', proc=self, error=f'{type(error).__name__}: {error}')
            handled = False
            if self._onError:
                for fn in self._onError:
                    try: fn(self, error); handled = True
                    except Exception:
                        recordException('classes/_process.py:311', None)
                        pass
            if not handled and self._onException:
                for fn in self._onException:
                    try: fn(self, error)
                    except Exception:
                        recordException('classes/_process.py:315', None)
                        pass
                handled = True
            if not handled and self._onFault:
                for fn in self._onFault:
                    try: fn(self, error)
                    except Exception:
                        recordException('classes/_process.py:320', None)
                        pass
                handled = True
            if not handled and Process._errorHook is not None:
                try: Process._errorHook(self, error)
                except Exception:
                    recordException('classes/_process.py:324', None)
                    pass
            if not handled and Process._errorHook is None:
                raise
        finally:
            try:
                if getattr(Process, '_currentProcess', None) is self:
                    Process._currentProcess = None
            except Exception:
                recordException('classes/_process.py:331', None)
                pass
            for fn in self._onStop:
                try: fn(self)
                except Exception:
                    recordException('classes/_process.py:335', None)
                    pass

    def runInline(self) -> 'Process':
        self._startTime = time.monotonic()
        self.processPid = os.getpid()
        if Process._spawnHook is not None:
            try: Process._spawnHook(self)
            except Exception:
                recordException('classes/_process.py:342', None)
                pass
        if not getattr(self, 'dbRowId', None) and not getattr(self, 'dbRowIds', None):
            self.dbRowIds = _fallbackInsertProcessRows(self)
            self.dbRowId = int(self.dbRowIds.get('processes', 0) or 0) or None
        Process._currentProcess = self
        for fn in self._onStart:
            try: fn(self)
            except Exception:
                recordException('classes/_process.py:349', None)
                pass
        try:
            self._result = self._target()
            for fn in self._onComplete:
                try: fn(self)
                except Exception:
                    recordException('classes/_process.py:354', None)
                    pass
            if Process._exitHook is not None:
                try: Process._exitHook(self, 'complete', None)
                except Exception:
                    recordException('classes/_process.py:357', None)
                    pass
            _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'complete', proc=self)
        except Exception as error:
            recordException('classes/_process.py:359', error)
            self._error = error
            if Process._exitHook is not None:
                try: Process._exitHook(self, 'errored', f'{type(error).__name__}: {error}')
                except Exception:
                    recordException('classes/_process.py:363', None)
                    pass
            _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'errored', proc=self, error=f'{type(error).__name__}: {error}')
            for callbacks in (self._onException, self._onError, self._onFault):
                for fn in callbacks:
                    try: fn(self, error)
                    except Exception:
                        recordException('classes/_process.py:368', None)
                        pass
            raise
        finally:
            try:
                if getattr(Process, '_currentProcess', None) is self:
                    Process._currentProcess = None
            except Exception:
                recordException('classes/_process.py:374', None)
                pass
            for fn in self._onStop:
                try: fn(self)
                except Exception:
                    recordException('classes/_process.py:378', None)
                    pass
        return self

    def spawn(self) -> 'Process':
        if self.isAlive():
            return self
        controller = getattr(Process, '_lifecycleController', None)
        if controller is not None and not bool(getattr(Process, '_phaseStartInProgress', False)):
            try:
                phaseKey = f'runtime-managed-process-{re.sub(r"[^A-Za-z0-9_.-]+", "-", str(self.name or "process")).strip("-") or "process"}'
                phase = None
                if hasattr(controller, 'registerPhase'):
                    phase = controller.registerPhase(phaseKey, lambda: None, group='runtime-managed')
                elif hasattr(controller, 'registerExistingPhase'):
                    try:
                        from ._phase import Phase
                        phase = Phase(key=phaseKey, processes=[self], group='runtime-managed', ttl_seconds=self.ttlSeconds, timeout_seconds=self.ttlSeconds)
                    except Exception as phaseError:
                        recordException('classes/_process.py:spawn.phase-create', phaseError)
                if phase is not None:
                    phase.processes = [self]
                    self.phaseKey = getattr(phase, 'key', phaseKey) or phaseKey
                    if hasattr(controller, 'startRegisteredProcessPhase'):
                        # Architecture contract: runtime work is Phase -> register -> start(process),
                        # never Phase.run()/join() from the GUI thread.
                        controller.startRegisteredProcessPhase(phase)
                        return self
                    if hasattr(controller, 'registerExistingPhase'):
                        controller.registerExistingPhase(phase)
                        previous = bool(getattr(Process, '_phaseStartInProgress', False))
                        Process._phaseStartInProgress = True
                        try:
                            return self.spawn()
                        finally:
                            Process._phaseStartInProgress = previous
            except Exception as error:
                recordException('classes/_process.py:394', error)
                try: print(f'[WARNING:lifecycle-process-route] {type(error).__name__}: {error}', file=sys.stderr, flush=True)
                except Exception:
                    recordException('classes/_process.py:396', None)
                    pass
        self._startTime = time.monotonic()
        if Process._spawnHook is not None:
            try: Process._spawnHook(self)
            except Exception:
                recordException('classes/_process.py:400', None)
                pass
        if not getattr(self, 'dbRowId', None) and not getattr(self, 'dbRowIds', None):
            self.dbRowIds = _fallbackInsertProcessRows(self)
            self.dbRowId = int(self.dbRowIds.get('processes', 0) or 0) or None
        serializationError = _spawnSerializationFailure(self._target, self.name, self._mpContext)
        if serializationError is not None:
            self._disableSpawn(serializationError)
            return self
        self._process = self._mpContext.Process(target=_runProcessTargetInChild, args=(self._target, self.name, self._result_queue), name=self.name, daemon=self.daemon)
        with Process._registryLock:
            Process._registry.append(weakref.ref(self))
        try:
            self._process.start()
        except BaseException as error:
            recordException('classes/_process.py:413', error)
            if _processSerializationError(error):
                self._disableSpawn(error)
                return self
            self._error = error
            self.status = 'errored'
            if Process._exitHook is not None:
                try: Process._exitHook(self, 'errored', f'{type(error).__name__}: {error}')
                except Exception:
                    recordException('classes/_process.py:421', None)
                    pass
            _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'errored', proc=self, error=f'{type(error).__name__}: {error}')
            raise
        self.status = 'running'
        self.processPid = int(getattr(self._process, 'pid', 0) or 0) or None
        self.subprocessPid = self.processPid
        _fallbackUpdateProcessRows(getattr(self, 'dbRowIds', {}), 'running', proc=self)
        if Process._exitHook is not None:
            try: Process._exitHook(self, 'running', None)
            except Exception:
                recordException('classes/_process.py:430', None)
                pass
        return self

    def _disableSpawn(self, error: BaseException) -> None:
        """Serialization failed — fall back to a daemon thread so the target still runs in-process."""
        message = f'{type(error).__name__}: {error}'
        try:
            print(f'[WARN:process-spawn] {self.name} not serializable; falling back to daemon thread: {message}', file=sys.stderr, flush=True)
        except Exception:
            pass
        self._spawnAsThread()

    def _spawnAsThread(self) -> None:
        """Run target on a daemon threading.Thread (in-process fallback for non-picklable targets)."""
        import threading as _threading, queue as _queue  # thread-ok — in-process fallback inside Process class
        # Replace the multiprocessing Queue with a thread-safe queue.Queue
        self._result_queue_thread = _queue.Queue(maxsize=1)
        proc_ref = self

        def _run():
            proc_ref.processPid = os.getpid()
            proc_ref.nativeId = _threading.get_native_id()
            proc_ref._startTime = time.monotonic()
            proc_ref.status = 'running'
            try:
                result = proc_ref._target()
                proc_ref._result = result
                proc_ref.status = 'complete'
                try:
                    q = getattr(proc_ref, '_result_queue_thread', None) or getattr(proc_ref, '_result_queue', None)
                    if q is not None:
                        q.put_nowait(('ok', result))
                except Exception:
                    pass
                for fn in list(proc_ref._onComplete):
                    try:
                        fn(proc_ref)
                    except Exception:
                        recordException('classes/_process.py:thread-fallback-complete', None)
                if Process._exitHook is not None:
                    try:
                        Process._exitHook(proc_ref, 'complete', None)
                    except Exception:
                        recordException('classes/_process.py:thread-fallback-exit', None)
            except Exception as error:
                recordException('classes/_process.py:thread-fallback-run', error)
                proc_ref._error = error
                proc_ref.status = 'errored'
                try:
                    q = getattr(proc_ref, '_result_queue_thread', None) or getattr(proc_ref, '_result_queue', None)
                    if q is not None:
                        q.put_nowait(('error', f'{type(error).__name__}: {error}'))
                except Exception:
                    pass
                _fallbackUpdateProcessRows(getattr(proc_ref, 'dbRowIds', {}), 'errored', proc=proc_ref, error=f'{type(error).__name__}: {error}')
                for callbacks in (proc_ref._onException, proc_ref._onError, proc_ref._onFault):
                    for fn in list(callbacks):
                        try:
                            fn(proc_ref, error)
                        except TypeError:
                            try:
                                fn(proc_ref)
                            except Exception:
                                recordException('classes/_process.py:thread-fallback-error', None)
                        except Exception:
                            recordException('classes/_process.py:thread-fallback-error', None)
                if Process._exitHook is not None:
                    try:
                        Process._exitHook(proc_ref, 'errored', f'{type(error).__name__}: {error}')
                    except Exception:
                        recordException('classes/_process.py:thread-fallback-exit-err', None)

        t = _threading.Thread(target=_run, name=self.name, daemon=True)  # thread-ok — internal Process thread-fallback
        self._thread_fallback = t
        with Process._registryLock:
            Process._registry.append(weakref.ref(self))
        t.start()

    def start(self) -> 'Process':
        return self.spawn()

    def join(self, timeout: float | None = None) -> 'Process':
        if self._process is not None:
            self._process.join(timeout=timeout)
        return self

    def is_alive(self) -> bool:
        return self.isAlive()

    def pollResult(self):
        """Non-blocking check for a result. Returns (status, value) or (None, None) if not ready."""
        for attr in ('_result_queue_thread', '_result_queue'):
            try:
                q = getattr(self, attr, None)
                if q is not None and not q.empty():
                    return q.get_nowait()
            except Exception:
                pass
        return None, None

    def terminate(self, timeoutSeconds: float = 3.0):
        self._stopEvent.set()
        if self._process is not None and self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=timeoutSeconds)
        for fn in self._onStop:
            try: fn(self)
            except Exception:
                recordException('classes/_process.py:464', None)
                pass

    def kill(self, errorText: str = 'process killed'):
        self._stopEvent.set()
        message = str(errorText or 'process killed')
        pid = self.subprocessPid or self.processPid
        try:
            if pid is not None and sys.platform == 'win32':
                lifecycleSubprocessCall(['taskkill', '/F', '/T', '/PID', str(pid)], stdout=_cutiepy_process_module.DEVNULL, stderr=_cutiepy_process_module.DEVNULL)
            elif pid is not None and int(pid) != os.getpid():
                os.kill(int(pid), signal.SIGKILL)
            elif self._process is not None and self._process.is_alive():
                self._process.terminate()
        except Exception as error:
            recordException('classes/_process.py:477', error)
            message = f'{message}; kill failed: {type(error).__name__}: {error}'
        if Process._exitHook is not None:
            try: Process._exitHook(self, 'errored', message)
            except Exception:
                recordException('classes/_process.py:481', None)
                pass
        timeoutError = TimeoutError(message)
        for callbacks in (self._onTimeout, self._onFault, self._onError):
            for fn in callbacks:
                try: fn(self, timeoutError)
                except Exception:
                    recordException('classes/_process.py:486', None)
                    pass
