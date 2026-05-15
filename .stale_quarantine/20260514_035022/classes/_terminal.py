"""FlatLine Terminal — Qt console window.

The launcher starts this as a child process and pipes stdout/stderr into it.
It must not be PyQt6-only: CutiePy normally ships around PySide6, while some
older experiments used PyQt6.  This module now tries PySide6 first, then PyQt6,
and falls back from QWebEngineView to QTextEdit so a missing WebEngine add-on
cannot create a dead blank terminal window.
"""
from __future__ import annotations

import html
import re
import sys
import threading  # thread-ok: guarded IO lock/stdin bridge, not app work
from typing import Any

try:
    from ._webengine_logging import log_console, log_load_finished, log_loading_changed, log_render_terminated, log_certificate_error, webengine_log
except Exception:
    try:
        from classes._webengine_logging import log_console, log_load_finished, log_loading_changed, log_render_terminated, log_certificate_error, webengine_log
    except Exception:
        def webengine_log(*args, **kwargs): return ""
        def log_console(*args, **kwargs): return ""
        def log_load_finished(*args, **kwargs): return None
        def log_loading_changed(*args, **kwargs): return None
        def log_render_terminated(*args, **kwargs): return None
        def log_certificate_error(*args, **kwargs): return None

QT_BINDING = ""
QWebEngineView = None
QWebEnginePage = None
QPrinter = None
QPrintDialog = None

try:  # Prefer the app's primary Qt binding.
    from PySide6.QtCore import Qt, QTimer, Signal, QObject  # type: ignore
    from PySide6.QtGui import QFont, QIcon, QAction, QTextCursor  # type: ignore
    from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QMenu, QTextEdit  # type: ignore
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView as _QWebEngineView  # type: ignore
        from PySide6.QtWebEngineCore import QWebEnginePage as _QWebEnginePage  # type: ignore
        QWebEngineView = _QWebEngineView
        QWebEnginePage = _QWebEnginePage
    except Exception:
        QWebEngineView = None
        QWebEnginePage = None
    try:
        from PySide6.QtPrintSupport import QPrinter as _QPrinter, QPrintDialog as _QPrintDialog  # type: ignore
        QPrinter = _QPrinter
        QPrintDialog = _QPrintDialog
    except Exception:
        QPrinter = None
        QPrintDialog = None
    QT_BINDING = "PySide6"
except Exception as _pyside_error:
    try:
        from PyQt6.QtCore import Qt, QTimer, pyqtSignal as Signal, QObject  # type: ignore
        from PyQt6.QtGui import QFont, QIcon, QAction, QTextCursor  # type: ignore
        from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QMenu, QTextEdit  # type: ignore
        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView as _QWebEngineView  # type: ignore
            from PyQt6.QtWebEngineCore import QWebEnginePage as _QWebEnginePage  # type: ignore
            QWebEngineView = _QWebEngineView
            QWebEnginePage = _QWebEnginePage
        except Exception:
            QWebEngineView = None
            QWebEnginePage = None
        try:
            from PyQt6.QtPrintSupport import QPrinter as _QPrinter, QPrintDialog as _QPrintDialog  # type: ignore
            QPrinter = _QPrinter
            QPrintDialog = _QPrintDialog
        except Exception:
            QPrinter = None
            QPrintDialog = None
        QT_BINDING = "PyQt6"
    except Exception as _pyqt_error:
        sys.stderr.write(
            "FlatLine Terminal unavailable: neither PySide6 nor PyQt6 QtWidgets could be imported. "
            f"PySide6={type(_pyside_error).__name__}: {_pyside_error}; "
            f"PyQt6={type(_pyqt_error).__name__}: {_pyqt_error}\n"
        )
        sys.stderr.flush()
        raise SystemExit(1)


_ANSI_FG = {
    30: '#1e1e1e', 31: '#e06c75', 32: '#98c379', 33: '#e5c07b',
    34: '#61afef', 35: '#c678dd', 36: '#56b6c2', 37: '#abb2bf',
    90: '#5c6370', 91: '#ff6b81', 92: '#b5f0a0', 93: '#ffd580',
    94: '#88d4ff', 95: '#e0a0ff', 96: '#88ffee', 97: '#ffffff',
}
_ESC_RE = re.compile(r'\x1b\[([0-9;]*)m')


