from __future__ import annotations
from dataclasses import dataclass, field
from classes.LinearGradient import GradientStop
from classes.UIColor import UIColor
try:
    from PySide6.QtGui import QRadialGradient
except Exception:
    QRadialGradient=None  # type: ignore
@dataclass
class RadialGradient:
    center_x: float=.5; center_y: float=.5; radius: float=.5; stops: list[GradientStop]=field(default_factory=lambda:[GradientStop(0,UIColor.parse('#FFF')), GradientStop(1,UIColor.parse('rgba(255,255,255,0)'))])
    def to_qgradient(self, rect):
        if QRadialGradient is None: return None
        grad=QRadialGradient(rect.x()+rect.width()*self.center_x, rect.y()+rect.height()*self.center_y, max(rect.width(),rect.height())*self.radius)
        for stop in self.stops: grad.setColorAt(max(0,min(1,stop.position)), stop.color.to_qcolor())
        return grad
