from __future__ import annotations
import sys
from enum import IntEnum
from typing import TYPE_CHECKING
from classes.ExceptionRecorder import recordException
from classes.DragAnimate import DragAnimate
from classes.Event import Event
from classes.Glow import Glow
from classes.Shadow import Shadow
from classes.SVGIcon import SVGIcon
from classes.ToolIDs import ToolMode
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import QPoint, QRectF, QSize, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QPushButton
    QT_AVAILABLE=True
except Exception:
    QPoint=QRectF=QSize=Qt=QColor=QLinearGradient=QPainter=QPainterPath=QPen=QPushButton=object; QT_AVAILABLE=False
if TYPE_CHECKING:
    from classes.Theme import Theme
class ToolState(IntEnum): NORMAL=0; HOVER=1; SELECTED=2
_STATE_KEY={ToolState.NORMAL:'normal',ToolState.HOVER:'hover',ToolState.SELECTED:'selected'}
def _qcolor(css):
    if hasattr(css, 'to_qcolor'): return css.to_qcolor()
    if hasattr(css, 'qcolor'): return css.qcolor()
    return UIColor.parse(css).to_qcolor()
class ToolButton(QPushButton if QT_AVAILABLE else object):
    BUTTON_SIZE = QSize(44,44) if QT_AVAILABLE else None
    _RADIUS=7
    def __init__(self, tool_id: str, theme: 'Theme', parent=None, label: str|None=None, description: str=''):
        if QT_AVAILABLE: super().__init__(parent)
        self.tool_id=str(tool_id); self.label=label or self.tool_id.replace('_',' ').title(); self.description=str(description or '')
        self._tool_mode=ToolMode.from_id(self.tool_id); self._theme=theme; self._state=ToolState.NORMAL; self._hovered=False; self._press_pos=None
        self.onDragReorder=Event(f'ToolButton.{self.tool_id}.dragReorder'); self.onRollOver=Event(f'ToolButton.{self.tool_id}.rollover'); self.onClick=Event(f'ToolButton.{self.tool_id}.click')
        if QT_AVAILABLE:
            self.setFixedSize(self.BUTTON_SIZE); self.setCheckable(False); self.setFlat(True); self.setCursor(Qt.PointingHandCursor); self.setAttribute(Qt.WA_Hover, True); self.setToolTip(self.description)
    def setToolbarMode(self, active_mode: int):
        selected=(int(active_mode)==int(self._tool_mode)); new=ToolState.SELECTED if selected else (ToolState.HOVER if self._hovered else ToolState.NORMAL)
        if new!=self._state: self._state=new; self.update() if QT_AVAILABLE else None
    def applyTheme(self, theme): self._theme=theme; self.update() if QT_AVAILABLE else None
    def enterEvent(self,e):
        self._hovered=True; self.onRollOver.emit(self.tool_id,self.description)
        if self._state!=ToolState.SELECTED: self._state=ToolState.HOVER; self.update()
        try: super().enterEvent(e)
        except Exception: pass
    def leaveEvent(self,e):
        self._hovered=False
        if self._state!=ToolState.SELECTED: self._state=ToolState.NORMAL; self.update()
        try: super().leaveEvent(e)
        except Exception: pass
    def mousePressEvent(self,e):
        if QT_AVAILABLE: self._press_pos=e.pos()
        try: super().mousePressEvent(e)
        except Exception: pass
    def mouseMoveEvent(self,e):
        try:
            if QT_AVAILABLE and self._press_pos is not None and (e.pos()-self._press_pos).manhattanLength()>10:
                DragAnimate.start_widget_drag(self); self.onDragReorder.emit(self.tool_id, None)
        except Exception as error: recordException('ToolButton:mouseMoveEvent', error, handled=True)
        try: super().mouseMoveEvent(e)
        except Exception: pass
    def mouseReleaseEvent(self,e):
        try: DragAnimate.stop()
        except Exception: pass
        try: super().mouseReleaseEvent(e)
        except Exception: pass
    def mousePressOrClick(self): self.onClick.emit(self.tool_id)
    def paintEvent(self,event):
        try: self._paint()
        except Exception as error: recordException('ToolButton:paintEvent', error, handled=True)
    def _theme_state(self):
        if self._state==ToolState.SELECTED: return getattr(self._theme,'button_selected',None),'selected'
        if self._state==ToolState.HOVER: return getattr(self._theme,'button_hover',None),'hover'
        return getattr(self._theme,'button_normal',None),'normal'
    def _paint(self):
        if not QT_AVAILABLE: return
        p = None
        try:
            state,key=self._theme_state(); t=self._theme; rect=QRectF(1,1,self.width()-2,self.height()-2); p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
            bg=getattr(t,'toolbar_bg',UIColor.parse('rgba(20,20,20,.55)')); border=getattr(t,'toolbar_border',UIColor.parse('rgba(255,255,255,.22)'))
            if key=='hover': bg=getattr(t,'panel',bg)
            if key=='selected': bg=getattr(t,'accent',bg)
            path=QPainterPath(); path.addRoundedRect(rect,self._RADIUS,self._RADIUS); p.fillPath(path, bg.to_qcolor() if hasattr(bg,'to_qcolor') else _qcolor(bg)); p.setPen(QPen(border.to_qcolor() if hasattr(border,'to_qcolor') else _qcolor(border),1)); p.drawPath(path)
            icon_color=getattr(state,'icon',getattr(t,'accent','#69FF00')) if state is not None else getattr(t,'accent','#69FF00')
            icon_alpha=float(getattr(state,'icon_alpha',1.0) if state is not None else 1.0)
            glow_radius=int(getattr(state,'glow_radius',0) if state is not None else 0); glow_color=getattr(state,'glow',icon_color) if state is not None else icon_color
            shadow=Shadow(opacity=.35,distance=2,size=6) if bool(getattr(state,'drop_shadow',False)) else None
            glow=Glow(color=glow_color,opacity=.70,size=glow_radius) if glow_radius>0 else None
            icon=SVGIcon(self.tool_id).render(128, icon_color.hex() if hasattr(icon_color,'hex') else icon_color, icon_alpha, glow=glow, shadow=shadow, bevel=bool(getattr(state,'bevel',False)))
            if icon is not None: p.drawPixmap(self.rect().adjusted(5,5,-5,-5), icon)
        finally:
            try:
                if p is not None and p.isActive(): p.end()
            except Exception: pass
