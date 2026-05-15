from __future__ import annotations
from classes.ExceptionRecorder import recordException
try:
    from PySide6.QtCore import QEvent, QPoint, QObject, Qt, QTimer
    from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath
    from PySide6.QtWidgets import QApplication, QWidget
    QT_AVAILABLE=True
except Exception:
    QEvent=QPoint=QObject=Qt=QTimer=QFontMetrics=QPainter=QPainterPath=QApplication=QWidget=object; QT_AVAILABLE=False
def _qcolor(value):
    if hasattr(value, 'to_qcolor'): return value.to_qcolor()
    if hasattr(value, 'qcolor'): return value.qcolor()
    from classes.UIColor import UIColor
    return UIColor.parse(value).to_qcolor()
def _qfont(value):
    if hasattr(value, 'to_qfont'): return value.to_qfont()
    if hasattr(value, 'qfont'): return value.qfont()
    return None

class ToolTip(QWidget if QT_AVAILABLE else object):
    _instance=None
    @classmethod
    def instance(cls):
        if cls._instance is None: cls._instance=cls()
        return cls._instance
    def __init__(self):
        if QT_AVAILABLE:
            super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint); self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self._show_timer=QTimer(self); self._show_timer.setSingleShot(True); self._show_timer.timeout.connect(self._do_show); self._hide_timer=QTimer(self); self._hide_timer.setSingleShot(True); self._hide_timer.timeout.connect(self.hide)
        self._title=''; self._description=''; self._theme=None; self._anchor=None
    def schedule_show(self,title,description,theme,anchor):
        if not QT_AVAILABLE: return
        self._show_timer.stop(); self._hide_timer.stop(); self.hide(); self._title=str(title); self._description=str(description); self._theme=theme; self._anchor=anchor; style=getattr(theme,'tooltip_style',None); self._show_timer.start(int(getattr(style,'show_delay_ms',600)))
    def cancel(self):
        if QT_AVAILABLE: self._show_timer.stop(); self._hide_timer.stop(); self.hide()
    def _do_show(self):
        if not QT_AVAILABLE or self._theme is None or self._anchor is None: return
        self._update_geometry(); self.show(); self._hide_timer.start(int(getattr(getattr(self._theme,'tooltip_style',None),'hide_delay_ms',3000)))
    def _update_geometry(self):
        style=getattr(self._theme,'tooltip_style',None); font=getattr(style,'font',getattr(self._theme,'tooltip_font',None)); qfont=_qfont(font) if hasattr(font,'to_qfont') else None; fm=QFontMetrics(qfont or self.font()); lines=self._description.splitlines() or ['']; w=max([fm.horizontalAdvance(self._title),*(fm.horizontalAdvance(l) for l in lines),80])+24; h=fm.height()*(len(lines)+2)+18; screen=QApplication.primaryScreen().availableGeometry(); x=min(self._anchor.x()+12, screen.right()-w-4); y=min(self._anchor.y()+20, screen.bottom()-h-4); self.setGeometry(x,y,w,h)
    def paintEvent(self,event):
        try: self._paint()
        except Exception as error: recordException('ToolTip:paintEvent', error, handled=True)
    def _paint(self):
        if not QT_AVAILABLE: return
        p = None
        try:
            style=getattr(self._theme,'tooltip_style',None); bg=getattr(style,'background_color',None) or getattr(style,'bg_color',None); border=getattr(style,'border_color',None); font=getattr(style,'font',None); title_font=getattr(style,'title_font',font); pad=int(getattr(style,'padding',getattr(style,'padding_h',10))); radius=int(getattr(style,'radius',7)); p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); path=QPainterPath(); path.addRoundedRect(0.5,0.5,self.width()-1,self.height()-1,radius,radius); p.fillPath(path,_qcolor(bg)); p.setPen(_qcolor(border)); p.drawPath(path); y=pad
            if title_font: p.setFont(_qfont(title_font))
            p.setPen(_qcolor(title_font.color) if hasattr(title_font,'color') else _qcolor(border)); fm=QFontMetrics(p.font()); y+=fm.ascent(); p.drawText(pad,y,self._title); y+=fm.descent()+8; p.setPen(_qcolor(border)); p.drawLine(pad,y,self.width()-pad,y); y+=fm.height()
            if font: p.setFont(_qfont(font))
            p.setPen(_qcolor(font.color) if hasattr(font,'color') else _qcolor(border))
            for line in (self._description.splitlines() or ['']): p.drawText(pad,y,line); y+=fm.height()
        finally:
            try:
                if p is not None and p.isActive(): p.end()
            except Exception: pass
class _TooltipFilter(QObject if QT_AVAILABLE else object):
    def __init__(self,widget,title,description,theme):
        if QT_AVAILABLE: super().__init__(widget); widget.installEventFilter(self)
        self._widget=widget; self._title=title; self._description=description; self._theme=theme
    def eventFilter(self,obj,event):
        if QT_AVAILABLE and event.type()==QEvent.HoverEnter: ToolTip.instance().schedule_show(self._title,self._description,self._theme,self._widget.mapToGlobal(self._widget.rect().topRight()))
        elif QT_AVAILABLE and event.type()==QEvent.HoverLeave: ToolTip.instance().cancel()
        return False
def install_tooltip(widget,title,description,theme):
    if QT_AVAILABLE: widget.setAttribute(Qt.WA_Hover,True); _TooltipFilter(widget,title,description,theme)
