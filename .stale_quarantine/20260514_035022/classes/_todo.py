#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from ._fallbacks import FallbackContainer
try:
    from PySide6.QtWidgets import QWidget
except Exception:
    recordException('classes/_todo.py:7', None)
    QWidget = object

class Todo(FallbackContainer):
    class TodoListPanel(QWidget):
        def __init__(self, app=None, model=None, parent=None, *args, **kwargs):
            try:
                super().__init__(parent)
            except Exception:
                recordException('classes/_todo.py:15', None)
                try:
                    super().__init__()
                except Exception:
                    recordException('classes/_todo.py:18', None)
                    pass
            self.app = app
            self.model = model
        def refresh(self): return None
        def applyTheme(self): return None

TodoListPanel = Todo.TodoListPanel