def _html_escape(s: str) -> str:
    return html.escape(str(s or ''), quote=False)


def _ansi_to_html(text: str) -> str:
    result: list[str] = []
    open_spans = 0
    pos = 0
    for match in _ESC_RE.finditer(str(text or '')):
        chunk = text[pos:match.start()]
        if chunk:
            result.append(_html_escape(chunk))
        pos = match.end()
        codes = [int(c) for c in match.group(1).split(';') if c] if match.group(1) else [0]
        styles: list[str] = []
        for code in codes:
            if code == 0:
                if open_spans:
                    result.append('</span>' * open_spans)
                    open_spans = 0
            elif code == 1:
                styles.append('font-weight:bold')
            elif code == 38 and '2' in match.group(1).split(';'):
                # Basic 24-bit ANSI support for SUCCESS #1F1; parsing below is permissive.
                parts = [p for p in match.group(1).split(';') if p]
                try:
                    idx = parts.index('2')
                    r, g, b = int(parts[idx + 1]), int(parts[idx + 2]), int(parts[idx + 3])
                    styles.append(f'color:rgb({r},{g},{b})')
                except Exception:
                    pass
            elif code in _ANSI_FG:
                styles.append(f'color:{_ANSI_FG[code]}')
        if styles:
            result.append(f'<span style="{";".join(styles)}">')
            open_spans += 1
    tail = text[pos:]
    if tail:
        result.append(_html_escape(tail))
    if open_spans:
        result.append('</span>' * open_spans)
    return ''.join(result)


class _Bridge(QObject):
    lineReceived = Signal(str)

    def emit_line(self, line: str) -> None:
        self.lineReceived.emit(line)


