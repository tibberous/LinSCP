#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from ._fallbacks import FallbackContainer
class Workflows(FallbackContainer):
    @staticmethod
    def applyOfflineMode(*args, **kwargs): return None
applyOfflineMode = Workflows.applyOfflineMode
