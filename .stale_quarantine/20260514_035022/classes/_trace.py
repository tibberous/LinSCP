#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import os, sys
from ._fallbacks import FallbackContainer

class Trace(FallbackContainer):
    FLATLINE_TRACE_VERBOSE = str(os.environ.get('FLATLINE_TRACE_VERBOSE', '')).lower() in {'1','true','yes','on'}
    @staticmethod
    def tracePrint(*parts, **kwargs):
        if Trace.FLATLINE_TRACE_VERBOSE:
            print('[TRACE]', *parts, file=sys.stderr, flush=True)
    @staticmethod
    def traceFinal(*parts, **kwargs):
        if Trace.FLATLINE_TRACE_VERBOSE:
            print('[TRACE:final]', *parts, file=sys.stderr, flush=True)

def _installTrace(*args, **kwargs):
    return True

(FLATLINE_TRACE_VERBOSE, tracePrint, traceFinal) = (getattr(Trace, name) for name in ('FLATLINE_TRACE_VERBOSE', 'tracePrint', 'traceFinal'))