_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background:#012456; color:#f1f1f1; font-family:'CutiePy PS Color','Cascadia Code','Consolas',monospace; font-size:14px; line-height:1.5; padding:8px 12px; overflow-x:hidden; word-break:break-all; }
#output { white-space:pre-wrap; }
.cursor { display:inline-block; width:8px; height:1.1em; background:#f1f1f1; vertical-align:text-bottom; animation:blink 1s step-start infinite; }
@keyframes blink { 50% { opacity:0; } }
::-webkit-scrollbar { width:6px; } ::-webkit-scrollbar-track { background:#012456; } ::-webkit-scrollbar-thumb { background:#3a5fa0; border-radius:3px; }
</style></head><body><div id="output"></div><span class="cursor"></span><script>
function appendLine(html) { var out = document.getElementById('output'); out.innerHTML += html + '\\n'; window.scrollTo(0, document.body.scrollHeight); }
</script></body></html>
"""


if QWebEnginePage is not None:
    class _TerminalPage(QWebEnginePage):  # type: ignore[misc,valid-type]
        def __init__(self, surface: str = 'FlatLineTerminal', parent=None):
            super().__init__(parent)
            self._surface = str(surface or 'FlatLineTerminal')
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
            pass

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
else:
    class _TerminalPage:  # type: ignore[no-redef]
        pass


if QWebEngineView is not None:
    class _TerminalView(QWebEngineView):  # type: ignore[misc,valid-type]
        def __init__(self, win: 'FlatlineTerminal', parent=None):
            super().__init__(parent)
            self._win = win
            try:
                self.setPage(_TerminalPage('FlatLineTerminal', self))
            except Exception as error:
                webengine_log('FlatLineTerminal', 'PAGE', f'failed to install logging page: {type(error).__name__}: {error}')
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.customContextMenuRequested.connect(self._show_menu)

        def _show_menu(self, pos):
            menu = QMenu(self)
            menu.setStyleSheet("QMenu{background:#012456;color:#58a6ff;border:1px solid #3a5fa0;padding:4px;}QMenu::item{padding:6px 20px 6px 10px;border-radius:3px;}QMenu::item:selected{background:#1a3a6a;color:#fff;}")
            if QWebEnginePage is not None:
                act_copy = QAction('Copy', self)
                act_copy.triggered.connect(lambda: self.page().triggerAction(QWebEnginePage.WebAction.Copy))
                menu.addAction(act_copy)
            act_source = QAction('View Source', self)
            act_source.triggered.connect(self._view_source)
            menu.addAction(act_source)
            if QPrinter is not None and QPrintDialog is not None:
                act_print = QAction('Print...', self)
                act_print.triggered.connect(self._print)
                menu.addAction(act_print)
            menu.exec(self.mapToGlobal(pos))

        def _view_source(self):
            self.page().toHtml(self._open_source_window)

        def _open_source_window(self, source_html: str):
            src_view = QWebEngineView()
            try:
                src_view.setPage(_TerminalPage('FlatLineTerminal.Source', src_view))
            except Exception as error:
                webengine_log('FlatLineTerminal.Source', 'PAGE', f'failed to install logging page: {type(error).__name__}: {error}')
            src_view.setWindowTitle('FlatLine Terminal - Page Source')
            src_view.resize(900, 600)
            src_view.setHtml(f'<pre style="background:#0d1117;color:#c9d1d9;padding:16px;font-family:monospace;font-size:13px">{html.escape(source_html)}</pre>')
            src_view.show()
            if not hasattr(self, '_src_windows'):
                self._src_windows = []
            self._src_windows.append(src_view)

        def _print(self):
            if QPrinter is None or QPrintDialog is None:
                return
            printer = QPrinter()
            dlg = QPrintDialog(printer, self)
            if dlg.exec():
                self.page().print(printer, lambda ok: None)
else:
    class _TerminalView(QTextEdit):  # type: ignore[no-redef]
        def __init__(self, win: 'FlatlineTerminal', parent=None):
            super().__init__(parent)
            self._win = win
            self.setReadOnly(True)
            self.setAcceptRichText(True)
            self.setStyleSheet("QTextEdit{background:#012456;color:#f1f1f1;border:0;font-family:'Cascadia Code','Consolas',monospace;font-size:14px;padding:8px;}")

        def appendHtmlLine(self, html_line: str) -> None:
            self.moveCursor(QTextCursor.MoveOperation.End)
            self.insertHtml(str(html_line or '') + '<br>')
            self.moveCursor(QTextCursor.MoveOperation.End)


class FlatlineTerminal(QMainWindow):
    def __init__(self, title: str = 'FlatLine Terminal') -> None:
        super().__init__()
        self.setWindowTitle(f'{title} ({QT_BINDING})')
        self.resize(900, 600)
        self._bridge = _Bridge()
        self._bridge.lineReceived.connect(self._on_line)
        self._view = _TerminalView(self)
        if QWebEngineView is not None:
            self._view.setHtml(_HTML_TEMPLATE)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.setCentralWidget(central)
        self._pending: list[str] = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(30)
        self._flush_timer.timeout.connect(self._flush_pending)
        self._flush_timer.start()

    def _on_line(self, raw: str) -> None:
        self._pending.append(_ansi_to_html(raw))

    def _flush_pending(self) -> None:
        if not self._pending:
            return
        batch = self._pending[:]
        self._pending.clear()
        combined = '<br>'.join(batch)
        if QWebEngineView is not None:
            escaped = combined.replace('\\', '\\\\').replace('`', '\\`')
            self._view.page().runJavaScript(f'appendLine(`{escaped}`)')
        else:
            self._view.appendHtmlLine(combined)

    def start_stdin_reader(self) -> None:
        bridge = self._bridge

        def _read() -> None:
            try:
                import io
                stdin = io.TextIOWrapper(sys.stdin.buffer, encoding='utf-8', errors='replace')
                for raw_line in stdin:
                    bridge.emit_line(raw_line.rstrip('\n'))
            except Exception:
                pass

        thread = threading.Thread(target=_read, daemon=True, name='terminal-stdin')  # thread-ok
        thread.start()


def main() -> None:
    wait_ready = '--wait-ready' in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName('FlatLine Terminal')
    win = FlatlineTerminal()
    win.show()

    if wait_ready:
        def _signal_ready() -> None:
            sys.stdout.write('READY\n')
            sys.stdout.flush()
            win.start_stdin_reader()
        QTimer.singleShot(200, _signal_ready)
    else:
        win.start_stdin_reader()

    raise SystemExit(app.exec())  # phase-architecture-ok lifecycle-bypass-ok: terminal child owns its final Qt event loop


if __name__ == '__main__':
    main()
