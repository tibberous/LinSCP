#!/usr/bin/env python3
from __future__ import annotations

import base64
import datetime as _dt
import json
import math
import os
import shutil
import subprocess
import tempfile
import sys
import traceback
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    from ._exception_recording import recordException
except Exception:  # pragma: no cover - fallback must work before package init
    def recordException(context: str, error: object = None, **kwargs: object) -> int:
        try:
            print(f"[WARN:recordException-unavailable] {context}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        except Exception:
            pass
        return 0

try:
    from PySide6.QtCore import Qt, QSize, QRect, QPoint, QTimer, Signal, QObject, QEvent, QPropertyAnimation, QEasingCurve
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QAction, QCursor
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (
        QApplication,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QMenu,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QSlider,
        QTextEdit,
        QToolButton,
        QVBoxLayout,
        QWidget,
        QGraphicsDropShadowEffect,
    )
    QT_AVAILABLE = True
except Exception as _qt_import_error:  # pragma: no cover - compile/headless fallback
    QT_AVAILABLE = False
    Qt = QSize = QRect = QPoint = QTimer = Signal = QObject = QEvent = QPropertyAnimation = QEasingCurve = object  # type: ignore
    QColor = QFont = QIcon = QPainter = QPixmap = QAction = QCursor = object  # type: ignore
    QSvgRenderer = object  # type: ignore
    QApplication = QFrame = QGridLayout = QHBoxLayout = QLabel = QMainWindow = QMenu = QPushButton = QScrollArea = QSizePolicy = QSlider = QTextEdit = QToolButton = QVBoxLayout = QWidget = QGraphicsDropShadowEffect = object  # type: ignore

REPO_ROOT = Path(__file__).resolve().parents[1]
THEME_ROOT = REPO_ROOT / "assets" / "themes"
ICON_ROOT = REPO_ROOT / "assets" / "icons"
WORKSPACE_ROOT = REPO_ROOT / "workspaces"
PROJECT_WORKSPACE_ROOT = REPO_ROOT / "projectworkspace"
LEGACY_ROOT = REPO_ROOT / "legacy"

# Handbook 0890 implementation modules. Imported under explicit aliases so the
# older internal compatibility classes remain available for legacy callers.
try:
    from classes.Toolbar import Toolbar as HandbookToolbar
    from classes.StatusBar import StatusBar as HandbookStatusBar
    from classes.GlassPanel import GlassPanel as HandbookGlassPanel, GlassMode as HandbookGlassMode
    from classes.LayoutController import LayoutController as HandbookLayoutController
    from classes.ToolIDs import TOOL_DESCRIPTIONS as HANDBOOK_TOOL_DESCRIPTIONS, ToolMode as HandbookToolMode
except Exception as _handbook_ui_import_error:
    HandbookToolbar = HandbookStatusBar = HandbookGlassPanel = HandbookGlassMode = HandbookLayoutController = HandbookToolMode = None
    HANDBOOK_TOOL_DESCRIPTIONS = {}
    try:
        recordException("classes/_ui_system.py:handbook-ui-imports", _handbook_ui_import_error, handled=True)
    except Exception:
        pass

try:
    from File import File as CanonicalFile
except Exception:
    CanonicalFile = None

class XMLFile:
    """XML persistence wrapper for workspace/theme state.

    This intentionally mirrors the handbook instruction: XMLFile is a class and
    it uses the project File class when available so writes get the same
    MD5/readback/error behavior as the rest of CutiePy.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def writeElement(self, element: ET.Element) -> Path:  # noqa: N802
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = ET.tostring(element, encoding="unicode")
        if CanonicalFile is not None:
            try:
                CanonicalFile(self.path).writeText(text)
                return self.path
            except Exception as error:
                recordException("classes/_ui_system.py:XMLFile.writeElement.File", error, handled=True)
        self.path.write_text(text, encoding="utf-8")
        return self.path

    def readElement(self) -> ET.Element:  # noqa: N802
        if CanonicalFile is not None:
            text = CanonicalFile(self.path).readText()
        else:
            text = self.path.read_text(encoding="utf-8", errors="replace")
        return ET.fromstring(text)


class Event:
    """Tiny explicit event class for the UI controllers.

    The log asked for Event to be a real class instead of ad-hoc callback lists.
    This is deliberately small: widgets can subscribe, controllers can emit, and
    exceptions are routed to the project recorder instead of being swallowed.
    """

    def __init__(self, name: str = "event") -> None:
        self.name = str(name or "event")
        self._handlers: list[Callable[..., Any]] = []

    def connect(self, handler: Callable[..., Any]) -> "Event":
        if callable(handler) and handler not in self._handlers:
            self._handlers.append(handler)
        return self

    def disconnect(self, handler: Callable[..., Any]) -> "Event":
        try:
            self._handlers.remove(handler)
        except ValueError:
            pass
        return self

    def emit(self, *args: Any, **kwargs: Any) -> list[Any]:
        results: list[Any] = []
        for handler in list(self._handlers):
            try:
                results.append(handler(*args, **kwargs))
            except Exception as error:
                recordException(f"classes/_ui_system.py:Event:{self.name}", error, handled=True)
        return results


@dataclass
class Alpha:
    value: float = 1.0

    @classmethod
    def parse(cls, raw: object, default: float = 1.0) -> "Alpha":
        try:
            text = str(raw if raw is not None else "").strip()
            if text.endswith("%"):
                return cls(max(0.0, min(1.0, float(text[:-1]) / 100.0)))
            value = float(text) if text else float(default)
            if value > 1.0:
                value = value / 255.0
            return cls(max(0.0, min(1.0, value)))
        except Exception:
            return cls(max(0.0, min(1.0, float(default))))

    def as_byte(self) -> int:
        return int(max(0, min(255, round(self.value * 255))))


@dataclass
class UIColor:
    r: int = 255
    g: int = 255
    b: int = 255
    a: Alpha = field(default_factory=lambda: Alpha(1.0))

    @classmethod
    def parse(cls, raw: object, default: str = "#FFFFFF") -> "UIColor":
        text = str(raw if raw is not None else default).strip() or default
        try:
            if text.startswith("#"):
                value = text[1:]
                if len(value) == 3:
                    value = "".join(ch * 2 for ch in value)
                if len(value) == 6:
                    return cls(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), Alpha(1.0))
                if len(value) == 8:
                    return cls(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), Alpha.parse(int(value[6:8], 16), 255))
            if text.lower().startswith("rgba"):
                inside = text[text.find("(") + 1:text.rfind(")")]
                parts = [p.strip() for p in inside.split(",")]
                if len(parts) >= 4:
                    return cls(int(float(parts[0])), int(float(parts[1])), int(float(parts[2])), Alpha.parse(parts[3], 1.0))
            if text.lower().startswith("rgb"):
                inside = text[text.find("(") + 1:text.rfind(")")]
                parts = [p.strip() for p in inside.split(",")]
                if len(parts) >= 3:
                    return cls(int(float(parts[0])), int(float(parts[1])), int(float(parts[2])), Alpha(1.0))
        except Exception as error:
            recordException("classes/_ui_system.py:UIColor.parse", error, handled=True)
        return cls.parse(default, "#FFFFFF") if text != default else cls(255, 255, 255, Alpha(1.0))

    def qcolor(self) -> Any:
        if not QT_AVAILABLE:
            return None
        return QColor(self.r, self.g, self.b, self.a.as_byte())

    def css(self) -> str:
        return f"rgba({self.r},{self.g},{self.b},{self.a.value:.3f})"

    def hex(self) -> str:
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}"


@dataclass
class UIFont:
    family: str = "Segoe UI"
    size: int = 10
    weight: int = 600
    color: UIColor = field(default_factory=lambda: UIColor.parse("#111827"))

    @classmethod
    def from_xml(cls, node: ET.Element | None, default_color: str = "#111827") -> "UIFont":
        if node is None:
            return cls(color=UIColor.parse(default_color))
        return cls(
            family=node.get("family", "Segoe UI"),
            size=int(float(node.get("size", "10") or 10)),
            weight=int(float(node.get("weight", "600") or 600)),
            color=UIColor.parse(node.get("color", default_color), default_color),
        )

    def qfont(self) -> Any:
        if not QT_AVAILABLE:
            return None
        font = QFont(self.family, int(self.size))
        try:
            font.setWeight(int(self.weight))
        except Exception:
            pass
        return font

    def css(self) -> str:
        return f"font-family:{self.family};font-size:{self.size}px;font-weight:{self.weight};color:{self.color.css()};"


@dataclass
class ShadowSpec:
    """Photoshop-style shadow/glow descriptor for XML themes.

    Supports both the early CutiePy XML attribute style:
        <shadow color="rgba(...)" blur="28" x="0" y="8" />

    and the handbook style:
        <shadow name="drop_shadow"><color>#000</color><opacity>0.75</opacity>...</shadow>

    The handbook treats angle as the *light source* direction, so the rendered
    shadow falls in the opposite direction (angle + 180 degrees), with a Qt
    Y-axis flip.
    """
    color: UIColor = field(default_factory=lambda: UIColor.parse("rgba(0,0,0,0.35)"))
    depth: int = 10
    blur: int = 28
    opacity: float = 0.35
    spread: int = 8
    x: int = 0
    y: int = 8
    strength: float = 0.36
    angle: int = 120
    distance: int = 5
    size: int = 28
    enabled: bool = True
    name: str = "drop_shadow"

    @staticmethod
    def _child_text(node: ET.Element | None, tag: str, default: object) -> str:
        if node is None:
            return str(default)
        child = node.find(tag)
        if child is not None and child.text is not None and str(child.text).strip():
            return str(child.text).strip()
        raw = node.get(tag)
        return str(raw if raw is not None else default)

    @staticmethod
    def _float_value(value: object, default: float) -> float:
        try:
            text = str(value if value is not None else "").strip()
            if text.endswith("%"):
                return float(text[:-1]) / 100.0
            number = float(text) if text else float(default)
            # Handbook snippets sometimes describe opacity as 75 instead of 0.75.
            if number > 1.0:
                number = number / 100.0
            return max(0.0, min(1.0, number))
        except Exception:
            return max(0.0, min(1.0, float(default)))

    @staticmethod
    def _int_value(value: object, default: int) -> int:
        try:
            return int(float(str(value if value is not None else default).strip() or default))
        except Exception:
            return int(default)

    @classmethod
    def from_xml(cls, node: ET.Element | None) -> "ShadowSpec":
        if node is None:
            return cls()
        color_text = cls._child_text(node, "color", node.get("color", "rgba(0,0,0,0.35)"))
        opacity = cls._float_value(cls._child_text(node, "opacity", node.get("opacity", "0.35")), 0.35)
        angle = cls._int_value(cls._child_text(node, "angle", node.get("angle", "120")), 120)
        distance = cls._int_value(cls._child_text(node, "distance", node.get("distance", "5")), 5)
        spread = cls._int_value(cls._child_text(node, "spread", node.get("spread", "8")), 8)
        size = cls._int_value(cls._child_text(node, "size", node.get("size", node.get("blur", "28"))), 28)
        enabled_text = cls._child_text(node, "enabled", node.get("enabled", "true")).strip().lower()
        x_text = node.get("x")
        y_text = node.get("y")
        if x_text is None or y_text is None:
            x, y = cls.offsets_for(angle, distance)
        else:
            x = cls._int_value(x_text, 0)
            y = cls._int_value(y_text, 8)
        return cls(
            color=UIColor.parse(color_text, "rgba(0,0,0,0.35)"),
            depth=cls._int_value(node.get("depth", distance), distance),
            blur=cls._int_value(node.get("blur", size), size),
            opacity=opacity,
            spread=spread,
            x=x,
            y=y,
            strength=cls._float_value(node.get("strength", opacity), opacity),
            angle=angle,
            distance=distance,
            size=size,
            enabled=enabled_text not in {"0", "false", "no", "off", "disabled"},
            name=str(node.get("name", "drop_shadow") or "drop_shadow"),
        )

    @staticmethod
    def offsets_for(angle: int = 120, distance: int = 5) -> tuple[int, int]:
        shadow_angle = math.radians(float(angle) + 180.0)
        return int(round(float(distance) * math.cos(shadow_angle))), int(round(-float(distance) * math.sin(shadow_angle)))

    @property
    def offset_x(self) -> int:
        return int(self.x)

    @property
    def offset_y(self) -> int:
        return int(self.y)

    def apply(self, widget: Any) -> None:
        if not QT_AVAILABLE or widget is None or not self.enabled:
            return
        try:
            effect = QGraphicsDropShadowEffect(widget)
            effect.setBlurRadius(float(self.size or self.blur))
            effect.setOffset(float(self.x), float(self.y))
            color = self.color.qcolor()
            color.setAlpha(int(max(0, min(255, round(self.opacity * 255)))))
            effect.setColor(color)
            widget.setGraphicsEffect(effect)
        except Exception as error:
            recordException("classes/_ui_system.py:ShadowSpec.apply", error, handled=True)

    def paint_inner_glow(self, painter: Any, rect: Any, corner_radius: float = 8.0) -> None:
        """Paint an inner-glow ring for handbook widgets that receive ThemeSpec shadows.

        GlassPanel uses theme.shadows["inner_glow"].  In the public class-based
        theme layer that object can be either classes.Shadow.Shadow or this
        internal ShadowSpec.  Keep the method here too so paintEvent never raises
        just because the theme came from the XML compatibility parser.
        """
        if not QT_AVAILABLE or painter is None or not self.enabled:
            return
        try:
            from PySide6.QtCore import QRectF as _QRectF
            from PySide6.QtGui import QColor as _QColor, QPainter as _QPainter, QPainterPath as _QPainterPath, QRadialGradient as _QRadialGradient
            glow = self.color.qcolor() if hasattr(self.color, "qcolor") else _QColor(str(self.color))
            glow.setAlpha(int(max(0, min(255, round(float(self.opacity) * 255)))))
            transparent = _QColor(glow)
            transparent.setAlpha(0)
            grad = _QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.6)
            grad.setColorAt(0.0, transparent)
            grad.setColorAt(0.62, transparent)
            grad.setColorAt(1.0, glow)
            path = _QPainterPath()
            path.addRoundedRect(_QRectF(rect), float(corner_radius), float(corner_radius))
            painter.save()
            painter.setClipPath(path)
            try:
                painter.setCompositionMode(_QPainter.CompositionMode_Screen)
            except Exception:
                pass
            painter.fillRect(rect, grad)
            painter.restore()
        except Exception as error:
            recordException("classes/_ui_system.py:ShadowSpec.paint_inner_glow", error, handled=True)

    def as_xml(self, name: str | None = None) -> ET.Element:
        node = ET.Element("shadow", {"name": str(name or self.name or "drop_shadow")})
        for tag, value in (
            ("color", self.color.hex()),
            ("opacity", f"{self.opacity:.3f}"),
            ("angle", str(self.angle)),
            ("distance", str(self.distance)),
            ("spread", str(self.spread)),
            ("size", str(self.size or self.blur)),
            ("enabled", "true" if self.enabled else "false"),
        ):
            child = ET.SubElement(node, tag)
            child.text = value
        return node


@dataclass
class ButtonStateStyle:
    icon: UIColor = field(default_factory=lambda: UIColor.parse("#69FF00"))
    icon_alpha: float = 1.0
    glow: UIColor = field(default_factory=lambda: UIColor.parse("#69FF00"))
    glow_radius: int = 0
    bevel: bool = False
    drop_shadow: bool = False
    shell: str = ""

    @classmethod
    def from_xml(cls, node: ET.Element | None, fallback_icon: str = "#69FF00") -> "ButtonStateStyle":
        if node is None:
            return cls(icon=UIColor.parse(fallback_icon), glow=UIColor.parse(fallback_icon))
        return cls(
            icon=UIColor.parse(node.get("icon", fallback_icon), fallback_icon),
            icon_alpha=float(node.get("iconAlpha", node.get("alpha", "1.0")) or 1.0),
            glow=UIColor.parse(node.get("glow", fallback_icon), fallback_icon),
            glow_radius=int(float(node.get("glowRadius", "0") or 0)),
            bevel=str(node.get("bevel", "false")).lower() in {"1", "true", "yes", "on"},
            drop_shadow=str(node.get("dropShadow", "false")).lower() in {"1", "true", "yes", "on"},
            shell=str(node.get("shell", "") or ""),
        )


@dataclass
class ToolTipStyle:
    bg_color: UIColor = field(default_factory=lambda: UIColor.parse("rgba(12,20,34,0.95)"))
    border_color: UIColor = field(default_factory=lambda: UIColor.parse("#69FF00"))
    title_color: UIColor = field(default_factory=lambda: UIColor.parse("#FFFFFF"))
    desc_color: UIColor = field(default_factory=lambda: UIColor.parse("#AAAAAA"))
    font: UIFont = field(default_factory=lambda: UIFont(size=10, weight=500, color=UIColor.parse("#FFFFFF")))
    shadow: ShadowSpec = field(default_factory=lambda: ShadowSpec(name="tooltip_shadow", opacity=0.55, distance=4, size=12))
    padding_h: int = 12
    padding_v: int = 8
    radius: int = 7
    max_width: int = 280
    origin: str = "below"
    depth: int = 1000
    show_delay_ms: int = 600
    hide_delay_ms: int = 3000

    @classmethod
    def from_xml(cls, node: ET.Element | None, theme: Any = None) -> "ToolTipStyle":
        if node is None:
            accent = getattr(theme, "accent", UIColor.parse("#69FF00")) if theme is not None else UIColor.parse("#69FF00")
            text = getattr(theme, "text", UIColor.parse("#FFFFFF")) if theme is not None else UIColor.parse("#FFFFFF")
            return cls(border_color=accent if isinstance(accent, UIColor) else UIColor.parse(accent), font=UIFont(color=text if isinstance(text, UIColor) else UIColor.parse(text)))
        def child(name: str, default: object) -> str:
            found = node.find(name)
            if found is not None and found.text is not None and str(found.text).strip():
                return str(found.text).strip()
            raw = node.get(name)
            return str(raw if raw is not None else default)
        return cls(
            bg_color=UIColor.parse(child("bg_color", child("background", "rgba(12,20,34,0.95)"))),
            border_color=UIColor.parse(child("border_color", child("border", "#69FF00"))),
            title_color=UIColor.parse(child("title_color", "#FFFFFF")),
            desc_color=UIColor.parse(child("desc_color", "#AAAAAA")),
            font=UIFont.from_xml(node.find("font"), child("desc_color", "#FFFFFF")),
            shadow=ShadowSpec.from_xml(node.find("shadow")),
            padding_h=ShadowSpec._int_value(child("padding_h", 12), 12),
            padding_v=ShadowSpec._int_value(child("padding_v", 8), 8),
            radius=ShadowSpec._int_value(child("radius", 7), 7),
            max_width=ShadowSpec._int_value(child("max_width", 280), 280),
            origin=child("origin", "below"),
            depth=ShadowSpec._int_value(child("depth", 1000), 1000),
            show_delay_ms=ShadowSpec._int_value(child("show_delay_ms", child("showDelayMs", 600)), 600),
            hide_delay_ms=ShadowSpec._int_value(child("hide_delay_ms", child("hideDelayMs", 3000)), 3000),
        )


@dataclass
class StatusBarStyle:
    height: int = 26
    bg_color: UIColor = field(default_factory=lambda: UIColor.parse("rgba(17,17,24,0.92)"))
    bevel_dark: UIColor = field(default_factory=lambda: UIColor.parse("rgba(0,0,0,0.45)"))
    bevel_light: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.35)"))
    separator_color: UIColor = field(default_factory=lambda: UIColor.parse("rgba(80,80,80,0.70)"))
    icon_color: UIColor = field(default_factory=lambda: UIColor.parse("#AAAAAA"))
    name_color: UIColor = field(default_factory=lambda: UIColor.parse("#FFFFFF"))
    desc_color: UIColor = field(default_factory=lambda: UIColor.parse("#888888"))
    font: UIFont = field(default_factory=lambda: UIFont(size=10, weight=600, color=UIColor.parse("#FFFFFF")))
    accent_font: UIFont = field(default_factory=lambda: UIFont(size=10, weight=700, color=UIColor.parse("#FFFFFF")))

    @classmethod
    def from_xml(cls, node: ET.Element | None, theme: Any = None) -> "StatusBarStyle":
        if node is None:
            return cls()
        def child(name: str, default: object) -> str:
            found = node.find(name)
            if found is not None and found.text is not None and str(found.text).strip():
                return str(found.text).strip()
            raw = node.get(name)
            return str(raw if raw is not None else default)
        font = UIFont.from_xml(node.find("font"), child("name_color", "#FFFFFF"))
        return cls(
            height=ShadowSpec._int_value(child("height", 26), 26),
            bg_color=UIColor.parse(child("bg_color", child("background", child("statusbar", "rgba(17,17,24,0.92)")))),
            bevel_dark=UIColor.parse(child("bevel_dark", child("bevelDark", "rgba(0,0,0,0.45)"))),
            bevel_light=UIColor.parse(child("bevel_light", child("bevelLight", "rgba(255,255,255,0.35)"))),
            separator_color=UIColor.parse(child("separator_color", "rgba(80,80,80,0.70)")),
            icon_color=UIColor.parse(child("icon_color", "#AAAAAA")),
            name_color=UIColor.parse(child("name_color", font.color.hex())),
            desc_color=UIColor.parse(child("desc_color", "#888888")),
            font=font,
            accent_font=UIFont.from_xml(node.find("accent_font"), child("name_color", "#FFFFFF")),
        )


@dataclass
class ThemeSpec:
    key: str = "cutiepy_gold_glass"
    display_name: str = "CutiePy Gold Glass"
    background: UIColor = field(default_factory=lambda: UIColor.parse("#F3D600"))
    background_gradient: str = "#FFF36A,#FFE300,#DDB800"
    panel: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.88)"))
    panel_border: UIColor = field(default_factory=lambda: UIColor.parse("#E0C43B"))
    panel_radius: int = 14
    panel_shadow: ShadowSpec = field(default_factory=ShadowSpec)
    toolbar_bg: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.26)"))
    toolbar_border: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.45)"))
    status_bg: UIColor = field(default_factory=lambda: UIColor.parse("rgba(70,70,70,0.66)"))
    status_bevel_light: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.42)"))
    status_bevel_dark: UIColor = field(default_factory=lambda: UIColor.parse("rgba(0,0,0,0.45)"))
    text: UIColor = field(default_factory=lambda: UIColor.parse("#111827"))
    muted: UIColor = field(default_factory=lambda: UIColor.parse("#64748B"))
    accent: UIColor = field(default_factory=lambda: UIColor.parse("#0B63CE"))
    font: UIFont = field(default_factory=UIFont)
    status_font: UIFont = field(default_factory=lambda: UIFont(size=10, weight=600, color=UIColor.parse("#FFFFFF")))
    tooltip_font: UIFont = field(default_factory=lambda: UIFont(size=10, weight=500, color=UIColor.parse("#FFFFFF")))
    button_normal: ButtonStateStyle = field(default_factory=lambda: ButtonStateStyle(icon=UIColor.parse("#0B63CE"), icon_alpha=0.72, glow=UIColor.parse("#0B63CE")))
    button_hover: ButtonStateStyle = field(default_factory=lambda: ButtonStateStyle(icon=UIColor.parse("#0B63CE"), icon_alpha=1.0, glow=UIColor.parse("#0B63CE"), glow_radius=10, bevel=True, drop_shadow=True))
    button_selected: ButtonStateStyle = field(default_factory=lambda: ButtonStateStyle(icon=UIColor.parse("#FFFFFF"), icon_alpha=1.0, glow=UIColor.parse("#0B63CE"), glow_radius=18, bevel=True, drop_shadow=True))
    comp_image: str = "assets/concept.png"
    shadows: dict[str, ShadowSpec] = field(default_factory=dict)
    tooltip_style: ToolTipStyle = field(default_factory=ToolTipStyle)
    statusbar_style: StatusBarStyle = field(default_factory=StatusBarStyle)

    @classmethod
    def from_xml(cls, path: Path) -> "ThemeSpec":
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
        theme = cls(
            key=root.get("key", path.parent.name),
            display_name=root.get("name", path.parent.name.replace("_", " ").title()),
            comp_image=root.get("comp", "assets/concept.png"),
        )
        colors = root.find("colors")
        if colors is not None:
            theme.background = UIColor.parse(colors.get("background", theme.background.hex()))
            theme.background_gradient = colors.get("backgroundGradient", theme.background_gradient)
            theme.panel = UIColor.parse(colors.get("panel", theme.panel.css()))
            theme.panel_border = UIColor.parse(colors.get("panelBorder", theme.panel_border.hex()))
            theme.toolbar_bg = UIColor.parse(colors.get("toolbar", theme.toolbar_bg.css()))
            theme.toolbar_border = UIColor.parse(colors.get("toolbarBorder", theme.toolbar_border.css()))
            theme.status_bg = UIColor.parse(colors.get("statusbar", theme.status_bg.css()))
            theme.text = UIColor.parse(colors.get("text", theme.text.hex()))
            theme.muted = UIColor.parse(colors.get("muted", theme.muted.hex()))
            theme.accent = UIColor.parse(colors.get("accent", theme.accent.hex()))
        panel_node = root.find("panel")
        if panel_node is not None:
            theme.panel_radius = int(float(panel_node.get("radius", str(theme.panel_radius)) or theme.panel_radius))
            theme.panel_shadow = ShadowSpec.from_xml(panel_node.find("shadow"))
        status = root.find("statusbar")
        if status is not None:
            theme.status_bevel_light = UIColor.parse(status.get("bevelLight", theme.status_bevel_light.css()))
            theme.status_bevel_dark = UIColor.parse(status.get("bevelDark", theme.status_bevel_dark.css()))
            theme.status_font = UIFont.from_xml(status.find("font"), "#FFFFFF")
        tooltip = root.find("tooltip")
        if tooltip is not None:
            theme.tooltip_font = UIFont.from_xml(tooltip.find("font"), "#FFFFFF")
        theme.font = UIFont.from_xml(root.find("font"), theme.text.hex())
        buttons = root.find("buttons")
        if buttons is not None:
            theme.button_normal = ButtonStateStyle.from_xml(buttons.find("normal"), theme.accent.hex())
            theme.button_hover = ButtonStateStyle.from_xml(buttons.find("hover"), theme.accent.hex())
            theme.button_selected = ButtonStateStyle.from_xml(buttons.find("selected"), theme.accent.hex())
        # Handbook-compatible flat button fields such as <btn_normal_color>.
        def flat(tag: str, default: object) -> str:
            found = root.find(tag)
            if found is not None and found.text is not None and str(found.text).strip():
                return str(found.text).strip()
            return str(default)
        theme.button_normal = ButtonStateStyle(
            icon=UIColor.parse(flat("btn_normal_color", theme.button_normal.icon.hex()), theme.button_normal.icon.hex()),
            icon_alpha=float(flat("btn_normal_alpha", theme.button_normal.icon_alpha)),
            glow=UIColor.parse(flat("btn_normal_glow_color", theme.button_normal.glow.hex()), theme.button_normal.glow.hex()),
            glow_radius=int(float(flat("btn_normal_glow_radius", theme.button_normal.glow_radius))),
            bevel=str(flat("btn_normal_bevel", int(theme.button_normal.bevel))).lower() in {"1", "true", "yes", "on"},
            drop_shadow=str(flat("btn_normal_drop_shadow", int(theme.button_normal.drop_shadow))).lower() in {"1", "true", "yes", "on"},
            shell=theme.button_normal.shell,
        )
        theme.button_hover = ButtonStateStyle(
            icon=UIColor.parse(flat("btn_hover_color", theme.button_hover.icon.hex()), theme.button_hover.icon.hex()),
            icon_alpha=float(flat("btn_hover_alpha", theme.button_hover.icon_alpha)),
            glow=UIColor.parse(flat("btn_hover_glow_color", theme.button_hover.glow.hex()), theme.button_hover.glow.hex()),
            glow_radius=int(float(flat("btn_hover_glow_radius", theme.button_hover.glow_radius))),
            bevel=str(flat("btn_hover_bevel", int(theme.button_hover.bevel))).lower() in {"1", "true", "yes", "on"},
            drop_shadow=str(flat("btn_hover_drop_shadow", int(theme.button_hover.drop_shadow))).lower() in {"1", "true", "yes", "on"},
            shell=theme.button_hover.shell,
        )
        theme.button_selected = ButtonStateStyle(
            icon=UIColor.parse(flat("btn_selected_color", theme.button_selected.icon.hex()), theme.button_selected.icon.hex()),
            icon_alpha=float(flat("btn_selected_alpha", theme.button_selected.icon_alpha)),
            glow=UIColor.parse(flat("btn_selected_glow_color", theme.button_selected.glow.hex()), theme.button_selected.glow.hex()),
            glow_radius=int(float(flat("btn_selected_glow_radius", theme.button_selected.glow_radius))),
            bevel=str(flat("btn_selected_bevel", int(theme.button_selected.bevel))).lower() in {"1", "true", "yes", "on"},
            drop_shadow=str(flat("btn_selected_drop_shadow", int(theme.button_selected.drop_shadow))).lower() in {"1", "true", "yes", "on"},
            shell=theme.button_selected.shell,
        )
        # Named Photoshop-style shadows: <shadow name="drop_shadow">...</shadow>.
        theme.shadows = {}
        if theme.panel_shadow is not None:
            theme.shadows["drop_shadow"] = theme.panel_shadow
        for shadow_node in root.findall("shadow"):
            shadow = ShadowSpec.from_xml(shadow_node)
            theme.shadows[str(shadow.name or shadow_node.get("name") or "drop_shadow")] = shadow
        if "drop_shadow" in theme.shadows:
            theme.panel_shadow = theme.shadows["drop_shadow"]
        if "inner_glow" not in theme.shadows:
            theme.shadows["inner_glow"] = ShadowSpec(name="inner_glow", color=theme.accent, opacity=0.35, angle=90, distance=0, spread=0, size=8, blur=8, x=0, y=0)
        theme.tooltip_style = ToolTipStyle.from_xml(root.find("tooltip"), theme)
        theme.statusbar_style = StatusBarStyle.from_xml(root.find("statusbar"), theme)
        # Mirror style objects back to legacy flat attributes used by widgets.
        theme.status_font = theme.statusbar_style.font
        theme.status_bg = theme.statusbar_style.bg_color
        theme.status_bevel_light = theme.statusbar_style.bevel_light
        theme.status_bevel_dark = theme.statusbar_style.bevel_dark
        theme.tooltip_font = theme.tooltip_style.font
        return theme

    def gradient_css(self) -> str:
        stops = [item.strip() for item in str(self.background_gradient or "").split(",") if item.strip()]
        if len(stops) >= 2:
            return f"qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {stops[0]},stop:0.55 {stops[min(1, len(stops)-1)]},stop:1 {stops[-1]})"
        return self.background.hex()


    @property
    def shadow(self) -> ShadowSpec:
        return self.shadows.get("drop_shadow", self.panel_shadow)

    def _state(self, state: str) -> ButtonStateStyle:
        return {"normal": self.button_normal, "hover": self.button_hover, "selected": self.button_selected}.get(state, self.button_normal)

    def button_style(self, state: str = "normal") -> ButtonStateStyle:
        return self._state(state)

    @property
    def btn_normal_color(self) -> str: return self.button_normal.icon.hex()
    @property
    def btn_normal_alpha(self) -> float: return float(self.button_normal.icon_alpha)
    @property
    def btn_normal_glow_color(self) -> str: return self.button_normal.glow.hex()
    @property
    def btn_normal_glow_radius(self) -> int: return int(self.button_normal.glow_radius)
    @property
    def btn_normal_bevel(self) -> int: return 1 if self.button_normal.bevel else 0
    @property
    def btn_normal_drop_shadow(self) -> int: return 1 if self.button_normal.drop_shadow else 0

    @property
    def btn_hover_color(self) -> str: return self.button_hover.icon.hex()
    @property
    def btn_hover_alpha(self) -> float: return float(self.button_hover.icon_alpha)
    @property
    def btn_hover_glow_color(self) -> str: return self.button_hover.glow.hex()
    @property
    def btn_hover_glow_radius(self) -> int: return int(self.button_hover.glow_radius)
    @property
    def btn_hover_bevel(self) -> int: return 1 if self.button_hover.bevel else 0
    @property
    def btn_hover_drop_shadow(self) -> int: return 1 if self.button_hover.drop_shadow else 0

    @property
    def btn_selected_color(self) -> str: return self.button_selected.icon.hex()
    @property
    def btn_selected_alpha(self) -> float: return float(self.button_selected.icon_alpha)
    @property
    def btn_selected_glow_color(self) -> str: return self.button_selected.glow.hex()
    @property
    def btn_selected_glow_radius(self) -> int: return int(self.button_selected.glow_radius)
    @property
    def btn_selected_bevel(self) -> int: return 1 if self.button_selected.bevel else 0
    @property
    def btn_selected_drop_shadow(self) -> int: return 1 if self.button_selected.drop_shadow else 0


class Theme(ThemeSpec):
    """Public handbook-compatible Theme class.

    ThemeSpec remains as a compatibility name for the v138 UI. New code should
    import Theme from classes.Theme or classes._ui_system.  Theme.from_xml()
    accepts both the existing CutiePy XML shape and the handbook's flat
    Theme.py/XML examples.
    """
    pass


class ThemeRegistry:
    def __init__(self, root: Path = THEME_ROOT) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.ensure_builtin_themes()

    def keys(self) -> list[str]:
        keys: list[str] = []
        for path in sorted(self.root.glob("*/theme.xml")):
            keys.append(path.parent.name)
        return keys

    def load(self, key: str = "") -> Theme:
        wanted = str(key or "").strip() or "cutiepy_gold_glass"
        path = self.root / wanted / "theme.xml"
        if not path.exists():
            first = next(iter(sorted(self.root.glob("*/theme.xml"))), None)
            if first is None:
                return Theme()
            path = first
        try:
            return Theme.from_xml(path)
        except Exception as error:
            recordException("classes/_ui_system.py:ThemeRegistry.load", error, handled=True)
            return Theme(key=wanted)

    def ensure_builtin_themes(self) -> None:
        themes = {
            "cutiepy_gold_glass": _GOLD_THEME_XML,
            "red_neon_terminal": _RED_NEON_THEME_XML,
            "ice_glass": _ICE_GLASS_THEME_XML,
        }
        for key, text in themes.items():
            path = self.root / key / "theme.xml"
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text.strip() + "\n", encoding="utf-8")


def _pixmap_from_svg(path: Path, size: int, color: UIColor, alpha: float = 1.0) -> Any:
    if not QT_AVAILABLE:
        return None
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    try:
        renderer = QSvgRenderer(str(path))
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        tinted = QPixmap(size, size)
        tinted.fill(Qt.transparent)
        painter = QPainter(tinted)
        painter.drawPixmap(0, 0, pixmap)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        qc = color.qcolor()
        qc.setAlpha(int(max(0, min(255, round(alpha * 255)))))
        painter.fillRect(tinted.rect(), qc)
        painter.end()
        return tinted
    except Exception as error:
        recordException("classes/_ui_system.py:_pixmap_from_svg", error, handled=True)
        return pixmap


TOOL_DEFS: list[tuple[str, str, str]] = [
    ("chat", "Chat", "Type a prompt, talk to providers, and inspect responses."),
    ("files", "Files", "Attach files, screenshots, PDFs, and project artifacts."),
    ("keys", "API Keys", "Configure provider credentials and check which keys are loaded."),
    ("workflows", "Workflows", "Open workflow presets and reusable prompt operations."),
    ("theme", "Theme", "Switch visual themes and preview XML-driven style values."),
    ("settings", "Settings", "Open preferences, layout, and provider behavior controls."),
]

ICON_ALIASES = {
    "chat": "message-square-text",
    "files": "paperclip",
    "keys": "key-round",
    "workflows": "sparkles",
    "theme": "utensils",
    "settings": "settings",
}


class ToolButton(QToolButton if QT_AVAILABLE else object):
    def __init__(self, tool_id: str, label: str, description: str, theme: ThemeSpec, parent: Any = None) -> None:
        if QT_AVAILABLE:
            super().__init__(parent)
        self.tool_id = str(tool_id)
        self.label = str(label)
        self.description = str(description)
        self.theme = theme
        self.active = False
        self.onRollOver = Event(f"ToolButton.{self.tool_id}.rollover")
        self.onClick = Event(f"ToolButton.{self.tool_id}.click")
        self.onDragReorder = Event(f"ToolButton.{self.tool_id}.dragReorder")
        if QT_AVAILABLE:
            self.setText(self.label)
            self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            self.setCursor(Qt.PointingHandCursor)
            self.setFixedSize(92, 72)
            self.clicked.connect(self._clicked)
            self.applyTheme(theme)

    def _icon_path(self) -> Path | None:
        key = ICON_ALIASES.get(self.tool_id, self.tool_id)
        for suffix in ("svg", "png"):
            path = ICON_ROOT / f"{key}.{suffix}"
            if path.exists():
                return path
        return None

    def applyTheme(self, theme: ThemeSpec) -> None:
        self.theme = theme
        if not QT_AVAILABLE:
            return
        state = theme.button_selected if self.active else theme.button_normal
        hover = theme.button_hover
        path = self._icon_path()
        if path is not None and path.suffix.lower() == ".svg":
            pix = _pixmap_from_svg(path, 26, state.icon, state.icon_alpha)
            if pix is not None:
                self.setIcon(QIcon(pix))
                self.setIconSize(QSize(26, 26))
        elif path is not None:
            self.setIcon(QIcon(str(path)))
            self.setIconSize(QSize(26, 26))
        bg = "rgba(255,255,255,0.72)" if self.active else "rgba(255,255,255,0.22)"
        border = theme.accent.css() if self.active else theme.toolbar_border.css()
        self.setStyleSheet(f"""
            QToolButton {{
                background: {bg};
                color: {theme.text.css()};
                border: 1px solid {border};
                border-radius: 12px;
                padding: 4px;
                {theme.font.css()}
            }}
            QToolButton:hover {{
                background: rgba(255,255,255,0.86);
                border: 1px solid {hover.glow.css()};
            }}
        """)

    def setActive(self, active: bool) -> None:
        self.active = bool(active)
        self.applyTheme(self.theme)

    def enterEvent(self, event: Any) -> None:  # noqa: N802
        self.onRollOver.emit(self.tool_id, self.description)
        if QT_AVAILABLE:
            super().enterEvent(event)

    def _clicked(self) -> None:
        self.onClick.emit(self.tool_id)


class BeveledStatusFooter(QFrame if QT_AVAILABLE else object):
    def __init__(self, theme: ThemeSpec, parent: Any = None) -> None:
        if QT_AVAILABLE:
            super().__init__(parent)
        self.theme = theme
        self.mode = "Chat"
        self.message = "Ready."
        if QT_AVAILABLE:
            self.setObjectName("CutiePyStatusFooter")
            self.layout = QHBoxLayout(self)
            self.layout.setContentsMargins(14, 4, 14, 4)
            self.modeLabel = QLabel("Mode: Chat")
            self.messageLabel = QLabel("Ready.")
            self.layout.addWidget(self.modeLabel)
            self.layout.addStretch(1)
            self.layout.addWidget(self.messageLabel)
            self.applyTheme(theme)

    def applyTheme(self, theme: ThemeSpec) -> None:
        self.theme = theme
        if not QT_AVAILABLE:
            return
        self.setFixedHeight(34)
        self.modeLabel.setFont(theme.status_font.qfont())
        self.messageLabel.setFont(theme.status_font.qfont())
        self.setStyleSheet(f"""
            QFrame#CutiePyStatusFooter {{
                background: {theme.status_bg.css()};
                border-top: 1px solid {theme.status_bevel_light.css()};
                border-left: 1px solid {theme.status_bevel_light.css()};
                border-bottom: 1px solid {theme.status_bevel_dark.css()};
                color: {theme.status_font.color.css()};
            }}
            QLabel {{ color: {theme.status_font.color.css()}; {theme.status_font.css()} }}
        """)

    def setMode(self, label: str, description: str = "") -> None:
        self.mode = str(label or "")
        self.message = str(description or "")
        if QT_AVAILABLE:
            self.modeLabel.setText(f"Mode: {self.mode}")
            self.messageLabel.setText(self.message or "Ready.")


class ThemedPanel(QFrame if QT_AVAILABLE else object):
    def __init__(self, panel_id: str, title: str, theme: ThemeSpec, parent: Any = None) -> None:
        if QT_AVAILABLE:
            super().__init__(parent)
        self.panel_id = str(panel_id)
        self.title = str(title)
        self.theme = theme
        self.collapsed = False
        self.closed = False
        self.onPanelChange = Event(f"Panel.{self.panel_id}.change")
        self.dock = "grid"
        self._resizeDragging = False
        self._resizeStartPos = None
        self._resizeStartSize = None
        if QT_AVAILABLE:
            self.setObjectName("CutiePyThemedPanel")
            self.outer = QVBoxLayout(self)
            self.outer.setContentsMargins(0, 0, 0, 0)
            self.outer.setSpacing(0)
            self.header = QFrame()
            self.headerLayout = QHBoxLayout(self.header)
            self.headerLayout.setContentsMargins(10, 6, 8, 6)
            self.titleLabel = QLabel(self.title)
            self.collapseButton = QPushButton("–")
            self.closeButton = QPushButton("×")
            self.expandButton = QPushButton("□")
            for btn in (self.collapseButton, self.expandButton, self.closeButton):
                btn.setFixedSize(24, 22)
            self.headerLayout.addWidget(self.titleLabel)
            self.headerLayout.addStretch(1)
            self.headerLayout.addWidget(self.collapseButton)
            self.headerLayout.addWidget(self.expandButton)
            self.headerLayout.addWidget(self.closeButton)
            self.body = QFrame()
            self.bodyLayout = QVBoxLayout(self.body)
            self.bodyLayout.setContentsMargins(10, 10, 10, 10)
            self.outer.addWidget(self.header)
            self.outer.addWidget(self.body, 1)
            self.collapseButton.clicked.connect(self.toggleCollapsed)
            self.closeButton.clicked.connect(self.closePanel)
            self.expandButton.clicked.connect(self.expandPanel)
            self.applyTheme(theme)

    def setContentWidget(self, widget: Any) -> None:
        if not QT_AVAILABLE:
            return
        self.bodyLayout.addWidget(widget)

    def applyTheme(self, theme: ThemeSpec) -> None:
        self.theme = theme
        if not QT_AVAILABLE:
            return
        self.setStyleSheet(f"""
            QFrame#CutiePyThemedPanel {{
                background: {theme.panel.css()};
                border: 1px solid {theme.panel_border.css()};
                border-radius: {theme.panel_radius}px;
            }}
            QFrame {{ color: {theme.text.css()}; }}
            QLabel {{ color: {theme.text.css()}; {theme.font.css()} }}
            QPushButton {{
                background: rgba(255,255,255,0.42);
                border: 1px solid {theme.panel_border.css()};
                border-radius: 6px;
                color: {theme.text.css()};
            }}
            QPushButton:hover {{ background: rgba(255,255,255,0.76); }}
        """)
        theme.panel_shadow.apply(self)

    def toggleCollapsed(self) -> None:
        self.collapsed = not self.collapsed
        if QT_AVAILABLE:
            self.body.setVisible(not self.collapsed)
            self.collapseButton.setText("+" if self.collapsed else "–")
        self.onPanelChange.emit(self.panel_id, "collapsed", self.collapsed)

    def closePanel(self) -> None:
        self.closed = True
        if QT_AVAILABLE:
            self.setVisible(False)
        self.onPanelChange.emit(self.panel_id, "closed", True)

    def expandPanel(self) -> None:
        self.collapsed = False
        self.closed = False
        if QT_AVAILABLE:
            self.setVisible(True)
            self.body.setVisible(True)
            self.collapseButton.setText("–")
        self.onPanelChange.emit(self.panel_id, "expanded", True)

    def contextMenuEvent(self, event: Any) -> None:  # noqa: N802
        """Right-click panel menu: show/hide, collapse/expand, dock hints.

        This is intentionally controller-backed. Each action mutates the panel,
        emits onPanelChange, and therefore regenerates workspace XML.
        """
        if not QT_AVAILABLE:
            return
        try:
            menu = QMenu(self)
            show_action = menu.addAction("Show")
            hide_action = menu.addAction("Hide")
            menu.addSeparator()
            collapse_action = menu.addAction("Collapse")
            expand_action = menu.addAction("Expand")
            menu.addSeparator()
            dock_left = menu.addAction("Dock Left")
            dock_right = menu.addAction("Dock Right")
            dock_top = menu.addAction("Dock Top")
            dock_bottom = menu.addAction("Dock Bottom")
            chosen = menu.exec(event.globalPos())
            if chosen == show_action:
                self.closed = False; self.setVisible(True); self.onPanelChange.emit(self.panel_id, "shown", True)
            elif chosen == hide_action:
                self.closePanel()
            elif chosen == collapse_action and not self.collapsed:
                self.toggleCollapsed()
            elif chosen == expand_action:
                self.expandPanel()
            elif chosen in {dock_left, dock_right, dock_top, dock_bottom}:
                self.dock = str(chosen.text()).replace("Dock ", "").lower()
                self.onPanelChange.emit(self.panel_id, "dock", self.dock)
        except Exception as error:
            recordException("classes/_ui_system.py:ThemedPanel.contextMenuEvent", error, handled=True)

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        if not QT_AVAILABLE:
            return
        try:
            pos = event.pos()
            if pos.x() >= self.width() - 18 and pos.y() >= self.height() - 18:
                self._resizeDragging = True
                self._resizeStartPos = event.globalPos()
                self._resizeStartSize = self.size()
                event.accept()
                return
        except Exception as error:
            recordException("classes/_ui_system.py:ThemedPanel.mousePressEvent", error, handled=True)
        try:
            super().mousePressEvent(event)
        except Exception:
            pass

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        if not QT_AVAILABLE:
            return
        try:
            if self._resizeDragging and self._resizeStartPos is not None and self._resizeStartSize is not None:
                delta = event.globalPos() - self._resizeStartPos
                self.resize(max(180, self._resizeStartSize.width() + delta.x()), max(120, self._resizeStartSize.height() + delta.y()))
                event.accept()
                return
        except Exception as error:
            recordException("classes/_ui_system.py:ThemedPanel.mouseMoveEvent", error, handled=True)
        try:
            super().mouseMoveEvent(event)
        except Exception:
            pass

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        if not QT_AVAILABLE:
            return
        try:
            if self._resizeDragging:
                self._resizeDragging = False
                self.onPanelChange.emit(self.panel_id, "resized", self.state())
                event.accept()
                return
        except Exception as error:
            recordException("classes/_ui_system.py:ThemedPanel.mouseReleaseEvent", error, handled=True)
        try:
            super().mouseReleaseEvent(event)
        except Exception:
            pass

    def state(self) -> dict[str, Any]:
        geometry = {}
        if QT_AVAILABLE:
            rect = self.geometry()
            geometry = {"x": rect.x(), "y": rect.y(), "w": rect.width(), "h": rect.height()}
        return {"id": self.panel_id, "title": self.title, "collapsed": self.collapsed, "closed": self.closed, "dock": self.dock, **geometry}


@dataclass
class SliderStyle:
    background: UIColor = field(default_factory=lambda: UIColor.parse("rgba(255,255,255,0.35)"))
    handle: UIColor = field(default_factory=lambda: UIColor.parse("#0B63CE"))
    groove: UIColor = field(default_factory=lambda: UIColor.parse("rgba(0,0,0,0.18)"))
    tooltip: str = "Drag to change value."
    shadow: ShadowSpec = field(default_factory=ShadowSpec)


class ThemedSlider(QFrame if QT_AVAILABLE else object):
    """Slider class with a panel background, tooltip, and theme styling."""

    def __init__(self, slider_id: str, label: str, theme: ThemeSpec, parent: Any = None) -> None:
        if QT_AVAILABLE:
            super().__init__(parent)
        self.slider_id = str(slider_id)
        self.label = str(label)
        self.theme = theme
        self.onSliderChange = Event(f"Slider.{self.slider_id}.change")
        if QT_AVAILABLE:
            self.setObjectName("CutiePyThemedSlider")
            self.layout = QHBoxLayout(self)
            self.layout.setContentsMargins(8, 4, 8, 4)
            self.labelWidget = QLabel(self.label)
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setToolTip("Drag to change value.")
            self.slider.valueChanged.connect(lambda value: self.onSliderChange.emit(self.slider_id, int(value)))
            self.layout.addWidget(self.labelWidget)
            self.layout.addWidget(self.slider, 1)
            self.applyTheme(theme)

    def applyTheme(self, theme: ThemeSpec) -> None:
        self.theme = theme
        if not QT_AVAILABLE:
            return
        self.setStyleSheet(f"""
            QFrame#CutiePyThemedSlider {{ background: {theme.panel.css()}; border: 1px solid {theme.panel_border.css()}; border-radius: 10px; }}
            QLabel {{ color: {theme.text.css()}; {theme.font.css()} }}
            QSlider::groove:horizontal {{ height: 6px; background: rgba(0,0,0,0.18); border-radius: 3px; }}
            QSlider::handle:horizontal {{ width: 18px; margin: -6px 0; background: {theme.accent.css()}; border-radius: 9px; }}
        """)

class LayoutController:
    def __init__(self, workspace_name: str = "default", root: Path = WORKSPACE_ROOT) -> None:
        self.workspace_name = workspace_name
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.panels: dict[str, ThemedPanel] = {}
        self.toolbar_order: list[str] = [tool_id for tool_id, _label, _desc in TOOL_DEFS]
        self.onPanelChange = Event("LayoutController.onPanelChange")
        self.onUIUpdate = Event("LayoutController.onUIUpdate")

    def registerPanel(self, panel: ThemedPanel) -> ThemedPanel:
        self.panels[panel.panel_id] = panel
        panel.onPanelChange.connect(lambda *args, **kwargs: self.panelChanged(panel, *args, **kwargs))
        return panel

    def panelChanged(self, panel: ThemedPanel, *_args: Any, **_kwargs: Any) -> None:
        self.onPanelChange.emit(panel)
        self.saveAsXML()

    def saveAsXML(self, path: Path | None = None) -> Path:
        target = path or (self.root / f"{self.workspace_name}.xml")
        target.parent.mkdir(parents=True, exist_ok=True)
        root = ET.Element("workspace", {"name": self.workspace_name, "version": "1"})
        toolbar = ET.SubElement(root, "toolbar", {"order": ",".join(self.toolbar_order)})
        panels = ET.SubElement(root, "panels")
        for panel in self.panels.values():
            state = panel.state()
            ET.SubElement(panels, "panel", {k: str(v) for k, v in state.items()})
        text = ET.tostring(root, encoding="unicode")
        XMLFile(target).writeElement(root)
        return target

    def automagicResize(self) -> None:
        self.onUIUpdate.emit(self)
        self.saveAsXML()


@dataclass
class Clip:
    id: str
    label: str
    start: float = 0.0
    duration: float = 0.0
    track: str = "track-1"


@dataclass
class Track:
    id: str
    label: str
    color: str = "#0B63CE"
    alpha: float = 0.82
    label_width: int = 120
    background_color: str = "rgba(11,99,206,0.22)"
    shadow: ShadowSpec = field(default_factory=ShadowSpec)
    glow: ShadowSpec = field(default_factory=ShadowSpec)
    font: UIFont = field(default_factory=UIFont)


@dataclass
class MediaPlayerIcon:
    id: str
    label: str
    order: int = 0
    path: str = ""


class ProjectWorkspaceController:
    def __init__(self, name: str = "default", root: Path = PROJECT_WORKSPACE_ROOT) -> None:
        self.name = name
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.media_icons: list[MediaPlayerIcon] = []
        self.tracks: list[Track] = [Track("track-1", "Track 1")]
        self.clips: list[Clip] = []
        self.onProjectWorkspaceChange = Event("ProjectWorkspaceController.change")

    def dragAnimate(self, item_id: str, from_index: int, to_index: int) -> None:
        self.onProjectWorkspaceChange.emit({"dragAnimate": item_id, "from": from_index, "to": to_index})
        self.saveAsXML()

    def saveAsXML(self, path: Path | None = None) -> Path:
        target = path or (self.root / f"{self.name}.xml")
        target.parent.mkdir(parents=True, exist_ok=True)
        root = ET.Element("projectWorkspace", {"name": self.name, "version": "1"})
        icons = ET.SubElement(root, "mediaIcons")
        for icon in self.media_icons:
            ET.SubElement(icons, "mediaPlayerIcon", icon.__dict__ | {"order": str(icon.order)})
        tracks = ET.SubElement(root, "tracks")
        for track in self.tracks:
            ET.SubElement(tracks, "track", {"id": track.id, "label": track.label, "color": track.color, "alpha": str(track.alpha)})
        clips = ET.SubElement(root, "clips")
        for clip in self.clips:
            ET.SubElement(clips, "clip", {"id": clip.id, "label": clip.label, "start": str(clip.start), "duration": str(clip.duration), "track": clip.track})
        XMLFile(target).writeElement(root)
        return target




def _runtime_store_path() -> Path:
    raw = str(os.environ.get("CUTIEPY_RUNTIME_STORE_PATH") or os.environ.get("CUTIEPY_SAVED_PROMPTS_PATH") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return REPO_ROOT / "data" / "cutiepy_runtime_store.json"


def _load_runtime_store() -> dict[str, Any]:
    path = _runtime_store_path()
    try:
        if not path.exists():
            return {"prompts": []}
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace") or "{}")
        return payload if isinstance(payload, dict) else {"prompts": []}
    except Exception as error:
        recordException("classes/_ui_system.py:load-runtime-store", error, handled=True)
        return {"prompts": []}


def _save_runtime_store(payload: dict[str, Any]) -> bool:
    path = _runtime_store_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload or {}, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        return True
    except Exception as error:
        recordException("classes/_ui_system.py:save-runtime-store", error, handled=True)
        return False


def _append_root_debug(line: str) -> None:
    try:
        debug_path = REPO_ROOT / "debug.log"
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        with debug_path.open("a", encoding="utf-8", errors="replace") as handle:
            handle.write(str(line or "").rstrip("\r\n") + "\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except Exception:
                pass
    except Exception:
        pass


def _powershell_encoded_command(script: str) -> str:
    return base64.b64encode(str(script or "").encode("utf-16le", "replace")).decode("ascii")


def _windows_powershell() -> str:
    return shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"


def _run_text_to_speech(text: str) -> tuple[bool, str]:
    value = str(text or "").strip()
    if not value:
        return False, "No text to speak."
    _append_root_debug("[CutiePy:TTS] starting text-to-speech")
    try:
        if os.name == "nt":
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", errors="replace", suffix=".txt", delete=False) as handle:
                handle.write(value)
                text_path = handle.name
            script = """
