#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from enum import Enum
from ._fallbacks import FallbackContainer

class PhaseState:
    def __init__(self, state: str = 'pending'):
        self.state = str(state or 'pending')
        for attrName in ('started', 'complete', 'errored'):
            setattr(self, attrName, False)
        self.error = None
    def markStarted(self):
        self.started = True; self.state = 'running'; return self
    def markComplete(self):
        self.complete = True; self.state = 'complete'; return self
    def markErrored(self, error=None):
        self.errored = True; self.error = error; self.state = 'errored'; return self
    def __str__(self):
        return self.state


def _looksInternalDiagnostic(text: str) -> bool:
    value = str(text or '').lstrip()
    prefixes = ('[TRACE:', '[DEBUG:', '[WEBENGINE:', '[HEARTBEAT', '[child:', '[WARN:child-output]', '[TRACE:application-lifecycle]', '[TRACE:qt-phase]')
    return value.startswith(prefixes)


class _ShellEchoRegistry:
    def __init__(self):
        self.callbacks = []
        self.commandCallback = None
        self.streamCallback = None
        self.completeCallback = None
        self.stopEvent = None
        self.processSetter = None
    def setCallbacks(self, *callbacks):
        if len(callbacks) == 1 and isinstance(callbacks[0], (list, tuple)):
            callbacks = tuple(callbacks[0])
        self.callbacks = [cb for cb in callbacks if callable(cb)]
        self.commandCallback = callbacks[0] if len(callbacks) > 0 and callable(callbacks[0]) else None
        self.streamCallback = callbacks[1] if len(callbacks) > 1 and callable(callbacks[1]) else None
        self.completeCallback = callbacks[2] if len(callbacks) > 2 and callable(callbacks[2]) else None
        self.stopEvent = callbacks[3] if len(callbacks) > 3 else None
        self.processSetter = callbacks[4] if len(callbacks) > 4 and callable(callbacks[4]) else None
    def clear(self, process_id=None):
        self.callbacks = []
        self.commandCallback = None
        self.streamCallback = None
        self.completeCallback = None
        self.stopEvent = None
        self.processSetter = None
        return 0
    def write(self, text):
        value = str(text or '')
        if not value or _looksInternalDiagnostic(value):
            return 0
        callback = self.streamCallback
        if callable(callback):
            try:
                callback(value)
            except Exception:
                recordException('classes/_runtime.py:shell-write', None)
        return len(value)
    def emit(self, *args, **kwargs):
        for callback in list(self.callbacks or []):
            try:
                callback(*args, **kwargs)
            except Exception:
                recordException('classes/_runtime.py:32', None)
                pass

    def cleanupDeadProcesses(self):
        return 0

    def cleanupDeadProcesss(self):
        return self.cleanupDeadProcesses()

_GLOBAL_SHELL_ECHO_REGISTRY = _ShellEchoRegistry()

class Runtime(FallbackContainer):
    PhaseState = PhaseState
    _GLOBAL_SHELL_ECHO_REGISTRY = _GLOBAL_SHELL_ECHO_REGISTRY
    class QtInitGuard:
        def __init__(self, *args, **kwargs):
            self.deferred = []
        def __enter__(self):
            return self
        def __exit__(self, exc_type, exc, tb):
            if exc_type is not None:
                return False
            for callback in list(self.deferred):
                try:
                    callback()
                except Exception as error:
                    recordException('classes/_runtime.py:57', error)
                    try:
                        warnRuntime('QtInitGuard.defer', error)
                    except Exception:
                        recordException('classes/_runtime.py:60', None)
                        pass
            return False
        def defer(self, callback):
            if callable(callback):
                self.deferred.append(callback)
            return callback
    @staticmethod
    def setShellEchoCallbacks(*callbacks):
        _GLOBAL_SHELL_ECHO_REGISTRY.setCallbacks(*callbacks)
        return _GLOBAL_SHELL_ECHO_REGISTRY

QtInitGuard = Runtime.QtInitGuard
setShellEchoCallbacks = Runtime.setShellEchoCallbacks
