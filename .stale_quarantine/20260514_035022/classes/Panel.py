from __future__ import annotations
try:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtWidgets import QFrame
    QT_AVAILABLE=True
except Exception:
    QRect=QPainter=QPixmap=QFrame=object; QT_AVAILABLE=False

def draw_nine_slice(painter, dest, source, corner: int = 36) -> None:
    if painter is None or source is None: return
    sw,sh=source.width(),source.height(); dw,dh=dest.width(),dest.height(); x,y=dest.x(),dest.y(); c=max(1,min(int(corner),sw//2 if sw else 1,sh//2 if sh else 1,dw//2 if dw else 1,dh//2 if dh else 1))
    pieces=[(QRect(x,y,c,c),QRect(0,0,c,c)),(QRect(x+dw-c,y,c,c),QRect(sw-c,0,c,c)),(QRect(x,y+dh-c,c,c),QRect(0,sh-c,c,c)),(QRect(x+dw-c,y+dh-c,c,c),QRect(sw-c,sh-c,c,c)),(QRect(x+c,y,dw-2*c,c),QRect(c,0,sw-2*c,c)),(QRect(x+c,y+dh-c,dw-2*c,c),QRect(c,sh-c,sw-2*c,c)),(QRect(x,y+c,c,dh-2*c),QRect(0,c,c,sh-2*c)),(QRect(x+dw-c,y+c,c,dh-2*c),QRect(sw-c,c,c,sh-2*c)),(QRect(x+c,y+c,dw-2*c,dh-2*c),QRect(c,c,sw-2*c,sh-2*c))]
    for d,s in pieces:
        if d.width()>0 and d.height()>0 and s.width()>0 and s.height()>0: painter.drawPixmap(d,source,s)
class Panel(QFrame if QT_AVAILABLE else object):
    def __init__(self, theme=None, parent=None):
        if QT_AVAILABLE: super().__init__(parent)
        self._theme=theme; self._panel_source=None; self._corner=36
    def applyTheme(self, theme): self._theme=theme
