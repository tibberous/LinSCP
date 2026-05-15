"""Base modal dialog and CodeViewer (Prism syntax-highlighted code viewer)."""
from __future__ import annotations

import html
import json
import mimetypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Any

try:
    from ._webengine_logging import log_console, log_load_finished, log_loading_changed, log_render_terminated, log_certificate_error, webengine_log
except Exception:
    def webengine_log(*args, **kwargs): return ""
    def log_console(*args, **kwargs): return ""
    def log_load_finished(*args, **kwargs): return None
    def log_loading_changed(*args, **kwargs): return None
    def log_render_terminated(*args, **kwargs): return None
    def log_certificate_error(*args, **kwargs): return None

from PyQt6.QtCore import Qt, QSize, QUrl
from PyQt6.QtGui import QKeySequence, QShortcut, QAction, QIcon
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QWidget, QMenu, QApplication, QComboBox, QFileDialog,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
try:
    from ._tooltips import Tooltips
except Exception:
    Tooltips = None

_VENDOR = Path(__file__).resolve().parent.parent / "cutiepy.org" / "vendor" / "prismjs" / "prism"
_PRISM_JS   = _VENDOR / "prism.js"
_PRISM_CSS  = _VENDOR / "themes" / "prism-okaidia.css"



# ---------------------------------------------------------------------------
# Attachment modal helpers
# ---------------------------------------------------------------------------

@dataclass
class Attachment:
    """UI-safe file attachment record used by modal/input attachment controls.

    QFileDialog returns file paths; model providers receive neutral dictionaries.
    This class keeps both worlds together so the UI can show/remove attachments
    before the prompt is sent.
    """
    path: str = ""
    name: str = "file"
    mime: str = ""
    kind: str = "file"
    text: str = ""
    data: Any = None
    size: int = 0
    source: str = "ui"

    @classmethod
    def from_path(cls, path: str | Path) -> "Attachment":
        p = Path(str(path or "")).expanduser()
        name = p.name or "file"
        mime = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        suffix = p.suffix.lower()
        kind = "image" if mime.startswith("image/") else ("pdf" if suffix == ".pdf" or mime == "application/pdf" else ("text" if mime.startswith("text/") else "file"))
        size = 0
        try:
            size = int(p.stat().st_size) if p.exists() else 0
        except Exception:
            size = 0
        return cls(path=str(p), name=name, mime=mime, kind=kind, size=size)

    @classmethod
    def choose_files(cls, parent: Optional[QWidget] = None, start_dir: str | Path = "", caption: str = "Attach Files") -> list["Attachment"]:
        files, _ = QFileDialog.getOpenFileNames(
            parent,
            caption,
            str(start_dir or Path.cwd()),
            "Supported Files (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.pdf *.txt *.md *.py *.php *.js *.ts *.html *.htm *.css *.json *.xml *.csv *.ini *.conf *.yaml *.yml *.sql *.log);;All Files (*.*)",
        )
        return [cls.from_path(item) for item in list(files or [])]

    def label(self) -> str:
        suffix = f" ({self.size} bytes)" if self.size else ""
        return f"{self.name}{suffix}"

    def to_dict(self) -> dict[str, Any]:
        payload = {"kind": self.kind or "file", "name": self.name or "file", "mime": self.mime or "", "path": self.path or ""}
        if self.text:
            payload["text"] = self.text
        if self.data is not None:
            payload["data"] = self.data
        if self.size:
            payload["size"] = int(self.size)
        return payload


