from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import xml.etree.ElementTree as ET
from classes.XMLFile import XMLFile
@dataclass
class PanelState:
    id: str; title: str=''; visible: bool=True; minimized: bool=False; dock: str='grid'; x: int=0; y: int=0; w: int=360; h: int=240
@dataclass
class ButtonOrder:
    ids: list[str]=field(default_factory=list)
@dataclass
class SliderState:
    id: str; visible: bool=True; value: int=0
@dataclass
class Workspace:
    name: str='default'; panels: dict[str,PanelState]=field(default_factory=dict); button_order: ButtonOrder=field(default_factory=ButtonOrder); sliders: dict[str,SliderState]=field(default_factory=dict)
    def to_xml(self)->ET.Element:
        root=ET.Element('workspace', {'name':self.name,'version':'2'}); ET.SubElement(root,'toolbar', {'order':','.join(self.button_order.ids)}); panels=ET.SubElement(root,'panels')
        for p in self.panels.values(): ET.SubElement(panels,'panel',{k:str(v) for k,v in p.__dict__.items()})
        sliders=ET.SubElement(root,'sliders')
        for s in self.sliders.values(): ET.SubElement(sliders,'slider',{k:str(v) for k,v in s.__dict__.items()})
        return root
    def save(self,path:Path)->Path: XMLFile(path).writeElement(self.to_xml()); return path
