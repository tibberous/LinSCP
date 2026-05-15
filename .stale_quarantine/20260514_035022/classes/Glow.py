from __future__ import annotations
import math
from dataclasses import dataclass
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtGui import QPainter, QRadialGradient
except Exception:
    QObject=object; QTimer=Signal=QPainter=QRadialGradient=None  # type: ignore
@dataclass
class Glow:
    color: str | UIColor='#69FF00'; opacity: float=.45; spread: float=.10; size: int=16; pulse: bool=False
    def qcolor(self, alpha_scale: float=1.0):
        c=self.color if isinstance(self.color,UIColor) else UIColor.parse(self.color); qc=c.to_qcolor();
        if qc is not None: qc.setAlpha(int(max(0,min(255,self.opacity*alpha_scale*255))))
        return qc
    def paint(self,painter,rect,alpha_scale:float=1.0)->None:
        if painter is None or QRadialGradient is None: return
        inner=self.qcolor(alpha_scale); outer=self.qcolor(0); grad=QRadialGradient(rect.center(), max(rect.width(),rect.height())/2+float(self.size)); grad.setColorAt(0,inner); grad.setColorAt(1,outer); painter.save(); painter.setCompositionMode(QPainter.CompositionMode_Screen); painter.fillRect(rect.adjusted(-self.size,-self.size,self.size,self.size),grad); painter.restore()
if isinstance(QObject,type) and Signal is not None:
    class GlowPulse(QObject):
        pulseChanged=Signal(float)
        def __init__(self,parent=None,period_ms:int=1200)->None:
            super().__init__(parent); self._t=0.0; self._period=max(1,period_ms); self._timer=QTimer(self); self._timer.timeout.connect(self._tick); self._timer.start(33)
        def _tick(self)->None:
            self._t+=33.0/self._period; self.pulseChanged.emit(0.65+0.35*(math.sin(self._t*math.tau)+1)/2)
else:
    class GlowPulse:  # type: ignore
        def __init__(self,*a,**k): pass
