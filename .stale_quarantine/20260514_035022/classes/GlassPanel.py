from __future__ import annotations
from enum import IntEnum
from pathlib import Path
from classes.Event import Event
from classes.Panel import Panel, draw_nine_slice
from classes.Shadow import Shadow
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QRadialGradient
    from PySide6.QtWidgets import QFrame, QGraphicsBlurEffect, QGraphicsDropShadowEffect, QGraphicsPixmapItem, QGraphicsScene, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget
    QT_AVAILABLE=True
except Exception:
    QPoint=QRect=QRectF=Qt=QTimer=QColor=QLinearGradient=QPainter=QPainterPath=QPixmap=QRadialGradient=QFrame=QGraphicsBlurEffect=QGraphicsDropShadowEffect=QGraphicsPixmapItem=QGraphicsScene=QHBoxLayout=QLabel=QMenu=QPushButton=QVBoxLayout=QWidget=object; QT_AVAILABLE=False
def _qcolor(value):
    if hasattr(value, 'to_qcolor'): return value.to_qcolor()
    if hasattr(value, 'qcolor'): return value.qcolor()
    return UIColor.parse(value).to_qcolor()

class GlassMode(IntEnum): SOLID=0; FROSTED=1; DYNAMIC=2
class GlassPanel(Panel):
    def __init__(self, theme, parent=None, panel_id: str='panel', title: str='Panel'):
        super().__init__(theme,parent); self.panel_id=str(panel_id); self.title=str(title); self._glass_mode=GlassMode.SOLID; self._bg_source=None; self._blurred_bg=None; self._blur_radius=18.0; self.closed=False; self.minimized=False; self.dock='grid'; self.onPanelChange=Event(f'GlassPanel.{self.panel_id}.change')
        if QT_AVAILABLE:
            self.setObjectName('CutiePyGlassPanel'); self.setAttribute(Qt.WA_TranslucentBackground); self.setAutoFillBackground(False); self.outer=QVBoxLayout(self); self.outer.setContentsMargins(0,0,0,0); self.outer.setSpacing(0); self.titleBar=QFrame(self); self.titleLayout=QHBoxLayout(self.titleBar); self.titleLayout.setContentsMargins(10,4,8,4); self.titleLabel=QLabel(self.title); self.minButton=QPushButton('–'); self.hideButton=QPushButton('×'); [b.setFixedSize(24,22) for b in (self.minButton,self.hideButton)]; self.titleLayout.addWidget(self.titleLabel); self.titleLayout.addStretch(1); self.titleLayout.addWidget(self.minButton); self.titleLayout.addWidget(self.hideButton); self.body=QFrame(self); self.bodyLayout=QVBoxLayout(self.body); self.bodyLayout.setContentsMargins(10,10,10,10); self.outer.addWidget(self.titleBar); self.outer.addWidget(self.body,1); self.minButton.clicked.connect(self.toggleMinimize); self.hideButton.clicked.connect(self.hidePanel); self.applyTheme(theme); QTimer.singleShot(0,self._install_shadow)
    def setGlassMode(self,mode:GlassMode): self._glass_mode=mode; self._blurred_bg=None; self.update() if QT_AVAILABLE else None
    def setBackgroundSource(self,pixmap): self._bg_source=pixmap; self._blurred_bg=None; self.update() if QT_AVAILABLE else None
    def setTitle(self,title:str): self.title=str(title); self.titleLabel.setText(self.title) if QT_AVAILABLE else None
    def setContentWidget(self,widget):
        if QT_AVAILABLE: self.bodyLayout.addWidget(widget)
    def minimize(self):
        self.minimized=True
        if QT_AVAILABLE: self.body.setVisible(False); self.minButton.setText('+')
        self.onPanelChange.emit(self.panel_id,'minimized',True)
    def restore(self):
        self.minimized=False; self.closed=False
        if QT_AVAILABLE: self.setVisible(True); self.body.setVisible(True); self.minButton.setText('–')
        self.onPanelChange.emit(self.panel_id,'restored',True)
    def toggleMinimize(self): self.restore() if self.minimized else self.minimize()
    def hidePanel(self):
        self.closed=True
        if QT_AVAILABLE: self.setVisible(False)
        self.onPanelChange.emit(self.panel_id,'hidden',True)
    def applyTheme(self,theme):
        self._theme=theme
        if not QT_AVAILABLE: return
        panel=getattr(theme,'panel',UIColor.parse('rgba(20,20,20,.70)')); border=getattr(theme,'panel_border',UIColor.parse('#69FF00')); text=getattr(theme,'text',UIColor.parse('#FFFFFF')); radius=int(getattr(theme,'panel_radius',12)); font=getattr(theme,'font',None)
        font_css = font.css() if hasattr(font, 'css') else ''
        self.setStyleSheet(f"QFrame#CutiePyGlassPanel{{background:transparent;border:none;}} QFrame{{color:{text.css()};}} QLabel{{color:{text.css()};{font_css}}} QPushButton{{background:rgba(255,255,255,.18);border:1px solid {border.css()};border-radius:5px;color:{text.css()};}} QPushButton:hover{{background:rgba(255,255,255,.32);}}")
        self._install_shadow_deferred()
    def contextMenuEvent(self,event):
        if not QT_AVAILABLE: return
        menu=QMenu(self); show_action=menu.addAction('Show'); hide_action=menu.addAction('Hide'); min_action=menu.addAction('Minimize'); restore_action=menu.addAction('Restore'); menu.addSeparator(); left=menu.addAction('Dock Left'); right=menu.addAction('Dock Right'); top=menu.addAction('Dock Top'); bottom=menu.addAction('Dock Bottom'); chosen=menu.exec(event.globalPos())
        if chosen==show_action or chosen==restore_action: self.restore()
        elif chosen==hide_action: self.hidePanel()
        elif chosen==min_action: self.minimize()
        elif chosen in {left,right,top,bottom}: self.dock=chosen.text().replace('Dock ','').lower(); self.onPanelChange.emit(self.panel_id,'dock',self.dock)
    def paintEvent(self,event):
        if not QT_AVAILABLE: return
        p = None
        try:
            p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); rect=self.rect().adjusted(0,0,-1,-1); radius=float(getattr(self._theme,'panel_radius',12)); path=QPainterPath(); path.addRoundedRect(QRectF(rect),radius,radius)
            panel=_qcolor(getattr(self._theme,'panel',UIColor.parse('rgba(20,20,20,.70)'))); border=_qcolor(getattr(self._theme,'panel_border',UIColor.parse('#69FF00')))
            if self._glass_mode in (GlassMode.FROSTED, GlassMode.DYNAMIC) and self._bg_source is not None:
                blurred=self._build_blurred_region(rect.width(),rect.height()) if self._glass_mode==GlassMode.DYNAMIC or self._blurred_bg is None else self._blurred_bg
                if blurred is not None: p.setClipPath(path); p.drawPixmap(0,0,blurred); p.setClipping(False)
            p.fillPath(path,panel); p.setPen(border); p.drawPath(path)
            glow=getattr(self._theme,'shadows',{}).get('inner_glow') if hasattr(self._theme,'shadows') else None
            if glow and hasattr(glow, 'paint_inner_glow'):
                glow.paint_inner_glow(p,rect,int(radius))
        except Exception as error:
            try:
                from classes.ExceptionRecorder import recordException
                recordException('GlassPanel:paintEvent', error, handled=True)
            except Exception:
                pass
        finally:
            try:
                if p is not None and p.isActive(): p.end()
            except Exception:
                pass
    def _build_blurred_region(self,w:int,h:int):
        if self._bg_source is None or not QT_AVAILABLE: return None
        region=self._bg_source.copy(QRect(max(0,self.x()),max(0,self.y()),max(1,w),max(1,h))).scaled(w,h,Qt.IgnoreAspectRatio,Qt.SmoothTransformation); scene=QGraphicsScene(); item=QGraphicsPixmapItem(region); blur=QGraphicsBlurEffect(); blur.setBlurRadius(float(self._blur_radius)); item.setGraphicsEffect(blur); scene.addItem(item); result=QPixmap(region.size()); result.fill(Qt.transparent); painter=QPainter(result); scene.render(painter,QRectF(result.rect()),QRectF(item.boundingRect())); painter.end(); self._blurred_bg=result; return result
    def _install_shadow_deferred(self):
        if QT_AVAILABLE: QTimer.singleShot(0,self._install_shadow)
    def _install_shadow(self):
        try:
            if QT_AVAILABLE and hasattr(self._theme,'shadow'): self._theme.shadow.apply(self)
        except Exception: pass
    def state(self):
        geom={}
        if QT_AVAILABLE:
            r=self.geometry(); geom={'x':r.x(),'y':r.y(),'w':r.width(),'h':r.height()}
        return {'id':self.panel_id,'title':self.title,'visible':not self.closed,'minimized':self.minimized,'dock':self.dock,**geom}
