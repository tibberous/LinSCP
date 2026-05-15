from __future__ import annotations
from pathlib import Path
import xml.etree.ElementTree as ET
try:
    from File import File as BaseFile
except Exception:
    class BaseFile:
        def __init__(self,path): self.path=Path(path)
        def writeText(self,text:str): self.path.parent.mkdir(parents=True,exist_ok=True); return self.path.write_text(text,encoding='utf-8')
        def readText(self)->str: return self.path.read_text(encoding='utf-8',errors='replace')
class XMLFile(BaseFile):
    def readElement(self)->ET.Element: return ET.fromstring(self.readText())
    def writeElement(self, element: ET.Element)->Path:
        self.writeText(ET.tostring(element,encoding='unicode'))
        return Path(getattr(self,'path',''))
