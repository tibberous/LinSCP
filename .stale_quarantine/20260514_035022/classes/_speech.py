#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from ._fallbacks import FallbackContainer
try:
    from PySide6.QtWidgets import QDialog
except Exception:
    recordException('classes/_speech.py:7', None)
    QDialog = object
class Speech(FallbackContainer):
    class SpeechSettingsDialog(QDialog):
        def __init__(self, *args, **kwargs):
            try: super().__init__(*args, **kwargs)
            except Exception:
                recordException('classes/_speech.py:13', None)
                pass
SpeechSettingsDialog = Speech.SpeechSettingsDialog
