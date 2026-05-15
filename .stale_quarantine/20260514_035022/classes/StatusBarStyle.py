from __future__ import annotations
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET
from classes.UIColor import UIColor
from classes.UIFont import UIFont
@dataclass
class StatusBarStyle:
    height: int=26; color: UIColor=field(default_factory=lambda: UIColor.parse('rgba(17,17,24,0.92)')); bg_color: UIColor=field(default_factory=lambda: UIColor.parse('rgba(17,17,24,0.92)')); bevel_dark: UIColor=field(default_factory=lambda: UIColor.parse('rgba(0,0,0,0.45)')); bevel_light: UIColor=field(default_factory=lambda: UIColor.parse('rgba(255,255,255,0.22)')); separator_color: UIColor=field(default_factory=lambda: UIColor.parse('rgba(255,255,255,0.18)')); font: UIFont=field(default_factory=lambda: UIFont(size=9,weight=500,color=UIColor.parse('#AAAAAA'))); accent_font: UIFont=field(default_factory=lambda: UIFont(size=9,weight=700,color=UIColor.parse('#FFFFFF'))); icon_color: UIColor=field(default_factory=lambda: UIColor.parse('#AAAAAA'))
    @classmethod
    def from_xml(cls,node:ET.Element|None,theme=None)->'StatusBarStyle':
        if node is None: return cls()
        def child(name,default):
            found=node.find(name)
            if found is not None and found.text and found.text.strip(): return found.text.strip()
            return str(node.get(name,default))
        bg=UIColor.parse(child('bg_color',child('color',child('background','rgba(17,17,24,0.92)'))))
        return cls(height=int(float(child('height',26))), color=bg, bg_color=bg, bevel_dark=UIColor.parse(child('bevel_dark',child('bevelDark','rgba(0,0,0,0.45)'))), bevel_light=UIColor.parse(child('bevel_light',child('bevelLight','rgba(255,255,255,0.22)'))), separator_color=UIColor.parse(child('separator_color','rgba(255,255,255,0.18)')), font=UIFont.from_xml(node.find('font'),'#AAAAAA'), accent_font=UIFont.from_xml(node.find('accent_font'),'#FFFFFF'), icon_color=UIColor.parse(child('icon_color','#AAAAAA')))
