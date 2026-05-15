from __future__ import annotations
from pathlib import Path
from classes.Event import Event
from classes.Workspace import ButtonOrder, PanelState, Workspace
try:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu
    QT_AVAILABLE=True
except Exception:
    QAction=QMenu=object; QT_AVAILABLE=False
class LayoutController:
    def __init__(self, workspace_name: str='default', root: Path|str='workspaces') -> None:
        self.workspace_name=workspace_name; self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True); self.panels={}; self.panel_titles={}; self.toolbar_order=[]; self.onPanelChange=Event('LayoutController.panel'); self.onUIUpdate=Event('LayoutController.ui')
    def registerPanel(self, panel_id: str, panel, title: str|None=None):
        self.panels[str(panel_id)]=panel; self.panel_titles[str(panel_id)]=title or str(panel_id).replace('_',' ').title()
        if hasattr(panel,'setTitle'): panel.setTitle(self.panel_titles[str(panel_id)])
        if hasattr(panel,'onPanelChange'): panel.onPanelChange.connect(lambda *a, pid=str(panel_id): self.panelChanged(pid,*a))
        return panel
    def panelChanged(self,panel_id,*args): self.onPanelChange.emit(panel_id,*args); self.saveAsXML()
    def buildLayoutMenu(self,parent=None):
        if not QT_AVAILABLE: return None
        menu=QMenu('Layout', parent)
        for pid,panel in self.panels.items():
            action=menu.addAction(self.panel_titles.get(pid,pid)); action.setCheckable(True); action.setChecked(bool(panel.isVisible()) if hasattr(panel,'isVisible') else True); action.triggered.connect(lambda checked, p=panel: p.restore() if checked and hasattr(p,'restore') else (p.hidePanel() if hasattr(p,'hidePanel') else None))
        return menu
    def saveAsXML(self,path: Path|None=None)->Path:
        ws=Workspace(self.workspace_name); ws.button_order=ButtonOrder(list(self.toolbar_order))
        for pid,panel in self.panels.items():
            st=panel.state() if hasattr(panel,'state') else {'id':pid}; ws.panels[pid]=PanelState(id=pid,title=st.get('title',self.panel_titles.get(pid,pid)),visible=bool(st.get('visible',True)),minimized=bool(st.get('minimized',False)),dock=str(st.get('dock','grid')),x=int(st.get('x',0)),y=int(st.get('y',0)),w=int(st.get('w',360)),h=int(st.get('h',240)))
        target=path or (self.root/f'{self.workspace_name}.xml'); ws.save(target); return target
