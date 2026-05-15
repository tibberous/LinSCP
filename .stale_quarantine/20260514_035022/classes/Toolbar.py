from __future__ import annotations
from typing import Callable
from classes.Event import Event
from classes.ToolButton import ToolButton
from classes.ToolIDs import TOOL_ID, TOOL_ID_ORDER, ToolMode
try:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget
    QT_AVAILABLE=True
except Exception:
    Signal=None; QFrame=QHBoxLayout=QWidget=object; QT_AVAILABLE=False
class _SignalAdapter:
    def __init__(self): self._event=Event('signal')
    def connect(self, fn): self._event.connect(fn)
    def emit(self,*a,**k): self._event.emit(*a,**k)
class Toolbar(QWidget if QT_AVAILABLE else object):
    if QT_AVAILABLE: modeChanged=Signal(int)
    def __init__(self, theme, parent=None):
        if QT_AVAILABLE: super().__init__(parent)
        if not QT_AVAILABLE: self.modeChanged=_SignalAdapter()
        self._theme=theme; self._buttons:list[ToolButton]=[]; self._button_by_id={}; self._active_mode=ToolMode.SELECT; self.order=[str(x) for x in TOOL_ID_ORDER]
        if QT_AVAILABLE: self._build_ui()
    def _build_ui(self):
        self._layout=QHBoxLayout(self); self._layout.setContentsMargins(4,2,4,2); self._layout.setSpacing(3)
        for item in self.order: self._add_button(item)
        self._layout.addStretch(1); self._broadcast_mode()
    def _add_button(self, tool_id: str):
        mode=ToolMode.from_id(tool_id); label=(mode.name.replace('_',' ').title() if mode!=ToolMode.NONE else tool_id.replace('_',' ').title()); btn=ToolButton(tool_id,self._theme,self,label=label,description=label); btn.clicked.connect(lambda checked=False, tid=tool_id: self._activateMode(tid)); btn.onDragReorder.connect(lambda from_id,to_id=None: self._onDragReorder(from_id,to_id)); self._buttons.append(btn); self._button_by_id[tool_id]=btn; self._layout.addWidget(btn)
    def _activateMode(self, tool_id: str):
        mode=ToolMode.from_id(tool_id)
        if mode==ToolMode.NONE: return
        self._active_mode=mode; self._broadcast_mode(); self.modeChanged.emit(int(mode))
    def _broadcast_mode(self):
        for b in self._buttons: b.setToolbarMode(int(self._active_mode))
    def _onDragReorder(self, from_id: str, to_id: str|None=None):
        if from_id in self.order:
            self.order.remove(from_id); self.order.append(from_id); self.rebuild()
    def rebuild(self):
        if not QT_AVAILABLE: return
        while self._layout.count():
            item=self._layout.takeAt(0); w=item.widget()
            if w is not None: w.setParent(None)
        self._buttons.clear(); self._button_by_id.clear()
        for item in self.order: self._add_button(item)
        self._layout.addStretch(1); self._broadcast_mode()
    def setMode(self, mode: ToolMode): self._active_mode=mode; self._broadcast_mode(); self.modeChanged.emit(int(mode))
    def applyTheme(self, theme): self._theme=theme; [b.applyTheme(theme) for b in self._buttons]
