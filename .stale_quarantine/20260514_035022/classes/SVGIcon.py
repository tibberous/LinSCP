from __future__ import annotations
from pathlib import Path
from typing import Any
from classes.Glow import Glow
from classes.Shadow import Shadow
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
except Exception:
    Qt=QColor=QImage=QPainter=QPixmap=QSvgRenderer=None  # type: ignore
_REPO_ROOT=Path(__file__).resolve().parents[1]; _SVG_ROOT=_REPO_ROOT/'assets'/'icons'/'svg'
class SVGIcon:
    _cache: dict[tuple[Any,...], Any]={}
    def __init__(self, icon_id: str, root: Path|None=None)->None:
        self.icon_id=str(icon_id); self.root=root or _SVG_ROOT; self.path=self.root/f'{self.icon_id}.svg'
    @staticmethod
    def tint_pixmap(source, color: str|UIColor, alpha:float=1.0):
        if source is None or QPixmap is None: return None
        qc=color.to_qcolor() if isinstance(color,UIColor) else UIColor.parse(color).to_qcolor(); qc.setAlpha(int(max(0,min(255,float(alpha)*255))))
        img=source.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied); tint=QPixmap(img.size()); tint.fill(Qt.transparent); p=QPainter(tint); p.setRenderHint(QPainter.Antialiasing); p.drawImage(0,0,img); p.setCompositionMode(QPainter.CompositionMode_SourceIn); p.fillRect(tint.rect(),qc); p.end(); return tint
    def render(self,size:int=128,color: str|UIColor='#69FF00',alpha:float=1.0,glow:Glow|None=None,shadow:Shadow|None=None,bevel:bool=False):
        if QPixmap is None or QSvgRenderer is None or not self.path.exists(): return None
        key=(str(self.path),int(size),str(color),round(float(alpha),3),repr(glow),repr(shadow),bool(bevel))
        if key in self._cache: return self._cache[key]
        renderer=QSvgRenderer(str(self.path))
        if not renderer.isValid(): return None
        base=QPixmap(size,size); base.fill(Qt.transparent); p=QPainter(base); p.setRenderHint(QPainter.Antialiasing); renderer.render(p); p.end(); icon=self.tint_pixmap(base,color,alpha)
        final=QPixmap(size,size); final.fill(Qt.transparent); painter=QPainter(final); painter.setRenderHint(QPainter.Antialiasing); painter.setRenderHint(QPainter.SmoothPixmapTransform); rect=final.rect().adjusted(8,8,-8,-8)
        if shadow is not None: shadow.paint_drop(painter,icon,rect,layers=5)
        if glow is not None: glow.paint(painter,rect)
        painter.drawPixmap(rect,icon)
        if bevel: painter.save(); painter.setCompositionMode(QPainter.CompositionMode_Screen); painter.setPen(QColor(255,255,255,70)); painter.drawLine(rect.left(),rect.top(),rect.right(),rect.top()); painter.drawLine(rect.left(),rect.top(),rect.left(),rect.bottom()); painter.restore()
        painter.end(); self._cache[key]=final; return final
