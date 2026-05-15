from __future__ import annotations
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET
from classes.UIColor import UIColor
from classes.UIFont import UIFont
from classes.Shadow import Shadow
@dataclass
class ToolTipStyle:
    alpha: float=.96; background_color: UIColor=field(default_factory=lambda: UIColor.parse('rgba(12,20,34,0.96)')); border_color: UIColor=field(default_factory=lambda: UIColor.parse('#69FF00')); title_font: UIFont=field(default_factory=lambda: UIFont(size=10,weight=700,color=UIColor.parse('#FFFFFF'))); font: UIFont=field(default_factory=lambda: UIFont(size=9,weight=500,color=UIColor.parse('#CFE8D0'))); padding: int=10; origin: str='below'; depth: int=1000; radius: int=7; drop_shadow: Shadow=field(default_factory=lambda: Shadow(color='#000000',opacity=.60,distance=4,size=14)); show_delay_ms: int=600; hide_delay_ms: int=3000
    @classmethod
    def from_xml(cls,node:ET.Element|None,theme=None)->'ToolTipStyle':
        if node is None: return cls()
        def child(name,default):
            found=node.find(name)
            if found is not None and found.text and found.text.strip(): return found.text.strip()
            return str(node.get(name,default))
        return cls(alpha=float(child('alpha',.96)), background_color=UIColor.parse(child('background_color',child('bg_color','rgba(12,20,34,0.96)'))), border_color=UIColor.parse(child('border_color','#69FF00')), title_font=UIFont.from_xml(node.find('title_font'),'#FFFFFF'), font=UIFont.from_xml(node.find('font'),'#CFE8D0'), padding=int(float(child('padding',child('padding_h',10)))), origin=child('origin','below'), depth=int(float(child('depth',1000))), radius=int(float(child('radius',7))), drop_shadow=Shadow.from_xml(node.find('drop_shadow') or node.find('shadow')), show_delay_ms=int(float(child('show_delay_ms', child('showDelayMs',600)))), hide_delay_ms=int(float(child('hide_delay_ms',child('hideDelayMs',3000)))))
