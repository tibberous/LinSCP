from __future__ import annotations
from dataclasses import dataclass
import re
try:
    from PySide6.QtGui import QColor
except Exception:
    QColor = None  # type: ignore
@dataclass(frozen=True)
class Alpha:
    value: float = 1.0
    @classmethod
    def parse(cls, raw: object = 1.0, default: float = 1.0) -> "Alpha":
        try:
            text = str(raw if raw is not None else default).strip()
            if text.endswith('%'): value = float(text[:-1]) / 100.0
            else:
                value = float(text) if text else float(default)
                if value > 1.0: value = value / 255.0 if value <= 255 else value / 100.0
            return cls(max(0.0, min(1.0, value)))
        except Exception: return cls(max(0.0, min(1.0, float(default))))
    def to_byte(self) -> int: return int(max(0, min(255, round(self.value * 255))))
    def as_byte(self) -> int: return self.to_byte()
@dataclass(frozen=True)
class UIColor:
    r: int = 255; g: int = 255; b: int = 255; alpha: Alpha = Alpha(1.0)
    @classmethod
    def from_css(cls, raw: object = '#FFFFFF', default: str = '#FFFFFF') -> "UIColor": return cls.parse(raw, default)
    @classmethod
    def parse(cls, raw: object = '#FFFFFF', default: str = '#FFFFFF') -> "UIColor":
        text = str(raw if raw is not None else default).strip() or str(default)
        try:
            if text.startswith('#'):
                v=text[1:].strip()
                if len(v)==3: v=''.join(ch*2 for ch in v)
                if len(v)==6: return cls(int(v[0:2],16), int(v[2:4],16), int(v[4:6],16), Alpha(1.0))
                if len(v)==8: return cls(int(v[0:2],16), int(v[2:4],16), int(v[4:6],16), Alpha.parse(int(v[6:8],16),255))
            m=re.match(r'rgba?\(([^)]+)\)', text, re.I)
            if m:
                parts=[p.strip() for p in m.group(1).split(',')]
                r,g,b=[int(float(parts[i])) for i in range(3)]; a=Alpha.parse(parts[3],1.0) if len(parts)>3 else Alpha(1.0)
                return cls(r,g,b,a)
        except Exception: pass
        if text != default: return cls.parse(default, '#FFFFFF')
        return cls(255,255,255,Alpha(1.0))
    @property
    def a(self) -> Alpha: return self.alpha
    def with_alpha(self, alpha: float | Alpha) -> "UIColor": return UIColor(self.r,self.g,self.b,alpha if isinstance(alpha,Alpha) else Alpha.parse(alpha,self.alpha.value))
    def blend(self, other: "UIColor", amount: float = 0.5) -> "UIColor":
        t=max(0.0,min(1.0,float(amount)))
        return UIColor(int(self.r+(other.r-self.r)*t), int(self.g+(other.g-self.g)*t), int(self.b+(other.b-self.b)*t), Alpha(self.alpha.value+(other.alpha.value-self.alpha.value)*t))
    def to_qcolor(self):
        if QColor is None: return None
        return QColor(self.r,self.g,self.b,self.alpha.to_byte())
    qcolor=to_qcolor
    def to_css(self)->str: return f"rgba({self.r},{self.g},{self.b},{self.alpha.value:.3f})"
    def css(self)->str: return self.to_css()
    def hex(self)->str: return f"#{self.r:02X}{self.g:02X}{self.b:02X}"
    def __str__(self)->str: return self.to_css()
