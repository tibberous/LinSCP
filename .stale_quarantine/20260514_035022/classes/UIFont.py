from __future__ import annotations
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET
from classes.UIColor import Alpha, UIColor
try:
    from PySide6.QtGui import QFont
except Exception:
    QFont = None  # type: ignore
@dataclass(frozen=True)
class UIFont:
    face: str = 'Segoe UI'; size: int = 10; color: UIColor = field(default_factory=lambda: UIColor.parse('#FFFFFF')); alpha: Alpha = Alpha(1.0); weight: int = 600; italic: bool = False; letter_spacing: float = 0.0
    @property
    def family(self)->str: return self.face
    @classmethod
    def from_xml(cls, node: ET.Element | None, default_color: str = '#FFFFFF') -> "UIFont":
        if node is None: return cls(color=UIColor.parse(default_color))
        def child(name, default):
            found=node.find(name)
            if found is not None and found.text and found.text.strip(): return found.text.strip()
            return str(node.get(name, default))
        return cls(face=child('face', child('family','Segoe UI')), size=int(float(child('size',10))), color=UIColor.parse(child('color',default_color),default_color), alpha=Alpha.parse(child('alpha',1.0)), weight=int(float(child('weight',600))), italic=child('italic','false').lower() in {'1','true','yes','on'}, letter_spacing=float(child('letter_spacing', child('letterSpacing',0.0))))
    def to_qfont(self):
        if QFont is None: return None
        font=QFont(self.face,int(self.size))
        try: font.setWeight(int(self.weight))
        except Exception: pass
        try: font.setItalic(bool(self.italic))
        except Exception: pass
        try: font.setLetterSpacing(QFont.AbsoluteSpacing,float(self.letter_spacing))
        except Exception: pass
        return font
    qfont=to_qfont
    def to_css_style(self)->str: return f"font-family:{self.face};font-size:{self.size}px;font-weight:{self.weight};color:{self.color.with_alpha(self.alpha.value).css()};"
    def css(self)->str: return self.to_css_style()
