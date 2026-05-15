from __future__ import annotations
from enum import IntEnum, StrEnum
class ToolMode(IntEnum):
    NONE=0; SELECT=1; BLADE=2; FOCUS=3; TIME_SELECTION=4; RANGE=5; SLIP=6; SLIDE=7; HAND=8; ZOOM=9; FILTER_GRADIENT=10; REPAIR=11; ANALYZE_RANGE=12
    @classmethod
    def from_id(cls, tool_id: str)->"ToolMode": return _TOOL_ID_TO_MODE.get(str(tool_id), cls.NONE)
class TOOL_ID(StrEnum):
    SELECT='select'; BLADE='blade'; FOCUS='focus'; TIME_SELECTION='time_selection'; RANGE='range'; SLIP='slip'; SLIDE='slide'; HAND='hand'; ZOOM='zoom'; FILTER_GRADIENT='filter_gradient'; REPAIR='repair'; ANALYZE_RANGE='analyze_range'; EXPORT='export'; SAVE_PROJECT='save_project'; OPEN='open'; FULLSCREEN='fullscreen'; LINK='link'; LOCK='lock'
_TOOL_ID_TO_MODE={'select':ToolMode.SELECT,'blade':ToolMode.BLADE,'focus':ToolMode.FOCUS,'time_selection':ToolMode.TIME_SELECTION,'range':ToolMode.RANGE,'slip':ToolMode.SLIP,'slide':ToolMode.SLIDE,'hand':ToolMode.HAND,'zoom':ToolMode.ZOOM,'filter_gradient':ToolMode.FILTER_GRADIENT,'repair':ToolMode.REPAIR,'analyze_range':ToolMode.ANALYZE_RANGE}
TOOL_ID_ORDER=[TOOL_ID.SELECT,TOOL_ID.BLADE,TOOL_ID.FOCUS,TOOL_ID.TIME_SELECTION,TOOL_ID.RANGE,TOOL_ID.SLIP,TOOL_ID.SLIDE,TOOL_ID.HAND,TOOL_ID.ZOOM,TOOL_ID.FILTER_GRADIENT,TOOL_ID.REPAIR,TOOL_ID.ANALYZE_RANGE,TOOL_ID.EXPORT,TOOL_ID.SAVE_PROJECT,TOOL_ID.OPEN,TOOL_ID.FULLSCREEN,TOOL_ID.LINK,TOOL_ID.LOCK]
TOOL_DESCRIPTIONS={ToolMode.SELECT:('Select','Click and drag to select or move clips'),ToolMode.BLADE:('Blade','Cut clips at the cursor position'),ToolMode.FOCUS:('Focus','Snap focus to the active range or clip'),ToolMode.TIME_SELECTION:('Time Selection','Drag to select a time range'),ToolMode.RANGE:('Range','Resize clip or selection handles'),ToolMode.SLIP:('Slip','Slip clip contents inside existing handles'),ToolMode.SLIDE:('Slide','Slide clip position while preserving duration'),ToolMode.HAND:('Hand','Pan the workspace'),ToolMode.ZOOM:('Zoom','Zoom in or out'),ToolMode.FILTER_GRADIENT:('Filter Gradient','Apply a filter gradient'),ToolMode.REPAIR:('Repair','Repair or heal a selected region'),ToolMode.ANALYZE_RANGE:('Analyze Range','Analyze the selected range')}
