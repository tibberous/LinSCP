from __future__ import annotations
import math
from dataclasses import dataclass
from xml.etree import ElementTree as ET
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QRadialGradient
    from PySide6.QtWidgets import QGraphicsDropShadowEffect
except Exception:
    QRectF = Qt = QColor = QImage = QPainter = QPainterPath = QPixmap = QRadialGradient = QGraphicsDropShadowEffect = None  # type: ignore
@dataclass
class Shadow:
    color: str | UIColor = '#000000'; opacity: float = 0.75; angle: int = 120; distance: int = 5; spread: int = 0; size: int = 12; enabled: bool = True; name: str = 'drop_shadow'
    @classmethod
    def from_xml(cls, node: ET.Element | None) -> "Shadow":
        if node is None: return cls()
        def child(name, default):
            found=node.find(name)
            if found is not None and found.text and found.text.strip(): return found.text.strip()
            return str(node.get(name, default))
        def f(v, d):
            try:
                text=str(v).strip(); n=float(text[:-1])/100.0 if text.endswith('%') else float(text or d); return max(0,min(1,n/100.0 if n>1 else n))
            except Exception: return d
        return cls(color=child('color', node.get('color','#000000')), opacity=f(child('opacity', node.get('opacity',0.75)),0.75), angle=int(float(child('angle',node.get('angle',120)))), distance=int(float(child('distance',node.get('distance',5)))), spread=int(float(child('spread',node.get('spread',0)))), size=int(float(child('size',node.get('size',node.get('blur',12))))), enabled=child('enabled',node.get('enabled','true')).lower() not in {'0','false','no','off','disabled'}, name=str(node.get('name','drop_shadow') or 'drop_shadow'))
    def _offsets(self)->tuple[int,int]:
        a=math.radians(float(self.angle)+180.0); return int(round(float(self.distance)*math.cos(a))), int(round(-float(self.distance)*math.sin(a)))
    @property
    def offset_x(self)->int: return self._offsets()[0]
    @property
    def offset_y(self)->int: return self._offsets()[1]
    def _qcolor(self):
        if QColor is None: return None
        c=self.color if isinstance(self.color,UIColor) else UIColor.parse(self.color); qc=c.to_qcolor(); qc.setAlpha(int(max(0,min(255,self.opacity*255)))); return qc
    def make_effect(self):
        if QGraphicsDropShadowEffect is None: return None
        effect=QGraphicsDropShadowEffect(); effect.setBlurRadius(float(self.size)); effect.setOffset(*self._offsets()); effect.setColor(self._qcolor()); return effect
    def apply(self, widget)->None:
        if self.enabled and widget is not None:
            effect=self.make_effect()
            if effect is not None: widget.setGraphicsEffect(effect)
    def paint_drop(self, painter, source, dest_rect, layers:int=6)->None:
        if not self.enabled or painter is None or source is None or QPainter is None or QPixmap is None: return
        ox,oy=self._offsets(); color=self._qcolor(); img=source.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied); pix=QPixmap(img.size()); pix.fill(Qt.transparent); sp=QPainter(pix); sp.drawImage(0,0,img); sp.setCompositionMode(QPainter.CompositionMode_SourceIn); sp.fillRect(pix.rect(),color); sp.end(); painter.save()
        for i in range(max(1,layers),0,-1):
            t=i/max(1,layers); painter.setOpacity(self.opacity*(1.0-t*0.70)); s=int(self.spread*t*0.10); painter.drawPixmap(dest_rect.adjusted(ox-s,oy-s,ox+s,oy+s),pix)
        painter.setOpacity(1.0); painter.restore()
    def paint_inner_glow(self,painter,rect,corner_radius:float=8.0)->None:
        if not self.enabled or painter is None or QRadialGradient is None: return
        glow=self._qcolor(); transparent=QColor(glow); transparent.setAlpha(0); grad=QRadialGradient(rect.center(), max(rect.width(),rect.height())*.6); grad.setColorAt(0.0,transparent); grad.setColorAt(0.6,transparent); grad.setColorAt(1.0,glow); path=QPainterPath(); path.addRoundedRect(QRectF(rect), corner_radius, corner_radius); painter.save(); painter.setClipPath(path); painter.setCompositionMode(QPainter.CompositionMode_Screen); painter.fillRect(rect,grad); painter.restore()
