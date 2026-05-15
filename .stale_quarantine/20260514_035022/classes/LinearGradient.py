from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Iterable
from classes.UIColor import UIColor
try:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QLinearGradient
except Exception:
    QPointF=QLinearGradient=None  # type: ignore
@dataclass(frozen=True)
class GradientStop:
    position: float; color: UIColor
@dataclass
class LinearGradient:
    angle: float=90.0; stops: list[GradientStop]=field(default_factory=lambda:[GradientStop(0,UIColor.parse('#FFF')), GradientStop(1,UIColor.parse('#000'))])
    @classmethod
    def from_colors(cls, colors: Iterable[object], angle: float=90.0)->"LinearGradient":
        vals=[UIColor.parse(c) for c in colors] or [UIColor.parse('#FFF'),UIColor.parse('#000')]; d=max(1,len(vals)-1); return cls(angle,[GradientStop(i/d,c) for i,c in enumerate(vals)])
    def to_qgradient(self, rect):
        if QLinearGradient is None: return None
        w=max(1.0,float(rect.width())); h=max(1.0,float(rect.height())); rad=math.radians(self.angle); dx=math.cos(rad)*w/2; dy=math.sin(rad)*h/2; cx=rect.x()+w/2; cy=rect.y()+h/2; grad=QLinearGradient(QPointF(cx-dx,cy-dy),QPointF(cx+dx,cy+dy))
        for stop in self.stops: grad.setColorAt(max(0,min(1,stop.position)), stop.color.to_qcolor())
        return grad