class AttachmentComboBox(QComboBox):
    """Dropdown attached-file display. Double-clicking an item unattaches it."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("attachmentComboBox")
        self.setEditable(False)
        self.setMinimumWidth(180)
        self.setToolTip("Attached files. Double-click an item to unattach it.")
        try:
            self.view().doubleClicked.connect(self._remove_index)
        except Exception:
            pass
        self.refresh_placeholder()

    def refresh_placeholder(self) -> None:
        if self.count() <= 0:
            self.addItem("No attachments", None)
            self.setEnabled(False)
        else:
            self.setEnabled(True)

    def clear_attachments(self) -> None:
        self.clear()
        self.refresh_placeholder()

    def attachments(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for i in range(self.count()):
            value = self.itemData(i)
            if isinstance(value, dict):
                rows.append(dict(value))
        return rows

    def set_attachments(self, rows: list[dict[str, Any]]) -> None:
        self.clear()
        for row in list(rows or []):
            self.add_attachment(row)
        if self.count() <= 0:
            self.refresh_placeholder()

    def add_attachment(self, row: dict[str, Any] | Attachment) -> None:
        if self.count() == 1 and self.itemData(0) is None:
            self.clear()
        payload = row.to_dict() if isinstance(row, Attachment) else dict(row or {})
        name = str(payload.get("name") or payload.get("filename") or payload.get("path") or "file")
        size = payload.get("size") or 0
        try:
            size_text = f" ({int(size)} bytes)" if int(size or 0) > 0 else ""
        except Exception:
            size_text = ""
        self.addItem(f"📎 {name}{size_text}", payload)
        self.setEnabled(True)

    def remove_current_attachment(self) -> dict[str, Any] | None:
        index = self.currentIndex()
        if index < 0:
            return None
        value = self.itemData(index)
        self.removeItem(index)
        if self.count() <= 0:
            self.refresh_placeholder()
        return dict(value) if isinstance(value, dict) else None

    def _remove_index(self, index) -> None:
        try:
            row = int(index.row())
        except Exception:
            row = self.currentIndex()
        if row < 0:
            return
        self.setCurrentIndex(row)
        self.remove_current_attachment()

# ---------------------------------------------------------------------------
# DialogBase
# ---------------------------------------------------------------------------

class DialogBase(QDialog):
    """Frameless modal with a dark title bar, close button, and Esc shortcut."""

    def __init__(self, title: str = "", parent: Optional[QWidget] = None,
                 width: int = 820, height: int = 560) -> None:
        super().__init__(parent, Qt.WindowType.Dialog)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(width, height)
        self.setMinimumSize(400, 300)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)

        # Title bar
        self._titleBar = QWidget()
        self._titleBar.setFixedHeight(36)
        self._titleBar.setStyleSheet(
            "background:#1a1a2e; border-bottom:1px solid #2a2a4a;"
        )
        tb_lay = QHBoxLayout(self._titleBar)
        tb_lay.setContentsMargins(12, 0, 8, 0)
        tb_lay.setSpacing(6)

        self._titleLabel = QLabel(title)
        self._titleLabel.setStyleSheet("color:#c8c8e8; font-weight:600; font-size:10pt;")
        tb_lay.addWidget(self._titleLabel, 1)

        self._closeBtn = QPushButton("✕")
        self._closeBtn.setFixedSize(28, 28)
        self._closeBtn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._closeBtn.setStyleSheet(
            "QPushButton{background:transparent;color:#4d9de0;border:none;font-size:13pt;font-weight:bold;}"
            "QPushButton:hover{color:#fff;background:#1a4a8a;border-radius:5px;}"
        )
        if Tooltips is not None:
            Tooltips.set(self._closeBtn, 'close')
        try:
            icon_path = Path(__file__).resolve().parent.parent / 'assets' / 'icons' / 'x.svg'
            if icon_path.exists():
                self._closeBtn.setIcon(QIcon(str(icon_path)))
        except Exception:
            pass
        self._closeBtn.clicked.connect(self.reject)
        tb_lay.addWidget(self._closeBtn)

        self._root.addWidget(self._titleBar)

        # Content area — subclasses populate this
        self._content = QWidget()
        self._content.setStyleSheet("background:#0d1117;")
        self._contentLayout = QVBoxLayout(self._content)
        self._contentLayout.setContentsMargins(0, 0, 0, 0)
        self._root.addWidget(self._content, 1)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.reject)

    def setTitle(self, title: str) -> None:
        self._titleLabel.setText(title)
        self.setWindowTitle(title)

    def contentLayout(self) -> QVBoxLayout:
        return self._contentLayout


# ---------------------------------------------------------------------------
# CodeViewer
# ---------------------------------------------------------------------------

def _read_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _build_html(code: str, language: str) -> str:
    prism_js  = _read_file(_PRISM_JS)
    prism_css = _read_file(_PRISM_CSS)
    escaped   = html.escape(code)
    lang_cls  = f"language-{language}" if language else "language-none"
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
{prism_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  background: #0d1117;
  font-family: 'CutiePy PS Color', 'Cascadia Code', Consolas, monospace;
  font-size: 13px;
  line-height: 1.6;
  color: #c9d1d9;
}}
pre[class*="language-"] {{
  margin: 0;
  padding: 16px 20px;
  background: #0d1117 !important;
  border-radius: 0;
  min-height: 100vh;
  overflow: auto;
}}
code[class*="language-"] {{
  font-family: inherit;
  font-size: inherit;
}}
::-webkit-scrollbar {{ width: 8px; height: 8px; }}
::-webkit-scrollbar-track {{ background: #0d1117; }}
::-webkit-scrollbar-thumb {{ background: #30363d; border-radius: 4px; }}
</style>
</head>
<body>
<pre class="{lang_cls}"><code class="{lang_cls}">{escaped}</code></pre>
<script>{prism_js}</script>
</body>
</html>"""


class _CodePage(QWebEnginePage):
    def __init__(self, viewer: 'CodeViewer', parent=None, surface: str = 'CodeViewer'):
        super().__init__(parent)
        self._viewer = viewer
        self._surface = str(surface or 'CodeViewer')
        for signal_name, handler in (
            ('loadFinished', self._on_load_finished),
            ('loadingChanged', self._on_loading_changed),
            ('renderProcessTerminated', self._on_render_terminated),
            ('certificateError', self._on_certificate_error),
        ):
            try:
                getattr(self, signal_name).connect(handler)
            except Exception as error:
                webengine_log(self._surface, 'SIGNAL', f'could not connect {signal_name}: {type(error).__name__}: {error}')

    def contextMenuEvent(self, event):
        pass  # handled by the view

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
        log_console(self._surface, level, str(message or ''), int(lineNumber or 0), str(sourceID or ''))
        try:
            return super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)
        except Exception:
            return None

    def _on_load_finished(self, ok):
        log_load_finished(self._surface, ok)

    def _on_loading_changed(self, loading_info):
        log_loading_changed(self._surface, loading_info)

    def _on_render_terminated(self, termination_status, exit_code):
        log_render_terminated(self._surface, termination_status, exit_code)

    def _on_certificate_error(self, certificate_error):
        log_certificate_error(self._surface, certificate_error)


