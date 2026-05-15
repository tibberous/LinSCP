#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import base64, mimetypes
from pathlib import Path
from ._fallbacks import FallbackContainer, EMPTY_STRING
try:
    from data import EmbeddedData
except Exception:
    recordException('classes/_embedded.py:9', None)
    EmbeddedData = None

class Embedded(FallbackContainer):
    HERE = Path(__file__).resolve().parent.parent
    LANG = 0
    BSD_LICENSE_BLOB = EMPTY_STRING
    @staticmethod
    def embeddedGetBytes(name: str, default: bytes = b'') -> bytes:
        try:
            value = getattr(getattr(EmbeddedData, 'AssetsLibrary', object), 'ASSETS', {}).get(name)
            if isinstance(value, bytes):
                return value
            if isinstance(value, str) and value:
                return base64.b64decode(value)
        except Exception:
            recordException('classes/_embedded.py:24', None)
            pass
        return bytes(default or b'')
    @staticmethod
    def embeddedDataUrl(data, mime: str = 'image/svg+xml') -> str:
        try:
            if isinstance(data, str) and data.startswith('data:'):
                return data
            raw = data if isinstance(data, (bytes, bytearray)) else str(data or EMPTY_STRING).encode('utf-8')
            return f"data:{mime or 'application/octet-stream'};base64," + base64.b64encode(bytes(raw)).decode('ascii')
        except Exception:
            recordException('classes/_embedded.py:34', None)
            return EMPTY_STRING
    @staticmethod
    def embeddedAllNames():
        try:
            return sorted(getattr(getattr(EmbeddedData, 'AssetsLibrary', object), 'ASSETS', {}).keys())
        except Exception:
            recordException('classes/_embedded.py:40', None)
            return []
    @staticmethod
    def embeddedWidgetLibrary(*args, **kwargs):
        return {}

_EMBEDDED_ALIAS_NAMES = ('HERE', 'LANG', 'BSD_LICENSE_BLOB', 'embeddedGetBytes', 'embeddedDataUrl', 'embeddedAllNames', 'embeddedWidgetLibrary')
(HERE, LANG, BSD_LICENSE_BLOB, embeddedGetBytes, embeddedDataUrl, embeddedAllNames, embeddedWidgetLibrary) = (getattr(Embedded, _name) for _name in _EMBEDDED_ALIAS_NAMES)
