from __future__ import annotations

"""Public XML theme API for CutiePy.

The implementation lives in classes._ui_system so the active UI and external
handbook-style imports share one source of truth.
"""

from ._ui_system import (
    Alpha,
    ButtonStateStyle,
    ShadowSpec as Shadow,
    StatusBarStyle,
    Theme,
    ThemeRegistry,
    ThemeSpec,
    ToolTipStyle,
    UIColor,
    UIFont,
)

Themes = ThemeRegistry

__all__ = [
    "Alpha",
    "UIColor",
    "UIFont",
    "Shadow",
    "ButtonStateStyle",
    "ToolTipStyle",
    "StatusBarStyle",
    "Theme",
    "ThemeSpec",
    "ThemeRegistry",
    "Themes",
]
