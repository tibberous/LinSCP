#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import sys, time, traceback
from pathlib import Path

EMPTY_STRING = ""

class FallbackObject:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
    def __call__(self, *args, **kwargs):
        return FallbackObject(*args, **kwargs)
    def __getattr__(self, name):
        value = FallbackObject()
        object.__setattr__(self, name, value)  # nopatch: FallbackContainer internal attribute storage
        return value
    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)  # nopatch: FallbackContainer internal attribute storage
    def __getitem__(self, key):
        return FallbackObject(key)
    def get(self, key, default=None):
        return default
    def __iter__(self):
        return iter(())
    def __bool__(self):
        return False
    def __len__(self):
        return 0
    def __int__(self):
        return 0
    def __index__(self):
        return 0
    def __str__(self):
        return EMPTY_STRING
    def text(self, *args, **kwargs):
        return EMPTY_STRING
    def getText(self, *args, **kwargs):
        return EMPTY_STRING
    def connect(self, *args, **kwargs):
        return None
    def emit(self, *args, **kwargs):
        return None
    def start(self, *args, **kwargs):
        return None
    def stop(self, *args, **kwargs):
        return None
    def show(self, *args, **kwargs):
        return None
    def hide(self, *args, **kwargs):
        return None
    def close(self, *args, **kwargs):
        return None
    def setText(self, *args, **kwargs):
        return None
    def setValue(self, *args, **kwargs):
        return None
    def addWidget(self, *args, **kwargs):
        return None
    def addAction(self, *args, **kwargs):
        return FallbackObject()
    def addMenu(self, *args, **kwargs):
        return FallbackObject()
    def addSeparator(self, *args, **kwargs):
        return None

class FallbackMeta(type):
    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        def fallback(*args, **kwargs):
            return FallbackObject(*args, **kwargs)
        fallback.__name__ = str(name)  # nopatch: named fallback callable for diagnostics
        setattr(cls, name, staticmethod(fallback))
        return getattr(cls, name)

class FallbackContainer(metaclass=FallbackMeta):
    pass

def warnRuntime(context: str, error=None):
    try:
        detail = EMPTY_STRING if error is None else f" {type(error).__name__}: {error}"
        print(f"[WARNING:{context}]{detail}", file=sys.stderr, flush=True)
    except Exception:
        recordException('classes/_fallbacks.py:85', None)
        pass

def ucwords(value: str) -> str:
    return ' '.join(part[:1].upper() + part[1:] for part in str(value or EMPTY_STRING).replace('_', ' ').replace('-', ' ').split())