class _CodeView(QWebEngineView):
    def __init__(self, viewer: 'CodeViewer', parent=None):
        super().__init__(parent)
        self._viewer = viewer
        try:
            self.setPage(_CodePage(viewer, self, surface='CodeViewer'))
        except Exception as error:
            webengine_log('CodeViewer', 'PAGE', f'failed to install logging page: {type(error).__name__}: {error}')
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)

    def _show_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#0d1117;color:#58a6ff;border:1px solid #2a5fa0;padding:4px;}"
            "QMenu::item{padding:6px 20px 6px 10px;border-radius:3px;}"
            "QMenu::item:selected{background:#1a3a6a;color:#fff;}"
            "QMenu::separator{height:1px;background:#2a5fa0;margin:3px 8px;}"
        )
        act_copy = QAction("📋  Copy", self)  # // localized
        act_copy.triggered.connect(lambda: self.page().triggerAction(QWebEnginePage.WebAction.Copy))

        act_copy_all = QAction("📑  Copy All", self)  # // localized
        act_copy_all.triggered.connect(self._viewer.copyAll)

        act_source = QAction("🔍  View Source", self)  # // localized
        act_source.triggered.connect(self._view_source)

        act_print = QAction("🖨️  Print…", self)  # // localized
        act_print.triggered.connect(self._print)

        menu.addAction(act_copy)
        menu.addAction(act_copy_all)
        menu.addSeparator()
        menu.addAction(act_source)
        menu.addAction(act_print)
        menu.exec(self.mapToGlobal(pos))

    def _view_source(self):
        self.page().toHtml(self._open_source_window)

    def _open_source_window(self, src: str):
        w = QWebEngineView()
        try:
            w.setPage(_CodePage(self._viewer, w, surface='CodeViewer.Source'))
        except Exception as error:
            webengine_log('CodeViewer.Source', 'PAGE', f'failed to install logging page: {type(error).__name__}: {error}')
        w.setWindowTitle("Code Viewer — Page Source")  # // localized
        w.resize(900, 600)
        w.setPlainText(src)
        w.show()
        if not hasattr(self, "_src_wins"):
            self._src_wins = []
        self._src_wins.append(w)

    def _print(self):
        printer = QPrinter()
        dlg = QPrintDialog(printer, self)
        if dlg.exec():
            self.page().print(printer, lambda ok: None)


class CodeViewer(DialogBase):
    """Modal dialog that displays syntax-highlighted code via Prism.js."""

    def __init__(self, code: str = "", language: str = "python",
                 title: str = "Code Viewer",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(title=title, parent=parent, width=900, height=620)
        self._code = code
        self._language = language

        # Toolbar
        toolbar = QWidget()
        toolbar.setFixedHeight(32)
        toolbar.setStyleSheet("background:#161b22; border-bottom:1px solid #2a2a4a;")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(10, 0, 10, 0)
        tb.setSpacing(6)

        self._langLabel = QLabel(language or "plain")
        self._langLabel.setStyleSheet("color:#58a6ff; font-size:9pt;")
        tb.addWidget(self._langLabel)
        tb.addStretch(1)

        copy_btn = QPushButton("📋  Copy")  # // localized
        copy_btn.setFixedHeight(24)
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setStyleSheet(
            "QPushButton{background:#1a3a6a;color:#58a6ff;border:1px solid #2a5fa0;"
            "border-radius:4px;padding:0 12px;font-size:9pt;}"
            "QPushButton:hover{background:#2a5fa0;color:#fff;}"
        )
        copy_btn.clicked.connect(self.copyAll)
        tb.addWidget(copy_btn)

        self.contentLayout().addWidget(toolbar)

        # Web view
        self._webView = _CodeView(self)
        self._webView.setHtml(_build_html(code, language))
        self.contentLayout().addWidget(self._webView, 1)

    def setCode(self, code: str, language: str = "") -> None:
        self._code = code
        if language:
            self._language = language
            self._langLabel.setText(language)
        self._webView.setHtml(_build_html(self._code, self._language))

    def copyAll(self) -> None:
        QApplication.clipboard().setText(self._code)

    @staticmethod
    def show_code(code: str, language: str = "python",
                  title: str = "Code Viewer",
                  parent: Optional[QWidget] = None) -> None:
        dlg = CodeViewer(code=code, language=language, title=title, parent=parent)
        dlg.exec()
