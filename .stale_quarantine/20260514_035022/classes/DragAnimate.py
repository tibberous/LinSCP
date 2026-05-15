from __future__ import annotations
try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QLabel, QWidget
    QT_AVAILABLE=True
except Exception:
    Qt=QTimer=QCursor=QLabel=QWidget=object; QT_AVAILABLE=False
class DragOverlay(QWidget if QT_AVAILABLE else object):
    _instance=None
    @classmethod
    def instance(cls):
        if cls._instance is None: cls._instance=cls()
        return cls._instance
    def __init__(self)->None:
        if QT_AVAILABLE:
            super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint); self.setAttribute(Qt.WA_TranslucentBackground); self.label=QLabel(self); self._timer=QTimer(self); self._timer.timeout.connect(self._follow)
    def start(self,pixmap,hot_spot=None)->None:
        if QT_AVAILABLE:
            self.label.setPixmap(pixmap); self.label.resize(pixmap.size()); self.resize(pixmap.size()); self.setWindowOpacity(.50); self.show(); self._timer.start(16); self._follow()
    def stop(self)->None:
        if QT_AVAILABLE: self._timer.stop(); self.hide()
    def _follow(self)->None:
        if QT_AVAILABLE:
            pos=QCursor.pos(); self.move(pos.x()+12,pos.y()+12)
class DragAnimate:
    @staticmethod
    def start_widget_drag(widget,pixmap=None)->None:
        if QT_AVAILABLE:
            try: DragOverlay.instance().start(pixmap or widget.grab())
            except Exception: pass
    @staticmethod
    def stop()->None:
        if QT_AVAILABLE: DragOverlay.instance().stop()
