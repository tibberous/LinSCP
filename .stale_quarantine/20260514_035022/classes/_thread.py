#!/usr/bin/env python3
from __future__ import annotations
"""Deprecated Thread compatibility shim.

Thread-Zero rule: CutiePy no longer creates ``threading.Thread`` from this
module.  Older imports of ``classes._thread.Thread`` are mapped to the managed
Process implementation so lifecycle hooks, TTL, PID/status rows, and fault
reporting stay on the same architecture surface.
"""

from typing import Callable

from ._process import Process

EMPTY_STRING = ''


class Thread(Process):
    """Backward-compatible name for legacy callers.

    The name remains so old imports do not break, but execution is delegated to
    ``Process``.  Do not add threading primitives here.
    """

    @classmethod
    def liveThreads(cls) -> list['Thread']:
        return [proc for proc in Process.liveProcesses() if isinstance(proc, cls)]

    @classmethod
    def dumpRegistry(cls) -> list[dict]:
        return [
            {
                'name': proc.name,
                'runtime': round(proc.runtime or 0, 2),
                'processPid': proc.processPid,
                'nativeId': proc.nativeId,
                'subprocessPid': proc.subprocessPid,
                'alive': proc.isAlive(),
            }
            for proc in cls.liveThreads()
        ]

    def __init__(self, target: Callable, name: str = '', daemon: bool = True):
        super().__init__(target=target, name=name or 'ThreadCompatProcess', daemon=daemon, ttl=30.0, phaseKey='legacy-thread-compat')

    def terminate(self, timeoutSeconds: float = 3.0):
        return super().terminate(timeoutSeconds=timeoutSeconds)

    def kill(self):
        return super().kill('legacy Thread.kill routed through Process.kill')
