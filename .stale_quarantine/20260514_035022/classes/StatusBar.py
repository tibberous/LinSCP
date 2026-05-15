from __future__ import annotations
from classes.ExceptionRecorder import recordException
from classes.SVGIcon import SVGIcon
from classes.ToolIDs import TOOL_DESCRIPTIONS, ToolMode
try:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QFontMetrics, QPainter
    from PySide6.QtWidgets import QWidget
    QT_AVAILABLE=True
except Exception:
    QRect=Qt=QFontMetrics=QPainter=QWidget=object; QT_AVAILABLE=False
def _qcolor(value):
    if hasattr(value, 'to_qcolor'): return value.to_qcolor()
    if hasattr(value, 'qcolor'): return value.qcolor()
    from classes.UIColor import UIColor
    return UIColor.parse(value).to_qcolor()
def _qfont(value):
    if hasattr(value, 'to_qfont'): return value.to_qfont()
    if hasattr(value, 'qfont'): return value.qfont()
    return None

class StatusBar(QWidget if QT_AVAILABLE else object):
    def __init__(self, theme, parent=None):
        if QT_AVAILABLE: super().__init__(parent)
        self._theme=theme; self._mode=ToolMode.SELECT; self._icon_cache={}
        if QT_AVAILABLE: self.setFixedHeight(int(getattr(getattr(theme,'statusbar_style',None),'height',26)))
    def setMode(self, mode:int): self._mode=ToolMode(mode); self.update() if QT_AVAILABLE else None
    def applyTheme(self, theme): self._theme=theme; self._icon_cache.clear(); self.setFixedHeight(int(getattr(getattr(theme,'statusbar_style',None),'height',26))) if QT_AVAILABLE else None; self.update() if QT_AVAILABLE else None
    def paintEvent(self,event):
        try: self._paint()
        except Exception as error: recordException('StatusBar:paintEvent', error, handled=True)
    def _paint(self):
        if not QT_AVAILABLE: return
        p = None
        try:
            s=getattr(self._theme,'statusbar_style',None); p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.fillRect(self.rect(), _qcolor(s.bg_color)); p.setPen(_qcolor(s.bevel_dark)); p.drawLine(0,0,self.width(),0); p.setPen(_qcolor(s.bevel_light)); p.drawLine(0,1,self.width(),1); name,desc=TOOL_DESCRIPTIONS.get(self._mode,('',''))
            icon=SVGIcon(self._mode.name.lower()).render(32, s.icon_color.hex() if hasattr(s.icon_color, 'hex') else str(s.icon_color), .85); icon_size=16; x=8; y=(self.height()-icon_size)//2
            if icon is not None: p.drawPixmap(QRect(x,y,icon_size,icon_size),icon)
            p.setFont(_qfont(s.accent_font)); p.setPen(_qcolor(s.accent_font.color)); fm=QFontMetrics(p.font()); text_y=(self.height()+fm.ascent()-fm.descent())//2; name_x=x+icon_size+6; p.drawText(name_x,text_y,name); name_w=fm.horizontalAdvance(name); p.setPen(_qcolor(s.separator_color)); sep_x=name_x+name_w+12; p.drawLine(sep_x,6,sep_x,self.height()-6); p.setFont(_qfont(s.font)); p.setPen(_qcolor(s.font.color)); fm2=QFontMetrics(p.font()); desc_text=fm2.elidedText(desc,Qt.ElideRight,max(0,self.width()-sep_x-20)); p.drawText(sep_x+10,text_y,desc_text)
        finally:
            try:
                if p is not None and p.isActive(): p.end()
            except Exception: pass