param([string]$TextPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$text = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Speak($text)
"""
            try:
                result = subprocess.run([_windows_powershell(), "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", _powershell_encoded_command(script), "-TextPath", text_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120, check=False)
            finally:
                try:
                    Path(text_path).unlink(missing_ok=True)
                except Exception:
                    pass
            ok = int(result.returncode or 0) == 0
            message = "Text to speech completed." if ok else (str(result.stderr or result.stdout or "Text to speech failed.").strip())
            _append_root_debug(f"[CutiePy:TTS] {'SUCCESS' if ok else 'FAILED'} {message}")
            return ok, message
        for command in (["say", value], ["spd-say", value], ["espeak", value]):
            exe = command[0]
            if shutil.which(exe):
                result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60, check=False)
                ok = int(result.returncode or 0) == 0
                message = "Text to speech completed." if ok else (str(result.stderr or result.stdout or "Text to speech failed.").strip())
                _append_root_debug(f"[CutiePy:TTS] {'SUCCESS' if ok else 'FAILED'} {message}")
                return ok, message
        message = "No OS text-to-speech command found."
        _append_root_debug(f"[CutiePy:TTS] FAILED {message}")
        return False, message
    except Exception as error:
        recordException("classes/_ui_system.py:text-to-speech", error, handled=True)
        message = f"Text to speech failed: {type(error).__name__}: {error}"
        _append_root_debug(f"[CutiePy:TTS] FAILED {message}")
        return False, message


def _run_speech_to_text(seconds: int = 8) -> tuple[bool, str]:
    try:
        duration = max(2, min(30, int(seconds or 8)))
    except Exception:
        duration = 8
    _append_root_debug(f"[CutiePy:STT] starting speech-to-text seconds={duration}")
    try:
        if os.name == "nt":
            script = f"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [System.Globalization.CultureInfo]::CurrentCulture
$recognizer = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture)
$recognizer.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$recognizer.SetInputToDefaultAudioDevice()
$result = $recognizer.Recognize([TimeSpan]::FromSeconds({duration}))
if ($null -ne $result) {{ [Console]::Out.Write($result.Text) }}
"""
            result = subprocess.run([_windows_powershell(), "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", _powershell_encoded_command(script)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=duration + 15, check=False)
            text = str(result.stdout or "").strip()
            if text:
                _append_root_debug(f"[CutiePy:STT] SUCCESS text_length={len(text)}")
                return True, text
            detail = str(result.stderr or "No speech recognized.").strip() or "No speech recognized."
            _append_root_debug(f"[CutiePy:STT] FAILED {detail}")
            return False, detail
        message = "Speech-to-text microphone capture is currently implemented for Windows System.Speech only."
        _append_root_debug(f"[CutiePy:STT] FAILED {message}")
        return False, message
    except Exception as error:
        recordException("classes/_ui_system.py:speech-to-text", error, handled=True)
        message = f"Speech to text failed: {type(error).__name__}: {error}"
        _append_root_debug(f"[CutiePy:STT] FAILED {message}")
        return False, message


def _load_saved_prompts() -> list[dict[str, Any]]:
    prompts = _load_runtime_store().get("prompts", [])
    return [dict(item) for item in list(prompts or []) if isinstance(item, dict)]


def _save_prompt_from_ui(name: str, text: str) -> tuple[bool, str]:
    prompt_name = str(name or "").strip() or "Saved Prompt"
    prompt_text = str(text or "")
    payload = _load_runtime_store()
    prompts = payload.setdefault("prompts", [])
    if not isinstance(prompts, list):
        prompts = []
        payload["prompts"] = prompts
    existing = None
    for item in prompts:
        if isinstance(item, dict) and str(item.get("name", "")) == prompt_name:
            existing = item
            break
    if existing is None:
        next_id = 1
        for item in prompts:
            if isinstance(item, dict):
                try:
                    next_id = max(next_id, int(item.get("id", 0) or 0) + 1)
                except Exception:
                    pass
        prompts.append({"id": next_id, "name": prompt_name, "text": prompt_text})
    else:
        existing["text"] = prompt_text
    ok = _save_runtime_store(payload)
    return ok, f"Saved prompt: {prompt_name}" if ok else "Could not save prompt."

class CutiePyThemeWindow(QMainWindow if QT_AVAILABLE else object):
    def __init__(self, theme: ThemeSpec, registry: ThemeRegistry, debugger: Any = None) -> None:
        if QT_AVAILABLE:
            super().__init__()
        self.theme = theme
        self.registry = registry
        self.debugger = debugger
        self.layoutController = HandbookLayoutController("default", WORKSPACE_ROOT) if HandbookLayoutController is not None else LayoutController("default")
        self.projectWorkspaceController = ProjectWorkspaceController("default")
        self.panels: dict[str, ThemedPanel] = {}
        self.buttons: dict[str, ToolButton] = {}
        if QT_AVAILABLE:
            self.setWindowTitle(f"CutiePy — {theme.display_name}")
            self.resize(1500, 860)
            self._buildMenus()
            self._buildUi()
            self.applyTheme(theme)
            QTimer.singleShot(250, self._initialSave)

    def _buildMenus(self) -> None:
        bar = self.menuBar()
        self.layout_menu = bar.addMenu("Layout")
        self._layout_actions = {}
        for panel_id, label in (("chatgpt", "ChatGPT"), ("gemini", "Gemini"), ("claude", "Claude"), ("local", "Local Model"), ("azure", "Azure AI"), ("speech", "Speech"), ("prompts", "Saved Prompts")):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(True)
            action.triggered.connect(lambda checked, pid=panel_id: self.togglePanel(pid, checked))
            self._layout_actions[panel_id] = action
            self.layout_menu.addAction(action)
        theme_menu = bar.addMenu("Themes")
        for key in self.registry.keys():
            action = QAction(key.replace("_", " ").title(), self)
            action.triggered.connect(lambda _checked=False, k=key: self.setTheme(k))
            theme_menu.addAction(action)

    def _buildUi(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        self.rootLayout = QVBoxLayout(central)
        self.rootLayout.setContentsMargins(14, 10, 14, 10)
        self.rootLayout.setSpacing(10)

        self.toolbar = HandbookToolbar(self.theme, self) if HandbookToolbar is not None else None
        self.toolbarFrame = self.toolbar if self.toolbar is not None else QFrame()
        if self.toolbar is not None:
            self.toolbar.modeChanged.connect(self._toolModeChanged)
        self.rootLayout.addWidget(self.toolbarFrame)

        self.workspaceScroll = QScrollArea()
        self.workspaceScroll.setWidgetResizable(True)
        self.workspace = QWidget()
        self.workspaceGrid = QGridLayout(self.workspace)
        self.workspaceGrid.setContentsMargins(0, 0, 0, 0)
        self.workspaceGrid.setSpacing(12)
        self.workspaceScroll.setWidget(self.workspace)
        self.rootLayout.addWidget(self.workspaceScroll, 1)

        providers = [
            ("chatgpt", "ChatGPT", "Provider ChatGPT for Me"),
            ("gemini", "Gemini", "Provider Gemini for Me"),
            ("claude", "Claude", "Provider Claude for Me"),
            ("local", "gpt-oss:20b", "Provider Local/Ollama for Me"),
            ("azure", "Azure AI", "Azure AI for Me"),
            ("speech", "Speech", "Speech to text and text to speech controls"),
            ("prompts", "Saved Prompts", "Save and reload reusable prompts"),
        ]
        for idx, (pid, title, body) in enumerate(providers):
            if HandbookGlassPanel is not None:
                panel = HandbookGlassPanel(self.theme, self.workspace, panel_id=pid, title=title)
                try:
                    panel.setGlassMode(HandbookGlassMode.FROSTED)
                except Exception:
                    pass
            else:
                panel = ThemedPanel(pid, title, self.theme)
            if pid == "speech":
                panel.setContentWidget(self._buildSpeechWidget())
            elif pid == "prompts":
                panel.setContentWidget(self._buildSavedPromptsWidget())
            else:
                text = QTextEdit()
                text.setPlaceholderText(body)
                text.setPlainText(f"{body}\n\nThis panel is rendered through the handbook 0890 XML theme UI system: GlassPanel, shadow/glow, tooltip/status styles, and workspace XML.")
                panel.setContentWidget(text)
            if isinstance(self.layoutController, LayoutController):
                self.panels[pid] = self.layoutController.registerPanel(panel)
            else:
                self.panels[pid] = self.layoutController.registerPanel(pid, panel, title)
            self.workspaceGrid.addWidget(panel, idx // 3, idx % 3)

        self.footer = HandbookStatusBar(self.theme, self) if HandbookStatusBar is not None else BeveledStatusFooter(self.theme)
        self.rootLayout.addWidget(self.footer)
        self._toolModeChanged(int(HandbookToolMode.SELECT) if HandbookToolMode is not None else 1)

    def _buildSpeechWidget(self) -> Any:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        self.speechText = QTextEdit()
        self.speechText.setPlaceholderText("Type text to read aloud, or click Speech to Text to listen from the microphone.")
        layout.addWidget(self.speechText, 1)
        row = QHBoxLayout()
        stt_button = QPushButton("Speech to Text")
        tts_button = QPushButton("Text to Speech")
        row.addWidget(stt_button)
        row.addWidget(tts_button)
        row.addStretch(1)
        layout.addLayout(row)
        stt_button.clicked.connect(self._speechToTextClicked)
        tts_button.clicked.connect(self._textToSpeechClicked)
        return container

    def _buildSavedPromptsWidget(self) -> Any:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        self.savedPromptName = QTextEdit()
        self.savedPromptName.setMaximumHeight(42)
        self.savedPromptName.setPlaceholderText("Prompt name")
        self.savedPromptText = QTextEdit()
        self.savedPromptText.setPlaceholderText("Prompt text")
        self.savedPromptList = QTextEdit()
        self.savedPromptList.setReadOnly(True)
        self.savedPromptList.setMaximumHeight(110)
        row = QHBoxLayout()
        save_button = QPushButton("Save Prompt")
        refresh_button = QPushButton("Refresh")
        row.addWidget(save_button)
        row.addWidget(refresh_button)
        row.addStretch(1)
        layout.addWidget(self.savedPromptName)
        layout.addWidget(self.savedPromptText, 1)
        layout.addLayout(row)
        layout.addWidget(self.savedPromptList)
        save_button.clicked.connect(self._savePromptClicked)
        refresh_button.clicked.connect(self._refreshSavedPrompts)
        self._refreshSavedPrompts()
        return container

    def _setStatusMessage(self, message: str) -> None:
        try:
            if hasattr(self.footer, "setMode"):
                try:
                    self.footer.setMode("Status", str(message or "Ready."))
                except TypeError:
                    self.footer.setMode(0)
            _append_root_debug(f"[CutiePy:UI] {message}")
        except Exception as error:
            recordException("classes/_ui_system.py:set-status-message", error, handled=True)

    def _textToSpeechClicked(self) -> None:
        text = self.speechText.toPlainText() if hasattr(self, "speechText") else ""
        ok, message = _run_text_to_speech(text)
        self._setStatusMessage(("TTS OK: " if ok else "TTS FAILED: ") + message)

    def _speechToTextClicked(self) -> None:
        ok, message = _run_speech_to_text(8)
        if ok and hasattr(self, "speechText"):
            current = self.speechText.toPlainText().rstrip()
            self.speechText.setPlainText((current + "\n" + message).strip())
        self._setStatusMessage(("STT OK: " if ok else "STT FAILED: ") + message)

    def _savePromptClicked(self) -> None:
        name = self.savedPromptName.toPlainText().strip() if hasattr(self, "savedPromptName") else ""
        text = self.savedPromptText.toPlainText() if hasattr(self, "savedPromptText") else ""
        ok, message = _save_prompt_from_ui(name, text)
        self._setStatusMessage(("Prompt OK: " if ok else "Prompt FAILED: ") + message)
        self._refreshSavedPrompts()

    def _refreshSavedPrompts(self) -> None:
        try:
            rows = _load_saved_prompts()
            rendered = "\n".join(f"{item.get('id', '')}: {item.get('name', '')}" for item in rows) or "No saved prompts yet."
            if hasattr(self, "savedPromptList"):
                self.savedPromptList.setPlainText(rendered)
        except Exception as error:
            recordException("classes/_ui_system.py:refresh-saved-prompts", error, handled=True)

    def _initialSave(self) -> None:
        try:
            self.layoutController.saveAsXML()
            self.projectWorkspaceController.saveAsXML()
        except Exception as error:
            recordException("classes/_ui_system.py:CutiePyThemeWindow._initialSave", error, handled=True)

    def _toolModeChanged(self, mode_value: int) -> None:
        try:
            if hasattr(self.footer, "setMode"):
                self.footer.setMode(int(mode_value))
            if hasattr(self.layoutController, "toolbar_order") and self.toolbar is not None:
                self.layoutController.toolbar_order = list(getattr(self.toolbar, "order", []))
            self.layoutController.saveAsXML()
        except Exception as error:
            recordException("classes/_ui_system.py:CutiePyThemeWindow._toolModeChanged", error, handled=True)

    def _toolRollover(self, tool_id: str, description: str) -> None:
        try:
            mode = HandbookToolMode.from_id(tool_id) if HandbookToolMode is not None else None
            if mode is not None and hasattr(self.footer, "setMode"):
                self.footer.setMode(int(mode))
        except Exception:
            pass

    def _toolClicked(self, tool_id: str) -> None:
        try:
            mode = HandbookToolMode.from_id(tool_id) if HandbookToolMode is not None else None
            if mode is not None:
                self._toolModeChanged(int(mode))
        except Exception as error:
            recordException("classes/_ui_system.py:CutiePyThemeWindow._toolClicked", error, handled=True)

    def togglePanel(self, panel_id: str, visible: bool) -> None:
        panel = self.panels.get(panel_id)
        if panel is None:
            return
        if visible:
            if hasattr(panel, "restore"):
                panel.restore()
            else:
                panel.closed = False
                panel.setVisible(True)
        else:
            if hasattr(panel, "hidePanel"):
                panel.hidePanel()
            else:
                panel.closed = True
                panel.setVisible(False)
        self.layoutController.saveAsXML()

    def setTheme(self, key: str) -> None:
        self.theme = self.registry.load(key)
        self.applyTheme(self.theme)

    def applyTheme(self, theme: ThemeSpec) -> None:
        if not QT_AVAILABLE:
            return
        self.theme = theme
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background: {theme.gradient_css()}; color: {theme.text.css()}; }}
            QMenuBar {{ background: {theme.toolbar_bg.css()}; color: {theme.text.css()}; border-bottom: 1px solid {theme.toolbar_border.css()}; }}
            QMenuBar::item:selected {{ background: rgba(255,255,255,0.55); }}
            QMenu {{ background: {theme.panel.css()}; color: {theme.text.css()}; border: 1px solid {theme.panel_border.css()}; }}
            QScrollArea {{ border: none; background: transparent; }}
            QTextEdit {{ background: rgba(255,255,255,0.70); border: 1px solid {theme.panel_border.css()}; border-radius: 8px; color: {theme.text.css()}; }}
        """)
        if hasattr(self.toolbarFrame, "setStyleSheet"):
            self.toolbarFrame.setStyleSheet(f"QFrame {{ background: {theme.toolbar_bg.css()}; border: 1px solid {theme.toolbar_border.css()}; border-radius: 14px; }}")
        if self.toolbar is not None and hasattr(self.toolbar, "applyTheme"):
            self.toolbar.applyTheme(theme)
        for button in getattr(self, "buttons", {}).values():
            button.applyTheme(theme)
        for panel in self.panels.values():
            panel.applyTheme(theme)
        self.footer.applyTheme(theme)

    def liveVarDump(self) -> dict[str, Any]:
        return {
            "theme": self.theme.key,
            "panels": {pid: panel.state() for pid, panel in self.panels.items()},
            "workspace": str(WORKSPACE_ROOT / "default.xml"),
            "projectWorkspace": str(PROJECT_WORKSPACE_ROOT / "default.xml"),
        }


def _argv_value(argv: list[str], *flags: str, default: str = "") -> str:
    wanted = {str(flag).lower() for flag in flags}
    for index, token in enumerate(argv):
        raw = str(token or "")
        lowered = raw.lower()
        if lowered in wanted and index + 1 < len(argv):
            return str(argv[index + 1])
        for flag in wanted:
            prefix = flag + "="
            if lowered.startswith(prefix):
                return raw.split("=", 1)[1]
    return default


def _offscreen_screenshot_path(argv: list[str]) -> Path:
    raw = _argv_value(argv, "--offscreen-screenshot", "--paint-screenshot", "--screenshot", default="")
    if raw:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = REPO_ROOT / path
        return path
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return REPO_ROOT / "screenshots" / f"offscreen_paint_{stamp}.png"


def _run_offscreen_paint_probe(app: Any, window: Any, argv: list[str], theme: ThemeSpec) -> int:
    result: dict[str, Any] = {
        "qt": True,
        "gui_paint": False,
        "theme": getattr(theme, "key", ""),
        "screenshot": "",
        "reason": "paint probe did not run",
    }

    def probe() -> None:
        try:
            app.processEvents()
            pixmap = window.grab()
            ok = bool(pixmap is not None and not pixmap.isNull() and int(pixmap.width()) > 0 and int(pixmap.height()) > 0)
            result["gui_paint"] = ok
            if ok:
                path = _offscreen_screenshot_path(argv)
                path.parent.mkdir(parents=True, exist_ok=True)
                saved = bool(pixmap.save(str(path)))
                result["screenshot"] = str(path) if saved else ""
                result["reason"] = "window.grab() returned a non-empty pixmap" if saved else "pixmap existed but could not be saved"
            else:
                result["reason"] = "window.grab() returned an empty pixmap"
        except Exception as error:
            result["reason"] = f"{type(error).__name__}: {error}"
            try:
                recordException("classes/_ui_system.py:offscreen-paint-probe", error, handled=True)
            except Exception:
                pass
        finally:
            print(json.dumps(result, indent=2), flush=True)
            try:
                app.exit(0 if result.get("gui_paint") else 3)
            except Exception:
                app.quit()

    QTimer.singleShot(950, probe)
    return int(app.exec())


def build_theme_app(argv: list[str] | None = None, debugger: Any = None) -> int:
    argv = list(argv or sys.argv[1:])
    registry = ThemeRegistry()
    theme_key = "cutiepy_gold_glass"
    for index, token in enumerate(argv):
        if token in {"--theme", "--theme-key"} and index + 1 < len(argv):
            theme_key = argv[index + 1]
        elif token.startswith("--theme="):
            theme_key = token.split("=", 1)[1]
    theme = registry.load(theme_key)
    offscreen_requested = any(token in {"--offscreen", "--headless", "--capture-themes", "--offscreen-paint-check", "--paint-check"} for token in argv)
    if not QT_AVAILABLE:
        payload = {
            "theme": theme.key,
            "themes": registry.keys(),
            "qt": False,
            "gui_paint": False,
            "reason": "PySide6 unavailable; XML theme system files are installed but GUI cannot paint in this environment.",
        }
        print("[CutiePy] PySide6 unavailable; GUI paint is impossible in this environment.", flush=True)
        print(json.dumps(payload, indent=2), flush=True)
        return 3 if offscreen_requested else 0
    app = QApplication.instance() or QApplication([sys.argv[0], *argv])
    window = CutiePyThemeWindow(theme, registry, debugger=debugger)
    try:
        if debugger is not None:
            debugger.attachApp(window)
            debugger.touchHeartbeat(reason="THEME-UI-READY", caller="CutiePyThemeWindow")
    except Exception as error:
        recordException("classes/_ui_system.py:build_theme_app.debugger", error, handled=True)
    window.show()
    if offscreen_requested:
        return _run_offscreen_paint_probe(app, window, argv, theme)
    return int(app.exec())


_GOLD_THEME_XML = r'''
<theme key="cutiepy_gold_glass" name="CutiePy Gold Glass" comp="assets/concept.png">
  <colors background="#F3D600" backgroundGradient="#FFF36A,#FFE300,#DDB800" panel="rgba(255,255,255,0.90)" panelBorder="#E0C43B" toolbar="rgba(255,255,255,0.30)" toolbarBorder="rgba(255,255,255,0.55)" statusbar="rgba(70,70,70,0.68)" text="#111827" muted="#64748B" accent="#0B63CE" />
  <font family="Segoe UI" size="10" weight="600" color="#111827" />
  <panel radius="14"><shadow color="rgba(0,0,0,0.34)" depth="14" blur="28" opacity="0.34" spread="9" x="0" y="8" strength="0.38" /></panel>
  <tooltip><font family="Segoe UI" size="10" weight="600" color="#FFFFFF" /></tooltip>
  <statusbar bevelLight="rgba(255,255,255,0.44)" bevelDark="rgba(0,0,0,0.46)"><font family="Segoe UI" size="10" weight="600" color="#FFFFFF" /></statusbar>
  <buttons>
    <normal icon="#0B63CE" iconAlpha="0.74" glow="#0B63CE" glowRadius="0" bevel="false" dropShadow="false" />
    <hover icon="#0B63CE" iconAlpha="1.0" glow="#0B63CE" glowRadius="10" bevel="true" dropShadow="true" />
    <selected icon="#FFFFFF" iconAlpha="1.0" glow="#0B63CE" glowRadius="18" bevel="true" dropShadow="true" />
  </buttons>
</theme>
'''

_RED_NEON_THEME_XML = r'''
<theme key="red_neon_terminal" name="Red Neon Terminal" comp="assets/concept.png">
  <colors background="#080000" backgroundGradient="#050000,#360000,#8A0000" panel="rgba(12,12,12,0.94)" panelBorder="#69FF00" toolbar="rgba(20,0,0,0.86)" toolbarBorder="rgba(105,255,0,0.42)" statusbar="rgba(15,15,15,0.92)" text="#EAFCE8" muted="#8AA88A" accent="#69FF00" />
  <font family="Consolas" size="10" weight="600" color="#EAFCE8" />
  <panel radius="12"><shadow color="rgba(105,255,0,0.38)" depth="18" blur="34" opacity="0.42" spread="12" x="0" y="0" strength="0.55" /></panel>
  <tooltip><font family="Consolas" size="10" weight="700" color="#69FF00" /></tooltip>
  <statusbar bevelLight="rgba(105,255,0,0.28)" bevelDark="rgba(0,0,0,0.92)"><font family="Consolas" size="10" weight="700" color="#69FF00" /></statusbar>
  <buttons>
    <normal icon="#69FF00" iconAlpha="0.72" glow="#69FF00" glowRadius="0" bevel="false" dropShadow="false" />
    <hover icon="#69FF00" iconAlpha="1.0" glow="#69FF00" glowRadius="12" bevel="true" dropShadow="true" />
    <selected icon="#FFFFFF" iconAlpha="1.0" glow="#69FF00" glowRadius="22" bevel="true" dropShadow="true" />
  </buttons>
</theme>
'''

_ICE_GLASS_THEME_XML = r'''
<theme key="ice_glass" name="Ice Glass" comp="assets/concept.png">
  <colors background="#EEF7FB" backgroundGradient="#FFFFFF,#EEF7FB,#CDEBFA" panel="rgba(255,255,255,0.72)" panelBorder="#A9D8EE" toolbar="rgba(255,255,255,0.50)" toolbarBorder="rgba(120,190,225,0.55)" statusbar="rgba(70,110,130,0.58)" text="#0F2433" muted="#4D6B7A" accent="#00B7FF" />
  <font family="Segoe UI" size="10" weight="600" color="#0F2433" />
  <panel radius="18"><shadow color="rgba(0,70,110,0.24)" depth="12" blur="32" opacity="0.30" spread="10" x="0" y="8" strength="0.32" /></panel>
  <tooltip><font family="Segoe UI" size="10" weight="600" color="#FFFFFF" /></tooltip>
  <statusbar bevelLight="rgba(255,255,255,0.70)" bevelDark="rgba(0,60,100,0.35)"><font family="Segoe UI" size="10" weight="600" color="#FFFFFF" /></statusbar>
  <buttons>
    <normal icon="#0076A8" iconAlpha="0.70" glow="#00B7FF" glowRadius="0" bevel="false" dropShadow="false" />
    <hover icon="#0076A8" iconAlpha="1.0" glow="#00B7FF" glowRadius="10" bevel="true" dropShadow="true" />
    <selected icon="#FFFFFF" iconAlpha="1.0" glow="#00B7FF" glowRadius="18" bevel="true" dropShadow="true" />
  </buttons>
</theme>
'''
