#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from dataclasses import dataclass, field
from typing import Callable

from ._process import Process

EMPTY_STRING = ''


def _default_phase_error_hook(phase, process=None, error=None) -> None:
    recordException(f'Phase.{getattr(phase, "key", "unknown")}.onError', error)


def _default_phase_exception_hook(phase, process=None, error=None) -> None:
    recordException(f'Phase.{getattr(phase, "key", "unknown")}.onException', error)


def _default_phase_fault_hook(phase, process=None, error=None) -> None:
    recordException(f'Phase.{getattr(phase, "key", "unknown")}.onFault', error)


def _default_phase_timeout_hook(phase, process=None, error=None) -> None:
    recordException(f'Phase.{getattr(phase, "key", "unknown")}.onTimeout', error)


@dataclass
class Phase:
    """A named startup/lifecycle step backed by one or more managed Process objects."""
    key: str
    callback: Callable | None = None
    label: str = EMPTY_STRING
    group: str = 'startup'
    groups: list[str] = field(default_factory=list)
    delayMs: int = 0
    required: bool = True
    passLaunchArgv: bool = False
    canRunHeadless: bool = True
    includesQT: bool = False
    timeout_seconds: float | None = 30.0
    ttl_seconds: float | None = 30.0
    processRole: str = EMPTY_STRING
    processes: list[Process] = field(default_factory=list)
    onStart: Callable | None = None
    onStop: Callable | None = None
    onComplete: Callable | None = None
    onError: Callable | None = None
    onException: Callable | None = None
    onFault: Callable | None = None
    onTimeout: Callable | None = None
    onClick: Callable | None = None
    onSelect: Callable | None = None

    def __post_init__(self):
        if not self.groups:
            self.groups = [self.group]
        if self.onError is None:
            self.onError = _default_phase_error_hook
        if self.onException is None:
            self.onException = _default_phase_exception_hook
        if self.onFault is None:
            self.onFault = _default_phase_fault_hook
        if self.onTimeout is None:
            self.onTimeout = _default_phase_timeout_hook
        if callable(self.callback) and not self.processes:
            self.addProcess(self.callback, name=f'Phase:{self.key}')

    @property
    def process(self) -> Process | None:
        return self.processes[0] if self.processes else None

    def shouldRunInHeadless(self) -> bool:
        return bool(self.canRunHeadless) and not bool(self.includesQT)

    def addProcess(self, target: Callable, name: str = EMPTY_STRING, daemon: bool = True, ttl: float | None = None) -> Process:
        effective_ttl = ttl if ttl is not None else self.ttl_seconds if self.ttl_seconds is not None else self.timeout_seconds
        process = Process(target=target, name=name or f'Phase:{self.key}', daemon=daemon, ttl=effective_ttl, phaseKey=self.key)
        for methodName, hookName, expectsError in (
            ('onStart', 'onStart', False), ('onStop', 'onStop', False), ('onComplete', 'onComplete', False),
            ('onError', 'onError', True), ('onException', 'onException', True), ('onFault', 'onFault', True), ('onTimeout', 'onTimeout', True),
        ):
            handler = getattr(self, hookName)
            if expectsError:
                getattr(process, methodName)(lambda proc, err, handler=handler, self=self: callable(handler) and handler(self, proc, err))
            else:
                getattr(process, methodName)(lambda proc, handler=handler, self=self: callable(handler) and handler(self, proc))
        self.processes.append(process)
        return process

    def run(self, launchArgv=None):
        result = None
        if not self.processes and callable(self.callback):
            self.addProcess(self.callback, name=f'Phase:{self.key}')
        Process._phaseStartInProgress = True
        try:
            for process in list(self.processes):
                try:
                    process.phaseKey = self.key
                except Exception:
                    recordException('classes/_phase.py:70', None)
                    pass
                originalTarget = process._target
                if self.passLaunchArgv:
                    process._target = lambda originalTarget=originalTarget: originalTarget(launchArgv)
                if str(getattr(process, 'name', EMPTY_STRING) or EMPTY_STRING).startswith('Phase:'):
                    process.runInline()
                else:
                    process.spawn()
                    timeout_value = self.timeout_seconds or self.ttl_seconds or 30.0
                    process.join(timeout=float(timeout_value))
                    if process.isAlive():
                        process.kill(f'phase join timeout after {timeout_value}s')
                        if callable(self.onTimeout):
                            self.onTimeout(self, process, TimeoutError(f'phase join timeout after {timeout_value}s'))
                result = getattr(process, '_result', None)
                process._target = originalTarget
        finally:
            Process._phaseStartInProgress = False
        return result
