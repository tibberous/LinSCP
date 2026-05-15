#!/usr/bin/env python3
# GOOD

"""
cutiepy.py — CutiePy Qt runtime and data layer.

This is the current live entrypoint for the desktop application.
start.py bootstraps dependencies and launches this file directly.

Usage:
  python start.py
  python cutiepy.py [SECONDS]

SECONDS is an optional autoprompt interval passed into the CutiePie runtime.
"""

import os, sys
import importlib
import urllib.parse
from typing import Any as _EarlyAny, cast as _early_cast
try:
    from classes import _exception_recording as _cutie_exception_recording
    recordException = _early_cast(_EarlyAny, getattr(_cutie_exception_recording, 'recordException'))
    installExceptionRecorderBuiltin = _early_cast(_EarlyAny, getattr(_cutie_exception_recording, 'installExceptionRecorderBuiltin'))
    installExceptionRecorderBuiltin()
except Exception:
    def _fallbackRecordException(context: str, error=None, **_kwargs) -> int:
        try:
            print(f"[WARN:recordException-unavailable] {context}: {type(error).__name__ if error is not None else 'Exception'}: {error}", file=sys.stderr, flush=True)
        except Exception:
            pass
        return 0
    recordException = _early_cast(_EarlyAny, _fallbackRecordException)

try:
    from classes._print_transport import (
        installPrintTransport as _installPrintTransport,
        statusWord as printStatusWord,
        printStatus as printSuccessFailedStatus,
    )
    _installPrintTransport(os.environ.get('CUTIEPY_ROOT_DIR') or os.path.dirname(os.path.abspath(__file__)))
except Exception:
    def printStatusWord(ok: bool, *, bang: bool = True) -> str:
        return ('\x1b[1;38;2;17;255;17mSUCCESS' if ok else '\x1b[1;38;2;255;17;17mFAILED') + ('!' if bang else '') + '\x1b[0m'
    def printSuccessFailedStatus(ok: bool, *, prefix: str = '', suffix: str = '', bang: bool = True, file=None, flush: bool = True) -> None:
        print(f'{prefix}{printStatusWord(ok, bang=bang)}{suffix}', file=file or sys.stdout, flush=flush)

_EARLY_ARGV = [str(token or "").strip().lower() for token in list(sys.argv or [])[1:] if str(token or "").strip()]
_EARLY_HEADLESS_FLAGS = {"--headless", "-headless", "/headless", "headless"}
_EARLY_OFFSCREEN_FLAGS = {"--offscreen", "-offscreen", "/offscreen", "offscreen"}
_EARLY_TRACE_FLAGS = {"--trace", "-trace", "/trace", "trace", "--mtrace", "-mtrace", "/mtrace", "mtrace", "--verbose-trace", "-verbose-trace", "/verbose-trace", "verbose-trace", "--trace-verbose", "-trace-verbose", "/trace-verbose", "trace-verbose"}
_EARLY_VERBOSE_TRACE_FLAGS = {"--verbose-trace", "-verbose-trace", "/verbose-trace", "verbose-trace", "--trace-verbose", "-trace-verbose", "/trace-verbose", "trace-verbose", "--mtrace", "-mtrace", "/mtrace", "mtrace"}
HEADLESS = bool(os.environ.get('CUTIEPY_HEADLESS') or any(token in _EARLY_HEADLESS_FLAGS for token in _EARLY_ARGV))
OFFSCREEN = bool(os.environ.get('FLATLINE_OFFSCREEN') or any(token in _EARLY_OFFSCREEN_FLAGS for token in _EARLY_ARGV))
if HEADLESS:
    os.environ['CUTIEPY_HEADLESS'] = '1'
if OFFSCREEN:
    os.environ['FLATLINE_OFFSCREEN'] = '1'
if HEADLESS or OFFSCREEN:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    os.environ.setdefault('QTWEBENGINE_DISABLE_SANDBOX', '1')
    flags = os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '').strip()
    for flag in ('--no-sandbox', '--disable-gpu'):
        if flag not in flags.split():
            flags = (flags + ' ' + flag).strip()
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = flags
if any(token in _EARLY_TRACE_FLAGS for token in _EARLY_ARGV):
    os.environ.setdefault('CUTIEPY_TRACE_ENABLED', '1')
if any(token in _EARLY_VERBOSE_TRACE_FLAGS for token in _EARLY_ARGV):
    os.environ.setdefault('CUTIEPY_TRACE_ENABLED', '1')
    os.environ.setdefault('CUTIEPY_TRACE_VERBOSE', '1')
if any(token in {"--debugger-query-surfaces", "-debugger-query-surfaces", "/debugger-query-surfaces", "debugger-query-surfaces"} for token in _EARLY_ARGV):
    print("heartbeat vardump poll debugger-exec-command debugger-cron-command accepts-proxy")
    raise SystemExit(0)

import multiprocessing as _cprocess
import json, hashlib, tempfile, time, math, html, re, base64, datetime, atexit
import signal
from pathlib import Path as _CutiePyTracePath
Path = _CutiePyTracePath


class CutiePyTraceConfig:
    """Small config facade used before the main CutiePy app is constructed."""
    COMMENT_PREFIXES = ('#', '//', '--', ';', '<!--')

    def __init__(self, path=None):
        self.path = Path(path or os.environ.get('CUTIEPY_CONFIG_PATH') or (Path.cwd() / 'config.ini')).resolve()
        self.values = {}
        self.load()

    @staticmethod
    def _stripBlockComments(text):
        payload = str(text or '')
        payload = re.sub(r'/\*.*?\*/', '', payload, flags=re.S)
        payload = re.sub(r'<!--.*?-->', '', payload, flags=re.S)
        payload = re.sub(r'(?ms)^\s*=pod\b.*?^\s*=cut\b.*?(?:\n|$)', '', payload)
        payload = re.sub(r'(?ms)^\s*=begin\s+([^\r\n]+).*?^\s*=end\s+\1\s*(?:\n|$)', '', payload)
        payload = re.sub(r'(?m)^\s*=(?:for|head\d)\b.*(?:\n|$)', '', payload)
        return payload

    @classmethod
    def _stripLineComment(cls, line):
        text = str(line or '')
        quote = None
        index = 0
        while index < len(text):
            ch = text[index]
            if ch in {'"', "'"}:
                quote = None if quote == ch else (ch if quote is None else quote)
            if quote is None:
                for prefix in cls.COMMENT_PREFIXES:
                    if text.startswith(prefix, index) and (index == 0 or text[index - 1].isspace()):
                        return text[:index]
            index += 1
        return text

    @staticmethod
    def _splitKeyValue(line):
        for separator in ('=', ':', '\t', ','):
            if separator in line:
                key, value = line.split(separator, 1)
                return key.strip(), value.strip()
        parts = line.split(None, 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
        return '', ''

    def load(self):
        self.values = {}
        currentSection = 'default'
        try:
            if not self.path.exists():
                return self
            text = self._stripBlockComments(self.path.read_text(encoding='utf-8', errors='replace'))
            for rawLine in text.splitlines():
                line = self._stripLineComment(rawLine).strip()
                if not line:
                    continue
                if line.startswith('[') and ']' in line:
                    currentSection = line[1:line.index(']')].strip().lower() or 'default'
                    continue
                key, value = self._splitKeyValue(line)
                if not key:
                    continue
                section = self.values.setdefault(currentSection, {})
                section[key.lower()] = value.strip().strip('\"').strip("'")
        except Exception as error:
            try:
                print(f'[WARN:trace-config] failed to read {self.path}: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
            except Exception:
                pass
        return self

    def get(self, section, key, default=''):
        sectionPayload = self.values.get(str(section or '').strip().lower(), {})
        return str(sectionPayload.get(str(key or '').strip().lower(), default) or default)

    def getInt(self, section, key, default=0):
        raw = self.get(section, key, str(default)).strip()
        try:
            return int(raw)
        except Exception:
            return int(default)


class CutiePyExecutionTracer:
    DEFAULT_BUFFER_SIZE = 50
    VERBOSE_MARKER = '__CUTIEPY_TRACE_VERBOSE__|'

    def __init__(self):
        config = CutiePyTraceConfig()
        self.enabled = os.environ.get('CUTIEPY_TRACE_ENABLED') == '1'
        self.verbose = os.environ.get('CUTIEPY_TRACE_VERBOSE') == '1'
        self.verboseTimestamps = os.environ.get('CUTIEPY_TRACE_VERBOSE_RT') == '1'
        self.verboseLive = str(os.environ.get('CUTIEPY_TRACE_VERBOSE_LIVE', '0') or '0').strip().lower() in {'1', 'true', 'yes', 'on', 'live'}
        self.sourcePath = Path(os.environ.get('CUTIEPY_TRACE_SOURCE_PATH') or __file__).resolve()
        thisPath = Path(__file__).resolve()
        if self.sourcePath.name != thisPath.name:
            self.sourcePath = thisPath
        baseDir = Path(os.environ.get('CUTIEPY_BASE_DIR') or os.getcwd()).resolve()
        self.logPath = Path(os.environ.get('CUTIEPY_TRACE_LOG_PATH') or (baseDir / 'logs' / 'trace.log')).resolve()
        self.fullLogPath = Path(os.environ.get('CUTIEPY_TRACE_FULL_LOG_PATH') or (baseDir / 'logs' / 'trace-full.log')).resolve()
        verboseRaw = str(os.environ.get('CUTIEPY_TRACE_VERBOSE_FILE_PATH') or '').strip()
        self.verboseFilePath = Path(verboseRaw).resolve() if verboseRaw else (baseDir / 'verbose.py').resolve()
        self.tsLogPath = Path(os.environ.get('CUTIEPY_TRACE_TS_LOG_PATH') or (baseDir / 'logs' / 'ts.log')).resolve()
        envBufferSize = str(os.environ.get('CUTIEPY_TRACE_BUFFER_SIZE') or '').strip()
        configBufferSize = config.getInt('trace', 'buffer_size', self.DEFAULT_BUFFER_SIZE)
        try:
            self.bufferSize = max(1, int(envBufferSize or configBufferSize or self.DEFAULT_BUFFER_SIZE))
        except Exception:
            self.bufferSize = self.DEFAULT_BUFFER_SIZE
        self.sourceLines = []
        self.coveredLines = set()
        self.logHandle = None
        self.fullLogHandle = None
        self.verboseFileHandle = None
        self.tsLogHandle = None
        self.logBuffer = []
        self.fullLogBuffer = []
        self.verboseFileBuffer = []
        self.tsLogBuffer = []
        self.installed = False
        self.lastRecordedLine = None
        self.eventCount = 0
        self.startLine = 0
        self.startTime = time.time()
        self.lock = _cprocess.RLock()
        self.previousExcepthook = None
        self.previousSignalHandlers = {}

    def loadSource(self):
        try:
            self.sourceLines = self.sourcePath.read_text(encoding='utf-8', errors='replace').splitlines()
        except Exception as error:
            self.sourceLines = []
            try:
                print(f'[WARN:trace] failed to read source {self.sourcePath}: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
            except Exception:
                pass

    def _openHandle(self, path, header):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = path.open('w', encoding='utf-8', errors='replace')
            handle.write(header)
            handle.flush()
            return handle
        except Exception as error:
            try:
                print(f'[WARN:trace] failed to open {path}: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
            except Exception:
                pass
            return None

    def openHandles(self):
        timestamp = datetime.datetime.now().astimezone().isoformat()
        pid = os.getpid()
        header = f'# CutiePy execution trace\n# source={self.sourcePath}\n# pid={pid}\n# timestamp={timestamp}\n# buffer_size_lines={self.bufferSize}\n\n'
        if self.enabled:
            self.logHandle = self._openHandle(self.logPath, header + '# compact unique line coverage\n')
            self.fullLogHandle = self._openHandle(self.fullLogPath, header + '# full execution-order line events\n')
        if self.verbose:
            verboseHeader = '# FlatLineDebugger verbose execution trace\n' + f'# source={self.sourcePath}\n# pid={pid}\n# timestamp={timestamp}\n# buffer_size_lines={self.bufferSize}\n# Each source line below executed in callback order.\n\n'
            self.verboseFileHandle = self._openHandle(self.verboseFilePath, verboseHeader)
        if self.verboseTimestamps:
            self.tsLogHandle = self._openHandle(self.tsLogPath, header + '# event_count,line,elapsed_seconds,epoch_seconds\n')

    def install(self):
        if not (self.enabled or self.verbose or self.verboseTimestamps):
            return False
        if self.installed:
            return True
        self.loadSource()
        self.openHandles()
        self.previousExcepthook = sys.excepthook
        sys.excepthook = self._excepthook  # monkeypatch-ok: debugger exception hook
        atexit.register(self.finalize)
        self._installSignalHandlers()
        sys.settrace(self.callback)
        try:
            frame = sys._getframe()
            while frame:
                try:
                    filename = Path(str(frame.f_code.co_filename or '')).resolve()
                    if filename == self.sourcePath:
                        frame.f_trace = self.callback
                except Exception:
                    pass
                frame = frame.f_back
        except Exception:
            pass
        self.installed = True
        try:
            mode = 'verbose' if self.verbose else 'compact'
            print(f'[TRACE:execution-tracer] installed mode={mode} source={self.sourcePath} buffer_size_lines={self.bufferSize}', flush=True)
            if self.verbose:
                print(f'[TRACE:verbose-file] writing executed source lines to {self.verboseFilePath}', flush=True)
        except Exception:
            pass
        return True

    def _installSignalHandlers(self):
        for signalName in ('SIGTERM', 'SIGINT'):
            try:
                signalValue = getattr(signal, signalName)
                self.previousSignalHandlers[signalValue] = signal.getsignal(signalValue)
                signal.signal(signalValue, self._signalHandler)
            except Exception:
                pass

    def _signalHandler(self, signum, frame):
        self.finalize()
        previous = self.previousSignalHandlers.get(signum)
        if callable(previous) and previous is not self._signalHandler:
            return previous(signum, frame)
        raise SystemExit(128 + int(signum or 0))

    def _excepthook(self, exc_type, exc_value, exc_tb):
        self.finalize()
        previous = self.previousExcepthook
        if callable(previous) and previous is not self._excepthook:
            return previous(exc_type, exc_value, exc_tb)
        return sys.__excepthook__(exc_type, exc_value, exc_tb)

    def callback(self, frame, event, arg):
        try:
            code = getattr(frame, 'f_code', None)
            qualName = str(getattr(code, 'co_qualname', '') or '')
            if 'CutiePyExecutionTracer' in qualName or 'CutiePyTraceConfig' in qualName:
                return None
            if event not in {'line', 'call'}:
                return self.callback
            filename = Path(str(getattr(code, 'co_filename', '') or '')).resolve()
            if filename != self.sourcePath:
                return None
            if event == 'line':
                self.recordLine(int(frame.f_lineno or 0))
            return self.callback
        except Exception:
            return self.callback

    def recordLine(self, lineNo):
        if lineNo <= 0 or (self.sourceLines and lineNo > len(self.sourceLines)):
            return
        with self.lock:
            self.eventCount += 1
            now = time.time()
            elapsed = now - self.startTime
            source = self.sourceLines[lineNo - 1].rstrip('\r\n') if self.sourceLines and lineNo <= len(self.sourceLines) else ''
            safeSource = source.replace('\r', '\\r').replace('\t', '\\t')
            if self.enabled and lineNo not in self.coveredLines:
                self.coveredLines.add(lineNo)
                self.logBuffer.append(f'line={lineNo} first_event={self.eventCount} elapsed={elapsed:.6f}')
            if self.enabled:
                self.fullLogBuffer.append(f'event={self.eventCount} line={lineNo} elapsed={elapsed:.6f} :: {safeSource}')
            if self.verbose:
                self.verboseFileBuffer.append(f'# trace {self.eventCount:08d} line {lineNo}: {safeSource}')
                if self.verboseLive:
                    try:
                        print(f'{self.VERBOSE_MARKER}{lineNo}|{elapsed:.6f}|{now:.6f}', flush=True)
                    except Exception:
                        pass
            if self.verboseTimestamps:
                self.tsLogBuffer.append(f'{self.eventCount},{lineNo},{elapsed:.6f},{now:.6f}')
            self.lastRecordedLine = lineNo
            if self._shouldFlush():
                self.flushTraceBuffers()

    def _shouldFlush(self):
        return any(len(buffer) >= self.bufferSize for buffer in (self.logBuffer, self.fullLogBuffer, self.verboseFileBuffer, self.tsLogBuffer))

    def _writeBuffer(self, handle, buffer):
        if handle is None or not buffer:
            buffer.clear()
            return
        lines = list(buffer)
        buffer.clear()
        for item in lines:
            handle.write(str(item))
            handle.write('\n')
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except Exception:
            pass

    def flushTraceBuffers(self):
        with self.lock:
            try:
                self._writeBuffer(self.logHandle, self.logBuffer)
                self._writeBuffer(self.fullLogHandle, self.fullLogBuffer)
                self._writeBuffer(self.verboseFileHandle, self.verboseFileBuffer)
                self._writeBuffer(self.tsLogHandle, self.tsLogBuffer)
            except Exception as error:
                try:
                    print(f'[WARN:trace] flush failed: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
                except Exception:
                    pass

    def flushVerboseFile(self, final=False):
        self.flushTraceBuffers()
        if final and self.verboseFileHandle is not None:
            try:
                self.verboseFileHandle.write(f'\n# final_event_count={self.eventCount} covered_lines={len(self.coveredLines)}\n')
                self.verboseFileHandle.flush()
            except Exception:
                pass

    def closeHandles(self):
        for attr in ('logHandle', 'fullLogHandle', 'verboseFileHandle', 'tsLogHandle'):
            handle = getattr(self, attr, None)
            if handle is None:
                continue
            try:
                handle.flush()
            except Exception:
                pass
            try:
                handle.close()
            except Exception:
                pass
            setattr(self, attr, None)

    def finalize(self):
        if not self.installed:
            return
        try:
            sys.settrace(None)
        except Exception:
            pass
        with self.lock:
            self.flushVerboseFile(final=True)
            self.closeHandles()
            self.installed = False


_CUTIEPY_EXECUTION_TRACER = CutiePyExecutionTracer()
_CUTIEPY_EXECUTION_TRACER.install()

from data import (
    Database,
    DebuggerHeartbeatRecordOrm, DebuggerTrafficRecordOrm,
    HelpSearchIndex, SharedCodeEditorPane, EmbeddedData
)
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, cast
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING


# CutiePy tracing is installed by CutiePyExecutionTracer near startup.

try:
    from data import Base as _DataBase
    class _SqlaSchemaManager:
        def __init__(self, **kwargs):
            pass
        def bootstrap(self, db=None, **kwargs):
            try:
                engine = getattr(db, 'engine', None)
                if engine is not None:
                    _DataBase.metadata.create_all(engine)
                    return True
            except Exception as _e:
                recordException('SchemaManager.bootstrap', _e)
            return False
        def ensure(self, *a, **kw): return self.bootstrap(**kw)
        def createTables(self, *a, **kw): return self.bootstrap(**kw)
        def ensureSchema(self, *a, **kw): return self.bootstrap(**kw)
        def __bool__(self): return True
    SchemaManagerConstructor = _SqlaSchemaManager
    BOOTSTRAP_MODELS: list = []
    DEFAULT_MODEL_MAP: dict = {}
    UNIQUE_INDEX_SPECS: list = []
    DEFAULTS: dict = {}
except Exception:
    pass

DB_HOST = os.environ.get('FLATLINE_DB_HOST') or os.environ.get('CUTIEPY_DB_HOST') or 'localhost'
DB_PORT = int(os.environ.get('FLATLINE_DB_PORT') or os.environ.get('CUTIEPY_DB_PORT') or 3306)
DB_NAME = os.environ.get('FLATLINE_DB_NAME') or os.environ.get('CUTIEPY_DB_NAME') or 'cutiepy'
DB_USER = os.environ.get('FLATLINE_DB_USER') or os.environ.get('CUTIEPY_DB_USER') or 'root'
DB_PASS = os.environ.get('FLATLINE_DB_PASS') or os.environ.get('CUTIEPY_DB_PASS') or ''

DICT_ENABLED = CutiePyDictKey.ENABLED
DICT_SHORTCUT = CutiePyDictKey.SHORTCUT
DICT_REPLACEMENT = CutiePyDictKey.REPLACEMENT
DICT_TYPE = CutiePyDictKey.TYPE
DICT_LABEL = CutiePyDictKey.LABEL
DICT_ROLE = CutiePyDictKey.ROLE
DICT_SUMMARY = CutiePyDictKey.SUMMARY
DICT_KEY = CutiePyDictKey.KEY
DICT_VALUE = CutiePyDictKey.VALUE
DICT_DETAILS = CutiePyDictKey.DETAILS
DICT_CONTENT = CutiePyDictKey.CONTENT
DICT_TEXT = CutiePyDictKey.TEXT
DICT_PROVIDER = CutiePyDictKey.PROVIDER
DICT_NAME = CutiePyDictKey.NAME
DICT_ID = CutiePyDictKey.ID
DICT_MESSAGE = CutiePyDictKey.MESSAGE
DICT_COLOR = CutiePyDictKey.COLOR
DICT_PENDING = CutiePyDictKey.PENDING
DICT_TITLE = CutiePyDictKey.TITLE
DICT_CALLBACK = CutiePyDictKey.CALLBACK

# Optional Qt modules must be bound before the import block.  On Windows,
# PySide6 can import core/widgets successfully while an optional module such
# as QtMultimedia is absent or broken.  Later capability flags must never
# NameError just because an optional Qt add-on failed.
QWebEngineView = None
QWebEnginePage = None
QWebEngineProfile = None
QWebChannel = None
QMediaPlayer = None
QAudioOutput = None
QMediaDevices = None
QSoundEffect = None
QSvgRenderer = None
QPdfDocument = None
QPdfView = None
REAL_QT_AVAILABLE = False
QT_IMPORT_ERROR = None

try:
    if HEADLESS:
        raise ImportError('headless mode skips Qt imports; lifecycle phases decide what runs')
    from PySide6.QtCore import *  # noqa
    from PySide6.QtCore import QRectF, QRandomGenerator, QProcess  # type: ignore[reportMissingImports]
    from PySide6.QtGui import *  # noqa
    from PySide6.QtGui import QBrush, QColor, QCursor, QGuiApplication, QIcon, QPainterPath  # type: ignore[reportMissingImports]
    from PySide6.QtWidgets import *  # noqa
    from PySide6.QtWidgets import QApplication, QGridLayout, QTabWidget  # type: ignore[reportMissingImports]
    try:
        from PySide6.QtPrintSupport import *  # noqa
    except Exception:
        pass
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore
    except Exception:
        QWebEngineView = None
    try:
        from PySide6.QtWebEngineCore import QWebEnginePage  # type: ignore
    except Exception:
        QWebEnginePage = None
    try:
        from PySide6.QtWebChannel import QWebChannel  # type: ignore
    except Exception:
        QWebChannel = None
    try:
        from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QMediaDevices, QSoundEffect  # type: ignore
    except Exception:
        QMediaPlayer = QAudioOutput = QMediaDevices = QSoundEffect = None
    try:
        from PySide6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None
    try:
        from PySide6.QtPdf import QPdfDocument  # type: ignore
    except Exception:
        QPdfDocument = None
    try:
        from PySide6.QtPdfWidgets import QPdfView  # type: ignore
    except Exception:
        QPdfView = None
    try:
        _ = QWebEngineProfile
    except NameError:
        QWebEngineProfile = None
    _RealQApplication = QApplication
    _RealQGuiApplication = QGuiApplication

    class QCutiePyShim:
        """Non-Qt base class that delegates QApplication statics.

        PySide6/Python 3.13 can segfault while finalizing a very large
        QApplication subclass.  CutiePy is a large application controller, so
        keep it as a pure Python object and own/proxy a real QApplication
        instance instead of inheriting the C++ Qt application type directly.
        """
        @staticmethod
        def instance(*args, **kwargs):
            return _RealQApplication.instance()

        @staticmethod
        def primaryScreen(*args, **kwargs):
            app = _RealQApplication.instance()
            if app is not None:
                return app.primaryScreen()
            return _RealQGuiApplication.primaryScreen()

        @staticmethod
        def activeWindow(*args, **kwargs):
            return _RealQApplication.activeWindow()

        @staticmethod
        def activeModalWidget(*args, **kwargs):
            return _RealQApplication.activeModalWidget()

        @staticmethod
        def activePopupWidget(*args, **kwargs):
            return _RealQApplication.activePopupWidget()

        @staticmethod
        def focusWidget(*args, **kwargs):
            return _RealQApplication.focusWidget()

        @staticmethod
        def clipboard(*args, **kwargs):
            return _RealQApplication.clipboard()

        @staticmethod
        def processEvents(*args, **kwargs):
            return _RealQApplication.processEvents(*args, **kwargs)

    QCutiePy = QCutiePyShim
    QGuiCutiePy = QGuiApplication
    try:
        _ = QProcess
    except NameError:
        try:
            from PySide6.QtCore import QProcess as QProcess  # type: ignore[reportMissingImports,no-redef]
        except Exception:
            QProcess = None
    REAL_QT_AVAILABLE = True
except Exception as _qtImportError:
    QT_IMPORT_ERROR = _qtImportError
    class HeadlessQtDummy:
        class DialogCode:
            Accepted = 1
            Rejected = 0
        class StandardButton:
            Save = Cancel = Close = Ok = Yes = No = 0
        class EchoMode:
            Password = 0
        class Shape:
            NoFrame = 0
        class ScrollBarPolicy:
            ScrollBarAlwaysOff = 0
            ScrollBarAsNeeded = 0
        class ContextMenuPolicy:
            DefaultContextMenu = 0
        class MouseButton:
            RightButton = 2
        class AlignmentFlag:
            AlignCenter = AlignTop = AlignLeft = AlignRight = AlignHCenter = AlignVCenter = 0
        class AspectRatioMode:
            KeepAspectRatioByExpanding = 0
        class TransformationMode:
            SmoothTransformation = 0
        class ConnectionType:
            QueuedConnection = 0
            DirectConnection = 0
        class Key:
            Key_F1 = 0x01000030
            Key_Print = 0x01000009
            Key_Tab = 0x01000001
            Key_1 = 49
            Key_2 = 50
            Key_3 = 51
            Key_At = 64
            Key_Up = 0x01000013
            Key_Down = 0x01000015
            Key_Left = 0x01000012
            Key_Right = 0x01000014
        class KeyboardModifier:
            NoModifier = 0
            ShiftModifier = 0x02000000
        class StandardKey:
            Find = 0
            Print = 0
        class Type:
            KeyPress = 6
        class WindowType:
            FramelessWindowHint = WindowStaysOnTopHint = Tool = 0
        class RenderHint:
            Antialiasing = SmoothPixmapTransform = 0
        def __init__(self,*args,**kwargs): pass
        def __call__(self,*args,**kwargs): return self
        def __getattr__(self,name): return self
        def connect(self,*args,**kwargs): return None
        def emit(self,*args,**kwargs): return None
        def start(self,*args,**kwargs): return None
        def stop(self,*args,**kwargs): return None
        @staticmethod
        def singleShot(*args, **kwargs):
            cb = args[-1] if args else None
            if callable(cb):
                try: cb()
                except Exception: pass
            return None
        @staticmethod
        def instance(*args, **kwargs):
            return None
        @staticmethod
        def primaryScreen(*args, **kwargs):
            return HeadlessQtDummy()
        @staticmethod
        def activeWindow(*args, **kwargs):
            return None
        @staticmethod
        def clipboard(*args, **kwargs):
            return HeadlessQtDummy()
    def Signal(*args, **kwargs): return HeadlessQtDummy()  # type: ignore[reportRedeclaration]
    def Slot(*args, **kwargs):  # type: ignore[reportRedeclaration]
        def decorator(fn): return fn
        return decorator
    def Property(*args, **kwargs): return HeadlessQtDummy()  # type: ignore[reportRedeclaration]
    QObject = QWidget = QDialog = QDialogButtonBox = QLineEdit = QComboBox = QFrame = QLabel = QVBoxLayout = QHBoxLayout = QGridLayout = QFormLayout = QPushButton = QTextEdit = QTextBrowser = QPlainTextEdit = QMainWindow = QMenu = QMenuBar = QAction = QActionGroup = QFileDialog = QMessageBox = QCheckBox = QRadioButton = QListWidget = QListWidgetItem = QTreeWidget = QTreeWidgetItem = QSplitter = QScrollArea = QScrollBar = QToolButton = QTabBar = QTabWidget = QTableWidget = QSpinBox = QSlider = QProgressBar = QGroupBox = QInputDialog = QShortcut = QPrinter = QPrintDialog = QPrinterInfo = QPrintPreviewWidget = QUrl = QPixmap = QColor = QPainter = QPainterPath = QLinearGradient = QBrush = QFont = QPen = QRect = QRectF = QPoint = QPointF = QSize = QSizePolicy = QEvent = QByteArray = QBuffer = QIODevice = QPalette = QTextDocument = QTextCursor = QDesktopServices = QKeySequence = QCursor = QIcon = QRandomGenerator = QWebEngineView = QWebEnginePage = QWebEngineProfile = QWebChannel = QPdfDocument = QPdfView = QMovie = QMediaPlayer = QAudioOutput = QMediaDevices = QSoundEffect = QSvgRenderer = QButtonGroup = QAbstractButton = QAbstractItemView = QGraphicsDropShadowEffect = QCutiePy = QApplication = QGuiCutiePy = QGuiApplication = QTimer = QProcess = HeadlessQtDummy
    class Qt(HeadlessQtDummy):  # type: ignore[reportRedeclaration]
        pass

# Pyright/Pylance compatibility: Qt symbols are runtime-loaded and may be real
# PySide6 objects or headless dummies. Cast them to Any after bootstrap so static
# analysis does not mistake the dummy fallback for the only possible Qt type.
for _qt_any_name in ('QObject', 'QWidget', 'QDialog', 'QDialogButtonBox', 'QLineEdit', 'QComboBox', 'QFrame', 'QLabel', 'QVBoxLayout', 'QHBoxLayout', 'QGridLayout', 'QFormLayout', 'QPushButton', 'QTextEdit', 'QTextBrowser', 'QPlainTextEdit', 'QMainWindow', 'QMenu', 'QMenuBar', 'QAction', 'QActionGroup', 'QFileDialog', 'QMessageBox', 'QCheckBox', 'QRadioButton', 'QListWidget', 'QListWidgetItem', 'QTreeWidget', 'QTreeWidgetItem', 'QSplitter', 'QScrollArea', 'QScrollBar', 'QToolButton', 'QTabBar', 'QTabWidget', 'QTableWidget', 'QSpinBox', 'QSlider', 'QProgressBar', 'QGroupBox', 'QInputDialog', 'QShortcut', 'QPrinter', 'QPrintDialog', 'QPrinterInfo', 'QPrintPreviewWidget', 'QUrl', 'QPixmap', 'QColor', 'QPainter', 'QPainterPath', 'QLinearGradient', 'QBrush', 'QFont', 'QPen', 'QRect', 'QRectF', 'QPoint', 'QPointF', 'QSize', 'QSizePolicy', 'QEvent', 'QByteArray', 'QBuffer', 'QIODevice', 'QPalette', 'QTextDocument', 'QTextCursor', 'QDesktopServices', 'QKeySequence', 'QCursor', 'QIcon', 'QRandomGenerator', 'QWebEngineView', 'QWebEnginePage', 'QWebEngineProfile', 'QWebChannel', 'QPdfDocument', 'QPdfView', 'QMovie', 'QMediaPlayer', 'QAudioOutput', 'QMediaDevices', 'QSoundEffect', 'QSvgRenderer', 'QButtonGroup', 'QAbstractButton', 'QAbstractItemView', 'QGraphicsDropShadowEffect', 'QCutiePy', 'QApplication', 'QGuiCutiePy', 'QGuiApplication', 'QTimer', 'QProcess', 'Qt', 'Signal', 'Slot', 'Property'):
    if _qt_any_name in globals():
        globals()[_qt_any_name] = cast(Any, globals()[_qt_any_name])

QObject: Any = cast(Any, QObject)
QWidget: Any = cast(Any, QWidget)
QDialog: Any = cast(Any, QDialog)
QDialogButtonBox: Any = cast(Any, QDialogButtonBox)
QLineEdit: Any = cast(Any, QLineEdit)
QComboBox: Any = cast(Any, QComboBox)
QFrame: Any = cast(Any, QFrame)
QLabel: Any = cast(Any, QLabel)
QVBoxLayout: Any = cast(Any, QVBoxLayout)
QHBoxLayout: Any = cast(Any, QHBoxLayout)
QGridLayout: Any = cast(Any, QGridLayout)
QFormLayout: Any = cast(Any, QFormLayout)
QPushButton: Any = cast(Any, QPushButton)
QTextEdit: Any = cast(Any, QTextEdit)
QTextBrowser: Any = cast(Any, QTextBrowser)
QPlainTextEdit: Any = cast(Any, QPlainTextEdit)
QMainWindow: Any = cast(Any, QMainWindow)
QMenu: Any = cast(Any, QMenu)
QMenuBar: Any = cast(Any, QMenuBar)
QAction: Any = cast(Any, QAction)
QActionGroup: Any = cast(Any, QActionGroup)
QFileDialog: Any = cast(Any, QFileDialog)
QMessageBox: Any = cast(Any, QMessageBox)
QCheckBox: Any = cast(Any, QCheckBox)
QRadioButton: Any = cast(Any, QRadioButton)
QListWidget: Any = cast(Any, QListWidget)
QListWidgetItem: Any = cast(Any, QListWidgetItem)
QTreeWidget: Any = cast(Any, QTreeWidget)
QTreeWidgetItem: Any = cast(Any, QTreeWidgetItem)
QSplitter: Any = cast(Any, QSplitter)
QScrollArea: Any = cast(Any, QScrollArea)
QScrollBar: Any = cast(Any, QScrollBar)
QToolButton: Any = cast(Any, QToolButton)
QTabBar: Any = cast(Any, QTabBar)
QTabWidget: Any = cast(Any, QTabWidget)
QTableWidget: Any = cast(Any, QTableWidget)
QSpinBox: Any = cast(Any, QSpinBox)
QSlider: Any = cast(Any, QSlider)
QProgressBar: Any = cast(Any, QProgressBar)
QGroupBox: Any = cast(Any, QGroupBox)
QInputDialog: Any = cast(Any, QInputDialog)
QShortcut: Any = cast(Any, QShortcut)
QPrinter: Any = cast(Any, QPrinter)
QPrintDialog: Any = cast(Any, QPrintDialog)
QPrinterInfo: Any = cast(Any, QPrinterInfo)
QPrintPreviewWidget: Any = cast(Any, QPrintPreviewWidget)
QUrl: Any = cast(Any, QUrl)
QPixmap: Any = cast(Any, QPixmap)
QColor: Any = cast(Any, QColor)
QPainter: Any = cast(Any, QPainter)
QPainterPath: Any = cast(Any, QPainterPath)
QLinearGradient: Any = cast(Any, QLinearGradient)
QBrush: Any = cast(Any, QBrush)
QFont: Any = cast(Any, QFont)
QPen: Any = cast(Any, QPen)
QRect: Any = cast(Any, QRect)
QRectF: Any = cast(Any, QRectF)
QPoint: Any = cast(Any, QPoint)
QPointF: Any = cast(Any, QPointF)
QSize: Any = cast(Any, QSize)
QSizePolicy: Any = cast(Any, QSizePolicy)
QEvent: Any = cast(Any, QEvent)
QByteArray: Any = cast(Any, QByteArray)
QBuffer: Any = cast(Any, QBuffer)
QIODevice: Any = cast(Any, QIODevice)
QPalette: Any = cast(Any, QPalette)
QTextDocument: Any = cast(Any, QTextDocument)
QTextCursor: Any = cast(Any, QTextCursor)
QDesktopServices: Any = cast(Any, QDesktopServices)
QKeySequence: Any = cast(Any, QKeySequence)
QCursor: Any = cast(Any, QCursor)
QIcon: Any = cast(Any, QIcon)
QRandomGenerator: Any = cast(Any, QRandomGenerator)
QWebEngineView: Any = cast(Any, QWebEngineView)
QWebEnginePage: Any = cast(Any, QWebEnginePage)
QWebEngineProfile: Any = cast(Any, QWebEngineProfile)
QWebChannel: Any = cast(Any, QWebChannel)
QPdfDocument: Any = cast(Any, QPdfDocument)
QPdfView: Any = cast(Any, QPdfView)
QMovie: Any = cast(Any, QMovie)
QMediaPlayer: Any = cast(Any, QMediaPlayer)
QAudioOutput: Any = cast(Any, QAudioOutput)
QMediaDevices: Any = cast(Any, QMediaDevices)
QSoundEffect: Any = cast(Any, QSoundEffect)
QSvgRenderer: Any = cast(Any, QSvgRenderer)
QButtonGroup: Any = cast(Any, QButtonGroup)
QAbstractButton: Any = cast(Any, QAbstractButton)
QAbstractItemView: Any = cast(Any, QAbstractItemView)
QGraphicsDropShadowEffect: Any = cast(Any, QGraphicsDropShadowEffect)
QCutiePy: Any = cast(Any, QCutiePy)
QApplication: Any = cast(Any, QApplication)
QGuiCutiePy: Any = cast(Any, QGuiCutiePy)
QGuiApplication: Any = cast(Any, QGuiApplication)
QTimer: Any = cast(Any, QTimer)
QProcess: Any = cast(Any, QProcess)
Qt: Any = cast(Any, Qt)  # type: ignore[reportRedeclaration]
Signal: Any = cast(Any, Signal)  # type: ignore[reportRedeclaration]
Slot: Any = cast(Any, Slot)  # type: ignore[reportRedeclaration]
Property: Any = cast(Any, Property)  # type: ignore[reportRedeclaration]

if not HEADLESS and not REAL_QT_AVAILABLE:
    message = f"PySide6/Qt could not be imported after launcher dependency verification: {type(QT_IMPORT_ERROR).__name__}: {QT_IMPORT_ERROR}"
    print(f"[FATAL:qt] {message}", file=sys.stderr, flush=True)
    raise RuntimeError(message)


def _cutiePyTruthy(value):
    return str(value or EMPTY_STRING).strip().lower() in {'1', 'true', 'yes', 'y', 'on', 'enabled', 'color', 'colored', 'colour', 'coloured'}


def _cutiePyFalsy(value):
    return str(value or EMPTY_STRING).strip().lower() in {'0', 'false', 'no', 'n', 'off', 'disabled', 'mono', 'monochrome', 'plain'}


def cutiePyColoredFontEnabled():
    raw = os.environ.get('CUTIEPY_COLORED_FONT') or os.environ.get('CUTIEPY_COLOURED_FONT')
    if _cutiePyTruthy(raw):
        return True
    if _cutiePyFalsy(raw):
        return False
    try:
        config = CutiePyTraceConfig()
        raw = config.get('fonts', 'colored_font', config.get('font', 'colored_font', '0'))
        if _cutiePyTruthy(raw):
            return True
        if _cutiePyFalsy(raw):
            return False
    except Exception as error:
        try:
            print(f'[WARN:font-default] failed reading colored_font config: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        except Exception:
            pass
    return False


def cutiePyDefaultFontAliasPath():
    baseDir = Path(os.environ.get('CUTIEPY_BASE_DIR') or Path(__file__).resolve().parent).resolve()
    useColor = cutiePyColoredFontEnabled()
    preferred = baseDir / ('default-color.otf' if useColor else 'default.otf')
    monoFallback = baseDir / 'default.otf'
    for candidate in (preferred, monoFallback):
        if candidate.exists():
            return candidate
    return preferred


def cutiePyFileMd5(pathLike) -> str:
    try:
        path = Path(pathLike)
        if not path.exists() or not path.is_file():
            return EMPTY_STRING
        digest = hashlib.md5()
        with path.open('rb') as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()
    except Exception as error:
        return f'ERROR:{type(error).__name__}:{error}'


def _cutiePyTraceLine(prefix: str, context: str, source: str, payload: dict):
    try:
        pieces = [str(prefix), f'context={context}', f'source={source}']
        for key, value in dict(payload or {}).items():
            text = str(value if value is not None else EMPTY_STRING)
            if text == EMPTY_STRING or any(ch.isspace() for ch in text):
                text = json.dumps(text, ensure_ascii=False)
            pieces.append(f'{key}={text}')
        print(' '.join(pieces), file=sys.stderr, flush=True)
    except Exception:
        pass


def _cutiePyCurrentConsoleFontSnapshot() -> dict:
    if os.name != 'nt':
        return {'available': 0, 'reason': 'not-windows'}
    try:
        import ctypes
        from ctypes import wintypes
        LF_FACESIZE = 32
        STD_OUTPUT_HANDLE = -11
        class COORD(ctypes.Structure):
            _fields_ = [('X', wintypes.SHORT), ('Y', wintypes.SHORT)]
        class CONSOLE_FONT_INFOEX(ctypes.Structure):
            _fields_ = [
                ('cbSize', wintypes.ULONG),
                ('nFont', wintypes.DWORD),
                ('dwFontSize', COORD),
                ('FontFamily', wintypes.UINT),
                ('FontWeight', wintypes.UINT),
                ('FaceName', wintypes.WCHAR * LF_FACESIZE),
            ]
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        handle = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
        info = CONSOLE_FONT_INFOEX()
        info.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
        ok = kernel32.GetCurrentConsoleFontEx(handle, False, ctypes.byref(info))
        if not ok:
            return {'available': 0, 'reason': f'GetCurrentConsoleFontEx:{ctypes.get_last_error()}'}
        return {
            'available': 1,
            'face': str(info.FaceName or EMPTY_STRING),
            'sizeX': int(info.dwFontSize.X),
            'sizeY': int(info.dwFontSize.Y),
            'family': int(info.FontFamily),
            'weight': int(info.FontWeight),
            'fontIndex': int(info.nFont),
        }
    except Exception as error:
        return {'available': 0, 'reason': f'{type(error).__name__}:{error}'}


def _cutiePyConsoleRegistrySnapshots() -> list:
    if os.name != 'nt':
        return [{'key': 'HKCU\\Console', 'available': 0, 'reason': 'not-windows'}]
    rows = []
    try:
        import winreg
        def read_key(path: str) -> dict:
            row = {'key': 'HKCU\\' + path, 'available': 1}
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    for name in ('FaceName', 'LineSpacing', 'FontSize', 'FontFamily', 'FontWeight'):
                        try:
                            value, value_type = winreg.QueryValueEx(key, name)
                            row[name] = value
                            row[name + 'Type'] = int(value_type)
                        except FileNotFoundError:
                            pass
            except FileNotFoundError:
                row['available'] = 0
                row['reason'] = 'missing'
            except Exception as error:
                row['available'] = 0
                row['reason'] = f'{type(error).__name__}:{error}'
            return row
        base = r'Console'
        rows.append(read_key(base))
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
                count = int(winreg.QueryInfoKey(root)[0])
                for index in range(count):
                    try:
                        sub = str(winreg.EnumKey(root, index))
                    except OSError:
                        continue
                    lower = sub.lower()
                    if 'powershell' in lower or 'pwsh' in lower or 'python' in lower or 'windowsterminal' in lower:
                        rows.append(read_key(base + '\\' + sub))
        except Exception:
            pass
    except Exception as error:
        rows.append({'key': 'HKCU\\Console', 'available': 0, 'reason': f'{type(error).__name__}:{error}'})
    return rows


def cutiePyTraceConsoleFontState(context: str = 'runtime'):
    context = str(context or 'runtime')
    selected = cutiePyDefaultFontAliasPath()
    _cutiePyTraceLine('[TRACE:font-env]', context, 'python-process', {
        'executable': sys.executable,
        'python_md5': cutiePyFileMd5(sys.executable),
        'pid': os.getpid(),
        'is_tty': int(bool(getattr(sys.stdout, 'isatty', lambda: False)())),
        'argv': ' '.join(str(arg) for arg in sys.argv),
    })
    _cutiePyTraceLine('[TRACE:font-env]', context, 'terminal-env', {
        'WT_SESSION': os.environ.get('WT_SESSION', EMPTY_STRING),
        'TERM_PROGRAM': os.environ.get('TERM_PROGRAM', EMPTY_STRING),
        'TERM': os.environ.get('TERM', EMPTY_STRING),
        'ComSpec': os.environ.get('ComSpec', EMPTY_STRING),
        'PSModulePath_present': int(bool(os.environ.get('PSModulePath'))),
        'PYTHONINSPECT': os.environ.get('PYTHONINSPECT', EMPTY_STRING),
    })
    for alias in ('default.otf', 'default-color.otf'):
        alias_path = selected.parent / alias
        _cutiePyTraceLine('[TRACE:font-default]', context, 'repo-alias', {
            'alias': alias,
            'exists': int(alias_path.exists()),
            'path': alias_path,
            'md5': cutiePyFileMd5(alias_path),
        })
    _cutiePyTraceLine('[TRACE:font-default]', context, 'selected-alias', {
        'colored_font': int(cutiePyColoredFontEnabled()),
        'path': selected,
        'md5': cutiePyFileMd5(selected),
        'env_family': os.environ.get('CUTIEPY_DEFAULT_FONT_FAMILY', EMPTY_STRING),
    })
    _cutiePyTraceLine('[TRACE:font-console]', context, 'winapi-current-console', _cutiePyCurrentConsoleFontSnapshot())
    for row in _cutiePyConsoleRegistrySnapshots():
        source = 'registry-powershell-python' if any(token in str(row.get('key', EMPTY_STRING)).lower() for token in ('powershell', 'pwsh', 'python')) else 'registry-console'
        _cutiePyTraceLine('[TRACE:font-console]', context, source, row)


def installCutiePyDefaultFontAlias():
    path = cutiePyDefaultFontAliasPath()
    os.environ['CUTIEPY_DEFAULT_FONT_PATH'] = str(path)
    os.environ['CUTIEPY_COLORED_FONT_ACTIVE'] = '1' if cutiePyColoredFontEnabled() else '0'
    cutiePyTraceConsoleFontState('install-default-font-enter')
    if HEADLESS or not REAL_QT_AVAILABLE:
        print(f'[TRACE:font-default] skipped Qt font load headless={HEADLESS} real_qt={REAL_QT_AVAILABLE} path={path} md5={cutiePyFileMd5(path)}', flush=True)
        return EMPTY_STRING
    try:
        database = globals().get('QFontDatabase')
        if database is None or not hasattr(database, 'addApplicationFont'):
            print(f'[WARN:font-default] QFontDatabase unavailable; path={path}', file=sys.stderr, flush=True)
            return EMPTY_STRING
        if not path.exists():
            print(f'[WARN:font-default] default font alias missing; path={path}', file=sys.stderr, flush=True)
            return EMPTY_STRING
        print(f'[TRACE:font-default] addApplicationFont path={path} md5={cutiePyFileMd5(path)} colored_font={int(cutiePyColoredFontEnabled())}', flush=True)
        fontId = database.addApplicationFont(str(path))
        families = []
        try:
            families = list(database.applicationFontFamilies(fontId) or [])
        except Exception:
            families = []
        family = str(families[0]) if families else EMPTY_STRING
        os.environ['CUTIEPY_DEFAULT_FONT_FAMILY'] = family
        print(f'[TRACE:font-default] loaded colored_font={os.environ.get("CUTIEPY_COLORED_FONT_ACTIVE")} path={path} md5={cutiePyFileMd5(path)} font_id={fontId} family={family or "<none>"}', flush=True)
        cutiePyTraceConsoleFontState('install-default-font-exit')
        return family
    except Exception as error:
        print(f'[WARN:font-default] failed to load default font alias {path}: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        return EMPTY_STRING


# Class modules
from classes._process import Process
from classes._enums import Enums
from classes._trace import Trace, _installTrace
from classes._cli import Cli
Cli = cast(Any, Cli)
from classes._qt import Qt as QtHelpers
QtHelpers = cast(Any, QtHelpers)
from classes._embedded import Embedded
from classes._config import Config
from classes._color import Colors
from classes._debugger import Debugger
from classes._runtime import Runtime
from classes._api import Api
Api = cast(Any, Api)
from classes._attachments import Attachments
try:
    from classes.modals import Attachment, AttachmentComboBox
except Exception:
    Attachment = None
    AttachmentComboBox = QComboBox
from classes._providers import Providers
Providers = cast(Any, Providers)
from classes._localization import L10n
L10n = cast(Any, L10n)
installLocalizationRuntimeBindings = L10n.installLocalizationRuntimeBindings
from classes._lifecycle import Lifecycle
from classes._speech import Speech
from classes._themes import Themes
Themes = cast(Any, Themes)
from classes._db import Db
Db = cast(Any, Db)
DatabaseService = Db.DatabaseService
from classes._splash import Splash
from classes._menu import Menu as _MenuClass
from classes._todo import Todo
from classes._updates import Updates
from classes._workflows import Workflows
from classes._tooltips import Tooltips

ModalTargetEnum = Enums.ModalTargetEnum
ModalSectionEnum = Enums.ModalSectionEnum
normalizeModalTarget = Enums.normalizeModalTarget
normalizeModalSection = Enums.normalizeModalSection
modalToken = Enums.modalToken
Localization = L10n.Localization
Sounds = Themes.Sounds
SoundSchemeRecord = Themes.SoundSchemeRecord
AIModel = Providers.AIModel
ChatGTPAIModel = Providers.ChatGTPAIModel
GeminiAIModel = Providers.GeminiAIModel
ClaudeAIModel = Providers.ClaudeAIModel
OllamaAIModel = Providers.OllamaAIModel
AzureOpenAIAIModel = Providers.AzureOpenAIAIModel
AIModelOrchestrator = Providers.AIModelOrchestrator
Connections = Api.Connections
ApplicationLifecycleController = Lifecycle.ApplicationLifecycleController
StartupCoordinator = Lifecycle.StartupCoordinator
CLI = Lifecycle.CLI
normalizeProviderName = Providers.normalizeProviderName

# Restored split-module globals used by legacy monolith sections and Pyrite.
HEADLESS = bool(getattr(Cli, 'HEADLESS', globals().get('HEADLESS', False)) or globals().get('HEADLESS', False))
HAS_QTPDF = bool(getattr(Qt, 'HAS_QTPDF', globals().get('HAS_QTPDF', False)))
HAS_QTWEBENGINE = bool(getattr(Qt, 'HAS_QTWEBENGINE', globals().get('HAS_QTWEBENGINE', False)))
HAS_QTWEBCHANNEL = QWebChannel is not None
HAS_QTMULTIMEDIA = QMediaPlayer is not None
HAS_GEMINI = bool(getattr(Qt, 'HAS_GEMINI', globals().get('HAS_GEMINI', False)))
HAS_ANTHROPIC = bool(getattr(Qt, 'HAS_ANTHROPIC', globals().get('HAS_ANTHROPIC', False)))
ModelServiceBundle = Lifecycle.ModelServiceBundle
QtInitGuard = Runtime.QtInitGuard
qtObjectIsAlive = QtHelpers.qtObjectIsAlive
setShellEchoCallbacks: Any = Runtime.setShellEchoCallbacks
_GLOBAL_SHELL_ECHO_REGISTRY: Any = Runtime._GLOBAL_SHELL_ECHO_REGISTRY
formatApiWarning = Db.formatApiWarning
isRateLimitedError = Db.isRateLimitedError
promptMacrosLoad = Db.promptMacrosLoad
promptMacrosReplaceAll = Db.promptMacrosReplaceAll
settingsGet = Db.settingsGet
TODO_STATUS_OPTIONS = Db.TODO_STATUS_OPTIONS
normalizeTodoStatusType = Db.normalizeTodoStatusType
checkForUpdate = Db.checkForUpdate
downloadUpdateZip = Db.downloadUpdateZip
applyDownloadedUpdate = Db.applyDownloadedUpdate
def readFileForApi(path) -> list[dict]:
    import base64 as _b64
    p = Path(str(path or '')).resolve()
    name = p.name
    ext = p.suffix.lower().lstrip('.')
    IMAGE_EXTS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'}
    TEXT_EXTS = {'txt', 'md', 'py', 'php', 'js', 'ts', 'html', 'htm', 'css', 'json', 'xml',
                 'csv', 'ini', 'conf', 'yaml', 'yml', 'sql', 'log', 'sh', 'bat', 'ps1'}
    raw = p.read_bytes()
    if ext in IMAGE_EXTS:
        mime = 'image/jpeg' if ext in ('jpg', 'jpeg') else f'image/{ext}'
        return [{'kind': 'image', 'name': name, 'mime': mime, 'data': _b64.b64encode(raw).decode()}]
    if ext == 'pdf':
        return [{'kind': 'pdf', 'name': name, 'mime': 'application/pdf', 'data': _b64.b64encode(raw).decode()}]
    if ext in TEXT_EXTS or not ext:
        text = raw.decode('utf-8', 'replace')
        return [{'kind': 'text', 'name': name, 'mime': 'text/plain', 'text': text}]
    return [{'kind': 'binary', 'name': name, 'mime': 'application/octet-stream', 'data': _b64.b64encode(raw).decode()}]
saveInstalledInfo = Db.saveInstalledInfo
def attachmentsToClaude(attachments: list) -> list:
    import base64 as _b64
    parts = []
    for item in (attachments or []):
        kind = str((item or {}).get('kind', 'text') or 'text')
        if kind == 'image':
            mime = str(item.get('mime', 'image/jpeg') or 'image/jpeg')
            data = item.get('data', '')
            if isinstance(data, bytes):
                data = _b64.b64encode(data).decode()
            parts.append({'type': 'image', 'source': {'type': 'base64', 'media_type': mime, 'data': data}})
        elif kind in ('text', 'pdf'):
            text = item.get('text') or ''
            if not text and item.get('data'):
                raw = item['data']
                if isinstance(raw, str):
                    raw = _b64.b64decode(raw)
                text = raw.decode('utf-8', 'replace')
            name = str(item.get('name', 'file') or 'file')
            parts.append({'type': 'text', 'text': f'[File: {name}]\n{text}'})
    return parts

def attachmentsToGemini(attachments: list) -> list:
    import base64 as _b64
    parts = []
    for item in (attachments or []):
        kind = str((item or {}).get('kind', 'text') or 'text')
        if kind == 'image':
            mime = str(item.get('mime', 'image/jpeg') or 'image/jpeg')
            data = item.get('data', '')
            if isinstance(data, bytes):
                data = _b64.b64encode(data).decode()
            parts.append({'inline_data': {'mime_type': mime, 'data': data}})
        elif kind in ('text', 'pdf'):
            text = item.get('text') or ''
            if not text and item.get('data'):
                raw = item['data']
                if isinstance(raw, str):
                    raw = _b64.b64decode(raw)
                text = raw.decode('utf-8', 'replace')
            name = str(item.get('name', 'file') or 'file')
            parts.append({'text': f'[File: {name}]\n{text}'})
    return parts

def attachmentsToOpenAi(attachments: list) -> list:
    import base64 as _b64
    parts = []
    for item in (attachments or []):
        kind = str((item or {}).get('kind', 'text') or 'text')
        if kind == 'image':
            mime = str(item.get('mime', 'image/jpeg') or 'image/jpeg')
            data = item.get('data', '')
            if isinstance(data, bytes):
                data = _b64.b64encode(data).decode()
            parts.append({'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{data}'}})
        elif kind in ('text', 'pdf'):
            text = item.get('text') or ''
            if not text and item.get('data'):
                raw = item['data']
                if isinstance(raw, str):
                    raw = _b64.b64decode(raw)
                text = raw.decode('utf-8', 'replace')
            name = str(item.get('name', 'file') or 'file')
            parts.append({'type': 'text', 'text': f'[File: {name}]\n{text}'})
    return parts

geminiExtractFileOutputs = Db.geminiExtractFileOutputs
executeLocalRunCommand = Db.executeLocalRunCommand
logShellCommand = Db.logShellCommand
isTransientSendError = Db.isTransientSendError
retryDelay = Db.retryDelay
dbWarn = Db.dbWarn
ThemeModal = Themes.ThemeModal
HandbookModal = Themes.HandbookModal
ThemeExportDialog = getattr(Themes, 'ThemeExportDialog', getattr(Themes, 'PreferencesExportDialog', object))
PreferencesExportDialog = Themes.PreferencesExportDialog
ThemedPanelBox = Themes.ThemedPanelBox
TodoListPanel = Todo.TodoListPanel
SpeechSettingsDialog = Speech.SpeechSettingsDialog
AttachmentDeliveryService = Attachments.AttachmentDeliveryService
DebuggerHook: Any = Debugger.DebuggerHook
embeddedWidgetLibrary = Embedded.embeddedWidgetLibrary
embeddedAllNames = Embedded.embeddedAllNames
HERE = Embedded.HERE
FAULT_LOG_PATH = HERE / "cutiepy_fault.log"
LANG = Embedded.LANG
BSD_LICENSE_BLOB = Embedded.BSD_LICENSE_BLOB
Menu = _MenuClass
startupHealthy = L10n.startupHealthy
applyOfflineMode = Workflows.applyOfflineMode
def _httpJson(url: str, payload=None, headers=None, method: str = 'POST', timeout: int = 60, **_kwargs) -> dict:
    import urllib.request as _ur
    import urllib.error as _ue
    body = json.dumps(payload or {}).encode('utf-8')
    req = _ur.Request(url, data=body, headers={**{'Content-Type': 'application/json'}, **(headers or {})}, method=method)
    try:
        with _ur.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8', 'replace'))
    except _ue.HTTPError as err:
        body_text = err.read().decode('utf-8', 'replace') if hasattr(err, 'read') else str(err)
        raise RuntimeError(f'HTTP {err.code}: {body_text}')
    # Explicit fallthrough fallback for strict detector/runtime clarity.
    return {}
ensureIniConfigExists = Config.ensureIniConfigExists
Settings = Config.Settings
loadRuntimeSettingsFile = Config.loadRuntimeSettingsFile
runtimeDbSettings = Config.runtimeDbSettings
runtimeSettingsValues = Config.runtimeSettingsValues
saveIniSection = Config.saveIniSection
saveRuntimeSettingsFile = Config.saveRuntimeSettingsFile
PS_BRIGHT_GREEN_SUCCESS = Config.PS_BRIGHT_GREEN_SUCCESS
PS_BRIGHT_RED_FAILED = Config.PS_BRIGHT_RED_FAILED
ucwords = Config.ucwords
cliUsageText = Cli.cliUsageText
ModelCapabilityProfile = Providers.ModelCapabilityProfile
mariaAdminChangeRootPassword = Providers.mariaAdminChangeRootPassword
geminiGenerateContent = Api.geminiGenerateContent
anthropicMessagesCreate = Api.anthropicMessagesCreate
anthropicFileMetadata = Api.anthropicFileMetadata
anthropicFileDownload = Api.anthropicFileDownload
resolveApp = Api.resolveApp
GPT_MODEL = globals().get('GPT_MODEL', 'gpt-5.4')
NO_RESPONSE_SENTINEL = globals().get('NO_RESPONSE_SENTINEL', '[no response]')
LOCAL_TOOL_HINTS = globals().get('LOCAL_TOOL_HINTS', ('run', 'command', 'shell', 'terminal', 'open', 'launch', 'start', 'calc', 'calculator', 'powershell', 'cmd'))
FILE_TOOL_HINTS = globals().get('FILE_TOOL_HINTS', ('file', 'attachment', 'read'))
RUN_COMMAND_PARAMETER_SCHEMA = {
    'type': 'object',
    'properties': {
        'command': {'type': 'string', 'description': 'The local shell command or application launch request to run, for example calc or dir.'},
        'run_as': {'type': 'string', 'enum': ['user', 'admin'], 'description': 'Run as the current user by default.'},
    },
    'required': ['command'],
    'additionalProperties': False,
}
RESPONSES_RUN_COMMAND_TOOL = globals().get('RESPONSES_RUN_COMMAND_TOOL', {'type': 'function', 'name': 'run_command', 'description': 'Run a local command or launch a local application through CutiePy/FlatLine, then return stdout, stderr, and status.', 'parameters': RUN_COMMAND_PARAMETER_SCHEMA})
SHELL_TOOL = globals().get('SHELL_TOOL', {'type': 'function', 'function': {'name': 'run_command', 'description': 'Run a local command or launch a local application through CutiePy/FlatLine, then return stdout, stderr, and status.', 'parameters': RUN_COMMAND_PARAMETER_SCHEMA}})
GEMINI_RUN_COMMAND_TOOL = globals().get('GEMINI_RUN_COMMAND_TOOL', {'name': 'run_command', 'description': 'Run a local command or launch a local application through CutiePy/FlatLine, then return stdout, stderr, and status.', 'parameters': RUN_COMMAND_PARAMETER_SCHEMA})
CLAUDE_RUN_COMMAND_TOOL = globals().get('CLAUDE_RUN_COMMAND_TOOL', {'name': 'run_command', 'description': 'Run a local command or launch a local application through CutiePy/FlatLine, then return stdout, stderr, and status.', 'input_schema': RUN_COMMAND_PARAMETER_SCHEMA})
TAMA_HAPPY_FRAMES = globals().get('TAMA_HAPPY_FRAMES', ())
def createHandbook(provider: str):
    return Handbook(provider)


# Additional restored helpers from the pre-split monolith.
_speech_button_timers = globals().get('_speech_button_timers', {})
def speechButtonKey(button) -> str:
    try:
        name = button.objectName() if hasattr(button, 'objectName') else EMPTY_STRING
    except Exception:
        name = EMPTY_STRING
    return f"speech:{name or id(button)}"

TrafficRecord = DebuggerTrafficRecordOrm
promptHistoryLoad = Db.promptHistoryLoad

def _openUrlExternal(raw: str) -> bool:
    try:
        return bool(QDesktopServices.openUrl(QUrl(str(raw or EMPTY_STRING))))
    except Exception as error:
        warnRuntime('openUrlExternal', error)
        return False

class _LocalizationXmlParser:
    def parseLocalizationXml(self, xmlText: str) -> dict:
        root = ET.fromstring(str(xmlText or EMPTY_STRING))
        payload = dict(root.attrib)
        payload.setdefault('language', str(root.get('language') or EMPTY_STRING))
        return payload

    def exportLocalizationXml(self, language, localization) -> str:
        root = ET.Element('cutiepy_localization')
        root.set('language', str(language))
        try:
            root.set('language_name', str(localization.languageName(language)))
        except Exception:
            pass
        return ET.tostring(root, encoding='unicode')

parser = _LocalizationXmlParser()



# CLI aliases restored from split module so the entry file keeps monolith-era globals.
buildCliAliasSet = Cli.buildCliAliasSet
stripCliValueQuotes = Cli.stripCliValueQuotes
normalizedCliTokens = Cli.normalizedCliTokens
cliTokenLooksLikeOption = Cli.cliTokenLooksLikeOption
readCliOption = Cli.readCliOption
collectUnknownCliArgs = Cli.collectUnknownCliArgs
cliHasAnyFlag = Cli.cliHasAnyFlag
cliManSectionName = Cli.cliManSectionName
cliVersionText = Cli.cliVersionText
cliAboutText = Cli.cliAboutText
cliHelpText = Cli.cliHelpText
CLI_HEADLESS_FLAGS = Cli.CLI_HEADLESS_FLAGS
CLI_DEBUG_FLAGS = Cli.CLI_DEBUG_FLAGS
CLI_MARIA_FLAGS = Cli.CLI_MARIA_FLAGS
CLI_LANGUAGE_FLAGS = Cli.CLI_LANGUAGE_FLAGS
CLI_HELP_FLAGS = Cli.CLI_HELP_FLAGS
CLI_USAGE_FLAGS = Cli.CLI_USAGE_FLAGS
CLI_ABOUT_FLAGS = Cli.CLI_ABOUT_FLAGS
CLI_VERSION_FLAGS = Cli.CLI_VERSION_FLAGS
CLI_DEBUGGER_QUERY_SURFACES_FLAGS = Cli.CLI_DEBUGGER_QUERY_SURFACES_FLAGS
CLI_DEBUGGER_EXEC_COMMAND_FLAGS = Cli.CLI_DEBUGGER_EXEC_COMMAND_FLAGS
CLI_DEBUGGER_CRON_COMMAND_FLAGS = Cli.CLI_DEBUGGER_CRON_COMMAND_FLAGS
CLI_DEBUGGER_INTERVAL_FLAGS = Cli.CLI_DEBUGGER_INTERVAL_FLAGS
CLI_DEBUGGER_COUNT_FLAGS = Cli.CLI_DEBUGGER_COUNT_FLAGS
CLI_PROXY_FLAGS = Cli.CLI_PROXY_FLAGS
CLI_DEPS_OFF_FLAGS = getattr(Cli, 'CLI_DEPS_OFF_FLAGS', set())
CLI_LAUNCHER_PASS_THROUGH_FLAGS = getattr(Cli, 'CLI_LAUNCHER_PASS_THROUGH_FLAGS', set())
CLI_FLAG_SPECS = Cli.CLI_FLAG_SPECS
CLI_VALID_ALIASES = set(Cli.CLI_VALID_ALIASES) | set(_EARLY_TRACE_FLAGS) | set(_EARLY_OFFSCREEN_FLAGS)
CLI_INFO_ONLY = Cli.CLI_INFO_ONLY
QT_INJECTED_CLI_PREFIXES = Cli.QT_INJECTED_CLI_PREFIXES
QT_INJECTED_CLI_FLAGS = Cli.QT_INJECTED_CLI_FLAGS
FLATLINE_OFFSCREEN_ACTIVE = Cli.FLATLINE_OFFSCREEN_ACTIVE
FLATLINE_MANAGED_DISPLAY_ACTIVE = Cli.FLATLINE_MANAGED_DISPLAY_ACTIVE
FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE = Cli.FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE
FLATLINE_CAPTURE_ENGINE_NAME = Cli.FLATLINE_CAPTURE_ENGINE_NAME
FLATLINE_BG_ACTIVE = Cli.FLATLINE_BG_ACTIVE
FLATLINE_BG_COLOR_VALUE = Cli.FLATLINE_BG_COLOR_VALUE
FLATLINE_BG_ALPHA_VALUE = Cli.FLATLINE_BG_ALPHA_VALUE
FLATLINE_XPRA_ALPHA_CAPABLE = Cli.FLATLINE_XPRA_ALPHA_CAPABLE
FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE = Cli.FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE

# Pyright/runtime compatibility bridge for globals restored from split modules.
warnRuntime = Config.warnRuntime
warnNonfatal = Config.warnNonfatal
safeConsolePrint = Config.safeConsolePrint
traceSettingsFlow = Config.traceSettingsFlow
traceDbFlow = Config.traceDbFlow
callOrValue = Config.callOrValue
refreshRuntimeSettings = Db.refreshRuntimeSettings
reloadRuntimeGlobals = Db.reloadRuntimeGlobals
dbLoadModelsAsTuples = Db.dbLoadModelsAsTuples
dbLoadModels = Db.dbLoadModels
promptHistorySourceForModel = Db.promptHistorySourceForModel
promptHistorySave = Db.promptHistorySave
promptsLoad = Db.promptsLoad
promptsSave = Db.promptsSave
promptsDelete = Db.promptsDelete
getChangelog = Db.getChangelog
RepositoryBase = Db.RepositoryBase
dbService = Db.dbService
traceShellCommand = Db.traceShellCommand
DebuggerBridge: Any = Debugger.DebuggerBridge
Color = Colors.Color
try:
    import builtins as _cutiepy_builtins
    setattr(_cutiepy_builtins, 'Color', Color)
    setattr(_cutiepy_builtins, 'warnRuntime', warnRuntime)
    setattr(_cutiepy_builtins, 'FAULT_LOG_PATH', FAULT_LOG_PATH)
    setattr(_cutiepy_builtins, 'runtimeSettingsValues', runtimeSettingsValues)
    setattr(_cutiepy_builtins, 'Settings', Settings)
    for _qt_name in ('QColor', 'QBrush', 'QFont', 'QPen', 'QPixmap', 'QIcon', 'Qt'):
        if _qt_name in globals():
            setattr(_cutiepy_builtins, _qt_name, globals()[_qt_name])
except Exception:
    pass
Theme = Themes.Theme
UpdatesDialog = Themes.UpdatesDialog
Handbook = Themes.Handbook
embeddedDataUrl = Embedded.embeddedDataUrl
embeddedGetBytes = Embedded.embeddedGetBytes
resolveLocalizationTokenEnum = L10n.resolveLocalizationTokenEnum
resolveLocalizationOwner = L10n.resolveLocalizationOwner
localize = L10n.localize
localizationTokenText = L10n.localizationTokenText
localizationKeyText = L10n.localizationKeyText
localizationLabelText = L10n.localizationLabelText
localizationButtonText = L10n.localizationButtonText
localizationInputText = L10n.localizationInputText
localizationMenuText = L10n.localizationMenuText
localizationFormatText = L10n.localizationFormatText
localized = L10n.localized
providerDisplayNameLocalized = L10n.providerDisplayNameLocalized
_WEB_ENGINE_DISABLED: bool = False
def webEngineAvailable(app=None) -> bool:
    if _WEB_ENGINE_DISABLED:
        return False
    if app is not None and bool(getattr(app, '_webEngineDisabled', False)):
        return False
    return QWebEngineView is not None
def disableWebEngine(app=None, *_args, **_kwargs) -> None:
    global _WEB_ENGINE_DISABLED
    _WEB_ENGINE_DISABLED = True
    if app is not None:
        try:
            app._webEngineDisabled = True
        except Exception:
            pass
applyManagedDisplayBackground = L10n.applyManagedDisplayBackground
# Localization enum aliases are optional split-module exports. Resolve them
# dynamically so missing language-pack compatibility classes do not become
# Pyright import-symbol errors.
import languages as _cutiepy_languages_module
CutiePyLocalizationTokenEnum = cast(Any, getattr(_cutiepy_languages_module, 'CutiePyLocalizationToken', getattr(L10n, 'CutiePyLocalizationTokenEnum', CutiePyDictKey)))
CutiePyLocalizationLabelsEnum = cast(Any, getattr(_cutiepy_languages_module, 'CutiePyLocalizationLabels', getattr(L10n, 'CutiePyLocalizationLabelsEnum', CutiePyDictKey)))
CutiePyLocalizationMenuTextEnum = cast(Any, getattr(_cutiepy_languages_module, 'CutiePyLocalizationMenuText', getattr(L10n, 'CutiePyLocalizationMenuTextEnum', CutiePyDictKey)))
CutiePyLocalizationButtonsEnum = cast(Any, getattr(_cutiepy_languages_module, 'CutiePyLocalizationButtons', getattr(L10n, 'CutiePyLocalizationButtonsEnum', CutiePyDictKey)))
CutiePyLocalizationInputsEnum = cast(Any, getattr(_cutiepy_languages_module, 'CutiePyLocalizationInputs', getattr(L10n, 'CutiePyLocalizationInputsEnum', CutiePyDictKey)))
GEMINI_KEY = globals().get('GEMINI_KEY', EMPTY_STRING)
ANTHROPIC_KEY = globals().get('ANTHROPIC_KEY', EMPTY_STRING)
GEMINI_MODEL = globals().get('GEMINI_MODEL', 'gemini-2.5-pro')
CLAUDE_MODEL = globals().get('CLAUDE_MODEL', 'claude-sonnet-4-6')
try:
    from google.genai import types as genai_types  # type: ignore[reportMissingImports]  # badimport-ok: import name provided by google-genai
except Exception:
    genai_types = None

class LocalizedWidget:
    """
    Mixin for QWidget subclasses that need localized strings.
    Keeps widget code on the unified enum/token localization engine.

    Usage:
        class MyDialog(QDialog, LocalizedWidget):
            def __init__(self, app):
                super().__init__(getattr(app, 'mainWindow', None))
                self.app = app
                self.setWindowTitle(self.loc('my_title'))  # // localized
    """

    def loc(self, key: str, element: str | None = None) -> str:
        """Return the localized string for key, falling back to key itself."""
        try:
            app = self.app                                  # type: ignore[attr-defined]
            enumToken = resolveLocalizationTokenEnum(key)
            if enumToken is not None:
                return localizationTokenText(app, enumToken)
            lang = getattr(app, 'language', 0)
            return app.localization.require(key, lang)
        except Exception:
            return key

    def locLabel(self, key: str) -> str:
        """Localize using the LABEL element type."""
        try:
            app  = self.app                                 # type: ignore[attr-defined]
            enumToken = resolveLocalizationTokenEnum(key)
            if enumToken is not None:
                return localizationTokenText(app, enumToken)
            lang = getattr(app, 'language', 0)
            return app.localization.require(key, lang)
        except Exception:
            return key



# ══════════════════════════════════════════════════════════════════════════════
#  WebEngine diagnostics  — shared page/view wrappers for all WebEngine UIs
# ══════════════════════════════════════════════════════════════════════════════
def webEngineDebugEnabled(app=None) -> bool:
    try:
        return bool(getattr(app, 'debugMode', False))
    except Exception:
        return False


def webEngineOwnerName(owner=None, fallback: str = 'WebEngine') -> str:
    if owner is None:
        return str(fallback or 'WebEngine')
    for attr in ('objectName', 'windowTitle'):
        candidate = getattr(owner, attr, None)
        if callable(candidate):
            try:
                value = str(candidate() or EMPTY_STRING).strip()
                if value:
                    return value
            except Exception:
                pass
    for attr in ('webEngineName', 'ownerName'):
        try:
            value = str(getattr(owner, attr, EMPTY_STRING) or EMPTY_STRING).strip()
            if value:
                return value
        except Exception:
            pass
    return str(fallback or owner.__class__.__name__ or 'WebEngine')


def webEnginePrintableUrl(url) -> str:
    try:
        value = str(url.toString() if hasattr(url, 'toString') else url or EMPTY_STRING).strip()
        if value.startswith('data:'):
            return value[:160] + ('...[truncated]' if len(value) > 160 else EMPTY_STRING)
        return value
    except Exception:
        return EMPTY_STRING


def webEngineEnumName(value) -> str:
    try:
        name = getattr(value, 'name', None)
        if callable(name):
            name = name()
        if name:
            return str(name)
    except Exception:
        pass
    try:
        text = str(value)
        if text:
            return text
    except Exception:
        pass
    return EMPTY_STRING


def webEngineMessageKind(message: str, sourceId: str = EMPTY_STRING) -> str:
    haystack = f"{sourceId or EMPTY_STRING} {message or EMPTY_STRING}".lower()
    if '.svg' in haystack or ' svg' in haystack or '<svg' in haystack:
        return 'SVG'
    if '.xml' in haystack or ' xml' in haystack or 'xhtml' in haystack:
        return 'XML'
    if '.css' in haystack or 'css' in haystack or 'stylesheet' in haystack:
        return 'CSS'
    if '.html' in haystack or '.htm' in haystack or '<html' in haystack:
        return 'HTML'
    return 'JS'


def webEnginePrint(category: str, owner=None, message: str = EMPTY_STRING, *, detail: str = EMPTY_STRING, sourceId: str = EMPTY_STRING, lineNumber: int | None = None):
    ownerName = webEngineOwnerName(owner, category)
    parts = [f'[WEBENGINE:{category}]', f'owner={ownerName}']
    sourceText = str(sourceId or EMPTY_STRING).strip()
    if sourceText:
        parts.append(f'source={sourceText}')
    if lineNumber is not None:
        try:
            parts.append(f'line={int(lineNumber)}')
        except Exception:
            pass
    detailText = str(detail or EMPTY_STRING).strip()
    if detailText:
        parts.append(detailText)
    body = str(message or EMPTY_STRING).rstrip()
    text = ' '.join(parts)
    if body:
        text += ' :: ' + body
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass


def webEngineFormatSourceBanner(title: str, url: str) -> str:
    safeTitle = str(title or 'WebEngine Source').strip() or 'WebEngine Source'
    safeUrl = str(url or EMPTY_STRING).strip()
    return f"\n===== WEBENGINE SOURCE BEGIN :: {safeTitle} :: {safeUrl} =====\n"


CONTEXT_MENU_UNICODE_PREFIXES = {
    'back': '←',
    'forward': '→',
    'reload': '↻',
    'stop': '⏹',
    'cut': '✂',
    'copy': '⧉',
    'paste': '📋',
    'delete': '⌫',
    'select all': '☑',
    'inspect': '🔎',
    'open link': '🔗',
    'open image': '🖼',
    'download': '⬇',
    'save': '💾',
    'view source': '📄',
}

def decorateContextMenuActionText(textValue: str) -> str:
    textValue = str(textValue or EMPTY_STRING).strip()
    if not textValue:
        return textValue
    lowered = textValue.lower()
    for prefix in set(CONTEXT_MENU_UNICODE_PREFIXES.values()):
        if textValue.startswith(prefix + ' '):
            return textValue
    for key, symbol in CONTEXT_MENU_UNICODE_PREFIXES.items():
        if lowered == key or lowered.startswith(key + ' '):
            return f'{symbol} {textValue}'
    return textValue


_CONTEXT_MENU_SS = (
    "QMenu{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1C57A8,stop:0.48 #0D397B,stop:1 #041B42);"
    "color:#F8FBFF;border:1px solid #031329;padding:3px;"
    "font-family:'Segoe UI','Consolas','Courier New',monospace;font-size:10pt;}"
    "QMenu::item{padding:7px 24px 7px 18px;border:1px solid transparent;color:#F8FBFF;}"
    "QMenu::item:selected{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #F3F8FF,stop:1 #C9DBF8);"
    "color:#08204A;border:1px solid rgba(255,255,255,0.72);}"
    "QMenu::separator{height:1px;background:rgba(255,255,255,0.22);margin:3px 8px;}"
)


class RightClickMenu(QMenu):
    """
    Single styled context menu for the whole app.

    Each item is registered as a Phase(group='context-menu') so the lifecycle
    system gets onClick/onSelect observability over every interaction.

    Usage
    -----
    menu = RightClickMenu(app, parent)
    menu.addItem('copy', 'Copy', callback, onClick=..., onSelect=...)  # // localized
    menu.exec(globalPos)
    """

    def __init__(self, app=None, parent=None):
        super().__init__(parent)
        self._rcApp = app
        self.setStyleSheet(_CONTEXT_MENU_SS)
        self._phases: dict[str, object] = {}

    # ------------------------------------------------------------------
    # Phase-aware item registration
    # ------------------------------------------------------------------

    def addItem(self, key: str, label: str, callback=None, *,
                onClick=None, onSelect=None, checkable: bool = False,
                checked: bool = False):
        """Add a menu item backed by a lifecycle Phase."""
        action = QAction(str(label or key), self)
        if checkable:
            action.setCheckable(True)
            action.setChecked(checked)
        self.addAction(action)
        phase = self._registerPhase(key, label, callback, onClick=onClick, onSelect=onSelect)
        action.triggered.connect(_make_rc_trigger(phase, callback, action))
        return action

    def _registerPhase(self, key: str, label: str, callback, onClick=None, onSelect=None):
        try:
            from classes._phase import Phase
            phase = Phase(
                key=f'context-menu-{key}',
                callback=callback,
                label=str(label or key),
                group='context-menu',
                groups=['context-menu'],
                canRunHeadless=False,
                includesQT=True,
                required=False,
                ttl_seconds=30.0,
                timeout_seconds=30.0,
                onClick=onClick,
                onSelect=onSelect,
            )
            coordinator = getattr(self._rcApp, 'startupCoordinator', None)
            if coordinator is not None and hasattr(coordinator, 'phaseDefinitions'):
                phaseKey = phase.key
                if phaseKey in coordinator.phaseIndexByKey:
                    coordinator.phaseDefinitions[coordinator.phaseIndexByKey[phaseKey]] = phase
                else:
                    coordinator.phaseIndexByKey[phaseKey] = len(coordinator.phaseDefinitions)
                    coordinator.phaseDefinitions.append(phase)
            self._phases[key] = phase
            return phase
        except Exception as e:
            warnRuntime('RightClickMenu._registerPhase', e)
            return None

    # ------------------------------------------------------------------
    # Web-view factory — suppresses the native QWebEngineView menu
    # ------------------------------------------------------------------

    @staticmethod
    def forWebView(webView, event):
        app = getattr(webView, 'app', None)
        menu = RightClickMenu(app=app, parent=webView)

        ownerName = str(getattr(webView, 'ownerName', '') or '')
        chatView = webView.parent() if ownerName == 'ChatView' else None

        if chatView is not None and hasattr(chatView, '_openSourceView'):
            menu.addItem(  # // localized
                'view_source', 'View Source',
                callback=chatView._openSourceView,
                onSelect=lambda phase, act: None,
            )
            menu.addSeparator()

        # Fold in standard page actions (Copy, Select All, etc.) via QWebEnginePage
        try:
            from PySide6.QtWebEngineCore import QWebEnginePage as _WEP
            page = webView.page() if hasattr(webView, 'page') else None
            if page is not None:
                for web_action in (
                    _WEP.WebAction.Copy,
                    _WEP.WebAction.Cut,
                    _WEP.WebAction.Paste,
                    _WEP.WebAction.SelectAll,
                ):
                    try:
                        act = page.action(web_action)
                        if act is not None:
                            menu.addAction(act)
                    except Exception:
                        pass
        except Exception:
            pass

        if bool(getattr(webView, 'debugSourceEnabled', lambda: False)()):
            menu.addSeparator()
            menu.addItem('dev_inspect', 'Dev Inspect',  # // localized
                         callback=getattr(webView, 'openDevInspect', None))
            menu.addItem('view_source_debug', 'View Source (Debug)',  # // localized
                         callback=getattr(webView, 'viewSourceDebug', None))

        # Accept the event so Qt does NOT also show its own native menu
        event.accept()
        menu.exec(event.globalPos())
        return menu

    @staticmethod
    def simple(app=None, parent=None):
        return RightClickMenu(app=app, parent=parent)


def _make_rc_trigger(phase, callback, action):
    def _trigger(_checked=False):
        try:
            onClick = getattr(phase, 'onClick', None) if phase is not None else None
            if callable(onClick):
                try:
                    onClick(phase, action)
                except Exception as e:
                    warnRuntime('RightClickMenu.onClick', e)
        except Exception:
            pass
        try:
            if callable(callback):
                callback()
        except Exception as e:
            warnRuntime('RightClickMenu.callback', e)
        try:
            onSelect = getattr(phase, 'onSelect', None) if phase is not None else None
            if callable(onSelect):
                try:
                    onSelect(phase, action)
                except Exception as e:
                    warnRuntime('RightClickMenu.onSelect', e)
        except Exception:
            pass
    return _trigger


# Keep old name as alias
def _makeStyledContextMenu(app=None, parent=None):
    return RightClickMenu.simple(app=app, parent=parent)

def decorateContextMenuAction(action) -> None:
    try:
        if action is None:
            return
        currentText = str(action.text() or EMPTY_STRING)
        decorated = decorateContextMenuActionText(currentText)
        if decorated and decorated != currentText:
            action.setText(decorated)
    except Exception as error:
        warnRuntime('decorateContextMenuAction', error)

def decorateContextMenu(menu) -> None:
    try:
        if menu is None or not hasattr(menu, 'actions'):
            return
        for action in list(menu.actions() or []):
            decorateContextMenuAction(action)
            try:
                childMenu = action.menu()
            except Exception:
                childMenu = None
            if childMenu is not None:
                decorateContextMenu(childMenu)
    except Exception as error:
        warnRuntime('decorateContextMenu', error)


def codeEditorRepoRoot() -> Any:
    return Path(__file__).resolve().parent


def codeEditorBaseUrl() -> Any:
    return QUrl()


def codeEditorEmbeddedLibraryId(name: str):
    libraryId = getattr(EmbeddedData, 'EmbeddedLibraryId', None)
    if libraryId is None:
        return None
    normalized = str(name or EMPTY_STRING).strip().upper()
    if not normalized:
        return None
    return getattr(libraryId, normalized, None)


def codeEditorEmbeddedBlob(libraryClassName: str, libraryKey) -> str:
    try:
        libraryClass = getattr(EmbeddedData, str(libraryClassName or EMPTY_STRING).strip(), None)
        libraries = getattr(libraryClass, 'LIBRARIES', {}) if libraryClass is not None else {}
        raw = libraries.get(libraryKey)
        if raw is None:
            return EMPTY_STRING
        if isinstance(raw, str):
            return base64.b64decode(raw.encode('ascii')).decode('utf-8', errors='replace')
        if isinstance(raw, (bytes, bytearray, memoryview)):
            return base64.b64decode(bytes(raw)).decode('utf-8', errors='replace')
        return EMPTY_STRING
    except Exception:
        return EMPTY_STRING


def codeEditorInlineScript(text: str) -> str:
    return str(text or EMPTY_STRING).replace('</script>', '<' + '\\/' + 'script>')


def codeEditorPrismAssetsPresent() -> bool:
    required = [
        ('StylesheetLibraries', codeEditorEmbeddedLibraryId('PRISM_THEME_CSS')),
        ('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_CORE_JS')),
        ('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_PYTHON_JS')),
        ('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_POWERSHELL_JS')),
        ('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_PHP_JS')),
    ]
    try:
        return all(bool(key) and bool(codeEditorEmbeddedBlob(group, key)) for group, key in required)
    except Exception:
        return False


def codeEditorNormalizeLanguage(languageHint: str = EMPTY_STRING, sourceText: str = EMPTY_STRING) -> dict:
    raw = str(languageHint or EMPTY_STRING).strip().lower()
    source = str(sourceText or EMPTY_STRING)
    extension = raw.rsplit('.', 1)[-1] if '.' in raw else raw
    aliases = {
        'py': ('python', 'Python'),
        'python': ('python', 'Python'),
        'js': ('javascript', 'JavaScript'),
        'mjs': ('javascript', 'JavaScript'),
        'cjs': ('javascript', 'JavaScript'),
        'javascript': ('javascript', 'JavaScript'),
        'css': ('css', 'CSS'),
        'php': ('php', 'PHP'),
        'phtml': ('php', 'PHP'),
        'php3': ('php', 'PHP'),
        'php4': ('php', 'PHP'),
        'php5': ('php', 'PHP'),
        'php7': ('php', 'PHP'),
        'php8': ('php', 'PHP'),
        'ps1': ('powershell', 'PowerShell'),
        'psm1': ('powershell', 'PowerShell'),
        'psd1': ('powershell', 'PowerShell'),
        'pwsh': ('powershell', 'PowerShell'),
        'powershell': ('powershell', 'PowerShell'),
        'html': ('markup', 'HTML'),
        'htm': ('markup', 'HTML'),
        'xhtml': ('markup', 'HTML'),
        'markup': ('markup', 'HTML'),
        'xml': ('markup', 'XML'),
        'svg': ('markup', 'SVG'),
    }
    if extension in aliases:
        prismLanguage, label = aliases[extension]
        return {'requested': extension, 'prism': prismLanguage, 'label': label}
    sample = source.lstrip()
    lowSample = sample.lower()
    if lowSample.startswith('<?php') or '<?php' in lowSample[:120]:
        return {'requested': 'php', 'prism': 'php', 'label': 'PHP'}
    if lowSample.startswith('<?xml'):
        label = 'SVG' if '<svg' in lowSample[:500] else 'XML'
        return {'requested': label.lower(), 'prism': 'markup', 'label': label}
    if lowSample.startswith('<!doctype html') or '<html' in lowSample[:500]:
        return {'requested': 'html', 'prism': 'markup', 'label': 'HTML'}
    if '<svg' in lowSample[:500]:
        return {'requested': 'svg', 'prism': 'markup', 'label': 'SVG'}
    if re.search(r'(^|\n)\s*(param\s*\(|\$[A-Za-z_][\w]*\s*=|function\s+[A-Za-z_][\w-]*\s*\{|Get-[A-Za-z]|Set-[A-Za-z]|Write-[A-Za-z])', source, re.IGNORECASE):
        return {'requested': 'powershell', 'prism': 'powershell', 'label': 'PowerShell'}
    if re.search(r'(^|\n)\s*(def|class|import|from)\s+', source):
        return {'requested': 'python', 'prism': 'python', 'label': 'Python'}
    if re.search(r'(^|\n)\s*(function\s+|const\s+|let\s+|var\s+|class\s+)', source):
        return {'requested': 'javascript', 'prism': 'javascript', 'label': 'JavaScript'}
    if re.search(r'(^|\n)\s*<\?php|(^|\n)\s*(namespace|use|class|function)\s+[A-Za-z_]', source):
        return {'requested': 'php', 'prism': 'php', 'label': 'PHP'}
    if re.search(r'(^|\n)\s*[@.#][\w-]+\s*\{|(^|\n)\s*[\w-]+\s*:\s*[^;]+;', source):
        return {'requested': 'css', 'prism': 'css', 'label': 'CSS'}
    return {'requested': 'html', 'prism': 'markup', 'label': 'HTML'}


def codeEditorEscapeText(value: str) -> str:
    return html.escape(str(value or EMPTY_STRING), quote=False)


def codeEditorHtmlShell(title: str, languageLabel: str, readOnly: bool) -> str:
    escapedTitle = codeEditorEscapeText(title or 'Code Editor')
    escapedLabel = codeEditorEscapeText(languageLabel or 'Code')
    editableFlag = 'false' if bool(readOnly) else 'true'
    initialLanguageJson = json.dumps(str(languageLabel or 'Code'))
    editableBoolean = 'false' if bool(readOnly) else 'true'
    prismCss = codeEditorEmbeddedBlob('StylesheetLibraries', codeEditorEmbeddedLibraryId('PRISM_THEME_CSS'))
    prismCore = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_CORE_JS')))
    prismPython = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_PYTHON_JS')))
    prismPowerShell = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_POWERSHELL_JS')))
    prismPhp = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_PHP_JS')))
    return f'''<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{escapedTitle}</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'unsafe-inline' data: blob:; img-src data: file:; style-src 'unsafe-inline' data:; script-src 'unsafe-inline' data:; font-src data: file:;">
<style>
{prismCss}
</style>
<style>
html, body {{
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: #0b1018;
    color: #e8eef6;
    overflow: hidden;
    font-family: Consolas, 'Courier New', monospace;
}}
body {{
    display: flex;
    flex-direction: column;
}}
#flatline-code-wrap {{
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
}}
#flatline-code-header {{
    flex: 0 0 auto;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 10px 14px;
    border-bottom: 1px solid rgba(255,255,255,.12);
    background: #141c28;
    color: #f5c842;
    font-size: 13px;
}}
#flatline-code-title {{
    font-weight: 700;
}}
#flatline-code-language {{
    opacity: .88;
    font-weight: 700;
}}
#flatline-code-scroll {{
    flex: 1 1 auto;
    overflow: auto;
}}
pre[class*="language-"] {{
    margin: 0;
    min-height: 100%;
    border-radius: 0;
    background: #0b1018 !important;
    font-size: 13px;
    line-height: 1.45;
}}
code[class*="language-"] {{
    display: block;
    min-height: 100%;
    outline: none;
    white-space: pre;
}}
.token.keyword,
.token.atrule,
.token.important {{
    font-weight: 700;
}}
.token.tag,
.token.selector,
.token.function,
.token.class-name {{
    font-weight: 600;
}}
.token.comment,
.token.prolog,
.token.doctype,
.token.cdata {{
    font-style: italic;
}}
</style>
<script>
window.Prism = window.Prism || {{}};
window.Prism.manual = true;
</script>
<script>
{prismCore}
</script>
<script>
{prismPython}
</script>
<script>
{prismPowerShell}
</script>
<script>
{prismPhp}
</script>
<script>
(function() {{
    function codeNode() {{
        return document.getElementById('flatline-code-source');
    }}
    function preNode() {{
        return document.getElementById('flatline-code-pre');
    }}
    function labelNode() {{
        return document.getElementById('flatline-code-language');
    }}
    window.codeEditorSetSource = function(text, prismLanguage, languageLabel, editable) {{
        var code = codeNode();
        var pre = preNode();
        if (!code || !pre) {{
            return false;
        }}
        var safeLanguage = (prismLanguage || 'markup').toString().trim() || 'markup';
        code.className = 'language-' + safeLanguage;
        pre.className = 'language-' + safeLanguage;
        code.textContent = (text || '').toString();
        code.setAttribute('contenteditable', editable ? 'true' : 'false');
        var labelNode = labelNode();
        if (labelNode) {{
            labelNode.textContent = (languageLabel || safeLanguage || 'Code').toString();
        }}
        if (window.Prism && typeof window.Prism.highlightElement === 'function') {{
            window.Prism.highlightElement(code);
        }}
        return true;
    }};
    window.codeEditorGetSource = function() {{
        var code = codeNode();
        return code ? (code.textContent || '') : '';
    }};
    document.addEventListener('input', function(event) {{
        var code = codeNode();
        if (!code || event.target !== code) {{
            return;
        }}
        if (window.Prism && typeof window.Prism.highlightElement === 'function') {{
            window.Prism.highlightElement(code);
        }}
    }});
    document.addEventListener('DOMContentLoaded', function() {{
        window.codeEditorSetSource('', 'markup', {initialLanguageJson}, {editableBoolean});
    }});
}})();
</script>
</head>
<body>
<div id="flatline-code-wrap">
    <div id="flatline-code-header">
        <div id="flatline-code-title">{escapedTitle}</div>
        <div id="flatline-code-language">{escapedLabel}</div>
    </div>
    <div id="flatline-code-scroll">
        <pre id="flatline-code-pre" class="language-markup"><code id="flatline-code-source" class="language-markup" contenteditable="{editableFlag}" spellcheck="false"></code></pre>
    </div>
</div>
</body>
</html>'''


class CodeEditor(QWidget):
    def __init__(self, parent=None, app=None, owner=None, title: str = EMPTY_STRING, sourceText: str = EMPTY_STRING, languageHint: str = EMPTY_STRING, readOnly: bool = True):
        super().__init__(parent)
        self.app = app
        self.owner = owner if owner is not None else parent
        self.editorTitle = str(title or 'Code Editor').strip() or 'Code Editor'
        self.languageHint = str(languageHint or EMPTY_STRING).strip()
        self.readOnly = bool(readOnly)
        self.useWebEngine = bool(webEngineAvailable(app) and QWebEngineView is not None and codeEditorPrismAssetsPresent())
        self.pendingEditorPayload = None
        self.lastLoadedPayload = None
        self.fallbackEditor = None
        self.browser = None
        self.printButton = None
        self.saveButton = None
        self.savePdfButton = None
        self._buildUi()
        self.setSourceText(sourceText, languageHint=self.languageHint)

    def _localizedText(self, tokenKey: str, default: str) -> str:
        return localized(self.app or self.owner or self, tokenKey, default)

    def _buildUi(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        buttonRow = QHBoxLayout()
        buttonRow.setContentsMargins(0, 0, 0, 0)
        buttonRow.setSpacing(8)
        self.printButton = QPushButton(self._localizedText('print', 'Print'), self)
        self.saveButton = QPushButton(self._localizedText('save', 'Save'), self)
        self.savePdfButton = QPushButton(self._localizedText('save_pdf', 'Save PDF'), self)
        self.printButton.clicked.connect(self.printDocument)
        self.saveButton.clicked.connect(self.saveDocument)
        self.savePdfButton.clicked.connect(self.saveDocumentAsPdf)
        buttonRow.addWidget(self.printButton)
        buttonRow.addWidget(self.saveButton)
        buttonRow.addWidget(self.savePdfButton)
        buttonRow.addStretch(1)
        layout.addLayout(buttonRow)
        if self.useWebEngine:
            self.browser = createWebEngineView(parent=self, app=self.app, owner=self, ownerName='CodeEditor')
            try:
                self.browser.loadFinished.connect(self._onBrowserLoadFinished)
            except Exception:
                pass
            layout.addWidget(self.browser, 1)
            self._loadHtmlShell()
        else:
            self.fallbackEditor = QPlainTextEdit(self)
            self.fallbackEditor.setReadOnly(self.readOnly)
            try:
                self.fallbackEditor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            except Exception:
                pass
            try:
                self.fallbackEditor.setFont(QFont('Courier New', 10))
            except Exception:
                pass
            layout.addWidget(self.fallbackEditor, 1)
            if self.savePdfButton is not None:
                self.savePdfButton.setEnabled(False)

    def _loadHtmlShell(self):
        if not self.useWebEngine or self.browser is None:
            return
        htmlShell = codeEditorHtmlShell(self.editorTitle, self.currentLanguageLabel(), self.readOnly)
        try:
            self.browser.setHtml(htmlShell, codeEditorBaseUrl())
        except TypeError:
            self.browser.setHtml(htmlShell)

    def _buildPayload(self, sourceText: str = EMPTY_STRING, languageHint: str = EMPTY_STRING) -> dict:
        payload = codeEditorNormalizeLanguage(languageHint or self.languageHint, sourceText)
        payload['title'] = self.editorTitle
        payload['text'] = str(sourceText or EMPTY_STRING)
        payload['readOnly'] = self.readOnly
        return payload

    def currentLanguageLabel(self) -> str:
        payload = self.pendingEditorPayload or self.lastLoadedPayload or codeEditorNormalizeLanguage(self.languageHint, EMPTY_STRING)
        return str(payload.get('label', 'Code') or 'Code')

    def currentLanguageKey(self) -> str:
        payload = self.pendingEditorPayload or self.lastLoadedPayload or codeEditorNormalizeLanguage(self.languageHint, EMPTY_STRING)
        return str(payload.get('requested', payload.get('prism', 'markup')) or 'markup')

    def setSourceText(self, sourceText: str, languageHint: str = EMPTY_STRING):
        if languageHint not in (None, EMPTY_STRING):
            self.languageHint = str(languageHint or EMPTY_STRING).strip()
        self.pendingEditorPayload = self._buildPayload(sourceText, self.languageHint)
        if self.useWebEngine and self.browser is not None:
            self._applyPayloadToBrowser()
            return
        if self.fallbackEditor is not None:
            self.fallbackEditor.setPlainText(str(sourceText or EMPTY_STRING))
            self.lastLoadedPayload = dict(self.pendingEditorPayload or {})

    def _onBrowserLoadFinished(self, ok):
        if bool(ok):
            self._applyPayloadToBrowser()

    def _applyPayloadToBrowser(self):
        if not self.useWebEngine or self.browser is None or self.pendingEditorPayload is None:
            return
        page = self.browser.page() if hasattr(self.browser, 'page') else None
        if page is None or not hasattr(page, 'runJavaScript'):
            return
        payload = dict(self.pendingEditorPayload or {})
        script = 'window.codeEditorSetSource({text}, {prism}, {label}, {editable});'.format(
            text=json.dumps(str(payload.get('text', EMPTY_STRING) or EMPTY_STRING)),
            prism=json.dumps(str(payload.get('prism', 'markup') or 'markup')),
            label=json.dumps(str(payload.get('label', 'Code') or 'Code')),
            editable='false' if bool(self.readOnly) else 'true',
        )
        try:
            page.runJavaScript(script)
            self.lastLoadedPayload = payload
        except Exception as error:
            warnRuntime('CodeEditor._applyPayloadToBrowser', error)

    def currentSourceText(self) -> str:
        if self.fallbackEditor is not None:
            return str(self.fallbackEditor.toPlainText() or EMPTY_STRING)
        payload = self.lastLoadedPayload or self.pendingEditorPayload or {}
        return str(payload.get('text', EMPTY_STRING) or EMPTY_STRING)

    def _defaultFileStem(self) -> str:
        base = re.sub(r'[^A-Za-z0-9._-]+', '_', str(self.editorTitle or 'code_editor')).strip('._')
        return base or 'code_editor'

    def _suggestedSourcePath(self) -> Any:
        extensionMap = {
            'python': '.py',
            'javascript': '.js',
            'css': '.css',
            'xml': '.xml',
            'svg': '.svg',
            'html': '.html',
            'markup': '.html',
        }
        key = self.currentLanguageKey().lower()
        suffix = extensionMap.get(key, '.txt')
        return Path.cwd() / f'{self._defaultFileStem()}{suffix}'

    def saveDocument(self):
        suggestedPath = self._suggestedSourcePath()
        dialogTitle = self._localizedText('save', 'Save')
        chosenPath, _ = QFileDialog.getSaveFileName(self, dialogTitle, str(suggestedPath), 'All Files (*.*)')
        if not chosenPath:
            return
        try:
            Path(chosenPath).write_text(self.currentSourceText(), encoding='utf-8')
            status_bar_fn = getattr(self.app, 'statusBar', None)
            if callable(status_bar_fn):
                try:
                    cast(Any, status_bar_fn()).showMessage(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_SAVED_FILE_TO, 'Saved file to {target}', target=chosenPath), 4000)
                except Exception:
                    pass
        except Exception as error:
            warnRuntime('CodeEditor.saveDocument', error)

    def saveDocumentAsPdf(self):
        if not self.useWebEngine or self.browser is None:
            return
        suggestedPath = Path.cwd() / f'{self._defaultFileStem()}.pdf'
        dialogTitle = localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SAVE_PDF_TITLE, 'Save PDF')
        chosenPath, _ = QFileDialog.getSaveFileName(self, dialogTitle, str(suggestedPath), 'PDF Files (*.pdf)')
        if not chosenPath:
            return
        try:
            self.browser.page().printToPdf(str(chosenPath))
            status_bar_fn = getattr(self.app, 'statusBar', None)
            if callable(status_bar_fn):
                try:
                    cast(Any, status_bar_fn()).showMessage(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_SAVED_PDF_TO, 'Saved PDF to {target}', target=chosenPath), 4000)
                except Exception:
                    pass
        except Exception as error:
            warnRuntime('CodeEditor.saveDocumentAsPdf', error)

    def printDocument(self):
        if not self.useWebEngine or self.browser is None or 'QPrinter' not in globals() or 'QPrintDialog' not in globals():
            return
        try:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            try:
                printer.setResolution(max(300, int(printer.resolution() or 300)))
            except Exception:
                pass
            dialog = QPrintDialog(printer, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            self.browser.print(printer)
        except Exception as error:
            warnRuntime('CodeEditor.printDocument', error)


#  DialogBase  — base QDialog composing LocalizedWidget + common setup
# ══════════════════════════════════════════════════════════════════════════════
class DialogBase(QDialog, LocalizedWidget):
    """
    Base class for CutiePie dialogs.
    Applies standard modal/style/size behavior and exposes small camelCase helpers
    so dialog subclasses stop repeating the same shell/label/button boilerplate.
    """

    def __init__(self, app, modal: bool = True,
                 defaultW: int = 900, defaultH: int = 600,
                 deleteOnClose: bool = True,
                 owner=None, parent=None,
                 title: str = EMPTY_STRING,
                 widthRatio: float | None = None,
                 heightRatio: float | None = None):
        resolvedOwner = owner if owner is not None else (parent if parent is not None else getattr(app, 'mainWindow', None))
        super().__init__(resolvedOwner)
        self.app = app
        self.deleteOnClosePreferred = bool(deleteOnClose)
        self._dialogGeometryLoaded = False
        self._dialogWindowStateApplied = False
        self._savedModalPosition = None
        self.setModal(modal)
        try:
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, deleteOnClose)
        except Exception:
            pass
        try:
            if str(title or EMPTY_STRING).strip():
                self.setWindowTitle(str(title or EMPTY_STRING).strip())
        except Exception:
            pass
        try:
            if app is not None and hasattr(app, '_main_stylesheet'):
                self.setStyleSheet(app.mainStylesheet())
        except Exception as styleErr:
            warnRuntime('DialogBase.__init__', styleErr)
        width_value = int(defaultW)
        height_value = int(defaultH)
        base_window = getattr(app, 'mainWindow', None)
        try:
            if widthRatio is not None and float(widthRatio) > 0:
                if base_window is not None:
                    width_value = max(320, int(base_window.width() * float(widthRatio)))
                else:
                    width_value = max(320, int(width_value * float(widthRatio)))
        except Exception:
            pass
        try:
            if heightRatio is not None and float(heightRatio) > 0:
                if base_window is not None:
                    height_value = max(220, int(base_window.height() * float(heightRatio)))
                else:
                    height_value = max(220, int(height_value * float(heightRatio)))
        except Exception:
            pass
        w, h = self.dialogSize(width_value, height_value)
        self.resize(w, h)
        self.loadSavedGeometry()

    def dialogGeometryKey(self) -> str:
        title = str(self.windowTitle() or EMPTY_STRING).strip().lower()
        safe_title = re.sub(r'[^a-z0-9]+', '_', title).strip('_')
        return f"dialog_geometry::{self.__class__.__name__}::{safe_title or 'default'}"

    def dialogPositionKey(self) -> str:
        title = str(self.windowTitle() or EMPTY_STRING).strip().lower()
        safe_title = re.sub(r'[^a-z0-9]+', '_', title).strip('_')
        return f"{self.__class__.__name__}::{safe_title or 'default'}"

    def modalPositionsRepository(self):
        try:
            service = getattr(getattr(self, 'app', None), 'dbServiceObject', None)
            if service is None and getattr(self, 'app', None) is not None and hasattr(self.app, 'dbService'):
                service = self.app.dbService()
            if service is None:
                service = dbService()
            return getattr(service, 'modalPositions', None)
        except Exception:
            return None

    def loadSavedGeometry(self) -> bool:
        repo = self.modalPositionsRepository()
        if repo is not None:
            try:
                position = repo.load(self.dialogPositionKey())
                if position is not None:
                    if int(position.width or 0) > 0 and int(position.height or 0) > 0:
                        self.resize(int(position.width), int(position.height))
                    self.move(int(position.x or 0), int(position.y or 0))
                    self._savedModalPosition = position
                    self._dialogGeometryLoaded = True
                    return True
            except Exception as error:
                warnRuntime('DialogBase.loadSavedGeometry.db', error)
        settings = getattr(getattr(self, 'app', None), 'settings', None)
        if settings is None:
            return False
        try:
            raw = str(settings.get(self.dialogGeometryKey(), EMPTY_STRING) or EMPTY_STRING).strip()
            if not raw:
                return False
            payload = base64.b64decode(raw.encode('ascii'))
            restored = bool(self.restoreGeometry(payload))
            if restored:
                self._dialogGeometryLoaded = True
            return restored
        except Exception:
            return False

    def saveCurrentGeometry(self):
        try:
            repo = self.modalPositionsRepository()
            if repo is not None:
                repo.save(ModalPosition.fromDialog(self))
        except Exception as error:
            warnRuntime('DialogBase.saveCurrentGeometry.db', error)
        settings = getattr(getattr(self, 'app', None), 'settings', None)
        if settings is None:
            return
        try:
            payload = bytes(self.saveGeometry().data())
            encoded = base64.b64encode(payload).decode('ascii')
            if callable(getattr(settings, 'set', None)):
                settings.set(self.dialogGeometryKey(), encoded)
            elif isinstance(settings, dict):
                settings[self.dialogGeometryKey()] = encoded
        except Exception as error:
            warnRuntime('DialogBase.saveCurrentGeometry', error)

    def applySavedWindowState(self):
        if bool(getattr(self, '_dialogWindowStateApplied', False)):
            return
        self._dialogWindowStateApplied = True
        position = getattr(self, '_savedModalPosition', None)
        if position is None:
            return
        try:
            if bool(getattr(position, 'isMaximized', False)):
                self.showMaximized()
            elif bool(getattr(position, 'isMinimized', False)):
                self.showMinimized()
        except Exception as error:
            warnRuntime('DialogBase.applySavedWindowState', error)

    def showEvent(self, event):
        try:
            if not bool(getattr(self, '_dialogGeometryLoaded', False)):
                self.loadSavedGeometry()
            QTimer.singleShot(0, self.applySavedWindowState)
        except Exception:
            pass
        return super().showEvent(event)

    def moveEvent(self, event):
        try:
            self.saveCurrentGeometry()
        except Exception:
            pass
        return super().moveEvent(event)

    def resizeEvent(self, event):
        try:
            self.saveCurrentGeometry()
        except Exception:
            pass
        return super().resizeEvent(event)

    def changeEvent(self, event):
        try:
            if hasattr(event, 'type') and event.type() == QEvent.Type.WindowStateChange:
                self.saveCurrentGeometry()
        except Exception:
            pass
        return super().changeEvent(event)

    def closeEvent(self, event):
        try:
            self.saveCurrentGeometry()
        except Exception:
            pass
        return super().closeEvent(event)

    def dialogSize(self, defaultW: int, defaultH: int) -> tuple[int, int]:
        """Scale dialog to 90% of main window, clamped to defaults."""
        try:
            win = getattr(self.app, 'mainWindow', None)
            if win is not None:
                ws = win.size()
                w = max(defaultW, min(defaultW + 400, int(ws.width()  * 0.90)))
                h = max(defaultH, min(defaultH + 300, int(ws.height() * 0.92)))
                return w, h
        except Exception:
            pass
        return defaultW, defaultH

    def createRootLayout(self, margins=(18, 16, 18, 16), spacing: int = 12):
        layout = QVBoxLayout(self)
        try:
            left, top, right, bottom = [int(v) for v in margins]
        except Exception:
            left, top, right, bottom = 18, 16, 18, 16
        layout.setContentsMargins(left, top, right, bottom)
        layout.setSpacing(int(spacing or 12))
        return layout

    def createTitleLabel(self, text: str):
        label = QLabel(str(text or EMPTY_STRING))
        label.setStyleSheet(f"color:{self.app.theme.accent};font-size:18px;font-weight:700;padding:0 0 4px 0;")
        return label

    def createSubtitleLabel(self, text: str):
        label = QLabel(str(text or EMPTY_STRING))
        label.setWordWrap(True)
        label.setStyleSheet(f"color:{self.app.theme.muted};padding:0 0 8px 0;")
        return label

    def createStatusLabel(self, text: str = EMPTY_STRING):
        label = QLabel(str(text or EMPTY_STRING))
        label.setWordWrap(True)
        label.setStyleSheet(f"color:{self.app.theme.muted};padding-top:4px;")
        return label

    def createDialogButtons(self, saveText: str = EMPTY_STRING, cancelText: str = EMPTY_STRING):
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        saveButton = buttons.button(QDialogButtonBox.StandardButton.Save)
        cancelButton = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if saveButton is not None:
            saveButton.setText(str(saveText or localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.SAVE)))
            Tooltips.set(saveButton, 'save')
            try:
                saveButton.setIcon(self.app.theme.library.getSVGIcon('save', size=18))
            except Exception:
                pass
        if cancelButton is not None:
            cancelButton.setText(str(cancelText or localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.CANCEL)))
            Tooltips.set(cancelButton, 'cancel')
            try:
                cancelButton.setIcon(self.app.theme.library.getSVGIcon('circle-x', size=18))
            except Exception:
                pass
        return buttons

    def showNonBlocking(self):
        return self.app.showDialogNonBlocking(self)




class CodeEditorDialog(DialogBase):
    def __init__(self, owner=None, app=None, title: str = EMPTY_STRING, sourceText: str = EMPTY_STRING, languageHint: str = EMPTY_STRING, readOnly: bool = True):
        resolvedApp = app if app is not None else getattr(owner, 'app', None)
        super().__init__(resolvedApp, modal=True, defaultW=1180, defaultH=820, deleteOnClose=True, owner=owner, title=str(title or 'Code Editor'))
        self.app = resolvedApp
        layout = self.createRootLayout((12, 12, 12, 12), 8)
        def _textProvider(key: str, default: str) -> str:
            return localized(self.app or self, key, default, getattr(self.app, 'TEXT_ELEMENT', None))
        def _status(message: str, timeout_ms: int = 4000):
            statusBarFactory = getattr(self.app, 'statusBar', None)
            if callable(statusBarFactory):
                try:
                    cast(Any, statusBarFactory()).showMessage(str(message or EMPTY_STRING), int(timeout_ms or 0))
                except Exception:
                    pass
        self.editor = SharedCodeEditorPane(
            parent=self,
            title=title,
            sourceText=sourceText,
            languageHint=languageHint,
            readOnly=readOnly,
            textProvider=_textProvider,
            errorHandler=lambda context, error: warnRuntime(context, error),
            statusHandler=_status,
            normalizeLanguage=codeEditorNormalizeLanguage,
            prismAssetsPresent=codeEditorPrismAssetsPresent,
            htmlShellBuilder=codeEditorHtmlShell,
            baseUrlBuilder=codeEditorBaseUrl,
            browserFactory=lambda parent: createWebEngineView(parent=parent, app=self.app, owner=owner, ownerName='CodeEditor'),
            setSourceFunctionName='window.codeEditorSetSource',
            getSourceScript='window.codeEditorGetSource();',
        )
        layout.addWidget(self.editor, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def focusSearch(self):
        return self.editor.focusSearch()

    def toggleReplacePanel(self):
        return self.editor.toggleReplacePanel()

    def findNext(self):
        return self.editor.findNext()

    def findPrevious(self):
        return self.editor.findPrevious()

    def currentSourceText(self) -> str:
        return self.editor.currentSourceText()

    def saveDocument(self):
        return self.editor.saveDocument()

    def saveDocumentAsPdf(self):
        return self.editor.saveDocumentAsPdf()

    def printDocument(self):
        return self.editor.printDocument()


def showWebEngineSourceModal(owner, title: str, sourceText: str, languageHint: str = EMPTY_STRING):
    ownerApp = getattr(owner, 'app', None)
    dialog = CodeEditorDialog(owner=owner, app=ownerApp, title=title, sourceText=sourceText, languageHint=languageHint or 'html', readOnly=True)
    dialog.exec()


class WebEngineDevToolsDialog(DialogBase):
    def __init__(self, app, owner, targetView, title: str = EMPTY_STRING):
        super().__init__(app, modal=False, defaultW=1100, defaultH=660, deleteOnClose=True, owner=owner, title=title or 'Dev Inspect')
        self.targetView = targetView
        self.devView = None
        outer = self.createRootLayout((0, 0, 0, 0), 0)
        if QWebEngineView is None:
            fallback = QTextBrowser(self)
            fallback.setPlainText('Qt WebEngine is unavailable for Dev Inspect.')
            outer.addWidget(fallback, 1)
            return
        self.devView = QWebEngineView(self)
        outer.addWidget(self.devView, 1)
        try:
            targetPage = self.targetView.page() if hasattr(self.targetView, 'page') else None
            devPage = self.devView.page() if hasattr(self.devView, 'page') else None
            if targetPage is not None and devPage is not None and hasattr(targetPage, 'setDevToolsPage'):
                targetPage.setDevToolsPage(devPage)
        except Exception as error:
            warnRuntime('WebEngineDevToolsDialog.__init__', error)

    def closeEvent(self, event):
        try:
            targetPage = self.targetView.page() if hasattr(self.targetView, 'page') else None
            if targetPage is not None and hasattr(targetPage, 'setDevToolsPage'):
                targetPage.setDevToolsPage(None)
        except Exception:
            pass
        return super().closeEvent(event)


class WebEnginePage(QWebEnginePage if QWebEnginePage is not None else QObject):
    def __init__(self, profile=None, parent=None, app=None, owner=None, ownerName: str = EMPTY_STRING):
        if QWebEnginePage is not None:
            try:
                if profile is not None:
                    super().__init__(profile, parent)
                else:
                    super().__init__(parent)
            except TypeError:
                super().__init__(parent)
        else:
            super().__init__(parent)
        self.app = app
        self.owner = owner
        self.ownerName = str(ownerName or EMPTY_STRING).strip()
        self.externalLinkHandler = None
        self._attachDiagnostics()

    def ownerLabel(self) -> str:
        return webEngineOwnerName(self.owner, self.ownerName or 'WebEnginePage')

    def _attachDiagnostics(self):
        for signalName, handlerName in (
            ('loadStarted', '_onLoadStarted'),
            ('loadProgress', '_onLoadProgress'),
            ('loadFinished', '_onLoadFinished'),
            ('loadingChanged', '_onLoadingChanged'),
            ('certificateError', '_onCertificateError'),
            ('renderProcessTerminated', '_onRenderProcessTerminated'),
        ):
            signalObj = getattr(self, signalName, None)
            handler = getattr(self, handlerName, None)
            if signalObj is None or handler is None:
                continue
            try:
                signalObj.connect(handler)
            except Exception:
                pass

    def _onLoadStarted(self):
        webEnginePrint('LOAD', self.owner, 'load started', detail=f'url={webEnginePrintableUrl(getattr(self, "url", lambda: EMPTY_STRING)())}')

    def _onLoadProgress(self, progress):
        if webEngineDebugEnabled(self.app):
            webEnginePrint('LOAD', self.owner, 'load progress', detail=f'progress={int(progress or 0)}')

    def _onLoadFinished(self, ok):
        if bool(ok):
            if webEngineDebugEnabled(self.app):
                webEnginePrint('LOAD', self.owner, 'load finished', detail='ok=true')
            return
        webEnginePrint('LOAD', self.owner, 'load finished', detail='ok=false')

    def _onLoadingChanged(self, loadingInfo):
        try:
            statusName = webEngineEnumName(loadingInfo.status())
            errorDomain = webEngineEnumName(loadingInfo.errorDomain())
            errorCode = int(loadingInfo.errorCode())
            errorString = str(loadingInfo.errorString() or EMPTY_STRING).strip()
            urlText = webEnginePrintableUrl(loadingInfo.url())
            isErrorPage = bool(getattr(loadingInfo, 'isErrorPage', lambda: False)())
        except Exception as error:
            warnRuntime('WebEnginePage.loadingChanged', error)
            return
        detail = f'status={statusName} domain={errorDomain} code={errorCode} errorPage={isErrorPage} url={urlText}'
        if errorString or 'fail' in statusName.lower() or 'stop' in statusName.lower():
            webEnginePrint('LOAD-ERROR', self.owner, errorString or 'load changed error', detail=detail, sourceId=urlText)
        elif webEngineDebugEnabled(self.app):
            webEnginePrint('LOAD', self.owner, 'loading changed', detail=detail, sourceId=urlText)

    def _onCertificateError(self, certificateError):
        try:
            description = str(certificateError.description() or EMPTY_STRING).strip()
        except Exception:
            description = EMPTY_STRING
        try:
            urlText = webEnginePrintableUrl(certificateError.url())
        except Exception:
            urlText = EMPTY_STRING
        try:
            errorName = webEngineEnumName(certificateError.type())
        except Exception:
            errorName = EMPTY_STRING
        webEnginePrint('CERT', self.owner, description or 'certificate error', detail=f'type={errorName}', sourceId=urlText)

    def _onRenderProcessTerminated(self, terminationStatus, exitCode):
        webEnginePrint('RENDER', self.owner, 'render process terminated', detail=f'status={webEngineEnumName(terminationStatus)} exitCode={int(exitCode or 0)}')

    def acceptNavigationRequest(self, url, navigationType, isMainFrame):
        del isMainFrame
        handler = getattr(self, 'externalLinkHandler', None)
        if callable(handler):
            try:
                navName = webEngineEnumName(navigationType)
                urlText = webEnginePrintableUrl(url)
                if 'LinkClicked' in navName and urlText.startswith(('http://', 'https://', 'ftp://', 'flatline://')):
                    handled = handler(urlText)
                    if handled is not False:
                        return False
            except Exception as error:
                warnRuntime('WebEnginePage.acceptNavigationRequest', error)
        return True

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
        levelName = webEngineEnumName(level)
        kind = webEngineMessageKind(message, sourceID)
        detail = f'level={levelName}'
        webEnginePrint(kind, self.owner, message, detail=detail, sourceId=sourceID, lineNumber=lineNumber)


class WebEngineView(QWebEngineView if QWebEngineView is not None else QWidget):
    def __init__(self, parent=None, app=None, owner=None, ownerName: str = EMPTY_STRING):
        super().__init__(parent)
        self.app = app
        self.owner = owner if owner is not None else parent
        self.ownerName = str(ownerName or EMPTY_STRING).strip()
        self.installPage()

    def ownerLabel(self) -> str:
        return webEngineOwnerName(self.owner, self.ownerName or 'WebEngineView')

    def installPage(self):
        if QWebEnginePage is None:
            return
        profile = None
        oldPage = None
        try:
            oldPage = self.page()
        except Exception:
            oldPage = None
        try:
            if oldPage is not None and hasattr(oldPage, 'profile'):
                profile = oldPage.profile()
        except Exception:
            profile = None
        page = WebEnginePage(profile=profile, parent=self, app=self.app, owner=self.owner, ownerName=self.ownerLabel())
        try:
            self.setPage(page)
        except Exception as error:
            warnRuntime('WebEngineView.installPage', error)
            return
        try:
            if oldPage is not None and oldPage is not page:
                valid = True
                try:
                    import shiboken6  # type: ignore
                    valid = bool(shiboken6.isValid(oldPage))
                except Exception:
                    valid = True
                if valid and hasattr(oldPage, 'deleteLater'):
                    oldPage.deleteLater()
        except Exception as error:
            warnRuntime('WebEngineView.installPage.deleteLater', error)

    def debugSourceEnabled(self) -> bool:
        return webEngineDebugEnabled(self.app)

    def createStandardContextMenu(self):
        # Return an empty menu so Qt's built-in handler never shows it.
        # RightClickMenu.forWebView folds the standard actions in manually.
        try:
            return QMenu(self)
        except Exception:
            return None

    def contextMenuEvent(self, event):
        try:
            RightClickMenu.forWebView(self, event)
        except Exception as e:
            warnRuntime('WebEngineView.contextMenuEvent', e)

    def openDevInspect(self):
        if QWebEngineView is None:
            return
        page = self.page() if hasattr(self, 'page') else None
        if page is None or not hasattr(page, 'setDevToolsPage'):
            return
        ownerWidget = self.owner if isinstance(self.owner, QWidget) else self
        app = self.app or getattr(ownerWidget, 'app', None)
        dialog = WebEngineDevToolsDialog(app, ownerWidget, self, title=f'Dev Inspect — {self.ownerLabel()}')
        try:
            bucket = getattr(self, '_devToolsDialogs', None)
            if bucket is None:
                bucket = []
                self._devToolsDialogs = bucket
            bucket.append(dialog)
            dialog.destroyed.connect(lambda *_: bucket.remove(dialog) if dialog in bucket else None)
        except Exception:
            pass
        try:
            if app is not None and hasattr(app, 'showDialogNonBlocking'):
                app.showDialogNonBlocking(dialog)
            else:
                dialog.show()
                dialog.raise_()
                dialog.activateWindow()
        except Exception as error:
            warnRuntime('WebEngineView.openDevInspect', error)

    def viewSourceDebug(self):
        if not self.debugSourceEnabled():
            return
        page = self.page() if hasattr(self, 'page') else None
        if page is None or not hasattr(page, 'toHtml'):
            return
        title = f"{self.ownerLabel()} Source"
        currentUrl = webEnginePrintableUrl(page.url() if hasattr(page, 'url') else EMPTY_STRING)
        def _handleSource(html):
            sourceText = str(html or EMPTY_STRING)
            banner = webEngineFormatSourceBanner(title, currentUrl)
            try:
                print(banner + sourceText + '\n===== WEBENGINE SOURCE END =====\n', flush=True)
            except Exception:
                pass
            showWebEngineSourceModal(self.owner if isinstance(self.owner, QWidget) else self, title, sourceText, languageHint=currentUrl)
        try:
            page.toHtml(_handleSource)
        except Exception as error:
            warnRuntime('WebEngineView.viewSourceDebug', error)


def createWebEngineView(parent=None, app=None, owner=None, ownerName: str = EMPTY_STRING):
    if QWebEngineView is None:
        raise RuntimeError('Qt WebEngine view is unavailable')
    return WebEngineView(parent=parent, app=app, owner=owner, ownerName=ownerName)

# ══════════════════════════════════════════════════════════════════════════════
#  HtmlBrowserWidget  — reusable browser widget (WebEngine or QTextBrowser)
# ══════════════════════════════════════════════════════════════════════════════
class HtmlBrowserWidget:
    """
    Encapsulates engine detection, deferred setHtml, and find/highlight for
    dialogs that embed an HTML browser.  Used by SearchableHtmlDialog,
    HelpCenterDialog, and PdfViewerDialog.

    Call createBrowser(parent) to build the widget, then setContent(html)
    to load content safely (defers via QtInitGuard if event loop not started).

    Find support: call find(text, forward=True) to highlight in-document.
    """

    def createBrowser(self, parent=None):
        """Create and return the appropriate browser widget."""
        useWebEngine = webEngineAvailable(getattr(self, 'app', None))
        if useWebEngine:
            try:
                browser = createWebEngineView(parent=parent, app=getattr(self, 'app', None), owner=self, ownerName='HtmlBrowserWidget')
                self.htmlBrowser = browser
                self._htmlBrowser = browser
                self.htmlUsingWebEngine = True
                self._htmlUsingWebEngine = True
                try:
                    installModalBridge(browser, getattr(self, 'app', None), owner=self)
                except Exception as bridgeError:
                    warnRuntime('HtmlBrowserWidget.createBrowser.bridge', bridgeError)
                return browser
            except Exception:
                pass
        browser = QTextBrowser(parent)
        browser.setOpenExternalLinks(True)
        self.htmlBrowser = browser
        self._htmlBrowser = browser
        self.htmlUsingWebEngine = False
        self._htmlUsingWebEngine = False
        return browser

    def setContent(self, html: str) -> None:
        """Load HTML into the browser, deferring if event loop not started."""
        browser = getattr(self, '_htmlBrowser', None) or getattr(self, 'htmlBrowser', None)
        if browser is None:
            return
        self.htmlBrowser = browser
        self._htmlBrowser = browser
        usingWebEngine = bool(getattr(self, '_htmlUsingWebEngine', getattr(self, 'htmlUsingWebEngine', False)))
        self.htmlUsingWebEngine = usingWebEngine
        self._htmlUsingWebEngine = usingWebEngine
        htmlText = str(html or EMPTY_STRING)
        with QtInitGuard() as guard:
            guard.defer(lambda: browser.setHtml(htmlText))

    def findInBrowser(self, text: str, forward: bool = True) -> None:
        """
        Search for text in the browser, scrolling to the next match.
        Wraps around to the beginning/end when no match is found.
        """
        browser = getattr(self, '_htmlBrowser', None) or getattr(self, 'htmlBrowser', None)
        if browser is None or not str(text or EMPTY_STRING).strip():
            return
        text = str(text).strip()
        try:
            if getattr(self, '_htmlUsingWebEngine', False):
                try:
                    from PySide6.QtWebEngineWidgets import QWebEngineView as _QWE
                    flags = (_QWE.FindFlag(0) if forward else _QWE.FindFlag.FindBackward)
                    browser.findText(text, flags)
                except Exception:
                    browser.findText(text)
            else:
                from PySide6.QtGui import QTextDocument
                flags = (QTextDocument.FindFlag(0) if forward
                         else QTextDocument.FindFlag.FindBackward)
                if not browser.find(text, flags):
                    # Wrap: move cursor to start (forward) or end (backward)
                    cursor = browser.textCursor()
                    if forward:
                        cursor.movePosition(cursor.MoveOperation.start)
                    else:
                        cursor.movePosition(cursor.MoveOperation.End)
                    browser.setTextCursor(cursor)
                    browser.find(text, flags)
        except Exception as findErr:
            warnRuntime('HtmlBrowserWidget.findInBrowser', findErr)


# ══════════════════════════════════════════════════════════════════════════════
#  ModalPosition  — persisted geometry/state for every dialog/modal
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ModalPosition:
    dialogKey: str
    dialogClass: str
    title: str
    x: int
    y: int
    width: int
    height: int
    isMaximized: bool = False
    isMinimized: bool = False
    updated: datetime.datetime | None = None

    @classmethod
    def fromDialog(cls, dialog):
        geom = None
        try:
            if bool(getattr(dialog, 'isMaximized', lambda: False)() or getattr(dialog, 'isMinimized', lambda: False)()):
                normal = getattr(dialog, 'normalGeometry', lambda: QRect())()
                if hasattr(normal, 'isValid') and bool(normal.isValid()):
                    geom = normal
        except Exception:
            geom = None
        if geom is None:
            try:
                geom = dialog.geometry()
            except Exception:
                geom = QRect(0, 0, 0, 0)
        try:
            x = int(geom.x())
            y = int(geom.y())
            width = int(geom.width())
            height = int(geom.height())
        except Exception:
            x = int(getattr(dialog, 'x', lambda: 0)() or 0)
            y = int(getattr(dialog, 'y', lambda: 0)() or 0)
            width = int(getattr(dialog, 'width', lambda: 0)() or 0)
            height = int(getattr(dialog, 'height', lambda: 0)() or 0)
        return cls(
            dialogKey=str(getattr(dialog, 'dialogPositionKey', lambda: EMPTY_STRING)() or EMPTY_STRING),
            dialogClass=str(type(dialog).__name__),
            title=str(getattr(dialog, 'windowTitle', lambda: EMPTY_STRING)() or EMPTY_STRING),
            x=x,
            y=y,
            width=width,
            height=height,
            isMaximized=bool(getattr(dialog, 'isMaximized', lambda: False)()),
            isMinimized=bool(getattr(dialog, 'isMinimized', lambda: False)()),
            updated=datetime.datetime.now(),
        )


# ══════════════════════════════════════════════════════════════════════════════
class AuthError(DialogBase):
    """Simple auth/key request modal owned by CutiePy."""
    def __init__(self, app, parent=None):
        owner = parent or getattr(app, "mainWindow", None)
        super().__init__(app, modal=True, defaultW=460, defaultH=220, deleteOnClose=False, owner=owner)
        DebuggerBridge.get().beat('INIT', 'AuthError')
        self.model = None
        self.setWindowTitle(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.AI_API_KEY_REQUIRED))  # // localized
        self.message = QLabel(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.API_KEY_REQUIRED))  # // localized
        self.message.setWordWrap(True)
        self.input = QLineEdit()
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        self.status = QLabel(EMPTY_STRING)
        self.status.setWordWrap(True)
        self.saveBtn = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVE))  # // localized
        self.cancelBtn = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.CANCEL))  # // localized
        self.cancelBtn.clicked.connect(self.reject)
        self.saveBtn.clicked.connect(self.onSave)
        row = QHBoxLayout()
        row.addWidget(self.cancelBtn)
        row.addStretch(1)
        row.addWidget(self.saveBtn)
        lay = QVBoxLayout()
        lay.addWidget(self.message)
        lay.addWidget(self.input)
        lay.addWidget(self.status)
        lay.addStretch(1)
        lay.addLayout(row)
        self.setLayout(lay)

    def requestKey(self, model, reason_text: str = EMPTY_STRING) -> bool:
        self.model = model
        provider = normalizeProviderName(getattr(model, DICT_NAME, getattr(model, 'name', EMPTY_STRING)))
        display = providerDisplayNameLocalized(self.app, getattr(model, 'displayName', getattr(model, DICT_NAME, 'Model')))
        isAzure = provider in ('azure', 'azureopenai', 'copilot')
        base = f"{display} needs valid Azure endpoint, deployment, and API key." if isAzure else f"{display} needs a valid API key."
        detail = str(reason_text or EMPTY_STRING).strip()
        self.message.setText((base + "\n\n" + detail).strip() if detail else base)
        self.status.setText(EMPTY_STRING)
        self.input.setText(EMPTY_STRING)
        self.input.setVisible(not isAzure)
        self.show()
        self.raise_()
        self.activateWindow()
        executor = getattr(self.app, 'ExecuteDialogBlocking', None)
        if callable(executor):
            result = executor(self)
        else:
            result = self.exec()
        return bool(result == QDialog.DialogCode.Accepted and str(getattr(self.model, DICT_KEY, EMPTY_STRING) or EMPTY_STRING).strip())

    def onSave(self):
        if self.model is None:
            self.reject()
            return
        provider = normalizeProviderName(getattr(self.model, DICT_NAME, getattr(self.model, 'name', EMPTY_STRING)))
        isAzure = provider in ('azure', 'azureopenai', 'copilot')
        value = self.input.text().strip()
        if not isAzure and not value:
            self.status.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ENTER_API_KEY_OR_CANCEL))  # // localized
            return
        try:
            if self.model.name in ("chatgpt", "chatgtp", "gpt", "openai"):
                self.app.user.openAiApiKey = value
                self.app.settings.set("openai_api_key", value)
                self.model.key = value
            elif self.model.name == "gemini":
                self.app.user.geminiApiKey = value
                self.app.settings.set("gemini_api_key", value)
                self.model.key = value
            elif self.model.name == "ollama":
                self.app.settings.set("ollama_host", value or "http://127.0.0.1:11434")
                self.model.key = value or "http://127.0.0.1:11434"
            elif provider in ("azure", "azureopenai", "copilot"):
                if value:
                    self.app.settings.set("azure_openai_api_key", value)
                    self.model.key = value
                traceAzureSettings(self.app, source='auth-save')
            else:
                self.app.user.anthropicApiKey = value
                self.app.settings.set("anthropic_api_key", value)
                self.model.key = value
            self.app.user.save(self.app.settings)
            refreshRuntimeSettings()
            try:
                self.app.refreshConfig()
                self.app.initLoadKeysPhase(force=True, source='auth-save')
            except Exception as error:
                warnRuntime('AuthError.onSave', error)
                raise
            self.status.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVED))  # // localized
            traceSettingsFlow('AuthError.onSave-exit', provider=provider, accepted=1)
            self.accept()
        except Exception as e:
            traceSettingsFlow('AuthError.onSave-error', provider=provider, error=type(e).__name__, message=str(e))
            self.status.setText(str(e))
            raise


def normalizeErrorCode(code) -> str:
    if code is None:
        return EMPTY_STRING
    value = str(code).strip()
    if not value:
        return EMPTY_STRING
    compact = value.replace("-", "_").replace(" ", "_")
    if compact.isdigit():
        return compact
    return compact.upper() if compact.upper() in ("UNAUTHENTICATED", "PERMISSION_DENIED", "CREDENTIALS_MISSING") else compact.lower()


class ApiCodes:
    def __init__(self, *codes):
        self.codeValues = []
        self.set = set()
        for code in codes:
            self.add(code)

    def add(self, code):
        normalized = normalizeErrorCode(code)
        if not normalized or normalized in self.set:
            return
        self.set.add(normalized)
        self.codeValues.append(normalized)

    def contains(self, code) -> bool:
        return normalizeErrorCode(code) in self.set

    def values(self):
        return list(self.codeValues)


class ProviderApi:
    def __init__(self, provider_name: str, auth_codes=(), auth_type_names=(), auth_tokens=()):
        self.providerName = normalizeProviderName(provider_name)
        self.codes = ApiCodes(*(auth_codes or ()))
        self.authTypeNames = {normalizeErrorCode(name) for name in (auth_type_names or ()) if str(name or EMPTY_STRING).strip()}
        self.authTokens = tuple(str(token or EMPTY_STRING).strip().lower() for token in (auth_tokens or ()) if str(token or EMPTY_STRING).strip())

    @classmethod
    def forProvider(cls, provider_name: str):
        provider = normalizeProviderName(provider_name)
        mapping = {CutiePyDictKey.CHATGTP: cls(
                "chatgtp",
                auth_codes=("401", "403", "AuthenticationError", "PermissionDeniedError", "incorrect_api_key", "invalid_api_key", "invalid_organization"),
                auth_type_names=("AuthenticationError", "PermissionDeniedError"),
                auth_tokens=("incorrect api key provided", "invalid api key", "invalid authentication credentials", "organization", "openai_api_key_not_set", "api key is empty"),
            ),
            CutiePyDictKey.GEMINI: cls(
                "gemini",
                auth_codes=("401", "403", "UNAUTHENTICATED", "PERMISSION_DENIED", "CREDENTIALS_MISSING", "api_key_leaked"),
                auth_type_names=("ClientError", "Unauthenticated", "PermissionDenied"),
                auth_tokens=("unauthenticated", "permission_denied", "credentials_missing", "api key was reported as leaked", "wrong api key", "authentication failed", "gemini_api_key_not_set", "api key is empty"),
            ),
            CutiePyDictKey.CLAUDE: cls(
                "claude",
                auth_codes=("401", "403", "AuthenticationError", "authentication_error", "permission_error"),
                auth_type_names=("AuthenticationError", "PermissionError"),
                auth_tokens=("authentication_error", "permission_error", "x-api-key", "issue with your api key", "anthropic_api_key_not_set", "api key is empty"),
            ),
            CutiePyDictKey.OLLAMA: cls(
                "ollama",
                auth_codes=("401", "403", "authentication_error"),
                auth_type_names=("AuthenticationError",),
                auth_tokens=("unauthorized", "authentication"),
            ),}
        return mapping.get(provider, cls(provider))

    def errorCode(self, error) -> str:
        candidates = []
        if error is None:
            return EMPTY_STRING
        for attr in ("status_code", "status"):
            value = getattr(error, attr, None)
            if value not in (None, EMPTY_STRING):
                candidates.append(value)
        response = getattr(error, "response", None)
        for attr in ("status_code", "status"):
            value = getattr(response, attr, None)
            if value not in (None, EMPTY_STRING):
                candidates.append(value)
        type_name = type(error).__name__
        if type_name:
            candidates.append(type_name)
        lower = str(error or EMPTY_STRING).lower()
        for status_name in ("unauthenticated", "permission_denied", "credentials_missing", "authentication_error", "permission_error"):
            if status_name in lower:
                candidates.append(status_name)
        if "incorrect api key provided" in lower:
            candidates.append("incorrect_api_key")
        if "invalid api key" in lower or "invalid authentication credentials" in lower:
            candidates.append("invalid_api_key")
        if "api key was reported as leaked" in lower:
            candidates.append("api_key_leaked")
        if "organization" in lower and self.providerName == "chatgtp":
            candidates.append("invalid_organization")
        for candidate in candidates:
            if self.codes.contains(candidate):
                return normalizeErrorCode(candidate)
        for candidate in candidates:
            normalized = normalizeErrorCode(candidate)
            if normalized in self.authTypeNames:
                return normalized
        return normalizeErrorCode(candidates[0]) if candidates else EMPTY_STRING

    def isAuthError(self, code) -> bool:
        return self.codes.contains(code)

    def matchesAuthError(self, error) -> bool:
        code = self.errorCode(error)
        if self.isAuthError(code):
            return True
        type_name = normalizeErrorCode(type(error).__name__ if error is not None else EMPTY_STRING)
        if type_name in self.authTypeNames:
            return True
        lower = str(error or EMPTY_STRING).lower()
        return any(token in lower for token in self.authTokens)


class ModelSignals(QObject):
    message = Signal(int, str, str, str)
    busy = Signal(int, bool)
    pending = Signal(int, str, str, str, str)
    pendingCleared = Signal(int, str)
    authError = Signal(object, object, str, str)
    filesReady = Signal(int, object)


class Request:
    def __init__(self, requestId: str, provider_name: str, displayName: str, prompt: str, visible_prompt: str, visible_user_text: str, show_user: bool = True, request_type: str = "prompt"):
        self.id = str(requestId or EMPTY_STRING)
        self.providerName = str(provider_name or EMPTY_STRING)
        self.displayName = str(displayName or EMPTY_STRING)
        self.prompt = str(prompt or EMPTY_STRING)
        self.visiblePrompt = str(visible_prompt or EMPTY_STRING)
        self.visibleUserText = str(visible_user_text or visible_prompt or EMPTY_STRING)
        self.showUser = bool(show_user)
        self.requestType = str(request_type or "prompt")
        self.status = "queued"
        self.createdAt = time.time()
        self.startedAt = None
        self.completedAt = None
        self.response = EMPTY_STRING
        self.error = EMPTY_STRING
        self.authCode = EMPTY_STRING
        self.userShown = False
        self.pendingShown = False
        self.thinkingShown = False
        self.shellCommand = None
        self.shellCommands = []
        self.shellOutput = EMPTY_STRING
        self.shellEvents = []
        self.attachments = []
        self.attachmentNames = []
        self.stopRequested = False
        self.stopEvent = _cprocess.Event()
        self.activeProcess = None
        self.providerAbort = None
        self.systemPromptText = EMPTY_STRING
        self.handbookContextAttached = False
        self.handbookFailureNotified = False

    def rememberShellCommand(self, command: str):
        cleaned = str(command or EMPTY_STRING).strip()
        if not cleaned:
            return None
        payload = {CutiePyDictKey.COMMAND: cleaned, CutiePyDictKey.STARTED_AT: time.time(), CutiePyDictKey.OUTPUT: []}
        self.shellCommand = payload
        self.shellCommands.append(payload)
        self.shellEvents.append({DICT_TYPE: "command", DICT_VALUE: cleaned, CutiePyDictKey.CREATED_AT: time.time()})
        return payload

    def rememberShellOutput(self, text: str):
        value = str(text or EMPTY_STRING)
        if value == EMPTY_STRING:
            return
        self.shellOutput = value
        if self.shellCommand is not None:
            self.shellCommand["output"] = value.splitlines()
            self.shellCommand["completedAt"] = time.time()
        self.shellEvents.append({DICT_TYPE: "output", DICT_VALUE: value, CutiePyDictKey.CREATED_AT: time.time()})


class Javascript:
    class StoredLibraries:
        class LibraryAccessor:
            _LIBRARIES = dict(getattr(getattr(EmbeddedData, "JavascriptLibraries", object()), "LIBRARIES", {}))
            @classmethod
            def getJS(cls, name: str) -> str:
                blob = cls._LIBRARIES.get(str(name or EMPTY_STRING).strip().lower(), EMPTY_STRING)
                if not blob:
                    return EMPTY_STRING
                try:
                    return base64.b64decode(blob.encode("ascii")).decode("utf-8", errors="replace")
                except Exception:
                    return EMPTY_STRING




def _cutiepyQtConnectionType(name: str = 'QueuedConnection', fallback=0):
    try:
        connectionType = getattr(Qt, 'ConnectionType', None)
        if connectionType is not None and hasattr(connectionType, name):
            return getattr(connectionType, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    except Exception:
        pass
    return fallback

def _cutiepyQtKey(name: str, fallback=0):
    try:
        keyNamespace = getattr(Qt, 'Key', None)
        if keyNamespace is not None and hasattr(keyNamespace, name):
            return getattr(keyNamespace, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    except Exception:
        pass
    return fallback

def _cutiepyQtKeyboardModifier(name: str, fallback=0):
    try:
        modifierNamespace = getattr(Qt, 'KeyboardModifier', None)
        if modifierNamespace is not None and hasattr(modifierNamespace, name):
            return getattr(modifierNamespace, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    except Exception:
        pass
    return fallback

class UiProcessMarshaller(QObject):
    invokeSignal = Signal(object, tuple, dict)

    def __init__(self, app, parent=None):
        super().__init__(parent or app)
        self.app = app
        self.invokeSignal.connect(self.run, _cutiepyQtConnectionType('QueuedConnection'))

    @Slot(object, tuple, dict)
    def run(self, callback, args, kwargs):
        try:
            callback(*(args or ()), **(kwargs or {}))
        except Exception as error:
            warnRuntime('UiProcessMarshaller._run', error)

    def invokeOnUiProcess(self, callback, *args, **kwargs):
        if callback is None:
            return
        try:
            appProcess = self.app.process() if hasattr(self.app, 'process') else None
            currentProcess = QProcess.currentProcess() if 'QProcess' in globals() else None
            if appProcess is not None and currentProcess is appProcess:
                callback(*args, **kwargs)
                return
        except Exception:
            pass
        try:
            self.invokeSignal.emit(callback, tuple(args or ()), dict(kwargs or {}))
        except Exception as error:
            warnRuntime('UiProcessMarshaller.invokeOnUiProcess', error)


class RenderScheduler(QObject):
    def __init__(self, app, callback, parent=None):
        super().__init__(parent or app)
        self.app = app
        self.callback = callback
        self.queued = False
        self.stopped = False

    def stop(self):
        self.stopped = True
        self.queued = False

    def request(self, delayMs: int = 0):
        if self.stopped:
            return
        if self.queued:
            return
        self.queued = True
        delay = max(0, int(delayMs or 0))
        try:
            QTimer.singleShot(delay, self.flush)
        except Exception:
            self.flush()

    def flush(self):
        self.queued = False
        if self.stopped:
            return
        try:
            self.callback()
        except Exception as error:
            warnRuntime('RenderScheduler._flush', error)


class BrowserLifecycleController(QObject):
    def __init__(self, chatView, parent=None):
        super().__init__(parent or chatView)
        self.chatView = chatView
        self.upgradeQueued = False
        self.htmlQueued = False
        self.pendingHtml = None
        self.lastHtml = EMPTY_STRING
        self.pageReady = False
        self.readyToRender = False
        self.pendingWebOperations = []
        self.webBridge = None
        self.webChannel = None
        self.isInitializing = False
        self.isShuttingDown = False
        self.renderInProgress = False

    def installEventFilters(self, browser):
        if browser is None:
            return
        try:
            browser.installEventFilter(self.chatView)
        except Exception:
            pass
        try:
            viewport_fn = getattr(browser, 'viewport', None)
            viewport = viewport_fn() if callable(viewport_fn) else None
            if viewport is not None and viewport is not browser and hasattr(viewport, 'installEventFilter'):
                viewport.installEventFilter(self.chatView)
        except Exception as error:
            warnRuntime('BrowserLifecycleController.installEventFilters.viewport', error)


    def canMutate(self) -> bool:
        view = self.chatView
        if self.isShuttingDown or bool(getattr(view.app, '_shutdownStarted', False)):
            return False
        return True

    def requestUpgrade(self, delayMs: int = 0):
        view = self.chatView
        if not bool(getattr(view, '_useWebEngine', False)):
            return
        if isinstance(getattr(view, 'browser', None), QWebEngineView):
            self.readyToRender = True
            return
        if self.upgradeQueued or self.isInitializing:
            return
        delay = max(0, int(delayMs or 0))
        if not bool(getattr(view.app, '_startupHealthy', False)):
            delay = max(delay, 350)
        self.upgradeQueued = True
        try:
            QTimer.singleShot(delay, self.performUpgrade)
        except Exception:
            self.performUpgrade()

    def performUpgrade(self):
        self.upgradeQueued = False
        view = self.chatView
        if not self.canMutate():
            return
        if not bool(getattr(view, '_useWebEngine', False)):
            return
        if isinstance(getattr(view, 'browser', None), QWebEngineView):
            self.readyToRender = True
            self.requestRender(50)
            return
        if not bool(getattr(view.app, '_startupHealthy', False)):
            self.upgradeQueued = True
            try:
                QTimer.singleShot(350, self.performUpgrade)
            except Exception:
                pass
            return
        if self.isInitializing:
            return
        mainLayout = view.layout()
        oldBrowser = getattr(view, 'browser', None)
        idx = mainLayout.indexOf(oldBrowser) if mainLayout is not None and oldBrowser is not None else 0
        self.isInitializing = True
        try:
            newBrowser = createWebEngineView(parent=view, app=getattr(view, 'app', None), owner=view, ownerName='ChatView')
            try:
                newBrowser.setStyleSheet('background: transparent;')
            except Exception:
                pass
            try:
                page = newBrowser.page()
                if page is not None and hasattr(page, 'setBackgroundColor'):
                    page.setBackgroundColor(QColor(0, 0, 0, 0))
            except Exception as _transparentError:
                warnRuntime('PerformUpgrade.background', _transparentError)
            self.installEventFilters(newBrowser)
            if mainLayout is not None and oldBrowser is not None:
                mainLayout.removeWidget(oldBrowser)
                mainLayout.insertWidget(max(0, idx), newBrowser, 1)
            view.browser = newBrowser
            try:
                if oldBrowser is not None:
                    oldBrowser.deleteLater()
            except Exception:
                pass
            self.installWebBridge()
            self.readyToRender = True
        except BaseException as upgradeErr:
            disableWebEngine(view.app, 'BrowserLifecycleController.PerformUpgrade', upgradeErr)
            view.useWebEngine = False
            self.pageReady = False
            self.pendingWebOperations = []
            if oldBrowser is not None:
                view.browser = oldBrowser
            self.readyToRender = True
        finally:
            self.isInitializing = False
        self.requestRender(75)

    def queueHtml(self, htmlDoc: str, delayMs: int = 0):
        self.pendingHtml = str(htmlDoc or EMPTY_STRING)
        if self.htmlQueued:
            return
        if not self.canMutate():
            return
        self.htmlQueued = True
        delay = max(0, int(delayMs or 0))
        try:
            QTimer.singleShot(delay, self.applyHtml)
        except Exception:
            self.applyHtml()

    def applyHtml(self):
        self.htmlQueued = False
        view = self.chatView
        if not self.canMutate():
            return
        if not isinstance(getattr(view, 'browser', None), QWebEngineView):
            try:
                traceChatFlow('chatview-apply-html-no-webengine', getattr(view, 'model', None), None, entries=len(getattr(view, 'entries', []) or []), browser_type=type(getattr(view, 'browser', None)).__name__)
            except Exception:
                pass
            self.requestUpgrade(350)
            return
        htmlDoc = str(self.pendingHtml or EMPTY_STRING)
        self.pendingHtml = None
        if not htmlDoc:
            return
        if htmlDoc == self.lastHtml and self.pageReady:
            try:
                traceChatFlow('chatview-apply-html-skip-same', getattr(view, 'model', None), None, entries=len(getattr(view, 'entries', []) or []), html_len=len(htmlDoc))
            except Exception:
                pass
            return
        self.lastHtml = htmlDoc
        self.pageReady = False
        try:
            traceChatFlow('chatview-apply-html', getattr(view, 'model', None), None, entries=len(getattr(view, 'entries', []) or []), html_len=len(htmlDoc), pending_ops=len(getattr(self, 'pendingWebOperations', []) or []))
        except Exception:
            pass
        # Do not clear pendingWebOperations here. Replies can arrive while
        # QWebEngine is reloading; dropping queued prepend/remove scripts makes
        # the provider look like it returned nothing. Full-render fallback below
        # also rebuilds from self.entries, so preserving operations is safe.
        try:
            view.browser.setHtml(htmlDoc, QUrl('qrc:///'))  # // localized
        except TypeError:
            view.browser.setHtml(htmlDoc)
        except BaseException as error:
            disableWebEngine(view.app, 'BrowserLifecycleController.ApplyHtml', error)
            view.useWebEngine = False
            try:
                if view.browser is not None and hasattr(view.browser, 'setHtml'):
                    view.browser.setHtml(htmlDoc)
            except Exception as fallback_html_error:
                warnRuntime('BrowserLifecycleController.ApplyHtml.fallbackHtml', fallback_html_error)
                try:
                    plain_fn = getattr(view.browser, 'setPlainText', None)
                    if callable(plain_fn) and not isinstance(view.browser, QWebEngineView):
                        plain_fn(view.exportPlainText())
                except Exception as fallback_plain_error:
                    warnRuntime('BrowserLifecycleController.ApplyHtml.plainTextFallback', fallback_plain_error)
            return
        try:
            QTimer.singleShot(0, lambda browser=view.browser: browser.page().runJavaScript('window.scrollTo(0, 0);'))
        except Exception:
            pass

    def installWebBridge(self):
        view = self.chatView
        if not (HAS_QTWEBCHANNEL and QWebChannel is not None):
            return
        # Guard against double-install on the same page
        try:
            currentPage = view.browser.page() if getattr(view, 'browser', None) is not None else None
        except Exception:
            currentPage = None
        if currentPage is not None and getattr(self, '_webBridgePage', None) is currentPage:
            return
        try:
            self.webBridge = ChatViewBridge(view, view)
            self.webBridge.pageReadySignal.connect(self.handlePageReady)
            self.webBridge.eventSignal.connect(self.handleBridgeEvent)
            sharedChannel = getattr(currentPage, '_sharedWebChannel', None)
            if sharedChannel is None:
                currentPageAny = cast(Any, currentPage)
                sharedChannel = QWebChannel(currentPageAny)
                currentPageAny.setWebChannel(sharedChannel)
                currentPageAny._sharedWebChannel = sharedChannel
            self.webChannel = sharedChannel
            try:
                self.webChannel.registerObject('chatBridge', self.webBridge)
            except Exception:
                pass
            try:
                installModalBridge(view.browser, getattr(view, 'app', None), owner=view)
            except Exception as bridgeError:
                warnRuntime('chatBridge.modalBridge', bridgeError)
            self._webBridgePage = currentPage
        except Exception as error:
            self.webBridge = None
            self.webChannel = None
            self._webBridgePage = None
            warnRuntime('chatBridge', error)

    def handlePageReady(self):
        self.pageReady = True
        try:
            traceChatFlow('chatview-page-ready', getattr(self.chatView, 'model', None), None, entries=len(getattr(self.chatView, 'entries', []) or []), pending_ops=len(getattr(self, 'pendingWebOperations', []) or []))
        except Exception:
            pass
        self.flushWebOperations()

    def handleBridgeEvent(self, eventName: str):
        view = self.chatView
        try:
            if getattr(view.app, 'events', None) is not None and str(eventName or EMPTY_STRING).strip():
                view.app.events.dispatchEvent(str(eventName or EMPTY_STRING).strip(), {CutiePyDictKey.MODEL: getattr(view.model, DICT_NAME, EMPTY_STRING)}, source=view)
        except Exception as error:
            if getattr(view.app, 'errors', None) is not None:
                view.app.errors.log('chatBridge', error)
            else:
                warnRuntime('chatBridge', error)

    def runWebScript(self, js: str, callback=None):
        view = self.chatView
        if not bool(getattr(view, '_useWebEngine', False)):
            return False
        payload = str(js or EMPTY_STRING).strip()
        if not payload:
            return False
        try:
            page = view.browser.page()
            if callback is not None:
                page.runJavaScript(payload, callback)
            else:
                page.runJavaScript(payload)
            return True
        except Exception as error:
            warnRuntime('chatViewScript', error)
            return False

    def queueWebOperation(self, js: str, delayMs: int = 0, requiresReady: bool = True):
        payload = str(js or EMPTY_STRING).strip()
        if not payload:
            return
        if bool(getattr(self.chatView, '_useWebEngine', False)) and (not requiresReady or self.pageReady) and not delayMs:
            self.runWebScript(payload)
            return
        self.pendingWebOperations.append({CutiePyDictKey.SCRIPT: payload, CutiePyDictKey.REQUIRES_READY: bool(requiresReady)})
        if delayMs:
            try:
                QTimer.singleShot(max(0, int(delayMs or 0)), self.flushWebOperations)
            except Exception:
                self.flushWebOperations()

    def flushWebOperations(self):
        if not self.pendingWebOperations:
            return
        if not bool(getattr(self.chatView, '_useWebEngine', False)):
            self.pendingWebOperations = []
            return
        if not self.pageReady:
            return
        pending = list(self.pendingWebOperations)
        self.pendingWebOperations = []
        for item in pending:
            if isinstance(item, dict):
                script = str(item.get('script', EMPTY_STRING) or EMPTY_STRING).strip()
                requiresReady = bool(item.get('requiresReady', True))
            else:
                script = str(item or EMPTY_STRING).strip()
                requiresReady = True
            if not script:
                continue
            if requiresReady and not self.pageReady:
                self.pendingWebOperations.append({CutiePyDictKey.SCRIPT: script, CutiePyDictKey.REQUIRES_READY: requiresReady})
                continue
            self.runWebScript(script)

    def markShuttingDown(self):
        self.isShuttingDown = True
        try:
            self.chatView.renderScheduler.stop()
        except Exception:
            pass


    @property
    def useWebEngine(self):
        return bool(self.__dict__.get('_useWebEngine', self.__dict__.get('useWebEngine', False)))

    @useWebEngine.setter
    def useWebEngine(self, value):
        self.__dict__['_useWebEngine'] = bool(value)

    def requestRender(self, delayMs: int = 25):
        view = self.chatView
        if self.isShuttingDown or bool(getattr(view.app, '_shutdownStarted', False)):
            return
        view.renderScheduler.request(max(0, int(delayMs or 0)))

    def performQueuedRender(self):
        view = self.chatView
        if self.isShuttingDown or bool(getattr(view.app, '_shutdownStarted', False)):
            return
        if self.renderInProgress:
            return
        self.renderInProgress = True
        try:
            self.renderNow()
        finally:
            self.renderInProgress = False

    def renderNow(self):
        view = self.chatView
        if self.isShuttingDown or bool(getattr(view.app, '_shutdownStarted', False)):
            return
        htmlDoc = view.exportHtml()
        try:
            traceChatFlow('chatview-render-now', getattr(view, 'model', None), None, entries=len(getattr(view, 'entries', []) or []), html_len=len(htmlDoc), use_webengine=int(bool(getattr(view, '_useWebEngine', False))), browser_type=type(getattr(view, 'browser', None)).__name__)
        except Exception:
            pass
        if bool(getattr(view, '_useWebEngine', False)) and isinstance(getattr(view, 'browser', None), QWebEngineView):
            self.queueHtml(htmlDoc, delayMs=35)
            return
        browser = getattr(view, 'browser', None)
        try:
            if browser is not None and hasattr(browser, 'setHtml'):
                browser.setHtml(htmlDoc)
            scroll_fn = getattr(browser, 'verticalScrollBar', None)
            if callable(scroll_fn):
                bar = scroll_fn()
                if bar is not None:
                    bar.setValue(bar.minimum())
        except Exception as error:
            warnRuntime('BrowserLifecycleController.renderNow.setHtml', error)
            try:
                if browser is not None and hasattr(browser, 'setPlainText'):
                    browser.setPlainText(view.exportPlainText())
            except Exception as fallback_error:
                warnRuntime('BrowserLifecycleController.renderNow.plainTextFallback', fallback_error)
        if bool(getattr(view, '_useWebEngine', False)) and not self.isInitializing:
            self.requestUpgrade(350)

    def deferredRender(self):
        if self.isShuttingDown or bool(getattr(self.chatView.app, '_shutdownStarted', False)):
            return
        self.readyToRender = True
        if bool(getattr(self.chatView, '_useWebEngine', False)):
            self.requestUpgrade(350)
        self.requestRender(50)

    def createInitialBrowser(self):
        """Create QWebEngineView immediately instead of QTextEdit, then install bridge."""
        view = self.chatView
        if not (webEngineAvailable(getattr(view, 'app', None))
                and QWebEngineView is not None):
            # Fallback: original QTextEdit path
            browser = QTextEdit(view)
            browser.setReadOnly(True)
            browser.setAcceptRichText(True)
            browser.setStyleSheet(
                "QTextEdit{background:transparent;border:none;color:#efe7d8;"
                "font-family:Consolas,'Courier New',monospace;}"
            )
            self.installEventFilters(browser)
            return browser

        browser = createWebEngineView(parent=view, app=getattr(view, 'app', None), owner=view, ownerName='ChatView')
        try:
            browser.setStyleSheet('background: transparent;')
        except Exception:
            pass
        try:
            page = browser.page()
            if page is not None and hasattr(page, 'setBackgroundColor'):
                page.setBackgroundColor(QColor(0, 0, 0, 0))
            if page is not None:
                page.externalLinkHandler = lambda urlLike, app=getattr(view, 'app', None): handleModalUrl(app, urlLike)
        except Exception:
            pass
        self.installEventFilters(browser)
        view.browser = browser        # set early so installWebBridge can find it
        self.readyToRender = True
        # Install WebChannel bridge on next event-loop tick (widget not in layout yet)
        try:
            QTimer.singleShot(0, self.installWebBridge)
        except Exception:
            try:
                self.installWebBridge()
            except Exception:
                pass
        return browser


class SafeScrollArea(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._scrollWidget = None
        self._scrollLayout = QVBoxLayout(self)
        self._scrollLayout.setContentsMargins(0, 0, 0, 0)
        self._scrollLayout.setSpacing(0)

    def setWidgetResizable(self, value):  # stub-ok — Qt compat shim
        return None

    def setHorizontalScrollBarPolicy(self, policy):
        del policy
        return None

    def setVerticalScrollBarPolicy(self, policy):
        del policy
        return None

    def setWidget(self, widget):
        if self._scrollWidget is widget:
            return
        if self._scrollWidget is not None:
            try:
                self._scrollLayout.removeWidget(self._scrollWidget)
            except Exception:
                pass
            try:
                self._scrollWidget.setParent(None)
            except Exception:
                pass
        self._scrollWidget = widget
        if widget is not None:
            self._scrollLayout.addWidget(widget)


def createSafeScrollArea(parent=None, owner=None, context: str = 'QScrollArea'):
    try:
        return QScrollArea(parent)
    except BaseException as scrollError:
        warnNonfatal(context, scrollError)
        return SafeScrollArea(parent)


class ChatTranscriptRenderer:
    def __init__(self, chatView):
        self.chatView = chatView
        self.app = chatView.app
        self.model = chatView.model

    def speechBubbleRole(self, entry: dict) -> str:
        label = str(entry.get(DICT_LABEL, EMPTY_STRING) or EMPTY_STRING).strip()
        normalizedLabel = normalizeProviderName(label)
        modelName = str(getattr(self.model, 'display_name', EMPTY_STRING) or getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING).strip()
        normalizedModelName = normalizeProviderName(modelName)
        userNames = {normalizeProviderName('You'),
            normalizeProviderName(str(getattr(getattr(self.app, 'user', None), DICT_NAME, EMPTY_STRING) or EMPTY_STRING)),
            normalizeProviderName(str(getattr(getattr(self.app, 'user', None), 'displayName', lambda: EMPTY_STRING)() or EMPTY_STRING)),}
        userNames.discard(EMPTY_STRING)
        if normalizedLabel in userNames:
            return 'user'
        if normalizedLabel and normalizedLabel == normalizedModelName:
            return 'model'
        if normalizedLabel in {'system', 'auth', 'disabled', 'warn'}:
            return 'system'
        if normalizedLabel.startswith('shell'):
            return 'shell'
        return 'model'


    def prependBubbleScript(self, entry: dict) -> str:
        return 'window.CutiePyChatWidgets&&window.CutiePyChatWidgets.prependBubble(%s);' % json.dumps(self.bubbleHtml(entry))

    def removeBubbleScript(self, message_id: str) -> str:
        return 'window.CutiePyChatWidgets&&window.CutiePyChatWidgets.removeBubble(%s);' % json.dumps(str(message_id or EMPTY_STRING))

    def exportPlainText(self, entries=None) -> str:
        exportEntries = list(self.chatView.entries if entries is None else entries)
        if entries is None:
            disabled = self.chatView.disabledEntry()
            if disabled is not None:
                exportEntries.append(disabled)
        return '\n\n'.join(
            (f"[{str(entry.get(DICT_LABEL, EMPTY_STRING)).strip()}] {str(entry.get(DICT_MESSAGE, EMPTY_STRING) or EMPTY_STRING)}" if str(entry.get(DICT_LABEL, EMPTY_STRING)).strip() else str(entry.get(DICT_MESSAGE, EMPTY_STRING) or EMPTY_STRING))
            for entry in exportEntries
            if str(entry.get(DICT_MESSAGE, EMPTY_STRING) or EMPTY_STRING).strip() or str(entry.get(DICT_LABEL, EMPTY_STRING)).strip()
        ).strip()


    def bubbleHtml(self, entry: dict) -> str:
        """Bubble HTML that always falls back to inline HTML when template is empty."""
        role = self.speechBubbleRole(entry)
        data = {
            DICT_ID: str(entry.get(DICT_ID, EMPTY_STRING) or EMPTY_STRING),
            DICT_LABEL: str(entry.get(DICT_LABEL, EMPTY_STRING) or EMPTY_STRING),
            DICT_MESSAGE: str(entry.get(DICT_MESSAGE, EMPTY_STRING) or EMPTY_STRING),
            CutiePyDictKey.ACCENT: str(entry.get(DICT_COLOR, getattr(self.app.theme, 'accent', '#666666')) or '#666666'),
            DICT_PENDING: bool(entry.get(DICT_PENDING)),
            CutiePyDictKey.ANIMATE: bool(float(entry.get('animate_until', 0) or 0) > time.time()),
            DICT_PROVIDER: str(getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING),
            DICT_ROLE: role,
        }
        htmlText = EMPTY_STRING
        try:
            htmlText = self.app.activeTheme().storedHTMLWidget(Theme.SPEECH_BUBBLE, data)
        except Exception:
            htmlText = EMPTY_STRING
        if htmlText:
            return htmlText
        # Inline fallback — always produces visible bubbles
        entryId = html.escape(data[DICT_ID])
        label = html.escape(data[DICT_LABEL])
        raw_msg = str(data[DICT_MESSAGE] or EMPTY_STRING)
        # Render markdown-style code blocks as <pre>
        import re as _re
        def _fmt_msg(text):
            token_pattern = _re.compile(r"\[\[FLATLINE_MODAL:(?P<label>[^\]|]+)\|(?P<target>[^\]|]+)\|(?P<section>[^\]|]*)\|(?P<provider>[^\]]*)\]\]")
            def _format_plain_segment(segment: str) -> str:
                pieces = []
                last = 0
                for match in token_pattern.finditer(segment or EMPTY_STRING):
                    pieces.append(html.escape(segment[last:match.start()]).replace('\n', '<br>'))
                    label = html.escape(str(match.group('label') or 'Open Settings'))
                    target = json.dumps(normalizeModalTarget(match.group('target') or ModalTargetEnum.PREFERENCES.value))
                    section = json.dumps(normalizeModalSection(match.group('section') or ModalSectionEnum.ALL.value))
                    provider = json.dumps(normalizeProviderName(str(match.group('provider') or EMPTY_STRING)))
                    href = 'flatline://modal/open?target=%s&section=%s&provider=%s' % (
                        urllib.parse.quote(normalizeModalTarget(match.group('target') or ModalTargetEnum.PREFERENCES.value), safe=''),
                        urllib.parse.quote(normalizeModalSection(match.group('section') or ModalSectionEnum.ALL.value), safe=''),
                        urllib.parse.quote(normalizeProviderName(str(match.group('provider') or EMPTY_STRING)), safe=''),
                    )
                    anchor = (
                        f'<a href="{html.escape(href)}" '
                        f'onclick="if(window.CutiePyUi&&window.CutiePyUi.showModal){{window.CutiePyUi.showModal({target}, {section}, {provider});return false;}}return true;" '
                        f'style="color:#9bd1ff;font-weight:700;text-decoration:underline;">{label}</a>'
                    )
                    pieces.append(anchor)
                    last = match.end()
                pieces.append(html.escape(segment[last:]).replace('\n', '<br>'))
                return EMPTY_STRING.join(pieces)
            parts = _re.split(r'```[^\n]*\n?', text)
            out = []
            for idx, part in enumerate(parts):
                if idx % 2 == 1:
                    out.append('<pre style="background:rgba(0,0,0,0.32);padding:8px 10px;border-radius:6px;overflow-x:auto;font-size:12px;line-height:1.4;white-space:pre;">' + html.escape(part.rstrip()) + '</pre>')
                else:
                    out.append(_format_plain_segment(part))
            return EMPTY_STRING.join(out)
        message = _fmt_msg(raw_msg)
        accent = html.escape(data['accent'])
        pendingClass = ' is-pending' if data[DICT_PENDING] else EMPTY_STRING
        provider = html.escape(data[DICT_PROVIDER])
        roleClass = f" role-{html.escape(role)}"
        animateAttr = ' data-flatline-animate="1"' if data['animate'] else EMPTY_STRING
        return (
            f'<article class="speech-bubble-row{roleClass}{pendingClass}" '
            f'data-id="{entryId}" data-provider="{provider}" data-role="{html.escape(role)}"{animateAttr}>'
            f'<div class="speech-bubble-pill" style="background:{accent};">{label}</div>'
            f'<div class="speech-bubble-message">{message}</div>'
            f'</article>'
        )

    def buildTranscriptHtml(self, entries=None) -> str:
        """Fixed version: always produces visible bubbles with inline CSS+JS."""
        theme = self.app.activeTheme()
        exportEntries = list(self.chatView.entries if entries is None else entries)
        if entries is None:
            disabled = self.chatView.disabledEntry()
            if disabled is not None:
                exportEntries.append(disabled)
        cards = [self.bubbleHtml(entry) for entry in exportEntries]
        providerKey = normalizeProviderName(str(getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
        if providerKey in ('chatgtp', 'gpt', 'chatgpt'):
            modelBubbleBackground = 'linear-gradient(135deg, #34C679 0%, #1A7A45 100%)'
            modelBubbleText = '#FFFBE6'
            modelBubbleBorder = 'rgba(52,198,121,0.35)'
        elif providerKey == 'claude':
            modelBubbleBackground = 'linear-gradient(135deg, #E53935 0%, #7B1010 100%)'
            modelBubbleText = '#FFFBE6'
            modelBubbleBorder = 'rgba(229,57,53,0.35)'
        elif providerKey == 'gemini':
            modelBubbleBackground = 'linear-gradient(135deg, #4285F4 0%, #1A56C4 100%)'
            modelBubbleText = '#FFFBE6'
            modelBubbleBorder = 'rgba(66,133,244,0.35)'
        else:
            modelBubbleBackground = 'linear-gradient(135deg, #7C3AED 0%, #4C1D95 100%)'
            modelBubbleText = '#FFFBE6'
            modelBubbleBorder = 'rgba(124,58,237,0.35)'

        outputText = str(getattr(theme, 'output_text', '#f2f4f8') or '#f2f4f8')
        baseBubbleCss = f"""<style>
    html,body{{margin:0;padding:0;background:transparent !important;}}
    body{{padding:10px;color:{outputText};font-family:Consolas,'Courier New',monospace;font-size:13px;line-height:1.55;overflow-x:hidden;scrollbar-color:#7a4a24 rgba(62,34,18,0.12);}}
    #chat-root{{display:flex;flex-direction:column;gap:14px;align-items:stretch;padding:2px 2px 16px;background:transparent !important;}}
    .speech-bubble-row{{display:flex;flex-direction:column;align-items:flex-start;width:100%;visibility:visible !important;opacity:1;}}
    .speech-bubble-row.role-user{{align-items:flex-end;}}
    .speech-bubble-pill{{display:inline-flex;align-items:center;color:#FFFBE6;padding:4px 12px;border-radius:999px;font-weight:700;font-size:11px;letter-spacing:.01em;font-family:Consolas,'Courier New',monospace;box-shadow:0 4px 12px rgba(0,0,0,.22);margin:0 0 5px 10px;}}
    .speech-bubble-row.role-user .speech-bubble-pill{{margin:0 10px 5px 0;}}
    .speech-bubble-message{{position:relative;display:block;max-width:min(84%,900px);background:#FFFBE6;color:#1B2D5B;padding:12px 16px;border-radius:18px;box-shadow:0 8px 24px rgba(0,0,0,.28),0 2px 8px rgba(0,0,0,.18);word-wrap:break-word;overflow-wrap:anywhere;white-space:normal;font-family:Consolas,'Courier New',monospace;font-size:13px;line-height:1.55;border:none !important;margin-top:0 !important;}}
    .speech-bubble-message::before{{display:none !important;content:none !important;}}
    .speech-bubble-row.role-user .speech-bubble-message{{background:linear-gradient(135deg,#1F5FBF 0%,#174995 100%);color:#FFFBE6;}}
    .speech-bubble-row.role-model .speech-bubble-message{{background:{modelBubbleBackground};color:{modelBubbleText};border:1px solid {modelBubbleBorder} !important;}}
    .speech-bubble-row.role-system .speech-bubble-message{{background:rgba(40,44,56,0.7);color:#aab8cc;font-size:11px;border:1px solid rgba(100,120,160,0.18) !important;}}
    .speech-bubble-row.role-shell .speech-bubble-message{{background:linear-gradient(135deg,#16376C 0%,#1F5FBF 100%);color:#FFF4A8;font-family:'Courier New',Courier,monospace;font-size:12px;border:1px solid rgba(255,210,0,0.22) !important;}}
    body::-webkit-scrollbar,#chat-root::-webkit-scrollbar{{width:16px !important;height:16px !important;background:#1b1007 !important;}}
    body::-webkit-scrollbar-track,#chat-root::-webkit-scrollbar-track{{background:linear-gradient(180deg,rgba(126,82,39,.84) 0%,rgba(64,36,17,.92) 100%) !important;border-radius:14px !important;border:1px solid rgba(255,219,154,.18) !important;box-shadow:inset 0 1px 0 rgba(255,244,214,.18),inset 0 -2px 6px rgba(0,0,0,.35) !important;}}
    body::-webkit-scrollbar-thumb,#chat-root::-webkit-scrollbar-thumb{{background:linear-gradient(180deg,#f1cd7e 0%,#cb9042 16%,#9a6230 50%,#66391a 82%,#321809 100%) !important;border-radius:14px !important;border:1px solid rgba(255,234,184,.48) !important;box-shadow:inset 0 1px 0 rgba(255,248,226,.55),inset 0 -2px 4px rgba(40,16,4,.38),0 1px 2px rgba(0,0,0,.25) !important;}}
    body::-webkit-scrollbar-corner,#chat-root::-webkit-scrollbar-corner{{background:#24140b !important;}}
    </style>"""

        jquery = Javascript.StoredLibraries.LibraryAccessor.getJS('jquery')
        # Always embed the inline widget JS so prependBubble works even without WidgetLibrary
        inlineWidgetJs = f'<script>{globals().get("__CHAT_WIDGETS_JS", globals().get("_ChatTranscriptRenderer__CHAT_WIDGETS_JS", ""))}</script>'

        # Do not inject the theme speech-bubble init widget here.
        # The fixed inline widget JS already boots QWebChannel and signals pageReady.
        # Injecting both initializers creates duplicate WebChannel clients on the same page,
        # which causes browser callback mismatches like
        # "channel.execCallbacks[message.id] is not a function".
        return (
            "<!doctype html><html><head><meta charset='utf-8'>"
            + baseBubbleCss
            + f"<script>{jquery}</script>"
            + ("<script src='qrc:///qtwebchannel/qwebchannel.js'></script>" if HAS_QTWEBENGINE else EMPTY_STRING)
            + inlineWidgetJs
            + "</head><body><div id='chat-root'>"
            + EMPTY_STRING.join(cards)
            + "</div></body></html>"
        )


class ModalBridge(QObject):
    def __init__(self, app, owner=None):
        super().__init__(owner)
        self.app = app

    @Slot(str, str, str)
    def showModal(self, modalName: str = ModalTargetEnum.PREFERENCES.value, sectionName: str = ModalSectionEnum.ALL.value, providerName: str = EMPTY_STRING):
        app = getattr(self, 'app', None)
        if app is None:
            return False
        target = normalizeModalTarget(modalName)
        section = normalizeModalSection(sectionName)
        provider = normalizeProviderName(str(providerName or EMPTY_STRING))
        def _open():
            try:
                app.showRequestedModal(target, section=section, provider=provider)
            except Exception as error:
                warnRuntime('ModalBridge.showModal', error)
        try:
            QTimer.singleShot(0, _open)
        except Exception:
            _open()
        return True


def installModalBridge(browser, app, owner=None, bridgeName: str = 'cutiebridge'):
    if browser is None or app is None or not (HAS_QTWEBCHANNEL and QWebChannel is not None):
        return None
    try:
        page = browser.page() if hasattr(browser, 'page') else None
    except Exception:
        page = None
    if page is None:
        return None
    try:
        channel = getattr(page, '_modalBridgeChannel', None)
        bridge = getattr(page, '_modalBridgeObject', None)
        if channel is None:
            channel = getattr(page, '_sharedWebChannel', None)
        if channel is None:
            channel = QWebChannel(page)
            page.setWebChannel(channel)
            page._sharedWebChannel = channel
        if bridge is None:
            bridge = ModalBridge(app, owner or browser)
            page._modalBridgeObject = bridge
        try:
            channel.registerObject(str(bridgeName or 'cutiebridge'), bridge)
        except Exception:
            pass
        page._modalBridgeChannel = channel
        return bridge
    except Exception as error:
        warnRuntime('installModalBridge', error)
        return None


class ChatViewBridge(QObject):
    pageReadySignal = Signal()
    eventSignal = Signal(str)

    def __init__(self, chatView, parent=None):
        super().__init__(parent or chatView)
        self.chatView = chatView

    @Slot()
    def pageReady(self):
        self.pageReadySignal.emit()

    @Slot(str)
    def dispatchEvent(self, eventName: str):
        self.eventSignal.emit(str(eventName or EMPTY_STRING))


class ChatView(QWidget):
    @property
    def useWebEngine(self) -> bool:
        return bool(self.__dict__.get('_useWebEngine', False))

    @useWebEngine.setter
    def useWebEngine(self, value):
        self.__dict__['_useWebEngine'] = bool(value)

    def setUseWebEngine(self, value):
        self.useWebEngine = bool(value)
        return self.useWebEngine

    def __init__(self, app, model, parent=None):
        super().__init__(parent)
        self.app = app
        self.model = model
        self.entries = []
        self.useWebEngine = webEngineAvailable(app)
        self.needsStyleRefresh = False
        self.renderScheduler = RenderScheduler(app, self.performQueuedRender, self)
        self.transcriptRenderer = ChatTranscriptRenderer(self)
        self.browserController = BrowserLifecycleController(self, self)
        self.browserHost = self.browserController
        try:
            self.app.aboutToQuit.connect(self.browserController.markShuttingDown)
        except Exception:
            pass
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        try:
            self.browser = self.browserController.createInitialBrowser()
        except BaseException as browserError:
            disableWebEngine(self.app, 'ChatView.createInitialBrowser', browserError)
            self.useWebEngine = False
            self.browserController.useWebEngine = False
            self.browser = QTextEdit(self)
            self.browser.setReadOnly(True)
            self.browser.setAcceptRichText(True)
            self.browser.setStyleSheet(
                "QTextEdit{background:transparent;border:none;color:#efe7d8;font-family:Consolas,'Courier New',monospace;}"
            )
            try:
                self.browserController.installEventFilters(self.browser)
            except Exception:
                pass
        layout.addWidget(self.browser)
        try:
            QTimer.singleShot(250, self.browserController.deferredRender)
        except Exception:
            self.browserController.deferredRender()

    def requestRender(self, delayMs: int = 25):
        self.browserController.requestRender(delayMs)

    def performQueuedRender(self):
        self.browserController.performQueuedRender()

    def eventFilter(self, watched, event):
        try:
            if getattr(self.app, 'events', None) is not None and self.app.events.eventHandler(watched, event):
                return True
        except Exception as error:
            if getattr(self.app, 'errors', None) is not None:
                self.app.errors.log('eventFilter', error)
            else:
                warnRuntime('eventFilter', error)
        return QWidget.eventFilter(self, watched, event)

    def setStyleSheet(self, style):
        QWidget.setStyleSheet(self, str(style or EMPTY_STRING))
        self.needsStyleRefresh = True
        if not self.useWebEngine:
            try:
                self.browser.setStyleSheet(str(style or EMPTY_STRING))
            except Exception as styleErr:
                warnRuntime('setStyleSheet', styleErr)
        # render() intentionally removed: CSS changes do not affect HTML content.
        # Styling only marks state dirty; actual render is queued later on the scheduler.

    def viewport(self):
        try:
            viewport_fn = getattr(self.browser, 'viewport', None)
            return viewport_fn() if callable(viewport_fn) else self.browser
        except Exception as error:
            warnRuntime('WebEngineView.viewport', error)
            return self.browser

    def setPlaceholderText(self, text):
        if not self.useWebEngine:
            try:
                self.browser.setPlaceholderText(str(text or EMPTY_STRING))
            except Exception as _swallowed:
                warnRuntime('setPlaceholderText', _swallowed)

    def setReadOnly(self, value):
        if not self.useWebEngine:
            try:
                self.browser.setReadOnly(bool(value))
            except Exception as _swallowed:
                warnRuntime('setReadOnly', _swallowed)

    def setAcceptRichText(self, value):
        if not self.useWebEngine:
            try:
                self.browser.setAcceptRichText(bool(value))
            except Exception as _swallowed:
                warnRuntime('setAcceptRichText', _swallowed)

    def appendMessage(self, label: str, message: str, color: str | None = None, message_id: str | None = None, pending: bool = False):
        entry_id = str(message_id or f'msg-{len(self.entries) + 1}-{time.time_ns()}')
        self.entries = [entry for entry in self.entries if entry.get(DICT_ID) != entry_id]
        entry = {DICT_ID: entry_id, DICT_LABEL: str(label or EMPTY_STRING), DICT_MESSAGE: str(message or EMPTY_STRING), DICT_COLOR: str(color or self.app.theme.accent), DICT_PENDING: bool(pending), CutiePyDictKey.ANIMATE_UNTIL: (time.time() + 2.15)}
        self.entries.insert(0, entry)
        try:
            traceChatFlow('chatview-append-message', getattr(self, 'model', None), None, label=str(label or EMPTY_STRING), chars=len(str(message or EMPTY_STRING)), pending=int(bool(pending)), entries=len(self.entries), use_webengine=int(bool(getattr(self, '_useWebEngine', False))), page_ready=int(bool(getattr(getattr(self, 'browserController', None), 'pageReady', False))))
        except Exception:
            pass
        # Reliability beats cleverness here: provider replies were making it
        # back to Python but QWebEngine incremental prepend operations could
        # race page reloads and disappear. Always rebuild the transcript from
        # self.entries so the visible page converges to the authoritative model.
        self.requestRender(0)
        # Also schedule a second render after the current page-load turn. This
        # avoids the exact race seen in logs where a provider reply arrived while
        # QWebEngine was still processing an older setHtml().
        try:
            QTimer.singleShot(75, lambda self=self: self.requestRender(0))
        except Exception:
            pass
        return

    def removeMessage(self, message_id: str):
        before = len(self.entries)
        self.entries = [entry for entry in self.entries if entry.get(DICT_ID) != str(message_id or EMPTY_STRING)]
        if len(self.entries) != before:
            self.requestRender(0)

    def disabledEntry(self):
        if not getattr(self.model, 'isDisabled', None) or not self.model.isDisabled():
            return None
        return {DICT_ID: f"disabled-{normalizeProviderName(getattr(self.model, DICT_NAME, 'model'))}",
            DICT_LABEL: localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DISABLED),  # // localized
            DICT_MESSAGE: self.model.disabledPromptText(),
            DICT_COLOR: str(getattr(self.app.theme, 'muted', '#777777')),
            DICT_PENDING: False,}

    def exportPlainText(self) -> str:
        return self.transcriptRenderer.exportPlainText()

    def toPlainText(self) -> str:
        return self.exportPlainText()

    def exportHtml(self) -> str:
        return self.transcriptRenderer.buildTranscriptHtml()

    def toHtml(self) -> str:
        return self.exportHtml()

    def render(self):
        self.requestRender(25)

    def contextMenuEvent(self, event):
        try:
            menu = RightClickMenu.simple(app=self.app, parent=self)
            menu.addItem('view_source', 'View Source', callback=self._openSourceView)  # // localized
            event.accept()
            menu.exec(event.globalPos())
        except Exception as e:
            warnRuntime('ChatView.contextMenuEvent', e)

    def _openSourceView(self):
        try:
            sourceHtml = self.exportHtml()
            modelName = str(getattr(self.model, 'displayName', None) or getattr(self.model, 'name', 'Chat') or 'Chat')
            dlg = ChatSourceViewDialog(app=self.app, owner=self, title=f'{modelName} — Source', sourceHtml=sourceHtml)
            # Keep a reference so Python GC doesn't collect the dialog before it renders
            if not hasattr(self, '_srcViewDialogs'):
                self._srcViewDialogs = []
            self._srcViewDialogs.append(dlg)
            try:
                dlg.destroyed.connect(lambda: self._srcViewDialogs.remove(dlg) if dlg in self._srcViewDialogs else None)
            except Exception:
                pass
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        except Exception as e:
            warnRuntime('ChatView._openSourceView', e)


class ChatSourceViewDialog(DialogBase):
    """Read-only Prism-highlighted source viewer for a chat transcript."""

    def __init__(self, app, owner, title: str = 'Chat Source', sourceHtml: str = EMPTY_STRING):
        _parent = getattr(app, 'mainWindow', None)
        super().__init__(app, modal=False, defaultW=1100, defaultH=780, deleteOnClose=False, owner=_parent or owner, title=str(title or 'Chat Source'))
        self.app = app
        self._sourceHtml = str(sourceHtml or EMPTY_STRING)
        outer = self.createRootLayout((0, 0, 0, 0), 0)

        if QWebEngineView is not None:
            self._view = createWebEngineView(parent=self, app=app, owner=owner, ownerName='ChatSourceView')
            outer.addWidget(self._view, 1)
            self._view.setHtml(self._buildShell(), QUrl())
        else:
            fallback = QTextEdit(self)
            fallback.setReadOnly(True)
            fallback.setPlainText(self._sourceHtml)
            fallback.setStyleSheet("QTextEdit{background:#0b1018;color:#e8eef6;font-family:Consolas,'Courier New',monospace;font-size:11pt;border:none;}")
            outer.addWidget(fallback, 1)

        bar = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        bar.rejected.connect(self.reject)
        outer.addWidget(bar)

    def _buildShell(self) -> str:
        escapedTitle = html.escape(str(getattr(self, 'windowTitle', lambda: 'Chat Source')() or 'Chat Source'))
        prismCss   = codeEditorEmbeddedBlob('StylesheetLibraries', codeEditorEmbeddedLibraryId('PRISM_THEME_CSS'))
        prismCore  = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_CORE_JS')))
        prismPy    = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_PYTHON_JS')))
        prismJs    = codeEditorInlineScript(codeEditorEmbeddedBlob('JavascriptLibraries', codeEditorEmbeddedLibraryId('PRISM_POWERSHELL_JS')))
        # Escape the raw source so it can be injected as a JS string literal
        rawEscaped = self._sourceHtml.replace('\\', '\\\\').replace('`', '\\`').replace('${', '\\${')

        hasPrism = bool(prismCore)

        if hasPrism:
            highlightBlock = f'''
<style>{prismCss}</style>
<style>
pre[class*="language-"]{{margin:0;background:#0b1018!important;font-size:12px;line-height:1.5;border-radius:0;white-space:pre-wrap;word-break:break-all;}}
code[class*="language-"]{{display:block;outline:none;white-space:pre-wrap;word-break:break-all;}}
</style>
<script>{prismCore}</script>
<script>{prismPy}</script>
<script>{prismJs}</script>
<script>
(function(){{
  var raw = `{rawEscaped}`;
  var pre = document.getElementById('src-pre');
  var code = document.getElementById('src-code');
  code.textContent = raw;
  if(window.Prism){{
    // detect dominant language
    var lang = 'markup';
    if(/def |import |class |print\\(/.test(raw)) lang='python';
    else if(/function |var |const |let |=>/.test(raw)) lang='javascript';
    code.className = 'language-'+lang;
    pre.className  = 'language-'+lang;
    Prism.highlightElement(code);
  }}
}})();
</script>'''
        else:
            highlightBlock = f'''
<script>
(function(){{
  var raw = `{rawEscaped}`;
  document.getElementById('src-code').textContent = raw;
}})();
</script>'''

        return f'''<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{escapedTitle}</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'unsafe-inline' data: blob:; script-src 'unsafe-inline' data:; style-src 'unsafe-inline' data:; font-src data: file:; img-src data: file:;">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:100%;height:100%;background:#0b1018;color:#e8eef6;font-family:Consolas,'Courier New',monospace;font-size:12px;overflow:hidden;display:flex;flex-direction:column;}}
#src-header{{flex:0 0 auto;padding:10px 16px;background:#141c28;color:#f5c842;font-weight:700;font-size:13px;border-bottom:1px solid rgba(255,255,255,.1);display:flex;justify-content:space-between;align-items:center;}}
#src-scroll{{flex:1 1 auto;overflow:auto;padding:0;}}
pre{{margin:0;padding:14px 18px;min-height:100%;font-size:12px;line-height:1.5;white-space:pre-wrap;word-break:break-all;background:#0b1018;}}
code{{font-family:inherit;font-size:inherit;background:transparent;}}
</style>
</head>
<body>
<div id="src-header">
  <span>{escapedTitle}</span>
  <span style="opacity:.6;font-weight:400;font-size:11px;">HTML source</span>
</div>
<div id="src-scroll">
  <pre id="src-pre"><code id="src-code"></code></pre>
</div>
{highlightBlock}
</body>
</html>'''


class PromptsPanel(QWidget):
    sendTo = Signal(str)

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.saved = []
        self.dropdown = None
        self.setFixedHeight(80)
        self.build()

    def lineStyle(self) -> str:
        t = self.app.theme
        return (
            f"QLineEdit{{background:{t.bg_input};color:#f0f0f0;border:1px solid {t.divider};"
            f"border-radius:4px;padding:4px 8px;font-size:10pt;}}"
            f"QLineEdit:focus{{border-color:{t.accent};}}"
        )

    def buttonStyle(self, background: str | None = None) -> str:
        t = self.app.theme
        bg = background or t.bg_input
        top = Color.brightness(bg, 132) if 'Color' in globals() else bg
        mid = Color.brightness(bg, 106) if 'Color' in globals() else bg
        low = Color.brightness(bg, 76) if 'Color' in globals() else bg
        return (
            f"QPushButton{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {top},stop:0.48 {mid},stop:0.52 {bg},stop:1 {low});"
            f"color:{t.text};border:1px solid {Color.brightness(bg, 62) if 'Color' in globals() else t.divider};"
            f"border-radius:0px;padding:4px 10px;font-weight:700;min-height:24px;}}"
            f"QPushButton:hover{{border-color:{t.accent};background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {Color.brightness(bg, 150) if 'Color' in globals() else bg},stop:1 {mid});color:white;}}"
            f"QPushButton:pressed{{background:{low};color:white;padding-top:5px;padding-bottom:3px;}}"
        )

    def build(self):
        t = self.app.theme
        self.setStyleSheet(f"background:{t.bg};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(4)

        row1 = QHBoxLayout()
        row1.setSpacing(4)
        hdr = QLabel(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVED_PROMPTS))  # // localized
        hdr.setFixedWidth(96)
        hdr.setStyleSheet(f"color:{t.muted};font-size:10px;font-weight:700;")
        row1.addWidget(hdr)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SELECT_OR_TYPE_A_SAVED_PROMPT_NAME))  # // localized
        self.entry.setFixedHeight(28)
        self.entry.setStyleSheet(self.lineStyle())
        row1.addWidget(self.entry, 1)
        for label, handler, width in (('▾', self.showDropdown, 28), ('💾 Save', self.savePrompt, None), ('🗑', self.deletePrompt, 32)):
            button = QPushButton(label)
            button.setStyleSheet(self.buttonStyle())
            button.setFixedHeight(28)
            if width:
                button.setFixedWidth(width)
            button.clicked.connect(handler)
            row1.addWidget(button)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(4)
        self.sendLabel = QLabel('Send')  # // localized simple action label
        self.sendLabel.setStyleSheet(f"color:{t.muted};font-size:10px;font-weight:700;")
        row2.addWidget(self.sendLabel)
        self.sendButtons = []
        for model in list(getattr(self.app, 'models', []) or []):
            provider = str(getattr(model, 'name', EMPTY_STRING) or EMPTY_STRING).strip()
            if not provider:
                continue
            label = str(getattr(model, 'displayName', EMPTY_STRING) or providerDisplayNameLocalized(self.app, provider) or provider).strip()
            button = QPushButton(label)
            button.setObjectName(f"savedPromptSend_{provider.replace('-', '_')}")
            button.setProperty('providerName', provider)
            button.setStyleSheet(self.buttonStyle(getattr(self.app.theme, 'sendButtonColor', lambda _p: None)(provider)))
            button.setFixedHeight(28)
            try:
                iconFactory = globals().get('logoIconForProvider')
                icon = iconFactory(provider, 18) if callable(iconFactory) else QIcon()
                if icon is not None and not cast(Any, icon).isNull():
                    button.setIcon(icon)
                    button.setIconSize(QSize(18, 18))
            except Exception as icon_error:
                warnRuntime('PromptsPanel.providerIcon', icon_error)
            button.clicked.connect(lambda _=False, p=provider: self.sendTo.emit(p))
            self.sendButtons.append(button)
            row2.addWidget(button)
        row2.addStretch(1)
        lay.addLayout(row2)
        try:
            self.entry.textChanged.connect(lambda *_args: self.refreshSendControls())
        except Exception as send_control_error:
            warnRuntime('PromptsPanel.refreshSendControls.connect', send_control_error)
        self.refreshSendControls()

    def applyTheme(self):
        self.setStyleSheet(f"background:{self.app.theme.bg};")
        self.entry.setStyleSheet(self.lineStyle())
        if self.dropdown is not None:
            t = self.app.theme
            self.dropdown.setStyleSheet(
                f"QListWidget{{background:{t.bg_input};color:#f0f0f0;border:1px solid {t.accent};border-radius:4px;font-size:10pt;}}"
                f"QListWidget::item{{padding:5px 10px;}}"
                f"QListWidget::item:selected,QListWidget::item:hover{{background:{t.accent};color:white;}}"
            )
        for label in self.findChildren(QLabel):
            if label.text() in (localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVED_PROMPTS), 'Send'):  # // localized
                label.setStyleSheet(f"color:{self.app.theme.muted};font-size:10px;font-weight:700;")
        for button in self.findChildren(QPushButton):
            provider = str(button.property('providerName') or EMPTY_STRING) if hasattr(button, 'property') else EMPTY_STRING
            bg = self.app.theme.sendButtonColor(provider) if provider else None
            button.setStyleSheet(self.buttonStyle(bg))
        self.refreshSendControls()

    def refresh(self):
        try:
            self.saved = promptsLoad()
        except Exception:
            self.saved = []

    def cyclePromptText(self, currentText: str, direction: int) -> str | None:
        self.refresh()
        texts = [EMPTY_STRING] + [str(promptText or EMPTY_STRING) for _promptId, _promptName, promptText in self.saved]
        names = [EMPTY_STRING] + [str(promptName or EMPTY_STRING) for _promptId, promptName, _promptText in self.saved]
        if not texts:
            return None
        currentText = str(currentText or EMPTY_STRING)
        currentName = self.entry.text().strip()
        try:
            index = texts.index(currentText)
        except ValueError:
            try:
                index = names.index(currentName)
            except ValueError:
                index = 0
        index = (index + int(direction)) % len(texts)
        self.entry.setText(names[index])
        return texts[index]

    def getSelectedText(self):
        name = self.entry.text().strip()
        match = next((prompt for prompt in self.saved if prompt[1] == name), None)
        return match[2] if match else None

    def hasSelectedPrompt(self) -> bool:
        try:
            self.refresh()
            name = self.entry.text().strip()
            return bool(name and next((prompt for prompt in self.saved if prompt[1] == name), None))
        except Exception as error:
            warnRuntime('PromptsPanel.hasSelectedPrompt', error)
            return False

    def refreshSendControls(self) -> bool:
        selected = self.hasSelectedPrompt()
        try:
            if getattr(self, 'sendLabel', None) is not None:
                self.sendLabel.setVisible(selected)
            for button in list(getattr(self, 'sendButtons', []) or []):
                button.setVisible(selected)
                button.setEnabled(selected)
        except Exception as error:
            warnRuntime('PromptsPanel.refreshSendControls', error)
        return selected

    def showDropdown(self):
        self.refresh()
        if not self.saved:
            return
        t = self.app.theme
        if self.dropdown and self.dropdown.isVisible():
            self.dropdown.hide()
            return
        if self.dropdown is None:
            self.dropdown = QListWidget()
            self.dropdown.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
            self.dropdown.setStyleSheet(
                f"QListWidget{{background:{t.bg_input};color:#f0f0f0;border:1px solid {t.accent};border-radius:4px;font-size:10pt;}}"
                f"QListWidget::item{{padding:5px 10px;}}"
                f"QListWidget::item:selected,QListWidget::item:hover{{background:{t.accent};color:white;}}"
            )
            self.dropdown.itemClicked.connect(lambda item: (self.entry.setText(cast(Any, item).text()), cast(Any, self.dropdown).hide()))
        self.dropdown.clear()
        for _promptId, promptName, _promptText in self.saved:
            QListWidgetItem(promptName, self.dropdown)
        pos = self.entry.mapToGlobal(QPoint(0, 0))
        height = min(len(self.saved) * 26 + 8, 220)
        screenHeight = QCutiePy.primaryScreen().size().height()
        y = pos.y() + self.entry.height() if pos.y() + self.entry.height() + height < screenHeight else pos.y() - height
        self.dropdown.setGeometry(pos.x(), y, self.entry.width() + 32, height)
        self.dropdown.show()
        self.dropdown.setFocus()

    def savePrompt(self):
        getter = getattr(self.app, '_lastInputText', None)
        if not callable(getter):
            return
        promptText = str(getter() or EMPTY_STRING)
        if not promptText or not promptText.strip():
            return
        compact = ' '.join(promptText.split())
        promptName = compact[:60] + ('...' if len(compact) > 60 else EMPTY_STRING)
        promptsSave(promptName, promptText)
        self.refresh()
        self.entry.setText(promptName)

    def deletePrompt(self):
        promptName = self.entry.text().strip()
        if not promptName:
            return
        match = next((prompt for prompt in self.saved if prompt[1] == promptName), None)
        if not match:
            return
        answer = QMessageBox.question(
            self,
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_DELETE_PROMPT_TITLE, 'Delete Prompt'),
            localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_DELETE_PROMPT_MESSAGE, 'Delete {promptName}?', promptName=promptName),  # // localized,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            promptsDelete(match[0])
            self.refresh()
            self.entry.clear()


class Prompt:
    class Macros:
        DEFAULT_ROWS = [
            {DICT_SHORTCUT: "~t", DICT_REPLACEMENT: "Think longer for a better answer. ", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~s", DICT_REPLACEMENT: "Search the web. ", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~f", DICT_REPLACEMENT: "Return a complete file. ", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~r", DICT_REPLACEMENT: "The code is messy! Refactor it. ", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~d", DICT_REPLACEMENT: "Are you sure it's done? Check and make sure. Trace debug and handle errors. ", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~fire", DICT_REPLACEMENT: "🔥", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~e", DICT_REPLACEMENT: "🍆", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~|", DICT_REPLACEMENT: "👍", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~!", DICT_REPLACEMENT: "👎", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~:)", DICT_REPLACEMENT: "😊", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~:(", DICT_REPLACEMENT: "☹️", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~:'(", DICT_REPLACEMENT: "😭", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~:P", DICT_REPLACEMENT: "😛", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~a", DICT_REPLACEMENT: "👽", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~b", DICT_REPLACEMENT: "💥", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~c", DICT_REPLACEMENT: "🚀", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~g", DICT_REPLACEMENT: "👻", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~h", DICT_REPLACEMENT: "❤️", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~i", DICT_REPLACEMENT: "✨", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~j", DICT_REPLACEMENT: "😂", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~k", DICT_REPLACEMENT: "🔑", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~l", DICT_REPLACEMENT: "⚡", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~m", DICT_REPLACEMENT: "🌙", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~n", DICT_REPLACEMENT: "🎵", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~o", DICT_REPLACEMENT: "🛸", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~p", DICT_REPLACEMENT: "🐧", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~q", DICT_REPLACEMENT: "👑", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~u", DICT_REPLACEMENT: "🦄", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~v", DICT_REPLACEMENT: "✌️", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~w", DICT_REPLACEMENT: "🌊", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~x", DICT_REPLACEMENT: "☑", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~y", DICT_REPLACEMENT: "🤘", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~z", DICT_REPLACEMENT: "⚡", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~_", DICT_REPLACEMENT: "☐", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "--", DICT_REPLACEMENT: "–", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "---", DICT_REPLACEMENT: "—", DICT_ENABLED: 1},
            {DICT_SHORTCUT: '">', DICT_REPLACEMENT: "“", DICT_ENABLED: 1},
            {DICT_SHORTCUT: '"<', DICT_REPLACEMENT: "”", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "'>", DICT_REPLACEMENT: "‘", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "'<", DICT_REPLACEMENT: "’", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "oCo", DICT_REPLACEMENT: "©", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "oTMo", DICT_REPLACEMENT: "™", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "oRo", DICT_REPLACEMENT: "®", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "-L-", DICT_REPLACEMENT: "£", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "-c-", DICT_REPLACEMENT: "¢", DICT_ENABLED: 1},
            {DICT_SHORTCUT: "oDo", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "oNOWo", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/0", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/1", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/2", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/3", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/4", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/5", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/6", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/7", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/8", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
            {DICT_SHORTCUT: "~/9", DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1},
        ]
        cacheLock = _cprocess.RLock()
        compiledRegex: Any = None
        cursorRegex: Any = None
        cachedSignature: Any = None

        class stringFactory:
            @staticmethod
            def defaultRows() -> list:
                return [dict(row) for row in Prompt.Macros.DEFAULT_ROWS]

            @staticmethod
            def loadRows() -> list:
                try:
                    customized = str(settingsGet("prompt_macros_customized", "0") or "0") == "1"
                except Exception:
                    customized = False
                if customized:
                    try:
                        rows = promptMacrosLoad()
                    except Exception:
                        rows = []
                    return [
                        {DICT_ID: row.get(DICT_ID),
                            DICT_SHORTCUT: str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING),
                            DICT_REPLACEMENT: str(row.get(DICT_REPLACEMENT, EMPTY_STRING) or EMPTY_STRING),
                            DICT_ENABLED: 1 if str(row.get(DICT_ENABLED, 1)) not in ("0", "false", "False") else 0,
                            CutiePyDictKey.SORT_ORDER: int(row.get("sortOrder", row.get("sort_order", 0)) or 0),}
                        for row in rows
                    ]
                return Prompt.Macros.stringFactory.defaultRows()

            @staticmethod
            def editorRows() -> list:
                rows = Prompt.Macros.stringFactory.loadRows()
                for idx, row in enumerate(rows):
                    row.setdefault("sortOrder", idx)
                    row.setdefault(DICT_ENABLED, 1)
                    row.setdefault(DICT_REPLACEMENT, EMPTY_STRING)
                return rows

            @staticmethod
            def buildReplacementMap() -> dict:
                rows = Prompt.Macros.stringFactory.loadRows()
                macroMap = {}
                for row in rows:
                    shortcut = str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING).strip()
                    if not shortcut:
                        continue
                    if not int(row.get(DICT_ENABLED, 1) or 0):
                        macroMap.pop(shortcut, None)
                        continue
                    macroMap[shortcut] = str(row.get(DICT_REPLACEMENT, EMPTY_STRING) or EMPTY_STRING)
                now = datetime.datetime.now()
                if "oDo" in macroMap:
                    macroMap["oDo"] = now.strftime("%Y-%m-%d")
                if "oNOWo" in macroMap:
                    macroMap["oNOWo"] = now.strftime("%Y-%m-%d %H:%M:%S")
                if any(key.startswith("~/") for key in macroMap.keys()):
                    try:
                        saved = promptsLoad() or []
                    except Exception:
                        saved = []
                    for idx in range(10):
                        token = f"~/{idx}"
                        if token not in macroMap:
                            continue
                        macroMap[token] = str(saved[idx][2] or EMPTY_STRING) if idx < len(saved) else EMPTY_STRING
                return macroMap

            @staticmethod
            def buildSignature(rows: list | None = None) -> str:
                entries = rows if rows is not None else Prompt.Macros.stringFactory.loadRows()
                parts = []
                for row in entries:
                    shortcut = str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING).strip()
                    if not shortcut:
                        continue
                    enabled = "1" if int(row.get(DICT_ENABLED, 1) or 0) else "0"
                    parts.append(f"{shortcut}|{enabled}")
                return "\n".join(parts)

            @staticmethod
            def generateRegex(tokens: list[str], anchorEnd: bool = False):
                ordered = [token for token in sorted({str(token or EMPTY_STRING) for token in tokens if str(token or EMPTY_STRING)}, key=len, reverse=True)]
                if not ordered:
                    return None
                pattern = "(?:" + "|".join(re.escape(token) for token in ordered) + ")"
                if anchorEnd:
                    pattern += r"$"
                return re.compile(pattern)

            @classmethod
            def rebuildCache(cls, force: bool = False):
                with Prompt.Macros.cacheLock:
                    rows = cls.loadRows()
                    signature = cls.buildSignature(rows)
                    if not force and signature == Prompt.Macros.cachedSignature and Prompt.Macros.compiledRegex is not None:
                        return Prompt.Macros.compiledRegex
                    tokens = [str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING).strip() for row in rows if str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING).strip()]
                    Prompt.Macros.compiledRegex = cls.generateRegex(tokens, anchorEnd=False)
                    Prompt.Macros.cursorRegex = cls.generateRegex(tokens, anchorEnd=True)
                    Prompt.Macros.cachedSignature = signature
                    return Prompt.Macros.compiledRegex
                # Explicit fallthrough fallback for strict detector/runtime clarity.
                return None

            @classmethod
            def compiled(cls):
                if Prompt.Macros.compiledRegex is None:
                    cls.rebuildCache()
                return Prompt.Macros.compiledRegex

            @classmethod
            def cursorCompiled(cls):
                if Prompt.Macros.cursorRegex is None:
                    cls.rebuildCache()
                return Prompt.Macros.cursorRegex

        @classmethod
        def resetCache(cls):
            with cls.cacheLock:
                cls.compiledRegex = None
                cls.cursorRegex = None
                cls.cachedSignature = None

    class stringFactory:
        @classmethod
        def buildMacroMap(cls):
            return Prompt.Macros.stringFactory.buildReplacementMap()

        @classmethod
        def applyMacros(cls, text: str) -> str:
            value = str(text or EMPTY_STRING)
            pattern = Prompt.Macros.stringFactory.compiled()
            if not pattern or not value:
                return value
            replacements = cls.buildMacroMap()
            return pattern.sub(lambda match: replacements.get(match.group(0), match.group(0)), value)

        @classmethod
        def applyAtCursor(cls, text: str, cursorPosition: int):
            value = str(text or EMPTY_STRING)
            pos = max(0, min(int(cursorPosition or 0), len(value)))
            pattern = Prompt.Macros.stringFactory.cursorCompiled()
            if not pattern or pos <= 0:
                return value, pos, None
            prefix = value[:pos]
            match = pattern.search(prefix)
            if not match:
                return value, pos, None
            token = match.group(0)
            replacements = cls.buildMacroMap()
            replacement = str(replacements.get(token, token) or token)
            updated = value[:match.start()] + replacement + value[pos:]
            newPos = match.start() + len(replacement)
            return updated, newPos, token

class PromptInput(QLineEdit):
    def __init__(self, app, model, parent=None):
        super().__init__(parent)
        self.app = app
        self.model = model
        self.promptHistory = []
        self.promptHistoryIndex = -1
        self.unsavedDraft = EMPTY_STRING
        self.macroGuard = False
        self.promptHistory = []
        self.promptHistoryIndex = -1
        self.unsavedDraft = EMPTY_STRING
        try:
            self.setMinimumHeight(42)
            self.setStyleSheet('QLineEdit{background:#111827;color:#F8FAFC;border:1px solid #5B8DEF;border-radius:6px;padding:8px 10px;selection-background-color:#5B8DEF;selection-color:#FFFFFF;}')
            placeholderText = localizationKeyText(getattr(self, 'app', None), getattr(CutiePyLocalizationTokenEnum, 'UI_PROMPT_INPUT_PLACEHOLDER', CutiePyLocalizationTokenEnum.SEARCH_OR_FILTER), 'Type a prompt or command…')  # // localized
            self.setPlaceholderText(placeholderText)
        except Exception:
            pass

    def focusInEvent(self, event):
        super().focusInEvent(event)
        try:
            self.app.rememberActivePromptInput(self.model)
        except Exception as _swallowed:
            warnRuntime('focusInEvent', _swallowed)

    def reloadPromptHistory(self):
        if not bool(getattr(self.app, '_startupHealthy', True)):
            try:
                QTimer.singleShot(500, self.reloadPromptHistory)
            except Exception:
                pass
            self.promptHistory = []
            self.promptHistoryIndex = -1
            self.unsavedDraft = self.text()
            return
        try:
            self.promptHistory = list(promptHistoryLoad(promptHistorySourceForModel(self.model), 200) or [])
        except Exception:
            self.promptHistory = []
        self.promptHistoryIndex = -1
        self.unsavedDraft = self.text()

    def rememberSentPrompt(self, text: str):
        value = str(text or EMPTY_STRING).strip()
        if not value:
            return
        promptHistorySave(promptHistorySourceForModel(self.model), value)
        self.promptHistory = [item for item in self.promptHistory if item != value]
        self.promptHistory.insert(0, value)
        self.promptHistory = self.promptHistory[:200]
        self.promptHistoryIndex = -1
        self.unsavedDraft = EMPTY_STRING

    def insertPickedCharacter(self, value: str):
        if not value:
            return
        pos = self.cursorPosition()
        current = self.text()
        self.setText(current[:pos] + value + current[pos:])
        self.setCursorPosition(pos + len(value))

    def openEmojiPicker(self):
        dialog = EmojiPickerDialog(self)
        dialog.accepted.connect(lambda: self.insertPickedCharacter(getattr(dialog, 'selectedCharacter', EMPTY_STRING)))
        try:
            self.app.showDialogNonBlocking(dialog)
        except Exception:
            dialog.open()

    def openSpecialCharacterPicker(self):
        dialog = SpecialCharacterPickerDialog(self)
        dialog.accepted.connect(lambda: self.insertPickedCharacter(getattr(dialog, 'selectedCharacter', EMPTY_STRING)))
        try:
            self.app.showDialogNonBlocking(dialog)
        except Exception:
            dialog.open()

    def expandPromptMacros(self, text: str) -> str:
        return Prompt.stringFactory.applyMacros(text)

    def applyTypedMacro(self):
        if self.macroGuard:
            return
        try:
            self.macroGuard = True
            updated, newPos, matched = Prompt.stringFactory.applyAtCursor(self.text(), self.cursorPosition())
            if matched:
                self.setText(updated)
                self.setCursorPosition(newPos)
        finally:
            self.macroGuard = False


    def cyclePromptHistory(self, direction: int) -> bool:
        if not self.promptHistory:
            self.reloadPromptHistory()
        if not self.promptHistory:
            return False
        if self.promptHistoryIndex == -1:
            self.unsavedDraft = self.text()
            self.promptHistoryIndex = 0 if direction < 0 else -1
            if direction > 0:
                return False
        else:
            self.promptHistoryIndex += 1 if direction < 0 else -1
        if self.promptHistoryIndex < -1:
            self.promptHistoryIndex = -1
        if self.promptHistoryIndex >= len(self.promptHistory):
            self.promptHistoryIndex = len(self.promptHistory) - 1
        if self.promptHistoryIndex == -1:
            self.setText(self.unsavedDraft)
        else:
            self.setText(self.promptHistory[self.promptHistoryIndex])
        self.setCursorPosition(len(self.text()))
        return True

    def cycleSavedPrompt(self, direction: int) -> bool:
        panel = getattr(self.app, 'promptsPanel', None)
        if panel is None or not hasattr(panel, 'cyclePromptText'):
            return False
        newText = panel.cyclePromptText(self.text(), direction)
        if newText is None:
            return False
        self.setText(newText)
        self.setCursorPosition(len(self.text()))
        currentName = EMPTY_STRING
        try:
            currentName = panel.entry.text().strip()
        except Exception as _swallowed:
            warnRuntime('cycleSavedPrompt', _swallowed)
        if hasattr(self.app, 'setSavedPromptStatus'):
            self.app.setSavedPromptStatus(currentName, self.text())
        return True


    def keyPressEvent(self, event):
        try:
            key = event.key()
            modifiers = event.modifiers()
            if key == Qt.Key.Key_Tab and modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                inputs = list(getattr(self.app, 'promptInputs', lambda: [])() or [])
                if self in inputs and len(inputs) >= 2:
                    index = inputs.index(self)
                    step = -1 if modifiers == Qt.KeyboardModifier.ShiftModifier else 1
                    target = inputs[(index + step) % len(inputs)]
                    if target is not None:
                        target.setFocus(Qt.FocusReason.TabFocusReason)
                        target.selectAll()
                        event.accept()
                        return
            if modifiers & Qt.KeyboardModifier.ControlModifier:
                if key == Qt.Key.Key_1:
                    self.openSpecialCharacterPicker()
                    event.accept()
                    return
                if key == Qt.Key.Key_3:
                    self.openEmojiPicker()
                    event.accept()
                    return
                text = event.text() or EMPTY_STRING
                if key == Qt.Key.Key_At or text == '@' or (modifiers & Qt.KeyboardModifier.ShiftModifier and key == Qt.Key.Key_2):
                    self.openEmojiPicker()
                    event.accept()
                    return
            if modifiers == Qt.KeyboardModifier.NoModifier:
                if key == Qt.Key.Key_Up and self.cyclePromptHistory(-1):
                    event.accept()
                    return
                if key == Qt.Key.Key_Down and self.cyclePromptHistory(1):
                    event.accept()
                    return
                if key == Qt.Key.Key_Left and self.cursorPosition() == 0 and self.cycleSavedPrompt(-1):
                    event.accept()
                    return
                if key == Qt.Key.Key_Right and self.cursorPosition() == len(self.text()) and self.cycleSavedPrompt(1):
                    event.accept()
                    return
        except Exception as error:
            warnRuntime('PromptInput.keyPressEvent', error)
        super().keyPressEvent(event)
        try:
            modifiers = event.modifiers()
            if event.text() and not (modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)):
                self.applyTypedMacro()
        except Exception as error:
            warnRuntime('PromptInput.keyPressEvent.applyTypedMacro', error)


EMOJI_CATEGORIES = {CutiePyDictKey.POPULAR: "😀 😃 😄 😁 😆 😅 😂 🤣 😊 😇 🙂 🙃 😉 😌 😍 🥰 😘 😋 😎 🤓 🥳 🤯 🤠 🫡 🤩 🥹 😴 🤤 🤗 🤔 🫠 😶‍🌫️",
    CutiePyDictKey.FACES: "😐 😑 😶 🫥 😏 😒 🙄 😬 😮‍💨 😮 😯 😲 😳 🥺 😢 😭 😤 😠 😡 🤬 😱 😨 😰 😥 😓 🤢 🤮 🤧 😷 🤒 🤕 🥴 😵 😵‍💫 🥶 🥵",
    CutiePyDictKey.HANDS: "👍 👎 👊 ✊ 🤛 🤜 👏 🙌 🫶 🤝 🙏 ✌️ 🤞 🫰 🤟 🤘 👌 🫡 ☝️ 👆 👇 👈 👉 ✍️ 💪 🖐️ ✋ 🖖 👋 🤙",
    CutiePyDictKey.PEOPLE: "🧑 👨 👩 👶 🧒 👦 👧 🧑‍💻 👨‍💻 👩‍💻 🧑‍💼 👨‍💼 👩‍💼 🧑‍🔧 🧑‍🎨 🧑‍🚀 🧑‍🍳 🧑‍🏫 🧙 🧛 🧟 🦸 🦹 🧜 🧚 🫃 🫄 🤰",
    CutiePyDictKey.NATURE: "🔥 🌟 ⭐ ✨ ⚡ ☀️ 🌤️ ⛅ 🌧️ ⛈️ ❄️ ☁️ 🌈 🌊 💧 🌪️ 🌋 🌍 🌎 🌏 🌙 🌕 🌖 🌗 🌘 🌑 🌱 🌿 ☘️ 🍀 🌵 🌴 🌳 🌲 🌸 🌹 🌺 🌻 🌼",
    CutiePyDictKey.ANIMALS: "🐶 🐱 🐭 🐹 🐰 🦊 🐻 🐼 🐨 🐯 🦁 🐮 🐷 🐸 🐵 🙈 🙉 🙊 🐔 🐧 🐦 🐤 🐣 🦆 🦅 🦉 🦇 🐺 🐗 🐴 🦄 🐝 🪲 🐞 🦋 🐢 🐍 🦎 🦂 🦀 🐙 🦑 🦈 🐬 🐳",
    CutiePyDictKey.FOOD: "🍎 🍊 🍋 🍌 🍉 🍇 🍓 🫐 🍒 🍑 🥭 🍍 🥥 🥝 🍅 🥑 🥦 🥬 🥒 🌽 🥕 🫑 🌶️ 🍆 🥔 🧄 🧅 🍞 🥐 🥨 🧀 🍗 🍖 🥩 🍔 🍟 🍕 🌮 🌯 🥙 🍜 🍝 🍣 🍤 🍩 🍪 🎂 🍰 🧁 🍫 🍿 ☕ 🍵 🧃 🥤 🍺 🍷 🥃",
    CutiePyDictKey.TRAVEL: "🚗 🚕 🚙 🚌 🚎 🏎️ 🚓 🚑 🚒 🚐 🚚 🚜 🛵 🚲 🛴 🛹 🚂 ✈️ 🛫 🛬 🚀 🛸 🚁 ⛵ 🛶 🚤 🗺️ 🧭 ⛽ 🏁",
    CutiePyDictKey.OBJECTS: "⌚ 📱 💻 🖥️ ⌨️ 🖱️ 🖨️ 📷 📹 🎥 💡 🔦 🕯️ 🔋 🪫 🔌 💸 💵 💰 💎 🧰 🔨 🪓 🧲 🧪 🧬 💊 🩹 🛒 🎁 🎈 🎉 🪩 🧨",
    CutiePyDictKey.SYMBOLS: "❤️ 🩷 🧡 💛 💚 💙 🩵 💜 🤎 🖤 🩶 🤍 💔 ❣️ 💕 💞 💓 💗 💖 💘 💝 ☮️ ✝️ ☪️ 🕉️ ☸️ ✡️ 🔯 ♈ ♉ ♊ ♋ ♌ ♍ ♎ ♏ ♐ ♑ ♒ ♓ ✅ ❌ ⚠️ 🚫 1️⃣ 2️⃣ 3️⃣ #️⃣ *️⃣",}

SPECIAL_CHARACTERS = [
    "•","·","—","–","…","§","¶","†","‡","©","®","™","°","±","×","÷","≈","≠","≤","≥","∞","√","∑","π","µ","Ω","∆","∂","∫","←","→","↑","↓","↔","↕","⇒","⇐","⇄","✓","✔","✗","✘","★","☆","◆","◇","■","□","●","○","▲","△","▼","▽","♠","♣","♥","♦","♪","♫","♭","♯","¿","¡","¢","£","€","¥","₿","@","#","&","§","¶"
]

class CharacterGridDialog(DialogBase):
    def __init__(self, parent=None, title="Picker", groups=None, columns=14):
        app = getattr(parent, 'app', None)
        if app is None:
            try:
                ownerWindow = parent.window() if parent is not None and hasattr(parent, 'window') else None
                app = getattr(ownerWindow, 'app', None)
            except Exception:
                app = None
        super().__init__(app, modal=True, defaultW=980, defaultH=720, deleteOnClose=True, owner=parent)
        self.selectedCharacter = EMPTY_STRING
        self.groups = groups or {}
        self.columns = max(8, int(columns or 14))
        self.setWindowTitle(title)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)
        self.search = QLineEdit()
        placeholder = 'Search or filter'
        try:
            if self.app is not None and hasattr(self.app, 'Localization'):
                placeholder = localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SEARCH_OR_FILTER)  # // localized
        except Exception:
            pass
        self.search.setPlaceholderText(placeholder)
        self.search.textChanged.connect(self.rebuild)
        outer.addWidget(self.search)
        self.scroll = createSafeScrollArea(owner=self, context='CharacterGridDialog.scroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self.scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.container = QWidget()
        self.layoutRoot = QVBoxLayout(self.container)
        self.layoutRoot.setContentsMargins(0, 0, 0, 0)
        self.layoutRoot.setSpacing(10)
        self.scroll.setWidget(self.container)
        self.rebuild()

    def allValues(self):
        values = []
        for _name, bucket in self.groups.items():
            values.extend(str(bucket).split())
        return values

    def rebuild(self):
        while self.layoutRoot.count():
            item = self.layoutRoot.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        needle = (self.search.text() or EMPTY_STRING).strip().lower()
        for groupName, bucket in self.groups.items():
            chars = [value for value in str(bucket).split() if not needle or needle in value.lower() or needle in groupName.lower()]
            if not chars:
                continue
            title = QLabel(groupName)
            title.setStyleSheet("font-weight:700;font-size:11pt;padding-top:4px;")
            self.layoutRoot.addWidget(title)
            panel = QFrame()
            grid = QGridLayout(panel)
            grid.setHorizontalSpacing(6)
            grid.setVerticalSpacing(6)
            grid.setContentsMargins(0, 0, 0, 0)
            for index, value in enumerate(chars):
                button = QPushButton(value)
                button.setMinimumHeight(34)
                button.setMinimumWidth(52)
                button.setStyleSheet("font-size:18px;padding:4px 8px;")
                button.clicked.connect(lambda _=False, v=value: self.pick(v))
                grid.addWidget(button, index // self.columns, index % self.columns)
            self.layoutRoot.addWidget(panel)
        self.layoutRoot.addStretch(1)

    def pick(self, value: str):
        self.selectedCharacter = str(value or EMPTY_STRING)
        self.accept()

class EmojiPickerDialog(CharacterGridDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent, title=localizationKeyText(parent, CutiePyLocalizationTokenEnum.UI_EMOJI_PICKER_TITLE, 'Emoji Picker'), groups=EMOJI_CATEGORIES, columns=16)  # // localized

class SpecialCharacterPickerDialog(CharacterGridDialog):
    def __init__(self, parent=None):
        groups = {localizationKeyText(parent, CutiePyLocalizationTokenEnum.UI_SPECIAL_CHARACTER_PICKER_TITLE, 'Special Character Picker'): ' '.join(SPECIAL_CHARACTERS)}  # // localized
        super().__init__(parent=parent, title=localizationKeyText(parent, CutiePyLocalizationTokenEnum.UI_SPECIAL_CHARACTER_PICKER_TITLE, 'Special Character Picker'), groups=groups, columns=12)  # // localized


class SearchableHtmlDialog(DialogBase):
    def __init__(self, app, title: str, htmlText: str, width: int = 960, height: int = 720, showCloseButton: bool = True):
        DebuggerBridge.get().beat('INIT', 'SearchableHtmlDialog')
        super().__init__(app, modal=True, defaultW=int(width or 960), defaultH=int(height or 720), deleteOnClose=True)
        self.htmlText = str(htmlText or EMPTY_STRING)
        self.usingWebEngine = webEngineAvailable(app)
        self.setWindowTitle(title)
        outer = self.createRootLayout((16, 14, 16, 14), 8)
        searchRow = QHBoxLayout()
        self.searchInput = QLineEdit()
        self.searchInput.setPlaceholderText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SEARCH))  # // localized
        findPrev = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.PREVIOUS))  # // localized
        findNext = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.NEXT))  # // localized
        try:
            findPrev.setIcon(self.app.activeTheme().library.getSVGIcon('previous', 16))
            findNext.setIcon(self.app.activeTheme().library.getSVGIcon('next', 16))
        except Exception as _swallowed:
            warnRuntime('__init__', _swallowed)
        searchRow.addWidget(self.searchInput, 1)
        searchRow.addWidget(findPrev)
        searchRow.addWidget(findNext)
        outer.addLayout(searchRow)
        if self.usingWebEngine:
            try:
                self.browser = createWebEngineView(parent=self, app=self.app, owner=self, ownerName='SearchableHtmlDialog')
            except BaseException as error:
                disableWebEngine(self.app, 'SearchableHtmlDialog.browser', error)
                self.usingWebEngine = False
                self.browser = QTextBrowser(self)
                self.browser.setOpenExternalLinks(True)
        else:
            self.browser = QTextBrowser(self)
            self.browser.setOpenExternalLinks(True)
        with QtInitGuard() as guard:
            guard.defer(lambda: self.browser.setHtml(self.normalizeHtml(self.htmlText)))
        outer.addWidget(self.browser, 1)
        if showCloseButton:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(self.reject)
            outer.addWidget(buttons)
        self.searchInput.returnPressed.connect(self.findNext)
        self.searchInput.textChanged.connect(self.findNext)
        findNext.clicked.connect(self.findNext)
        findPrev.clicked.connect(self.findPrevious)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.focusSearch)

    def normalizeHtml(self, htmlText: str) -> str:
        htmlText = str(htmlText or EMPTY_STRING)
        if '<html' in htmlText.lower():
            return htmlText
        if getattr(self.app, 'activeTheme', None) is not None:
            try:
                return self.app.wrapHtmlDocument(self.windowTitle(), htmlText, bodyClass='doc-shell')
            except Exception as _swallowed:
                warnRuntime('_normalizeHtml', _swallowed)
        return htmlText

    def focusSearch(self):
        self.searchInput.setFocus()
        self.searchInput.selectAll()

    def findInWebEngine(self, needle: str, backward: bool = False):
        if not needle:
            return
        flags = QWebEnginePage.FindFlag.FindBackward if backward and QWebEnginePage is not None else QWebEnginePage.FindFlag(0) if QWebEnginePage is not None else 0
        try:
            self.browser.findText(EMPTY_STRING)
        except Exception as _swallowed:
            warnRuntime('_findInWebEngine', _swallowed)
        try:
            self.browser.findText(needle, flags)
        except Exception:
            try:
                self.browser.page().findText(needle, flags)
            except Exception as _swallowed:
                warnRuntime('_findInWebEngine', _swallowed)

    def findNext(self):
        needle = (self.searchInput.text() or EMPTY_STRING).strip()
        if not needle:
            return
        if self.usingWebEngine:
            self.findInWebEngine(needle, backward=False)
            return
        if not self.browser.find(needle):
            cursor = self.browser.textCursor()
            cursor.movePosition(cursor.MoveOperation.start)
            self.browser.setTextCursor(cursor)
            self.browser.find(needle)

    def findPrevious(self):
        needle = (self.searchInput.text() or EMPTY_STRING).strip()
        if not needle:
            return
        if self.usingWebEngine:
            self.findInWebEngine(needle, backward=True)
            return
        if not self.browser.find(needle, QTextDocument.FindFlag.FindBackward):
            cursor = self.browser.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.browser.setTextCursor(cursor)
            self.browser.find(needle, QTextDocument.FindFlag.FindBackward)


class HelpSection:
    def __init__(self, app):
        self.app = app

    def localizationOwnerAndLanguage(self):
        owner = resolveLocalizationOwner(self.app)
        if isinstance(owner, tuple) and len(owner) >= 2:
            return owner[0], owner[1]
        localizationOwner = getattr(self.app, 'localization', None) or owner or self.app
        language = getattr(self.app, 'language', 0)
        return localizationOwner, language

    def title(self) -> str:  # stub-ok — abstract base, subclasses override
        return EMPTY_STRING

    def iconKey(self) -> str:
        return 'about'

    def anchor(self) -> str:
        return re.sub(r'[^a-z0-9]+', '-', self.title().lower()).strip('-') or 'section'

    def iconHtml(self, size: int = 20, wrapperClass: str = 'hc-icon-badge') -> str:
        svg = self.app.activeTheme().library.getSvgMarkup(self.iconKey(), size=size)
        return f"<span class='{wrapperClass}'>{svg}</span>"

    def toHTML(self) -> str:  # stub-ok — abstract base, subclasses override
        return EMPTY_STRING

    def helpCenterContent(self) -> str:
        return self.toHelpCenterHTML()

    def toHelpCenterHTML(self) -> str:  # stub-ok — abstract base, subclasses override
        return EMPTY_STRING


class HelpFeaturesSection(HelpSection):
    def title(self) -> str:
        return localizationMenuText(self.app, CutiePyLocalizationMenuTextEnum.HELP_FEATURES, 'Help Features')

    def iconKey(self) -> str:
        return 'feature'

    def toHTML(self) -> str:
        return self.app.localization.helpHtml(self.app, self.app.language) + self.app.supportHtml()

    def toHelpCenterHTML(self) -> str:
        quickTokens = [
            CutiePyLocalizationTokenEnum.HELP_CENTER_QUICK_REOPEN,
            CutiePyLocalizationTokenEnum.HELP_CENTER_QUICK_PROMPT_HISTORY,
            CutiePyLocalizationTokenEnum.HELP_CENTER_QUICK_PRINT_CHATS,
        ]
        items = EMPTY_STRING.join(
            f'<li>{html.escape(localizationTokenText(self.app, token))}</li>'
            for token in quickTokens
        )
        return (
            f"<section id='{self.anchor()}' class='hc-panel'>"
            f"<div class='hc-panel-header'>{self.iconHtml()}<div><h2>{html.escape(self.title())}</h2><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.QUICK_START))}</p></div></div>"
            f"<blockquote>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.HELP_CENTER_OPERATOR_QUOTE))}</blockquote>"
            f"<ul class='hc-list-tight'>{items}</ul>"
            f"<hr>"
            f"<div class='hc-summary-grid'>"
            f"<div class='hc-micro-card'><h3>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.FEATURE_TITLE))}</h3><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.HELP_CENTER_FEATURES_SUMMARY))}</p></div>"
            f"<div class='hc-micro-card'><h3>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.WHATS_NEW_TITLE))}</h3><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.HELP_CENTER_NEW_SUMMARY))}</p></div>"
            f"</div>"
            f"</section>"
        )


class ChangeLogSection(HelpSection):
    def title(self) -> str:
        return localizationMenuText(self.app, CutiePyLocalizationMenuTextEnum.CHANGELOG, 'Changelog')

    def iconKey(self) -> str:
        return 'update'

    def toHTML(self) -> str:
        rows = getChangelog()
        return self.app.localization.changelogHtml(self.app, rows, self.app.language) + self.app.supportHtml()

    def toHelpCenterHTML(self) -> str:
        rows = list(getChangelog() or [])[:4]
        cards = []
        for cid, cdate, summary, details in rows:
            cards.append(
                f"<div class='hc-timeline-item'><div class='hc-version-pill'>v1.{html.escape(str(cid))}</div>"
                f"<div><h3>{html.escape(str(summary or 'Untitled change'))}</h3><p class='hc-muted'>{html.escape(str(cdate)[:10] if cdate else EMPTY_STRING)}</p><p>{html.escape(str(details or EMPTY_STRING)[:240])}</p></div></div>"
            )
        if not cards:
            cards.append(f"<p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.RELEASE_HISTORY_EMPTY))}</p>")
        return (
            f"<section id='{self.anchor()}' class='hc-panel'>"
            f"<div class='hc-panel-header'>{self.iconHtml()}<div><h2>{html.escape(self.title())}</h2><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.RELEASE_HISTORY))}</p></div></div>"
            + EMPTY_STRING.join(cards) +
            "</section>"
        )


class DevelopersSection(HelpSection):
    def title(self) -> str:
        return localizationMenuText(self.app, CutiePyLocalizationMenuTextEnum.FOR_DEVELOPERS, 'For Developers')

    def iconKey(self) -> str:
        return 'code'

    def toHTML(self) -> str:
        return self.app.buildApiDocumentationHtml()

    def toHelpCenterHTML(self) -> str:
        bullets = [
            localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.DEVELOPERS_BULLET_ONE),
            localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.DEVELOPERS_BULLET_TWO),
            localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.DEVELOPERS_BULLET_THREE),
        ]
        items = EMPTY_STRING.join(f'<li>{html.escape(item)}</li>' for item in bullets)
        return (
            f"<section id='{self.anchor()}' class='hc-panel'>"
            f"<div class='hc-panel-header'>{self.iconHtml()}<div><h2>{html.escape(self.title())}</h2><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.DEVELOPERS_SUMMARY))}</p></div></div>"
            f"<p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.DEVELOPERS_INTRO))}</p>"
            f"<ul class='hc-list-tight'>{items}</ul>"
            f"</section>"
        )


class AboutSection(HelpSection):
    def title(self) -> str:
        return localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_TITLE, 'About')

    def iconKey(self) -> str:
        return 'about'

    def toHTML(self) -> str:
        version = self.app.version
        sky = embeddedDataUrl('tama_sky.svg', 'image/svg+xml')
        pet = embeddedDataUrl('tama_fox_idle.svg', 'image/svg+xml')
        cake = embeddedDataUrl('tama_cake.svg', 'image/svg+xml')
        return (
            "<style>"
            ".flatline-about-shell{position:relative;padding:18px;border-radius:18px;overflow:hidden;background:#dff3ff;color:#10263a;}"
            ".flatline-about-bg{position:absolute;inset:0;background-image:url('" + sky + "');background-size:cover;background-position:center;opacity:.95;}"
            ".flatline-about-inner{position:relative;z-index:2;background:rgba(255,255,255,.72);backdrop-filter:blur(2px);border:1px solid rgba(255,255,255,.6);border-radius:16px;padding:18px;}"
            ".flatline-tama-card{margin-top:18px;display:flex;align-items:center;gap:18px;padding:14px;border-radius:16px;background:rgba(8,25,40,.08);}"
            ".flatline-tama-pet{width:128px;height:128px;image-rendering:pixelated;background:#d8f1ff;border:2px solid #7fbce5;border-radius:12px;padding:8px;}"
            ".flatline-tama-meta h3{margin:0 0 8px 0;font-size:20px;}"
            ".flatline-tama-meta p{margin:4px 0;}"
            ".flatline-tama-feed{display:inline-flex;align-items:center;gap:8px;margin-top:8px;padding:6px 10px;border-radius:999px;background:#FFFBE6;color:#204b6d;border:1px solid #9ed0ef;font-weight:700;}"
            ".flatline-tama-feed img{width:18px;height:18px;}"
            "</style>"
            "<div class='flatline-about-shell'>"
            "<div class='flatline-about-bg'></div>"
            "<div class='flatline-about-inner'>"
            f"<h1>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_APP_TITLE, 'CutiePie'))}</h1>"  # // localized
            f"<p><b>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.VERSION_LABEL))}</b> {html.escape(version.displayString())}<br>"
            f"<b>MD5:</b> {html.escape(version.md5)}<br>"
            f"<b>Copyright:</b> &copy; {version.year}<br>"
            f"<b>Author:</b> {html.escape(version.author)} &lt;<a href='mailto:trenttompkins@gmail.com'>trenttompkins@gmail.com</a>&gt;<br>"
            f"<b>Contact:</b> <a href='tel:+17244315207'>(724) 431-5207</a><br>"
            f"<b>Homepage:</b> <a href='{html.escape(version.homepage)}'>{html.escape(version.homepage)}</a><br>"
            f"<b>Repository:</b> <a href='{html.escape(version.url)}'>{html.escape(version.url)}</a></p>"
            f"<p><b>User:</b> {html.escape(self.app.user.displayName())}</p>"
            f"<p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_SUMMARY))}</p>"
            "<div class='flatline-tama-card'>"
            "<img class='flatline-tama-pet' src='" + pet + "' alt='" + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TITLE, 'Tamagotchi')) + "'>"  # // localized
            "<div class='flatline-tama-meta'>"
            f"<h3>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TITLE, 'Tamagotchi'))}</h3>"  # // localized
            f"<p>💩💩  {html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_NEEDS_CLEANUP_AND_SNACK, 'Needs cleanup and a snack.'))}</p>"  # // localized
            f"<p>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_INTRO_SHORT, 'A tiny blocky buddy lives in this About box now.'))}</p>"  # // localized
            "<div class='flatline-tama-feed'><img src='" + cake + "' alt='Cake'> " + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_FEED, 'Feed')) + "</div>"  # // localized
            "</div></div>"
            f"{self.app.supportHtml()}"
            "</div></div>"
        )

    def toHelpCenterHTML(self) -> str:
        version = self.app.version
        return (
            f"<section id='{self.anchor()}' class='hc-panel'>"
            f"<div class='hc-panel-header'>{self.iconHtml()}<div><h2>{html.escape(self.title())}</h2><p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_SUMMARY))}</p></div></div>"
            f"<div class='hc-stat-grid'>"
            f"<div class='hc-stat'><span>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.VERSION_LABEL))}</span><strong>{html.escape(version.displayString())}</strong></div>"
            f"<div class='hc-stat'><span>MD5</span><strong>{html.escape(version.md5[:12])}</strong></div>"
            f"<div class='hc-stat'><span>{html.escape(localizationMenuText(self.app, CutiePyLocalizationMenuTextEnum.LANGUAGE_MENU))}</span><strong>{html.escape(self.app.localization.languageName(self.app.language))}</strong></div>"
            f"<div class='hc-stat'><span>User</span><strong>{html.escape(self.app.user.name)}</strong></div>"
            f"<div class='hc-stat'><span>Author</span><strong>Trent Tompkins</strong></div>"
            f"<div class='hc-stat'><span>Contact</span><strong><a href='mailto:trenttompkins@gmail.com'>trenttompkins@gmail.com</a> &middot; <a href='tel:+17244315207'>(724) 431-5207</a></strong></div>"
            f"</div>"
            f"<p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_DETAIL))}</p>"
            f"<div class='hc-support'>{self.app.supportHtml()}</div>"
            f"</section>"
        )



class HelpCenter:
    TOC_KEY = 'table_of_contents'
    TOC_VERSION = 3

    def __init__(self, app):
        self.app = app
        self.sections = list(self.app.helpCenterSections() or [])
        self.tableOfCentents = self.loadTableOfCentents()
        self.tableOfContents = self.tableOfCentents

    def plainText(self, value: str) -> str:
        text = re.sub(r'<style\b[^>]*>.*?</style>', ' ', str(value or EMPTY_STRING), flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<script\b[^>]*>.*?</script>', ' ', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = html.unescape(text)
        return re.sub(r'\s+', ' ', text).strip()

    def sectionSummary(self, section) -> str:
        try:
            content = section.toHelpCenterHTML()
        except Exception as error:
            warnRuntime('_sectionSummary', error)
            content = EMPTY_STRING
        return self.plainText(content)[:220]

    def sectionArea(self, section) -> tuple[str, str]:
        if isinstance(section, ChangeLogSection):
            return ('changelog', 'changelog')
        if isinstance(section, AboutSection):
            return ('about', 'about')
        return ('top', 'top')

    def entryKeywords(self, section, summary: str) -> list[str]:
        base = {str(section.title() or EMPTY_STRING).lower(),
            str(section.anchor() or EMPTY_STRING).replace('-', ' ').lower(),
            str(summary or EMPTY_STRING).lower(),}
        extras = {'help center', 'help centre', 'search', 'shortcuts', 'version', 'about', 'change log',
            'changelog', 'developer', 'features', 'settings', 'prompts', 'models', 'api key',
            'autoprompt', 'pdf', 'print', 'startup', 'keyboard',}
        return sorted(token for token in (base | extras) if str(token or EMPTY_STRING).strip())

    def buildTableOfCentents(self) -> dict:
        items = []
        for section in self.sections:
            area, target_pane = self.sectionArea(section)
            summary = self.sectionSummary(section)
            items.append({DICT_TITLE: str(section.title() or EMPTY_STRING),
                CutiePyDictKey.ANCHOR: str(section.anchor() or EMPTY_STRING),
                DICT_SUMMARY: summary,
                CutiePyDictKey.AREA: area,
                CutiePyDictKey.TARGET_PANE: target_pane,
                CutiePyDictKey.KEYWORDS: self.entryKeywords(section, summary),})
        return {CutiePyDictKey.VERSION: self.TOC_VERSION,
            CutiePyDictKey.GENERATED_AT: datetime.datetime.now().isoformat(timespec='seconds'),
            CutiePyDictKey.ITEMS: items,}

    def loadTableOfCentents(self) -> dict:
        payload = EMPTY_STRING
        settings = getattr(self.app, 'settings', None)
        settings_key = 'help_center_table_of_contents'
        if settings is not None:
            try:
                payload = str(settings.get(settings_key, EMPTY_STRING) or EMPTY_STRING)
            except Exception as error:
                warnRuntime('_loadTableOfCent', error)
        parsed = None
        if payload:
            try:
                parsed = json.loads(payload)
            except Exception as error:
                warnRuntime('_loadTableOfCent', error)
                parsed = None
        if not isinstance(parsed, dict) or int(parsed.get('version', 0) or 0) < self.TOC_VERSION or not parsed.get('items'):
            parsed = self.buildTableOfCentents()
            if settings is not None:
                try:
                    if hasattr(settings, 'set'):
                        settings.set(settings_key, json.dumps(parsed, ensure_ascii=False, indent=2), 'Help Center Table of Contents')
                    elif isinstance(settings, dict):
                        settings[settings_key] = json.dumps(parsed, ensure_ascii=False, indent=2)
                except Exception as error:
                    warnRuntime('_loadTableOfCent', error)
        return parsed

    def heroImageUrl(self) -> str:
        theme = self.app.activeTheme()
        for provider in ('chatgtp', 'gemini', 'claude'):
            try:
                key = theme.panelImageKey(provider)
                if key:
                    return theme.library.getImageDataUrl(key)
            except Exception as error:
                warnRuntime('_heroImageUrl', error)
        return EMPTY_STRING

    def actionCards(self) -> list[dict]:
        actions = []
        for section in self.sections:
            area, target_pane = self.sectionArea(section)
            try:
                icon_svg = self.app.activeTheme().library.getSvgMarkup(section.iconKey(), 18)
            except Exception:
                icon_svg = EMPTY_STRING
            actions.append({DICT_TITLE: str(section.title() or EMPTY_STRING),
                CutiePyDictKey.ANCHOR: str(section.anchor() or EMPTY_STRING),
                DICT_SUMMARY: self.sectionSummary(section),
                CutiePyDictKey.CAPTION: area.title(),
                CutiePyDictKey.AREA: area,
                CutiePyDictKey.TARGET_PANE: target_pane,
                CutiePyDictKey.ICON_SVG: icon_svg,})
        return actions

    def changelogPayload(self) -> list[dict]:
        rows = list(getChangelog() or [])[:8]
        payload = []
        for cid, cdate, summary, details in rows:
            payload.append({CutiePyDictKey.ANCHOR: 'changelog',
                CutiePyDictKey.VERSION: f"v1.{cid}",
                CutiePyDictKey.DATE: str(cdate)[:10] if cdate else EMPTY_STRING,
                DICT_SUMMARY: str(summary or 'Untitled change'),
                DICT_DETAILS: str(details or EMPTY_STRING)[:260],})
        return payload

    def aboutPayload(self) -> dict:
        version = self.app.version
        return {DICT_TITLE: str(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_TITLE) or 'About CutiePie'),
            DICT_SUMMARY: str(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_DETAIL) or EMPTY_STRING),
            CutiePyDictKey.VERSION: version.displayString(),
            CutiePyDictKey.MD5: version.md5,
            CutiePyDictKey.USER: str(self.app.user.name or EMPTY_STRING),
            CutiePyDictKey.LINKS: [
                {DICT_LABEL: str(version.homepage or EMPTY_STRING), CutiePyDictKey.HREF: str(version.homepage or '#')},
                {DICT_LABEL: str(version.url or EMPTY_STRING), CutiePyDictKey.HREF: str(version.url or '#')},
            ],}

    def userHelpDirectory(self) -> Any:
        base = Path(__file__).resolve().parent
        try:
            current_name = str(getattr(getattr(self, 'localization', None), 'languageName', lambda *_: EMPTY_STRING)(getattr(self, 'language', 0)) or EMPTY_STRING).strip().lower()
        except Exception:
            current_name = EMPTY_STRING
        if current_name in {'spanish', 'español', 'espanol'}:
            es_dir = base / 'user-help-es'
            if es_dir.exists():
                return es_dir
        return base / 'user-help'

    def _extractUserHelpTitleAndSummary(self, path: Any, raw: str) -> tuple[str, str]:
        fallbackTitle = path.stem.replace('-', ' ').title()
        fallbackSummary = EMPTY_STRING
        candidatePatterns = (
            (r"<header[^>]*class=[\"'][^\"']*hero[^\"']*[\"'][^>]*>.*?<h1[^>]*>(.*?)</h1>", 'title'),
            (r"<main[^>]*class=[\"'][^\"']*wiki-main[^\"']*[\"'][^>]*>.*?<h1[^>]*>(.*?)</h1>", 'title'),
            (r'<title>(.*?)</title>', 'title'),
            (r"<header[^>]*class=[\"'][^\"']*hero[^\"']*[\"'][^>]*>.*?<p[^>]*class=[\"'][^\"']*small[^\"']*[\"'][^>]*>(.*?)</p>", 'summary'),
            (r"<main[^>]*class=[\"'][^\"']*wiki-main[^\"']*[\"'][^>]*>.*?<section[^>]*>\s*<p[^>]*>(.*?)</p>", 'summary'),
            (r"<article[^>]*class=[\"'][^\"']*page[^\"']*[\"'][^>]*>.*?<p[^>]*>(.*?)</p>", 'summary'),
        )
        title = fallbackTitle
        summary = fallbackSummary
        for pattern, kind in candidatePatterns:
            match = re.search(pattern, raw, re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            value = re.sub(r'<[^>]+>', ' ', str(match.group(1) or EMPTY_STRING))
            value = html.unescape(re.sub(r'\s+', ' ', value).strip())
            if not value:
                continue
            if kind == 'title' and (not title or title == fallbackTitle or title == 'CutiePie User Help'):
                title = re.sub(r'\s+[—-]\s+CutiePie User Help$', EMPTY_STRING, value).strip() or fallbackTitle
            elif kind == 'summary' and not summary:
                summary = value[:220]
        if not summary:
            summary = fallbackSummary
        return title or fallbackTitle, summary or fallbackSummary

    def _manifestLooksGeneric(self, parsed: dict) -> bool:
        items = list(dict(parsed or {}).get('items') or [])
        if not items:
            return True
        titles = {str(item.get('title', EMPTY_STRING) or EMPTY_STRING).strip() for item in items}
        summaries = {str(item.get('summary', EMPTY_STRING) or EMPTY_STRING).strip() for item in items}
        genericTitle = titles == {'CutiePie User Help'}
        genericSummary = len(summaries) == 1 and any('One handbook, ordered like a wiki.' in value for value in summaries if value)
        return genericTitle or genericSummary

    def userHelpManifest(self) -> dict:
        help_dir = self.userHelpDirectory()
        manifest_path = help_dir / 'manifest.json'
        try:
            if manifest_path.exists():
                parsed = json.loads(manifest_path.read_text(encoding='utf-8', errors='ignore'))
                if isinstance(parsed, dict) and not self._manifestLooksGeneric(parsed):
                    return parsed
        except Exception as error:
            warnRuntime('HelpCenter.userHelpManifest', error)
        items = []
        try:
            for path in sorted(help_dir.glob('*.html')):
                if path.name.lower() in {'index.html', 'toc.html'}:
                    continue
                raw = path.read_text(encoding='utf-8', errors='ignore')
                title, summary = self._extractUserHelpTitleAndSummary(path, raw)
                items.append({'file': path.name, 'title': title, 'summary': summary})
        except Exception as error:
            warnRuntime('HelpCenter.userHelpManifest', error)
        return {'version': 1, 'items': items}

    def loadUserHelpDocument(self, fileName: str) -> tuple[str, str]:
        help_dir = self.userHelpDirectory()
        safe_name = Path(str(fileName or EMPTY_STRING)).name
        target = help_dir / safe_name
        if not target.exists() or target.suffix.lower() != '.html':
            raise FileNotFoundError(safe_name)
        raw = target.read_text(encoding='utf-8', errors='ignore')
        styles = EMPTY_STRING
        styles_path = help_dir / 'styles.css'
        if styles_path.exists():
            styles = styles_path.read_text(encoding='utf-8', errors='ignore')
        title_match = re.search(r'<title>(.*?)</title>', raw, re.IGNORECASE | re.DOTALL)
        title = re.sub(r'\s+', ' ', title_match.group(1)).strip() if title_match else safe_name
        body_match = re.search(r'<body[^>]*>(.*)</body>', raw, re.IGNORECASE | re.DOTALL)
        body = body_match.group(1) if body_match else raw
        body = re.sub(r'<script\b[^>]*>.*?</script>', EMPTY_STRING, body, flags=re.IGNORECASE | re.DOTALL)
        body = body.replace('href="styles.css"', EMPTY_STRING)
        body = re.sub(r'href="(?!https?:|#)([^"]+\.html)"', lambda m: f'href="flatline://help/doc/{html.escape(Path(m.group(1)).name)}"', body)
        body = re.sub(r"href='(?!https?:|#)([^']+\.html)'", lambda m: f"href='flatline://help/doc/{html.escape(Path(m.group(1)).name)}'", body)
        wrapped = (
            "<style>" + styles + "\nbody{background:#f3f3f3;font-family:'Segoe UI',Arial,sans-serif;}"
            ".wiki-shell{display:block !important;max-width:1240px;margin:0 auto;padding:18px;}"
            ".wiki-sidebar{display:none !important;}"
            ".wiki-main{width:100% !important;}"
            ".page{box-shadow:none !important;border-radius:12px !important;}"
            ".hero{border-radius:12px 12px 0 0 !important;}"
            "</style>" + body
        )
        return title, wrapped

    def buildPayload(self) -> dict:
        theme = self.app.activeTheme()
        try:
            help_icon = theme.library.getSvgMarkup('help', 16)
        except Exception:
            help_icon = EMPTY_STRING
        try:
            search_icon = theme.library.getSvgMarkup('search', 16)
        except Exception:
            search_icon = EMPTY_STRING
        try:
            update_icon = theme.library.getSvgMarkup('update', 16)
        except Exception:
            update_icon = EMPTY_STRING
        version = self.app.version
        return {CutiePyDictKey.KICKER: 'APPLICATION HELP CENTER',
            DICT_TITLE: 'Welcome to CutiePie Help Center',
            CutiePyDictKey.SUBTITLE: 'One place to learn the app fast, scan what changed, and jump into the surfaces that matter.',
            CutiePyDictKey.VERSION: version.displayString(),
            CutiePyDictKey.VERSION_LABEL: f"{version.displayString()}  MD5 {version.md5[:12]}",
            CutiePyDictKey.THEME_NAME: str(getattr(theme, DICT_NAME, EMPTY_STRING) or EMPTY_STRING),
            CutiePyDictKey.USER_NAME: str(getattr(self.app.user, DICT_NAME, EMPTY_STRING) or EMPTY_STRING),
            CutiePyDictKey.HERO_IMAGE_URL: self.heroImageUrl(),
            CutiePyDictKey.HELP_ICON_SVG: help_icon,
            CutiePyDictKey.SEARCH_ICON_SVG: search_icon,
            CutiePyDictKey.UPDATE_ICON_SVG: update_icon,
            CutiePyDictKey.COPYRIGHT: f"© {version.year} {version.author}",
            CutiePyDictKey.TOPICS: list((self.tableOfCentents or {}).get('items') or []),
            CutiePyDictKey.ACTIONS: self.actionCards(),
            CutiePyDictKey.CHANGELOG: self.changelogPayload(),
            CutiePyDictKey.ABOUT: self.aboutPayload(),}

    def buildHtml(self) -> str:
        widget = self.app.activeTheme().storedHTMLWidget(Theme.HELP_CENTER, {CutiePyDictKey.PAYLOAD: self.buildPayload()})
        return self.app.wrapHtmlDocument(localizationMenuText(self.app, CutiePyLocalizationMenuTextEnum.HELP_CENTER), widget, bodyClass='help-center-shell')

    def buildStaticHtml(self) -> str:
        payload = self.buildPayload()
        manifest = self.userHelpManifest()
        docs = list(dict(manifest or {}).get('items') or [])
        helpWordNet = self.app.wordNet() if hasattr(self.app, 'wordNet') else WordNet.default()
        search_rows = self.app.helpSearchIndexRows() if hasattr(self.app, 'helpSearchIndexRows') else []
        search_map = {}
        for row in list(search_rows or []):
            file_key = str(row.get('file', EMPTY_STRING) or EMPTY_STRING)
            if file_key:
                search_map[file_key] = row
                search_map[Path(file_key).name] = row
        docs_html = EMPTY_STRING.join(
            f"<a class='hc-doc-link' data-title='{html.escape(str(item.get('title', EMPTY_STRING)))}' data-summary='{html.escape(str(item.get('summary', EMPTY_STRING)))}' data-search='{html.escape(str((search_map.get(str(item.get('file', EMPTY_STRING))) or {}).get('keywords', EMPTY_STRING) or helpWordNet.enrichSearchText(' '.join([str(item.get('title', EMPTY_STRING) or item.get('file', EMPTY_STRING)), str(item.get('summary', EMPTY_STRING) or EMPTY_STRING), str(item.get('file', EMPTY_STRING) or EMPTY_STRING)]))))}' href='flatline://help/doc/{html.escape(str(item.get('file', EMPTY_STRING)))}'>"
            f"<span class='hc-doc-title'>{html.escape(str(item.get('title', EMPTY_STRING) or item.get('file', EMPTY_STRING)))}</span>"
            f"<span class='hc-doc-summary'>{html.escape(str(item.get('summary', EMPTY_STRING) or 'Open this help topic inside CutiePy.'))}</span>"
            f"</a>"
            for item in docs
        )
        if not docs_html and search_rows:
            docs_html = EMPTY_STRING.join(
                f"<a class='hc-doc-link' data-title='{html.escape(Path(str(row.get('file', EMPTY_STRING) or EMPTY_STRING)).stem.replace('-', ' ').title())}' data-summary='' data-search='{html.escape(str(row.get('keywords', EMPTY_STRING) or EMPTY_STRING))}' href='flatline://help/doc/{html.escape(Path(str(row.get('file', EMPTY_STRING) or EMPTY_STRING)).name)}'>"
                f"<span class='hc-doc-title'>{html.escape(Path(str(row.get('file', EMPTY_STRING) or EMPTY_STRING)).stem.replace('-', ' ').title())}</span>"
                f"<span class='hc-doc-summary'>Indexed help document.</span>"
                f"</a>"
                for row in search_rows if str(row.get('file', EMPTY_STRING) or EMPTY_STRING).lower().endswith('.html')
            )
        if not docs_html:
            docs_html = "<div class='hc-empty'>No shipped help docs were found in user-help/.</div>"

        quick_launch = [
            ('updates', 'Updates', 'Check for updates and apply the next release.'),
            ('settings', 'Settings', 'Open the main preferences dialog.'),
            ('database', 'Database', 'Open database and startup connection settings.'),
            ('changelog', 'Changelog', 'Read what changed in this build.'),
            ('about', 'About', 'Open the About dialog and version details.'),
            ('license', 'License', 'View the license agreement and legal text.'),
        ]
        quick_html = EMPTY_STRING.join(
            f"<a class='hc-quick-link' href='flatline://help/action/{html.escape(action)}'>"
            f"<span class='hc-quick-glyph'>{html.escape(title[:1].upper())}</span>"
            f"<span class='hc-quick-label'>{html.escape(title)}</span>"
            f"<span class='hc-quick-caption'>{html.escape(caption)}</span>"
            f"</a>"
            for action, title, caption in quick_launch
        )

        changelog_rows = list(self.changelogPayload() or [])[:6]
        new_features_html = EMPTY_STRING.join(
            f"<div class='hc-feature-item'>"
            f"<div class='hc-feature-version'>{html.escape(str(row.get('version', 'Update')))}</div>"
            f"<div class='hc-feature-copy'><strong>{html.escape(str(row.get('summary', 'Release note')))}</strong><span>{html.escape(str(row.get('details', EMPTY_STRING) or row.get('date', EMPTY_STRING) or 'New release details.'))}</span></div>"
            f"</div>"
            for row in changelog_rows
        )
        if not new_features_html:
            new_features_html = "<div class='hc-empty'>No release notes are available yet.</div>"

        about = self.aboutPayload()
        about_summary = html.escape(str(about.get('summary', EMPTY_STRING) or 'A three-model desktop workspace with persistent context and local-first operator tools.'))
        version_label = html.escape(str(payload.get('version_label', payload.get('version', 'CutiePie'))))
        website_links = EMPTY_STRING.join(
            f"<a class='hc-about-link' href='{html.escape(str(link.get('href', '#')))}'>{html.escape(str(link.get('label', link.get('href', 'Link'))))}</a>"
            for link in list(about.get('links') or []) if str(link.get('href', EMPTY_STRING)).strip()
        )

        quick_html = EMPTY_STRING.join(
            f"<a class='hc-quick-link' href='flatline://help/action/{html.escape(action)}'>"
            f"<span class='hc-quick-glyph'>{html.escape(title[:1].upper())}</span>"
            f"<span class='hc-quick-label'>{html.escape(title)}</span>"
            f"<span class='hc-quick-caption'>{html.escape(caption)}</span>"
            f"</a>"
            for action, title, caption in quick_launch
        )

        script = """
<script>
(function(){
  function ready(fn){ if(document.readyState !== 'loading'){ fn(); } else { document.addEventListener('DOMContentLoaded', fn); } }
  ready(function(){
    var search = document.getElementById('hc-doc-search');
    var links = Array.prototype.slice.call(document.querySelectorAll('.hc-doc-link'));
    if(search){
      search.addEventListener('input', function(){
        var q = String(search.value || '').toLowerCase().trim();
        links.forEach(function(link){
          var hay = ((link.getAttribute('data-search') || '') + ' ' + (link.getAttribute('data-title') || '') + ' ' + (link.getAttribute('data-summary') || '') + ' ' + (link.textContent || '')).toLowerCase();
          link.style.display = (!q || hay.indexOf(q) !== -1) ? '' : 'none';
        });
      });
    }
  });
})();
</script>
"""

        body = f"""
<style>
html,body{{color-scheme:light;}}
body.help-center-page{{background:#ececec;margin:0;font-family:'Segoe UI',Tahoma,Arial,sans-serif;color:#1f1f1f;}}
.help-center-page a{{color:#0f5ea8;text-decoration:none;}}
.help-center-page a:hover{{text-decoration:underline;}}
.hc-shell{{max-width:1480px;margin:0 auto;padding:16px 16px 18px;}}
.hc-ribbon{{background:linear-gradient(180deg,#fafafa 0%,#ececec 100%);border:1px solid #cfcfcf;border-bottom:none;border-radius:10px 10px 0 0;box-shadow:0 1px 0 rgba(255,255,255,.9) inset;}}
.hc-ribbon-top{{display:flex;align-items:center;justify-content:space-between;padding:10px 16px 8px;border-bottom:1px solid #d9d9d9;}}
.hc-brand{{display:flex;align-items:center;gap:12px;}}
.hc-brand-badge{{background:#2b579a;color:#fff;border-radius:8px;padding:8px 10px;font-weight:700;letter-spacing:.04em;font-size:12px;box-shadow:0 1px 2px rgba(0,0,0,.2);}}
.hc-brand-copy h1{{margin:0;font-size:22px;font-weight:600;color:#222;}}
.hc-brand-copy p{{margin:4px 0 0;color:#555;font-size:13px;max-width:760px;}}
.hc-ribbon-tabs{{display:flex;gap:8px;align-items:flex-end;padding:0 12px;}}
.hc-ribbon-tab{{padding:9px 14px;border:1px solid #d7d7d7;border-bottom:none;border-radius:8px 8px 0 0;background:#f7f7f7;color:#444;font-size:13px;}}
.hc-ribbon-tab.active{{background:#FFFBE6;color:#0f5ea8;font-weight:600;}}
.hc-surface{{display:grid;grid-template-columns:minmax(300px,1.05fr) minmax(420px,1.15fr) minmax(280px,.8fr);gap:14px;background:#fff;border:1px solid #cfcfcf;border-top:none;border-radius:0 0 10px 10px;padding:16px;box-shadow:0 10px 30px rgba(0,0,0,.08);}}
.hc-column{{min-width:0;}}
.hc-pane{{background:linear-gradient(180deg,#fbfbfb 0%,#f2f2f2 100%);border:1px solid #d3d3d3;border-radius:8px;padding:0 0 12px;box-shadow:0 1px 0 rgba(255,255,255,.85) inset;overflow:hidden;}}
.hc-pane + .hc-pane{{margin-top:14px;}}
.hc-pane h2{{margin:0 0 10px;padding:10px 12px;border-bottom:1px solid #d7d7d7;background:linear-gradient(180deg,#f8f8f8 0%,#ececec 100%);font-size:18px;font-weight:600;color:#1d1d1d;}}
.hc-pane > :not(h2){{margin-left:12px;margin-right:12px;}}
.hc-doc-search{{width:100%;box-sizing:border-box;padding:9px 11px;border:1px solid #bfc7d2;border-radius:6px;background:#fff;color:#1f1f1f;font-size:14px;}}
.hc-doc-list{{margin-top:10px;display:flex;flex-direction:column;gap:8px;max-height:720px;overflow:auto;padding-right:4px;}}
.hc-doc-link{{display:flex;flex-direction:column;gap:4px;padding:10px 11px;border-radius:6px;border:1px solid #d7dce3;background:#fff;}}
.hc-doc-link:hover{{background:#eef4fb;border-color:#b6caea;text-decoration:none;}}
.hc-doc-title{{font-size:14px;font-weight:600;color:#1f1f1f;}}
.hc-doc-summary{{font-size:12px;line-height:1.35;color:#5b5b5b;}}
.hc-grid-two{{display:grid;grid-template-rows:auto auto;gap:14px;}}
.hc-quick-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;}}
.hc-quick-link{{display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:6px;padding:12px;border:1px solid #d8d8d8;border-radius:8px;background:#fff;min-height:104px;}}
.hc-quick-link:hover{{background:#eef4fb;border-color:#b6caea;text-decoration:none;}}
.hc-quick-glyph{{display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:7px;background:#2b579a;color:#fff;font-size:18px;font-weight:700;letter-spacing:0;box-shadow:0 1px 2px rgba(0,0,0,.18);}}
.hc-quick-label{{font-size:14px;font-weight:600;color:#1f1f1f;}}
.hc-quick-caption{{font-size:12px;line-height:1.35;color:#5a5a5a;}}
.hc-feature-list{{display:flex;flex-direction:column;gap:10px;}}
.hc-feature-item{{display:grid;grid-template-columns:88px 1fr;gap:10px;align-items:flex-start;padding:10px;border:1px solid #d9d9d9;border-radius:8px;background:#fff;}}
.hc-feature-version{{font-size:12px;font-weight:700;color:#2b579a;text-transform:uppercase;letter-spacing:.05em;}}
.hc-feature-copy{{display:flex;flex-direction:column;gap:4px;}}
.hc-feature-copy strong{{font-size:14px;color:#1f1f1f;}}
.hc-feature-copy span{{font-size:12px;line-height:1.4;color:#575757;}}
.hc-about-box{{display:flex;flex-direction:column;gap:12px;}}
.hc-about-version{{display:inline-block;padding:6px 10px;border-radius:999px;background:#e7eef8;color:#234a86;font-size:12px;font-weight:700;align-self:flex-start;}}
.hc-about-summary{{font-size:13px;line-height:1.5;color:#4e4e4e;}}
.hc-about-links{{display:flex;flex-direction:column;gap:8px;}}
.hc-about-link{{display:block;padding:9px 10px;border:1px solid #d8d8d8;border-radius:6px;background:#fff;}}
.hc-about-link:hover{{background:#eef4fb;border-color:#b6caea;text-decoration:none;}}
.hc-empty{{padding:12px;border:1px dashed #c7c7c7;border-radius:8px;background:#fafafa;color:#5b5b5b;font-size:13px;}}
</style>
<div class='hc-shell'>
  <div class='hc-ribbon'>
    <div class='hc-ribbon-top'>
      <div class='hc-brand'>
        <div class='hc-brand-badge'>HELP</div>
        <div class='hc-brand-copy'>
          <h1>CutiePy Help Center</h1>
          <p>Search the shipped handbook, jump straight into common surfaces, and keep release notes plus About details in one Office-style landing page.</p>
        </div>
      </div>
    </div>
    <div class='hc-ribbon-tabs'>
      <span class='hc-ribbon-tab active'>Help</span>
      <span class='hc-ribbon-tab'>Quick Launch</span>
      <span class='hc-ribbon-tab'>New Features</span>
      <span class='hc-ribbon-tab'>About</span>
    </div>
  </div>
  <div class='hc-surface'>
    <div class='hc-column'>
      <section class='hc-pane'>
        <h2>Help Docs</h2>
        <input id='hc-doc-search' class='hc-doc-search' type='search' placeholder='Search shipped help docs…'/>
        <div class='hc-doc-list'>{docs_html}</div>
      </section>
    </div>
    <div class='hc-column hc-grid-two'>
      <section class='hc-pane'>
        <h2>Quick Launch</h2>
        <div class='hc-quick-grid'>{quick_html}</div>
      </section>
      <section class='hc-pane'>
        <h2>New Features</h2>
        <div class='hc-feature-list'>{new_features_html}</div>
      </section>
    </div>
    <div class='hc-column'>
      <section class='hc-pane hc-about-box'>
        <h2>About</h2>
        <span class='hc-about-version'>{version_label}</span>
        <div class='hc-about-summary'>{about_summary}</div>
        <div class='hc-about-links'>{website_links or "<div class='hc-empty'>No website links are configured yet.</div>"}</div>
      </section>
    </div>
  </div>
</div>
{script}
"""
        return self.app.wrapHtmlDocument('Help Center', body, bodyClass='help-center-page')


def handleModalUrl(app, urlLike) -> bool:
    try:
        raw = str(urlLike.toString() if hasattr(urlLike, 'toString') else urlLike or EMPTY_STRING).strip()
        if not raw.lower().startswith('flatline://'):
            return False
        parsed = urllib.parse.urlparse(raw)
        host = str(parsed.netloc or EMPTY_STRING).strip('/').lower()
        path = str(parsed.path or EMPTY_STRING).strip('/').lower()
        query = urllib.parse.parse_qs(parsed.query or EMPTY_STRING)
        if host == 'modal' and path == 'open':
            target = str((query.get('target') or [ModalTargetEnum.PREFERENCES.value])[0] or ModalTargetEnum.PREFERENCES.value)
            section = str((query.get('section') or [ModalSectionEnum.ALL.value])[0] or ModalSectionEnum.ALL.value)
            provider = str((query.get('provider') or [EMPTY_STRING])[0] or EMPTY_STRING)
            if app is not None and hasattr(app, 'showRequestedModal'):
                app.showRequestedModal(target, section=section, provider=provider)
                return True
    except Exception as error:
        warnRuntime('handleModalUrl', error)
    return False


class HelpCenterDialog(DialogBase, HtmlBrowserWidget):
    def __init__(self, app):
        super().__init__(app, modal=False, defaultW=1320, defaultH=900, deleteOnClose=True)
        try:
            self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        except Exception:
            pass
        self.helpCenter = HelpCenter(app)
        self.setWindowTitle(self.loc('help_center'))  # // localized

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)

        browser = self.createBrowser(self)
        self.browser = browser
        self.setContent(self.helpCenter.buildStaticHtml())
        outer.addWidget(browser, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        self.openHandbookButton = QPushButton('Open Handbook')  # // localized
        self.openHandbookButton.clicked.connect(self._openPrimaryHelpDocument)
        footer.addWidget(self.openHandbookButton)
        footer.addStretch(1)
        self.displayAtStartup = QCheckBox('Show at startup')  # // localized
        try:
            _f = self.displayAtStartup.font()
            _f.setFamily('Segoe UI')
            _f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
            self.displayAtStartup.setFont(_f)
        except Exception:
            pass
        self.displayAtStartup.setChecked(str(self.app.settings.get('show_help_center', '0') or '0') == '1')
        self.displayAtStartup.stateChanged.connect(self._persistDisplayAtStartup)
        footer.addWidget(self.displayAtStartup)
        self.closeButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.CLOSE))  # // localized
        self.closeButton.clicked.connect(self.close)
        footer.addWidget(self.closeButton)
        outer.addLayout(footer)

        try:
            theme = getattr(self.app, 'activeTheme', lambda: None)()
            divider = str(getattr(theme, 'divider', '#cbd5e1') or '#cbd5e1')
            accent = str(getattr(theme, 'accent', '#5a6ea8') or '#5a6ea8')
            self.setStyleSheet(
                'QDialog{background:#f3f4f6;color:#1f2937;}'
                'QCheckBox{color:#1f2937;background:transparent;}'
                'QCheckBox::indicator{width:14px;height:14px;}'
                'QHBoxLayout > QWidget{background:transparent;}'
                'QTextBrowser,QWebEngineView{background:#ffffff;border:1px solid %s;}'
                'QPushButton{background:#e8ecf0;color:#1f2937;border:1px solid %s;padding:4px 10px;border-radius:4px;}'
                'QPushButton:hover{background:#d0d8e4;border-color:%s;}' % (divider, divider, accent)
            )
        except Exception:
            pass

        try:
            if getattr(self, 'htmlUsingWebEngine', False) and self.browser is not None:
                page = self.browser.page() if hasattr(self.browser, 'page') else None
                if page is not None:
                    page.externalLinkHandler = self._handleHelpBrowserUrl
            elif self.browser is not None:
                self.browser.setOpenLinks(False)
                self.browser.anchorClicked.connect(self._onHelpAnchorClicked)
        except Exception:
            pass

    def _handleHelpBrowserUrl(self, urlLike) -> bool:
        if self._handleHelpUrl(urlLike):
            return True
        try:
            raw = str(urlLike.toString() if hasattr(urlLike, 'toString') else urlLike or EMPTY_STRING).strip()
            if raw.startswith(('http://', 'https://', 'ftp://')):
                _openUrlExternal(raw)
                return True
        except Exception as error:
            warnRuntime('HelpCenterDialog._handleHelpBrowserUrl', error)
        return False

    def _openPrimaryHelpDocument(self):
        manifest = self.helpCenter.userHelpManifest()
        items = list(dict(manifest or {}).get('items') or [])
        preferred = '14-help-center-overview.html'
        if any(str(item.get('file', EMPTY_STRING) or EMPTY_STRING) == preferred for item in items):
            self.app.openUserHelpDocument(preferred)
            return
        if items:
            first_file = str(items[0].get('file', EMPTY_STRING) or EMPTY_STRING).strip()
            if first_file:
                self.app.openUserHelpDocument(first_file)

    def _persistDisplayAtStartup(self, *_args):
        checked = bool(self.displayAtStartup.isChecked())
        target_value = '1' if checked else '0'
        traceSettingsFlow('HelpCenterDialog.displayAtStartup-click', key='show_help_center', checked=checked, value=target_value)
        traceSettingsFlow('HelpCenterDialog.persistDisplayAtStartup-enter', key='show_help_center', value=target_value)
        try:
            settings = getattr(self.app, 'settings', None)
            if hasattr(settings, 'set'):
                cast(Any, settings).set('show_help_center', target_value, 'Show Help Center on startup')
            elif isinstance(settings, dict):
                settings['show_help_center'] = target_value
            persisted = str(settings.get('show_help_center', EMPTY_STRING) if settings is not None and hasattr(settings, 'get') else target_value)
            try:
                saveRuntimeSettingsFile({CutiePyDictKey.SETTINGS: dict(runtimeSettingsValues() | {'show_help_center': target_value})})
            except Exception:
                pass
            traceSettingsFlow('HelpCenterDialog.persistDisplayAtStartup-exit', key='show_help_center', persisted=persisted)
        except Exception as error:
            warnRuntime('HelpCenterDialog.persistDisplayAtStartup', error)
            traceSettingsFlow('HelpCenterDialog.persistDisplayAtStartup-error', key='show_help_center', error=type(error).__name__, message=str(error))

    def _handleHelpUrl(self, urlLike) -> bool:
        try:
            raw = str(urlLike.toString() if hasattr(urlLike, 'toString') else urlLike or EMPTY_STRING)
            if not raw.lower().startswith('flatline://'):
                return False
            if handleModalUrl(self.app, raw):
                return True
            parsed = urllib.parse.urlparse(raw)
            host = str(parsed.netloc or EMPTY_STRING).strip('/').lower()
            path = str(parsed.path or EMPTY_STRING).strip('/')
            query = urllib.parse.parse_qs(parsed.query or EMPTY_STRING)
            if host == 'close':
                self.close()
                return True
            if host == 'help' and path.startswith('doc/'):
                file_name = Path(path[4:]).name
                self.app.openUserHelpDocument(file_name)
                return True
            if host == 'help' and path.startswith('action/'):
                action = Path(path[7:]).name.lower()
                action_map = {
                    'updates': self.app.openUpdates,
                    'settings': self.app.openSettings,
                    'database': self.app.openConnectionSettings,
                    'changelog': self.app.showChangelog,
                    'about': self.app.showAbout,
                    'license': self.app.showLicenseAgreement,
                }
                callback = action_map.get(action)
                if callable(callback):
                    callback()
                    return True
            if host == 'help' and path == 'doc':
                file_name = Path(str((query.get('file') or [EMPTY_STRING])[0] or EMPTY_STRING)).name
                if file_name:
                    self.app.openUserHelpDocument(file_name)
                    return True
        except Exception as error:
            warnRuntime('HelpCenterDialog._handleHelpUrl', error)
        return False

    def _onHelpUrlChanged(self, url):
        try:
            self._handleHelpUrl(url)
        except Exception as error:
            warnRuntime('HelpCenterDialog._onHelpUrlChanged', error)

    def _onHelpAnchorClicked(self, url):
        try:
            if self._handleHelpUrl(url):
                return
        except Exception as error:
            warnRuntime('HelpCenterDialog._onHelpAnchorClicked', error)

    # _targetSize() replaced by DialogBase._dialogSize()

    def closeEvent(self, event):
        try:
            self._persistDisplayAtStartup()
        except Exception as error:
            warnRuntime('closeHelpCenter', error)
        super().closeEvent(event)


class PdfViewerDialog(DialogBase):
    def __init__(self, app, filePath: str = EMPTY_STRING, pdfBytes: bytes | None = None, title: str = 'PDF Viewer'):
        DebuggerBridge.get().beat('INIT', 'PdfViewerDialog')
        super().__init__(app, modal=False, defaultW=1080, defaultH=860, deleteOnClose=True)
        self.filePath = str(filePath or EMPTY_STRING)
        self.pdfBytes = pdfBytes
        self.tempPdfPath = EMPTY_STRING
        self.document = None
        self.view = None
        self.setWindowTitle(title)

        outer = self.createRootLayout((12, 12, 12, 12), 8)

        row = QHBoxLayout()
        self.fitButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.FIT_WIDTH))  # // localized
        self.zoomOutButton = QPushButton('−')
        self.zoomInButton = QPushButton('+')
        self.printButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.PRINT))  # // localized
        self.saveButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVE_AS))  # // localized
        self.infoLabel = QLabel(EMPTY_STRING)
        row.addWidget(self.fitButton)
        row.addWidget(self.zoomOutButton)
        row.addWidget(self.zoomInButton)
        row.addWidget(self.printButton)
        row.addWidget(self.saveButton)
        row.addStretch(1)
        row.addWidget(self.infoLabel)
        outer.addLayout(row)

        if HAS_QTPDF:
            self.document = QPdfDocument(self)
            self.view = QPdfView(self)
            self.view.setDocument(self.document)
            try:
                self.view.setPageMode(QPdfView.PageMode.MultiPage)
                self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            except Exception as _swallowed:
                warnRuntime('__init__', _swallowed)
            outer.addWidget(self.view, 1)
            self.loadDocument()
            self.fitButton.clicked.connect(self.fitWidth)
            self.zoomInButton.clicked.connect(lambda: self.bumpZoom(1.15))
            self.zoomOutButton.clicked.connect(lambda: self.bumpZoom(1 / 1.15))
            self.printButton.clicked.connect(self.printPdf)
        else:
            browser = QTextBrowser()
            with QtInitGuard() as guard:
                guard.defer(lambda b=browser: b.setHtml('<h2>Qt PDF module not available</h2><p>This build could not import PySide6.QtPdf / QtPdfWidgets, so embedded PDF viewing is unavailable on this machine.</p>'))  # // localized
            outer.addWidget(browser, 1)
            self.fitButton.setEnabled(False)
            self.zoomInButton.setEnabled(False)
            self.zoomOutButton.setEnabled(False)
            self.printButton.setEnabled(False)

        self.saveButton.clicked.connect(self.saveCopy)

    def loadDocument(self):
        target = self.filePath
        if self.pdfBytes is not None and not target:
            fd, tempPath = tempfile.mkstemp(prefix='flatline_pdf_', suffix='.pdf')
            os.close(fd)
            Path(tempPath).write_bytes(self.pdfBytes)
            self.tempPdfPath = tempPath
            target = tempPath
        if not target:
            self.infoLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_NO_PDF_SELECTED, 'No PDF selected.'))  # // localized
            return
        document = cast(Any, self.document)
        status = document.load(target)
        try:
            ok = status == QPdfDocument.Status.Ready
        except Exception:
            ok = True
        name = Path(target).name
        self.infoLabel.setText(name if ok else localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_FAILED_TO_LOAD_NAME, 'Failed to load {name}', name=name))  # // localized

    def fitWidth(self):
        if self.view is None:
            return
        try:
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        except Exception as _swallowed:
            warnRuntime('fitWidth', _swallowed)

    def bumpZoom(self, factor: float):
        if self.view is None:
            return
        try:
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view.setZoomFactor(max(0.25, min(5.0, self.view.zoomFactor() * float(factor))))
        except Exception as _swallowed:
            warnRuntime('bumpZoom', _swallowed)

    def saveCopy(self):
        sourceBytes = None
        sourcePath = self.filePath or self.tempPdfPath
        try:
            sourceBytes = self.pdfBytes if self.pdfBytes is not None else (Path(sourcePath).read_bytes() if sourcePath else None)
        except Exception:
            sourceBytes = None
        if not sourceBytes:
            QMessageBox.warning(self, localizationTokenText(self.app, CutiePyLocalizationTokenEnum.SAVE_PDF), localizationTokenText(self.app, CutiePyLocalizationTokenEnum.PDF_NO_DATA_TO_SAVE))  # // localized
            return
        suggested = Path(sourcePath).name if sourcePath else 'document.pdf'
        target, _ = QFileDialog.getSaveFileName(self, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SAVE_PDF_TITLE, 'Save PDF'), suggested, 'PDF Files (*.pdf)')  # // localized
        if not target:
            return
        Path(target).write_bytes(sourceBytes)
        try:
            self.app.statusBar().showMessage(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_SAVED_PDF_TO, 'Saved PDF to {target}', target=target), 4000)  # // localized
        except Exception as _swallowed:
            warnRuntime('saveCopy', _swallowed)

    def printPdf(self):
        if getattr(self.app, 'printer', None) is None:
            return
        target = self.filePath or self.tempPdfPath
        if not target:
            QMessageBox.warning(self, localizationTokenText(self.app, CutiePyLocalizationTokenEnum.PRINT_PDF), localizationTokenText(self.app, CutiePyLocalizationTokenEnum.PDF_NO_FILE_LOADED))  # // localized
            return
        self.app.printer.printPdfFile(target, title=Path(target).name)

    def closeEvent(self, event):
        try:
            if self.tempPdfPath and Path(self.tempPdfPath).exists():
                Path(self.tempPdfPath).unlink(missing_ok=True)
        except Exception as _swallowed:
            warnRuntime('closeEvent', _swallowed)
        super().closeEvent(event)
class CutiePyManPage:
    def __init__(self, app=None):
        self.app = app

    def text(self):
        return cliHelpText('all') if callable(globals().get('cliHelpText')) else 'CutiePy help unavailable'

    def __str__(self):
        return self.text()


class CutiePy(QCutiePy):

    ManPage = CutiePyManPage
    localization = Localization
    LANG_ENGLISH = Localization.LANG_ENGLISH
    LANG_ENGLISH_BRITISH = Localization.LANG_ENGLISH_BRITISH
    LANG_SPANISH = Localization.LANG_SPANISH
    LANG_ARABIC = Localization.LANG_ARABIC
    LANG_CHINESE = Localization.LANG_CHINESE
    LANG_HINDI = Localization.LANG_HINDI
    LANG_PORTUGUESE = Localization.LANG_PORTUGUESE
    LANG_ITALIAN = Localization.LANG_ITALIAN
    LANG_RUSSIAN = Localization.LANG_RUSSIAN
    LANG_GERMAN = Localization.LANG_GERMAN
    LANG_FRENCH = Localization.LANG_FRENCH
    LANG_DUTCH = Localization.LANG_DUTCH
    LABEL = Localization.LABEL
    TEXT_ELEMENT = Localization.TEXT_ELEMENT
    MENU = Localization.MENU
    DIALOG = Localization.DIALOG
    javascript = Javascript
    sounds = Sounds
    soundSchemeRecord = SoundSchemeRecord
    embeddedData = EmbeddedData

    class ScreenshotFactory:
        def __init__(self, app):
            self.app = app

        def targetPixmap(self, widget=None) -> Any:
            candidate = widget or getattr(self.app, 'mainWindow', None) or QCutiePy.activeWindow()
            if candidate is not None:
                try:
                    pixmap = candidate.grab()
                    if pixmap is not None and not pixmap.isNull():
                        return pixmap
                except Exception as error:
                    warnRuntime('screenshot', error)
            screen = QGuiCutiePy.primaryScreen() or QCutiePy.primaryScreen()
            if screen is not None:
                try:
                    pixmap = screen.grabWindow(0)
                    if pixmap is not None and not pixmap.isNull():
                        return pixmap
                except Exception as error:
                    warnRuntime('screenshot', error)
            return QPixmap()

        def _encodePixmapBytes(self, pixmap, fmt: str = 'PNG', quality: int = 92) -> bytes:
            """Encode a captured QPixmap with robust PySide/PyQt fallbacks.

            The Send Screenshot button used to fail silently on some Qt builds
            because QPixmap.save(QBuffer(QByteArray), 'JPEG') can return false
            when the pixmap has an alpha channel, an odd backing store, or a
            binding-specific QBuffer constructor mismatch.  This helper uses a
            real QByteArray-backed QBuffer, tries QImage conversion first for
            JPEG, then falls back to PNG so screenshot capture returns useful
            bytes instead of dropping into the blank-prompt warning path.
            """
            try:
                if pixmap is None or pixmap.isNull():
                    return b''
            except Exception:
                return b''
            fmt = str(fmt or 'PNG').strip().upper()
            payload = QByteArray()
            buffer = QBuffer(payload)
            opened = False
            try:
                opened = bool(buffer.open(QIODevice.OpenModeFlag.WriteOnly))
                if not opened:
                    return b''
                ok = False
                if fmt in {'JPG', 'JPEG'}:
                    try:
                        image = pixmap.toImage()
                        qimage_type = globals().get('QImage')
                        if qimage_type is not None and hasattr(qimage_type, 'Format'):
                            fmt_rgb = getattr(qimage_type.Format, 'Format_RGB888', None) or getattr(qimage_type.Format, 'Format_RGB32', None)
                            if fmt_rgb is not None:
                                image = image.convertToFormat(fmt_rgb)
                        ok = bool(image.save(buffer, 'JPEG', int(quality)))
                    except Exception as error:
                        warnRuntime('screenshot.encode.jpeg-image', error)
                        ok = False
                if not ok:
                    try:
                        ok = bool(pixmap.save(buffer, fmt, int(quality)))
                    except Exception as error:
                        warnRuntime(f'screenshot.encode.{fmt.lower()}', error)
                        ok = False
                if not ok and fmt != 'PNG':
                    try:
                        buffer.close()
                    except Exception:
                        pass
                    payload = QByteArray()
                    buffer = QBuffer(payload)
                    opened = bool(buffer.open(QIODevice.OpenModeFlag.WriteOnly))
                    if opened:
                        ok = bool(pixmap.save(buffer, 'PNG'))
                if not ok:
                    return b''
                try:
                    return bytes(payload.data())
                except Exception:
                    return bytes(payload)
            finally:
                try:
                    if opened:
                        buffer.close()
                except Exception:
                    pass

        def screenshotAsJPEG(self, widget=None, quality: int = 92) -> bytes:
            return self._encodePixmapBytes(self.targetPixmap(widget), 'JPEG', quality)

        def screenshotAsPNG(self, widget=None) -> bytes:
            return self._encodePixmapBytes(self.targetPixmap(widget), 'PNG', 100)

        def screenshotAsBase64(self, widget=None, quality: int = 92) -> str:
            raw = self.screenshotAsJPEG(widget=widget, quality=quality) or self.screenshotAsPNG(widget=widget)
            return base64.standard_b64encode(raw).decode('ascii') if raw else EMPTY_STRING

        def screenshotDirectory(self) -> Any:
            return Path(HERE) / 'screenshots'

        def saveScreenshot(self, widget=None, prefix: str = 'screenshot', wholeDesktop: bool = True) -> str:
            targetDir = self.screenshotDirectory()
            targetDir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            slug = re.sub(r'[^a-z0-9]+', '_', str(prefix or 'screenshot').strip().lower()).strip('_') or 'screenshot'
            target = targetDir / f'{slug}_{stamp}.png'
            pixmap = QPixmap()
            if wholeDesktop:
                screen = QGuiCutiePy.primaryScreen() or QCutiePy.primaryScreen()
                if screen is not None:
                    try:
                        pixmap = screen.grabWindow(0)
                    except Exception as error:
                        warnRuntime('screenshot.saveDesktop', error)
            if pixmap is None or pixmap.isNull():
                pixmap = self.targetPixmap(widget)
            if pixmap is None or pixmap.isNull():
                return EMPTY_STRING
            try:
                return str(target) if pixmap.save(str(target), 'PNG') else EMPTY_STRING
            except Exception as error:
                warnRuntime('screenshot.save', error)
                return EMPTY_STRING


    @staticmethod
    def cancelSpeechButtonTimer(button):
        key = speechButtonKey(button)
        timer = _speech_button_timers.pop(key, None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                pass

    def screenshotFactory(self):
        factory = getattr(self, '_screenshotFactory', None)
        if factory is None:
            factory = self.ScreenshotFactory(self)
            self._screenshotFactory = factory
        return factory

    def screenshotDirectory(self) -> Any:
        return self.screenshotFactory().screenshotDirectory()

    def dictionary(self) -> Dictionary:
        dictionary = getattr(self, "_dictionaryCache", None)
        if dictionary is None:
            dictionary = Dictionary.default()
            self._dictionaryCache = dictionary
        return dictionary

    def wordNet(self) -> WordNet:
        wordNet = getattr(self, "_wordNetCache", None)
        if wordNet is None:
            wordNet = WordNet.default()
            self._wordNetCache = wordNet
        return wordNet

    def helpSearchIndex(self) -> HelpSearchIndex:
        cache_map = getattr(self, '_helpSearchIndexCacheByDir', None)
        if not isinstance(cache_map, dict):
            cache_map = {}
            self._helpSearchIndexCacheByDir = cache_map
        help_dir = self.userHelpDirectory() if hasattr(self, 'userHelpDirectory') else (Path(__file__).resolve().parent / 'user-help')
        try:
            cache_key = str(Path(help_dir).resolve())
        except Exception:
            cache_key = str(help_dir)
        cache = cache_map.get(cache_key)
        if cache is None:
            db = getattr(self, 'db', None)
            cache = HelpSearchIndex(app_root=Path(__file__).resolve().parent, help_dir=help_dir, dictionary=self.dictionary(), wordnet=self.wordNet(), database=db)
            cache_map[cache_key] = cache
        return cache

    def ensureHelpSearchIndex(self, verbose: bool = True) -> bool:
        try:
            print('Checking search index... ', end=EMPTY_STRING, flush=True)
            self._helpSearchIndexSummary = self.helpSearchIndex().ensure(verbose=verbose)
            printSuccessFailedStatus(True, bang=True, flush=True)
            return True
        except Exception as error:
            try:
                printSuccessFailedStatus(False, bang=True, flush=True)
            except Exception:
                pass
            warnRuntime('CutiePy.ensureHelpSearchIndex', error)
            raise

    def helpSearchIndexRows(self) -> list[dict]:
        try:
            return self.helpSearchIndex().rows()
        except Exception as error:
            warnRuntime('CutiePy.helpSearchIndexRows', error)
            raise

    def saveCutiePieScreenshot(self, widget=None, prefix: str = 'printscreen', wholeDesktop: bool = True) -> str:
        saved = self.screenshotFactory().saveScreenshot(widget=widget, prefix=prefix, wholeDesktop=wholeDesktop)
        if saved:
            try:
                print(f'[TRACE:screenshot] saved={saved}', file=sys.stderr, flush=True)
            except Exception:
                pass
        return saved

    def handlePrintScreen(self, receiver=None) -> bool:
        try:
            target = None
            for candidate in (self.activePopupWidget(), self.activeModalWidget(), receiver, self.activeWindow(), getattr(self, 'mainWindow', None)):
                if candidate is not None:
                    target = candidate
                    break
            saved = self.saveCutiePieScreenshot(widget=target, prefix='printscreen', wholeDesktop=True)
            return bool(saved)
        except Exception as error:
            warnRuntime('printscreen', error)
            return False

    class Args:
        LANGUAGE_FLAGS = set(CLI_LANGUAGE_FLAGS)
        DEBUG_FLAGS = set(CLI_DEBUG_FLAGS)
        MARIA_FLAGS = set(CLI_MARIA_FLAGS)
        PROXY_FLAGS = set(CLI_PROXY_FLAGS)

        def __init__(self, argv=None):
            self.raw = list(argv or [])
            self.tokens = self.normalizeTokens(self.raw)
            self.languageState = readCliOption(self.tokens, self.LANGUAGE_FLAGS, takesValue=True, knownAliases=CLI_VALID_ALIASES)
            self.languageRaw = str(self.languageState.get('value') or EMPTY_STRING)
            self.languageMissingValue = bool(self.languageState.get('missing_value'))
            self.debugState = readCliOption(self.tokens, self.DEBUG_FLAGS, takesValue=True, knownAliases=CLI_VALID_ALIASES)
            self.debugRaw = str(self.debugState.get('value') or EMPTY_STRING)
            self.debugEnabled = self.hasAnyFlag(self.tokens, self.DEBUG_FLAGS)
            self.mariaEnabled = self.hasAnyFlag(self.tokens, self.MARIA_FLAGS)
            self.proxyState = readCliOption(self.tokens, self.PROXY_FLAGS, takesValue=True, knownAliases=CLI_VALID_ALIASES)
            self.proxyRaw = str(self.proxyState.get('value') or EMPTY_STRING)
            self.helpRequested = self.hasAnyFlag(self.tokens, CLI_HELP_FLAGS)
            self.usageRequested = self.hasAnyFlag(self.tokens, CLI_USAGE_FLAGS)
            self.aboutRequested = self.hasAnyFlag(self.tokens, CLI_ABOUT_FLAGS)
            self.versionRequested = self.hasAnyFlag(self.tokens, CLI_VERSION_FLAGS)
            self.debugFlags = self.parseDebugFlags(self.debugRaw)
            self.unknownArgs = collectUnknownCliArgs(self.tokens)

        @staticmethod
        def normalizeTokens(argv):
            tokens = list(argv or [])
            if tokens and Path(str(tokens[0])).name.lower().endswith('.py'):
                tokens = tokens[1:]
            return [str(token) for token in tokens]

        @staticmethod
        def hasAnyFlag(tokens, flags):
            for token in list(tokens or []):
                lowered = str(token or EMPTY_STRING).strip().lower()
                if lowered in flags:
                    return True
                for flag in flags:
                    if lowered.startswith(flag + '=') or lowered.startswith(flag + ':'):
                        return True
            return False

        @staticmethod
        def readFlagValue(tokens, flags):
            for index, token in enumerate(tokens):
                lowered = str(token or EMPTY_STRING).strip().lower()
                for flag in flags:
                    if lowered == flag:
                        if index + 1 < len(tokens):
                            return str(tokens[index + 1]).strip()
                        return EMPTY_STRING
                    if lowered.startswith(flag + '=') or lowered.startswith(flag + ':'):
                        return str(token[len(flag) + 1:]).strip()
            return EMPTY_STRING

        def hasLanguageOverride(self):
            return bool(str(self.languageRaw or EMPTY_STRING).strip())

        @staticmethod
        def parseDebugFlags(rawValue):
            text = str(rawValue or EMPTY_STRING).strip()
            if not text:
                return set()
            parts = re.split(r'[;,|\s]+', text)
            return {str(part or EMPTY_STRING).strip().lower() for part in parts if str(part or EMPTY_STRING).strip()}

        def hasDebugFlag(self, name: str) -> bool:
            lowered = str(name or EMPTY_STRING).strip().lower()
            return bool(self.debugEnabled) or lowered in self.debugFlags

        def useMariaDb(self) -> bool:
            return bool(self.mariaEnabled)

        def proxyAddress(self) -> str:
            return str(self.proxyRaw or EMPTY_STRING).strip()

    def __init__(self, argv=None):
        launchArgv = list(argv or sys.argv)
        super().__init__()
        self._qtApplication = QApplication.instance() or QApplication(launchArgv)
        self.defaultFontFamily = installCutiePyDefaultFontAlias()
        if self.defaultFontFamily:
            try:
                print(f'[TRACE:font-default] QApplication.setFont family={self.defaultFontFamily} size=10 path={os.environ.get("CUTIEPY_DEFAULT_FONT_PATH", EMPTY_STRING)} md5={cutiePyFileMd5(os.environ.get("CUTIEPY_DEFAULT_FONT_PATH", EMPTY_STRING))}', flush=True)
                self._qtApplication.setFont(QFont(self.defaultFontFamily, 10))
            except Exception as fontError:
                print(f'[WARN:font-default] failed to set QApplication font {self.defaultFontFamily}: {type(fontError).__name__}: {fontError}', file=sys.stderr, flush=True)
        self.debugMode = False
        self.mariaMode = False
        self.headlessMode = bool(HEADLESS)
        try:
            parsed_args = CutiePy.Args(launchArgv)
            self.debugMode = bool(parsed_args.debugEnabled)
            self.mariaMode = bool(parsed_args.useMariaDb())
            self.proxyAddress = str(parsed_args.proxyAddress() or EMPTY_STRING).strip()
            if self.proxyAddress:
                os.environ['FLATLINE_CONNECTION_PROXY'] = self.proxyAddress
            if bool(getattr(parsed_args, 'languageMissingValue', False)):
                token = str(getattr(getattr(parsed_args, 'languageState', {}), 'get', lambda *_args, **_kwargs: EMPTY_STRING)('token') or 'language')
                print(f"[WARNING:cutiepy.py.cli] Language arg requires a value: {token}", file=sys.stderr, flush=True)
            for unknownArg in list(getattr(parsed_args, 'unknownArgs', []) or []):
                print(f"[WARNING:cutiepy.py.cli] Unknown CLI arg ignored by cutiepy.py: {unknownArg}", file=sys.stderr, flush=True)
        except Exception:
            pass
        if self.debugMode:
            print('Running in DEBUG MODE', flush=True)
        if not hasattr(self, 'proxyAddress'):
            self.proxyAddress = str(os.environ.get('FLATLINE_CONNECTION_PROXY', EMPTY_STRING) or EMPTY_STRING).strip()
        self.connections = Connections(self, getattr(self, 'proxyAddress', EMPTY_STRING))
        self.applicationLifecycle = ApplicationLifecycleController(self)
        self.applicationLifeCycle = self.applicationLifecycle
        self.applicationLifecycle.runConstructionPhases(launchArgv)

    def __getattr__(self, name):
        lifecycle = self.__dict__.get('applicationLifecycle') or self.__dict__.get('applicationLifeCycle')
        if lifecycle is not None and name:
            candidate = 'application' + str(name[:1]).upper() + str(name[1:])
            target = getattr(lifecycle, candidate, None)
            if callable(target):
                return target
            lifecycle_module = type(self).__dict__.get('Lifecycle') or globals().get('Lifecycle')
            class_target = getattr(lifecycle_module, candidate, None) if lifecycle_module is not None else None
            if callable(class_target):
                return lambda *args, __target=class_target, **kwargs: __target(self, *args, **kwargs)
        qt_app = self.__dict__.get('_qtApplication')
        if qt_app is not None and hasattr(qt_app, name):
            return getattr(qt_app, name)
        raise AttributeError(name)

    def setName(self, name: str):
        self.cutiePyName = str(name or 'CutiePy')
        qt_app = self.__dict__.get('_qtApplication')
        if qt_app is not None and hasattr(qt_app, 'setApplicationName'):
            qt_app.setApplicationName(self.cutiePyName)
        return self.cutiePyName

    def exec(self, *args, **kwargs):
        qt_app = self.__dict__.get('_qtApplication')
        if qt_app is not None:
            return qt_app.exec(*args, **kwargs)  # phase-architecture-ok lifecycle-bypass-ok: single final Qt event loop
        return 0

    def quit(self, *args, **kwargs):
        qt_app = self.__dict__.get('_qtApplication')
        if qt_app is not None:
            return qt_app.quit(*args, **kwargs)
        return None

    def processEvents(self, *args, **kwargs):
        qt_app = self.__dict__.get('_qtApplication')
        if qt_app is not None:
            return qt_app.processEvents(*args, **kwargs)
        return None

    def validateDatabaseConnection(self, force: bool = False, warnOnFailure: bool = True):
        return self.applicationLifecycle.validateDatabaseConnection(force=force, warnOnFailure=warnOnFailure)

    def ensureDatabaseReadyOrPrompt(self):
        return self.applicationLifecycle.ensureDatabaseReadyOrPrompt()

    def initDatabaseConnection(self, promptOnFailure: bool = False, force: bool = False):
        return self.applicationLifeCycle.initDatabaseConnection(promptOnFailure=promptOnFailure, force=force)

    def initDatabaseConnectionPhase(self, force: bool = False, warnOnFailure: bool = True):
        return self.applicationLifeCycle.initDatabaseConnectionPhase(force=force, warnOnFailure=warnOnFailure)


    def initDatabaseSchemaPhase(self, force: bool = False):
        return self.applicationLifeCycle.initDatabaseSchemaPhase(force=force)

    def initDatabaseDataPhase(self, force: bool = False, warnOnFailure: bool = True):
        return self.applicationLifeCycle.initDatabaseDataPhase(force=force, warnOnFailure=warnOnFailure)

    def initLoadKeysPhase(self, force: bool = False, source: str = 'startup'):
        return self.applicationLifeCycle.initLoadKeysPhase(force=force, source=source)
    def promptForDatabaseConnection(self, force: bool = False):
        return self.applicationLifeCycle.promptForDatabaseConnection(force=force)
    def completeInitialization(self):
        lifecycle = getattr(self, 'applicationLifeCycle', None)
        if lifecycle is None:
            return True
        return lifecycle.runPhaseGroup('postconstruction')

    def buildVersion(self):
        md5Value = EMPTY_STRING
        try:
            md5Value = hashlib.md5(Path(__file__).read_bytes()).hexdigest()
        except Exception as error:
            self.warnRuntime('BuildVersion.md5', error)
            md5Value = 'unknown'
        try:
            versionText = str(self.getVersion() or '1.0')
        except Exception as error:
            self.warnRuntime('BuildVersion.version', error)
            versionText = '1.0'
        return Runtime.RuntimeVersionInfo(
            major=1,
            versionText=versionText,
            md5=str(md5Value or 'unknown'),
            year=int(datetime.datetime.now().year),
            author='Trent Tompkins',
            homepage='https://trentontompkins.com',
            url='https://github.com/tibberous/CutiePie',
        )

    def uiHeartbeatTick(self):
        if bool(getattr(self, '_shutdownStarted', False)):
            return
        try:
            debugger = DebuggerBridge.get()
            if debugger is not None:
                debugger.touchProcessLoop('UI-TICK')
        except Exception:
            pass
        if bool(getattr(self, 'debugMode', False)):
            try:
                self.saveHeartbeatToDB(reason='UI-TICK')
            except Exception as error:
                warnRuntime('CutiePy.uiHeartbeatTick.saveHeartbeatToDB', error)

    def touchHeartbeat(self, reason: str = 'HEARTBEAT'):
        reason_text = str(reason or 'HEARTBEAT')
        ok = False
        try:
            debugger = DebuggerBridge.get()
            if debugger is not None:
                touch = getattr(debugger, 'touchHeartbeat', None)
                if callable(touch):
                    touch(reason_text)
                    ok = True
                else:
                    beat = getattr(debugger, 'beat', None)
                    if callable(beat):
                        beat(reason_text)
                        ok = True
        except Exception as error:
            warnRuntime('CutiePy.touchHeartbeat.bridge', error)
        if bool(getattr(self, 'debugMode', False)):
            try:
                self.saveHeartbeatToDB(reason=reason_text)
                ok = True
            except Exception as error:
                warnRuntime('CutiePy.touchHeartbeat.saveHeartbeatToDB', error)
        return ok

    def ensureDebugHeartbeatTelemetry(self):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        timer = getattr(self, '_debugTelemetryTimer', None)
        if timer is None:
            try:
                timer = QTimer(self.mainWindow if getattr(self, 'mainWindow', None) is not None else None)
            except Exception:
                timer = QTimer()
            timer.setInterval(5000)
            timer.timeout.connect(self.runDebugTelemetryCycle)
            self._debugTelemetryTimer = timer
        if not timer.isActive():
            timer.start()
        self.ensureDebugCommandTimer()
        return True

    def runDebugTelemetryCycle(self):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        try:
            self.saveVarDumpToDB(reason='PERIODIC-VARDUMP')
        except Exception as error:
            warnRuntime('CutiePy.runDebugTelemetryCycle', error)
            return False
        return True

    def ensureDebugCommandTimer(self):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        timer = getattr(self, '_debugCommandTimer', None)
        if timer is None:
            try:
                timer = QTimer(self.mainWindow if getattr(self, 'mainWindow', None) is not None else None)
            except Exception:
                timer = QTimer()
            timer.setInterval(1000)
            timer.timeout.connect(self.pollDebuggerHeartbeatCommands)
            self._debugCommandTimer = timer
        if not timer.isActive():
            timer.start()
        return True

    def debuggerHook(self):
        debugger = DebuggerBridge.get()
        hook = getattr(debugger, 'hook', None) if debugger is not None else None
        if hook is None:
            hook = DebuggerHook(debugger)
            if debugger is not None:
                debugger.hook = hook
        return hook

    def writeDebuggerResultToDB(self, eventKind: str = 'debugger-exec-result', reason: str = EMPTY_STRING, outputText: str = EMPTY_STRING, tracebackText: str = EMPTY_STRING, metadata=None):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        try:
            if getattr(self, 'proxy', None) is None:
                return False
            db_obj = getattr(self.proxy, 'obj', None)
            if db_obj is None:
                return False
            if hasattr(db_obj, 'is_closed') and db_obj.is_closed():
                db_obj.connect(reuse_if_open=True)
            row_id = db_obj.InsertDebuggerHeartbeat({
                'created': datetime.datetime.now(),
                'heartbeatMicrotime': time.time(),
                'source': 'cutiepy.py',
                'eventKind': str(eventKind or 'debugger-exec-result'),
                'reason': str(reason or EMPTY_STRING),
                'caller': 'CutiePy.writeDebuggerResultToDB',
                'phase': str(getattr(getattr(self, 'applicationLifeCycle', None), 'phase', EMPTY_STRING) or EMPTY_STRING),
                'pid': os.getpid(),
                'stackTrace': str(tracebackText or EMPTY_STRING),
                'varDump': str(outputText or EMPTY_STRING),
                'processSnapshot': json.dumps(metadata or {}, ensure_ascii=False, default=str),
            })
            return bool(int(row_id or 0) > 0)
        except Exception as error:
            warnRuntime('CutiePy.writeDebuggerResultToDB', error)
            return False

    def clearDebuggerExecRow(self, rowId: int = 0):
        if int(rowId or 0) <= 0:
            return False
        try:
            db_obj = getattr(getattr(self, 'proxy', None), 'obj', None)
            if db_obj is None:
                return False
            with db_obj.Session() as session:
                row = session.get(DebuggerHeartbeatRecordOrm, int(rowId))
                if row is None:
                    return False
                row.execCode = EMPTY_STRING
                row.execIsFile = 0
                session.flush()
                return True
        except Exception as error:
            warnRuntime('CutiePy.clearDebuggerExecRow', error)
            return False
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return False

    def fetchPendingDebuggerCommandRows(self):
        if not bool(getattr(self, 'debugMode', False)):
            return []
        try:
            if getattr(self, 'proxy', None) is None:
                return []
            db_obj = getattr(self.proxy, 'obj', None)
            if db_obj is None:
                return []
            if hasattr(db_obj, 'is_closed') and db_obj.is_closed():
                db_obj.connect(reuse_if_open=True)
            return list(db_obj.FetchPendingDebuggerCommandRows('start.py', int(os.getpid())) or [])
        except Exception as error:
            warnRuntime('CutiePy.fetchPendingDebuggerCommandRows', error)
            return []

    def runDebuggerExecRow(self, row):
        row_id = int(getattr(row, 'id', 0) or 0)
        code_text = str(getattr(row, 'execCode', EMPTY_STRING) or EMPTY_STRING)
        is_file = bool(int(getattr(row, 'execIsFile', 0) or 0))
        if not code_text.strip():
            return False
        self.clearDebuggerExecRow(row_id)
        hook = self.debuggerHook()
        result = hook.executeCommand(text=EMPTY_STRING if is_file else code_text, file_path=code_text if is_file else EMPTY_STRING)
        metadata = {
            'row_id': row_id,
            'is_file': int(is_file),
            'label': str(result.get('label') or EMPTY_STRING),
            'source_path': str(result.get('source_path') or EMPTY_STRING),
            'ok': bool(result.get('ok')),
        }
        self.writeDebuggerResultToDB(
            eventKind='debugger-exec-result',
            reason=f'DEBUGGER-EXEC:{row_id}',
            outputText=str(result.get('text') or EMPTY_STRING),
            tracebackText=str(result.get('traceback_text') or result.get('error') or EMPTY_STRING),
            metadata=metadata,
        )
        return bool(result.get('ok'))

    def runDebuggerCronRow(self, row):
        row_id = int(getattr(row, 'id', 0) or 0)
        code_text = str(getattr(row, 'cronCode', EMPTY_STRING) or EMPTY_STRING)
        is_file = bool(int(getattr(row, 'cronIsFile', 0) or 0))
        try:
            interval_seconds = max(0.05, float(getattr(row, 'cronIntervalSeconds', 0.0) or 0.0))
        except Exception:
            interval_seconds = 1.0
        if not code_text.strip():
            return False
        state = getattr(self, '_debuggerCronState', None)
        if state is None:
            state = {}
            self._debuggerCronState = state
        now = time.time()
        next_run = float(state.get(row_id, 0.0) or 0.0)
        if next_run > now:
            return False
        state[row_id] = now + interval_seconds
        hook = self.debuggerHook()
        result = hook.executeCommand(text=EMPTY_STRING if is_file else code_text, file_path=code_text if is_file else EMPTY_STRING)
        metadata = {
            'row_id': row_id,
            'is_file': int(is_file),
            'interval_seconds': float(interval_seconds),
            'label': str(result.get('label') or EMPTY_STRING),
            'source_path': str(result.get('source_path') or EMPTY_STRING),
            'ok': bool(result.get('ok')),
        }
        self.writeDebuggerResultToDB(
            eventKind='debugger-cron-result',
            reason=f'DEBUGGER-CRON:{row_id}',
            outputText=str(result.get('text') or EMPTY_STRING),
            tracebackText=str(result.get('traceback_text') or result.get('error') or EMPTY_STRING),
            metadata=metadata,
        )
        return bool(result.get('ok'))

    def pollDebuggerHeartbeatCommands(self):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        any_ran = False
        for row in list(self.fetchPendingDebuggerCommandRows() or []):
            try:
                if str(getattr(row, 'execCode', EMPTY_STRING) or EMPTY_STRING).strip():
                    any_ran = bool(self.runDebuggerExecRow(row)) or any_ran
                if str(getattr(row, 'cronCode', EMPTY_STRING) or EMPTY_STRING).strip():
                    any_ran = bool(self.runDebuggerCronRow(row)) or any_ran
            except Exception as error:
                warnRuntime('CutiePy.pollDebuggerHeartbeatCommands', error)
        return any_ran

    def collectProcessSnapshot(self) -> str:
        rows = []
        try:
            lifecycle = getattr(self, 'applicationLifeCycle', None)
            for process in list(getattr(lifecycle, 'processs', []) or []):
                if process is None:
                    continue
                rows.append({
                    DICT_NAME: str(getattr(process, DICT_NAME, EMPTY_STRING) or EMPTY_STRING),
                    CutiePyDictKey.IDENT: int(getattr(process, 'ident', 0) or 0),
                    CutiePyDictKey.DAEMON: bool(getattr(process, 'daemon', False)),
                    CutiePyDictKey.ALIVE: bool(process.is_alive()) if hasattr(process, 'is_alive') else False,
                })
        except Exception as error:
            warnRuntime('CutiePy.collectProcessSnapshot', error)
        return json.dumps(rows, ensure_ascii=False)

    def saveVarDumpToDB(self, reason: str = 'VARDUMP'):
        try:
            debugger = DebuggerBridge.get()
            if debugger is not None and hasattr(debugger, 'buildLiveVarDump'):
                payload_text = cast(Any, debugger).buildLiveVarDump(str(reason or 'VARDUMP'))
            else:
                payload = {
                    CutiePyDictKey.PHASE: str(getattr(getattr(self, 'applicationLifeCycle', None), 'phase', EMPTY_STRING) or EMPTY_STRING),
                    CutiePyDictKey.DB_STATE: str(getattr(getattr(self, 'applicationLifeCycle', None), 'dbState', EMPTY_STRING) or EMPTY_STRING),
                    CutiePyDictKey.DEBUG_MODE: bool(getattr(self, 'debugMode', False)),
                    CutiePyDictKey.MARIA_MODE: bool(getattr(self, 'mariaMode', False)),
                    CutiePyDictKey.LAST_PROCESS_LOOP: float(getattr(self, 'lastProcessLoop', 0.0) or 0.0),
                }
                payload_text = json.dumps(payload, ensure_ascii=False, default=str)
            return self.saveHeartbeatToDB(reason=str(reason or 'VARDUMP'), varDump=payload_text)
        except Exception as error:
            warnRuntime('CutiePy.saveVarDumpToDB', error)
            return False

    def saveHeartbeatToDB(self, reason: str = 'HEARTBEAT', stackTrace: str = EMPTY_STRING, varDump: str = EMPTY_STRING):
        if not bool(getattr(self, 'debugMode', False)):
            return False
        try:
            if getattr(self, 'proxy', None) is None:
                return False
            db_obj = getattr(self.proxy, 'obj', None)
            if db_obj is None:
                return False
            if hasattr(db_obj, 'is_closed') and db_obj.is_closed():
                db_obj.connect(reuse_if_open=True)
            row_id = db_obj.InsertDebuggerHeartbeat({
                'created': datetime.datetime.now(),
                'heartbeatMicrotime': time.time(),
                'source': 'cutiepy.py',
                'eventKind': 'heartbeat',
                'reason': str(reason or 'HEARTBEAT'),
                'caller': 'CutiePy.saveHeartbeatToDB',
                'phase': str(getattr(getattr(self, 'applicationLifeCycle', None), 'phase', EMPTY_STRING) or EMPTY_STRING),
                'pid': os.getpid(),
                'stackTrace': str(stackTrace or EMPTY_STRING),
                'varDump': str(varDump or EMPTY_STRING),
                'processSnapshot': self.collectProcessSnapshot(),
            })
            RepositoryBase().verifyWrite('HEARTBEAT CREATE', int(row_id or 0))
            return True
        except Exception as error:
            warnRuntime('CutiePy.saveHeartbeatToDB', error)
            return False

    def writeTrafficRowToDB(self, headersText: str = EMPTY_STRING, dataText: str = EMPTY_STRING, statusText: str = EMPTY_STRING, errorText: str = EMPTY_STRING, lengthValue: int = 0, destinationText: str = EMPTY_STRING, roundtripMicrotime: float = 0.0, processedValue: int = 0, callerText: str = EMPTY_STRING, responsePreviewText: str = EMPTY_STRING):
        try:
            if getattr(self, 'proxy', None) is None:
                return False
            db_obj = getattr(self.proxy, 'obj', None)
            if db_obj is None:
                return False
            if hasattr(db_obj, 'is_closed') and db_obj.is_closed():
                db_obj.connect(reuse_if_open=True)
            # DATABASE INSERT NEEDS UPDATED
            row = TrafficRecord.create(
                created=datetime.datetime.now(),
                headers=str(headersText or EMPTY_STRING),
                data=str(dataText or EMPTY_STRING),
                status=str(statusText or EMPTY_STRING),
                error=str(errorText or EMPTY_STRING),
                length=int(lengthValue or 0) if str(lengthValue or EMPTY_STRING).strip() else None,
                destination=str(destinationText or EMPTY_STRING),
                roundtripMicrotime=float(roundtripMicrotime or 0.0),
                processed=int(processedValue or 0),
                caller=str(callerText or EMPTY_STRING),
                responsePreview=str(responsePreviewText or EMPTY_STRING),
            )
            RepositoryBase().verifyWrite('TRAFFIC CREATE', row)
            return True
        except Exception as error:
            warnRuntime('CutiePy.writeTrafficRowToDB', error)
            return False


    def forceShowMainWindow(self):
        try:
            if getattr(self, 'mainWindow', None) is None:
                return
            self.mainWindow.show()
            try:
                self.mainWindow.showNormal()
            except Exception:
                pass
            try:
                self.mainWindow.raise_()
            except Exception:
                pass
            try:
                self.mainWindow.activateWindow()
            except Exception:
                pass
            try:
                self.mainWindow.update()
                self.mainWindow.repaint()
            except Exception:
                pass
        except Exception as error:
            warnRuntime('ForceShowMainWindow', error)


    def buildBootstrapShell(self):
        try:
            root = QWidget(self.mainWindow)
            root.setObjectName('bootstrap_shell')
            layout = QVBoxLayout(root)
            layout.setContentsMargins(18, 18, 18, 18)
            layout.setSpacing(12)
            title = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_APP_TITLE, 'CutiePie'))  # // localized
            title.setStyleSheet(f"color:{self.theme.text};font-size:22px;font-weight:700;")
            status = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_STARTING_APPLICATION, 'Starting CutiePie…'))  # // localized
            status.setWordWrap(True)
            status.setStyleSheet(f"background:{self.theme.header_bg};color:{self.theme.header_text};border:1px solid {self.theme.divider};border-radius:8px;padding:12px;font-weight:600;")
            layout.addStretch(1)
            layout.addWidget(title)
            layout.addWidget(status)
            layout.addStretch(2)
            self.bootstrapRoot = root
            self.bootstrapStatusLabel = status
            self.mainWindow.setCentralWidget(root)
            applyManagedDisplayBackground(root, 'BuildBootstrapShell.rootBackground')
            self.bootstrapShellReady = True
            self.forceShowMainWindow()
        except Exception as error:
            warnRuntime('BuildBootstrapShell', error)

    def getThemeModal(self):
        modal = getattr(self, 'themeModal', None)
        if modal is None:
            modal = ThemeModal(self)
            self.themeModal = modal
        return modal


    def statusBar(self):
        return self.mainWindow.statusBar()

    def wrapHtmlDocument(self, title: str, body: str, bodyClass: str = '') -> str:
        theme = getattr(self, 'activeTheme', lambda: None)()
        bg = str(getattr(theme, 'bg', '#f3f4f6') or '#f3f4f6') if theme else '#f3f4f6'
        fg = str(getattr(theme, 'text', '#1f2937') or '#1f2937') if theme else '#1f2937'
        escaped_title = html.escape(str(title or 'CutiePy'))
        body_class_attr = f" class='{html.escape(bodyClass)}'" if bodyClass else ''
        if '<html' in str(body or '').lower():
            return str(body or '')
        return (
            f"<!DOCTYPE html><html><head>"
            f"<meta charset='utf-8'>"
            f"<meta name='color-scheme' content='light'>"
            f"<title>{escaped_title}</title>"
            f"<style>html,body{{color-scheme:light;background:{bg};color:{fg};margin:0;padding:0;}}</style>"
            f"</head><body{body_class_attr}>{body}</body></html>"
        )

    def warnColor(self) -> str:
        fallback = globals().get('WARN_FG', '#ff6666')
        return str(getattr(self.theme, 'warn', fallback))

    def promptInputs(self):
        """Return visible, enabled PromptInput widgets in left-to-right column order."""
        inputs = []
        for model in list(getattr(self, 'models', []) or []):
            inp = getattr(model, 'input', None)
            if inp is None:
                continue
            try:
                if not inp.isVisible():
                    continue
            except Exception:
                pass
            try:
                if not inp.isEnabled():
                    continue
            except Exception:
                pass
            inputs.append(inp)
        return inputs

    def rememberActivePromptInput(self, model):
        if model is None:
            return
        self.lastActivePromptModelName = str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING)

    def resolveSpeechInputModel(self, providerName: str = EMPTY_STRING):
        preferred = str(providerName or EMPTY_STRING).strip().lower()
        focusWidget = QCutiePy.focusWidget()
        current = focusWidget
        while current is not None:
            if isinstance(current, PromptInput):
                model = getattr(current, 'model', None)
                if model is not None and not bool(getattr(model, 'isDisabled', lambda: False)()):
                    return model
            try:
                current = current.parent()
            except Exception:
                break
        if preferred:
            model = self.modelByName(preferred)
            if model is not None and not bool(getattr(model, 'isDisabled', lambda: False)()):
                return model
        lastName = str(getattr(self, '_lastActivePromptModelName', EMPTY_STRING) or EMPTY_STRING).strip().lower()
        if lastName:
            model = self.modelByName(lastName)
            if model is not None and not bool(getattr(model, 'isDisabled', lambda: False)()):
                return model
        for model in list(getattr(self, 'models', []) or []):
            if getattr(model, 'input', None) is not None and not bool(getattr(model, 'isDisabled', lambda: False)()):
                return model
        return None

    def isSpeechToTextHotkeyEvent(self, event) -> bool:
        try:
            modifiers = event.modifiers()
            if modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
                return False
            text = str(getattr(event, DICT_TEXT, lambda: EMPTY_STRING)() or EMPTY_STRING)
            key = getattr(event, DICT_KEY, lambda: None)()
            if text == '`':
                return True
            keyQuoteLeft = getattr(getattr(Qt, 'Key', object()), 'Key_QuoteLeft', None)
            return keyQuoteLeft is not None and key == keyQuoteLeft and modifiers == Qt.KeyboardModifier.NoModifier
        except Exception:
            return False

    def handleSpeechButtonPress(self, providerName: str):
        if getattr(self, 'speechToText', None) is None:
            return
        self.speechPipeline.holdStart(providerName, source='button')

    def handleSpeechButtonRelease(self, providerName: str):
        if getattr(self, 'speechToText', None) is None:
            return
        self.speechPipeline.holdStop(source='button')

    def handleSpeechButtonDoubleClick(self, providerName: str):
        if getattr(self, 'speechToText', None) is None:
            return
        self.speechPipeline.toggleListening(providerName)

    def handleSpeechHotkeyPress(self):
        if getattr(self, 'speechToText', None) is None:
            return
        self.speechPipeline.holdStart(EMPTY_STRING, source='hotkey')

    def handleSpeechHotkeyRelease(self):
        if getattr(self, 'speechToText', None) is None:
            return
        self.speechPipeline.holdStop(source='hotkey')

    def refreshSpeechToTextButtons(self):
        engine = getattr(self, 'speechToText', None)
        activeProvider = str(callOrValue(getattr(engine, 'activeProviderName', EMPTY_STRING)) or EMPTY_STRING).strip() if engine is not None else EMPTY_STRING
        listening = bool(callOrValue(getattr(engine, 'isListening', False))) if engine is not None else False
        toggleMode = bool(callOrValue(getattr(engine, 'isToggleMode', False))) if engine is not None else False
        defaultText = '\U0001F4AC\U0001F4DD'
        activeText = '\U0001F4AC\U0001F4DD'
        for model in list(getattr(self, 'models', []) or []):
            button = getattr(model, 'speech_btn', None)
            if button is None:
                continue
            isActive = listening and str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING) == activeProvider
            button.setText(activeText if isActive else defaultText)
            try:
                background = self.theme.attach if isActive else self.theme.panelColor(model.name)
                if isActive and toggleMode and hasattr(self.theme, 'accent'):
                    background = getattr(self.theme, 'accent', background)
                button.setStyleSheet(self.speechButtonStyle(isActive))
                activeInputName = str(callOrValue(getattr(engine, 'activeInputName', EMPTY_STRING)) or EMPTY_STRING).strip() if engine is not None else EMPTY_STRING
                activeDeviceSuffix = f"\nMic: {activeInputName}" if activeInputName else EMPTY_STRING
                if isActive and toggleMode:
                    tooltip = localizationTokenText(self, CutiePyLocalizationTokenEnum.SPEECH_TO_TEXT_TOGGLE_OFF) + activeDeviceSuffix  # // localized
                elif isActive:
                    tooltip = localizationTokenText(self, CutiePyLocalizationTokenEnum.SPEECH_TO_TEXT_RELEASE_STOP) + activeDeviceSuffix  # // localized
                else:
                    tooltip = localizationTokenText(self, CutiePyLocalizationTokenEnum.SPEECH_TO_TEXT_TOOLTIP)  # // localized
                button.setToolTip(tooltip)
            except Exception:
                pass

    def warnRuntimeMessage(self, message: str):
        text = str(message or EMPTY_STRING).strip()
        if not text:
            return
        try:
            self.statusBar().showMessage(text, 4500)
        except Exception as _swallowed:
            warnRuntime('warnRuntimeMessage', _swallowed)
        targetModel = self.resolveSpeechInputModel(EMPTY_STRING)
        if targetModel is not None:
            targetModel.appendOutput(text, color=self.warnColor(), label='WARN')


    def isNoResponseText(self, value: str) -> bool:
        text = str(value or EMPTY_STRING).strip().lower()
        return text in (NO_RESPONSE_SENTINEL.lower(), '[no response]')

    def noResponseFingerprint(self, model, request) -> str:
        request = request or getattr(model, 'activeRequest', None)
        parts = []
        shellEvents = list(getattr(request, 'shellEvents', []) or [])
        if shellEvents:
            lastEvent = shellEvents[-1]
            parts.append(f"shell:{len(shellEvents)}:{lastEvent.get(DICT_TYPE,EMPTY_STRING)}:{str(lastEvent.get(DICT_VALUE,EMPTY_STRING))[-240:]}")
        pendingFiles = list(getattr(model, 'pendingFiles', []) or [])
        if pendingFiles:
            parts.append('files:' + '|'.join(str(name or EMPTY_STRING) for name, _data in pendingFiles))
        if bool(getattr(model, 'pendingImageBytes', None)):
            parts.append('image:1')
        return '||'.join(parts)

    def shouldAutoContinueNoResponse(self, model, request, replyText: str) -> bool:
        if model is None or not self.isNoResponseText(replyText):
            if model is not None:
                model.noResponseContinuationCount = 0
                model.noResponseFingerprint = None
            return False
        fingerprint = self.noResponseFingerprint(model, request)
        previous = str(getattr(model, 'noResponseFingerprint', EMPTY_STRING) or EMPTY_STRING)
        if fingerprint and fingerprint != previous:
            model.noResponseContinuationCount = 0
        model.noResponseFingerprint = fingerprint or previous or EMPTY_STRING
        model.noResponseContinuationCount = int(getattr(model, 'noResponseContinuationCount', 0) or 0) + 1
        limit = 10 if fingerprint else 4
        if model.noResponseContinuationCount > limit:
            self.handleNoResponseStalled(model, request, replyText)
            return False
        return True

    def handleNoResponseContinuation(self, model, request, replyText: str):
        if model is None:
            return
        message = localizationTokenText(self, CutiePyLocalizationTokenEnum.SENDING_CONTINUATION_PROMPT).format(model=model.displayName)  # // localized
        try:
            self.statusBar().showMessage(message, 3500)
        except Exception as error:
            warnRuntime('status', error)
        model.sendPrompt('...', show_user=True)

    def handleNoResponseStalled(self, model, request, replyText: str):
        if model is None:
            return
        warning = localizationTokenText(self, CutiePyLocalizationTokenEnum.REPEATED_NO_RESPONSE_LOOP_DETECTED)  # // localized
        model.appendOutput(warning, color=self.warnColor(), label='WARN')
        model.noResponseContinuationCount = 0
        model.noResponseFingerprint = None

    def warnModelApiError(self, model, error: Exception, request=None, authCode: str = EMPTY_STRING):
        if model is None:
            return
        warningText = formatApiWarning(getattr(model, 'display_name', getattr(model, DICT_NAME, 'API')), error, str(authCode or EMPTY_STRING))
        if isRateLimitedError(error):
            print(warningText, file=sys.stderr, flush=True)
            return
        error_lower = str(error or EMPTY_STRING).lower()
        is_auth_error = any(kw in error_lower for kw in ('not configured', 'api key', 'unauthorized', '401', 'authentication', 'invalid_api_key'))
        model.appendOutput(warningText, color=self.warnColor(), label='WARN')
        if is_auth_error:
            try:
                provider_name = normalizeProviderName(str(getattr(model, DICT_NAME, '') or ''))
                QTimer.singleShot(300, lambda: self.openApiKeys(provider_name))
            except Exception as _popup_err:
                warnRuntime('warnModelApiError.popup', _popup_err)
        try:
            main_process = getattr(getattr(self, 'mainWindow', None), 'process', lambda: None)()
            if main_process is not None:
                try:
                    self.soundPlayer.play(self.sounds.error)
                except Exception as sound_error:
                    warnRuntime('sound', sound_error)
                try:
                    self.statusBar().showMessage(warningText.splitlines()[0], 6000)
                except Exception as status_error:
                    warnRuntime('status', status_error)
        except Exception as process_error:
            warnRuntime('runtime', process_error)

    def playSoundEvent(self, soundName: str):
        try:
            if getattr(self, 'soundPlayer', None) is not None:
                self.soundPlayer.play(soundName)
        except Exception as error:
            warnRuntime('sound', error)

    def playCutiePieOpenSound(self):
        if bool(getattr(self, '_applicationSoundPlayed', False)):
            return
        self._applicationSoundPlayed = True
        self.applicationSoundPlayed = True
        self.playSoundEvent(self.sounds.application)

    def playOpenSound(self):
        return self.playCutiePieOpenSound()

    def debugFlagEnabled(self, name: str) -> bool:
        try:
            return bool(getattr(self, 'args', None) is not None and self.args.hasDebugFlag(name))
        except Exception:
            return False

    def registerEventCallback(self, eventName: str, callback):
        if getattr(self, 'events', None) is not None:
            self.events.registerEventCallback(eventName, callback)

    def unregisterEventCallback(self, eventName: str, callback=None):
        if getattr(self, 'events', None) is not None:
            self.events.unregisterEventCallback(eventName, callback)

    def dispatchEvent(self, eventName: str, payload: dict | None = None, soundName: str | None = None, source=None, debounceKey: str | None = None) -> bool:
        if getattr(self, 'events', None) is None:
            return False
        return self.events.dispatchEvent(eventName, payload=payload, soundName=soundName, source=source, debounceKey=debounceKey)

    def connectAction(self, action, callback=None, eventName: str = Sounds.click):
        if action is None:
            return None
        def wrapped(*args, **kwargs):
            actionText = EMPTY_STRING
            try:
                actionText = str(action.text() or EMPTY_STRING).strip()
            except Exception:
                actionText = EMPTY_STRING
            callbackName = str(getattr(callback, '__qualname__', getattr(callback, '__name__', repr(callback))) or EMPTY_STRING)
            safeConsolePrint(f"[TRACE:menu-click-enter] action={actionText!r} callback={callbackName} args={args} kwargs={kwargs}", flush=True)
            self.dispatchEvent(eventName, {CutiePyDictKey.ARGS: args, CutiePyDictKey.KWARGS: kwargs}, source=action, debounceKey=f'action:{id(action)}')
            if callback is None:
                safeConsolePrint(f"[TRACE:menu-click-exit] action={actionText!r} callback=None", flush=True)
                return None
            try:
                result = callback(*args, **kwargs)
                safeConsolePrint(f"[TRACE:menu-click-exit] action={actionText!r} callback={callbackName}", flush=True)
                return result
            except TypeError as error:
                textError = str(error or EMPTY_STRING)
                shouldRetryNoArgs = bool(args or kwargs) and any(fragment in textError for fragment in (
                    'positional argument',
                    'arguments but',
                    'unexpected keyword argument',
                    'required positional argument',
                ))
                if shouldRetryNoArgs:
                    safeConsolePrint(f"[TRACE:menu-click-fallback] action={actionText!r} callback={callbackName} retry=noargs", flush=True)
                    try:
                        result = callback()
                        safeConsolePrint(f"[TRACE:menu-click-exit] action={actionText!r} callback={callbackName} mode=noargs", flush=True)
                        return result
                    except Exception as innerError:
                        if getattr(self, 'errors', None) is not None:
                            self.errors.exception('menu', innerError, includeTraceback=True)
                        raise
                if getattr(self, 'errors', None) is not None:
                    self.errors.exception('menu', error, includeTraceback=True)
                raise
            except Exception as error:
                if getattr(self, 'errors', None) is not None:
                    self.errors.exception('menu', error, includeTraceback=True)
                raise
        action.triggered.connect(wrapped)
        return action

    def playModalOpenSound(self):
        if getattr(self, 'events', None) is not None and self.events.shouldSuppressModalSound():
            return
        self.playSoundEvent(self.sounds.openModal)

    def playModalCloseSound(self):
        if getattr(self, 'events', None) is not None and self.events.shouldSuppressModalSound():
            return
        self.playSoundEvent(self.sounds.closeModal)

    def eventFilter(self, watched, event):
        if not bool(getattr(self, '_uiBuildComplete', False)):
            return super().eventFilter(watched, event)
        try:
            if getattr(self, 'events', None) is not None and self.events.eventHandler(watched, event):
                return True
        except Exception as error:
            if getattr(self, 'errors', None) is not None:
                self.errors.log('eventFilter', error)
            else:
                warnRuntime('eventFilter', error)
        return super().eventFilter(watched, event)

    def activeTheme(self):
        return getattr(self, 'theme', Theme.generateTheme(0))


    def helpCenterSections(self):
        return [HelpFeaturesSection(self), ChangeLogSection(self), DevelopersSection(self), AboutSection(self)]

    def maybeShowHelpCenterOnStartup(self):
        attempts = int(getattr(self, '_helpCenterStartupAttempts', 0) or 0)
        if bool(getattr(self, '_helpCenterStartupShown', False)):
            return True
        if not startupHealthy(self):
            if attempts >= 20:
                return False
            self._helpCenterStartupAttempts = attempts + 1
            try:
                QTimer.singleShot(300, self.maybeShowHelpCenterOnStartup)
            except Exception as error:
                warnRuntime('maybeShowHelpCenterO.retry', error)
            return False
        try:
            current_value = str(self.settings.get('show_help_center', '0') or '0')
            traceSettingsFlow('maybeShowHelpCenterOnStartup-check', key='show_help_center', value=current_value)
            if current_value == '1':
                dialog = self.showHelpCenter()
                self._helpCenterStartupShown = bool(dialog is not None)
                return self._helpCenterStartupShown
            traceSettingsFlow('maybeShowHelpCenterOnStartup-skip', key='show_help_center', value=current_value)
        except Exception as error:
            warnRuntime('maybeShowHelpCenterO', error)
            traceSettingsFlow('maybeShowHelpCenterOnStartup-error', error=type(error).__name__, message=str(error))
            raise
        return False


    def chatDebugEnabled(self) -> bool:
        return str(self.settings.get('chat_debug', '0') or '0') == '1'

    def providerSilentSay(self, providerName: str) -> str:
        model = self.modelByName(providerName)
        if model is not None and hasattr(model, 'getSilentSay'):
            return model.getSilentSay(AIModel.SILENT_SAY_AUTOPROMPT)
        return EMPTY_STRING

    def autoPromptRetryAttempts(self, providerName: str = EMPTY_STRING) -> int:
        """Delegation stub -> AutoPrompt.retryAttempts()."""
        return self.autoPrompt.retryAttempts(providerName)
    def initializeAutoPrompts(self):
        """Delegation stub -> AutoPrompt.initialize()."""
        self.autoPrompt.initialize()
    def runScheduledAutoPrompt(self, providerName: str, mode: str = 'auto', failedPrompt: str = EMPTY_STRING, errorText: str = EMPTY_STRING):
        model = self.modelByName(providerName)
        if model is None:
            return
        interval = self.autoPrompt.intervalSeconds(providerName)
        if bool(getattr(model, 'isDisabled', lambda: False)()):
            if interval > 0 and not self.autoPrompt.state(providerName).get('paused'):
                self.autoPrompt.markScheduled(providerName, interval, mode=mode, failedPrompt=failedPrompt, errorText=errorText)
            return
        if model.busy or self.autoPrompt.state(providerName).get('paused'):
            if interval > 0:
                self.autoPrompt.markScheduled(providerName, min(10, interval), mode=mode, failedPrompt=failedPrompt, errorText=errorText)
            return
        if mode == 'retry':
            promptText = self.autoPrompt.buildPrompt(providerName, failedPrompt, errorText)
            label = 'AutoPrompt'
        else:
            promptText, idle = self.autoPrompt.buildAutoPrompt(providerName)
            label = 'Auto'
            model.appendOutput(f"[{self.autoPrompt.providerLabel(providerName)} Auto — idle {idle}]", color=self.theme.muted, label='System')
            interval = self.autoPrompt.intervalSeconds(providerName)
            if interval > 0:
                self.autoPrompt.markScheduled(providerName, interval, mode='auto')
        if str(self.settings.get('show_autoprompt_in_chat', '1')) == '1':
            model.appendOutput(promptText, color=self.theme.muted, label=label)
        model.sendPrompt(promptText, show_user=False)
        self.refreshAutoPromptButtons()

    def refreshAutoPromptButtons(self):
        for model in getattr(self, 'models', []) or []:
            try:
                if getattr(model, 'auto_btn', None) is not None:
                    model.autoBtn.setText(self.autoPrompt.primaryButtonText(model.name))
                    active = int(self.autoPrompt.state(model.name).get('interval', 0) or 0) > 0
                    bg = self.theme.clear if active and hasattr(self.theme, 'clear') else (self.theme.attach if hasattr(self.theme, 'attach') else '#444444')
                    model.autoBtn.setStyleSheet(self.sendButtonStyle(model).replace(self.theme.panelColor(model.name), bg))
            except Exception as _swallowed:
                warnRuntime('refreshAutoPromptBut', _swallowed)

    def autoReadProvider(self) -> str:
        return normalizeProviderName(self.settings.get('auto_read_provider', 'off')) if str(self.settings.get('auto_read_provider', 'off')).strip().lower() != 'off' else 'off'

    def setAutoReadProvider(self, providerName: str):
        normalized = 'off' if str(providerName or EMPTY_STRING).strip().lower() in (EMPTY_STRING, 'off', 'none') else normalizeProviderName(providerName)
        self.settings.set('auto_read_provider', normalized)
        self.refreshAutoReadUi()
        try:
            if normalized == 'off':
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.AUTO_READ_OFF_STATUS))  # // localized
            else:
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.AUTO_READ_SET_STATUS).format(provider=providerDisplayNameLocalized(self, normalized)))  # // localized
        except Exception as _swallowed:
            warnRuntime('setAutoReadProvider', _swallowed)

    def refreshAutoReadUi(self):
        current = self.autoReadProvider()
        for model in getattr(self, 'models', []) or []:
            radio = getattr(model, 'auto_read_radio', None)
            if radio is not None:
                radio.blockSignals(True)
                radio.setChecked(current == normalizeProviderName(model.name))
                radio.blockSignals(False)
        if getattr(self, 'autoReadOffRadio', None) is not None:
            self.autoReadOffRadio.blockSignals(True)
            self.autoReadOffRadio.setChecked(current == 'off')
            self.autoReadOffRadio.blockSignals(False)

    def readModelOutput(self, model):
        if model is None:
            return
        if getattr(self, 'readAloud', None) is not None and self.readAloud.isSpeaking():
            self.readAloud.stop()
            self.refreshReadButtons()
            return
        text = str(getattr(model, 'lastReplyText', EMPTY_STRING) or EMPTY_STRING).strip()
        if not text and getattr(model, 'output', None) is not None:
            try:
                text = model.output.textCursor().selectedText().strip()
            except Exception:
                text = EMPTY_STRING
        if not text and getattr(model, 'output', None) is not None:
            try:
                text = str(model.output.toPlainText() or EMPTY_STRING).strip()
            except Exception:
                text = EMPTY_STRING
        if not text:
            try:
                self.statusBar().showMessage(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_NO_MODEL_REPLY_TO_READ_YET, 'No {model} reply to read yet.', model=model.displayName), 3000)  # // localized
            except Exception as _swallowed:
                warnRuntime('readModelOutput', _swallowed)
            return
        self.readAloud.speak(text)
        self.refreshReadButtons()

    def handleModelReply(self, model, reply: str):
        if model is None:
            return
        replyText = str(reply or EMPTY_STRING).strip()
        model.lastMessage = replyText
        model.lastReplyText = replyText
        if not replyText:
            return
        if self.autoReadProvider() == normalizeProviderName(model.name):
            self.readAloud.speak(replyText)
            self.refreshReadButtons()

    def openAutoPromptSettings(self, providerName: str):
        providerName = str(providerName or EMPTY_STRING).lower()
        dialog = DialogBase(self, modal=True, defaultW=760, defaultH=520, deleteOnClose=True)
        dialog.setWindowTitle(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_AUTO_PROMPT_TITLE).format(provider=self.autoPrompt.providerLabel(providerName)))  # // localized
        outer = dialog.createRootLayout((18, 16, 18, 16), 12)
        title = QLabel(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_AUTO_PROMPT_TITLE).format(provider=self.autoPrompt.providerLabel(providerName)))  # // localized
        title.setStyleSheet(f"color:{self.theme.accent};font-size:18px;font-weight:700;padding:0 0 4px 0;")
        subtitle = QLabel(localizationTokenText(self, CutiePyLocalizationTokenEnum.CONFIGURE_THE_PROVIDER_AUTO_PROMPT_RETRY_HELPER_INTERVAL_0_DISABLES_SCHEDULED_PR))  # // localized
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color:{self.theme.muted};padding:0 0 8px 0;")
        outer.addWidget(title)
        outer.addWidget(subtitle)
        formBox = QGroupBox(localizationTokenText(self, CutiePyLocalizationTokenEnum.SETTINGS_MENU))  # // localized
        form = QFormLayout(formBox)
        form.setContentsMargins(12, 16, 12, 12)
        form.setSpacing(10)
        intervalSpin = QSpinBox()
        intervalSpin.setRange(0, 86400)
        intervalSpin.setValue(self.autoPrompt.intervalSeconds(providerName))
        retrySpin = QSpinBox()
        retrySpin.setRange(0, 20)
        retrySpin.setValue(self.autoPromptRetryAttempts(providerName))
        showPrompt = QCheckBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SHOW_AUTOPROMPT_DETAILS, 'Show auto prompt details in chat'))  # // localized
        showPrompt.setChecked(str(self.settings.get('show_autoprompt_in_chat', '1')) == '1')
        promptText = QTextEdit()
        promptText.setAcceptRichText(False)
        promptText.setPlainText(self.autoPrompt.customText(providerName))
        promptText.setPlaceholderText(localizationTokenText(self, CutiePyLocalizationTokenEnum.OPTIONAL_CUSTOM_RETRY_AUTOPROMPT_TEMPLATE_YOU_CAN_USE_PROMPT_ERROR_IDLE_AND_USER))  # // localized
        promptText.setMinimumHeight(170)
        silentSayText = QTextEdit()
        silentSayText.setAcceptRichText(False)
        silentSayText.setPlainText(self.autoPrompt.silentSay(providerName))
        silentSayText.setPlaceholderText(localizationTokenText(self, CutiePyLocalizationTokenEnum.HIDDEN_PROVIDER_INSTRUCTIONS_APPENDED_TO_EVERY_PROMPT_FOR_THIS_AI_ONLY_SHOWN_WHE))  # // localized
        silentSayText.setMinimumHeight(120)
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_INTERVAL_SECONDS_LABEL, 'Interval (seconds):'), intervalSpin)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_RETRY_ATTEMPTS_LABEL, 'Retry attempts:'), retrySpin)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_CHAT_VISIBILITY_LABEL, 'Chat visibility:'), showPrompt)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_AUTOPROMPT_TEMPLATE_LABEL, 'Autoprompt template:'), promptText)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SILENT_SAY_LABEL, 'Silent Say:'), silentSayText)  # // localized
        outer.addWidget(formBox, 1)
        statusLabel = QLabel(EMPTY_STRING)
        statusLabel.setStyleSheet(f"color:{self.theme.muted};")
        outer.addWidget(statusLabel)
        buttons = dialog.createDialogButtons()
        outer.addWidget(buttons)
        def saveAutoPrompt():
            try:
                self.settings.set(self.autoPrompt.intervalKey(providerName), str(int(intervalSpin.value())))
                self.settings.set(self.autoPrompt.textKey(providerName), promptText.toPlainText())
                self.settings.set(self.autoPrompt.retryKey(providerName), str(int(retrySpin.value())))
                model = self.modelByName(providerName)
                if model is not None and hasattr(model, 'setSilentSay'):
                    model.setSilentSay(AIModel.SILENT_SAY_AUTOPROMPT, silentSayText.toPlainText())
                self.settings.set('retry_attempts', str(int(retrySpin.value())))
                self.settings.set('show_autoprompt_in_chat', '1' if showPrompt.isChecked() else '0')
                self.autoPrompt.setPaused(providerName, False)
                self.autoPrompt.markScheduled(providerName, int(intervalSpin.value()), mode='auto')
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_AUTO_PROMPT_SAVED_STATUS).format(provider=self.autoPrompt.providerLabel(providerName)))  # // localized
                dialog.accept()
            except Exception as e:
                statusLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.SAVE_FAILED).format(error=e))  # // localized
        buttons.accepted.connect(saveAutoPrompt)
        buttons.rejected.connect(dialog.reject)
        self.showDialogNonBlocking(dialog)
        self.refreshAutoPromptButtons()

    def openSilentSaySettings(self):
        return self.openDialog(SilentSayDialog(self))
    def handleAutoRetry(self, model: AIModel, prompt: str, error: Exception) -> bool:
        return bool(self.orchestrator.handleAutoRetry(model, prompt, error))

    def modelHandbookCandidates(self, model: AIModel):
        return self.orchestrator.modelHandbookCandidates(model)

    def readFirstText(self, candidates, context: str = EMPTY_STRING) -> tuple[str, str]:
        return self.orchestrator.readFirstText(candidates, context=context)

    def knowledgeForModel(self, model: AIModel) -> str:
        return self.orchestrator.knowledgeForModel(model)

    def journalTableCandidates(self, model: AIModel):
        return self.orchestrator.journalTableCandidates(model)

    def loadJournalRows(self, tableName: str, limit: int | None = None) -> str:
        return self.orchestrator.loadJournalRows(tableName, limit)

    def journalForModel(self, model: AIModel) -> tuple[str, str]:
        return self.orchestrator.journalForModel(model)

    def loadModelKeysDeferred(self):
        lifecycle = getattr(self, 'applicationLifeCycle', None)
        if lifecycle is not None and hasattr(lifecycle, 'TraceKeyLoad'):
            lifecycle.traceKeyLoad('deferred-enter', source='qtimer', already_loaded=int(bool(getattr(self, '_modelKeysLoaded', False))))
        if getattr(self, '_modelKeysLoaded', False):
            return
        try:
            self.initLoadKeysPhase(force=True, source='deferred')
        except Exception as error:
            self.modelKeysLoaded = False
            warnRuntime('_loadModelKeysDeferred', error)

    def _clearStartupRefreshFlag(self):
        try:
            self._startupRefreshInProgress = False
            self.startupRefreshInProgress = False
        except Exception as error:
            warnRuntime('_clearStartupRefreshFlag', error)


    def refreshModelStatesDeferred(self):
        try:
            self.startupRefreshInProgress = True
            delay = 0
            for model in list(getattr(self, 'models', []) or []):
                QTimer.singleShot(delay, lambda m=model: m.refreshDisabledState())
                delay += 90
            QTimer.singleShot(delay + 50, self._clearStartupRefreshFlag)
        except Exception as error:
            self.startupRefreshInProgress = False
            warnRuntime('_refreshModelStatesDeferred', error)


    def loadModelKeys(self, traceSource: str = 'direct'):
        keys = getattr(self, 'keys', None)
        if keys is None:
            self.modelKeysLoaded = False
            return False
        return bool(keys.load(traceSource=traceSource))

    def preloadModelContext(self, model: AIModel, force: bool = False) -> bool:
        """Delegation stub — logic moved to AIModel.preload()."""
        if model is None:
            return False
        return model.preload(force=force)
    def preloadHandbooks(self, force: bool = False):
        if not hasattr(self, 'handbooks') or not isinstance(self.handbooks, list):
            self.handbooks = [Handbook(providerName=normalizeProviderName(model.name)) for model in self.models]
        for index, model in enumerate(self.models):
            model.preload(force=force)
            handbook = getattr(model, 'handbook', None)
            if handbook is not None:
                if index >= len(self.handbooks):
                    self.handbooks.append(handbook)
                else:
                    self.handbooks[index] = handbook
        modal = getattr(self, 'handbookModal', None)
        if modal is not None and hasattr(modal, 'RefreshContents'):
            try:
                modal.refreshContents()
            except Exception as error:
                warnRuntime('preloadHandbooks', error)

    def modelByColumn(self, column: int):
        models = getattr(self, 'models', []) or []
        idx = int(column) - 1
        if 0 <= idx < len(models):
            return models[idx]
        return None

    def modelByEnum(self, enumValue: int):
        return self.modelByColumn(enumValue)

    def sendPromptTo(self, model, prompt: str):
        target = model if isinstance(model, AIModel) else self.modelByEnum(int(model))
        if target is None:
            raise KeyError(f"Unknown AI model: {model}")
        return target.sendPrompt(prompt)

    def setModelBusyState(self, column: int, state: bool):
        model = self.modelByColumn(column)
        if model is None:
            return
        try:
            model.busy = bool(state)
        except Exception as _swallowed:
            warnRuntime('setModelBusyState', _swallowed)
        try:
            if getattr(model, 'stop_btn', None) is not None:
                model.stopBtn.setEnabled(bool(state) and not model.isDisabled())
        except Exception as stop_error:
            warnRuntime('runtime', stop_error)
        model.refreshDisabledState()

    def setModelEnabled(self, column: int, enabled: bool, permanent: bool = True):
        model = self.modelByColumn(column)
        if model is None:
            return
        was_disabled = model.isDisabled()
        if enabled:
            model.enable(permanent=permanent)
            if permanent:
                model.preload()
        else:
            model.disable(permanent=permanent)
        self.refreshModelMenuChecks()
        if was_disabled != model.isDisabled():
            self.playModelToggleSound(model.isDisabled())
        if enabled and not model.isDisabled():
            model.dispatchNextQueuedPrompt()

    def setModelColumnVisible(self, column: int, visible: bool):
        model = self.modelByColumn(column)
        if model is None:
            return
        if hasattr(model, 'setColumnVisible'):
            model.setColumnVisible(visible)
        try:
            model.refreshDisabledState(refreshMenu=False)
        except TypeError:
            model.refreshDisabledState()
        except Exception as error:
            warnRuntime('setModelColumnVisible.refresh', error)
        try:
            self.applySplitterColumnVisibility()
        except Exception as error:
            warnRuntime('setModelColumnVisible.apply', error)
        self.refreshModelMenuChecks()
        try:
            if getattr(self, 'header_label', None) is not None:
                providerName = getattr(model, 'display_name', getattr(model, DICT_NAME, 'model'))
                state = 'shown' if visible else 'hidden'
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_COLUMN_STATE_STATUS).format(provider=providerDisplayNameLocalized(self, providerName), state=state))  # // localized
        except Exception:
            pass

    def applySplitterColumnVisibility(self):
        splitter = getattr(self, 'chatSplitter', None)
        boxes = list(getattr(self, 'modelBoxes', []) or [])
        if splitter is None or not boxes:
            return
        sizes = list(splitter.sizes() or [])
        if len(sizes) < len(boxes):
            sizes.extend([1] * (len(boxes) - len(sizes)))
        visibleIndexes = []
        for index, box in enumerate(boxes):
            model = self.modelByColumn(index + 1)
            visible = bool(model is not None and getattr(model, 'isColumnVisible', lambda: True)())
            try:
                splitter.setCollapsible(index, True)
            except Exception:
                pass
            try:
                box.setVisible(visible)
            except Exception:
                pass
            try:
                box.setMinimumWidth(0)
            except Exception:
                pass
            try:
                box.setMaximumWidth(16777215 if visible else 0)
            except Exception:
                pass
            try:
                box.updateGeometry()
            except Exception:
                pass
            sizes[index] = max(1, int(sizes[index] or 1)) if visible else 0
            if visible:
                visibleIndexes.append(index)
        if visibleIndexes and not any(size > 0 for size in sizes):
            share = max(1, int(1000 / max(1, len(visibleIndexes))))
            for index in visibleIndexes:
                sizes[index] = share
        elif visibleIndexes:
            positive = [sizes[index] for index in visibleIndexes if sizes[index] > 0]
            if not positive:
                share = max(1, int(1000 / max(1, len(visibleIndexes))))
                for index in visibleIndexes:
                    sizes[index] = share
        try:
            splitter.setSizes(sizes)
        except Exception as error:
            warnRuntime('_applySplitterColumnVisibility', error)

    def refreshModelMenuChecks(self):
        """Refresh provider enable/check marks and selected model check marks."""
        for model in getattr(self, 'models', []) or []:
            try:
                model.refreshMenuChecks()
            except Exception as _e:
                warnRuntime('refreshModelMenuChecks', _e)
        try:
            menu = getattr(self, 'menu', None)
            if menu is not None and hasattr(menu, 'refreshModelChoiceChecks'):
                menu.refreshModelChoiceChecks()
        except Exception as _e:
            warnRuntime('refreshModelChoiceChecks', _e)
    def blendHexColor(self, primary: str, secondary: str, ratio: float = 0.5, alpha: int | None = None) -> str:
        try:
            baseColor = Color.fromValue(primary)
            mixColor = Color.fromValue(secondary)
            if not baseColor.isValid():
                return Color.normalize(primary, fallback=secondary or '#000000')
            if not mixColor.isValid():
                return Color.normalize(primary, fallback='#000000')
            ratio = max(0.0, min(1.0, float(ratio or 0.0)))
            inv = 1.0 - ratio
            base = baseColor.qcolor
            mix = mixColor.qcolor
            color = QColor(
                int((base.red() * inv) + (mix.red() * ratio)),
                int((base.green() * inv) + (mix.green() * ratio)),
                int((base.blue() * inv) + (mix.blue() * ratio)),
                int((base.alpha() * inv) + (mix.alpha() * ratio)),
            )
            if alpha is not None:
                color.setAlpha(max(0, min(255, int(alpha))))
            return Color(color).toHex(includeAlpha=(color.alpha() < 255))
        except Exception:
            return Color.normalize(primary, fallback=secondary or '#000000')

    def panelBoxStyle(self, model, disabled: bool = False):
        accent = self.theme.panelColor(model.name)
        border = self.blendHexColor(accent, '#FFFFFF', 0.62 if disabled else 0.15)
        bodyText = Color.brightness(self.theme.text, 60 if disabled else 100)
        bg_top = '#FFFFFF' if not disabled else '#F2F4F8'
        bg_low = '#F7FAFF' if not disabled else '#E8ECF4'
        return (
            f"QFrame#cutiepy_provider_card{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {bg_top},stop:0.70 #FFFFFF,stop:1 {bg_low});"
            f"border:1px solid {border};border-radius:5px;color:{bodyText};}}"
            f"QFrame#cutiepy_provider_card QLabel{{background:transparent;}}"
        )

    def headerStyle(self, model, disabled: bool = False):
        color = Color.brightness(self.theme.panelColor(model.name) if not disabled else self.theme.text, 55 if disabled else 100)
        return f"color:{color};font-style:italic;padding-bottom:4px;"

    def iconButtonStyle(self, bg: str = EMPTY_STRING, fg: str = EMPTY_STRING, disabled: bool = False) -> str:
        homeScreen = getattr(self, 'homeScreen', None)
        if homeScreen is not None and hasattr(homeScreen, 'iconButtonStyle'):
            try:
                return homeScreen.iconButtonStyle(bg=bg, fg=fg, disabled=disabled)
            except Exception as error:
                warnRuntime('CutiePy.iconButtonStyle', error)
        accent = str(bg or self.theme.panelColor('chatgtp'))
        baseFg = str(fg or accent)
        if disabled:
            accent = self.blendHexColor(accent, '#FFFFFF', 0.62)
            baseFg = Color.brightness(baseFg, 60)
        return (
            f"QToolButton{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #FCFEFF,stop:1 #D9E7F8);"
            f"color:{baseFg};border:1px solid #B8C6DD;border-radius:4px;padding:0;min-width:34px;max-width:34px;min-height:34px;max-height:34px;}}"
            f"QToolButton:hover{{border:1px solid {accent};background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #CDE4FF);}}"
        )

    def applyModelControlStyles(self, model, disabled: bool = False):
        try:
            accent = self.theme.panelColor(model.name)
            inputBg = self.blendHexColor(self.theme.bg_input, self.theme.bg, 0.68 if disabled else 0.0)
            inputFg = Color.brightness(self.theme.input_text if not disabled else self.theme.text, 58 if disabled else 100)
            outputBg = self.blendHexColor(self.theme.bg_chat, self.theme.bg, 0.74 if disabled else 0.0)
            outputFg = Color.brightness(self.theme.output_text if not disabled else self.theme.text, 58 if disabled else 100)
            border = self.blendHexColor(accent, self.theme.bg, 0.7 if disabled else 0.0)
            if getattr(model, 'output', None) is not None:
                nextOutputStyle = f"background:{outputBg};color:{outputFg};border:1px solid {border};border-radius:6px;padding:8px;"
                if model.output.styleSheet() != nextOutputStyle:
                    model.output.setStyleSheet(nextOutputStyle)
            if getattr(model, 'input', None) is not None:
                nextInputStyle = f"background:{inputBg};color:{inputFg};border:1px solid {self.blendHexColor(self.theme.divider, self.theme.bg, 0.4 if disabled else 0.0)};border-radius:6px;padding:8px;"
                if model.input.styleSheet() != nextInputStyle:
                    model.input.setStyleSheet(nextInputStyle)
            button_specs = [
                (getattr(model, 'send_btn', None), self.theme.sendButtonColor(model.name), self.theme.button_text),
                (getattr(model, 'read_btn', None), getattr(self.theme, 'read_bg', '#6b4f00'), getattr(self.theme, 'read_fg', '#FFFBE6')),
                (getattr(model, 'screenshot_btn', None), Color.brightness(getattr(self.theme, 'attach', '#ee0000'), 82), self.theme.button_text),
                (getattr(model, 'attach_btn', None), getattr(self.theme, 'attach', '#ee0000'), self.theme.button_text),
                (getattr(model, 'print_btn', None), accent, self.theme.button_text),
                (getattr(model, 'thumbs_up_btn', None), Color.brightness(accent, 88), self.theme.button_text),
                (getattr(model, 'thumbs_down_btn', None), Color.brightness(accent, 62), self.theme.button_text),
                (getattr(model, 'stop_btn', None), getattr(self.theme, 'warn', '#8b0000'), self.theme.button_text),
                (getattr(model, 'auto_btn', None), getattr(self.theme, 'attach', '#444444'), self.theme.button_text),
            ]
            for button, bg, fg in button_specs:
                if button is None:
                    continue
                if isinstance(button, QToolButton):
                    nextButtonStyle = self.iconButtonStyle(bg, fg, disabled)
                    if button.styleSheet() != nextButtonStyle:
                        button.setStyleSheet(nextButtonStyle)
                    continue
                buttonBg = self.blendHexColor(bg, self.theme.bg, 0.58 if disabled else 0.0)
                buttonFg = Color.brightness(fg, 60 if disabled else 100)
                nextButtonStyle = f"background:{buttonBg};color:{buttonFg};border:none;border-radius:6px;padding:8px 12px;"
                if button.styleSheet() != nextButtonStyle:
                    button.setStyleSheet(nextButtonStyle)
            radio = getattr(model, 'auto_read_radio', None)
            if radio is not None:
                radioColor = self.blendHexColor(accent, self.theme.bg, 0.62 if disabled else 0.0)
                nextRadioStyle = f"color:{radioColor};padding:2px 0 0 2px;font-weight:600;"
                if radio.styleSheet() != nextRadioStyle:
                    radio.setStyleSheet(nextRadioStyle)
        except Exception as _swallowed:
            warnRuntime('_applyModelControlSt', _swallowed)

    def playModelToggleSound(self, disabled: bool):
        if getattr(self, 'soundPlayer', None) is None:
            return
        try:
            self.playSoundEvent(Sounds.disable if disabled else Sounds.enable)
        except Exception as error:
            print(f"[WARNING:sound] toggle sound failed: {error}", file=sys.stderr, flush=True)

    def refreshModelDisabledState(self, model_or_column):
        """Delegation stub — logic moved to AIModel.refreshDisabledState()."""
        model = (model_or_column if isinstance(model_or_column, AIModel)
                 else self.modelByColumn(int(model_or_column)))
        if model is not None:
            model.refreshDisabledState()
    def toggleModelDisabled(self, model_or_column):
        model = model_or_column if isinstance(model_or_column, AIModel) else self.modelByColumn(int(model_or_column))
        if model is None:
            return
        was_disabled = model.isDisabled()
        if hasattr(model, 'toggleInteractiveDisabled'):
            model.toggleInteractiveDisabled()
        elif model.isDisabled():
            model.enable(permanent=True)
        else:
            model.disable(permanent=True)
        self.playModelToggleSound(model.isDisabled())
        if not model.isDisabled():
            model.preload()
        try:
            if model.isDisabled():
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_DISABLED_CLICK_ENABLE_STATUS).format(provider=providerDisplayNameLocalized(self, model.name)))  # // localized
            elif was_disabled:
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_ENABLED_STATUS).format(provider=providerDisplayNameLocalized(self, model.name)))  # // localized
            else:
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_DISABLED_STATUS).format(provider=providerDisplayNameLocalized(self, model.name)))  # // localized
        except Exception as _swallowed:
            warnRuntime('toggleModelDisabled', _swallowed)
        if not model.isDisabled():
            model.dispatchNextQueuedPrompt()

    def ensureAuthErrorDialog(self):
        dialog = getattr(self, 'authError', None)
        alive = qtObjectIsAlive(dialog)
        if not alive:
            try:
                dialog = AuthError(self)
            except Exception as error:
                warnRuntime('EnsureAuthErrorDialog', error)
                dialog = None
            self.authError = dialog
        return dialog

    def handleModelAuthError(self, model, request, detail: str, auth_code: str):
        if model is None:
            return
        if hasattr(model, 'setTemporaryDisabled'):
            model.setTemporaryDisabled(True, refresh=False)
        model.refreshDisabledState()
        code_text = str(auth_code or EMPTY_STRING).strip()
        reason = f"Authentication failed for {model.displayName}."
        if code_text:
            reason += f" Code: {code_text}."
        detail_text = str(detail or EMPTY_STRING).strip()
        if detail_text:
            reason += f"\n\n{detail_text}"
        reason += "\n\nEnter a new API key to retry, or close this window to keep the model disabled until the UI resets."
        authDialog = self.ensureAuthErrorDialog()
        saved = bool(authDialog is not None and authDialog.requestKey(model, reason))
        if saved and str(getattr(model, DICT_KEY, EMPTY_STRING) or EMPTY_STRING).strip():
            model.enable(permanent=False)
            if request is not None:
                request.status = 'queued'
                request.error = EMPTY_STRING
                request.authCode = EMPTY_STRING
                request.completedAt = None
                request.startedAt = None
                model.promptQueue = [item for item in model.promptQueue if item is not request]
                model.promptQueue.insert(0, request)
                model.showPendingRequest(request)
            model.appendOutput('New API key saved. Retrying request.', color=self.theme.muted, label='Auth')
            model.dispatchNextQueuedPrompt()
            return
        model.disable(permanent=False)
        model.appendOutput(model.disabledPromptText(), color=self.theme.muted, label='Disabled')

    def bindShellEcho(self, model, request=None):
        def cmd(line: str):
            model.recordShellCommand(request, line)
        def stream(_line: str):  # stub-ok — streaming output not used on this path
            return None
        def complete(command: str, output: str):
            model.finishShellCommand(request, command, output)
        def processSetter(proc):
            if request is not None:
                request.activeProcess = proc
        cast(Any, setShellEchoCallbacks)(cmd, stream, complete, getattr(request, 'stopEvent', None), processSetter)

    @staticmethod
    def clearShellEcho(process_id=None):
        return cast(Any, _GLOBAL_SHELL_ECHO_REGISTRY).clear(process_id)

    def echoShell(self, label: str, message: str):
        text = str(message or EMPTY_STRING)
        if not text:
            return

    def changeTheme(self, index: int | None = None):
        if index is None:
            self.getThemeModal().openModal()
            return
        index = int(index)
        self.theme = Theme.generateTheme(index)
        try:
            self.settings.set("theme_index", str(index))
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            self.settings.set("theme_xml", EMPTY_STRING)
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            self.settings.set("active_theme", self.theme.name)
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            QCutiePy.instance().setStyleSheet(self.mainStylesheet())
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            self.setStyleSheet(self.mainStylesheet())
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            self.mainWindow.setStyleSheet(EMPTY_STRING)
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        try:
            if getattr(self, 'promptsPanel', None) is not None:
                self.promptsPanel.applyTheme()
                self.promptsPanel.refresh()
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        self.mainWindow.setWindowTitle(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_MAIN_WINDOW_TITLE, 'CutiePie'))  # // localized
        try:
            self.headerLabel.setText(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_STATUS_THEME_APPLIED, 'Status: {theme} theme applied.', theme=self.theme.name))  # // localized
        except Exception as _swallowed:
            warnRuntime('changeTheme', _swallowed)
        for i, model in enumerate(self.models, start=1):
            try:
                box = self.modelBoxes[i - 1]
                if box is not None and hasattr(box, 'setAssetKey'):
                    box.setAssetKey(self.theme.panelImageKey(model.name))
                if box is not None:
                    box.update()
                    box.repaint()
            except Exception as _swallowed:
                warnRuntime('changeTheme', _swallowed)
            try:
                header = self.modelHeaders[i - 1]
                header.setText(self.modelSubheaderText(model))
                header.setWordWrap(True)
                header.setStyleSheet(self.headerStyle(model, model.isDisabled() if hasattr(model, 'isDisabled') else False))
                header.update()
            except Exception as _swallowed:
                warnRuntime('runtime', _swallowed)
            try:
                model.refreshDisabledState()
                _nextOutputStyle = self.outputStyle(model)
                if model.output.styleSheet() != _nextOutputStyle:
                    model.output.setStyleSheet(_nextOutputStyle)
                viewport = model.output.viewport() if hasattr(model.output, 'viewport') else model.output
                try:
                    viewport.update()
                except Exception as _swallowed:
                    warnRuntime('runtime', _swallowed)
                try:
                    model.output.render()
                except Exception as _swallowed:
                    warnRuntime('runtime', _swallowed)
                model.output.update()
            except Exception as _swallowed:
                warnRuntime('runtime', _swallowed)
            try:
                _nextInputStyle = self.inputStyle(model)
                if model.input.styleSheet() != _nextInputStyle:
                    model.input.setStyleSheet(_nextInputStyle)
                model.input.update()
            except Exception as _swallowed:
                warnRuntime('runtime', _swallowed)
            try:
                _nextSendStyle = self.sendButtonStyle(model)
                if model.send_btn.styleSheet() != _nextSendStyle:
                    model.send_btn.setStyleSheet(_nextSendStyle)
                model.send_btn.update()
            except Exception as _swallowed:
                warnRuntime('runtime', _swallowed)
        try:
            self.applyThemeShell()
        except Exception as _swallowed:
            warnRuntime('runtime', _swallowed)
        try:
            self.mainWindow.repaint()
            self.mainWindow.update()
        except Exception as _swallowed:
            warnRuntime('runtime', _swallowed)
        try:
            self.getThemeModal().refreshSelection()
        except Exception as _swallowed:
            warnRuntime('runtime', _swallowed)

    def pruneOwnedDialogs(self):
        dialogs = []
        for item in list(getattr(self, '_ownedDialogs', []) or getattr(self, 'ownedDialogs', []) or []):
            if item is None:
                continue
            try:
                if bool(item.isVisible()):
                    dialogs.append(item)
                    continue
            except Exception:
                pass
            try:
                if int(item.result()) == 0 and not bool(item.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)):
                    dialogs.append(item)
                    continue
            except Exception:
                pass
        self._ownedDialogs = dialogs
        self.ownedDialogs = dialogs
        return dialogs

    def releaseDialogLifetime(self, dialog=None):
        try:
            dialogs = self.pruneOwnedDialogs()
        except Exception:
            dialogs = list(getattr(self, '_ownedDialogs', []) or [])
        if dialogs:
            return dialogs
        prior = getattr(self, '_dialogPreviousQuitOnLastWindowClosed', None)
        if prior is not None:
            try:
                self.setQuitOnLastWindowClosed(bool(prior))
            except Exception:
                pass
            self._dialogPreviousQuitOnLastWindowClosed = None
            self.dialogPreviousQuitOnLastWindowClosed = None
        return dialogs

    def rememberDialog(self, dialog):
        try:
            if dialog is None:
                return None
            existingDialogs = list(getattr(self, '_ownedDialogs', []) or getattr(self, 'ownedDialogs', []) or [])
            existingDialogs = [item for item in existingDialogs if item is not None and item is not dialog]
            existingDialogs.append(dialog)
            self._ownedDialogs = existingDialogs
            self.ownedDialogs = existingDialogs
            if getattr(self, '_dialogPreviousQuitOnLastWindowClosed', None) is None:
                try:
                    priorQuit = bool(self.quitOnLastWindowClosed())
                except Exception:
                    priorQuit = True
                self._dialogPreviousQuitOnLastWindowClosed = priorQuit
                self.dialogPreviousQuitOnLastWindowClosed = priorQuit
            try:
                self.setQuitOnLastWindowClosed(False)
            except Exception:
                pass
            try:
                preferredDeleteOnClose = bool(getattr(dialog, '_deleteOnClosePreferred', True))
                dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, preferredDeleteOnClose)
            except Exception:
                pass
            try:
                dialog.destroyed.connect(lambda *_: self.releaseDialogLifetime(dialog))
            except Exception:
                pass
            try:
                dialog.finished.connect(lambda *_: self.releaseDialogLifetime(dialog))
            except Exception:
                pass
        except Exception as error:
            warnRuntime('dialog', error)
        return dialog

    def executeDialogBlocking(self, dialog):
        if dialog is None:
            return 0
        try:
            self.lastProcessLoop = __import__('time').time()
            DebuggerBridge.get().touchProcessLoop('EXEC_DIALOG')
            DebuggerBridge.get().beat('INIT', type(dialog).__name__)
        except Exception:
            pass
        self.rememberDialog(dialog)
        try:
            try:
                self.forceShowMainWindow()
            except Exception:
                pass
            result = dialog.exec()
            return result
        finally:
            try:
                self.releaseDialogLifetime(dialog)
            except Exception:
                pass
            try:
                self.forceShowMainWindow()
            except Exception:
                pass

    def showDialogNonBlocking(self, dialog):
        try:
            self.lastProcessLoop = __import__('time').time()
            DebuggerBridge.get().touchProcessLoop('SHOWDIALOG')
            DebuggerBridge.get().beat('INIT', type(dialog).__name__)
        except Exception:
            pass
        self.rememberDialog(dialog)
        def openLater():
            try:
                if bool(getattr(self, '_shutdownStarted', False)):
                    return
                try:
                    self.forceShowMainWindow()
                except Exception:
                    pass
                try:
                    if hasattr(dialog, 'show') and not bool(getattr(dialog, 'isModal', lambda: False)()):
                        dialog.show()
                    else:
                        dialog.open()
                except Exception:
                    dialog.open()
                try:
                    if hasattr(dialog, 'showNormal') and bool(getattr(dialog, 'isMinimized', lambda: False)()):
                        dialog.showNormal()
                except Exception:
                    pass
                try:
                    dialog.raise_()
                    dialog.activateWindow()
                except Exception:
                    pass
            except Exception as error:
                warnRuntime('showDialog', error)
        try:
            QTimer.singleShot(0, openLater)
        except Exception:
            openLater()
        return dialog


    def openSpeechSettings(self):
        return self.openDialog(SpeechSettingsDialog(self))
    def openSoundSettings(self):
        dialog = DialogBase(self, modal=True, defaultW=760, defaultH=560, deleteOnClose=True)
        dialog.setWindowTitle(localizationLabelText(self, CutiePyLocalizationLabelsEnum.SOUND_SETTINGS_TITLE))
        outer = dialog.createRootLayout((18, 16, 18, 16), 12)

        active = self.soundScheme.getActive()
        choices = list(self.soundScheme.availableSoundFiles())
        title = QLabel(localizationLabelText(self, CutiePyLocalizationLabelsEnum.SOUND_SETTINGS_SUBTITLE))
        title.setWordWrap(True)
        title.setStyleSheet(f"color:{self.theme.muted};font-size:13px;padding:0 0 6px 0;")
        outer.addWidget(title)

        enabledCheck = QCheckBox(localizationLabelText(self, CutiePyLocalizationLabelsEnum.ENABLE_SOUNDS))
        enabledCheck.setChecked(active.isEnabled())
        outer.addWidget(enabledCheck)

        volumeRow = QHBoxLayout()
        volumeRow.setSpacing(8)
        volumeLabel = QLabel(localizationInputText(self, CutiePyLocalizationInputsEnum.VOLUME_LABEL))
        volumeSpin = QSpinBox()
        volumeSpin.setRange(0, 100)
        volumeSpin.setSuffix('%')
        volumeSpin.setValue(active.volumePercent)
        testPopup = QPushButton(localizationLabelText(self, CutiePyLocalizationLabelsEnum.TEST_POPUP))
        testPopup.clicked.connect(lambda _=False: self.soundPlayer.play(self.sounds.popup))
        volumeRow.addWidget(volumeLabel)
        volumeRow.addWidget(volumeSpin)
        volumeRow.addStretch(1)
        volumeRow.addWidget(testPopup)
        outer.addLayout(volumeRow)

        gridBox = QGroupBox(localizationLabelText(self, CutiePyLocalizationLabelsEnum.EVENT_SOUNDS))
        grid = QGridLayout(gridBox)
        grid.setContentsMargins(12, 16, 12, 12)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        combos = {}
        grid.addWidget(QLabel(localizationLabelText(self, CutiePyLocalizationLabelsEnum.EVENT)), 0, 0)
        grid.addWidget(QLabel(localizationLabelText(self, CutiePyLocalizationLabelsEnum.SOUND_FILE)), 0, 1)
        grid.addWidget(QLabel(localizationButtonText(self, CutiePyLocalizationButtonsEnum.TEST)), 0, 2)
        for row, eventName in enumerate(self.sounds.all(), start=1):
            label = QLabel(self.sounds.displayName(eventName))
            combo = QComboBox()
            combo.setEditable(False)
            if not choices:
                combo.addItem(EMPTY_STRING)
            else:
                combo.addItems(choices)
            currentValue = active.soundFor(eventName)
            index = combo.findText(currentValue)
            if index >= 0:
                combo.setCurrentIndex(index)
            testButton = QPushButton('▶')
            testButton.setFixedWidth(42)
            testButton.clicked.connect(lambda _=False, c=combo, e=eventName: self.soundPlayer.play(str(c.currentText() or e)))
            grid.addWidget(label, row, 0)
            grid.addWidget(combo, row, 1)
            grid.addWidget(testButton, row, 2)
            combos[eventName] = combo
        outer.addWidget(gridBox, 1)

        statusLabel = QLabel(EMPTY_STRING)
        statusLabel.setWordWrap(True)
        statusLabel.setStyleSheet(f"color:{self.theme.muted};")
        if not HAS_QTMULTIMEDIA:
            statusLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.QTMULTIMEDIA_UNAVAILABLE))  # // localized
        outer.addWidget(statusLabel)

        buttons = dialog.createDialogButtons()
        outer.addWidget(buttons)

        def saveSoundSettings():
            try:
                self.soundScheme.setEnabled(enabledCheck.isChecked())
                self.soundScheme.setVolumePercent(int(volumeSpin.value()))
                for eventName, combo in combos.items():
                    self.soundScheme.setEventSound(eventName, combo.currentText())
                self.soundPlayer.clearCache()
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.STATUS_SOUND_SETTINGS_SAVED))  # // localized
                dialog.accept()
            except Exception as e:
                statusLabel.setText(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_SAVE_FAILED, 'Save failed: {error}', error=e))  # // localized

        buttons.accepted.connect(saveSoundSettings)
        buttons.rejected.connect(dialog.reject)
        self.showDialogNonBlocking(dialog)

    def openTheme(self):
        self.changeTheme()

    @staticmethod
    def looksInternalDiagnosticMessage(label: str = EMPTY_STRING, message: str = EMPTY_STRING) -> bool:
        label_text = str(label or EMPTY_STRING).strip().lower()
        value = str(message or EMPTY_STRING).lstrip()
        if label_text in {'trace', 'debug', 'webengine', 'heartbeat', 'child', 'child-output'}:
            return True
        prefixes = ('[TRACE:', '[DEBUG:', '[WEBENGINE:', '[HEARTBEAT', '[child:', '[WARN:child-output]', '[TRACE:application-lifecycle]', '[TRACE:qt-phase]')
        return value.startswith(prefixes)

    def columnMessage(self, column: int, color: str, label: str, message: str):
        if self.looksInternalDiagnosticMessage(label, message):
            try:
                _cutiePyDirectLogLine(f'[TRACE:chat-output-filter] suppressed diagnostic label={label!r} chars={len(str(message or EMPTY_STRING))}', 'trace.log')
            except Exception:
                pass
            return
        model = self.modelByColumn(column)
        if model is None or model.output is None:
            try:
                traceChatFlow('column-message-missing-target', model, None, column=column, label=str(label or EMPTY_STRING), chars=len(str(message or EMPTY_STRING)), model_is_none=int(model is None), output_is_none=int(bool(model is not None and getattr(model, 'output', None) is None)))
            except Exception:
                pass
            return
        try:
            traceChatFlow('column-message-enter', model, None, column=column, label=str(label or EMPTY_STRING), chars=len(str(message or EMPTY_STRING)), output_type=type(getattr(model, 'output', None)).__name__)
        except Exception:
            pass
        lower_label = str(label or EMPTY_STRING).strip().lower()
        if lower_label == "shell":
            accent = str(getattr(self.theme, "shell_cmd_bg", color or self.theme.accent))
        elif lower_label == "shell output":
            accent = str(getattr(self.theme, "shell_output_bg", color or self.theme.accent))
        elif lower_label in ("warn", "warning", "error", "auth"):
            accent = self.warnColor()
        else:
            accent = str(color or self.theme.accent)
        try:
            if hasattr(model.output, 'appendMessage'):
                model.output.appendMessage(label, message, accent)
                try:
                    traceChatFlow('column-message-appended', model, None, column=column, label=str(label or EMPTY_STRING), entries=len(getattr(model.output, 'entries', []) or []))
                except Exception:
                    pass
            else:
                safe_label = html.escape(str(label or EMPTY_STRING))
                safe_message = html.escape(str(message or EMPTY_STRING)).replace("\n", "<br>")
                block = (
                    f'<div style="margin:0 0 12px 0;">'
                    f'<span style="display:inline-block;background:{html.escape(accent)};color:#FFFBE6;padding:3px 8px;border-radius:10px;font-weight:700;">{safe_label}</span>'
                    f'<div style="margin-top:6px;white-space:normal;">{safe_message}</div>'
                    f'</div>'
                )
                model.output.append(block)
                model.output.verticalScrollBar().setValue(model.output.verticalScrollBar().maximum())
        except Exception:
            plain = f"[{label}] {message}"
            prior = model.output.toPlainText().rstrip()
            model.output.setPlainText((f"{prior}\n\n{plain}".strip() if prior else plain))
        try:
            soundName = EMPTY_STRING
            providerLabel = str(getattr(model, 'display_name', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            if lower_label in ('shell', 'shell output'):
                soundName = self.sounds.shell
            elif lower_label in ('warn', 'warning', 'error', 'auth'):
                soundName = self.sounds.error
            elif providerLabel and lower_label == providerLabel:
                soundName = normalizeProviderName(getattr(model, DICT_NAME, EMPTY_STRING))
            if soundName and getattr(self, 'soundPlayer', None) is not None:
                self.soundPlayer.play(soundName)
        except Exception as _swallowed:
            warnRuntime('columnMessage', _swallowed)

    def addPendingMessage(self, column: int, message_id: str, color: str, label: str, message: str):
        model = self.modelByColumn(column)
        if model is None or model.output is None:
            return
        if hasattr(model.output, 'appendMessage'):
            model.output.appendMessage(label, message, color, message_id=message_id, pending=True)
        else:
            self.columnMessage(column, color, label, message)

    def removePendingMessage(self, column: int, message_id: str):
        model = self.modelByColumn(column)
        if model is None or model.output is None:
            return
        if hasattr(model.output, 'removeMessage'):
            model.output.removeMessage(message_id)

    def providerMenuItems(self):
        """Canonical provider menu source. Keep this in CutiePie so lifecycle/menu code
        calls one stable implementation instead of bouncing through late patch wrappers."""
        return [
            ("gpt", "⚡ ChatGPT", 1),
            ("gemini", "✨ Gemini", 2),
            ("claude", "🔶 Claude", 3),
            ("ollama", "🦙 Ollama", 4),
            ("azure", "⊞ Azure OpenAI", 5),
        ]

    def activeModelChoice(self, providerKey: str) -> str:
        try:
            return self.selectedModelApiString(providerKey)
        except Exception:
            lookup = {CutiePyDictKey.GPT: self.settings.get("gpt_model_choice", GPT_MODEL),
                CutiePyDictKey.GEMINI: self.settings.get("gem_model_choice", GEMINI_MODEL),
                CutiePyDictKey.CLAUDE: self.settings.get("claude_model_choice", CLAUDE_MODEL),
                CutiePyDictKey.OLLAMA: self.settings.get("ollama_model_choice", ollamaModelName(self)),
                CutiePyDictKey.AZURE: self.settings.get("azure_openai_deployment", self.settings.get("azure_deployment_name", self.settings.get("azure_model_choice", globals().get("AZURE_OPENAI_DEPLOYMENT", EMPTY_STRING)))),}
            return lookup.get((providerKey or EMPTY_STRING).lower(), EMPTY_STRING)

    def flagshipModel(self, providerKey: str) -> str:
        rows = dbLoadModelsAsTuples(providerKey)
        for _label, api, isDefault in rows:
            if isDefault:
                return api
        return rows[0][1] if rows else EMPTY_STRING

    def applyProviderModelSelection(self, providerKey: str, apiString: str):
        providerKey = normalizeProviderKeyForSelection(providerKey)
        modelLookup = {
            CutiePyDictKey.GPT: getattr(self, 'chatgptModel', self.models[0] if len(getattr(self, 'models', []) or []) > 0 else None),
            CutiePyDictKey.GEMINI: getattr(self, 'geminiModel', self.models[1] if len(getattr(self, 'models', []) or []) > 1 else None),
            CutiePyDictKey.CLAUDE: getattr(self, 'claudeModel', self.models[2] if len(getattr(self, 'models', []) or []) > 2 else None),
            CutiePyDictKey.OLLAMA: getattr(self, 'ollamaModel', self.models[3] if len(getattr(self, 'models', []) or []) > 3 else None),
            CutiePyDictKey.AZURE: getattr(self, 'azureModel', self.models[4] if len(getattr(self, 'models', []) or []) > 4 else None),
        }
        model = modelLookup.get(providerKey)
        if model is None:
            return
        labelLookup = {api: label for label, api, _ in dbLoadModelsAsTuples(providerKey)}
        settingLookup = {
            CutiePyDictKey.GPT: 'gpt_model_choice',
            CutiePyDictKey.GEMINI: 'gem_model_choice',
            CutiePyDictKey.CLAUDE: 'claude_model_choice',
            CutiePyDictKey.OLLAMA: 'ollama_model_choice',
            CutiePyDictKey.AZURE: 'azure_model_choice',
        }
        settingKey = settingLookup.get(providerKey)
        apiValue = str(apiString or EMPTY_STRING).strip()
        if settingKey and apiValue:
            try:
                self.settings.set(settingKey, apiValue)
                if providerKey == CutiePyDictKey.AZURE:
                    self.settings.set('azure_openai_deployment', apiValue)
                    self.settings.set('azure_deployment_name', apiValue)
            except Exception as _swallowed:
                warnRuntime('_applyProviderModelSelection.settings', _swallowed)
        if providerKey == CutiePyDictKey.OLLAMA and apiValue:
            try:
                globals()['OLLAMA_MODEL'] = apiValue
                globals()['OLLAMA_HOST'] = str(self.settings.get('ollama_host', ollamaBaseUrl(self)) or ollamaBaseUrl(self))
            except Exception as _swallowed:
                warnRuntime('_applyProviderModelSelection.ollamaGlobals', _swallowed)
        elif settingKey:
            try:
                reloadRuntimeGlobals()
            except Exception as _swallowed:
                warnRuntime('_applyProviderModelSelection.reloadRuntimeGlobals', _swallowed)
        previousVisible = bool(getattr(model, 'isColumnVisible', lambda: True)())
        previousEnabled = not bool(getattr(model, 'isConfiguredDisabled', lambda: False)())
        model.displayName = labelLookup.get(apiValue, apiValue or model.displayName)
        try:
            model.setConfiguredEnabled(True)
            model.setTemporaryDisabled(False, refresh=False)
            model.setColumnVisible(True)
        except Exception as _swallowed:
            warnRuntime('_applyProviderModelSelection.state', _swallowed)

        def minimalSelectionPass():
            try:
                self.touchHeartbeat('MODEL_SELECT_APPLY')
            except Exception:
                pass
            try:
                self.startupRefreshInProgress = True
                try:
                    index = self.models.index(model)
                except Exception:
                    index = -1
                if index >= 0:
                    try:
                        box = self.modelBoxes[index]
                        if box is not None:
                            box.setVisible(True)
                            box.setTitle(model.panelTitleText() if hasattr(model, 'panelTitleText') else model.displayName)
                    except Exception as _swallowed:
                        warnRuntime('_applyProviderModelSelection.box', _swallowed)
                    try:
                        header = self.modelHeaders[index]
                        if header is not None:
                            header.setText(self.modelSubheaderText(model))
                    except Exception as _swallowed:
                        warnRuntime('_applyProviderModelSelection.headerLabel', _swallowed)
                try:
                    self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.PROVIDER_MODEL_SET_STATUS).format(provider=providerDisplayNameLocalized(self, providerKey), model=apiValue))  # // localized
                except Exception as _swallowed:
                    warnRuntime('_applyProviderModelSelection.header', _swallowed)
                if (not previousVisible) or (not previousEnabled):
                    QTimer.singleShot(0, self.resetSplit)
            except Exception as _swallowed:
                warnRuntime('_applyProviderModelSelection.minimal', _swallowed)
            finally:
                self.startupRefreshInProgress = False
            QTimer.singleShot(120, deferredSelectionFinish)

        def deferredSelectionFinish():
            try:
                self.startupRefreshInProgress = True
                model.refreshDisabledState(renderOutput=False, applyControlStyles=False, refreshMenu=False)
                QTimer.singleShot(0, self.refreshModelMenuChecks)
                QTimer.singleShot(20, self.refreshChatModelAvailability)
                QTimer.singleShot(40, lambda m=model: m.refreshDisabledState(renderOutput=False, applyControlStyles=True, refreshMenu=False))
            except Exception as _swallowed:
                warnRuntime('_applyProviderModelSelection.finish', _swallowed)
            finally:
                self.startupRefreshInProgress = False

        QTimer.singleShot(120, minimalSelectionPass)

    def setProviderModel(self, providerKey: str, apiString: str):
        providerKey = normalizeProviderKeyForSelection(providerKey)
        apiValue = str(apiString or EMPTY_STRING).strip()
        settingLookup = {
            CutiePyDictKey.GPT: 'gpt_model_choice',
            CutiePyDictKey.GEMINI: 'gem_model_choice',
            CutiePyDictKey.CLAUDE: 'claude_model_choice',
            CutiePyDictKey.OLLAMA: 'ollama_model_choice',
            CutiePyDictKey.AZURE: 'azure_model_choice',
                    }
        settingKey = settingLookup.get(providerKey)
        if not settingKey or not apiValue:
            return
        self.settings.set(settingKey, apiValue)
        if providerKey == CutiePyDictKey.AZURE:
            try:
                self.settings.set('azure_openai_deployment', apiValue)
                self.settings.set('azure_deployment_name', apiValue)
            except Exception as _swallowed:
                warnRuntime('_setProviderModel.azureSettings', _swallowed)
        if providerKey == CutiePyDictKey.OLLAMA:
            try:
                globals()['OLLAMA_MODEL'] = apiValue
                globals()['OLLAMA_HOST'] = str(self.settings.get('ollama_host', ollamaBaseUrl(self)) or ollamaBaseUrl(self))
            except Exception as _swallowed:
                warnRuntime('_setProviderModel.ollamaGlobals', _swallowed)
            try:
                saveRuntimeSettingsFile({CutiePyDictKey.SETTINGS: dict(runtimeSettingsValues() | {
                    CutiePyDictKey.OLLAMA_MODEL_CHOICE: apiValue,
                    CutiePyDictKey.OLLAMA_HOST: str(self.settings.get('ollama_host', ollamaBaseUrl(self)) or ollamaBaseUrl(self)),
                })})
            except Exception as _swallowed:
                warnRuntime('_setProviderModel.ollamaSettings', _swallowed)
        else:
            reloadRuntimeGlobals()
        try:
            self.touchHeartbeat('MODEL_SELECT')
        except Exception:
            pass
        # Defer any visible UI churn until after the menu action has returned.
        QTimer.singleShot(0, lambda p=providerKey, a=apiValue: self.applyProviderModelSelection(p, a))
        QTimer.singleShot(30, self.refreshChatModelAvailability)

    def providerModelRows(self, providerKey: str) -> list[tuple[str, str, bool]]:
        providerKey = normalizeProviderKeyForSelection(providerKey)
        try:
            if providerKey == CutiePyDictKey.AZURE:
                rows = []
                for row in list(getattr(self, 'azureDeploymentCache', []) or []):
                    name = str((row or {}).get('name', EMPTY_STRING) or EMPTY_STRING).strip()
                    if name:
                        model_name = str((row or {}).get('model', EMPTY_STRING) or name).strip()
                        rows.append((f'{name}  [{model_name}]' if model_name and model_name != name else name, name, False))
                current = self.activeModelChoice(providerKey)
                if current and not any(api == current for _label, api, _default in rows):
                    rows.insert(0, (current, current, True))
                return rows
            if providerKey == CutiePyDictKey.OLLAMA:
                names = list(ollamaListInstalledModels(self, allowNetwork=False) or [])
                current = self.activeModelChoice(providerKey)
                if current and current not in names:
                    names.insert(0, current)
                return [(name, name, name == current) for name in names if str(name or EMPTY_STRING).strip()]
            return list(dbLoadModelsAsTuples(providerKey) or [])
        except Exception as error:
            warnRuntime('providerModelRows', error)
            return []

    def chatModelSelectionProblem(self, model_or_provider) -> str:
        try:
            provider = normalizeProviderName(str(getattr(model_or_provider, 'name', model_or_provider) or EMPTY_STRING))
            provider = normalizeProviderKeyForSelection(provider)
            current = str(self.activeModelChoice(provider) or EMPTY_STRING).strip()
            if not current:
                return 'To use this chat feature, please select a model.'
            if provider == CutiePyDictKey.AZURE:
                fetched = bool(getattr(self, 'azureDeploymentFetched', False))
                rows = list(getattr(self, 'azureDeploymentCache', []) or [])
                if fetched and rows:
                    names = {str((row or {}).get('name', EMPTY_STRING) or EMPTY_STRING).strip() for row in rows}
                    if current not in names:
                        return 'To use this chat feature, please select a model.'
            return EMPTY_STRING
        except Exception as error:
            warnRuntime('chatModelSelectionProblem', error)
            return EMPTY_STRING

    def ensureModelSelectionMessage(self, model, reason: str):
        try:
            output = getattr(model, 'output', None)
            if output is not None and hasattr(output, 'appendMessage'):
                provider = normalizeProviderName(str(getattr(model, 'name', 'model') or 'model'))
                output.appendMessage('Select model', str(reason or 'To use this chat feature, please select a model.'), color=str(getattr(self.theme, 'muted', '#777777')), message_id=f'select-model-{provider}', pending=False)
        except Exception as error:
            warnRuntime('ensureModelSelectionMessage', error)

    def refreshChatModelAvailability(self):
        try:
            for model in list(getattr(self, 'models', []) or []):
                reason = self.chatModelSelectionProblem(model)
                if reason:
                    self.ensureModelSelectionMessage(model, reason)
                for attr in ('input', 'inputBox', 'entry'):
                    widget = getattr(model, attr, None)
                    if widget is not None and hasattr(widget, 'setEnabled'):
                        try:
                            widget.setEnabled(not bool(reason))
                        except Exception:
                            pass
                button = getattr(model, 'send_btn', None) or getattr(model, 'sendButton', None)
                if button is not None:
                    try:
                        button.setEnabled(True)
                        button.setToolTip(str(reason or 'Send message'))
                    except Exception:
                        pass
        except Exception as error:
            warnRuntime('refreshChatModelAvailability', error)

    def openModelSelectionDialog(self, provider: str = EMPTY_STRING, reason: str = EMPTY_STRING):
        try:
            return self.openDialog(ModelSelectionDialog(self, providerFocus=provider, reason=reason))
        except Exception as error:
            warnRuntime('openModelSelectionDialog', error)
            return None

    def modelSubheaderText(self, model):
        userName = self.user.displayName() if hasattr(self.user, "displayName") else str(self.user or "Me")
        userName = str(userName or "Me").strip() or "Me"
        providerName = providerDisplayNameLocalized(self, getattr(model, DICT_NAME, getattr(model, 'display_name', EMPTY_STRING)))
        return localizationTokenText(self, CutiePyLocalizationTokenEnum.MODEL_SUBHEADER).format(provider=providerName, user=userName)  # // localized

    def disableProviderPanel(self, enumValue: int):
        self.setModelColumnVisible(enumValue, False)

    def resetSplit(self):
        try:
            visible = [box for box in self.modelBoxes if box is not None and box.isVisible()]
            splitter = getattr(self, 'chatSplitter', None)
            if splitter is not None:
                sizes = []
                for box in self.modelBoxes:
                    try:
                        sizes.append(1 if box is not None and box.isVisible() else 0)
                    except Exception:
                        sizes.append(0)
                if any(sizes):
                    splitter.setSizes(sizes)
            if visible:
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.STATUS_LAYOUT_RESET))  # // localized
            else:
                self.headerLabel.setText(localizationTokenText(self, CutiePyLocalizationTokenEnum.STATUS_ALL_MODEL_COLUMNS_HIDDEN))  # // localized
        except Exception as _swallowed:
            warnRuntime('resetSplit', _swallowed)

    def firstVisibleModel(self):
        for i, box in enumerate(getattr(self, 'modelBoxes', []) or []):
            try:
                if box is not None and box.isVisible():
                    return self.models[i]
            except Exception as _swallowed:
                warnRuntime('firstVisibleModel', _swallowed)
        return self.models[0] if getattr(self, 'models', None) else None

    def attachmentService(self):
        service = getattr(self, '_attachmentDeliveryService', None)
        if service is None:
            service = AttachmentDeliveryService(self)
            self.attachmentDeliveryService = service
        return service

    def openHandbookModal(self):
        try:
            self.preloadHandbooks(force=True)
        except TypeError:
            self.preloadHandbooks()
        existing = getattr(self, 'handbookModal', None)
        if existing is not None:
            try:
                existing.refreshContents()
                existing.raise_()
                existing.activateWindow()
                return existing
            except Exception:
                self.handbookModal = None
        self.handbookModal = HandbookModal(self, parent=self.mainWindow)
        return self.openDialog(self.handbookModal)

    def openPdfFile(self, filePath: str, title: str = EMPTY_STRING):
        viewer = PdfViewerDialog(self, filePath=filePath, title=title or f'PDF — {Path(filePath).name}')
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()
        self.pdfViewers.append(viewer)
        return viewer

    def openPdfBytes(self, pdfBytes: bytes, filename: str = 'document.pdf', source: str = EMPTY_STRING):
        label = filename or 'document.pdf'
        prefix = f'{source} — ' if source else EMPTY_STRING
        viewer = PdfViewerDialog(self, pdfBytes=pdfBytes, title=f'{prefix}PDF — {label}')
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()
        self.pdfViewers.append(viewer)
        return viewer

    def saveGeneratedFile(self, filename: str, data: bytes):
        suggested = filename or 'output.bin'
        target, _ = QFileDialog.getSaveFileName(self.mainWindow, 'Save Generated File', suggested, 'All Files (*.*)')
        if not target:
            return False
        Path(target).write_bytes(data or b'')
        try:
            self.statusBar().showMessage(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_SAVED_FILE_TO, 'Saved file to {target}', target=target), 4000)  # // localized
        except Exception as _swallowed:
            warnRuntime('saveGeneratedFile', _swallowed)
        return True

    def handleModelFiles(self, model, files):
        sourceName = model.displayName if model else EMPTY_STRING
        return self.attachmentService().deliverAttachments(files, source=sourceName)

    def deliverModelFiles(self, column: int, files):
        model = self.modelByColumn(column)
        return self.handleModelFiles(model, files)

    def openPrintDialog(self):
        if getattr(self, 'printer', None) is None:
            return
        self.printer.openPrintDialog()

    def clickAutoPromptButton(self, providerName: str):
        """Delegation stub -> AutoPrompt.clickButton()."""
        self.autoPrompt.clickButton(providerName)
    def openFile(self):
        return self.openFileForModel(None)

    def openFileForModel(self, model=None):
        targetModel = model if model is not None and getattr(model, 'input', None) is not None else self.firstVisibleModel()
        if targetModel is None:
            return
        try:
            chosen = Attachment.choose_files(self.mainWindow, HERE, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OPEN_FILE_TITLE, 'Open File')) if Attachment is not None and hasattr(Attachment, 'choose_files') else []  # // localized
            paths = [str(getattr(item, 'path', EMPTY_STRING) or EMPTY_STRING) for item in chosen]
        except Exception as chooser_error:
            warnRuntime('attachment.choose_files', chooser_error)
            paths, _ = QFileDialog.getOpenFileNames(
                self.mainWindow,
                "Open File",
                str(HERE),
                "Supported Files (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.pdf *.txt *.md *.py *.php *.js *.ts *.html *.htm *.css *.json *.xml *.csv *.ini *.conf *.yaml *.yml *.sql *.log);;All Files (*.*)"
            )
        if not paths:
            return
        attachments = []
        failures = []
        for pp in paths:
            try:
                for item in readFileForApi(pp):
                    if isinstance(item, dict):
                        item.setdefault('path', str(pp))
                        try:
                            item.setdefault('size', int(Path(pp).stat().st_size))
                        except Exception:
                            pass
                    attachments.append(item)
            except Exception as e:
                failures.append((pp, e))
        if not attachments and failures:
            first_path, first_error = failures[0]
            QMessageBox.warning(self.mainWindow, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OPEN_FILE_TITLE, 'Open File'), localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_OPEN_FILE, 'Could not open:\n{path}\n\n{error}', path=first_path, error=first_error))  # // localized
            return
        added = targetModel.queueAttachments(attachments) if hasattr(targetModel, 'queueAttachments') else attachments
        names = ", ".join(_cutiePyAttachmentName(item) for item in added)
        if hasattr(targetModel, 'refreshAttachmentCombo'):
            targetModel.refreshAttachmentCombo()
        if names and getattr(self, 'headerLabel', None) is not None:
            self.headerLabel.setText(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_STATUS_ATTACHED_FOR_MODEL, 'Status: Attached for {model}: {names}', model=targetModel.displayName, names=names))  # // localized
        print(f'[TRACE:attachment] queued model={getattr(targetModel, "name", "")} count={len(added)} names={names}', flush=True)
        for bad_path, bad_error in failures:
            warnRuntime('attachment', f"{bad_path}: {bad_error}")


    def openScreenshotForModel(self, model=None):
        """Capture the screen, save it under screenshots/, then queue it as an attachment.

        This intentionally mirrors openFileForModel instead of calling sendPrompt
        directly.  The screenshot button is an attachment producer: it writes a
        forensic PNG first, runs the same readFileForApi normalization used by
        normal file attachments, refreshes the attachment combo, and lets the
        normal Send button transmit the queued screenshot with or without prompt
        text.
        """
        targetModel = model if model is not None and getattr(model, 'input', None) is not None else self.firstVisibleModel()
        if targetModel is None:
            return None
        try:
            targetWidget = getattr(self, 'mainWindow', None) or self.activeWindow()
        except Exception:
            targetWidget = getattr(self, 'mainWindow', None)
        saved_path = EMPTY_STRING
        try:
            saved_path = self.saveCutiePieScreenshot(widget=targetWidget, prefix='screen_capture', wholeDesktop=True)
        except Exception as error:
            warnRuntime('screenshot.save-for-attachment', error)
            saved_path = EMPTY_STRING
        if not saved_path:
            QMessageBox.warning(self.mainWindow, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SEND_SCREENSHOT_TITLE, 'Screen Capture'), localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SCREENSHOT_CAPTURE_FAILED, 'Could not capture a screenshot right now.'))  # // localized
            print(f'[WARN:screenshot] capture failed model={getattr(targetModel, "name", "")}', file=sys.stderr, flush=True)
            return None
        attachments = []
        try:
            for item in readFileForApi(saved_path):
                if isinstance(item, dict):
                    item.setdefault('path', str(saved_path))
                    item.setdefault('source', 'screenshot-button')
                    item.setdefault('kind', 'image')
                    item.setdefault(CutiePyDictKey.KIND, 'image')
                    item.setdefault('name', Path(saved_path).name)
                    item.setdefault(DICT_NAME, Path(saved_path).name)
                    try:
                        item.setdefault('size', int(Path(saved_path).stat().st_size))
                    except Exception:
                        pass
                attachments.append(item)
        except Exception as error:
            warnRuntime('screenshot.readFileForApi', error)
            raw = b''
            try:
                raw = Path(saved_path).read_bytes()
            except Exception as read_error:
                warnRuntime('screenshot.read-saved-file', read_error)
            if raw:
                encoded = base64.standard_b64encode(raw).decode('ascii')
                attachments.append({
                    'kind': 'image',
                    CutiePyDictKey.KIND: 'image',
                    'name': Path(saved_path).name,
                    DICT_NAME: Path(saved_path).name,
                    'mime': 'image/png',
                    CutiePyDictKey.MIME: 'image/png',
                    'data': encoded,
                    CutiePyDictKey.DATA: encoded,
                    'path': str(saved_path),
                    'size': len(raw),
                    'source': 'screenshot-button',
                })
        if not attachments:
            QMessageBox.warning(self.mainWindow, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SEND_SCREENSHOT_TITLE, 'Screen Capture'), localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SCREENSHOT_CAPTURE_FAILED, 'Could not capture a screenshot right now.'))  # // localized
            print(f'[WARN:screenshot] no attachment payload model={getattr(targetModel, "name", "")} path={saved_path}', file=sys.stderr, flush=True)
            return None
        added = targetModel.queueAttachments(attachments) if hasattr(targetModel, 'queueAttachments') else attachments
        names = ', '.join(_cutiePyAttachmentName(item) for item in added)
        if hasattr(targetModel, 'refreshAttachmentCombo'):
            targetModel.refreshAttachmentCombo()
        if getattr(self, 'headerLabel', None) is not None:
            self.headerLabel.setText(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_STATUS_SCREENSHOT_QUEUED_FOR_MODEL, 'Status: Screenshot queued for {model}: {names}', model=targetModel.displayName, names=names))  # // localized
        print(f'[TRACE:screenshot] saved={saved_path} queued model={getattr(targetModel, "name", "")} count={len(added)} names={names}', flush=True)
        return added


    def setPreference(self, prefEnum, pref=None, value=None):
        key = str(pref if pref is not None else prefEnum)
        if value is None:
            value = EMPTY_STRING
        self.settings.set(key, str(value))
        if key == 'language':
            self.setLanguage(self.stringToLanguage(value))
        elif key in ('user_name', 'user_email', 'openai_api_key', 'gemini_api_key', 'anthropic_api_key', 'azure_openai_api_key', 'azure_openai_endpoint', 'azure_openai_deployment', 'azure_model_choice'):
            if key == 'user_name':
                self.user.name = str(value)
            elif key == 'user_email':
                self.user.email = str(value)
            elif key == 'openai_api_key':
                self.user.openAiApiKey = str(value)
            elif key == 'gemini_api_key':
                self.user.geminiApiKey = str(value)
            elif key == 'anthropic_api_key':
                self.user.anthropicApiKey = str(value)
            try:
                self.user.save(self.settings)
            except Exception as _swallowed:
                warnRuntime('setPreference', _swallowed)
            try:
                refreshRuntimeSettings()
                self.initLoadKeysPhase(force=True, source='setPreference')
            except Exception as _swallowed:
                warnRuntime('setPreference', _swallowed)
        else:
            try:
                refreshRuntimeSettings()
            except Exception as _swallowed:
                warnRuntime('setPreference', _swallowed)
        return True

    def parsePreferencesXml(self, xmlText: str) -> dict:
        root = ET.fromstring(str(xmlText or EMPTY_STRING))
        data = {CutiePyDictKey.SETTINGS: {},
            CutiePyDictKey.PROMPTS: [],
            CutiePyDictKey.PROMPT_HISTORY: [],
            CutiePyDictKey.PROMPT_MACROS: [],}
        if root.get('language'):
            data['language'] = root.get('language')
        settingsNode = root.find('settings')
        if settingsNode is not None:
            for node in settingsNode.findall('setting'):
                key = str(node.get(DICT_KEY, EMPTY_STRING) or EMPTY_STRING).strip()
                if not key:
                    continue
                raw = str(node.text or EMPTY_STRING)
                try:
                    value = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
                except Exception:
                    value = raw
                data['settings'][key] = value
        runtimeNode = root.find('runtime')
        if runtimeNode is not None:
            for child in list(runtimeNode):
                key = str(child.tag or EMPTY_STRING).strip()
                if not key:
                    continue
                raw = str(child.text or EMPTY_STRING)
                try:
                    value = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
                except Exception:
                    value = raw
                data['settings'][key] = value
        promptsNode = root.find('prompts')
        if promptsNode is not None:
            for node in promptsNode.findall('prompt'):
                name = str(node.get(DICT_NAME, EMPTY_STRING) or EMPTY_STRING).strip()
                raw = str(node.text or EMPTY_STRING)
                try:
                    promptText = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
                except Exception:
                    promptText = raw
                if name:
                    data['prompts'].append({DICT_NAME: name, DICT_TEXT: promptText})
        historyNode = root.find('prompt_history')
        if historyNode is not None:
            for node in historyNode.findall('entry'):
                source = str(node.get('source', EMPTY_STRING) or EMPTY_STRING).strip()
                raw = str(node.text or EMPTY_STRING)
                try:
                    promptText = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
                except Exception:
                    promptText = raw
                if source and promptText.strip():
                    data['prompt_history'].append({CutiePyDictKey.SOURCE: source, DICT_TEXT: promptText})
        macrosNode = root.find('prompt_macros')
        if macrosNode is not None:
            raw = str(macrosNode.text or EMPTY_STRING)
            try:
                decoded = base64.b64decode(raw).decode('utf-8', 'replace') if raw else '[]'
                data['prompt_macros'] = list(json.loads(decoded) or [])
            except Exception:
                data['prompt_macros'] = []
        dbNode = root.find('db')
        if dbNode is not None:
            db = {}
            for child in list(dbNode):
                k = str(child.tag or EMPTY_STRING).strip()
                raw = str(child.text or EMPTY_STRING)
                try:
                    v = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
                except Exception:
                    v = raw
                if k:
                    db[k] = v
            data['db'] = db
        themeNode = root.find('theme')
        if themeNode is not None:
            raw = str(themeNode.text or EMPTY_STRING)
            try:
                themeXml = base64.b64decode(raw).decode('utf-8', 'replace') if raw else EMPTY_STRING
            except Exception:
                themeXml = raw
            data['theme_xml'] = str(themeXml or EMPTY_STRING)
            if str(themeXml or EMPTY_STRING).strip():
                try:
                    data['theme'] = Theme.parseXML(themeXml)
                except Exception as error:
                    warnRuntime('parsePreferencesXml.theme', error)
        return data


    def setPreferences(self, payload):
        if isinstance(payload, (str, Path)):
            xmlText = Path(payload).read_text(encoding='utf-8')
            data = self.parsePreferencesXml(xmlText)
            return self.applyImportedPreferences(data)
        if isinstance(payload, dict):
            for key, value in payload.items():
                self.setPreference(key, key, value)
            return True
        if isinstance(payload, (list, tuple)):
            for item in payload:
                if isinstance(item, dict):
                    self.setPreference(item.get('enum', item.get(DICT_KEY)), item.get(DICT_KEY, item.get('enum')), item.get(DICT_VALUE, EMPTY_STRING))
                elif isinstance(item, (list, tuple)) and len(item) >= 2:
                    self.setPreference(item[0], item[0], item[1])
            return True
        return False

    def applyImportedPreferences(self, data: dict):
        settingsMap = dict(data.get('settings', {}) or {})

        # Write DB connection settings to ini [mariadb] section
        dbData = data.get('db', {}) or {}
        if dbData:
            try:
                saveIniSection('mariadb', dbData)
                self.host = dbData.get('host', self.host)
                try:
                    self.port = int(str(dbData.get('port', self.port) or self.port))
                except Exception:
                    pass
                self.database = dbData.get('database', self.database) or self.database
                self.dbUserName = dbData.get('user', self.dbUserName) or self.dbUserName
                self.password = str(dbData.get('password', self.password) or EMPTY_STRING)
            except Exception:
                pass

        for key, value in settingsMap.items():
            self.setPreference(key, key, value)
        themeXml = str(data.get('theme_xml', EMPTY_STRING) or EMPTY_STRING)
        if themeXml.strip():
            try:
                importedTheme = Theme.fromXML(themeXml)
                if importedTheme is not None:
                    self.theme = importedTheme
                    try:
                        self.settings.set('theme_index', str(int(getattr(importedTheme, 'index', 0) or 0)))
                    except Exception:
                        pass
                    try:
                        self.settings.set('theme_xml', themeXml)
                        self.settings.set('active_theme', str(getattr(importedTheme, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
                    except Exception:
                        pass
                    try:
                        self.applyThemeShell()
                    except Exception as _theme_swallowed:
                        warnRuntime('applyImportedPrefere.theme', _theme_swallowed)
            except Exception as _swallowed:
                warnRuntime('applyImportedPrefere.theme', _swallowed)
        if data.get('language'):
            self.setLanguage(self.localization.normalizeLanguage(data.get('language')))
        try:
            for prompt_id, name, text in promptsLoad():
                promptsDelete(prompt_id)
        except Exception as _swallowed:
            warnRuntime('applyImportedPrefere', _swallowed)
        for item in data.get('prompts', []) or []:
            name = str(item.get(DICT_NAME, EMPTY_STRING)).strip()
            if name:
                promptsSave(name, str(item.get(DICT_TEXT, EMPTY_STRING) or EMPTY_STRING))
        for model in getattr(self, 'models', []) or []:
            try:
                # DATABASE INSERT NEEDS UPDATED
                self.dbService().promptHistory.clearSource(promptHistorySourceForModel(model))
            except Exception as _swallowed:
                warnRuntime('applyImportedPrefere', _swallowed)
        for item in data.get('prompt_history', []) or []:
            source = str(item.get('source', EMPTY_STRING)).strip()
            text = str(item.get(DICT_TEXT, EMPTY_STRING) or EMPTY_STRING)
            if source and text.strip():
                promptHistorySave(source, text)
        if 'prompt_macros' in data:
            promptMacrosReplaceAll(data.get('prompt_macros', []) or [])
        try:
            if hasattr(self, 'promptsPanel') and self.promptsPanel is not None:
                self.promptsPanel.reload()
        except Exception as _swallowed:
            warnRuntime('applyImportedPrefere', _swallowed)
        try:
            for model in getattr(self, 'models', []) or []:
                if hasattr(model, 'reloadSilentSay'):
                    model.reloadSilentSay()
                if hasattr(model, 'input') and hasattr(model.input, 'reloadPromptHistory'):
                    model.input.reloadPromptHistory()
        except Exception as _swallowed:
            warnRuntime('applyImportedPrefere', _swallowed)
        return True


    def openThemeExportPreview(self):
        return self.openDialog(ThemeExportDialog())

    def openPreferencesExportPreview(self):
        return self.openDialog(PreferencesExportDialog(self))

    def showChangeLogo(self):
        return self.openSettings()

    def exportPreferences(self):
        defaultName = f"cutiepy_preferences_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.flatline.xml"
        path, _ = QFileDialog.getSaveFileName(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.EXPORT_PREFERENCES), str(Path.cwd() / defaultName), localizationTokenText(self, CutiePyLocalizationTokenEnum.PREFERENCES_EXPORT_FILTER))  # // localized
        if not path:
            return
        try:
            xmlText = self.exportPreferencesXml()
            target  = Path(path)
            if target.suffix.lower() != '.xml' and not target.name.endswith('.flatline.xml'):
                target = target.with_suffix('.flatline.xml')
            target.write_text(xmlText, encoding='utf-8')
            QMessageBox.information(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.EXPORT_PREFERENCES), localizationTokenText(self, CutiePyLocalizationTokenEnum.PREFERENCES_EXPORTED))  # // localized
        except Exception as exportErr:
            warnRuntime('exportPreferences', exportErr)
            try:
                QMessageBox.critical(self.mainWindow, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_EXPORT_FAILED_TITLE, 'Export Failed'), localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_EXPORT_PREFERENCES, 'Could not export preferences:\n\n{error_type}: {error}', error_type=type(exportErr).__name__, error=exportErr))  # // localized
            except Exception:
                pass


    def openDialog(self, dialog):
        if dialog is None:
            return None
        return self.showDialogNonBlocking(dialog)

    def openSingletonDialog(self, attrName: str, factory):
        existing = getattr(self, attrName, None)
        if existing is not None:
            try:
                self.openDialog(existing)
                return existing
            except RuntimeError:
                setattr(self, attrName, None)
            except Exception as error:
                warnRuntime(f'OpenSingletonDialog.{attrName}', error)
                setattr(self, attrName, None)
        dialog = factory()
        setattr(self, attrName, dialog)
        try:
            dialog.destroyed.connect(lambda *_: setattr(self, attrName, None))
        except Exception as error:
            warnRuntime(f'OpenSingletonDialog.{attrName}', error)
        self.openDialog(dialog)
        return dialog

    def buildSearchableSectionDialog(self, section, width: int = 1040, height: int = 780):
        return SearchableHtmlDialog(self, section.title(), section.toHTML(), width=width, height=height)

    def openUsers(self, section: str = ModalSectionEnum.ALL.value, provider: str = EMPTY_STRING):
        return self.openDialog(UsersDialog(self))

    def openApiKeys(self, provider: str = EMPTY_STRING):
        return self.openSettings(section=ModalSectionEnum.API_KEYS.value, provider=provider)

    def showRequestedModal(self, modalName: str = ModalTargetEnum.PREFERENCES.value, section: str = ModalSectionEnum.ALL.value, provider: str = EMPTY_STRING):
        target = normalizeModalTarget(modalName)
        sectionName = normalizeModalSection(section)
        providerName = normalizeProviderName(str(provider or EMPTY_STRING))
        if target == ModalTargetEnum.API_KEYS.value:
            return self.openSettings(section=ModalSectionEnum.API_KEYS.value, provider=providerName)
        if target == ModalTargetEnum.PREFERENCES.value:
            return self.openSettings(section=sectionName, provider=providerName)
        if target == ModalTargetEnum.CONNECTION.value:
            return self.openConnectionSettings()
        if target == ModalTargetEnum.USERS.value:
            return self.openUsers(section=sectionName, provider=providerName)
        if target == ModalTargetEnum.PROMPT_MACROS.value:
            return self.openPromptMacros()
        if target == ModalTargetEnum.UPDATES.value:
            return self.openUpdates()
        return self.openSettings(section=sectionName, provider=providerName)

    def openSettings(self, section: str = ModalSectionEnum.ALL.value, provider: str = EMPTY_STRING):
        try:
            try:
                if getattr(self, 'settings', None) is not None and hasattr(self.settings, 'load'):
                    self.settings.load()
            except Exception:
                pass
            return self.openDialog(PreferencesDialog(self, visibleSection=section, providerFocus=provider))
        except Exception as error:
            warnRuntime('OpenSettings', error)
            try:
                QMessageBox.critical(
                    self.mainWindow,
                    localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PREFERENCES_ERROR_TITLE, 'Preferences Error'),
                    localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_OPEN_PREFERENCES, 'Could not open Preferences\n\n{error_type}: {error}', error_type=type(error).__name__, error=error)
                )
            except Exception:
                pass
            raise

    def openPromptMacros(self):
        return self.openDialog(PromptMacrosDialog(self))

    def createConnectionSettingsDialog(self):
        return DatabaseSettingsDialog(self)

    def promptConnectionSettingsDialog(self):
        try:
            self.forceShowMainWindow()
        except Exception:
            pass
        dialog = self.createConnectionSettingsDialog()
        try:
            previousQuitOnLastWindowClosed = bool(self.quitOnLastWindowClosed())
        except Exception:
            previousQuitOnLastWindowClosed = True
        try:
            try:
                self.setQuitOnLastWindowClosed(False)
            except Exception:
                pass
            return dialog.exec()
        finally:
            try:
                self.setQuitOnLastWindowClosed(previousQuitOnLastWindowClosed)
            except Exception:
                pass
            try:
                self.forceShowMainWindow()
            except Exception:
                pass

    def openConnectionSettings(self):
        return self.openSingletonDialog('_databaseSettingsDialog', self.createConnectionSettingsDialog)

    def buildHomeScreen(self):
        self.homeScreen = HomeScreen(self)
        return self.homeScreen

    def saveChatSplitterSizes(self):
        if getattr(self, 'homeScreen', None) is not None:
            return self.homeScreen.saveChatSplitterSizes() if hasattr(self.homeScreen, 'SaveChatSplitterSizes') else self.homeScreen.saveChatSplitterSizes()
        try:
            sizes = self.chatSplitter.sizes() if getattr(self, 'chatSplitter', None) else []
            if sizes:
                self.settings.set('sash_position_2', str(sizes[-1]))
        except Exception as error:
            warnRuntime('SaveChatSplitterSizes', error)
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return None

    def finishBuild(self):
        try:
            for model in self.app.models:
                self.app.refreshModelDisabledState(model)
            self.app.refreshModelMenuChecks()
            self.app.refreshChatModelAvailability()
            self.app.applyThemeShell()
            self.app.refreshAutoPromptButtons()
            self.app.refreshAutoReadUi()
            self.restoreChatSplitterSizes()
            try:
                self.refreshReadButtons()
            except Exception:
                pass
            try:
                self.app.refreshSpeechToTextButtons()
            except Exception:
                pass
            try:
                self.app.queueAutoUpdateCheck()
            except Exception as error:
                warnRuntime('FinishBuild.queueAutoUpdateCheck', error)
        except Exception:
            pass

    def restoreChatSplitterSizes(self) -> bool:
        if getattr(self, 'homeScreen', None) is not None:
            return self.homeScreen.restoreChatSplitterSizes() if hasattr(self.homeScreen, 'RestoreChatSplitterSizes') else self.homeScreen.restoreChatSplitterSizes()
        try:
            raw = self.settings.get('sash_position_2', EMPTY_STRING)
            if not raw:
                return False
            val = int(raw)
            splitter = getattr(self, 'chatSplitter', None)
            if splitter is None:
                return False
            total = splitter.width() or 1200
            each = max(100, (total - val) // 2)
            splitter.setSizes([each, each, val])
            return True
        except Exception as error:
            warnRuntime('RestoreChatSplitterSizes', error)
            return False

    def openUpdates(self):
        return self.openSingletonDialog('updatesDialog', lambda: UpdatesDialog(self))

    def updateAutoCheckEnabled(self) -> bool:
        try:
            raw = str(self.settings.get('update_auto_check', '1') or '1').strip().lower()
            return raw not in {'0', 'false', 'off', 'no'}
        except Exception:
            return True

    def updateAutoApplyEnabled(self) -> bool:
        try:
            raw = str(self.settings.get('update_auto_apply', '0') or '0').strip().lower()
            return raw in {'1', 'true', 'on', 'yes'}
        except Exception:
            return False

    def updateCheckIntervalMinutes(self) -> int:
        try:
            value = int(float(str(self.settings.get('update_check_interval_minutes', '360') or '360').strip()))
            return max(0, value)
        except Exception:
            return 360

    def updateLastCheckTimestamp(self) -> float:
        try:
            return float(str(self.settings.get('update_last_check_ts', '0') or '0').strip() or '0')
        except Exception:
            return 0.0

    def setUpdateLastCheckTimestamp(self, value: float | None = None):
        try:
            stamp = float(value if value is not None else time.time())
            self.settings.set('update_last_check_ts', str(stamp))
        except Exception as error:
            warnRuntime('SetUpdateLastCheckTimestamp', error)

    def shouldAutoCheckForUpdates(self) -> bool:
        if bool(getattr(self, '_autoUpdateCheckStarted', False)):
            return False
        if bool(getattr(self, 'headlessMode', False)):
            return False
        if bool(getattr(self, 'offscreenEnabled', False)):
            return False
        if str(os.environ.get('FLATLINE_DISABLE_AUTO_UPDATE_CHECK', EMPTY_STRING) or EMPTY_STRING).strip() == '1':
            return False
        if not self.updateAutoCheckEnabled():
            return False
        interval_minutes = self.updateCheckIntervalMinutes()
        last_check = self.updateLastCheckTimestamp()
        if interval_minutes > 0 and last_check > 0.0 and (time.time() - last_check) < (float(interval_minutes) * 60.0):
            return False
        return True

    def queueAutoUpdateCheck(self, delayMs: int = 2200):
        if not self.shouldAutoCheckForUpdates():
            return False
        self._autoUpdateCheckStarted = True
        QTimer.singleShot(max(0, int(delayMs or 0)), self.startAutoUpdateCheck)
        return True

    def startAutoUpdateCheck(self):
        if bool(getattr(self, '_autoUpdateCheckRunning', False)):
            return
        self._autoUpdateCheckRunning = True
        self.setUpdateLastCheckTimestamp(time.time())
        def worker():
            manifest_url = str(self.settings.get('update_manifest_url', UpdatesDialog.MANIFEST_URL) or UpdatesDialog.MANIFEST_URL).strip() or UpdatesDialog.MANIFEST_URL
            available, manifest = checkForUpdate(manifest_url)
            if available and self.updateAutoApplyEnabled():
                download_url = str(dict(manifest or {}).get('download_url', UpdatesDialog.DOWNLOAD_URL) or UpdatesDialog.DOWNLOAD_URL)
                expected_md5 = str(dict(manifest or {}).get('md5', EMPTY_STRING) or EMPTY_STRING)
                release_date = str(dict(manifest or {}).get('release_date', EMPTY_STRING) or EMPTY_STRING)
                filename = str(dict(manifest or {}).get('filename', EMPTY_STRING) or EMPTY_STRING)
                zip_bytes, _hdr = downloadUpdateZip(download_url)
                ok, extracted = applyDownloadedUpdate(zip_bytes, expected_md5)
                if ok:
                    saveInstalledInfo(expected_md5, release_date, filename)
                return ('applied', (manifest, extracted))
            return ('manifest', (available, manifest))
        def onDone(t):
            self._autoUpdateCheckRunning = False
            self._autoUpdateCheckStarted = False
            try:
                kind, payload = t._result
                if kind == 'manifest':
                    available, manifest = payload
                    if available:
                        self.pendingUpdateManifest = dict(manifest or {})
                        QTimer.singleShot(0, lambda: self.onAutoUpdateAvailable(dict(manifest or {})))
                elif kind == 'applied':
                    manifest, extracted = payload
                    self.pendingUpdateManifest = dict(manifest or {})
                    QTimer.singleShot(0, lambda: self.onAutoUpdateApplied(dict(manifest or {}), list(extracted or [])))
            except Exception as error:
                warnRuntime('AutoUpdateCheck.onDone', error)
        def onError(t, error):
            self._autoUpdateCheckRunning = False
            self._autoUpdateCheckStarted = False
            warnRuntime('AutoUpdateCheck', error)
        proc = Process(worker, name='AutoUpdateCheck', ttl=120.0)  # phase-owned-process-ok.onComplete(onDone).onError(onError).onFault(onError).onException(onError)
        try:
            from classes._phase import Phase
            phase = Phase(key=f'auto-update-check-{int(time.time()*1000)}', processes=[proc], group='updates', ttl_seconds=120.0, timeout_seconds=120.0)
            lc = getattr(self, 'lifecycleController', None) or getattr(self, '_lifecycleController', None)
            if lc is not None and hasattr(lc, 'startRegisteredProcessPhase'):
                lc.startRegisteredProcessPhase(phase)
            else:
                previous = bool(getattr(Process, '_phaseStartInProgress', False))
                Process._phaseStartInProgress = True
                try:
                    getattr(proc, 'start')()
                finally:
                    Process._phaseStartInProgress = previous
        except Exception as error:
            onError(proc, error)

    def onAutoUpdateAvailable(self, manifest: dict | None = None):
        manifest = dict(manifest or {})
        filename = str(manifest.get('filename', 'update') or 'update')
        release_date = str(manifest.get('release_date', EMPTY_STRING) or EMPTY_STRING).strip()
        try:
            parent = getattr(self, 'mainWindow', None)
            message = f'An update is available.\n\nFile: {filename}'
            if release_date:
                message += f'\nRelease: {release_date}'
            message += '\n\nOpen the Updates window now?'
            answer = QMessageBox.question(parent, 'CutiePie Update Available', message, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if answer == QMessageBox.StandardButton.Yes:
                self.openUpdates()
        except Exception as error:
            warnRuntime('OnAutoUpdateAvailable', error)

    def onAutoUpdateApplied(self, manifest: dict | None = None, extracted: list[str] | None = None):
        manifest = dict(manifest or {})
        release_date = str(manifest.get('release_date', EMPTY_STRING) or EMPTY_STRING).strip()
        filename = str(manifest.get('filename', 'update') or 'update')
        extracted_count = len(list(extracted or []))
        try:
            parent = getattr(self, 'mainWindow', None)
            message = f'Update applied successfully.\n\nFile: {filename}'
            if release_date:
                message += f'\nRelease: {release_date}'
            message += f'\nFiles updated: {extracted_count}\n\nRestart CutiePie now?'
            answer = QMessageBox.question(parent, 'CutiePie Updated', message, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if answer == QMessageBox.StandardButton.Yes:
                self.restartViaStartPy()
        except Exception as error:
            warnRuntime('OnAutoUpdateApplied', error)

    def licenseText(self) -> str:
        try:
            return base64.b64decode(BSD_LICENSE_BLOB.encode()).decode('utf-8')
        except Exception:
            return 'BSD 3-Clause License unavailable.'

    def supportHtml(self) -> str:
        library = embeddedWidgetLibrary()
        if library is None:
            return EMPTY_STRING
        text = EMPTY_STRING
        try:
            text = str(cast(Any, library).getStoredHTMLWidget('support_html', {}) or EMPTY_STRING)
        except Exception:
            text = EMPTY_STRING
        if not text:
            try:
                text = str(cast(Any, library).toString('support_html') or EMPTY_STRING)
            except Exception:
                text = EMPTY_STRING
        if '{{' in text or '}}' in text:
            text = text.replace('{{', '{').replace('}}', '}')
        return text

    def buildHelpHtml(self) -> str:
        return HelpFeaturesSection(self).toHTML()

    def buildChangelogHtml(self) -> str:
        rows = getChangelog()
        return self.localization.changelogHtml(self, rows, self.language) + self.supportHtml()

    def userHelpDirectory(self) -> Any:
        base = Path(__file__).resolve().parent
        try:
            current_name = str(getattr(getattr(self, 'localization', None), 'languageName', lambda *_: EMPTY_STRING)(getattr(self, 'language', 0)) or EMPTY_STRING).strip().lower()
        except Exception:
            current_name = EMPTY_STRING
        if current_name in {'spanish', 'español', 'espanol'}:
            es_dir = base / 'user-help-es'
            if es_dir.exists():
                return es_dir
        return base / 'user-help'

    def openUserHelpDocument(self, fileName: str):
        safe_name = Path(str(fileName or EMPTY_STRING)).name
        if not safe_name:
            return None
        try:
            title, htmlText = HelpCenter(self).loadUserHelpDocument(safe_name)
            return self.openDialog(SearchableHtmlDialog(self, title, htmlText, width=1220, height=860))
        except Exception as error:
            warnRuntime('OpenUserHelpDocument', error)
            try:
                QMessageBox.warning(self.mainWindow, 'Help Document Error', f'Could not open help document:\n\n{safe_name}\n\n{type(error).__name__}: {error}')
            except Exception:
                pass
            return None

    def showHelp(self):
        return self.openDialog(self.buildSearchableSectionDialog(HelpFeaturesSection(self), width=1040, height=780))

    def showHelpCenter(self):
        traceSettingsFlow('showHelpCenter-enter')
        dialog = self.openSingletonDialog('_helpCenterDialog', lambda: HelpCenterDialog(self))
        try:
            if dialog is not None and hasattr(dialog, 'setContent') and hasattr(dialog, 'helpCenter'):
                dialog.setContent(dialog.helpCenter.buildStaticHtml())
        except Exception as error:
            warnRuntime('showHelpCenter.reload', error)
            raise
        return dialog

    def showModelsReference(self):
        lines = []
        for providerKey, providerName, _enumValue in self.providerMenuItems():
            lines.append(providerName)
            for label, api, isDefault in dbLoadModelsAsTuples(providerKey):
                suffix = (' ' + localizationTokenText(self, CutiePyLocalizationTokenEnum.DEFAULT_SUFFIX)) if isDefault else EMPTY_STRING  # // localized
                lines.append(f'  • {label} — {api}{suffix}')
            lines.append(EMPTY_STRING)
        QMessageBox.information(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.MODELS_REFERENCE), '\n'.join(lines).strip())  # // localized

    def showChangelog(self):
        return self.openDialog(self.buildSearchableSectionDialog(ChangeLogSection(self), width=1040, height=780))

    def showLicenseAgreement(self):
        licenseHtml = (
            f"<h1>BSD 3-Clause License</h1><pre style='white-space:pre-wrap;font-family:Consolas,monospace;'>"
            f"{html.escape(self.licenseText())}</pre>{self.supportHtml()}"
        )
        return self.openDialog(SearchableHtmlDialog(self, localizationTokenText(self, CutiePyLocalizationTokenEnum.LICENSE), licenseHtml, width=900, height=700))  # // localized


    def _showAbout(self):
        try:
            return self.openDialog(AboutDialog(self))
        except Exception as e:
            warnRuntime('showAbout', e)
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return None

    def showApiDocumentation(self):
        htmlText = (
            '<h1>Developer Reference</h1>'
            '<p>The main CutiePie runtime surfaces currently include '
            'CutiePie, AIModel, HomeScreen, AttachmentBroker, FeedbackService, '
            'SpeechSessionController, StartupCoordinator, and the dialog framework.</p>'
            '<ul>'
            '<li><b>Runtime:</b> CutiePie, StartupCoordinator, StartupStepRunner</li>'
            '<li><b>Models:</b> AIModel, AIModelOrchestrator, ModelCapabilityProfile</li>'
            '<li><b>Files:</b> AttachmentBroker and file dialog helpers</li>'
            '<li><b>Speech:</b> ReadAloudEngine, SpeechToTextEngine, SpeechSessionController</li>'
            '<li><b>UI:</b> HomeScreen, DialogBase, SearchableHtmlDialog, PdfViewerDialog</li>'
            '</ul>'
            '<p>Use the Help Center and the current CutiePy branch for the freshest implementation details.</p>'
        )
        return self.openDialog(SearchableHtmlDialog(self, 'Developer Reference', htmlText, width=980, height=720))


    def stringToLanguage(self, value):
        try:
            return self.localization.stringToLanguage(value)
        except Exception:
            return int(getattr(getattr(self, 'localization', None), 'LANG_ENGLISH', 0) or 0)

    def setLanguage(self, value):
        self.localization.setLanguage(int(value))
        self.language = int(self.localization.currentLanguage)
        self.settings.set('language', self.localization.languageName(self.language), 'CutiePie language')
        try:
            self.mainWindow.menuBar().clear()
        except Exception as _swallowed:
            warnRuntime('changeLanguage', _swallowed)
        self.menu = Menu(self)
        self.mainWindow.setMenuBar(self.menu.bar)
        try:
            self.populateLanguageSelector()
        except Exception as _swallowed:
            warnRuntime('changeLanguage', _swallowed)
        self.mainWindow.setWindowTitle(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_MAIN_WINDOW_TITLE, 'CutiePie'))  # // localized
        return self.language

    def changeLanguage(self):
        combo = getattr(self, 'languageCombo', None)
        if combo is None:
            return getattr(self, 'language', self.localization.currentLanguage)
        try:
            selectedValue = combo.currentData()
        except Exception:
            selectedValue = None
        if selectedValue in (None, EMPTY_STRING):
            try:
                selectedValue = combo.currentIndex()
            except Exception:
                selectedValue = getattr(self, 'language', self.localization.currentLanguage)
        return self.setLanguage(selectedValue)

    def exportLanguageLocalization(self):
        defaultName = f"{self.localization.languageName(self.language).replace(' ', '_')}.flatline.xml"
        path, _ = QFileDialog.getSaveFileName(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_EXPORT_TITLE), str(Path.cwd() / defaultName), localizationTokenText(self, CutiePyLocalizationTokenEnum.LOCALIZATION_FILE_FILTER))  # // localized
        if not path:
            return
        xmlText = parser.exportLocalizationXml(self.language, self.localization)
        target = Path(path)
        if target.suffix.lower() != '.xml' and not target.name.endswith('.flatline.xml'):
            target = target.with_suffix('.flatline.xml')
        target.write_text(xmlText, encoding='utf-8')
        QMessageBox.information(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_EXPORT_TITLE), localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_EXPORT_SUCCESS))  # // localized

    def importLanguageLocalization(self):
        path, _ = QFileDialog.getOpenFileName(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_IMPORT_TITLE), str(Path.cwd()), localizationTokenText(self, CutiePyLocalizationTokenEnum.LOCALIZATION_IMPORT_FILTER))  # // localized
        if not path:
            return
        try:
            xmlText = Path(path).read_text(encoding='utf-8')
        except Exception as e:
            QMessageBox.warning(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_MALFORMED_TITLE), str(e))  # // localized
            return
        try:
            payload = cast(Any, parser).parseLocalizationXml(xmlText)
        except Exception as e:
            QMessageBox.warning(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_MALFORMED_TITLE), str(e))  # // localized
            return
        lang = self.localization.normalizeLanguage(payload.get('language'))
        self.localization.mergeImportedStrings(lang, payload.get('strings', {}))
        self.localization.setLanguage(lang)
        self.setLanguage(lang)
        QMessageBox.information(self.mainWindow, localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_IMPORT_TITLE), localizationTokenText(self, CutiePyLocalizationTokenEnum.XML_IMPORT_SUCCESS))  # // localized

    def rebuildLocalizedHtml(self):  # stub-ok — hook for subclasses, base is no-op
        return

    def appFontFamilyCss(self):
        family = str(getattr(self, 'defaultFontFamily', EMPTY_STRING) or os.environ.get('CUTIEPY_DEFAULT_FONT_FAMILY') or 'Consolas').strip() or 'Consolas'
        safe = family.replace("'", EMPTY_STRING).replace('"', EMPTY_STRING)
        if safe.lower() == 'consolas':
            return "'Consolas', 'Courier New', monospace"
        return f"'{safe}', 'Consolas', 'Courier New', monospace"

    def mainStylesheet(self):
        t = self.theme
        app_bg = str(getattr(t, 'window_bg_gradient', t.bg) or t.bg)
        menu_bg = str(getattr(t, 'menu_glass_gradient', '#08204A') or '#08204A')
        menu_hover = str(getattr(t, 'menu_item_hover', '#FFFFFF') or '#FFFFFF')
        family = self.appFontFamilyCss()
        return (
            f"QWidget{{background:transparent;color:{t.text};font-family:{family};font-size:10pt;}}"
            f"QMainWindow{{background:{app_bg};}}"
            f"QWidget#cutiepy_home{{background:{app_bg};}}"
            f"QFrame#cutiepy_provider_card,ThemedPanelBox{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.62 #FFFFFF,stop:1 #F7FAFF);color:{t.text};border:1px solid rgba(124,138,164,0.42);border-radius:5px;}}"
            f"QGroupBox{{border:1px solid rgba(124,138,164,0.42);border-radius:5px;margin-top:12px;padding-top:14px;background:#FFFFFF;color:{t.text};font-weight:700;}}"
            f"QGroupBox::title{{subcontrol-origin:margin;left:10px;padding:2px 8px;color:{t.header_text};background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #E7EDF7);border:1px solid #B6C2D6;border-radius:3px;}}"
            f"QPlainTextEdit,QTextEdit{{background:{t.bg_chat};color:{t.output_text};border:1px solid #D3DAE8;border-radius:4px;padding:8px;selection-background-color:{t.accent};selection-color:#FFFFFF;}}"
            f"QLineEdit,QComboBox,QSpinBox{{background:#FFFFFF;color:{t.input_text};border:1px solid #C9D3E6;border-radius:4px;padding:7px 9px;selection-background-color:{t.accent};selection-color:#FFFFFF;}}"
            f"QLineEdit:focus,QComboBox:focus{{border:1px solid {t.accent};}}"
            f"QPushButton{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #FAFDFF,stop:0.52 #E7F0FD,stop:1 #D6E5F7);color:#12213A;border:1px solid #B8C6DD;border-radius:4px;padding:7px 14px;font-weight:700;}}"
            f"QPushButton:hover{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #CFE4FF);border:1px solid {t.accent};}}"
            f"QPushButton:pressed{{background:#C7D9F2;padding-top:8px;padding-bottom:6px;}}"
            f"QToolButton{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #FAFDFF,stop:1 #D9E7F8);color:{t.accent};border:1px solid #B8C6DD;border-radius:4px;padding:4px;}}"
            f"QToolButton:hover{{border:1px solid {t.accent};background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #CFE4FF);}}"
            f"QLabel{{color:{t.text};background:transparent;}}"
            f"QMenuBar{{background:{menu_bg};color:#F8FBFF;border-top:1px solid rgba(255,255,255,0.35);border-bottom:2px solid #031329;font-weight:700;}}"
            f"QMenuBar::item{{background:transparent;padding:7px 12px;color:#F8FBFF;border-left:1px solid rgba(255,255,255,0.10);border-right:1px solid rgba(0,0,0,0.18);}}"
            f"QMenuBar::item:selected{{background:{menu_hover};color:#08204A;border:1px solid rgba(255,255,255,0.78);}}"
            f"QMenu{{background:{menu_bg};color:#F8FBFF;border:1px solid #031329;padding:3px;font-family:'Segoe UI','Consolas','Courier New',monospace;font-size:10pt;}}"
            f"QMenu::item{{padding:7px 24px 7px 18px;border:1px solid transparent;color:#F8FBFF;}}"
            f"QMenu::item:selected{{background:{menu_hover};color:#08204A;border:1px solid rgba(255,255,255,0.72);}}"
            f"QTabWidget::pane{{border:1px solid #C9D3E6;background:#FFFFFF;}}"
            f"QTabBar::tab{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #D9E7F8);border:1px solid #C9D3E6;padding:6px 12px;border-radius:4px 4px 0 0;margin-right:2px;color:{t.muted};}}"
            f"QTabBar::tab:selected{{background:#FFFFFF;color:{t.accent};border-bottom-color:#FFFFFF;font-weight:700;}}"
            f"QTreeWidget,QListWidget{{background:#FFFFFF;color:{t.text};border:1px solid #C9D3E6;border-radius:4px;alternate-background-color:#F2F6FF;}}"
            f"QHeaderView::section{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #D9E7F8);color:{t.header_text};border:1px solid #C9D3E6;padding:4px 6px;font-weight:700;}}"
            f"QScrollBar:vertical{{background:#F6D900;width:12px;border:1px solid rgba(0,0,0,0.10);margin:0;}}"
            f"QScrollBar::handle:vertical{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #99BDEC);min-height:20px;border:1px solid #7AA2D8;border-radius:4px;margin:1px;}}"
            f"QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{{height:0;}}"
            f"QScrollBar:horizontal{{background:#F6D900;height:12px;border:1px solid rgba(0,0,0,0.10);margin:0;}}"
            f"QScrollBar::handle:horizontal{{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #FFFFFF,stop:1 #99BDEC);min-width:20px;border:1px solid #7AA2D8;border-radius:4px;margin:1px;}}"
            f"QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{{width:0;}}"
            f"QSplitter::handle{{background:rgba(83,93,116,0.30);}}"
            f"QSplitter::handle:hover{{background:{t.accent};}}"
        )

    def outputStyle(self, model):
        accent = self.theme.panelColor(model.name)
        return (
            f"background:#FFFFFF;color:{self.theme.output_text};border:1px solid #E3D27A;"
            f"border-radius:4px;padding:8px;selection-background-color:{accent};selection-color:#FFFFFF;"
        )

    def inputStyle(self, model):
        accent = str(getattr(self.theme, 'accent', '#0B63CE') or '#0B63CE')
        return (
            f"background:#FFFFFF;color:#111827;border:1px solid #C9D3E6;"
            f"border-radius:4px;padding:8px 10px;selection-background-color:{accent};selection-color:#FFFFFF;"
        )

    def sendButtonStyle(self, model):
        bg = self.theme.sendButtonColor(model.name)
        return (
            f"background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {Color.brightness(bg, 128)},stop:0.48 {Color.brightness(bg, 108)},stop:1 {Color.brightness(bg, 78)});"
            f"color:#FFFFFF;border:1px solid {Color.brightness(bg, 65)};"
            f"border-radius:4px;padding:8px 12px;font-weight:700;"
        )

    def speechButtonStyle(self, active: bool = False) -> str:
        background = 'qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2e88c4, stop:1 #075698)'
        if active:
            background = 'qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #58b7ff, stop:1 #0d6fb8)'
        return (
            f"QPushButton{{background:{background};color:#FFFBE6;border:1px solid rgba(255,255,255,0.20);"
            f"border-radius:8px;padding:6px 10px;font-family:Verdana;font-weight:700;}}"
            f"QPushButton:hover{{border:1px solid rgba(255,255,255,0.35);}}"
            f"QPushButton:pressed{{padding-top:7px;padding-bottom:5px;}}"
        )

    def applyThemeShell(self):
        self.setStyleSheet(self.mainStylesheet())
        try:
            self.mainWindow.setStyleSheet(EMPTY_STRING)
        except Exception as _swallowed:
            warnRuntime('applyThemeShell', _swallowed)


    def lastInputText(self):
        for model in self.models:
            try:
                if model.input is not None:
                    rawValue = model.input.text()
                    value = model.input.expandPromptMacros(rawValue).strip() if hasattr(model.input, "expandPromptMacros") else rawValue.strip()
                    if value:
                        return value
            except Exception as _swallowed:
                warnRuntime('_lastInputText', _swallowed)
        return EMPTY_STRING




    # Audited: 04/11/26
    # Summary: Refreshes runtime settings, database config, and provider keys from JSON/INI/env sources.
    def refreshConfig(self):
        _refreshConfigStart = time.perf_counter()
        if getattr(self, "_refreshingConfig", False):
            return self
        self._refreshingConfig = True
        try:
            payload = loadRuntimeSettingsFile()
            try:
                dbPayload = runtimeDbSettings(payload)
            except Exception as runtime_db_error:
                recordException('cutiepy.py:refreshConfig:runtimeDbSettings', runtime_db_error, handled=True)
                print(f'[WARN:config] runtimeDbSettings failed during refreshConfig; using safe empty DB payload: {type(runtime_db_error).__name__}: {runtime_db_error}', file=sys.stderr, flush=True)
                dbPayload = {}
            backendOverride = str(getattr(self, 'dbBackendOverride', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            connectPayloadOverride = dict(getattr(self, 'dbConnectPayloadOverride', {}) or {})
            if backendOverride:
                dbPayload = dict(dbPayload or {})
                dbPayload['backend'] = backendOverride
                if backendOverride == 'mariadb':
                    for key in (CutiePyDictKey.HOST, CutiePyDictKey.PORT, CutiePyDictKey.USER, CutiePyDictKey.PASSWORD, CutiePyDictKey.DATABASE):
                        override_value = connectPayloadOverride.get(key, EMPTY_STRING)
                        if override_value not in (None, EMPTY_STRING):
                            dbPayload[key] = override_value
                    dbPayload.pop(CutiePyDictKey.PATH, None)
                elif backendOverride == 'sqlite':
                    override_path = connectPayloadOverride.get(CutiePyDictKey.PATH, EMPTY_STRING)
                    if override_path not in (None, EMPTY_STRING):
                        dbPayload[CutiePyDictKey.PATH] = override_path
                    for key in (CutiePyDictKey.HOST, CutiePyDictKey.PORT, CutiePyDictKey.USER, CutiePyDictKey.PASSWORD, CutiePyDictKey.DATABASE):
                        dbPayload.pop(key, None)
            runtimeSettings = runtimeSettingsValues(payload)
            self.host = str(dbPayload.get('host', DB_HOST) or DB_HOST)
            try:
                self.port = int(str(dbPayload.get('port', DB_PORT) or DB_PORT).strip() or DB_PORT)
            except Exception:
                self.port = int(DB_PORT)
            envDbUser = str(os.environ.get('FLATLINE_DB_USER', DB_USER) or DB_USER)
            envDbPass = str(os.environ.get('FLATLINE_DB_PASS', DB_PASS) or DB_PASS)
            envDbName = str(os.environ.get('FLATLINE_DB_NAME', DB_NAME) or DB_NAME)
            self.dbUserName = str(dbPayload.get('user', getattr(self, 'dbUserName', EMPTY_STRING) or envDbUser) or getattr(self, 'dbUserName', EMPTY_STRING) or envDbUser)
            self.password = str(dbPayload.get('password', getattr(self, 'password', EMPTY_STRING) or envDbPass) or getattr(self, 'password', EMPTY_STRING) or envDbPass)
            self.database = str(dbPayload.get('database', getattr(self, 'database', EMPTY_STRING) or envDbName) or getattr(self, 'database', EMPTY_STRING) or envDbName)
            self.dbBackendName = str(dbPayload.get('backend', getattr(self, 'dbBackendName', 'sqlite')) or getattr(self, 'dbBackendName', 'sqlite') or 'sqlite').strip().lower() or 'sqlite'
            self.sqlitePath = str(dbPayload.get('path', getattr(self, 'sqlitePath', EMPTY_STRING) or os.environ.get('FLATLINE_SQLITE_PATH', EMPTY_STRING)) or getattr(self, 'sqlitePath', EMPTY_STRING) or os.environ.get('FLATLINE_SQLITE_PATH', EMPTY_STRING) or EMPTY_STRING).strip()
            if self.dbBackendName == 'mariadb':
                self.connString = f"mysql+pymysql://{self.dbUserName}:{self.password}@{self.host}:{self.port}/{self.database}"
            else:
                sqliteDisplayPath = self.sqlitePath or str((Path(os.environ.get('APPDATA') or str(Path.home())) / 'CutiePie' / 'flatline.db'))
                self.connString = f"sqlite:///{sqliteDisplayPath}"

            def envValue(*names: str) -> str:
                for name in names:
                    value = str(os.environ.get(str(name or EMPTY_STRING), EMPTY_STRING) or EMPTY_STRING).strip()
                    if value:
                        return value
                return EMPTY_STRING

            def settingValue(key: str, default: str = EMPTY_STRING) -> str:
                try:
                    if getattr(self, 'settings', None) is not None:
                        value = str(self.settings.get(key, EMPTY_STRING) or EMPTY_STRING)
                        if value:
                            return value
                except Exception:
                    pass
                value = str(runtimeSettings.get(key, EMPTY_STRING) or EMPTY_STRING)
                if value:
                    return value
                return str(default or EMPTY_STRING)

            openaiDefault = str(getattr(getattr(self, 'user', None), 'openAiApiKey', EMPTY_STRING) or envValue('OPENAI_API_KEY', 'OPENAI_KEY', 'API_KEY'))
            geminiDefault = str(getattr(getattr(self, 'user', None), 'geminiApiKey', EMPTY_STRING) or envValue('GEMINI_API_KEY', 'GEMINI_KEY'))
            anthropicDefault = str(getattr(getattr(self, 'user', None), 'anthropicApiKey', EMPTY_STRING) or envValue('ANTHROPIC_API_KEY', 'ANTHROPIC_KEY'))
            azureKeyDefault = envValue('AZURE_OPENAI_API_KEY', 'AZURE_OPENAI_KEY', 'AZURE_API_KEY')
            azureEndpointDefault = envValue('AZURE_OPENAI_ENDPOINT', 'AZURE_OPENAI_API_BASE', 'AZURE_OPENAI_BASE_URL')
            azureDeploymentDefault = envValue('AZURE_OPENAI_DEPLOYMENT', 'AZURE_OPENAI_DEPLOYMENT_NAME', 'AZURE_OPENAI_MODEL')

            globals()['OPENAI_KEY'] = settingValue('openai_api_key', openaiDefault)
            globals()['API_KEY'] = str(globals().get('OPENAI_KEY', EMPTY_STRING) or openaiDefault)
            globals()['GEMINI_KEY'] = settingValue('gemini_api_key', geminiDefault)
            globals()['ANTHROPIC_KEY'] = settingValue('anthropic_api_key', anthropicDefault)
            globals()['GPT_MODEL'] = settingValue('gpt_model_choice', globals().get('GPT_MODEL', 'gpt-5.4'))
            globals()['GEMINI_MODEL'] = settingValue('gem_model_choice', globals().get('GEMINI_MODEL', 'gemini-2.5-pro'))
            globals()['CLAUDE_MODEL'] = settingValue('claude_model_choice', globals().get('CLAUDE_MODEL', 'claude-sonnet-4-6'))
            globals()['OLLAMA_HOST'] = settingValue('ollama_host', ollamaBaseUrl(self))
            globals()['OLLAMA_MODEL'] = settingValue('ollama_model_choice', ollamaModelName(self))
            globals()['AZURE_OPENAI_KEY'] = settingValue('azure_openai_api_key', settingValue('azure_openai_key', azureKeyDefault))
            globals()['AZURE_OPENAI_ENDPOINT'] = settingValue('azure_openai_endpoint', azureEndpointDefault)
            globals()['AZURE_OPENAI_DEPLOYMENT'] = settingValue('azure_openai_deployment', settingValue('azure_model_choice', settingValue('azure_openai_model', azureDeploymentDefault)))
            globals()['LANG'] = int(getattr(self, 'language', globals().get('LANG', 0)) or 0)

            os.environ['FLATLINE_DB_BACKEND'] = str(self.dbBackendName or 'sqlite').strip().lower() or 'sqlite'
            if str(self.dbBackendName or 'sqlite').strip().lower() == 'mariadb':
                os.environ['FLATLINE_DB_HOST'] = str(self.host or EMPTY_STRING).strip()
                os.environ['FLATLINE_DB_PORT'] = str(self.port or EMPTY_STRING).strip()
                os.environ['FLATLINE_DB_USER'] = str(self.dbUserName or EMPTY_STRING).strip()
                os.environ['FLATLINE_DB_PASS'] = str(self.password or EMPTY_STRING)
                os.environ['FLATLINE_DB_PASSWORD'] = str(self.password or EMPTY_STRING)
                os.environ['FLATLINE_DB_NAME'] = str(self.database or EMPTY_STRING).strip()
                os.environ['FLATLINE_DB_DATABASE'] = str(self.database or EMPTY_STRING).strip()
                os.environ.pop('FLATLINE_SQLITE_PATH', None)
                traceDbFlow('refreshConfig-db-env', backend='mariadb', host=self.host, port=self.port, user=self.dbUserName, password=str(self.password or EMPTY_STRING), database=self.database, password_len=len(str(self.password or EMPTY_STRING)))
            else:
                sqliteResolvedPath = str(self.sqlitePath or (Path(os.environ.get('APPDATA') or str(Path.home())) / 'CutiePie' / 'flatline.db'))
                os.environ['FLATLINE_SQLITE_PATH'] = sqliteResolvedPath
                for env_name in ('FLATLINE_DB_HOST', 'FLATLINE_DB_PORT', 'FLATLINE_DB_USER', 'FLATLINE_DB_PASS', 'FLATLINE_DB_PASSWORD', 'FLATLINE_DB_NAME', 'FLATLINE_DB_DATABASE'):
                    os.environ.pop(env_name, None)
                traceDbFlow('refreshConfig-db-env', backend='sqlite', sqlite_path=sqliteResolvedPath)

            if getattr(self, 'user', None) is not None:
                self.user.openAiApiKey = str(globals().get('OPENAI_KEY', EMPTY_STRING) or EMPTY_STRING)
                self.user.geminiApiKey = str(globals().get('GEMINI_KEY', EMPTY_STRING) or EMPTY_STRING)
                self.user.anthropicApiKey = str(globals().get('ANTHROPIC_KEY', EMPTY_STRING) or EMPTY_STRING)
                self.user.ollamaHost = str(globals().get('OLLAMA_HOST', EMPTY_STRING) or EMPTY_STRING)
            _refreshDuration = time.perf_counter() - _refreshConfigStart
            if self.dbBackendName == 'mariadb':
                _refreshOutcome = f"Loaded runtime settings and resolved MariaDB {self.host}:{self.port}/{self.database} as user {self.dbUserName}"
            else:
                _refreshOutcome = f"Loaded runtime settings and resolved SQLite {self.sqlitePath or self.connString.replace('sqlite:///', EMPTY_STRING)}"
            _refreshTrace = f"Runtime: {_refreshDuration:.3f} Config/Refresh Outcome ({_refreshOutcome}) {PS_BRIGHT_GREEN_SUCCESS}"
            if HEADLESS:
                print(_refreshTrace, flush=True)
            return self
        except Exception as _refreshError:
            _refreshDuration = time.perf_counter() - _refreshConfigStart
            _refreshTrace = f"Runtime: {_refreshDuration:.3f} Config/Refresh Outcome ({type(_refreshError).__name__}: {_refreshError}) {PS_BRIGHT_RED_FAILED}"
            print(_refreshTrace, flush=True)
            warnRuntime('refreshConfig', _refreshError)
            raise
        finally:
            self._refreshingConfig = False
    # Audited: 04/11/26


    @property
    def database_backend(self):
        return getattr(self, 'databaseBackend', None)

    @database_backend.setter
    def database_backend(self, backend):
        self.databaseBackend = backend
        try:
            if self.proxy is not None:
                backend.initialize_proxy(self.proxy)
        except Exception as error:
            warnRuntime('CutiePy.database_backend.set', error)
    def buildDatabase(self, database_name: str | None = None):
        try:
            self.refreshConfig()
        except Exception:
            pass
        if database_name is not None and str(database_name or EMPTY_STRING).strip():
            self.database = str(database_name or EMPTY_STRING).strip()
        database = Database.FromEnvironment(warnCallback=dbWarn)
        self.databaseBackend = database
        self._databaseHandle = database
        return database


    def getDb(self):
        return self.applicationLifecycle.getDb()


    def dbConnect(self, use_db: bool = True):
        return self.applicationLifecycle.dbConnect(use_db=use_db)


    def dbService(self):
        if self.dbServiceObject is None:
            self.dbServiceObject = DatabaseService()
        return self.dbServiceObject

    def refreshTodoPanels(self):
        refreshed = 0
        for model in getattr(self, 'models', []) or []:
            panel = getattr(model, 'todo_panel', None) or getattr(model, 'todoPanel', None)
            if panel is None:
                continue
            try:
                if hasattr(panel, 'refresh'):
                    panel.refresh()
                if hasattr(panel, 'applyTheme'):
                    panel.applyTheme()
                refreshed += 1
            except Exception as error:
                warnRuntime('refreshTodoPanels.panel', error)
        return refreshed

    def copyTodoTask(self, textValue: str):
        try:
            QCutiePy.clipboard().setText(str(textValue or EMPTY_STRING))
            try:
                sb = self.statusBar()
                if sb is not None:
                    sb.showMessage(localizationTokenText(self, CutiePyLocalizationTokenEnum.TODO_COPIED), 1500)  # // localized
            except Exception:
                pass
        except Exception as error:
            warnRuntime('copyTodoTask', error)

    def setTodoStatusType(self, taskId: int, statusType: str):
        try:
            service = getattr(self, 'dbServiceObject', None) or self.dbService()
            repo = getattr(service, 'tasks', None)
            if repo is not None and hasattr(repo, 'setStatusType'):
                repo.setStatusType(int(taskId), normalizeTodoStatusType(statusType))
        except Exception as error:
            warnRuntime('setTodoStatusType', error)
        self.refreshTodoPanels()

    def showTodoStatusMenu(self, taskId: int, currentStatus: str = 'done'):
        try:
            menu = RightClickMenu.simple(app=self, parent=getattr(self, 'mainWindow', None) or None)
            current = normalizeTodoStatusType(currentStatus)
            for key, symbol, color, label in TODO_STATUS_OPTIONS:
                action = menu.addAction(decorateContextMenuActionText(f'{symbol} {label}'))
                action.setData(key)
                if key == current:
                    font = action.font()
                    font.setBold(True)
                    action.setFont(font)
            chosen = menu.exec(QCursor.pos())
            if chosen is None:
                return
            value = str(chosen.data() or EMPTY_STRING).strip().lower()
            if value:
                self.setTodoStatusType(int(taskId), value)
        except Exception as error:
            warnRuntime('showTodoStatusMenu', error)

    # ── Namespace attachments ──────────────────────────────────────────────────
    Enums = Enums
    Trace = Trace
    Cli = Cli
    Qt = Qt
    Embedded = Embedded
    Config = Config
    Colors = Colors
    Debugger = Debugger
    Runtime = Runtime
    Api = Api
    Attachments = Attachments
    Providers = Providers
    L10n = L10n
    Lifecycle = Lifecycle
    Speech = Speech
    Themes = Themes
    Db = Db
    Splash = Splash
    Todo = Todo
    Updates = Updates

class SilentSayDialog(DialogBase):
    def __init__(self, app):
        super().__init__(app, modal=True, defaultW=1080, defaultH=660, deleteOnClose=True)
        DebuggerBridge.get().beat('INIT', 'SilentSayDialog')
        self.app = app
        self.models = list(getattr(app, 'models', []) or [])
        self.editors = {}
        self.rowDefinitions = [
            (0, AIModel.SILENT_SAY_PROMPT, 'main_prompt_silent_say', 'hidden_text_appended_to_normal_prompts'),
            (1, AIModel.SILENT_SAY_AUTOPROMPT, 'autoprompt_retry_silent_say', 'hidden_text_appended_to_auto_prompts_and_retries'),
        ]
        self.setWindowTitle(localizationTokenText(app, CutiePyLocalizationTokenEnum.SILENT_SAY_WINDOW))  # // localized
        self.buildUi()

    def buildUi(self):
        app = self.app
        outer = self.createRootLayout()
        outer.addWidget(self.createTitleLabel(localizationTokenText(app, CutiePyLocalizationTokenEnum.SILENT_SAY_WINDOW)))  # // localized
        outer.addWidget(self.createSubtitleLabel(localizationTokenText(app, CutiePyLocalizationTokenEnum.EDIT_HIDDEN_SILENT_SAY_TEXT_FOR_EACH_MODEL_TOP_ROW_MAIN_PROMPT_BOTTOM_ROW_AUTO)))  # // localized
        outer.addWidget(self.buildEditorsGrid(), 1)
        self.statusLabel = self.createStatusLabel()
        outer.addWidget(self.statusLabel)
        self.buttons = self.createDialogButtons()
        self.buttons.accepted.connect(self.saveSilentSay)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)

    def buildEditorsGrid(self):
        host = QWidget(self)
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for rowIndex, enumValue, rowLabelToken, placeholderToken in self.rowDefinitions:
            for columnIndex, model in enumerate(self.models):
                box, editor = self.createEditorBox(model, enumValue, rowLabelToken, placeholderToken)
                grid.addWidget(box, rowIndex, columnIndex)
                grid.setColumnStretch(columnIndex, 1)
                self.editors[(model.name, enumValue)] = editor
        return host

    def createEditorBox(self, model, enumValue: int, rowLabelToken: str, placeholderToken: str):
        app = self.app
        box = QGroupBox(model.displayName)
        boxLayout = QVBoxLayout(box)
        boxLayout.setContentsMargins(12, 14, 12, 12)
        boxLayout.setSpacing(8)
        rowLabelTokenEnum = resolveLocalizationTokenEnum(rowLabelToken)
        rowLabelText = localizationTokenText(app, rowLabelTokenEnum) if rowLabelTokenEnum is not None else app.localization.require(rowLabelToken, app.language)  # // localized
        rowLabel = QLabel(rowLabelText)
        rowLabel.setStyleSheet(f"color:{app.theme.muted};font-weight:700;")
        editor = QTextEdit(box)
        editor.setAcceptRichText(False)
        editor.setMinimumHeight(150)
        placeholderTokenEnum = resolveLocalizationTokenEnum(placeholderToken)
        placeholderText = localizationTokenText(app, placeholderTokenEnum) if placeholderTokenEnum is not None else app.localization.require(placeholderToken, app.language)  # // localized
        editor.setPlaceholderText(placeholderText)
        editor.setToolTip(localizationTokenText(app, CutiePyLocalizationTokenEnum.SILENT_SAY_APPLIES_ONLY_WHEN_THE_MESSAGE_IS_SENT_AND_STAYS_HIDDEN_UNLESS_CHAT_D))  # // localized
        editor.setPlainText(model.getSilentSay(enumValue) if hasattr(model, 'getSilentSay') else EMPTY_STRING)  # // localized dynamic model getter
        boxLayout.addWidget(rowLabel)
        boxLayout.addWidget(editor, 1)
        return box, editor

    def saveSilentSay(self):
        app = self.app
        try:
            for model in self.models:
                promptEditor = self.editors.get((model.name, AIModel.SILENT_SAY_PROMPT))
                autoEditor = self.editors.get((model.name, AIModel.SILENT_SAY_AUTOPROMPT))
                if hasattr(model, 'setSilentSay'):
                    model.setSilentSay(AIModel.SILENT_SAY_PROMPT, promptEditor.toPlainText() if promptEditor is not None else EMPTY_STRING)
                    model.setSilentSay(AIModel.SILENT_SAY_AUTOPROMPT, autoEditor.toPlainText() if autoEditor is not None else EMPTY_STRING)
            try:
                app.headerLabel.setText(localizationTokenText(app, CutiePyLocalizationTokenEnum.PREFERENCES_SAVED_STATUS))  # // localized
            except Exception as error:
                warnRuntime('SilentSayDialog.SaveSilentSay', error)
            self.statusLabel.setText(localizationTokenText(app, CutiePyLocalizationTokenEnum.PREFERENCES_SAVED))  # // localized
            self.accept()
        except Exception as error:
            self.statusLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.SAVE_FAILED).format(error=error))


class DatabaseSettingsDialog(DialogBase):
    def __init__(self, app, parent=None):
        super().__init__(app, modal=True, defaultW=620, defaultH=320, deleteOnClose=True)
        self.app = app
        try:
            self.setParent(parent or getattr(app, 'mainWindow', None))
        except Exception:
            pass
        self.setWindowTitle(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DATABASE_SETTINGS_TITLE))  # // localized
        layout = self.createRootLayout(margins=(18, 16, 18, 16), spacing=12)
        form = QFormLayout()
        self.hostEdit = QLineEdit(str(getattr(app, 'host', DB_HOST) or DB_HOST), self)  # // localized internal config default
        self.portEdit = QLineEdit(str(getattr(app, 'port', DB_PORT) or DB_PORT), self)  # // localized internal config default
        self.databaseEdit = QLineEdit(str(getattr(app, 'database', DB_NAME) or DB_NAME), self)  # // localized
        self.userEdit = QLineEdit(str(getattr(app, 'dbUserName', DB_USER) or DB_USER), self)  # // localized internal config default
        self.passwordEdit = QLineEdit(str(getattr(app, 'password', DB_PASS) or DB_PASS), self)  # // localized internal config default
        self.passwordEdit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DB_HOST_LABEL), self.hostEdit)  # // localized
        form.addRow(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DB_PORT_LABEL), self.portEdit)  # // localized
        form.addRow(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DB_DATABASE_LABEL), self.databaseEdit)  # // localized
        form.addRow(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DB_USER_LABEL), self.userEdit)  # // localized
        form.addRow(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.DB_PASSWORD_LABEL), self.passwordEdit)  # // localized
        layout.addLayout(form)
        _offlineNow = bool(getattr(app, 'offlineMode', False) or (runtimeSettingsValues().get('offline_mode', '0') == '1'))
        self.offlineCheck = QCheckBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OFFLINE_MODE_OLLAMA_ALL_MODELS, 'Work Offline — use Ollama for all AI models'), self)  # // localized
        self.offlineCheck.setChecked(_offlineNow)
        self.offlineCheck.toggled.connect(self._onOfflineToggled)
        layout.addWidget(self.offlineCheck)
        self.newRootPasswordEdit = QLineEdit('password', self)
        self.newRootPasswordEdit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('New Root Password', self.newRootPasswordEdit)
        buttonRow = QHBoxLayout()
        self.testButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.TEST_CONNECTION), self)  # // localized
        self.resetRootButton = QPushButton(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.RESET_MARIADB_ROOT_PASSWORD), self)  # // localized
        buttonRow.addWidget(self.testButton)
        buttonRow.addWidget(self.resetRootButton)
        layout.addLayout(buttonRow)
        self.statusLabel = QLabel(EMPTY_STRING, self)
        self.statusLabel.setWordWrap(True)
        layout.addWidget(self.statusLabel)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, parent=self)
        buttons.accepted.connect(self.saveAndAccept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.testButton.clicked.connect(self.testConnection)
        self.resetRootButton.clicked.connect(self.resetRootPassword)

    def payload(self):
        return {CutiePyDictKey.HOST: str(self.hostEdit.text() or EMPTY_STRING).strip() or DB_HOST,
            CutiePyDictKey.PORT: str(self.portEdit.text() or EMPTY_STRING).strip() or DB_PORT,
            CutiePyDictKey.DATABASE: str(self.databaseEdit.text() or EMPTY_STRING).strip() or DB_NAME,
            CutiePyDictKey.USER: str(self.userEdit.text() or EMPTY_STRING).strip() or DB_USER,
            CutiePyDictKey.PASSWORD: str(self.passwordEdit.text() or EMPTY_STRING),}

    def applyPayload(self, payload, save=False):
        db = dict(payload or {})
        if save:
            saveIniSection('mariadb', db)
        self.app.dbConnectPayloadOverride = dict(db)
        self.app.dbBackendOverride = 'mariadb'
        self.app.host = db.get('host', DB_HOST) or DB_HOST
        try:
            self.app.port = int(str(db.get('port', DB_PORT) or DB_PORT).strip() or DB_PORT)
        except Exception:
            self.app.port = int(DB_PORT)
        self.app.database = db.get('database', DB_NAME) or DB_NAME
        self.app.dbUserName = db.get('user', DB_USER) or DB_USER
        self.app.password = str(db.get('password', EMPTY_STRING) or EMPTY_STRING)
        self.app.refreshConfig()
        return db

    def _onOfflineToggled(self, checked):
        fields = [self.hostEdit, self.portEdit, self.databaseEdit, self.userEdit, self.passwordEdit]
        for w in fields:
            w.setEnabled(not checked)
        try:
            self.testButton.setEnabled(not checked)
        except Exception:
            pass

    def testConnection(self):
        payload = self.payload()
        traceDbFlow('DatabaseSettingsDialog.testConnection-click', host=payload.get('host', EMPTY_STRING), port=payload.get('port', EMPTY_STRING), user=payload.get('user', EMPTY_STRING), database=payload.get('database', EMPTY_STRING), password_len=len(str(payload.get('password', EMPTY_STRING) or EMPTY_STRING)))
        self.applyPayload(payload, save=False)
        originalDb = getattr(self.app, 'db', None)
        originalReady = bool(getattr(self.app, 'databaseReady', False))
        originalOffline = bool(getattr(self.app, 'dbOffline', False))
        originalReason = str(getattr(self.app, 'dbOfflineReason', EMPTY_STRING) or EMPTY_STRING)
        originalBackendOverride = str(getattr(self.app, 'dbBackendOverride', EMPTY_STRING) or EMPTY_STRING)
        originalConnectOverride = dict(getattr(self.app, 'dbConnectPayloadOverride', {}) or {})
        try:
            ok = self.app.validateDatabaseConnection(force=True, warnOnFailure=True)
            if ok:
                self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.CONNECTION_SUCCEEDED))  # // localized
                traceDbFlow('DatabaseSettingsDialog.testConnection-success')
            else:
                reason = str(getattr(self.app, 'dbOfflineReason', EMPTY_STRING) or localizationTokenText(self.app, CutiePyLocalizationTokenEnum.CONNECTION_FAILED))
                self.statusLabel.setText(reason)  # // localized
                traceDbFlow('DatabaseSettingsDialog.testConnection-failed', reason=reason)
            return ok
        finally:
            try:
                if getattr(self.app, 'db', None) is not None and getattr(self.app, 'db', None) is not originalDb:
                    self.app.db.close()
            except Exception:
                pass
            self.app.db = originalDb
            self.app.databaseReady = originalReady
            self.app.dbOffline = originalOffline
            self.app.dbOfflineReason = originalReason
            self.app.dbBackendOverride = originalBackendOverride
            self.app.dbConnectPayloadOverride = dict(originalConnectOverride)
            self.app.refreshConfig()

    def resetRootPassword(self):
        host = str(self.hostEdit.text() or EMPTY_STRING).strip() or DB_HOST
        try:
            port = int(str(self.portEdit.text() or EMPTY_STRING).strip() or DB_PORT)
        except Exception:
            port = int(DB_PORT)
        user = str(self.userEdit.text() or EMPTY_STRING).strip() or 'root'
        currentPassword = str(self.passwordEdit.text() or EMPTY_STRING)
        if user.lower() != 'root':
            self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_RESET_ONLY_WORKS_WHEN_USER_IS_ROOT))  # // localized
            return
        newPassword = str(self.newRootPasswordEdit.text() or 'password')
        traceDbFlow('DatabaseSettingsDialog.resetRootPassword-click', host=host, port=port, user=user, password_len=len(str(currentPassword or EMPTY_STRING)), new_password_len=len(newPassword))
        if not newPassword:
            self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.NEW_PASSWORD_CANNOT_BE_EMPTY))  # // localized
            return
        try:
            changed = mariaAdminChangeRootPassword(
                host=host,
                port=port,
                user=user,
                password=currentPassword,
                newPassword=newPassword,
            )
            if changed <= 0:
                raise RuntimeError(localizationTokenText(None, CutiePyLocalizationTokenEnum.NO_ROOT_ACCOUNT_VARIANTS_COULD_BE_UPDATED_WITH_THE_CURRENT_CREDENTIALS))
            self.passwordEdit.setText(newPassword)
            self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_UPDATED_CLICK_SAVE_TO_STORE_THE_NEW_PASSWORD_FOR_APPLICATION))  # // localized
        except Exception as error:
            self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_RESET_FAILED).format(error=error))  # // localized

    def saveAndAccept(self):
        offline = self.offlineCheck.isChecked()
        self.app.offlineMode = offline
        try:
            rs = loadRuntimeSettingsFile()
            rs.setdefault('settings', {})['offline_mode'] = '1' if offline else '0'
            saveRuntimeSettingsFile(rs)
        except Exception:
            pass
        if not offline:
            payload = self.payload()
            self.applyPayload(payload, save=True)
        try:
            applyOfflineMode(self.app, offline)
        except Exception:
            pass
        self.accept()




class UsersDialog(DialogBase):
    def __init__(self, app):
        super().__init__(app, modal=True, defaultW=760, defaultH=540, deleteOnClose=True)
        DebuggerBridge.get().beat('INIT', 'UsersDialog')
        self.app = app
        self.user = getattr(app, 'user', None)
        self.modelHeaders = list(getattr(app, 'modelHeaders', []) or [])
        self.setWindowTitle(localizationLabelText(app, CutiePyLocalizationLabelsEnum.USERS_WINDOW))
        self.buildUi()

    def buildUi(self):
        app = self.app
        outer = self.createRootLayout()
        outer.addWidget(self.createTitleLabel(localizationMenuText(app, CutiePyLocalizationMenuTextEnum.USERS)))
        outer.addWidget(self.createSubtitleLabel(localizationTokenText(app, CutiePyLocalizationTokenEnum.EDIT_THE_ACTIVE_APPLICATION_USER_CONTACT_INFO_AND_PROVIDER_API_KEYS)))  # // localized
        topRow = QHBoxLayout()
        topRow.setSpacing(12)
        topRow.addWidget(self.buildIdentityBox(), 1)
        topRow.addWidget(self.buildProviderBox(), 1)
        outer.addLayout(topRow)
        self.statusLabel = self.createStatusLabel()
        outer.addWidget(self.statusLabel)
        self.buttons = self.createDialogButtons()
        self.buttons.accepted.connect(self.saveUsers)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)

    def buildIdentityBox(self):
        app = self.app
        box = QGroupBox(localizationLabelText(app, CutiePyLocalizationLabelsEnum.IDENTITY))
        layout = QFormLayout(box)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)
        self.userNameEdit = QLineEdit(app.settings.get('user_name', getattr(self.user, DICT_NAME, 'Me')))  # // localized
        self.userNameEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.ME))
        self.userEmailEdit = QLineEdit(app.settings.get('user_email', getattr(self.user, 'email', EMPTY_STRING)))  # // localized internal settings key
        self.userEmailEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.TRENTTOMPKINS_GMAIL_COM))
        layout.addRow(localizationTokenText(app, CutiePyLocalizationTokenEnum.USER_NAME_LABEL), self.userNameEdit)  # // localized
        layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.EMAIL_LABEL), self.userEmailEdit)
        return box

    def buildProviderBox(self):
        app = self.app
        box = QGroupBox(localizationLabelText(app, CutiePyLocalizationLabelsEnum.API_KEYS))
        layout = QFormLayout(box)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)
        self.openAiKeyEdit = QLineEdit(app.settings.get('openai_api_key', EMPTY_STRING))  # // localized internal settings key
        self.openAiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.openAiKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.SK))
        self.geminiKeyEdit = QLineEdit(app.settings.get('gemini_api_key', EMPTY_STRING))  # // localized internal settings key
        self.geminiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.geminiKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.AIZA))
        self.claudeKeyEdit = QLineEdit(app.settings.get('anthropic_api_key', EMPTY_STRING))  # // localized internal settings key
        self.claudeKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.claudeKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.SK_ANT))
        self.azureEndpointEdit = QLineEdit(app.settings.get('azure_openai_endpoint', EMPTY_STRING))
        self.azureEndpointEdit.setPlaceholderText('https://<resource>.openai.azure.com')  # // localized
        self.azureDeploymentEdit = QLineEdit(app.settings.get('azure_openai_deployment', app.settings.get('azure_model_choice', EMPTY_STRING)))
        self.azureDeploymentEdit.setPlaceholderText('Azure deployment name')  # // localized
        self.azureKeyEdit = QLineEdit(app.settings.get('azure_openai_api_key', app.settings.get('azure_openai_key', EMPTY_STRING)))
        self.azureKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.azureKeyEdit.setPlaceholderText('Azure OpenAI API key')  # // localized
        self.ollamaHostEdit = QLineEdit(app.settings.get('ollama_host', ollamaBaseUrl(app)))
        self.ollamaModelCombo = QComboBox(box)
        currentOllamaModel = str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or ollamaModelName(app)).strip()
        ollamaModels = list(ollamaListInstalledModels(app, allowNetwork=False, forceRefresh=False) or [])
        if currentOllamaModel and currentOllamaModel not in ollamaModels:
            ollamaModels.insert(0, currentOllamaModel)
        if not ollamaModels:
            ollamaModels = [currentOllamaModel or 'gpt-oss:20b']
        for name in ollamaModels:
            value = str(name or EMPTY_STRING).strip()
            if value:
                self.ollamaModelCombo.addItem(value, value)
        if currentOllamaModel:
            idx = self.ollamaModelCombo.findData(currentOllamaModel)
            if idx >= 0:
                self.ollamaModelCombo.setCurrentIndex(idx)
        layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.OPENAI_LABEL), self.openAiKeyEdit)
        layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.GEMINI_LABEL), self.geminiKeyEdit)
        layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.CLAUDE_LABEL), self.claudeKeyEdit)
        layout.addRow('Azure Endpoint:', self.azureEndpointEdit)
        layout.addRow('Azure Deployment:', self.azureDeploymentEdit)
        layout.addRow('Azure API Key:', self.azureKeyEdit)
        layout.addRow('Ollama Host:', self.ollamaHostEdit)
        layout.addRow('Ollama Model:', self.ollamaModelCombo)
        return box

    def saveUsers(self):
        app = self.app
        try:
            user = cast(Any, self.user)
            user.name = str(self.userNameEdit.text().strip() or localizationInputText(app, CutiePyLocalizationInputsEnum.ME))
            app.user.email = str(self.userEmailEdit.text().strip())
            app.user.openAiApiKey = str(self.openAiKeyEdit.text().strip())
            app.user.geminiApiKey = str(self.geminiKeyEdit.text().strip())
            app.user.anthropicApiKey = str(self.claudeKeyEdit.text().strip())
            user.save(app.settings)
            if hasattr(self, 'azureEndpointEdit'):
                app.settings.set('azure_openai_endpoint', str(self.azureEndpointEdit.text().strip()), 'Azure OpenAI Endpoint')
            if hasattr(self, 'azureDeploymentEdit'):
                app.settings.set('azure_openai_deployment', str(self.azureDeploymentEdit.text().strip()), 'Azure OpenAI Deployment')
                app.settings.set('azure_model_choice', str(self.azureDeploymentEdit.text().strip()), 'Azure OpenAI Model/Deployment')
            if hasattr(self, 'azureKeyEdit'):
                app.settings.set('azure_openai_api_key', str(self.azureKeyEdit.text().strip()), 'Azure OpenAI API Key')
            if hasattr(self, 'ollamaHostEdit'):
                app.settings.set('ollama_host', str(self.ollamaHostEdit.text().strip() or 'http://127.0.0.1:11434'))
            if hasattr(self, 'ollamaModelCombo'):
                app.settings.set('ollama_model_choice', str(self.ollamaModelCombo.currentData() or self.ollamaModelCombo.currentText() or ollamaModelName(app) or 'gpt-oss:20b'))
            refreshRuntimeSettings()
            try:
                self.app.initLoadKeysPhase(force=True, source='users-dialog-save')
                for model in app.models:
                    model.refreshDisabledState()
            except Exception as error:
                warnRuntime('UsersDialog.SaveUsers', error)
            try:
                for index, model in enumerate(app.models):
                    if index < len(self.modelHeaders) and app.modelHeaders[index] is not None:
                        app.modelHeaders[index].setText(app.modelSubheaderText(model))
                app.mainWindow.setWindowTitle(localizationKeyText(app, CutiePyLocalizationTokenEnum.UI_MAIN_WINDOW_TITLE, 'CutiePie'))  # // localized
            except Exception as error:
                warnRuntime('UsersDialog.SaveUsers', error)
            try:
                app.headerLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.USERS_SAVED_STATUS))
            except Exception as error:
                warnRuntime('UsersDialog.SaveUsers', error)
            self.statusLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.USERS_SAVED))
            self.accept()
        except Exception as error:
            self.statusLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.SAVE_FAILED).format(error=error))





class ModelSelectionDialog(DialogBase):
    def __init__(self, app, providerFocus: str = EMPTY_STRING, reason: str = EMPTY_STRING):
        super().__init__(app, modal=True, defaultW=720, defaultH=520, deleteOnClose=True)
        self.app = app
        self.providerFocus = normalizeProviderKeyForSelection(providerFocus)
        self.reason = str(reason or EMPTY_STRING)
        self.providerCombos = {}
        self.setWindowTitle('Select Chat Models')  # // localized
        self.buildUi()

    def buildUi(self):
        outer = self.createRootLayout()
        outer.addWidget(self.createTitleLabel('Select Chat Models'))
        outer.addWidget(self.createSubtitleLabel(self.reason or 'Choose the active model/deployment for each chat pane.'))
        box = QGroupBox('Current chat model selections')  # // localized
        form = QFormLayout(box)
        form.setContentsMargins(12, 16, 12, 12)
        form.setSpacing(10)
        for providerKey, label, _enumValue in self.app.providerMenuItems():
            providerNorm = normalizeProviderKeyForSelection(providerKey)
            combo = QComboBox(box)
            combo.setEditable(False)
            rows = list(self.app.providerModelRows(providerNorm) or [])
            current = str(self.app.activeModelChoice(providerNorm) or EMPTY_STRING).strip()
            if not rows:
                combo.addItem('(no models found yet)', EMPTY_STRING)  # // localized
            else:
                seen = set()
                for display, api, isDefault in rows:
                    apiText = str(api or display or EMPTY_STRING).strip()
                    if not apiText or apiText in seen:
                        continue
                    seen.add(apiText)
                    combo.addItem(str(display or apiText), apiText)
                if current and current not in seen:
                    combo.insertItem(0, current, current)
            idx = combo.findData(current)
            if idx < 0 and current:
                idx = combo.findText(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            form.addRow(str(label), combo)
            self.providerCombos[providerNorm] = combo
        outer.addWidget(box)
        status = self.createStatusLabel(EMPTY_STRING)
        fetch_error = str(getattr(self.app, 'azureDeploymentFetchError', EMPTY_STRING) or EMPTY_STRING)
        if fetch_error:
            status.setText(f'Azure deployment discovery warning: {fetch_error}')
        outer.addWidget(status)
        buttons = self.createDialogButtons(saveText='Use Selected Models', cancelText='Cancel')
        refreshButton = QPushButton('Refresh Azure Deployments')  # // localized
        refreshButton.clicked.connect(self.refreshAzureDeployments)
        try:
            buttons.addButton(refreshButton, QDialogButtonBox.ButtonRole.ActionRole)
        except Exception:
            outer.addWidget(refreshButton)
        buttons.accepted.connect(self.acceptSelections)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        focusCombo = self.providerCombos.get(self.providerFocus)
        if focusCombo is not None:
            QTimer.singleShot(0, focusCombo.setFocus)

    def refreshAzureDeployments(self):
        try:
            menu = getattr(self.app, 'menu', None)
            if menu is not None and hasattr(menu, '_retryAzureDeploymentFetch'):
                menu._retryAzureDeploymentFetch()
            self.app.headerLabel.setText('Refreshing Azure deployments…')  # // localized
        except Exception as error:
            warnRuntime('ModelSelectionDialog.refreshAzureDeployments', error)

    def acceptSelections(self):
        try:
            for providerKey, combo in self.providerCombos.items():
                value = str(combo.currentData() or combo.currentText() or EMPTY_STRING).strip()
                if value and not value.startswith('('):
                    self.app.setProviderModel(providerKey, value)
            self.app.refreshModelMenuChecks()
            self.app.refreshChatModelAvailability()
            self.accept()
        except Exception as error:
            warnRuntime('ModelSelectionDialog.acceptSelections', error)


class PreferencesDialog(DialogBase):
    def __init__(self, app, visibleSection: str = ModalSectionEnum.ALL.value, providerFocus: str = EMPTY_STRING):
        super().__init__(app, modal=True, defaultW=760, defaultH=560, deleteOnClose=True)
        self.app = app
        self.visibleSection = normalizeModalSection(visibleSection)
        self.providerFocus = normalizeProviderName(str(providerFocus or EMPTY_STRING))
        self._apiFieldRows = []
        self.setWindowTitle('Preferences')  # // localized
        self.buildUi()

    def buildUi(self):
        app = self.app
        outer = self.createRootLayout()
        outer.addWidget(self.createTitleLabel('Preferences'))
        outer.addWidget(self.createSubtitleLabel('General application preferences, startup behavior, and provider/API key settings.'))

        startupPanel = QGroupBox('Startup')  # // localized
        self.startupPanel = startupPanel
        startupForm = QFormLayout(startupPanel)
        startupForm.setContentsMargins(12, 16, 12, 12)
        startupForm.setSpacing(10)
        self.showHelpCenterAtStartupCheck = QCheckBox('Show Help Center at startup')  # // localized
        self.showHelpCenterAtStartupCheck.setChecked(str(app.settings.get('show_help_center', '0') or '0') == '1')
        self.showHelpCenterAtStartupCheck.stateChanged.connect(self._persistShowHelpCenterSetting)
        startupForm.addRow(self.showHelpCenterAtStartupCheck)
        outer.addWidget(startupPanel)

        apiPanel = QGroupBox('API Keys and Providers')  # // localized
        self.apiPanel = apiPanel
        self.apiKeysForm = QFormLayout(apiPanel)
        self.apiKeysForm.setContentsMargins(12, 16, 12, 12)
        self.apiKeysForm.setSpacing(10)
        self.openAiKeyEdit = QLineEdit(app.settings.get('openai_api_key', EMPTY_STRING))
        self.openAiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.geminiKeyEdit = QLineEdit(app.settings.get('gemini_api_key', EMPTY_STRING))
        self.geminiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.claudeKeyEdit = QLineEdit(app.settings.get('anthropic_api_key', EMPTY_STRING))
        self.claudeKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.azureEndpointEdit = QLineEdit(app.settings.get('azure_openai_endpoint', EMPTY_STRING))
        self.azureEndpointEdit.setPlaceholderText('https://<resource>.openai.azure.com')  # // localized
        self.azureDeploymentEdit = QLineEdit(app.settings.get('azure_openai_deployment', app.settings.get('azure_model_choice', EMPTY_STRING)))
        self.azureDeploymentEdit.setPlaceholderText('Azure deployment name')  # // localized
        self.azureKeyEdit = QLineEdit(app.settings.get('azure_openai_api_key', app.settings.get('azure_openai_key', EMPTY_STRING)))
        self.azureKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ollamaHostEdit = QLineEdit(app.settings.get('ollama_host', ollamaBaseUrl(app)))
        self.ollamaModelCombo = QComboBox(apiPanel)
        self._populateOllamaModels()
        self._addApiRow('openai', 'OpenAI API Key:', self.openAiKeyEdit)
        self._addApiRow('gemini', 'Gemini API Key:', self.geminiKeyEdit)
        self._addApiRow('claude', 'Claude API Key:', self.claudeKeyEdit)
        self._addApiRow('azure', 'Azure Endpoint:', self.azureEndpointEdit)
        self._addApiRow('azure', 'Azure Deployment:', self.azureDeploymentEdit)
        self._addApiRow('azure', 'Azure API Key:', self.azureKeyEdit)
        self._addApiRow('ollama', 'Ollama Host:', self.ollamaHostEdit)
        self._addApiRow('ollama', 'Ollama Model:', self.ollamaModelCombo)
        outer.addWidget(apiPanel)
        if self.visibleSection != ModalSectionEnum.API_KEYS.value:
            apiButtonRow = QHBoxLayout()
            apiButtonRow.addStretch(1)
            self.apiKeysOnlyButton = QPushButton('API Keys…')  # // localized
            self.apiKeysOnlyButton.clicked.connect(lambda _=False: self.app.openApiKeys(self.providerFocus or EMPTY_STRING))
            apiButtonRow.addWidget(self.apiKeysOnlyButton)
            outer.addLayout(apiButtonRow)

        self.statusLabel = self.createStatusLabel()
        outer.addWidget(self.statusLabel)
        self.buttons = self.createDialogButtons('Save', 'Close')
        self.buttons.accepted.connect(self.savePreferences)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)
        self.applyVisibleSection()

    def _addApiRow(self, providerKey: str, labelText: str, widget):
        self.apiKeysForm.addRow(labelText, widget)
        labelWidget = self.apiKeysForm.labelForField(widget)
        self._apiFieldRows.append({CutiePyDictKey.PROVIDER: normalizeProviderName(providerKey), CutiePyDictKey.LABEL: labelWidget, CutiePyDictKey.WIDGET: widget})
        return widget

    def _setRowVisible(self, row: dict, visible: bool):
        labelWidget = row.get(CutiePyDictKey.LABEL)
        fieldWidget = row.get(CutiePyDictKey.WIDGET)
        for widget in (labelWidget, fieldWidget):
            if widget is None:
                continue
            try:
                widget.setVisible(bool(visible))
            except Exception:
                pass

    def applyVisibleSection(self):
        section = normalizeModalSection(getattr(self, 'visibleSection', ModalSectionEnum.ALL.value))
        provider = normalizeProviderName(getattr(self, 'providerFocus', EMPTY_STRING))
        startupVisible = section != ModalSectionEnum.API_KEYS.value
        try:
            self.startupPanel.setVisible(startupVisible)
        except Exception:
            pass
        try:
            self.apiPanel.setTitle('API Keys' if section == ModalSectionEnum.API_KEYS.value else 'API Keys and Providers')
        except Exception:
            pass
        for row in list(getattr(self, '_apiFieldRows', []) or []):
            providerKey = normalizeProviderName(str(row.get(CutiePyDictKey.PROVIDER, EMPTY_STRING) or EMPTY_STRING))
            visible = True
            if section == ModalSectionEnum.API_KEYS.value and provider:
                visible = providerKey == provider
            self._setRowVisible(row, visible)
        self.focusProviderField()

    def focusProviderField(self):
        provider = normalizeProviderName(getattr(self, 'providerFocus', EMPTY_STRING))
        if not provider:
            return
        for row in list(getattr(self, '_apiFieldRows', []) or []):
            if normalizeProviderName(str(row.get(CutiePyDictKey.PROVIDER, EMPTY_STRING) or EMPTY_STRING)) != provider:
                continue
            widget = row.get(CutiePyDictKey.WIDGET)
            try:
                if widget is not None and bool(widget.isVisible()):
                    widget.setFocus()
                    return
            except Exception:
                continue

    def _populateOllamaModels(self):
        app = self.app
        current = str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or ollamaModelName(app)).strip()
        names = list(ollamaListInstalledModels(app, allowNetwork=False, forceRefresh=False) or [])
        if current and current not in names:
            names.insert(0, current)
        if not names:
            names = [current or 'gpt-oss:20b']
        self.ollamaModelCombo.clear()
        for name in names:
            value = str(name or EMPTY_STRING).strip()
            if value:
                self.ollamaModelCombo.addItem(value, value)
        if current:
            idx = self.ollamaModelCombo.findData(current)
            if idx >= 0:
                self.ollamaModelCombo.setCurrentIndex(idx)

    def _persistShowHelpCenterSetting(self, *_args):
        checked = bool(self.showHelpCenterAtStartupCheck.isChecked())
        target_value = '1' if checked else '0'
        traceSettingsFlow('PreferencesDialog.showHelpCenter-click', key='show_help_center', checked=checked, value=target_value)
        traceSettingsFlow('PreferencesDialog.persistShowHelpCenter-enter', key='show_help_center', value=target_value)
        try:
            self.app.settings.set('show_help_center', target_value, 'Show Help Center on startup')
            persisted = str(self.app.settings.get('show_help_center', EMPTY_STRING) or EMPTY_STRING)
            self.statusLabel.setText(f'Saved show_help_center = {persisted}')
            traceSettingsFlow('PreferencesDialog.persistShowHelpCenter-exit', key='show_help_center', persisted=persisted)
        except Exception as error:
            self.statusLabel.setText(f'Save failed: {type(error).__name__}: {error}')
            traceSettingsFlow('PreferencesDialog.persistShowHelpCenter-error', key='show_help_center', error=type(error).__name__, message=str(error))
            raise

    def savePreferences(self):
        app = self.app
        try:
            self._persistShowHelpCenterSetting()
            app.settings.set('openai_api_key', str(self.openAiKeyEdit.text().strip()), 'OpenAI API Key')
            app.settings.set('gemini_api_key', str(self.geminiKeyEdit.text().strip()), 'Gemini API Key')
            app.settings.set('anthropic_api_key', str(self.claudeKeyEdit.text().strip()), 'Claude API Key')
            app.settings.set('azure_openai_endpoint', str(self.azureEndpointEdit.text().strip()), 'Azure OpenAI Endpoint')
            app.settings.set('azure_openai_deployment', str(self.azureDeploymentEdit.text().strip()), 'Azure OpenAI Deployment')
            app.settings.set('azure_model_choice', str(self.azureDeploymentEdit.text().strip()), 'Azure OpenAI Model/Deployment')
            app.settings.set('azure_openai_api_key', str(self.azureKeyEdit.text().strip()), 'Azure OpenAI API Key')
            app.settings.set('ollama_host', str(self.ollamaHostEdit.text().strip() or 'http://127.0.0.1:11434'), 'Ollama Host')
            app.settings.set('ollama_model_choice', str(self.ollamaModelCombo.currentData() or self.ollamaModelCombo.currentText() or ollamaModelName(app) or 'gpt-oss:20b'), 'Ollama Model')
            try:
                refreshRuntimeSettings()
            except Exception as error:
                warnRuntime('PreferencesDialog.refreshRuntimeSettings', error)
            try:
                self.app.initLoadKeysPhase(force=True, source='preferences-save')
            except Exception as error:
                warnRuntime('PreferencesDialog.initLoadKeysPhase', error)
            try:
                for model in list(getattr(app, 'models', []) or []):
                    provider = normalizeProviderName(str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
                    if provider == 'ollama':
                        model.displayName = str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or ollamaModelName(app) or 'Ollama')
                        model.key = str(app.settings.get('ollama_host', ollamaBaseUrl(app)) or ollamaBaseUrl(app))
                    elif provider in ('azure', 'azureopenai', 'copilot'):
                        azureSettings = traceAzureSettings(app, source='preferences-refresh')
                        model.displayName = 'Azure OpenAI'
                        model.key = str(azureSettings.get('api_key', EMPTY_STRING) or EMPTY_STRING)
                    model.refreshDisabledState(refreshMenu=False)
            except Exception as error:
                warnRuntime('PreferencesDialog.refreshModels', error)
            try:
                self.app.refreshModelMenuChecks()
            except Exception as error:
                warnRuntime('PreferencesDialog.refreshModelMenuChecks', error)
            self.statusLabel.setText('Preferences saved.')  # // localized
            self.accept()
        except Exception:
            raise


class PromptMacrosDialog(DialogBase):
    def __init__(self, app):
        super().__init__(app, modal=True, defaultW=900, defaultH=560, deleteOnClose=True)
        DebuggerBridge.get().beat('INIT', 'PromptMacrosDialog')
        self.app = app
        self.rows = list(Prompt.Macros.stringFactory.editorRows() or [])
        self.isLoadingRow = False
        self.setWindowTitle(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PROMPT_MACROS_TITLE, 'Prompt Macros'))  # // localized
        self.buildUi()
        self.bindSignals()
        self.refreshList(0)

    def buildUi(self):
        outer = self.createRootLayout()
        outer.addWidget(self.createTitleLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PROMPT_MACROS_TITLE, 'Prompt Macros')))  # // localized
        outer.addWidget(self.createSubtitleLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PROMPT_MACROS_SUBTITLE, 'Flat Qt list editor for prompt shortcuts. Add, delete, enable, disable, and reorder meaning by editing the shortcut and replacement.')))  # // localized
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self.buildListBox(), 1)
        body.addWidget(self.buildEditorBox(), 2)
        outer.addLayout(body, 1)
        self.statusLabel = self.createStatusLabel()
        outer.addWidget(self.statusLabel)
        self.buttons = self.createDialogButtons(localizationKeyText(self, CutiePyLocalizationTokenEnum.SAVE, 'Save'), localizationKeyText(self, CutiePyLocalizationTokenEnum.CANCEL, 'Cancel'))  # // localized
        outer.addWidget(self.buttons)

    def buildListBox(self):
        box = QGroupBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_MACROS_GROUP_TITLE, 'Macros'))  # // localized
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(8)
        self.macroList = QListWidget()
        self.macroList.setAlternatingRowColors(True)
        layout.addWidget(self.macroList, 1)
        buttonsRow = QHBoxLayout()
        self.addButton = QPushButton(localizationKeyText(self, CutiePyLocalizationTokenEnum.ADD, 'Add'))  # // localized
        self.deleteButton = QPushButton(localizationKeyText(self, CutiePyLocalizationTokenEnum.DELETE, 'Delete'))  # // localized
        buttonsRow.addWidget(self.addButton)
        buttonsRow.addWidget(self.deleteButton)
        buttonsRow.addStretch(1)
        layout.addLayout(buttonsRow)
        return box

    def buildEditorBox(self):
        box = QGroupBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_MACRO_EDITOR_TITLE, 'Macro Editor'))  # // localized
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)
        form = QFormLayout()
        self.shortcutEdit = QLineEdit()
        self.shortcutEdit.setPlaceholderText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_MACRO_SHORTCUT_EXAMPLE, 'Example: ~t or ~fire'))  # // localized
        self.enabledCheck = QCheckBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.ENABLED, 'Enabled'))  # // localized
        self.enabledCheck.setChecked(True)
        self.replacementEdit = QPlainTextEdit()
        self.replacementEdit.setPlaceholderText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_REPLACEMENT_TEXT_OR_UNICODE_CHARACTER, 'Replacement text or Unicode character'))  # // localized
        self.replacementEdit.setMinimumHeight(220)
        self.previewLabel = QLabel(EMPTY_STRING)
        self.previewLabel.setWordWrap(True)
        self.previewLabel.setStyleSheet(f"color:{self.app.theme.muted};")
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SHORTCUT_LABEL, 'Shortcut'), self.shortcutEdit)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_STATE_LABEL, 'State'), self.enabledCheck)  # // localized
        form.addRow(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_REPLACEMENT_LABEL, 'Replacement'), self.replacementEdit)  # // localized
        layout.addLayout(form)
        layout.addWidget(self.previewLabel)
        return box

    def bindSignals(self):
        signal_slots = (
            (self.macroList.currentRowChanged, self.loadCurrentRow),
            (self.shortcutEdit.textChanged, self.commitCurrentRow),
            (self.shortcutEdit.textChanged, self.updatePreview),
            (self.replacementEdit.textChanged, self.commitCurrentRow),
            (self.replacementEdit.textChanged, self.updatePreview),
            (self.enabledCheck.toggled, self.commitCurrentRow),
            (self.enabledCheck.toggled, self.updatePreview),
            (self.addButton.clicked, self.addRow),
            (self.deleteButton.clicked, self.deleteRow),
            (self.buttons.accepted, self.saveRows),
            (self.buttons.rejected, self.reject),
        )
        for signal, slot in signal_slots:
            signal.connect(slot)

    def rowText(self, row: dict) -> str:
        shortcut = str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING)
        replacement = str(row.get(DICT_REPLACEMENT, EMPTY_STRING) or EMPTY_STRING).replace('\n', ' ⏎ ').strip()
        if len(replacement) > 40:
            replacement = replacement[:37] + '...'
        prefix = EMPTY_STRING if int(row.get(DICT_ENABLED, 1) or 0) else '[off] '
        return f"{prefix}{shortcut} → {replacement}" if shortcut else '(new macro)'

    def refreshList(self, selectIndex: int | None = None):
        currentIndex = self.macroList.currentRow()
        self.macroList.clear()
        for row in self.rows:
            self.macroList.addItem(self.rowText(row))
        if not self.rows:
            self.isLoadingRow = True
            self.shortcutEdit.clear()
            self.replacementEdit.setPlainText(EMPTY_STRING)
            self.enabledCheck.setChecked(True)
            self.previewLabel.setText(EMPTY_STRING)
            self.isLoadingRow = False
            return
        if selectIndex is None:
            selectIndex = currentIndex if currentIndex >= 0 else 0
        selectIndex = max(0, min(int(selectIndex or 0), len(self.rows) - 1))
        self.macroList.setCurrentRow(selectIndex)

    def updatePreview(self):
        if self.isLoadingRow:
            return
        shortcut = self.shortcutEdit.text().strip()
        replacement = self.replacementEdit.toPlainText()
        enabled = self.enabledCheck.isChecked()
        if not shortcut:
            self.previewLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_ENTER_SHORTCUT_EXAMPLE, 'Enter a shortcut like ~t, ~fire, or ~|.'))  # // localized
            return
        status = localizationKeyText(self, CutiePyLocalizationTokenEnum.ENABLED_LABEL, 'Enabled') if enabled else localizationKeyText(self, CutiePyLocalizationTokenEnum.DISABLED, 'Disabled')
        self.previewLabel.setText(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_MACRO_PREVIEW, 'Preview: {shortcut} → {replacement}   [{status}]', shortcut=shortcut, replacement=(replacement or localizationKeyText(self, CutiePyLocalizationTokenEnum.EMPTY, '(empty)')), status=status))  # // localized

    def loadCurrentRow(self, index: int):
        self.isLoadingRow = True
        try:
            if index < 0 or index >= len(self.rows):
                self.shortcutEdit.clear()
                self.replacementEdit.setPlainText(EMPTY_STRING)
                self.enabledCheck.setChecked(True)
                self.previewLabel.setText(EMPTY_STRING)
                return
            row = self.rows[index]
            self.shortcutEdit.setText(str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING))  # // localized
            self.replacementEdit.setPlainText(str(row.get(DICT_REPLACEMENT, EMPTY_STRING) or EMPTY_STRING))  # // localized internal workflow replacement value
            self.enabledCheck.setChecked(bool(int(row.get(DICT_ENABLED, 1) or 0)))
        finally:
            self.isLoadingRow = False
            self.updatePreview()

    def commitCurrentRow(self):
        if self.isLoadingRow:
            return
        index = self.macroList.currentRow()
        if index < 0 or index >= len(self.rows):
            return
        self.rows[index][DICT_SHORTCUT] = self.shortcutEdit.text().strip()
        self.rows[index][DICT_REPLACEMENT] = self.replacementEdit.toPlainText()
        self.rows[index][DICT_ENABLED] = 1 if self.enabledCheck.isChecked() else 0
        self.rows[index]['sortOrder'] = index
        item = self.macroList.item(index)
        if item is not None:
            item.setText(self.rowText(self.rows[index]))
        self.updatePreview()

    def addRow(self):
        self.commitCurrentRow()
        self.rows.append({DICT_SHORTCUT: EMPTY_STRING, DICT_REPLACEMENT: EMPTY_STRING, DICT_ENABLED: 1, CutiePyDictKey.SORT_ORDER: len(self.rows)})
        self.refreshList(len(self.rows) - 1)
        self.shortcutEdit.setFocus()

    def deleteRow(self):
        index = self.macroList.currentRow()
        if index < 0 or index >= len(self.rows):
            return
        del self.rows[index]
        for rowIndex, row in enumerate(self.rows):
            row['sortOrder'] = rowIndex
        self.refreshList(min(index, len(self.rows) - 1))

    def saveRows(self):
        self.commitCurrentRow()
        normalized = []
        seen = set()
        for index, row in enumerate(self.rows):
            shortcut = str(row.get(DICT_SHORTCUT, EMPTY_STRING) or EMPTY_STRING).strip()
            if not shortcut or shortcut in seen:
                continue
            seen.add(shortcut)
            normalized.append({DICT_SHORTCUT: shortcut,
                DICT_REPLACEMENT: str(row.get(DICT_REPLACEMENT, EMPTY_STRING) or EMPTY_STRING),
                DICT_ENABLED: 1 if int(row.get(DICT_ENABLED, 1) or 0) else 0,
                CutiePyDictKey.SORT_ORDER: index,})
        promptMacrosReplaceAll(normalized)
        self.statusLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PROMPT_MACROS_SAVED, 'Prompt macros saved.'))  # // localized
        self.accept()


class UpwardComboBox(QComboBox):
    def showPopup(self):
        super().showPopup()
        try:
            popup = self.view().window() if hasattr(self, 'view') else None
            if popup is None:
                return
            geo = popup.geometry()
            origin = self.mapToGlobal(QPoint(0, 0))
            screen = QGuiCutiePy.screenAt(origin) or QGuiCutiePy.primaryScreen() or QCutiePy.primaryScreen()
            available = screen.availableGeometry() if screen is not None else QRect()
            targetX = origin.x()
            targetY = origin.y() - geo.height()
            if hasattr(available, 'top') and targetY < available.top():
                targetY = origin.y() + self.height()
            if hasattr(available, 'left') and hasattr(available, 'right') and (targetX + geo.width()) > available.right():
                targetX = max(available.left(), available.right() - geo.width() + 1)
            popup.move(targetX, targetY)
        except Exception as error:
            warnRuntime('UpwardComboBox.showPopup', error)

class HomeScreen:
    """Builds and owns the main CutiePie home screen layout.

    Instantiated in CutiePy.__init__:
        app.homeScreen = HomeScreen(app)

    Sets these attributes on app after build:
        header_label, chatSplitter, modelBoxes, modelHeaders,
        autoReadGroup, autoReadOffRadio, promptsPanel
    """

    def __init__(self, app):
        self.app = app
        self.build()

    def makeLanguageSelectorStyle(self):
        t = getattr(self.app, 'theme', None)
        bg = str(getattr(t, 'bg_input', '#111827') or '#111827')
        fg = str(getattr(t, 'input_text', getattr(t, 'text', '#f3f3f3')) or '#f3f3f3')
        border = str(getattr(t, 'divider', '#444444') or '#444444')
        accent = str(getattr(t, 'accent', '#74a7ff') or '#74a7ff')
        buttonText = str(getattr(t, 'button_text', '#ffffff') or '#ffffff')
        panel = str(getattr(t, 'bg_panel', getattr(t, 'panel', bg)) or bg)
        return (
            f"QComboBox#languageSelectorCombo{{background:{bg};color:{fg};border:1px solid {border};border-radius:8px;padding:6px 30px 6px 10px;min-width:220px;font-weight:600;}}"
            f"QComboBox#languageSelectorCombo:hover{{border-color:{accent};}}"
            f"QComboBox#languageSelectorCombo:focus{{border-color:{accent};}}"
            f"QComboBox#languageSelectorCombo::drop-down{{subcontrol-origin:padding;subcontrol-position:top right;width:26px;border-left:1px solid {border};background:{panel};border-top-right-radius:8px;border-bottom-right-radius:8px;}}"
            f"QComboBox#languageSelectorCombo::down-arrow{{width:0;height:0;border-left:4px solid transparent;border-right:4px solid transparent;border-top:6px solid {fg};margin-right:8px;}}"
            f"QComboBox#languageSelectorCombo QAbstractItemView{{background:{bg};color:{fg};selection-background-color:{accent};selection-color:{buttonText};border:1px solid {accent};outline:none;}}"
        )


    def populateLanguageSelector(self):
        combo = getattr(self, 'languageCombo', None) or getattr(self.app, 'languageCombo', None)
        if combo is None:
            return
        if getattr(self, '_languageSelectorPopulating', False):
            return
        self.languageSelectorPopulating = True
        defaultLanguage = getattr(self.app.localization, 'LANG_ENGLISH', 0)
        currentLanguage = getattr(self.app, 'language', defaultLanguage)
        current = int(self.app.localization.normalizeLanguage(currentLanguage))
        blocked = combo.blockSignals(True)
        try:
            orderedLanguages = list(self.app.localization.languageDisplayOrder())
            existingCount = combo.count()
            if existingCount != len(orderedLanguages):
                combo.clear()
                existingCount = 0
            if existingCount <= 0:
                for enumValue in orderedLanguages:
                    label = self.app.localization.languageChoiceLabel(enumValue)
                    flagName = self.app.localization.languageFlagName(enumValue)
                    try:
                        icon = self.app.theme.library.getEmbeddedSvgIcon(flagName, width=24, height=18)
                    except Exception:
                        icon = QIcon()
                    combo.addItem(icon, label, int(enumValue))
            else:
                for itemIndex, enumValue in enumerate(orderedLanguages):
                    label = self.app.localization.languageChoiceLabel(enumValue)
                    flagName = self.app.localization.languageFlagName(enumValue)
                    try:
                        icon = self.app.theme.library.getEmbeddedSvgIcon(flagName, width=24, height=18)
                    except Exception:
                        icon = QIcon()
                    if itemIndex < combo.count():
                        combo.setItemIcon(itemIndex, icon)
                        combo.setItemText(itemIndex, label)
                        combo.setItemData(itemIndex, int(enumValue))
            index = combo.findData(current)
            combo.setCurrentIndex(index if index >= 0 else 0)
        finally:
            combo.blockSignals(blocked)
            self.languageSelectorPopulating = False
        def applyStyle():
            try:
                combo.setStyleSheet(self.makeLanguageSelectorStyle())
            except Exception as error:
                warnRuntime('languageSelectorStyle', error)
        if bool(getattr(self.app, '_uiBuildComplete', False)) and bool(getattr(combo, 'parent', lambda: None)()):
            applyStyle()
        else:
            try:
                QTimer.singleShot(150, applyStyle)
            except Exception:
                applyStyle()
        try:
            print(f'[TRACE:language-selector] items={combo.count()}', file=sys.stderr, flush=True)
        except Exception:
            pass


    def onLanguageSelectorChanged(self, index):
        combo = getattr(self, 'languageCombo', None) or getattr(self.app, 'languageCombo', None)
        if combo is None or index < 0:
            return
        languageEnum = combo.itemData(index)
        if languageEnum is None:
            return
        languageEnum = self.app.localization.normalizeLanguage(languageEnum)
        if languageEnum == int(self.app.language):
            return
        self.app.setLanguage(languageEnum)


    def buildLanguageSelectorWidget(self, parent=None):
        host = QWidget(parent)
        host.setObjectName('languageSelectorHost')
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        globeLabel = QLabel()
        globeLabel.setObjectName('languageSelectorGlobe')
        globeIcon = self.app.theme.library.getEmbeddedSvgIcon('globe', width=18, height=18)
        globePixmap = globeIcon.pixmap(18, 18)
        if not globePixmap.isNull():
            globeLabel.setPixmap(globePixmap)
        combo = UpwardComboBox(host)
        combo.setObjectName('languageSelectorCombo')
        combo.setIconSize(QSize(24, 18))
        combo.setMinimumHeight(36)
        combo.currentIndexChanged.connect(self.onLanguageSelectorChanged)
        layout.addWidget(combo)
        layout.addWidget(globeLabel)
        layout.setStretch(0, 1)
        self.languageSelectorHost = host
        self.languageGlobeLabel = globeLabel
        self.languageCombo = combo
        self.app.languageSelectorHost = host
        self.app.languageGlobeLabel = globeLabel
        self.app.languageCombo = combo
        try:
            QTimer.singleShot(150, self.populateLanguageSelector)
        except Exception:
            self.populateLanguageSelector()
        return host


    def iconButtonStyle(self, bg: str = EMPTY_STRING, fg: str = EMPTY_STRING, disabled: bool = False, accentRound: bool = False) -> str:
        accent = str(bg or self.app.theme.accent or '#0B63CE')
        baseFg = str(fg or accent)
        radius = 4
        if disabled:
            accent = Color.brightness(accent, 55)
            baseFg = Color.brightness(baseFg, 55)
        return (
            f"QToolButton{{"
            f"background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #FCFEFF,stop:0.52 #EAF3FF,stop:1 #D4E4F8);"
            f"color:{baseFg};border:1px solid #B8C6DD;border-radius:{radius}px;"
            f"padding:2px;min-width:34px;max-width:34px;min-height:34px;max-height:34px;"
            f"}}"
            f"QToolButton:hover{{border:1px solid {accent};background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #CDE4FF);}}"
            f"QToolButton:pressed{{padding-top:4px;padding-bottom:0px;background:#BFD6F3;}}"
            f"QToolButton:disabled{{background:#E7ECF5;color:{Color.brightness(baseFg, 60)};border:1px solid #C8D1DF;}}"
        )


    def createIconButton(self, iconName: str, tooltip: str = EMPTY_STRING, bg: str = EMPTY_STRING, fg: str = EMPTY_STRING, disabled: bool = False, checkable: bool = False, accentRound: bool = False):
        button = QToolButton()
        button.setObjectName(f"iconButton_{str(iconName or 'button').replace('-', '_')}")
        button.setProperty('iconName', str(iconName or EMPTY_STRING))
        button.setAutoRaise(False)
        button.setCheckable(checkable)
        button.setIcon(self.app.theme.library.getSVGIcon(iconName, size=20))
        button.setIconSize(QSize(20, 20))
        Tooltips.set(button, iconName, tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(self.iconButtonStyle(bg, fg, disabled, accentRound=accentRound))
        return button


    def applyButtonTooltipsAndIcons(self, root=None) -> int:
        target = root or getattr(self.app, 'mainWindow', None)
        def iconProvider(name, size=18):
            return self.app.theme.library.getSVGIcon(name, size=size)
        applied = Tooltips.applyMissing(target, iconProvider=iconProvider)
        try:
            print(f'[TRACE:tooltips] applied_missing={applied}', flush=True)
        except Exception:
            pass
        return applied


    def traceChatButtonBinding(self, model, source: str = 'build'):
        try:
            inp = getattr(model, 'input', None)
            send = getattr(model, 'send_btn', None)
            print(
                f"[TRACE:chat-bind] source={source} provider={getattr(model, 'name', EMPTY_STRING)} "
                f"display={getattr(model, 'displayName', EMPTY_STRING)} send_btn={type(send).__name__ if send is not None else '<none>'} "
                f"input={type(inp).__name__ if inp is not None else '<none>'} disabled={int(bool(getattr(model, 'isDisabled', lambda: False)()))}",
                flush=True,
            )
        except Exception as error:
            warnRuntime('traceChatButtonBinding', error)

    def traceUiButtonClick(self, model, source: str = 'button', stage: str = 'clicked'):
        try:
            inp = getattr(model, 'input', None)
            text = str(inp.text() if inp is not None and hasattr(inp, 'text') else EMPTY_STRING)
            print(
                f"[TRACE:ui-click] stage={stage} source={source} provider={getattr(model, 'name', EMPTY_STRING)} "
                f"display={getattr(model, 'displayName', EMPTY_STRING)} text_len={len(text)} "
                f"input={type(inp).__name__ if inp is not None else '<none>'} send_btn={type(getattr(model, 'send_btn', None)).__name__ if getattr(model, 'send_btn', None) is not None else '<none>'}",
                flush=True,
            )
        except Exception as error:
            warnRuntime('traceUiButtonClick', error)

    def sendModelInputFromUi(self, model, source: str = 'send-button'):
        self.traceUiButtonClick(model, source=source, stage='handler-enter')
        try:
            if model is None:
                print(f"[ERROR:chat-ui] event={source} model=<none>", file=sys.stderr, flush=True)
                return None
            problem = self.app.chatModelSelectionProblem(model) if hasattr(self.app, 'chatModelSelectionProblem') else EMPTY_STRING
            if problem:
                self.app.ensureModelSelectionMessage(model, problem) if hasattr(self.app, 'ensureModelSelectionMessage') else None
                self.app.openModelSelectionDialog(provider=str(getattr(model, 'name', EMPTY_STRING) or EMPTY_STRING), reason=problem) if hasattr(self.app, 'openModelSelectionDialog') else None
                self.traceUiButtonClick(model, source=source, stage='select-model-required')
                return None
            if not hasattr(model, 'sendInputText'):
                print(f"[ERROR:chat-ui] event={source} provider={getattr(model, 'name', EMPTY_STRING)} missing=sendInputText", file=sys.stderr, flush=True)
                return None
            result = model.sendInputText(source=source)
            self.traceUiButtonClick(model, source=source, stage='handler-exit')
            return result
        except Exception as error:
            print(f"[ERROR:chat-ui] event={source} provider={getattr(model, 'name', EMPTY_STRING)} {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            try:
                if hasattr(model, 'appendOutput'):
                    cast(Any, model).appendOutput(f"Send failed before provider call: {type(error).__name__}: {error}", color=self.app.warnColor(), label='ERROR')
            except Exception:
                pass
            warnRuntime('sendModelInputFromUi', error)
            return None


    def submitFeedback(self, model, direction: str):
        service = getattr(self.app, 'feedbackService', None)
        if service is not None:
            service.submit(model, direction)  # thread-ok — sync call, not a spawn


    def refreshReadButtons(self):
        speaking = False
        try:
            engine = getattr(self.app, 'readAloud', None)
            speaking_attr = getattr(engine, 'isSpeaking', False)
            speaking = bool(speaking_attr() if callable(speaking_attr) else speaking_attr)
        except Exception:
            speaking = False
        for model in getattr(self.app, 'models', []) or []:
            button = getattr(model, 'read_btn', None)
            if button is None:
                continue
            try:
                button.setIcon(self.app.theme.library.getSVGIcon('speaker-playing' if speaking else 'speaker', size=18))
                Tooltips.set(button, 'speaker-playing' if speaking else 'speaker', 'Pause Read Aloud' if speaking else f'Read {getattr(model, "display_name", getattr(model, DICT_NAME, "model"))} aloud')  # // localized
            except Exception:
                continue
        try:
            self.app.refreshSpeechToTextButtons()
        except Exception:
            pass


    def saveChatSplitterSizes(self):
        splitter = getattr(self, 'chatSplitter', None) or getattr(self.app, 'chatSplitter', None)
        if splitter is None:
            return
        try:
            sizes = [int(x) for x in splitter.sizes()]
            self.app.settings.set('chat_splitter_sizes', ','.join(str(x) for x in sizes))
        except Exception as _swallowed:
            warnRuntime('saveChatSplitterSize', _swallowed)


    def restoreChatSplitterSizes(self) -> bool:
        splitter = getattr(self, 'chatSplitter', None) or getattr(self.app, 'chatSplitter', None)
        if splitter is None:
            return False
        raw = str(self.app.settings.get('chat_splitter_sizes', EMPTY_STRING) or EMPTY_STRING).strip()
        if not raw:
            return False
        try:
            sizes = [max(0, int(part.strip())) for part in raw.split(',') if part.strip()]
            if not sizes:
                return False
            while len(sizes) < splitter.count():
                sizes.append(0)
            splitter.setSizes(sizes[:splitter.count()])
            return True
        except Exception as _swallowed:
            warnRuntime('restoreChatSplitterS', _swallowed)
            return False

    # CamelCase wrappers


    # (stubs removed — real implementations above)


    def finishBuild(self):
        try:
            self.app.refreshModelStatesDeferred()
            self.app.refreshModelMenuChecks()
            self.app.refreshChatModelAvailability()
            self.app.applyThemeShell()
            self.app.refreshAutoPromptButtons()
            self.app.refreshAutoReadUi()
            self.restoreChatSplitterSizes()
            self.refreshReadButtons()
            self.app.refreshSpeechToTextButtons()
            self.app.refreshTodoPanels()
            self.applyButtonTooltipsAndIcons(getattr(self.app, 'mainWindow', None))
            self.app.forceShowMainWindow()
        except Exception as finishError:
            warnRuntime('_finishBuild', finishError)


    def build(self):
        t = self.app.theme
        root = QWidget(self.app.mainWindow)
        root.setObjectName("cutiepy_home")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        self.headerLabel = self.app.headerLabel = None

        self.app.promptsPanel = PromptsPanel(self.app)
        self.app.promptsPanel.refresh()
        self.app.promptsPanel.sendTo.connect(self.app.sendSavedPromptTo)
        outer.addWidget(self.app.promptsPanel)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(True)
        splitter.setHandleWidth(10)
        self.chatSplitter = self.app.chatSplitter = splitter
        self.app.modelBoxes = []
        self.app.modelHeaders = []
        self.modelBoxes = self.app.modelBoxes
        self.modelHeaders = self.app.modelHeaders
        for model in self.app.models:
            accent = t.panelColor(model.name)
            image_key = t.panelImageKey(model.name)
            box = ThemedPanelBox(model.displayName, image_key)
            try:
                box.setObjectName('cutiepy_provider_card')
                shadow = QGraphicsDropShadowEffect(box)
                shadow.setBlurRadius(22)
                shadow.setOffset(0, 5)
                shadow.setColor(QColor(0, 0, 0, 58))
                box.setGraphicsEffect(shadow)
            except Exception as _panelShadowError:
                warnRuntime('HomeScreen.panelShadow', _panelShadowError)
            box.app = self.app
            box.model = model
            box_lay = QVBoxLayout(box)
            box_lay.setContentsMargins(10, 14, 10, 10)
            box_lay.setSpacing(8)
            header = QLabel(str(model.displayName or model.name))
            header.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
            header.setStyleSheet(
                f'color:{accent};font-size:11pt;font-weight:800;'
                'padding:7px 4px 4px;letter-spacing:0.01em;'
                'background:transparent;border:none;'
            )
            sub = QLabel(self.app.modelSubheaderText(model))
            sub.setStyleSheet(f"color:{accent};font-style:italic;padding-bottom:4px;")
            out = ChatView(self.app, model)
            out.setPlaceholderText(localizationFormatText(self.app, CutiePyLocalizationTokenEnum.UI_MODEL_OUTPUT_PLACEHOLDER, '{title} output', title=model.displayName))  # // localized
            out.setReadOnly(True)
            out.setAcceptRichText(True)
            out.setStyleSheet(self.app.outputStyle(model))
            inp = PromptInput(self.app, model)
            inp.setPlaceholderText(localizationFormatText(self.app, CutiePyLocalizationTokenEnum.UI_SEND_TEST_PROMPT_TO, 'Send a test prompt to {title}', title=model.displayName))  # // localized
            inp.setStyleSheet(self.app.inputStyle(model))

            screenshotBtn = self.createIconButton('camera', Tooltips.tooltip('screenshot', 'Send Screenshot'), bg=Color.brightness(getattr(self.app.theme, 'attach', '#aa2a2a'), 82))
            attach = self.createIconButton('paperclip', localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.ATTACH_FILE), bg=getattr(self.app.theme, 'attach', '#aa2a2a'))
            attachmentCombo = AttachmentComboBox() if callable(AttachmentComboBox) else QComboBox()
            try:
                attachmentWidget = cast(Any, attachmentCombo)
                attachmentWidget.setObjectName(f'attachment_combo_{model.name}')
                attachmentWidget.setVisible(True)
                attachmentWidget.setMinimumWidth(150)
                attachmentWidget.setToolTip(localizationKeyText(self.app, CutiePyLocalizationTokenEnum.UI_ATTACHED_PLACEHOLDER, 'Attached: {names}', names='Double-click to unattach'))  # // localized
            except Exception as _attachComboError:
                warnRuntime('attachmentCombo.init', _attachComboError)
            speechBtn = self.createIconButton('speech', Tooltips.tooltip('speech'), bg=Color.brightness(accent, 112), accentRound=True)
            speechBtn.setProperty('speechToTextButton', True)
            speechBtn.setProperty('speechProviderName', model.name)
            send = self.createIconButton('send', localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.SEND), bg=self.app.theme.sendButtonColor(model.name), accentRound=True)
            read = self.createIconButton('speaker', localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.READ), bg=getattr(self.app.theme, 'read_bg', '#6b4f00'), fg=getattr(self.app.theme, 'read_fg', '#FFFBE6'))
            printBtn = self.createIconButton('print', localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.PRINT), bg=accent)
            thumbsUp = self.createIconButton('thumb-up', localizationKeyText(self.app, CutiePyLocalizationTokenEnum.UI_THUMBS_UP, 'Thumbs Up'), bg=Color.brightness(accent, 88))  # // localized
            thumbsDown = self.createIconButton('thumb-down', localizationKeyText(self.app, CutiePyLocalizationTokenEnum.UI_THUMBS_DOWN, 'Thumbs Down'), bg=Color.brightness(accent, 62))  # // localized
            stop = self.createIconButton('stop', localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.STOP), bg=getattr(self.app.theme, 'warn', '#8b0000'))
            stop.setEnabled(False)
            autoSettings = self.createIconButton('settings', self.app.autoPrompt.primaryButtonText(model.name), bg=self.app.theme.attach if hasattr(self.app.theme, 'attach') else '#444444')
            autoReadRadio = QRadioButton(localizationFormatText(self.app, CutiePyLocalizationTokenEnum.UI_AUTO_READ_MODEL, 'Auto Read {title}', title=model.displayName))  # // localized
            autoReadRadio.setStyleSheet(f"color:{accent};padding:2px 0 0 2px;font-weight:600;")
            autoReadRadio.setToolTip(localizationFormatText(self.app, CutiePyLocalizationTokenEnum.UI_AUTO_READ_TOOLTIP, 'Automatically read aloud whenever {title} sends a reply.', title=model.displayName))  # // localized

            model.setOutput(out).setInput(inp)
            model.send_btn = send
            model.readBtn = read
            model.screenshot_btn = screenshotBtn
            model.attach_btn = attach
            model.attachmentCombo = attachmentCombo
            model.pendingAttachments = list(getattr(model, 'pendingAttachments', []) or [])
            model.speech_btn = speechBtn
            model.print_btn = printBtn
            model.thumbs_up_btn = thumbsUp
            model.thumbs_down_btn = thumbsDown
            model.stopBtn = stop
            model.pauseBtn = None
            model.autoBtn = autoSettings
            model.autoReadRadio = autoReadRadio

            send.pressed.connect(lambda m=model: self.traceUiButtonClick(m, source='send-button', stage='pressed'))
            send.clicked.connect(lambda _=False, m=model: self.sendModelInputFromUi(m, source='send-button'))
            read.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='read-button', stage='clicked'), self.app.readModelOutput(m)))
            screenshotBtn.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='screenshot-button', stage='clicked'), self.app.openScreenshotForModel(m)))
            attach.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='attach-button', stage='clicked'), self.app.openFileForModel(m)))
            try:
                cast(Any, attachmentCombo).view().doubleClicked.connect(lambda idx, m=model: m.removeAttachmentAt(int(idx.row()) if idx is not None else -1))
            except Exception as _attachComboBindError:
                warnRuntime('attachmentCombo.doubleClick', _attachComboBindError)
            printBtn.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='print-button', stage='clicked'), self.app.printer.printChat(m)))
            thumbsUp.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='thumbs-up-button', stage='clicked'), self.submitFeedback(m, 'thumbs up')))
            thumbsDown.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='thumbs-down-button', stage='clicked'), self.submitFeedback(m, 'thumbs down')))
            stop.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='stop-button', stage='clicked'), m.stopActiveRequest()))
            autoSettings.clicked.connect(lambda _=False, m=model: (self.traceUiButtonClick(m, source='auto-settings-button', stage='clicked'), self.app.clickAutoPromptButton(m.name)))
            autoReadRadio.toggled.connect(lambda checked, m=model: checked and self.app.setAutoReadProvider(m.name))
            inp.returnPressed.connect(lambda m=model: self.sendModelInputFromUi(m, source='return-pressed'))
            QShortcut(QKeySequence.StandardKey.Print, out, activated=lambda m=model: self.app.printer.printChat(m))
            QShortcut(QKeySequence.StandardKey.Print, inp, activated=lambda m=model: self.app.printer.printChat(m))
            self.traceChatButtonBinding(model, source='home-build')

            box.setStyleSheet(self.app.panelBoxStyle(model, model.isDisabled()))
            promptRow = QHBoxLayout()
            promptRow.setSpacing(6)
            promptRow.addWidget(screenshotBtn, 0)
            promptRow.addWidget(attach, 0)
            promptRow.addWidget(attachmentCombo, 0)
            promptRow.addWidget(speechBtn, 0)
            promptRow.addWidget(inp, 1)
            promptRow.addWidget(send, 0)

            actionRow = QHBoxLayout()
            actionRow.setSpacing(6)
            actionRow.addWidget(read)
            actionRow.addWidget(printBtn)
            actionRow.addWidget(thumbsUp)
            actionRow.addWidget(thumbsDown)
            actionRow.addWidget(stop)
            actionRow.addWidget(autoSettings)
            actionRow.addStretch(1)

            autoReadRow = QHBoxLayout()
            autoReadRow.setSpacing(6)
            autoReadRow.addWidget(autoReadRadio)
            autoReadRow.addStretch(1)

            todoPanel = TodoListPanel(self.app, model, box)
            model.todo_panel = todoPanel

            box_lay.addWidget(header)
            box_lay.addWidget(sub)
            box_lay.addWidget(out, 1)
            box_lay.addWidget(todoPanel, 0)
            box_lay.addLayout(promptRow)
            box_lay.addLayout(actionRow)
            box_lay.addLayout(autoReadRow)
            splitter.addWidget(box)
            for clickTarget in [box, out, inp, send, read, screenshotBtn, attach, speechBtn, printBtn, thumbsUp, thumbsDown, stop, autoSettings, autoReadRadio, sub]:
                try:
                    clickTarget.installEventFilter(box)
                except Exception as _swallowed:
                    warnRuntime('runtime', _swallowed)
            self.app.modelBoxes.append(box)
            self.app.modelHeaders.append(sub)

        splitter.setSizes([1] * max(1, splitter.count()))
        try:
            self.app.applySplitterColumnVisibility()
        except Exception as _swallowed:
            warnRuntime('HomeScreen._build.applySplitterVisibility', _swallowed)
        splitter.splitterMoved.connect(lambda *_args: self.saveChatSplitterSizes())
        outer.addWidget(splitter, 1)

        autoReadRowGlobal = QHBoxLayout()
        autoReadRowGlobal.setSpacing(10)
        autoReadLabel = QLabel(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.AUTO_READ_OFF))  # // localized
        autoReadLabel.setStyleSheet(f"color:{t.muted};font-weight:700;")
        autoReadRowGlobal.addStretch(1)
        autoReadRowGlobal.addWidget(autoReadLabel)
        self.app.autoReadGroup = QButtonGroup(root)
        self.app.autoReadGroup.setExclusive(True)
        for model in self.app.models:
            if getattr(model, 'auto_read_radio', None) is not None:
                self.app.autoReadGroup.addButton(model.autoReadRadio)
        self.app.autoReadOffRadio = QRadioButton(localizationButtonText(self.app, CutiePyLocalizationButtonsEnum.TURN_OFF_AUTO_READ))
        self.app.autoReadOffRadio.setToolTip(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.TURN_OFF_AUTO_READ_TOOLTIP))
        self.app.autoReadOffRadio.toggled.connect(lambda checked: checked and self.app.setAutoReadProvider('off'))
        self.app.autoReadGroup.addButton(self.app.autoReadOffRadio)
        autoReadRowGlobal.addWidget(self.app.autoReadOffRadio)
        outer.addLayout(autoReadRowGlobal)

        bottomRow = QHBoxLayout()
        bottomRow.setContentsMargins(0, 2, 0, 0)
        bottomRow.setSpacing(8)
        bottomRow.addWidget(self.buildLanguageSelectorWidget(root), 0, Qt.AlignmentFlag.AlignLeft)
        bottomRow.addStretch(1)
        outer.addLayout(bottomRow)

        self.app.mainWindow.setCentralWidget(root)
        applyManagedDisplayBackground(root, 'HomeScreen.rootBackground')
        self.app.forceShowMainWindow()
        QTimer.singleShot(0, self.finishBuild)
        self.app._readButtonTimer = QTimer(root)
        self.app._readButtonTimer.timeout.connect(self.refreshReadButtons)
        self.app._readButtonTimer.start(300)
import classes._lifecycle as _cutiepy_lifecycle_module
setattr(_cutiepy_lifecycle_module, 'CutiePie', CutiePy)
setattr(_cutiepy_lifecycle_module, 'CutiePy', CutiePy)

def getVersion() -> str:
    return str(globals().get('CUTIEPY_VERSION', '1.0') or '1.0')

def _cutiepy_getVersion(self) -> str:
    return getVersion()

def _cutiepy_importSettingsFromFile(self, path: Any = None):
    if path is None:
        try:
            chosen, _ = QFileDialog.getOpenFileName(
                getattr(self, 'mainWindow', None),
                localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
                str(Path.home()),
                'Settings / Theme XML (*.xml *.cutieTheme.xml *.flatline.xml *.flatlineprefs.xml);;All Files (*)',
            )
        except Exception as error:
            warnRuntime('importSettingsFromFile.dialog', error)
            chosen = EMPTY_STRING
        if not chosen:
            return None
        path = chosen
    target = Path(path)
    try:
        result = self.setPreferences(target)
    except Exception as error:
        warnRuntime('importSettingsFromFile', error)
        try:
            QMessageBox.warning(
                getattr(self, 'mainWindow', None),
                localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
                localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_IMPORT_SETTINGS, 'Could not import settings\n{error}', error=error),
            )
        except Exception:
            pass
        return None
    try:
        QMessageBox.information(
            getattr(self, 'mainWindow', None),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SETTINGS_IMPORTED_SUCCESSFULLY, 'Settings imported successfully.'),
        )
    except Exception:
        pass
    return result

def _cutiepy_importPreferences(self, *args, **kwargs):
    return self.importSettingsFromFile(*args, **kwargs)

def _cutiepy_openDictionaryDialog(self):
    dialog_class = globals().get('SpeechDictionaryDialog')
    if dialog_class is None:
        dialog_class = globals().get('SpeechSettingsDialog')
    if dialog_class is not None:
        try:
            return self.openDialog(dialog_class(self))
        except Exception as error:
            warnRuntime('openDictionaryDialog.dialog', error)
    try:
        QMessageBox.information(
            getattr(self, 'mainWindow', None),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.DICTIONARY, 'Dictionary'),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_DICTIONARY_UNAVAILABLE, 'The speech dictionary editor is not available in this build.'),
        )
    except Exception:
        pass
    return None

CutiePy.getVersion = _cutiepy_getVersion
CutiePy.importSettingsFromFile = _cutiepy_importSettingsFromFile
CutiePy.importPreferences = _cutiepy_importPreferences
CutiePy.openDictionaryDialog = _cutiepy_openDictionaryDialog

try:
    installLocalizationRuntimeBindings()
except Exception as _localizationBindingError:
    try:
        warnRuntime('installLocalizationRuntimeBindings', _localizationBindingError)
    except Exception:
        pass

CUTIEPY_INSTANCE = None
_CUTIEPY_CONSTRUCTING = False



# Runtime bridge for split modules that still use monolith globals.
def _installSplitModuleRuntimeBridge() -> None:
    module_names = [
        'classes._lifecycle', 'classes._splash', 'classes._localization', 'classes._db',
        'classes._themes', 'classes._providers', 'classes._updates', 'classes._workflows',
        'classes._speech', 'classes._todo', 'classes._api', 'classes._attachments',
    ]
    bridge_names = [
        'QMainWindow', 'QWidget', 'QDialog', 'QMenu', 'QMenuBar', 'QAction', 'QActionGroup',
        'QKeySequence', 'QTimer', 'Qt', 'QVBoxLayout', 'QHBoxLayout', 'QGridLayout', 'QLabel',
        'QPushButton', 'QLineEdit', 'QComboBox', 'QFrame', 'QSplitter', 'QToolButton',
        'QTextEdit', 'QTextBrowser', 'QPlainTextEdit', 'QCheckBox', 'QRadioButton',
        'QFileDialog', 'QMessageBox', 'QGroupBox', 'QInputDialog', 'QSize', 'QRect', 'QPoint',
        'QColor', 'QBrush', 'QFont', 'QIcon', 'QPixmap', 'QPainter', 'QPainterPath',
        'QApplication', 'QCutiePy', 'QGuiApplication', 'QWebEngineView', 'QWebEnginePage',
        'QWebChannel', 'QPdfDocument', 'QPdfView', 'QPrinter', 'QPrintDialog', 'QPrinterInfo',
        'QPrintPreviewWidget',
        'EMPTY_STRING', 'CutiePyDictKey', 'CutiePyCoreString', 'Color', 'Theme', 'Menu',
        'HomeScreen', 'SplashScreen', 'DatabaseSettingsDialog', 'UsersDialog', 'PreferencesDialog',
        'PromptMacrosDialog', 'SilentSayDialog', 'HelpCenterDialog', 'AboutDialog', 'AuthError',
        'UiProcessMarshaller', 'FeedbackService', 'AIModel', 'AIModelOrchestrator', 'AttachmentBroker',
        'Handbook', 'HandbookModal', 'UpdatesDialog', 'TodoListPanel', 'SpeechSettingsDialog',
        'localizationTokenText', 'localizationKeyText', 'localizationLabelText', 'localizationButtonText',
        'localizationInputText', 'localizationMenuText', 'localizationFormatText', 'localized',
        'providerDisplayNameLocalized', 'resolveLocalizationTokenEnum', 'resolveLocalizationOwner',
        'CutiePyLocalizationTokenEnum', 'CutiePyLocalizationLabelsEnum', 'CutiePyLocalizationMenuTextEnum',
        'CutiePyLocalizationButtonsEnum', 'CutiePyLocalizationInputsEnum',
        'dbService', 'dbWarn', 'dbLoadModelsAsTuples', 'dbLoadModels', 'promptHistoryLoad',
        'promptsLoad', 'promptsSave', 'promptsDelete', 'getChangelog', 'traceShellCommand',
        'warnRuntime', 'warnNonfatal', 'safeConsolePrint', 'traceSettingsFlow', 'traceDbFlow',
        'FLATLINE_CAPTURE_ENGINE_NAME', 'FLATLINE_MANAGED_DISPLAY_ACTIVE', 'FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE',
        'FLATLINE_BG_ACTIVE', 'FLATLINE_BG_COLOR_VALUE', 'FLATLINE_BG_ALPHA_VALUE',
        'FLATLINE_XPRA_ALPHA_CAPABLE', 'FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE',
        'embeddedDataUrl', 'embeddedGetBytes', 'embeddedWidgetLibrary', 'normalizeProviderName',
        'ollamaListInstalledModels', 'modelMenuActionText', 'openAddWorkflowDialog', 'openManageWorkflowsDialog',
        'webEngineAvailable', 'disableWebEngine', 'applyManagedDisplayBackground', 'startupHealthy',
    ]
    try:
        import importlib
        modules = []
        for module_name in module_names:
            try:
                modules.append(importlib.import_module(module_name))
            except Exception:
                continue
        for module in modules:
            for name in bridge_names:
                if name in globals():
                    try:
                        setattr(module, name, globals()[name])
                    except Exception:
                        pass
        for module in modules:
            try:
                module.LocalizationTokenValue = getattr(L10n, 'LocalizationTokenValue', getattr(module, 'LocalizationTokenValue', None))
                module.LOCALIZATION_ENUM_BY_KEY = getattr(L10n, 'LOCALIZATION_ENUM_BY_KEY', getattr(module, 'LOCALIZATION_ENUM_BY_KEY', {}))
            except Exception:
                pass
    except Exception as bridgeError:
        try:
            warnRuntime('split-module-runtime-bridge', bridgeError)
        except Exception:
            pass

try:
    _installSplitModuleRuntimeBridge()
except Exception as _bridgeInstallError:
    try:
        warnRuntime('split-module-runtime-bridge-call', _bridgeInstallError)
    except Exception:
        pass

def application(argv=None) -> CutiePy:
    if cliHasAnyFlag(sys.argv, CLI_DEBUG_FLAGS):
        try:
            print('[HEARTBEAT] APPLICATION-ENTRY', flush=True)
        except Exception:
            pass
    global CUTIEPY_INSTANCE, _CUTIEPY_CONSTRUCTING
    existing = QCutiePy.instance()
    if isinstance(existing, CutiePy):
        CUTIEPY_INSTANCE = existing
        return existing
    if CUTIEPY_INSTANCE is not None:
        return CUTIEPY_INSTANCE
    if _CUTIEPY_CONSTRUCTING:
        raise RuntimeError('CutiePie requested during CutiePy construction')
    _CUTIEPY_CONSTRUCTING = True
    try:
        CUTIEPY_INSTANCE = CutiePy(argv or sys.argv)
        try:
            import builtins as _b
            setattr(_b, '_CUTIEPY_APP', CUTIEPY_INSTANCE)
        except Exception:
            pass
        if not callable(getattr(CUTIEPY_INSTANCE, "run", None)):
            startup_runner = getattr(getattr(CUTIEPY_INSTANCE, "startupCoordinator", None), "run", None)
            cli_runner = getattr(getattr(CUTIEPY_INSTANCE, "cli", None), "run", None)
            chosen_runner = startup_runner if callable(startup_runner) else cli_runner
            if callable(chosen_runner):
                try:
                    CUTIEPY_INSTANCE.run = chosen_runner
                except Exception:
                    pass
        return CUTIEPY_INSTANCE
    finally:
        _CUTIEPY_CONSTRUCTING = False
def geminiPartToPlainDict(part):
    """Best-effort conversion of a Gemini SDK Part object into a reusable dict."""
    if part is None:
        return None
    if isinstance(part, dict):
        return part
    if hasattr(part, "model_dump"):
        try:
            return part.model_dump(exclude_none=True)
        except Exception as _swallowed:
            warnRuntime('_gemini_part_to_plai', _swallowed)
    out = {}
    for attr in (
        DICT_TEXT, "inline_data", "function_call", "function_response",
        "executable_code", "code_execution_result", "thought_signature", DICT_ID
    ):
        try:
            val = getattr(part, attr)
        except Exception:
            continue
        if val is None:
            continue
        if hasattr(val, "model_dump"):
            try:
                out[attr] = val.model_dump(exclude_none=True)
                continue
            except Exception as _swallowed:
                warnRuntime('_gemini_part_to_plai', _swallowed)
        out[attr] = val
    return out or None


def geminiModelSupportsToolCombination(model_name: str) -> bool:
    return ModelCapabilityProfile.forModel('gemini', model_name).supports('tool_combination')

def geminiLastUserText(history: list) -> str:
    for msg in reversed(history or []):
        if msg.get(DICT_ROLE) != "user":
            continue
        text_parts = []
        for part in msg.get("parts", []):
            if isinstance(part, str):
                text_parts.append(part)
            elif isinstance(part, dict) and DICT_TEXT in part:
                text_parts.append(str(part.get(DICT_TEXT, EMPTY_STRING)))
        joined = "\n".join(tp for tp in text_parts if tp).strip()

        if joined:
            return joined
    return EMPTY_STRING


def geminiPickTools(history: list, model_name: str, gtypes):
    """
    Pick exactly one Gemini tool path per request.

    Even though Google documents built-in tool + function-calling combinations for
    Gemini 3 preview flows, stays on the safer cross-model path and never
    sends code_execution and run_command together. This keeps Gemini 2.5, Gemini 3,
    and future model switches from breaking with a 400 INVALID_ARGUMENT when the
    active model, endpoint, or SDK behavior disagrees about tool-combination support.
    """
    last_user = geminiLastUserText(history).lower()
    del gtypes
    wants_local = any(h in last_user for h in LOCAL_TOOL_HINTS)
    wants_file_or_python = any(h in last_user for h in FILE_TOOL_HINTS)

    model_key = str(model_name or EMPTY_STRING).lower()
    genai_types_any = cast(Any, genai_types)
    if wants_local and wants_file_or_python and model_key.startswith('gemini-3'):
        return [
            genai_types_any.Tool(code_execution=genai_types_any.ToolCodeExecution()),
            genai_types_any.Tool(function_declarations=[GEMINI_RUN_COMMAND_TOOL]),
        ]
    if wants_local and not wants_file_or_python:
        return [genai_types_any.Tool(function_declarations=[GEMINI_RUN_COMMAND_TOOL])]
    return [genai_types_any.Tool(code_execution=genai_types_any.ToolCodeExecution())]


PROVIDER_HISTORY_CHUNK_CHARS = 12000


def expandProviderHistoryTextChunks(history: list, model_name: str = EMPTY_STRING, provider_label: str = EMPTY_STRING) -> list:
    """Return a history copy with oversized text blocks split into smaller chunks.

    Gemini/Claude can reject or behave badly with giant single text parts. This keeps
    the provider translators simple while avoiding a hard dependency on a specific SDK
    message-builder shape. Non-text parts are preserved unchanged.
    """
    chunk_size = max(1000, int(globals().get('PROVIDER_HISTORY_CHUNK_CHARS', 12000) or 12000))
    expanded = []
    for msg in list(history or []):
        if not isinstance(msg, dict):
            expanded.append(msg)
            continue
        entry = dict(msg)
        if isinstance(entry.get('parts'), list):
            new_parts = []
            for part in entry.get('parts') or []:
                if isinstance(part, str) and len(part) > chunk_size:
                    for start in range(0, len(part), chunk_size):
                        new_parts.append(part[start:start + chunk_size])
                else:
                    new_parts.append(part)
            entry['parts'] = new_parts
            expanded.append(entry)
            continue
        content = entry.get(DICT_CONTENT)
        if isinstance(content, str) and len(content) > chunk_size:
            blocks = []
            for start in range(0, len(content), chunk_size):
                blocks.append({DICT_TYPE: DICT_TEXT, DICT_TEXT: content[start:start + chunk_size]})
            entry[DICT_CONTENT] = blocks
        elif isinstance(content, list):
            blocks = []
            for part in content:
                if isinstance(part, str) and len(part) > chunk_size:
                    for start in range(0, len(part), chunk_size):
                        blocks.append({DICT_TYPE: DICT_TEXT, DICT_TEXT: part[start:start + chunk_size]})
                elif isinstance(part, dict) and part.get(DICT_TYPE) == DICT_TEXT and isinstance(part.get(DICT_TEXT), str) and len(part.get(DICT_TEXT) or EMPTY_STRING) > chunk_size:
                    raw = str(part.get(DICT_TEXT) or EMPTY_STRING)
                    for start in range(0, len(raw), chunk_size):
                        new_part = dict(part)
                        new_part[DICT_TEXT] = raw[start:start + chunk_size]
                        blocks.append(new_part)
                else:
                    blocks.append(part)
            entry[DICT_CONTENT] = blocks
        expanded.append(entry)
    if provider_label:
        try:
            print(f"[TRACE:history-chunk] provider={provider_label} messages={len(expanded)} chunk_size={chunk_size}", file=sys.stderr, flush=True)
        except Exception:
            pass
    return expanded


def geminiChat(history: list, system_prompt: str, request=None) -> tuple:
    traceChatFlow('provider-handbook-ready', None, request, provider='gemini', bytes=len((system_prompt or EMPTY_STRING).encode('utf-8')))
    """
    Send a conversation to Gemini.
    Returns (reply_text, image_bytes_or_None, pending_files).
    pending_files: list of (filename, bytes) — not yet saved; GUI calls _show_file_save_modal.

    Gemini tool selection is model-safe across model switches:
    - sends either code_execution or run_command per request, never both.
    - That avoids 400 tool-combination errors across Gemini 2.5, Gemini 3,
      and preview model changes.

    history entries: {"role": "user"|"model", "parts": [str | Part | dict(neutral)]}
    Neutral attachment dicts translated via attachmentsToGemini().
    Raises on API errors.
    """
    if not HAS_GEMINI:
        raise RuntimeError("google-genai dependency missing. Launch CutiePie with start.py so bootstrap can install it.")
    if not GEMINI_KEY:
        reloadRuntimeGlobals()
    if not GEMINI_KEY:
        raise RuntimeError(localizationTokenText(None, CutiePyLocalizationTokenEnum.GEMINI_API_KEY_NOT_SET, 'Gemini API key is not configured.'))  # // localized

    history = expandProviderHistoryTextChunks(history, GEMINI_MODEL, "Gemini")


    # Build contents
    contents = []
    for msg in history:
        role = msg.get(DICT_ROLE, "user")
        parts = msg.get("parts", [EMPTY_STRING])
        built = []
        for p in parts:
            if isinstance(p, str):
                built.append({DICT_TEXT: p})
            elif isinstance(p, dict) and "kind" in p:
                translated = attachmentsToGemini([p])
                for t in translated:
                    built.append({DICT_TEXT: t} if isinstance(t, str) else t)
            elif isinstance(p, bytes):
                built.append(cast(Any, genai_types).Part.from_bytes(data=p, mime_type="image/jpeg"))
            else:
                built.append(p)
        contents.append({DICT_ROLE: role, CutiePyDictKey.PARTS: built})

    _supports_image_out = "-image" in GEMINI_MODEL.lower()
    _modalities = ["TEXT", "IMAGE"] if _supports_image_out else ["TEXT"]
    tools = geminiPickTools(history, GEMINI_MODEL, genai_types)

    genai_types_any = cast(Any, genai_types)

    reply_text: str = EMPTY_STRING
    image_bytes = None
    saved_files = []

    for _turn in range(10):
        response = None
        last_err = None
        for attempt in range(5):
            try:
                traceShellCommand('provider-api-attempt', provider='gemini', model='Gemini', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'turn={_turn+1} attempt={attempt+1}')
                response = geminiGenerateContent(GEMINI_KEY, GEMINI_MODEL, contents, system_prompt=system_prompt, tools=tools, response_modalities=_modalities, app=resolveApp(owner=request), request=request)
                stop_reason = getattr(getattr(response, 'candidates', [None])[0], 'finish_reason', None)
                traceShellCommand('provider-api-response', provider='gemini', model='Gemini', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'turn={_turn+1} finish={stop_reason}')
                break
            except Exception as e:
                last_err = e
                if isTransientSendError(e) and attempt < 4:
                    wait = retryDelay(attempt)
                    traceChatFlow('provider-retry', None, request, provider='gemini', turn=_turn+1, attempt=attempt+1, wait=f'{wait:.1f}', error=f'{type(e).__name__}: {e}')
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"Gemini send failed: {e}")
        if response is None and last_err is not None:
            raise RuntimeError(f"Gemini send failed: {last_err}")

        try:
            parts_out = cast(Any, response).candidates[0].content.parts
        except Exception:
            parts_out = []

        function_calls = []
        assistant_parts_for_history = []

        for part in parts_out:
            pd = geminiPartToPlainDict(part)
            if pd:
                assistant_parts_for_history.append(pd)

            if hasattr(part, DICT_TEXT) and part.text:
                reply_text += part.text
            if hasattr(part, "inline_data") and part.inline_data:
                image_bytes = part.inline_data.data
            if hasattr(part, "code_execution_result") and part.code_execution_result:
                raw_output = getattr(part.code_execution_result, "output", EMPTY_STRING) or EMPTY_STRING
                if "FILE_OUTPUT_B64:" in raw_output:
                    cleaned, pending = geminiExtractFileOutputs(raw_output)
                    saved_files.extend(pending)
                    if cleaned.strip() and cleaned.strip() not in reply_text:
                        reply_text += ("\n" if reply_text else EMPTY_STRING) + cleaned.strip()
                elif raw_output.strip() and raw_output.strip() not in reply_text:
                        reply_text += ("\n" if reply_text else EMPTY_STRING) + raw_output.strip()
            if hasattr(part, "executable_code") and part.executable_code:
                code = getattr(part.executable_code, "code", EMPTY_STRING) or EMPTY_STRING
                if code and code not in reply_text:
                    reply_text += f"\n```python\n{code}\n```"
            if hasattr(part, "function_call") and part.function_call:
                function_calls.append(part.function_call)

        traceShellCommand('provider-tool-calls', provider='gemini', model='Gemini', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(function_calls)}')
        if not function_calls:
            if not reply_text and getattr(response, DICT_TEXT, None):
                reply_text = str(cast(Any, response).text or EMPTY_STRING)
            break

        contents.append({DICT_ROLE: "model", CutiePyDictKey.PARTS: assistant_parts_for_history})

        tool_response_parts = []
        for fc in function_calls:
            name = getattr(fc, DICT_NAME, EMPTY_STRING) or EMPTY_STRING
            args = getattr(fc, "args", {}) or {}
            call_id = getattr(fc, DICT_ID, None)
            if name != "run_command":
                result = {CutiePyDictKey.ERROR: f"Unsupported Gemini tool: {name}"}
            else:
                try:
                    traceShellCommand('provider-tool-run', provider='gemini', model='Gemini', requestId=getattr(request, DICT_ID, EMPTY_STRING), command=args.get('command', EMPTY_STRING), status='dispatch')
                    output = executeLocalRunCommand(args.get("command", EMPTY_STRING), provider_name="gemini", model_name="Gemini", request=request, requestId=getattr(request, DICT_ID, EMPTY_STRING))
                    final_status = 'stopped' if str(output or EMPTY_STRING).strip().startswith('STOP!') else 'complete'
                    logShellCommand(model='Gemini', provider='gemini', command=args.get('command', EMPTY_STRING), output=output, status=final_status, requestId=getattr(request, DICT_ID, EMPTY_STRING))
                    result = {CutiePyDictKey.OUTPUT: output}
                except Exception as e:
                    result = {CutiePyDictKey.ERROR: str(e)}

            # Gemini SDK compatibility note:
            # newer docs show Part.from_function_response(..., id=tool_call.id),
            # but older installed google-genai versions may reject the id kwarg.
            # Preserve the full prior model content in history either way, then try
            # the id-aware call first and gracefully fall back for older SDKs.
            try:
                part = genai_types_any.Part.from_function_response(
                    name=name,
                    id=call_id,
                    response={CutiePyDictKey.RESULT: result},
                )
            except TypeError:
                part = genai_types_any.Part.from_function_response(
                    name=name,
                    response={CutiePyDictKey.RESULT: result},
                )
            tool_response_parts.append(part)
        contents.append({DICT_ROLE: "user", CutiePyDictKey.PARTS: tool_response_parts})

    return reply_text.strip(), image_bytes, saved_files


# ── Claude system prompt + API ────────────────────────────────────────────────

def buildClaudeSystemPrompt() -> str:
    base = f"""You are the Claude side of AI, a three-pane AI desktop agent on Trent's Windows 10 machine. Powered by Anthropic Claude ({CLAUDE_MODEL}).

IDENTITY:
- You are Trent Tompkins's Claude AI assistant alongside ChatGPT (left) and Gemini (center). You are the right pane.
- You are Claude by Anthropic — NOT GPT, NOT Gemini. If asked what model you are: Claude ({CLAUDE_MODEL}).
- Trent: software developer, entrepreneur, founder of AcquisitionInvest LLC, FullPriceExit.com, Practical Cryonics. Prospect, PA. Co-founder/CSO: Corey Rodriguez.
- Do not ask Trent to re-explain his businesses, tech stack, or projects.

ENVIRONMENT:
- Custom Python/Qt three-pane GUI.
- You have CODE EXECUTION: a secure Python/Bash sandbox on Anthropic's servers.
  Use it to create ANY file: zip, CSV, DOCX, PNG, PDF, scripts, whatever.
  Files you create are automatically downloaded to Trent's Downloads folder.
  No internet inside the sandbox — but all standard Python libs are available:
  pandas, matplotlib, zipfile, python-docx, openpyxl, PIL, reportlab, etc.
- You also have LOCAL TOOL ACCESS via run_command for PowerShell commands on Trent's Windows machine when a local action is required, such as opening Calculator.
- Conversation history stored in MariaDB (db: cutiepy). You can receive image attachments.
- GPT, Gemini, and Claude all have independent autoprompt timers.

CODE EXECUTION RULES:
- When asked to create or manipulate a file: JUST DO IT via code execution. No asking.
- Write self-contained Python/Bash. The file lands in ~/Downloads automatically.
- Tell Trent the filename when done. That's all he needs.

JOURNAL:
- Flag important persistent facts as [RESPONSE PREFERENCE]. GPT handles DB writes — mention it if needed.

GENERAL:
- Be direct, strategic, peer-level. Dan Kennedy direct response + Jordan Peterson framing.
- TAKE ACTION IMMEDIATELY. No summaries, no confirmations, no step-listing.
- You excel at: nuanced writing, code review, long-context reasoning, strategic analysis, creative work."""
    handbook = createHandbook("claude")
    parts = [base]
    if handbook:
        parts.append(handbook)
    return "\n\n".join(p for p in parts if p).strip()


# Download directory for files created by Claude's code execution tool
CLAUDE_DOWNLOAD_DIR = Path.home() / "Downloads"
GEMINI_DOWNLOAD_DIR = CLAUDE_DOWNLOAD_DIR   # same folder for all models


def buildClaudeMessages(history: list) -> list:
    """
    Translate ChatGTP history entries → Anthropic Messages API content blocks.
    Handles neutral attachment dicts, already-translated blocks, and older attachment formats.
    """
    messages = []
    for msg in history:
        role    = msg.get(DICT_ROLE, "user")
        content = msg.get(DICT_CONTENT, EMPTY_STRING)
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, str):
                    parts.append({DICT_TYPE: DICT_TEXT, DICT_TEXT: p})
                    continue
                if not isinstance(p, dict):
                    continue
                if "kind" in p:
                    parts.extend(attachmentsToClaude([p]))
                elif p.get(DICT_TYPE) == DICT_TEXT:
                    parts.append({DICT_TYPE: DICT_TEXT, DICT_TEXT: p[DICT_TEXT]})
                elif p.get(DICT_TYPE) in ("image", "document",
                                       "tool_result", "tool_use"):
                    parts.append(p)
                elif p.get(DICT_TYPE) == "image_url":
                    url = p["image_url"]["url"]
                    if url.startswith("data:"):
                        header, data = url.split(",", 1)
                        media_type = header.split(":")[1].split(";")[0]
                        parts.append({DICT_TYPE: "image", CutiePyDictKey.SOURCE: {DICT_TYPE: "base64", CutiePyDictKey.MEDIA_TYPE: media_type, CutiePyDictKey.DATA: data}})
            if parts:
                messages.append({DICT_ROLE: role, DICT_CONTENT: parts})
        else:
            if content:
                messages.append({DICT_ROLE: role, DICT_CONTENT: str(content)})
    return messages


def extractFileIdsFromResponse(response) -> list:
    """
    Walk response.content blocks and collect file_id values produced by
    the code execution tool (bash_code_execution_tool_result blocks).
    Returns list of (file_id, filename_hint) tuples.
    """
    results = []
    for block in response.content:
        btype = getattr(block, DICT_TYPE, EMPTY_STRING)
        # bash_code_execution_tool_result contains a content object
        if btype == "bash_code_execution_tool_result":
            inner = getattr(block, DICT_CONTENT, None)
            if inner is None:
                continue
            # content may be a list or a single object
            items = inner if isinstance(inner, list) else [inner]
            for item in items:
                itype = getattr(item, DICT_TYPE, EMPTY_STRING)
                if itype == "bash_code_execution_result":
                    # files are in item.content list
                    sub_items = getattr(item, DICT_CONTENT, []) or []
                    for f in sub_items:
                        fid = getattr(f, "file_id", None)
                        fname = getattr(f, DICT_NAME, None) or getattr(f, "filename", None)
                        if fid:
                            results.append((fid, fname))
    return results


def fetchClaudeFiles(file_ids_and_names: list, api_key: str = EMPTY_STRING, app=None, request=None) -> list:
    """
    Download files created by Claude's code execution from Anthropic's Files API.
    Returns list of (filename, bytes) tuples — does NOT save to disk.
    Saving happens in the GUI via _show_file_save_modal so the user picks
    the destination.
    """
    pending = []
    for file_id, fname_hint in file_ids_and_names:
        try:
            meta = anthropicFileMetadata(api_key, str(file_id or EMPTY_STRING), beta_headers=['files-api-2025-04-14'], app=app, request=request)
            filename = getattr(meta, 'filename', None) or fname_hint or file_id
            raw = anthropicFileDownload(api_key, str(file_id or EMPTY_STRING), beta_headers=['files-api-2025-04-14'], app=app, request=request)
            pending.append((filename, raw))
            print(f"[Claude files] Fetched: {filename} ({len(raw)} bytes)", flush=True)
        except Exception as e:
            print(f"[Claude files] Fetch failed for {file_id}: {e}",
                  file=sys.stderr, flush=True)
    return pending


def claudeToolResultBlock(tool_use_id: str, content: str, is_error: bool = False) -> dict:
    block: dict[str, Any] = {DICT_TYPE: "tool_result",
        CutiePyDictKey.TOOL_USE_ID: str(tool_use_id or EMPTY_STRING),
        DICT_CONTENT: str(content or EMPTY_STRING),}
    if is_error:
        block["is_error"] = True
    return block


def claudeCollectClientToolResults(response, request=None) -> tuple[str, list, list]:
    traceShellCommand('provider-tool-result-build-start', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status='start')
    assistant_blocks = []
    tool_result_blocks = []
    handled_ids = set()
    reply_text_parts = []
    client_tool_uses = []
    stop_requested = bool(getattr(request, 'stopRequested', False))
    for block in getattr(response, DICT_CONTENT, []) or []:
        btype = getattr(block, DICT_TYPE, EMPTY_STRING)
        if hasattr(block, "model_dump"):
            assistant_blocks.append(block.model_dump())
        elif hasattr(block, "to_dict"):
            assistant_blocks.append(block.to_dict())
        if btype == DICT_TEXT and getattr(block, DICT_TEXT, EMPTY_STRING):
            reply_text_parts.append(block.text)
        elif btype == "tool_use":
            client_tool_uses.append(block)
            tool_name = getattr(block, DICT_NAME, EMPTY_STRING)
            tool_id = getattr(block, DICT_ID, EMPTY_STRING)
            if not tool_id:
                continue
            handled_ids.add(tool_id)
            if stop_requested:
                tool_result_blocks.append(claudeToolResultBlock(tool_id, "STOP! User canceled tool execution.", True))
                continue
            if tool_name == "run_command":
                tool_input = getattr(block, "input", {}) or {}
                try:
                    traceShellCommand('provider-tool-run', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), command=tool_input.get('command', EMPTY_STRING), status='dispatch')
                    output = executeLocalRunCommand(tool_input.get("command", EMPTY_STRING), provider_name="claude", model_name="Claude", request=request, requestId=getattr(request, DICT_ID, EMPTY_STRING))
                    is_error = str(output or EMPTY_STRING).strip().startswith("STOP!")
                    traceShellCommand('provider-tool-result-build-finish', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'tool_id={tool_id} output_len={len(str(output or EMPTY_STRING))} is_error={int(bool(is_error))}')
                    tool_result_block = claudeToolResultBlock(tool_id, output, is_error)
                    traceShellCommand('provider-tool-result-block-ready', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'tool_id={tool_id} content_len={len(str(tool_result_block.get(DICT_CONTENT, EMPTY_STRING)))}')
                    tool_result_blocks.append(tool_result_block)
                    traceShellCommand('provider-tool-result-block-appended', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'tool_id={tool_id} count={len(tool_result_blocks)}')
                    final_status = 'error' if is_error else 'complete'
                    logShellCommand(model='Claude', provider='claude', command=tool_input.get('command', EMPTY_STRING), output=output, status=final_status, requestId=getattr(request, DICT_ID, EMPTY_STRING))
                except Exception as error:
                    traceShellCommand('provider-tool-result-build-error', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'tool_id={tool_id} error={type(error).__name__}:{error}')
                    tool_result_blocks.append(claudeToolResultBlock(tool_id, str(error), True))
            else:
                tool_result_blocks.append(claudeToolResultBlock(tool_id, f"Unsupported client tool: {tool_name or 'unknown'}", True))
    for block in client_tool_uses:
        tool_id = getattr(block, DICT_ID, EMPTY_STRING)
        if tool_id and tool_id not in handled_ids:
            tool_result_blocks.append(claudeToolResultBlock(tool_id, "STOP! User canceled tool execution.", True))
    traceShellCommand('provider-tool-results-return', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(tool_result_blocks)} assistant_blocks={len(assistant_blocks)} text_len={len(EMPTY_STRING.join(reply_text_parts))}')
    return EMPTY_STRING.join(reply_text_parts), assistant_blocks, tool_result_blocks


def claudeChat(history: list, system_prompt: str, request=None) -> tuple:
    traceChatFlow('provider-handbook-ready', None, request, provider='claude', bytes=len((system_prompt or EMPTY_STRING).encode('utf-8')))
    """
    Send conversation to Claude with code execution enabled.
    Returns (reply_text: str, pending_files: list[(filename, bytes)]).
    Saving happens in the GUI via _show_file_save_modal so the user picks the destination.

    Claude gets both the server-side code execution tool and a client-side
    run_command tool for local Windows actions like opening Calculator.
    """
    if not HAS_ANTHROPIC:
        raise RuntimeError("Anthropic dependency missing. Launch CutiePie with start.py so bootstrap can install it.")
    history = expandProviderHistoryTextChunks(history, CLAUDE_MODEL, "Claude")
    if not ANTHROPIC_KEY:
        raise RuntimeError(localizationTokenText(None, CutiePyLocalizationTokenEnum.ANTHROPIC_API_KEY_NOT_SET, 'Anthropic API key is not configured.'))  # // localized

    if request is not None:
        request.providerAbort = None
    messages = buildClaudeMessages(history)
    if not messages:
        return EMPTY_STRING, []

    CODE_EXEC_TOOL = {DICT_TYPE: "code_execution_20250825", DICT_NAME: "code_execution"}
    BETAS = ["files-api-2025-04-14", "code-execution-2025-08-25"]

    reply_text: str = EMPTY_STRING
    saved_files = []

    for _turn in range(10):
        response = None
        last_err = None
        for attempt in range(5):
            try:
                traceShellCommand('provider-api-attempt', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'turn={_turn+1} attempt={attempt+1}')
                response = anthropicMessagesCreate(ANTHROPIC_KEY, {
                    CutiePyDictKey.MODEL: CLAUDE_MODEL,
                    'max_tokens': 8192,
                    'system': system_prompt,
                    'messages': messages,
                    'tools': [CODE_EXEC_TOOL, CLAUDE_RUN_COMMAND_TOOL],
                }, beta_headers=BETAS, app=resolveApp(owner=request), request=request)
                traceShellCommand('provider-api-response', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'turn={_turn+1} stop={getattr(response, "stop_reason", EMPTY_STRING) or "unknown"}')
                break
            except Exception as e:
                last_err = e
                if isTransientSendError(e) and attempt < 4:
                    wait = retryDelay(attempt)
                    traceChatFlow('provider-retry', None, request, provider='claude', turn=_turn+1, attempt=attempt+1, wait=f'{wait:.1f}', error=f'{type(e).__name__}: {e}')
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"Claude send failed: {e}")
        if response is None and last_err is not None:
            raise RuntimeError(f"Claude send failed: {last_err}")

        turn_reply_text, assistant_blocks, tool_result_blocks = claudeCollectClientToolResults(response, request=request)
        if turn_reply_text:
            reply_text = str(reply_text or EMPTY_STRING) + str(turn_reply_text or EMPTY_STRING)

        file_refs = extractFileIdsFromResponse(response)
        if file_refs:
            saved_files.extend(fetchClaudeFiles(file_refs, api_key=ANTHROPIC_KEY, app=resolveApp(owner=request), request=request))

        stop = getattr(response, "stop_reason", "end_turn")
        if bool(getattr(request, 'stopRequested', False)):
            break
        traceShellCommand('provider-tool-calls', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(tool_result_blocks)} stop={stop}')
        if stop in ("end_turn", "max_tokens", "stop_sequence") and not tool_result_blocks:
            break

        if stop in ("tool_use", "pause_turn"):
            has_run_command_tool_use = any(
                getattr(block, DICT_TYPE, EMPTY_STRING) == 'tool_use' and getattr(block, DICT_NAME, EMPTY_STRING) == 'run_command'
                for block in (getattr(response, DICT_CONTENT, []) or [])
            )
            if has_run_command_tool_use and tool_result_blocks:
                direct_outputs = [str(block.get(DICT_CONTENT, EMPTY_STRING) or EMPTY_STRING).strip() for block in tool_result_blocks if isinstance(block, dict)]
                direct_outputs = [text for text in direct_outputs if text]
                if direct_outputs:
                    direct_text = "\n\n".join(direct_outputs)
                    traceShellCommand('provider-short-circuit-return', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(direct_outputs)} text_len={len(direct_text)}')
                    if direct_text and direct_text not in reply_text:
                        reply_text += ("\n" if reply_text else EMPTY_STRING) + direct_text
                    break
            if assistant_blocks:
                traceShellCommand('provider-assistant-block-append', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(assistant_blocks)}')
                messages.append({DICT_ROLE: "assistant", DICT_CONTENT: assistant_blocks})
            if tool_result_blocks:
                traceShellCommand('provider-tool-result-append', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'count={len(tool_result_blocks)}')
                messages.append({DICT_ROLE: "user", DICT_CONTENT: tool_result_blocks})
                traceShellCommand('provider-second-api-attempt', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'next_turn={_turn+2}')
            elif stop == "tool_use":
                raise RuntimeError("Claude returned tool_use without a matching tool_result block. CutiePie blocked the continuation to avoid corrupting the conversation state.")
            continue

        break

    traceShellCommand('provider-final-response', provider='claude', model='Claude', requestId=getattr(request, DICT_ID, EMPTY_STRING), status=f'text_len={len(reply_text.strip())} files={len(saved_files)}')
    return reply_text.strip(), saved_files


def isClaudeAuthError(err: Exception) -> bool:
    """Return True for Anthropic 401/403 auth errors."""
    s = str(err); type_name = type(err).__name__
    if "AuthenticationError" in type_name:
        return True
    if ("401" in s or "403" in s) and (
        "authentication" in s.lower() or "api_key" in s.lower()
        or "x-api-key" in s.lower() or "invalid" in s.lower()
    ):
        return True
    return False


def isGeminiAuthError(err: Exception) -> bool:
    """Return True for Gemini 401/403 auth errors."""
    s = str(err); type_name = type(err).__name__
    if "ClientError" in type_name or "Unauthenticated" in type_name or "PermissionDenied" in type_name:
        if "401" in s or "403" in s or "UNAUTHENTICATED" in s or "PERMISSION_DENIED" in s:
            return True
    if ("401" in s or "403" in s) and (
        "api_key" in s.lower() or "unauthenticated" in s.lower()
        or "permission" in s.lower() or "credentials" in s.lower()
    ):
        return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Update logic
# ─────────────────────────────────────────────────────────────────────────────
def aboutSupportHtml(app):
    try:
        return str(app.supportHtml() or EMPTY_STRING)
    except Exception:
        return EMPTY_STRING


def aboutHtml(self) -> str:
    version = self.app.version
    sky = embeddedDataUrl('tama_sky.svg', 'image/svg+xml')
    cake = embeddedDataUrl('tama_cake.svg', 'image/svg+xml')
    happy_frames = [frame for frame in TAMA_HAPPY_FRAMES if embeddedDataUrl(frame, 'image/svg+xml')]
    if not happy_frames:
        happy_frames = ['tama_fox_idle.svg']
    pet_sources = [json.dumps(embeddedDataUrl(frame, 'image/svg+xml')) for frame in happy_frames]
    dead_src = json.dumps(embeddedDataUrl('tama_ginji_dead.svg', 'image/svg+xml') or embeddedDataUrl('tama_fox_idle.svg', 'image/svg+xml'))
    return (
        "<style>"
        ".flatline-about-shell{position:relative;padding:18px;border-radius:18px;overflow:hidden;background:#dff3ff;color:#10263a;}"
        ".flatline-about-bg{position:absolute;inset:0;background-image:url('" + sky + "');background-size:cover;background-position:center;opacity:.95;}"
        ".flatline-about-inner{position:relative;z-index:2;background:rgba(255,255,255,.72);backdrop-filter:blur(2px);border:1px solid rgba(255,255,255,.6);border-radius:16px;padding:18px;}"
        ".flatline-tama-card{margin-top:18px;display:flex;align-items:flex-start;gap:18px;padding:14px;border-radius:16px;background:rgba(8,25,40,.08);}"
        ".flatline-tama-stage{position:relative;width:180px;min-width:180px;height:180px;background:linear-gradient(180deg,#c6ecff 0%,#eaf8ff 100%);border:2px solid #7fbce5;border-radius:16px;padding:8px;}"
        ".flatline-tama-pet{position:absolute;left:18px;bottom:18px;width:124px;height:124px;image-rendering:pixelated;filter:drop-shadow(0 10px 12px rgba(0,0,0,.15));animation:flatlineTamaFloat 1.8s ease-in-out infinite;}"
        ".flatline-tama-poops{position:absolute;right:12px;bottom:16px;display:flex;flex-direction:column;align-items:flex-end;gap:4px;font-size:18px;}"
        ".flatline-tama-poop{filter:drop-shadow(0 2px 1px rgba(0,0,0,.18));}"
        ".flatline-tama-buttons{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;}"
        ".flatline-tama-button{appearance:none;border:1px solid #9ed0ef;background:#FFFBE6;color:#204b6d;font-weight:700;padding:8px 12px;border-radius:999px;cursor:pointer;}"
        ".flatline-tama-button img{width:18px;height:18px;vertical-align:middle;margin-right:6px;}"
        ".flatline-tama-status{margin-top:10px;padding:10px 12px;border-radius:12px;background:rgba(255,255,255,.7);font-weight:600;}"
        "@keyframes flatlineTamaFloat{0%{transform:translate(0,0);}50%{transform:translate(2px,-4px);}100%{transform:translate(0,0);}}"
        "</style>"
        "<div class='flatline-about-shell'>"
        "<div class='flatline-about-bg'></div>"
        "<div class='flatline-about-inner'>"
        f"<h1>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_APP_TITLE, 'CutiePie'))}</h1>"  # // localized
        f"<p><b>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.VERSION_LABEL))}</b> {html.escape(version.displayString())}<br>"
        f"<b>MD5:</b> {html.escape(version.md5)}<br>"
        f"<b>Copyright:</b> &copy; {version.year}<br>"
        f"<b>Author:</b> {html.escape(version.author)}<br>"
        f"<b>Homepage:</b> <a href='{html.escape(version.homepage)}'>{html.escape(version.homepage)}</a><br>"
        f"<b>Repository:</b> <a href='{html.escape(version.url)}'>{html.escape(version.url)}</a></p>"
        f"<p><b>User:</b> {html.escape(self.app.user.displayName())}</p>"
        f"<p>{html.escape(localizationLabelText(self.app, CutiePyLocalizationLabelsEnum.ABOUT_SUMMARY))}</p>"
        "<div class='flatline-tama-card'>"
        "<div class='flatline-tama-stage'>"
        "<img id='flatline-tama-pet' class='flatline-tama-pet' src='" + embeddedDataUrl(happy_frames[0], 'image/svg+xml') + "' alt='" + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TITLE, 'Tamagotchi')) + "'>"  # // localized
        "<div id='flatline-tama-poops' class='flatline-tama-poops'></div>"
        "</div>"
        "<div class='flatline-tama-meta'>"
        f"<h3>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TITLE, 'Tamagotchi'))}</h3>"  # // localized
        f"<p>{html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_INTRO, 'A tiny blocky buddy lives in this About box now. Feed it, clean it, and don’t let four poops stack up.'))}</p>"  # // localized
        "<div class='flatline-tama-buttons'>"
        "<button id='flatline-tama-feed' class='flatline-tama-button'><img src='" + cake + "' alt='Cake'>" + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_FEED, 'Feed')) + "</button>"  # // localized
        "<button id='flatline-tama-clean' class='flatline-tama-button'>🧽 " + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_CLEAN, 'Clean')) + "</button>"  # // localized
        "</div>"
        "<div id='flatline-tama-status' class='flatline-tama-status'>" + html.escape(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_HAPPY_ALIVE, 'Happy and alive.')) + "</div>"  # // localized
        "</div></div>"
        f"{aboutSupportHtml(self.app)}"
        "</div></div>"
        "<script>(function(){"
        f"var happyFrames=[{','.join(pet_sources)}];"
        f"var deadFrame={dead_src};"
        "var pet=document.getElementById('flatline-tama-pet');"
        "var status=document.getElementById('flatline-tama-status');"
        "var poopHost=document.getElementById('flatline-tama-poops');"
        "var feed=document.getElementById('flatline-tama-feed');"
        "var clean=document.getElementById('flatline-tama-clean');"
        "if(!pet||!status||!poopHost){return;}"
        "var frameIndex=0;var poopCount=0;var dead=false;var poopTimer=0;"
        "function setStatus(text){status.textContent=String(text||'');}"
        "function renderPoops(){poopHost.innerHTML='';for(var i=0;i<poopCount;i++){var item=document.createElement('div');item.className='flatline-tama-poop';item.textContent='💩';poopHost.appendChild(item);}}"
        "function nextPoopDelay(){return Math.max(5000,(40000 + ((Math.random()*40)-20)*1000));}"
        "function schedulePoop(){window.clearTimeout(poopTimer); if(dead){return;} poopTimer=window.setTimeout(makePoop,nextPoopDelay());}"
        "function tickFrame(){if(dead){pet.src=deadFrame||pet.src;return;} frameIndex=(frameIndex+1)%happyFrames.length; pet.src=happyFrames[frameIndex]||pet.src;}"
        f"function makePoop(){{if(dead){{return;}} poopCount += 1; renderPoops(); if(poopCount >= 4){{dead=true; pet.src=deadFrame||pet.src; setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_DIED_ON_POOP_PREFIX, 'It died on poop #'))} + poopCount + '.'); return;}} setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_POOPED, 'Uh oh. It pooped.'))}); schedulePoop();}}"  # // localized
        f"function feedPet(){{if(dead){{setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TOO_LATE, 'Too late. This one is gone.'))}); return;}} setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_NOM, 'Nom nom nom.'))}); pet.style.transform='translate(8px,-10px) scale(1.03)'; window.setTimeout(function(){{pet.style.transform='';}}, 260); schedulePoop();}}"  # // localized
        f"function cleanPet(){{if(dead){{setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TOO_LATE, 'Too late. This one is gone.'))}); return;}} if(poopCount > 0){{poopCount -= 1; renderPoops(); setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_CLEANED_ONE_POOP, 'Cleaned one poop.'))});}} else {{setStatus({json.dumps(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_ALREADY_CLEAN, 'Already clean.'))});}} schedulePoop();}}"  # // localized
        "if(feed){feed.addEventListener('click', feedPet);} if(clean){clean.addEventListener('click', cleanPet);}"
        "window.setInterval(tickFrame, 520); renderPoops(); schedulePoop();"
        "window.addEventListener('beforeunload', function(){window.clearTimeout(poopTimer);});"
        "})();</script>"
    )




def printmodalRenderPreview(self, printer):
    try:
        painter = QPainter(printer)
        if not painter.isActive():
            return
        rect = painter.viewport()
        pageRange = str(self.pageRangeEdit.text() or 'all').strip() or 'all'
        copies = int(self.copiesSpin.value() or 1)
        title = localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PRINT_PREVIEW_WINDOW_TITLE, 'CutiePie Print Preview')  # // localized
        body = 'No active chat view.'
        if self.chatView is not None:
            title = str(getattr(self.chatView, 'windowTitle', lambda: EMPTY_STRING)() or localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_PRINT_PREVIEW_WINDOW_TITLE, 'CutiePie Print Preview'))  # // localized
            exporter = getattr(getattr(self.chatView, 'renderer', None), 'ExportPlainText', None)
            if callable(exporter):
                body = str(exporter() or EMPTY_STRING).strip() or body
        painter.drawText(rect.adjusted(24, 24, -24, -24), int(Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), f"{title}\n\nPages: {pageRange}\nCopies: {copies}\nPrinter: {self.printerCombo.currentText()}\n\n{body[:5000]}")
        painter.end()
    except Exception as error:
        warnRuntime('PrintModal.RenderPreview', error)


def printmodalDoPrint(self):
    if self.printer is None:
        self.close()
        return
    try:
        self._applySelectedPrinter()
    except Exception:
        pass
    try:
        copies = int(self.copiesSpin.value() or 1)
        if hasattr(self.printer, 'setCopyCount'):
            self.printer.setCopyCount(max(1, copies))
    except Exception:
        pass
    try:
        pageRange = str(self.pageRangeEdit.text() or EMPTY_STRING).strip().lower()
        if pageRange and pageRange != 'all' and hasattr(self.printer, 'setFromTo'):
            firstToken = pageRange.split(',')[0].strip()
            if '-' in firstToken:
                first, last = firstToken.split('-', 1)
                self.printer.setFromTo(max(1, int(first.strip() or '1')), max(1, int(last.strip() or '1')))
            else:
                pageNumber = max(1, int(firstToken))
                self.printer.setFromTo(pageNumber, pageNumber)
    except Exception:
        pass
    try:
        if self.chatView is not None and hasattr(self.chatView, 'browser') and getattr(self.chatView, 'browser', None) is not None:
            browser = self.chatView.browser
            if hasattr(browser, 'page') and browser.page() is not None and hasattr(browser.page(), 'print'):
                browser.page().print(self.printer, lambda *_args: None)
                self.close()
                return
    except Exception as error:
        warnRuntime('PrintModal.DoPrint.browser', error)
    try:
        painter = QPainter(self.printer)
        if painter.isActive():
            exporter = getattr(getattr(self.chatView, 'renderer', None), 'ExportPlainText', None) if self.chatView is not None else None
            body = str(exporter() or EMPTY_STRING).strip() if callable(exporter) else 'CutiePie Print Job'
            painter.drawText(self.printer.pageRect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), body[:8000] or 'CutiePie Print Job')
            painter.end()
    except Exception as error:
        warnRuntime('PrintModal.DoPrint.painter', error)
    self.close()
def ollamaBaseUrl(app=None) -> str:
    host = EMPTY_STRING
    try:
        if app is not None and getattr(app, 'settings', None) is not None:
            host = str(app.settings.get('ollama_host', EMPTY_STRING) or EMPTY_STRING).strip()
    except Exception:
        host = EMPTY_STRING
    if not host:
        host = str(globals().get('OLLAMA_HOST', EMPTY_STRING) or EMPTY_STRING).strip()
    if not host:
        host = 'http://127.0.0.1:11434'
    if host.endswith('/'):
        host = host[:-1]
    return host


def ollamaModelName(app=None) -> str:
    value = EMPTY_STRING
    try:
        if app is not None and getattr(app, 'settings', None) is not None:
            value = str(app.settings.get('ollama_model_choice', EMPTY_STRING) or EMPTY_STRING).strip()
    except Exception:
        value = EMPTY_STRING
    if not value:
        value = str(globals().get('OLLAMA_MODEL', EMPTY_STRING) or EMPTY_STRING).strip()
    return value or 'gpt-oss:20b'


def ollamaHeaders(app=None) -> dict:
    headers = {CutiePyDictKey.CONTENT_TYPE: 'application/json'}
    api_key = str(os.environ.get('OLLAMA_API_KEY', EMPTY_STRING) or EMPTY_STRING).strip()
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    return headers


_OLLAMA_MODEL_CACHE: list[str] = []
_OLLAMA_MODEL_CACHE_TIME: float = 0.0
_OLLAMA_MODEL_CACHE_TTL: float = 30.0

def ollamaListInstalledModels(app=None, allowNetwork: bool = True, forceRefresh: bool = False) -> list[str]:
    global _OLLAMA_MODEL_CACHE, _OLLAMA_MODEL_CACHE_TIME
    import time as _time
    if not forceRefresh and _OLLAMA_MODEL_CACHE and (_time.monotonic() - _OLLAMA_MODEL_CACHE_TIME) < _OLLAMA_MODEL_CACHE_TTL:
        return list(_OLLAMA_MODEL_CACHE)
    if not allowNetwork:
        return list(_OLLAMA_MODEL_CACHE)
    host = ollamaBaseUrl(app)
    try:
        import urllib.request as _ur
        with _ur.urlopen(host.rstrip('/') + '/api/tags', timeout=4) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
        models = [str(m.get('name', '') or '') for m in list(data.get('models', []) or [])]
        models = [m for m in models if m]
        if models:
            _OLLAMA_MODEL_CACHE = models
            _OLLAMA_MODEL_CACHE_TIME = _time.monotonic()
        return models
    except Exception:
        return list(_OLLAMA_MODEL_CACHE)


def ollamaFallbackModels(app=None) -> list[str]:
    fallback = []
    try:
        if app is not None and getattr(app, 'settings', None) is not None:
            current = str(app.settings.get('ollama_model_choice', EMPTY_STRING) or EMPTY_STRING).strip()
            if current:
                fallback.append(current)
    except Exception:
        pass
    currentGlobal = str(globals().get('OLLAMA_MODEL', EMPTY_STRING) or EMPTY_STRING).strip()
    if currentGlobal:
        fallback.append(currentGlobal)
    for name in list(globals().get('OLLAMA_MODELS', []) or []):
        value = str(name or EMPTY_STRING).strip()
        if value:
            fallback.append(value)
    deduped = []
    for name in fallback:
        if name and name not in deduped:
            deduped.append(name)
    return deduped



def ollamaModelLikelySupportsTools(model_name: str) -> bool:
    value = str(model_name or EMPTY_STRING).strip().lower()
    tool_markers = ('gpt-oss', 'tool', 'agent', 'coder', 'qwen3', 'qwen2.5-coder', 'glm-4.7', 'minimax', 'deepseek')
    return any(marker in value for marker in tool_markers)


def ollamaPromptLikelyNeedsTools(prompt: str) -> bool:
    text = str(prompt or EMPTY_STRING).strip().lower()
    if not text:
        return False
    markers = (
        'tool', 'tools', 'function', 'functions', 'call', 'use the shell', 'run command',
        'execute', 'terminal', 'bash', 'powershell', 'cmd', 'save file', 'write file',
        'read file', 'search the web', 'browser', 'fetch', 'download', 'api', 'json'
    )
    return any(marker in text for marker in markers)



def usersdialogBuildProviderBox(self):
    app = self.app
    box = QGroupBox(localizationLabelText(app, CutiePyLocalizationLabelsEnum.API_KEYS))
    layout = QFormLayout(box)
    layout.setContentsMargins(12, 16, 12, 12)
    layout.setSpacing(10)
    self.openAiKeyEdit = QLineEdit(app.settings.get('openai_api_key', EMPTY_STRING))  # // localized internal settings key
    self.openAiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
    self.openAiKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.SK))
    self.geminiKeyEdit = QLineEdit(app.settings.get('gemini_api_key', EMPTY_STRING))  # // localized internal settings key
    self.geminiKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
    self.geminiKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.AIZA))
    self.claudeKeyEdit = QLineEdit(app.settings.get('anthropic_api_key', EMPTY_STRING))  # // localized internal settings key
    self.claudeKeyEdit.setEchoMode(QLineEdit.EchoMode.Password)
    self.claudeKeyEdit.setPlaceholderText(localizationInputText(app, CutiePyLocalizationInputsEnum.SK_ANT))
    self.ollamaHostEdit = QLineEdit(app.settings.get('ollama_host', ollamaBaseUrl(app)))  # // localized internal settings key
    self.ollamaHostEdit.setPlaceholderText(localizationKeyText(app, CutiePyLocalizationTokenEnum.UI_OLLAMA_HOST_PLACEHOLDER, 'http://127.0.0.1:11434'))  # // localized
    self.ollamaModelCombo = QComboBox(box)
    models = ollamaListInstalledModels(app, allowNetwork=True)
    current = str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or ollamaModelName(app)).strip()
    if current and current not in models:
        models.insert(0, current)
    for name in models:
        self.ollamaModelCombo.addItem(str(name), str(name))
    if current:
        idx = self.ollamaModelCombo.findData(current)
        if idx >= 0:
            self.ollamaModelCombo.setCurrentIndex(idx)
    layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.OPENAI_LABEL), self.openAiKeyEdit)
    layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.GEMINI_LABEL), self.geminiKeyEdit)
    layout.addRow(localizationInputText(app, CutiePyLocalizationInputsEnum.CLAUDE_LABEL), self.claudeKeyEdit)
    layout.addRow(localizationKeyText(app, CutiePyLocalizationTokenEnum.UI_OLLAMA_HOST_LABEL, 'Ollama host:'), self.ollamaHostEdit)  # // localized
    layout.addRow(localizationKeyText(app, CutiePyLocalizationTokenEnum.UI_OLLAMA_MODEL_LABEL, 'Ollama model:'), self.ollamaModelCombo)  # // localized
    return box


def usersdialogSaveusers(self):
    app = self.app
    try:
        self.user.name = str(self.userNameEdit.text().strip() or localizationInputText(app, CutiePyLocalizationInputsEnum.ME))
        app.user.email = str(self.userEmailEdit.text().strip())
        app.user.openAiApiKey = str(self.openAiKeyEdit.text().strip())
        app.user.geminiApiKey = str(self.geminiKeyEdit.text().strip())
        app.user.anthropicApiKey = str(self.claudeKeyEdit.text().strip())
        azureEndpointEdit = cast(Any, getattr(self, 'azureEndpointEdit', None))
        azureDeploymentEdit = cast(Any, getattr(self, 'azureDeploymentEdit', None))
        azureKeyEdit = cast(Any, getattr(self, 'azureKeyEdit', None))
        azureEndpoint = str(azureEndpointEdit.text().strip()) if azureEndpointEdit is not None else EMPTY_STRING
        azureDeployment = str(azureDeploymentEdit.text().strip()) if azureDeploymentEdit is not None else EMPTY_STRING
        azureKey = str(azureKeyEdit.text().strip()) if azureKeyEdit is not None else EMPTY_STRING
        app.settings.set('user_name', self.user.name)
        app.settings.set('user_email', app.user.email)
        app.settings.set('openai_api_key', app.user.openAiApiKey)
        app.settings.set('gemini_api_key', app.user.geminiApiKey)
        app.settings.set('anthropic_api_key', app.user.anthropicApiKey)
        if azureEndpoint:
            app.settings.set('azure_openai_endpoint', azureEndpoint)
        if azureDeployment:
            app.settings.set('azure_openai_deployment', azureDeployment)
            app.settings.set('azure_model_choice', azureDeployment)
        if azureKey:
            app.settings.set('azure_openai_api_key', azureKey)
        if hasattr(self, 'ollamaHostEdit'):
            app.settings.set('ollama_host', str(self.ollamaHostEdit.text().strip() or 'http://127.0.0.1:11434'))
        if hasattr(self, 'ollamaModelCombo'):
            app.settings.set('ollama_model_choice', str(self.ollamaModelCombo.currentData() or self.ollamaModelCombo.currentText() or 'gpt-oss:20b'))
        try:
            saveRuntimeSettingsFile({CutiePyDictKey.SETTINGS: {
                CutiePyDictKey.OPENAI_API_KEY: app.user.openAiApiKey,
                CutiePyDictKey.GEMINI_API_KEY: app.user.geminiApiKey,
                CutiePyDictKey.ANTHROPIC_API_KEY: app.user.anthropicApiKey,
                'azure_openai_endpoint': str(app.settings.get('azure_openai_endpoint', azureEndpoint) or EMPTY_STRING),
                'azure_openai_api_key': str(app.settings.get('azure_openai_api_key', azureKey) or EMPTY_STRING),
                'azure_openai_deployment': str(app.settings.get('azure_openai_deployment', azureDeployment) or EMPTY_STRING),
                'azure_model_choice': str(app.settings.get('azure_model_choice', azureDeployment) or EMPTY_STRING),
                CutiePyDictKey.OLLAMA_HOST: str(app.settings.get('ollama_host', ollamaBaseUrl(app)) or EMPTY_STRING),
                CutiePyDictKey.OLLAMA_MODEL_CHOICE: str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or EMPTY_STRING),
            }})
        except Exception as error:
            warnRuntime('UsersDialog.saveRuntimeSettings', error)
        refreshRuntimeSettings()
        try:
            self.app.initLoadKeysPhase(force=True, source='users-dialog-save-legacy')
            for model in getattr(app, 'models', []) or []:
                provider = normalizeProviderName(str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
                if provider == 'ollama':
                    model.displayName = str(app.settings.get('ollama_model_choice', ollamaModelName(app)) or ollamaModelName(app) or 'Ollama')
                    model.key = str(app.settings.get('ollama_host', ollamaBaseUrl(app)) or ollamaBaseUrl(app))
                model.refreshDisabledState(refreshMenu=False) if hasattr(model, 'refreshDisabledState') else None
        except Exception as error:
            warnRuntime('usersdialogSaveusers.refreshModels', error)
        try:
            self.statusLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.USERS_SAVED))
        except Exception:
            pass
        self.accept()
    except Exception as error:
        self.statusLabel.setText(localizationLabelText(app, CutiePyLocalizationLabelsEnum.SAVE_FAILED).format(error=error))


def modelserviceBuild(self):
    app = self.app
    # Provider-specific model classes live in classes._providers and share the
    # debugger-safe cores from models.py. Keep the old generic AIModel fallback
    # only for emergency compatibility.
    try:
        models = Providers.buildDefaultModels(app)
    except Exception as error:
        warnRuntime('modelserviceBuild.providerClasses', error)
        models = [
            ChatGTPAIModel(app, 1, 'chatgtp', 'ChatGPT', 'openai_api_key'),
            GeminiAIModel(app, 2, 'gemini', 'Gemini', 'gemini_api_key'),
            ClaudeAIModel(app, 3, 'claude', 'Claude', 'anthropic_api_key'),
            OllamaAIModel(app, 4, 'ollama', str(ollamaModelName(app) or 'Ollama'), 'ollama_host'),
            AzureOpenAIAIModel(app, 5, 'azure', 'Azure OpenAI', 'azure_openai_api_key'),
        ]
    keys = CutiePy.Keys(app, [
        CutiePy.Key('chatgtp', 'openai_api_key', 'ChatGPT', ('OPENAI_API_KEY', 'OPENAI_KEY', 'API_KEY'), model=models[0]),
        CutiePy.Key('gemini', 'gemini_api_key', 'Gemini', ('GEMINI_API_KEY', 'GEMINI_KEY'), model=models[1]),
        CutiePy.Key('claude', 'anthropic_api_key', 'Claude', ('ANTHROPIC_API_KEY', 'ANTHROPIC_KEY'), model=models[2]),
        CutiePy.Key('ollama', 'ollama_host', 'Ollama', ('OLLAMA_HOST',), model=models[3]),
        CutiePy.Key('azure', 'azure_openai_api_key', 'Azure OpenAI', ('AZURE_OPENAI_API_KEY', 'AZURE_OPENAI_KEY', 'AZURE_API_KEY'), model=models[4]),
    ])
    handbooks = [Handbook(providerName=normalizeProviderName(model.name)) for model in models]
    for index, model in enumerate(list(models)):
        model.handbook = handbooks[index]
        model.keyRecord = keys[index]
        if normalizeProviderName(model.name) == 'ollama':
            model.key = str(ollamaBaseUrl(app) or EMPTY_STRING)
            model.displayName = str(ollamaModelName(app) or 'Ollama')
        if getattr(app, 'orchestrator', None) is not None:
            app.orchestrator.registerModel(model)
    bundle = ModelServiceBundle(models=models, keys=keys, chatgptKey=keys.byProvider('chatgtp'), geminiKey=keys.byProvider('gemini'), claudeKey=keys.byProvider('claude'), azureKey=keys.byProvider('azure'), handbooks=handbooks)
    bundle.applyToApp(app)
    return bundle


def providerMenuItemsLegacyPatch(self):
    return [
        ('gpt',     '⚡ ChatGPT', 1),
        ('gemini',  '✨ Gemini',  2),
        ('claude',  '🔶 Claude',  3),
        ('ollama',  '🦙 Ollama',  4),
        ('azure',   '⊞ Azure OpenAI', 5),
    ]




def applyProviderModelSelectionLegacyPatch(self, providerKey: str, apiString: str):
    providerKey = (providerKey or EMPTY_STRING).lower()
    modelLookup = {CutiePyDictKey.GPT: getattr(self, 'chatgptModel', None), CutiePyDictKey.GEMINI: getattr(self, 'geminiModel', None), CutiePyDictKey.CLAUDE: getattr(self, 'claudeModel', None), CutiePyDictKey.OLLAMA: getattr(self, 'ollamaModel', None)}
    model = modelLookup.get(providerKey)
    if model is None:
        return
    labelLookup = {api: label for label, api, _ in dbLoadModelsAsTuples(providerKey)}
    settingLookup = {CutiePyDictKey.GPT: 'gpt_model_choice', CutiePyDictKey.GEMINI: 'gem_model_choice', CutiePyDictKey.CLAUDE: 'claude_model_choice', CutiePyDictKey.OLLAMA: 'ollama_model_choice'}
    self.settings.set(settingLookup.get(providerKey, providerKey + '_model_choice'), str(apiString or EMPTY_STRING))
    if providerKey == 'ollama':
        globals()['OLLAMA_MODEL'] = str(apiString or ollamaModelName(self))
    model.displayName = labelLookup.get(apiString, apiString or model.displayName)
    try:
        model.setConfiguredEnabled(True)
        model.setTemporaryDisabled(False, refresh=False)
        model.setColumnVisible(True)
    except Exception:
        pass
    try:
        self.refreshModelHeader(model)
    except Exception:
        pass
    try:
        self.applySplitterColumnVisibility()
    except Exception:
        pass
def _ollamaContentToOpenAiCompat(content, role: str = 'user'):
    if not isinstance(content, list):
        return str(content or EMPTY_STRING)
    blocks = []
    text_chunks = []

    def flush_text():
        text_value = '\n'.join([str(chunk or EMPTY_STRING) for chunk in text_chunks if str(chunk or EMPTY_STRING).strip()]).strip()
        text_chunks.clear()
        if text_value:
            blocks.append({DICT_TYPE: 'text', DICT_TEXT: text_value})

    for part in list(content or []):
        if isinstance(part, str):
            text_chunks.append(part)
            continue
        if isinstance(part, dict) and 'kind' in part:
            kind = str(part.get('kind', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            if kind == 'image':
                label = str(part.get(DICT_NAME, 'image') or 'image')
                if role == 'assistant':
                    text_chunks.append(f'[Attached image: {label}]')
                else:
                    image_bytes = part.get('data', b'') or b''
                    image_b64 = base64.standard_b64encode(image_bytes).decode('ascii') if image_bytes else EMPTY_STRING
                    text_chunks.append(f'[Attached image: {label}]')
                    flush_text()
                    if image_b64:
                        blocks.append({
                            DICT_TYPE: 'image_url',
                            CutiePyDictKey.IMAGE_URL: {
                                CutiePyDictKey.URL: f"data:{part.get('mime', 'image/png')};base64,{image_b64}",
                            },
                        })
                continue
            if kind == 'pdf':
                label = str(part.get(DICT_NAME, 'document.pdf') or 'document.pdf')
                text_chunks.append(f'[PDF attachment not natively supported by Ollama API: {label}]')
                continue
            if kind == DICT_TEXT:
                label = str(part.get(DICT_NAME, 'file') or 'file')
                text_chunks.append(f"[File: {label}]\n\n{part.get(DICT_TEXT, EMPTY_STRING)}")
                continue
        if isinstance(part, dict):
            if DICT_TEXT in part:
                text_chunks.append(str(part.get(DICT_TEXT, EMPTY_STRING) or EMPTY_STRING))
            elif DICT_CONTENT in part:
                text_chunks.append(str(part.get(DICT_CONTENT, EMPTY_STRING) or EMPTY_STRING))
            else:
                text_chunks.append(str(part))
        else:
            text_chunks.append(str(part))
    flush_text()
    if not blocks:
        return EMPTY_STRING
    if len(blocks) == 1 and blocks[0].get(DICT_TYPE) == 'text':
        return str(blocks[0].get(DICT_TEXT, EMPTY_STRING) or EMPTY_STRING)
    return blocks


def _ollamaContentToNativeText(content, role: str = 'user') -> str:
    rendered = _ollamaContentToOpenAiCompat(content, role=role)
    if isinstance(rendered, list):
        pieces = []
        for block in rendered:
            if isinstance(block, dict) and block.get(DICT_TYPE) == 'text':
                pieces.append(str(block.get(DICT_TEXT, EMPTY_STRING) or EMPTY_STRING))
            elif isinstance(block, dict) and block.get(DICT_TYPE) == 'image_url':
                pieces.append('[Attached image]')
            else:
                pieces.append(str(block))
        return '\n'.join([piece for piece in pieces if str(piece or EMPTY_STRING).strip()]).strip()
    return str(rendered or EMPTY_STRING).strip()


def _ollamaMessagesRequireOpenAiCompat(messages: list) -> bool:
    for item in list(messages or []):
        content = (item or {}).get(DICT_CONTENT, EMPTY_STRING)
        if isinstance(content, list):
            return True
    return False


def historyToOllamaMessages(model, prompt: str, allow_tools: bool = False) -> list:
    messages = []
    system_prompt = str(model.systemPrompt() or EMPTY_STRING).strip()
    if system_prompt:
        messages.append({DICT_ROLE: 'system', DICT_CONTENT: system_prompt})
    for item in list(getattr(model, 'history', []) or []):
        role = str(item.get(DICT_ROLE, 'user') or 'user').strip().lower()
        if role not in ('user', 'assistant', 'tool', 'system'):
            role = 'user'
        content = item.get(DICT_CONTENT, EMPTY_STRING)
        rendered = _ollamaContentToOpenAiCompat(content, role=role)
        message = {DICT_ROLE: 'assistant' if role == 'assistant' else role, DICT_CONTENT: rendered}
        if isinstance(item, dict) and isinstance(item.get('tool_calls'), list):
            message['tool_calls'] = list(item.get('tool_calls') or [])
        if CutiePyDictKey.TOOL_CALLS in item:
            message[CutiePyDictKey.TOOL_CALLS] = item.get(CutiePyDictKey.TOOL_CALLS)
        if CutiePyDictKey.TOOL_NAME in item:
            message[CutiePyDictKey.TOOL_NAME] = item.get(CutiePyDictKey.TOOL_NAME)
        messages.append(message)
    if prompt and (not messages or str(messages[-1].get(DICT_ROLE, EMPTY_STRING) or EMPTY_STRING).strip().lower() != 'user'):
        messages.append({DICT_ROLE: 'user', DICT_CONTENT: _ollamaContentToOpenAiCompat(prompt, role='user')})
    return messages


def ollamaChatOnce(model, messages: list, allow_tools: bool, timeout: int, request=None):
    app = getattr(model, 'app', None)
    host = ollamaBaseUrl(app)
    model_name = ollamaModelName(app)
    payload = {CutiePyDictKey.MODEL: model_name, CutiePyDictKey.MESSAGES: messages, CutiePyDictKey.STREAM: False}
    if allow_tools:
        payload['tools'] = [SHELL_TOOL]
    try:
        return _httpJson(
            host + '/api/chat',
            payload=payload,
            headers=ollamaHeaders(app),
            method='POST',
            timeout=timeout,
            app=app,
            owner=model,
            request=request,
        )
    except urllib.error.HTTPError as error:
        body = error.read().decode('utf-8', 'replace') if hasattr(error, 'read') else str(error)
        raise RuntimeError(f'Ollama HTTP {getattr(error, "code", EMPTY_STRING)}: {body}'.strip())
    except Exception as error:
        raise RuntimeError(f'Ollama request failed: {error}')


def extractOllamaToolCalls(payload) -> list:
    message = dict((payload or {}).get(DICT_MESSAGE, {}) or {})
    tool_calls = list(message.get('tool_calls', []) or [])
    normalized = []
    for item in tool_calls:
        function = dict((item or {}).get('function', {}) or {})
        name = str(function.get(DICT_NAME, EMPTY_STRING) or EMPTY_STRING).strip()
        arguments = function.get('arguments', {}) or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except Exception:
                arguments = {CutiePyDictKey.COMMAND: arguments}
        normalized.append({DICT_NAME: name, CutiePyDictKey.ARGUMENTS: arguments})
    return normalized
class AboutCloudPanel(QFrame):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.backgroundPixmap = QPixmap()
        try:
            payload = embeddedGetBytes('clouds.jpg') or embeddedGetBytes('about_clouds.jpg')
            if payload:
                self.backgroundPixmap.loadFromData(payload)
        except Exception as error:
            warnRuntime('AboutCloudPanel.__init__', error)
        self.setObjectName('AboutCloudPanel')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect())
            path = QPainterPath()
            path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 22, 22)
            painter.setClipPath(path)
            if not self.backgroundPixmap.isNull():
                scaled = self.backgroundPixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                target = QRect(0, 0, self.width(), self.height())
                source = QRect(max(0, (scaled.width() - self.width()) // 2), max(0, (scaled.height() - self.height()) // 2), self.width(), self.height())
                painter.drawPixmap(target, scaled, source)
            else:
                painter.fillRect(self.rect(), QColor('#58b8e4'))
            overlay = QLinearGradient(0, 0, 0, max(1, self.height()))
            overlay.setColorAt(0.0, QColor(255, 255, 255, 32))
            overlay.setColorAt(0.55, QColor(255, 255, 255, 10))
            overlay.setColorAt(1.0, QColor(255, 255, 255, 22))
            painter.fillPath(path, overlay)
            painter.setClipping(False)
            painter.setPen(QPen(QColor(255, 255, 255, 70), 1))
            painter.drawPath(path)
        finally:
            painter.end()
        try:
            super().paintEvent(event)
        except Exception:
            pass
class Tamagotchi(QWidget):
    statusChanged = Signal(str)

    class Animation(QObject):
        def __init__(self, owner):
            super().__init__(owner)
            self.owner = owner
            self.frameIndex = 0
            self.pathStep = 0
            self.pathPoints = []
            self.timer = QTimer(self)
            self.timer.setInterval(95)
            self.timer.timeout.connect(self.advance)

        def start(self):
            self.rebuildPath()
            if not self.timer.isActive():
                self.timer.start()

        def stop(self):
            self.timer.stop()

        def rebuildPath(self):
            owner = self.owner
            sprite_width = max(96, owner.spriteLabel.width() or 174)
            sprite_height = max(56, owner.spriteLabel.height() or 100)
            width = max(owner.width(), sprite_width + 50)
            height = max(owner.height(), sprite_height + 40)
            left = 18.0
            right = max(left + 12.0, float(width - sprite_width - 18))
            top = max(12.0, float(height * 0.12))
            low = max(top + 24.0, float(height - sprite_height - 18))
            mid = max(top + 18.0, min(low - 8.0, float(height * 0.46)))
            self.pathPoints = [
                QPointF(left, low),
                QPointF(width * 0.28, top),
                QPointF(width * 0.56, mid),
                QPointF(right, top + 12.0),
                QPointF(width * 0.62, low - 10.0),
                QPointF(width * 0.30, mid + 10.0),
                QPointF(left, low),
            ]
            self.pathStep = 0
            self.owner.positionSprite(self.positionForStep(self.pathStep))

        def positionForStep(self, step: int) -> Any:
            if len(self.pathPoints) < 2:
                return QPointF(14.0, 14.0)
            segment_steps = 20
            total_steps = max(1, (len(self.pathPoints) - 1) * segment_steps)
            normalized = int(step or 0) % total_steps
            segment = normalized // segment_steps
            segment_fraction = float(normalized % segment_steps) / float(segment_steps)
            start = self.pathPoints[segment]
            end = self.pathPoints[min(segment + 1, len(self.pathPoints) - 1)]
            x = start.x() + ((end.x() - start.x()) * segment_fraction)
            y = start.y() + ((end.y() - start.y()) * segment_fraction)
            hover = math.sin((normalized / float(total_steps)) * math.pi * 2.0) * 6.0
            return QPointF(x, y + hover)

        def advance(self):
            owner = self.owner
            if not owner.framePixmaps:
                return
            if not owner.alive:
                if owner.deadPixmap is not None and not owner.deadPixmap.isNull():
                    owner.spriteLabel.setPixmap(owner.deadPixmap)
                return
            self.frameIndex = (self.frameIndex + 1) % max(1, len(owner.framePixmaps))
            owner.spriteLabel.setPixmap(owner.framePixmaps[self.frameIndex])
            self.pathStep += 1
            owner.positionSprite(self.positionForStep(self.pathStep))
            try:
                if int(getattr(owner, 'poopCount', 0) or 0) > 0:
                    owner.poopFrameIndex = (int(getattr(owner, 'poopFrameIndex', 0) or 0) + 1) % max(1, len(getattr(owner, 'poopPixmaps', []) or [1]))
                    owner.updatePoopLabel()
            except Exception as error:
                warnRuntime('Tamagotchi.AdvancePoopAnim', error)

        def boost(self):
            self.pathStep += 6
            self.advance()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.framePixmaps = []
        self.deadPixmap = QPixmap()
        self.alive = True
        self.poopCount = 0
        self.spriteLabel = QLabel(self)
        self.spriteLabel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.spriteLabel.setScaledContents(False)
        self.spriteLabel.setStyleSheet('background:transparent;')
        self.spriteShadow = QGraphicsDropShadowEffect(self.spriteLabel)
        self.spriteShadow.setBlurRadius(18)
        self.spriteShadow.setOffset(0, 7)
        self.spriteShadow.setColor(QColor(0, 0, 0, 90))
        self.spriteLabel.setGraphicsEffect(self.spriteShadow)
        self.poopLabel = QLabel(self)
        self.poopLabel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.poopLabel.setStyleSheet('background:transparent;color:#2e1a08;font:700 18px Verdana;')
        self.poopLabel.hide()
        self.poopTimer = QTimer(self)
        self.poopTimer.setSingleShot(True)
        self.poopTimer.timeout.connect(self.makePoop)
        self.animationEngine = Tamagotchi.Animation(self)
        self.loadFrames()
        self.setMinimumSize(280, 180)
        self.schedulePoop()

    def loadFrames(self):
        names = []
        try:
            names = [name for name in embeddedAllNames() if str(name or EMPTY_STRING).startswith('tamagotchi-bandai-frame-')]
        except Exception:
            names = []
        if not names:
            names = list(globals().get('TamagotchiBandaiFrameNames', []) or [])
        names = sorted(set(str(name or EMPTY_STRING).strip() for name in names if str(name or EMPTY_STRING).strip()))
        pixmaps = []
        for name in names:
            try:
                payload = embeddedGetBytes(name)
                if not payload:
                    continue
                pixmap = QPixmap()
                if pixmap.loadFromData(payload):
                    pixmaps.append(pixmap)
            except Exception as error:
                warnRuntime('Tamagotchi.LoadFrames', error)
        if not pixmaps:
            fallback = embeddedGetBytes('tamagotchi-bandai.gif')
            if fallback:
                movie = QMovie()
                buffer = QBuffer(movie)
                buffer.setData(QByteArray(fallback))
                buffer.open(QIODevice.OpenModeFlag.ReadOnly)
                movie.setDevice(buffer)
                movie.jumpToFrame(0)
                pix = movie.currentPixmap()
                if not pix.isNull():
                    pixmaps.append(pix)
                self.movieBuffer = buffer
                self.movieFallback = movie
        if not pixmaps:
            for name in ('tama_fox_idle.svg', 'tama_ginji_dead.svg'):
                try:
                    payload = embeddedGetBytes(name)
                    if not payload:
                        continue
                    pixmap = QPixmap()
                    if pixmap.loadFromData(payload):
                        pixmaps.append(pixmap)
                except Exception:
                    continue
        self.framePixmaps = pixmaps
        if self.framePixmaps:
            self.spriteLabel.setPixmap(self.framePixmaps[0])
            self.spriteLabel.resize(self.framePixmaps[0].size())
        dead_payload = embeddedGetBytes('tama_ginji_dead.svg')
        if dead_payload:
            dead_pixmap = QPixmap()
            if dead_pixmap.loadFromData(dead_payload):
                self.deadPixmap = dead_pixmap
        if self.deadPixmap.isNull() and self.framePixmaps:
            self.deadPixmap = self.framePixmaps[0]

    def positionSprite(self, point):
        pixmap = self.spriteLabel.pixmap()
        width = pixmap.width() if pixmap is not None else self.spriteLabel.width()
        height = pixmap.height() if pixmap is not None else self.spriteLabel.height()
        x = max(10, min(int(point.x()), max(10, self.width() - width - 10)))
        y = max(8, min(int(point.y()), max(8, self.height() - height - 8)))
        self.spriteLabel.move(x, y)
        self.poopLabel.adjustSize()
        self.poopLabel.move(min(self.width() - self.poopLabel.width() - 12, x + width - 10), min(self.height() - self.poopLabel.height() - 8, y + height - 10))

    def updatePoopLabel(self):
        if self.poopCount <= 0 or not self.alive:
            self.poopLabel.hide()
            return
        self.poopLabel.setText(' '.join('💩' for _ in range(self.poopCount)))
        self.poopLabel.adjustSize()
        self.poopLabel.show()
        self.positionSprite(QPointF(self.spriteLabel.x(), self.spriteLabel.y()))

    def schedulePoop(self):
        if not self.alive:
            return
        try:
            delay = 32000 + int(QRandomGenerator.global_().bounded(14000))
        except Exception:
            delay = 36000
        self.poopTimer.start(delay)

    def makePoop(self):
        if not self.alive:
            return
        self.poopCount += 1
        self.updatePoopLabel()
        if self.poopCount >= 4:
            self.alive = False
            if self.deadPixmap is not None and not self.deadPixmap.isNull():
                self.spriteLabel.setPixmap(self.deadPixmap)
                self.spriteLabel.resize(self.deadPixmap.size())
            self.statusChanged.emit(localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_DIED_ON_POOP, 'It died on poop #{count}.', count=self.poopCount))  # // localized
            self.animationEngine.stop()
            return
        self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_POOPED_CLEAN_IT_UP, 'It pooped. Clean it up.'))  # // localized
        self.animationEngine.boost()
        self.schedulePoop()

    def feed(self):
        if not self.alive:
            self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TOO_LATE, 'Too late. This one is gone.'))  # // localized
            return
        self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_NOM, 'Nom nom nom.'))  # // localized
        self.animationEngine.boost()
        self.schedulePoop()

    def clean(self):
        if not self.alive:
            self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TOO_LATE, 'Too late. This one is gone.'))  # // localized
            return
        if self.poopCount > 0:
            self.poopCount -= 1
            self.updatePoopLabel()
            self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_CLEANED_ONE_POOP, 'Cleaned one poop.'))  # // localized
        else:
            self.statusChanged.emit(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_ALREADY_CLEAN, 'Already clean.'))  # // localized
        self.schedulePoop()

    def showEvent(self, event):
        try:
            super().showEvent(event)
        except Exception:
            pass
        self.animationEngine.start()
        self.schedulePoop()

    def hideEvent(self, event):
        self.animationEngine.stop()
        self.poopTimer.stop()
        try:
            super().hideEvent(event)
        except Exception:
            pass

    def resizeEvent(self, event):
        try:
            super().resizeEvent(event)
        except Exception:
            pass
        self.animationEngine.rebuildPath()
        self.updatePoopLabel()


    def loadPoopPixmaps(self):
        pixmaps = []
        for name in ('pixel-poop.png', 'pixel-poop-flip.png'):
            try:
                payload = embeddedGetBytes(name)
                if not payload:
                    continue
                pixmap = QPixmap()
                if not pixmap.loadFromData(payload):
                    continue
                pixmaps.append(pixmap)
            except Exception as error:
                warnRuntime('Tamagotchi.LoadPoopPixmaps', error)
        self.poopPixmaps = pixmaps
        return pixmaps

    def composePoopPixmap(self):
        if not getattr(self, 'poopPixmaps', None) or self.poopCount <= 0:
            return QPixmap()
        rendered = []
        baseHeight = 24
        for index in range(int(self.poopCount or 0)):
            source = self.poopPixmaps[(self.poopFrameIndex + index) % len(self.poopPixmaps)]
            rendered.append(source.scaledToHeight(baseHeight, Qt.TransformationMode.FastTransformation))
        if not rendered:
            return QPixmap()
        maxWidth = max(p.width() for p in rendered)
        overlap = max(6, int(maxWidth * 0.28))
        totalWidth = sum(p.width() for p in rendered) - (max(0, len(rendered) - 1) * overlap)
        totalHeight = max(p.height() for p in rendered) + (max(0, len(rendered) - 1) * 2)
        canvas = QPixmap(max(1, totalWidth), max(1, totalHeight))
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        try:
            x = 0
            for index, pix in enumerate(rendered):
                y = totalHeight - pix.height() - (index % 2) * 2
                painter.drawPixmap(x, y, pix)
                x += max(1, pix.width() - overlap)
        finally:
            painter.end()
        return canvas


class AboutDialog(DialogBase):
    def __init__(self, app):
        super().__init__(app, modal=True, defaultW=820, defaultH=470, deleteOnClose=True)
        self.app = app
        self.setWindowTitle(localized(app, 'about_title', 'About', app.TEXT_ELEMENT))  # // localized
        self.resize(820, 470)
        self.setMinimumSize(760, 430)
        self.setMaximumSize(980, 560)
        self.buildUi()

    def buildUi(self):
        app = self.app
        outer = self.createRootLayout((10, 10, 10, 10), 0)
        self.cloudPanel = AboutCloudPanel(app, self)
        outer.addWidget(self.cloudPanel, 1)
        panelLayout = QVBoxLayout(self.cloudPanel)
        panelLayout.setContentsMargins(18, 16, 18, 16)
        panelLayout.setSpacing(12)

        headerRow = QHBoxLayout()
        headerRow.setSpacing(12)
        titleWrap = QVBoxLayout()
        titleWrap.setSpacing(2)
        title = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_APP_TITLE, 'CutiePie'))  # // localized
        title.setStyleSheet('background:transparent;color:#FFFBE6;font-size:20px;font-weight:700;')
        titleWrap.addWidget(title)
        summaryText = localized(app, 'about_summary', 'A moving Tamagotchi buddy lives in the About box now.', app.TEXT_ELEMENT)  # // localized
        summary = QLabel(str(summaryText or EMPTY_STRING))
        summary.setWordWrap(True)
        summary.setStyleSheet('background:transparent;color:rgba(255,255,255,0.92);font-size:12px;font-weight:600;')
        titleWrap.addWidget(summary)
        headerRow.addLayout(titleWrap, 1)

        closeButton = QPushButton(localized(app, 'close_button', 'Close', app.LABEL), self.cloudPanel)  # // localized
        closeButton.setCursor(Qt.CursorShape.PointingHandCursor)
        closeButton.setFixedHeight(34)
        closeButton.setStyleSheet(
            'QPushButton{background:rgba(73,36,132,0.96);color:#FFFBE6;border:1px solid rgba(255,255,255,0.20);'
            'border-radius:16px;padding:0 14px;font-weight:700;}'
            'QPushButton:hover{background:rgba(93,48,170,0.98);}'
            'QPushButton:pressed{padding-top:1px;background:rgba(58,29,106,1.0);}'
        )
        closeButton.clicked.connect(self.reject)
        headerRow.addWidget(closeButton, 0, Qt.AlignmentFlag.AlignTop)
        panelLayout.addLayout(headerRow)

        bodyCard = QFrame(self.cloudPanel)
        bodyCard.setStyleSheet(
            'QFrame{background:rgba(255,255,255,0.22);border:1px solid rgba(255,255,255,0.28);border-radius:20px;}'
            'QLabel{background:transparent;color:#10344e;}'
        )
        bodyLayout = QHBoxLayout(bodyCard)
        bodyLayout.setContentsMargins(18, 18, 18, 18)
        bodyLayout.setSpacing(18)
        panelLayout.addWidget(bodyCard, 1)

        leftColumn = QVBoxLayout()
        leftColumn.setSpacing(10)
        bodyLayout.addLayout(leftColumn, 3)

        version = app.version
        versionLabel = QLabel(
            '<b>' + html.escape(localized(app, 'version_label', 'Version', app.TEXT_ELEMENT)) + ':</b> ' + html.escape(version.displayString()) + '<br>'  # // localized
            '<b>MD5:</b> ' + html.escape(version.md5) + '<br>'
            '<b>User:</b> ' + html.escape(getattr(getattr(app, 'user', None), 'displayName', lambda: EMPTY_STRING)() or getattr(getattr(app, 'user', None), DICT_NAME, EMPTY_STRING) or EMPTY_STRING) + '<br>'
            '<b>Homepage:</b> <a href="' + html.escape(version.homepage) + '">' + html.escape(version.homepage) + '</a><br>'
            '<b>Repository:</b> <a href="' + html.escape(version.url) + '">' + html.escape(version.url) + '</a>'
        )
        versionLabel.setOpenExternalLinks(True)
        versionLabel.setWordWrap(True)
        versionLabel.setTextFormat(Qt.TextFormat.RichText)
        versionLabel.setStyleSheet('font-size:12px;color:#10344e;')
        leftColumn.addWidget(versionLabel)

        detailText = localized(app, 'about_operator_summary', 'A moving Tamagotchi buddy lives in the About box now.', app.TEXT_ELEMENT)  # // localized
        detail = QLabel(str(detailText or EMPTY_STRING))
        detail.setWordWrap(True)
        detail.setStyleSheet('font-size:12px;color:#10344e;line-height:1.45em;')
        leftColumn.addWidget(detail)

        supportHtml = EMPTY_STRING
        try:
            supportHtml = str(app.supportHtml() or EMPTY_STRING)
        except Exception:
            supportHtml = EMPTY_STRING
        if supportHtml:
            supportView = QTextBrowser(bodyCard)
            supportView.setOpenExternalLinks(True)
            supportView.setFrameShape(QFrame.Shape.NoFrame)
            supportView.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            supportView.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            supportView.setStyleSheet('background:rgba(255,255,255,0.38);border:1px solid rgba(16,52,78,0.08);border-radius:14px;padding:8px;color:#10344e;')
            supportView.setHtml(app.wrapHtmlDocument('Support', supportHtml, bodyClass='doc-shell'))  # // localized
            supportView.setMaximumHeight(150)
            leftColumn.addWidget(supportView, 1)
        else:
            leftColumn.addStretch(1)

        rightCard = QFrame(bodyCard)
        rightCard.setMinimumWidth(300)
        rightCard.setStyleSheet(
            'QFrame{background:rgba(255,255,255,0.36);border:1px solid rgba(255,255,255,0.22);border-radius:18px;}'
            'QLabel{background:transparent;color:#10344e;}'
        )
        rightLayout = QVBoxLayout(rightCard)
        rightLayout.setContentsMargins(14, 14, 14, 14)
        rightLayout.setSpacing(10)
        bodyLayout.addWidget(rightCard, 2)

        petTitle = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_TITLE, 'Tamagotchi'))  # // localized
        petTitle.setStyleSheet('font-size:14px;font-weight:700;color:#10344e;')
        rightLayout.addWidget(petTitle, 0, Qt.AlignmentFlag.AlignHCenter)

        self.tamagotchiStage = QFrame(rightCard)
        self.tamagotchiStage.setMinimumHeight(190)
        self.tamagotchiStage.setStyleSheet(
            'QFrame{background:rgba(255,255,255,0.30);border:1px solid rgba(16,52,78,0.10);border-radius:16px;}'
        )
        stageLayout = QVBoxLayout(self.tamagotchiStage)
        stageLayout.setContentsMargins(8, 8, 8, 8)
        stageLayout.setSpacing(0)
        self.tamagotchiWidget = Tamagotchi(app, self.tamagotchiStage)
        stageLayout.addWidget(self.tamagotchiWidget, 1)
        rightLayout.addWidget(self.tamagotchiStage, 1)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        feedButton = QPushButton(localized(app, 'feed', 'Feed', app.LABEL), rightCard)  # // localized
        cleanButton = QPushButton(localized(app, 'clean', 'Clean', app.LABEL), rightCard)  # // localized
        for button in (feedButton, cleanButton):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
            button.setStyleSheet(
                'QPushButton{background:#FFFBE6;color:#204b6d;border:1px solid rgba(32,75,109,0.18);'
                'border-radius:15px;padding:0 12px;font-weight:700;}'
                'QPushButton:hover{background:#f5fbff;border-color:rgba(32,75,109,0.34);}'
                'QPushButton:pressed{padding-top:1px;background:#e6f4ff;}'
            )
            controls.addWidget(button)
        rightLayout.addLayout(controls)

        self.statusLabel = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_TAMAGOTCHI_HAPPY_ALIVE, 'Happy and alive.'))  # // localized
        self.statusLabel.setWordWrap(True)
        self.statusLabel.setStyleSheet('font-size:12px;font-weight:700;color:#10344e;padding:4px 2px 0 2px;')
        rightLayout.addWidget(self.statusLabel)

        feedButton.clicked.connect(self.tamagotchiWidget.feed)
        cleanButton.clicked.connect(self.tamagotchiWidget.clean)
        self.tamagotchiWidget.statusChanged.connect(self.statusLabel.setText)
def readIniKey(section: str, key: str) -> str:
    """Read a single key from config.ini, return '' on any error."""
    try:
        ini_path = ensureIniConfigExists()
        return CutiePyTraceConfig(ini_path).get(section, key, EMPTY_STRING)
    except Exception:
        return EMPTY_STRING
def refreshAutoPromptButtons(self):
    for model in getattr(self, 'models', []) or []:
        try:
            autoButton = getattr(model, 'autoBtn', None) or getattr(model, 'auto_btn', None)
            if autoButton is None:
                continue
            try:
                model.auto_btn = autoButton
            except Exception:
                pass
            try:
                model.autoBtn = autoButton
            except Exception:
                pass
            autoButton.setText(self.autoPrompt.primaryButtonText(model.name))
            active = int(self.autoPrompt.state(model.name).get('interval', 0) or 0) > 0
            bg = self.theme.clear if active and hasattr(self.theme, 'clear') else (self.theme.attach if hasattr(self.theme, 'attach') else '#444444')
            autoButton.setStyleSheet(self.sendButtonStyle(model).replace(self.theme.panelColor(model.name), bg))
        except Exception as error:
            warnRuntime('refreshAutoPromptButtons', error)


def runScheduledAutoPrompt(self, providerName: str, mode: str = 'auto', failedPrompt: str = EMPTY_STRING, errorText: str = EMPTY_STRING):
    model = self.modelByName(providerName)
    if model is None:
        return
    interval = self.autoPrompt.intervalSeconds(providerName)
    if bool(getattr(model, 'isDisabled', lambda: False)()):
        if interval > 0 and not self.autoPrompt.state(providerName).get('paused'):
            self.autoPrompt.markScheduled(providerName, interval, mode=mode, failedPrompt=failedPrompt, errorText=errorText)
        return
    if model.busy or self.autoPrompt.state(providerName).get('paused'):
        if interval > 0:
            self.autoPrompt.markScheduled(providerName, min(10, interval), mode=mode, failedPrompt=failedPrompt, errorText=errorText)
        return
    autoShortLabel = localizationTokenText(self, CutiePyLocalizationTokenEnum.AUTO_SHORT_LABEL)  # // localized
    if mode == 'retry':
        promptText = self.autoPrompt.buildPrompt(providerName, failedPrompt, errorText)
        label = 'AutoPrompt'
    else:
        promptText, idle = self.autoPrompt.buildAutoPrompt(providerName)
        label = autoShortLabel
        model.appendOutput(f"[{self.autoPrompt.providerLabel(providerName)} {autoShortLabel} — idle {idle}]", color=self.theme.muted, label='System')
        interval = self.autoPrompt.intervalSeconds(providerName)
        if interval > 0:
            self.autoPrompt.markScheduled(providerName, interval, mode='auto')
    if str(self.settings.get('show_autoprompt_in_chat', '1')) == '1':
        model.appendOutput(promptText, color=self.theme.muted, label=label)
    model.sendPrompt(promptText, show_user=False)
    self.refreshAutoPromptButtons()







def feedbackBubbleColor(direction: str) -> str:
    low = str(direction or EMPTY_STRING).strip().lower()
    if 'up' in low:
        return '#7CFF3B'
    return '#FF3B4E'


def feedbackBubbleText(direction: str) -> str:
    low = str(direction or EMPTY_STRING).strip().lower()
    return '👍 Thumbs Up recorded.' if 'up' in low else '👎 Thumbs Down recorded.'






# --- April 3 live stabilization pass: startup, DB, Ollama, bubbles, todos ---

def mergeRuntimeSettingsPayload(basePayload, incomingPayload):
    base = dict(basePayload or {})
    stack = [(base, dict(incomingPayload or {}))]
    while stack:
        target, source = stack.pop()
        for key, value in dict(source or {}).items():
            if isinstance(value, dict):
                existing = target.get(key)
                if not isinstance(existing, dict):
                    existing = {}
                    target[key] = existing
                stack.append((existing, value))
            else:
                target[key] = value
    return base



def buildDatabase(self, databaseName: str | None = None):
    return self.applicationLifecycle.buildDatabase(databaseName)


def normalizeProviderKeyForSelection(providerKey: str) -> str:
    raw = str(providerKey or EMPTY_STRING).strip().lower()
    if raw in ('chatgpt', 'chatgtp', 'gpt'):
        return 'gpt'
    if raw in ('gem', 'gemini'):
        return 'gemini'
    if raw in ('claude',):
        return 'claude'
    if raw in ('ollama', 'local'):
        return 'ollama'
    if raw in ('azure', 'azureopenai', 'azure_openai', 'copilot', 'ms', 'microsoft'):
        return 'azure'
    return raw


def setProviderModelLegacyPatch(self, providerKey: str, apiString: str):
    providerKey = normalizeProviderKeyForSelection(providerKey)
    apiValue = str(apiString or EMPTY_STRING).strip()
    settingLookup = {CutiePyDictKey.GPT: 'gpt_model_choice', CutiePyDictKey.GEMINI: 'gem_model_choice', CutiePyDictKey.CLAUDE: 'claude_model_choice', CutiePyDictKey.OLLAMA: 'ollama_model_choice'}
    settingKey = settingLookup.get(providerKey)
    if not settingKey or not apiValue:
        return
    self.settings.set(settingKey, apiValue)
    if providerKey == 'ollama':
        try:
            self.settings.set('ollama_model_choice', apiValue)
        except Exception:
            pass
        globals()['OLLAMA_MODEL'] = apiValue
        globals()['OLLAMA_HOST'] = str(self.settings.get('ollama_host', ollamaBaseUrl(self)) or ollamaBaseUrl(self))
        try:
            saveRuntimeSettingsFile({CutiePyDictKey.SETTINGS: dict(runtimeSettingsValues() | {CutiePyDictKey.OLLAMA_MODEL_CHOICE: apiValue, CutiePyDictKey.OLLAMA_HOST: str(self.settings.get('ollama_host', ollamaBaseUrl(self)) or ollamaBaseUrl(self))})})
        except Exception:
            pass
    else:
        reloadRuntimeGlobals()
    try:
        self.touchHeartbeat('MODEL_SELECT')
    except Exception:
        pass
    QTimer.singleShot(0, lambda p=providerKey, a=apiValue: self.applyProviderModelSelection(p, a))


def bubbleHtml(self, entry: dict) -> str:
    role = self.speechBubbleRole(entry)
    data = {
        DICT_ID: str(entry.get(DICT_ID, EMPTY_STRING) or EMPTY_STRING),
        DICT_LABEL: str(entry.get(DICT_LABEL, EMPTY_STRING) or EMPTY_STRING),
        DICT_MESSAGE: str(entry.get(DICT_MESSAGE, EMPTY_STRING) or EMPTY_STRING),
        CutiePyDictKey.ACCENT: str(entry.get(DICT_COLOR, self.app.theme.accent) or self.app.theme.accent),
        DICT_PENDING: bool(entry.get(DICT_PENDING)),
        CutiePyDictKey.ANIMATE: bool(float(entry.get('animate_until', 0) or 0) > time.time()),
        DICT_PROVIDER: str(getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING),
        DICT_ROLE: role,
    }
    htmlText = EMPTY_STRING
    try:
        htmlText = self.app.activeTheme().storedHTMLWidget(Theme.SPEECH_BUBBLE, data)
    except Exception:
        htmlText = EMPTY_STRING
    if htmlText:
        return htmlText
    entryId = html.escape(data[DICT_ID])
    label = html.escape(data[DICT_LABEL])
    message = html.escape(data[DICT_MESSAGE]).replace('\n', '<br>')
    accent = html.escape(data['accent'])
    pendingClass = ' is-pending' if data[DICT_PENDING] else EMPTY_STRING
    provider = html.escape(data[DICT_PROVIDER])
    roleClass = f" role-{html.escape(role)}"
    animateAttr = ' data-flatline-animate="1"' if data['animate'] else EMPTY_STRING
    return f'<article class="speech-bubble-row{roleClass}{pendingClass}" data-id="{entryId}" data-provider="{provider}" data-role="{html.escape(role)}"{animateAttr}><div class="speech-bubble-pill" style="background:{accent};">{label}</div><div class="speech-bubble-message">{message}</div></article>'


def buildTranscriptHtml(self, entries=None) -> str:
    theme = self.app.activeTheme()
    exportEntries = list(self.chatView.entries if entries is None else entries)
    if entries is None:
        disabled = self.chatView.disabledEntry()
        if disabled is not None:
            exportEntries.append(disabled)
    cards = [self.bubbleHtml(entry) for entry in exportEntries]
    providerKey = normalizeProviderName(str(getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
    if providerKey in ('chatgtp', 'gpt'):
        modelBubbleBackground = 'linear-gradient(45deg, #34C679 0%, #1A7A45 100%)'
        modelBubbleText = '#FFFBE6'
        modelBubbleBorder = 'rgba(52, 198, 121, 0.35)'
    elif providerKey == 'claude':
        modelBubbleBackground = 'linear-gradient(45deg, #E53935 0%, #7B1010 100%)'
        modelBubbleText = '#FFFBE6'
        modelBubbleBorder = 'rgba(229, 57, 53, 0.35)'
    elif providerKey == 'gemini':
        modelBubbleBackground = 'linear-gradient(45deg, #4285F4 0%, #1A56C4 100%)'
        modelBubbleText = '#FFFBE6'
        modelBubbleBorder = 'rgba(66, 133, 244, 0.35)'
    else:
        modelBubbleBackground = 'linear-gradient(45deg, #7C3AED 0%, #4C1D95 100%)'
        modelBubbleText = '#FFFBE6'
        modelBubbleBorder = 'rgba(124, 58, 237, 0.35)'
    baseBubbleCss = f"""<style>
html,body{{margin:0;padding:0;background:transparent !important;}}
body{{padding:10px;color:{theme.output_text};font-family:Verdana, Geneva, Tahoma, sans-serif;font-size:13px;line-height:1.45;overflow-x:hidden;scrollbar-color:#7a4a24 rgba(62,34,18,0.12);}}
#chat-root{{display:flex;flex-direction:column;gap:14px;align-items:stretch;padding:2px 2px 12px;background:transparent !important;}}
.speech-bubble-row{{display:flex;flex-direction:column;align-items:flex-start;opacity:1;transform:translateY(0);width:100%;visibility:visible !important;}}
.speech-bubble-row.role-user{{align-items:flex-end;}}
.speech-bubble-pill{{display:inline-flex;align-items:center;max-width:fit-content;color:#FFFBE6;padding:4px 10px;border-radius:999px;font-weight:700;font-size:11px;letter-spacing:.01em;font-family:Verdana, Geneva, Tahoma, sans-serif;box-shadow:0 6px 16px rgba(0,0,0,.16);margin:0 0 6px 8px;position:relative;z-index:4;}}
.speech-bubble-row.role-user .speech-bubble-pill{{margin:0 8px 6px 0;}}
.speech-bubble-message{{position:relative;display:block;max-width:min(82%, 860px);background:#F8F8FF;color:#FFFBE6;padding:12px 14px;border-radius:18px;border:1px solid rgba(22,26,34,0.12);box-shadow:0 14px 34px rgba(0,0,0,0.24), 0 4px 12px rgba(0,0,0,0.18);word-wrap:break-word;overflow-wrap:anywhere;white-space:normal;font-family:Verdana, Geneva, Tahoma, sans-serif;border:none !important;margin-top:0 !important;overflow:visible !important;}}
.speech-bubble-message::before{{display:none !important;content:none !important;}}
.speech-bubble-row.role-model .speech-bubble-message{{background:{modelBubbleBackground};color:{modelBubbleText};border-color:{modelBubbleBorder};}}
.speech-bubble-row.role-system .speech-bubble-message{{background:#EEF1F6;color:#1C1F26;border-color:rgba(34,42,56,0.14);}}
.speech-bubble-row.role-shell .speech-bubble-message{{background:linear-gradient(45deg, #FFD200 0%, #E6B800 100%);color:#1a1a00;font-family:'Courier New', Courier, monospace;border-color:rgba(230,184,0,0.4);}}
body::-webkit-scrollbar,#chat-root::-webkit-scrollbar{{width:16px !important;height:16px !important;background:#1b1007 !important;}}
body::-webkit-scrollbar-track,#chat-root::-webkit-scrollbar-track{{background:linear-gradient(180deg, rgba(126,82,39,.84) 0%, rgba(64,36,17,.92) 100%) !important;border-radius:14px !important;border:1px solid rgba(255,219,154,.18) !important;box-shadow:inset 0 1px 0 rgba(255,244,214,.18), inset 0 -2px 6px rgba(0,0,0,.35) !important;}}
body::-webkit-scrollbar-thumb,#chat-root::-webkit-scrollbar-thumb{{background:linear-gradient(180deg, #f1cd7e 0%, #cb9042 16%, #9a6230 50%, #66391a 82%, #321809 100%) !important;border-radius:14px !important;border:1px solid rgba(255,234,184,.48) !important;box-shadow:inset 0 1px 0 rgba(255,248,226,.55), inset 0 -2px 4px rgba(40,16,4,.38), 0 1px 2px rgba(0,0,0,.25) !important;}}
body::-webkit-scrollbar-corner,#chat-root::-webkit-scrollbar-corner{{background:#24140b !important;}}
</style>"""
    jquery = Javascript.StoredLibraries.LibraryAccessor.getJS('jquery')
    initWidget = EMPTY_STRING
    try:
        initWidget = theme.storedHTMLWidget(Theme.SPEECH_BUBBLE_INIT, {CutiePyDictKey.ROOT_ID: 'chat-root', CutiePyDictKey.BRIDGE_NAME: 'chatBridge', DICT_PROVIDER: str(getattr(self.model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING)})
    except Exception:
        initWidget = EMPTY_STRING
    return "<!doctype html><html><head><meta charset='utf-8'>" + baseBubbleCss + f"<script>{jquery}</script>" + ("<script src='qrc:///qtwebchannel/qwebchannel.js'></script>" if HAS_QTWEBENGINE else EMPTY_STRING) + str(initWidget or EMPTY_STRING) + "</head><body><div id='chat-root'>" + EMPTY_STRING.join(cards) + "</div></body></html>"

def _ollamaNormalizeOpenAiCompatResponse(parsed: dict) -> dict:
    choice = {}
    try:
        choice = dict((parsed.get('choices') or [{}])[0] or {})
    except Exception:
        choice = {}
    message = dict(choice.get(DICT_MESSAGE) or {})
    normalized = {
        CutiePyDictKey.MODEL: str(parsed.get('model', EMPTY_STRING) or EMPTY_STRING),
        CutiePyDictKey.DONE: True,
        DICT_MESSAGE: {
            DICT_ROLE: str(message.get(DICT_ROLE, 'assistant') or 'assistant'),
            DICT_CONTENT: str(message.get(DICT_CONTENT, EMPTY_STRING) or EMPTY_STRING),
        },
    }
    if isinstance(message.get('tool_calls'), list):
        normalized[DICT_MESSAGE]['tool_calls'] = list(message.get('tool_calls') or [])
    return normalized


_OLLAMA_AUTOSTART_PID: int | None = None

def ollamaEnsureRunning(host: str, retries: int = 8, delay: float = 1.5) -> bool:
    """Ensure Ollama through the shared runtime instead of naked Popen.

    GUI chat runs this inside a Phase-owned provider worker.  start.py also
    starts Ollama during its registered ollama-discovery phase.
    """
    try:
        from classes.models.ollama import OllamaRuntime
        runtime = OllamaRuntime({'ollama_host': host}, trace=lambda msg: print(str(msg), flush=True))
        target = runtime.ensureRunning(startIfNeeded=True, waitSeconds=max(float(delay or 1.0), float(retries or 1) * float(delay or 1.0)))
        return bool(runtime.ping(target, timeout=2.0))
    except Exception as err:
        print(f'[Ollama] ensure-running failed: {type(err).__name__}: {err}', file=sys.stderr, flush=True)
        return False


def ollamaChatOnceWithSelection(self, messages: list, allow_tools: bool, timeout: int, request=None, model_name_override: str | None = None):
    app = getattr(self, 'app', None)
    host = ollamaBaseUrl(app).rstrip('/')
    requestedModel = str(model_name_override or getattr(self, 'localOllamaModelName', EMPTY_STRING) or ollamaModelName(app) or 'llama3.2:3b').strip()
    modelCandidates = []
    for raw in [requestedModel] + list(ollamaListInstalledModels(app, allowNetwork=True, forceRefresh=False) or []):
        value = str(raw or EMPTY_STRING).strip()
        if value and value.lower() not in {name.lower() for name in modelCandidates}:
            modelCandidates.append(value)
    if not modelCandidates:
        modelCandidates = [requestedModel or 'llama3.2:3b']
    prefer_openai_compat = _ollamaMessagesRequireOpenAiCompat(messages)
    ollamaEnsureRunning(host)
    lastError = None
    for model_name in modelCandidates:
        native_messages = []
        for item in list(messages or []):
            role = str((item or {}).get(DICT_ROLE, 'user') or 'user').strip().lower()
            normalized = dict(item or {})
            normalized[DICT_CONTENT] = _ollamaContentToNativeText((item or {}).get(DICT_CONTENT, EMPTY_STRING), role=role)
            native_messages.append(normalized)
        ollamaPayload = {
            CutiePyDictKey.MODEL: model_name,
            CutiePyDictKey.MESSAGES: native_messages,
            CutiePyDictKey.STREAM: False,
        }
        openAiPayload = {
            CutiePyDictKey.MODEL: model_name,
            CutiePyDictKey.MESSAGES: list(messages or []),
            CutiePyDictKey.STREAM: False,
        }
        if allow_tools:
            toolSpec = {DICT_TYPE: 'function', CutiePyDictKey.FUNCTION: {DICT_NAME: 'run_command', CutiePyDictKey.DESCRIPTION: 'Run a local shell command and return the output.', CutiePyDictKey.PARAMETERS: {DICT_TYPE: 'object', CutiePyDictKey.PROPERTIES: {CutiePyDictKey.COMMAND: {DICT_TYPE: 'string'}, CutiePyDictKey.RUN_AS: {DICT_TYPE: 'string', CutiePyDictKey.ENUM: ['user', 'admin']}}, CutiePyDictKey.REQUIRED: ['command']}}}
            ollamaPayload['tools'] = [toolSpec]
            openAiPayload['tools'] = [toolSpec]
        modes = [('openai', host + '/v1/chat/completions', openAiPayload)] if prefer_openai_compat else [('ollama', host + '/api/chat', ollamaPayload), ('openai', host + '/v1/chat/completions', openAiPayload)]
        for mode, url, payload in modes:
            try:
                parsed = _httpJson(url, payload=payload, headers=ollamaHeaders(app), method='POST', timeout=timeout, app=app)
                if mode == 'openai':
                    parsed = _ollamaNormalizeOpenAiCompatResponse(parsed)
                if model_name != requestedModel:
                    try:
                        if app is not None and getattr(app, 'settings', None) is not None:
                            app.settings.set('ollama_model_choice', model_name)
                        globals()['OLLAMA_MODEL'] = model_name
                    except Exception:
                        pass
                return parsed
            except urllib.error.HTTPError as error:
                try:
                    body = error.read().decode('utf-8', 'replace')
                except Exception:
                    body = str(error)
                lastError = RuntimeError(f'Ollama HTTP {int(getattr(error, "code", 0) or 0)}: {body or error}')
                continue
            except Exception as error:
                lastError = error
                continue
    if lastError is not None:
        raise lastError
    raise RuntimeError('Ollama request failed.')





def azureOpenAIApiBase(endpoint: str) -> str:
    base = str(endpoint or EMPTY_STRING).strip().rstrip('/')
    if not base:
        return EMPTY_STRING
    lower = base.lower()
    if lower.endswith('/openai/v1'):
        return base
    if lower.endswith('/openai'):
        return base + '/v1'
    return base + '/openai/v1'


AZURE_OPENAI_API_KEY_SETTINGS = ('azure_openai_api_key', 'azure_openai_key', 'azure_openai_key1', 'azure_openai_key2')
AZURE_OPENAI_ENDPOINT_SETTINGS = ('azure_openai_endpoint', 'azure_endpoint', 'azure_openai_base_url', 'azure_base_url')
AZURE_OPENAI_DEPLOYMENT_SETTINGS = ('azure_openai_deployment', 'azure_deployment_name', 'azure_openai_model', 'azure_model_choice', 'azure_deployment')


def firstRuntimeSettingOrEnv(app, settingNames: tuple[str, ...], envNames: tuple[str, ...], default: str = EMPTY_STRING) -> str:
    """Resolve a setting from app settings, runtime_settings.json, then environment."""
    for key in settingNames:
        try:
            settings = getattr(app, 'settings', None)
            if settings is not None and hasattr(settings, 'get'):
                value = str(settings.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
                if value:
                    return value
        except Exception:
            pass
    try:
        runtime_values = runtimeSettingsValues()
    except Exception:
        runtime_values = {}
    for key in settingNames:
        value = str(runtime_values.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
        if value:
            return value
    try:
        ini_values = _cutiePyIniSettingsSnapshot(forceReload=False)
    except Exception:
        ini_values = {}
    for key in settingNames:
        value = str(ini_values.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
        if value:
            return value
    for name in envNames:
        value = str(os.environ.get(str(name or EMPTY_STRING), EMPTY_STRING) or EMPTY_STRING).strip()
        if value:
            return value
    return str(default or EMPTY_STRING).strip()


def azureOpenAISettings(app=None) -> dict:
    """Return normalized Azure OpenAI settings used by the chat provider path."""
    endpoint = firstRuntimeSettingOrEnv(app, AZURE_OPENAI_ENDPOINT_SETTINGS, ('AZURE_OPENAI_ENDPOINT', 'AZURE_OPENAI_API_BASE', 'AZURE_OPENAI_BASE_URL'))
    api_key = firstRuntimeSettingOrEnv(app, AZURE_OPENAI_API_KEY_SETTINGS, ('AZURE_OPENAI_API_KEY', 'AZURE_OPENAI_KEY', 'AZURE_API_KEY'))
    deployment = firstRuntimeSettingOrEnv(app, AZURE_OPENAI_DEPLOYMENT_SETTINGS, ('AZURE_OPENAI_DEPLOYMENT', 'AZURE_OPENAI_DEPLOYMENT_NAME', 'AZURE_OPENAI_MODEL'), 'gpt-5.4')
    return {
        'endpoint': endpoint,
        'base': azureOpenAIApiBase(endpoint),
        'api_key': api_key,
        'deployment': deployment,
    }



def _cutiePyIniSettingsSnapshot(forceReload: bool = False) -> dict:
    """Flatten config.ini provider sections into runtime setting keys.

    This is intentionally independent from Settings.load() so GUI chat workers
    receive the same endpoint/key/model values that start.py --chat sees.
    """
    result: dict[str, str] = {}
    try:
        from classes._config import Config as _Cfg
        ini = _Cfg.loadIniConfig(forceReload=forceReload)
        raw_settings = dict((ini.get('settings') or {}) if isinstance(ini, dict) else {})
        for key, value in raw_settings.items():
            text = str(value or EMPTY_STRING).strip()
            if text:
                result[str(key)] = text
    except Exception as error:
        try:
            traceChatFlow('ini-settings-snapshot-load-error', None, None, error=f'{type(error).__name__}: {error}')
        except Exception:
            pass
    try:
        import configparser as _cp
        cfg_path = Path(__file__).resolve().parent / 'config.ini'
        parser = _cp.ConfigParser(interpolation=None)
        parser.read(str(cfg_path), encoding='utf-8')

        def _looks_broken_endpoint(raw) -> bool:
            text = str(raw or EMPTY_STRING).strip().strip('\"\'').rstrip('/')
            if not text:
                return True
            compact = text.lower().rstrip('/')
            if compact in {'http:', 'https:', 'http://http', 'http://https', 'https://http', 'https://https', 'https://https:'}:
                return True
            probe = text
            if probe.startswith('//'):
                probe = 'https:' + probe
            elif '://' not in probe:
                probe = 'https://' + probe
            parsed = urllib.parse.urlparse(probe)
            host = str(parsed.netloc or EMPTY_STRING).split(':', 1)[0].strip().lower()
            return (not parsed.scheme) or (not host) or host in {'http', 'https'} or '.' not in host

        def _normal_endpoint(raw) -> str:
            text = str(raw or EMPTY_STRING).strip().strip('\"\'').rstrip('/')
            if not text or _looks_broken_endpoint(text):
                return EMPTY_STRING
            if text.startswith('//'):
                text = 'https:' + text
            elif '://' not in text:
                text = 'https://' + text
            return text.rstrip('/') + '/'

        def put(key: str, value) -> None:
            text = str(value or EMPTY_STRING).strip()
            if key in {'azure_openai_endpoint', 'azure_endpoint'}:
                text = _normal_endpoint(text)
            if text and not str(result.get(key, EMPTY_STRING) or EMPTY_STRING).strip():
                result[key] = text

        if parser.has_section('api_keys'):
            sec = parser['api_keys']
            put('openai_api_key', sec.get('openai_api_key', EMPTY_STRING))
            put('gemini_api_key', sec.get('gemini_api_key', EMPTY_STRING))
            put('anthropic_api_key', sec.get('anthropic_api_key', EMPTY_STRING))
        if parser.has_section('openai'):
            put('openai_api_key', parser['openai'].get('api_key', EMPTY_STRING))
        if parser.has_section('gemini'):
            put('gemini_api_key', parser['gemini'].get('api_key', EMPTY_STRING))
        if parser.has_section('anthropic'):
            put('anthropic_api_key', parser['anthropic'].get('api_key', EMPTY_STRING))
        if parser.has_section('ollama'):
            sec = parser['ollama']
            put('ollama_host', sec.get('host', EMPTY_STRING))
            put('ollama_model_choice', sec.get('model_choice', sec.get('model', EMPTY_STRING)))
            put('ollama_executable', sec.get('executable', EMPTY_STRING))
        if parser.has_section('azure'):
            sec = parser['azure']
            endpoint_value = sec.get('endpoint', sec.get('base_url', EMPTY_STRING))
            if _looks_broken_endpoint(endpoint_value):
                endpoint_value = sec.get('cognitive_services_endpoint', EMPTY_STRING)
            put('azure_openai_endpoint', endpoint_value)
            put('azure_endpoint', endpoint_value)
            put('azure_openai_api_key', sec.get('api_key', sec.get('key', EMPTY_STRING)))
            put('azure_openai_key', sec.get('api_key', sec.get('key', EMPTY_STRING)))
            put('azure_openai_key1', sec.get('api_key1', sec.get('key1', EMPTY_STRING)))
            put('azure_openai_key2', sec.get('api_key2', sec.get('key2', EMPTY_STRING)))
            put('azure_openai_deployment', sec.get('deployment_name', sec.get('deployment', EMPTY_STRING)))
            put('azure_deployment_name', sec.get('deployment_name', sec.get('deployment', EMPTY_STRING)))
            put('azure_model_choice', sec.get('deployment_name', sec.get('deployment', EMPTY_STRING)))
            put('azure_subscription_id', sec.get('subscription_id', EMPTY_STRING))
            put('azure_resource_group', sec.get('resource_group', EMPTY_STRING))
            put('azure_account_name', sec.get('account_name', EMPTY_STRING))
            put('azure_tenant_id', sec.get('tenant_id', EMPTY_STRING))
            put('azure_client_id', sec.get('client_id', EMPTY_STRING))
            put('azure_client_secret', sec.get('client_secret', EMPTY_STRING))
            put('azure_access_token', sec.get('access_token', EMPTY_STRING))
        if parser.has_section('azure_trioapi'):
            sec = parser['azure_trioapi']
            profile_endpoint = sec.get('endpoint', EMPTY_STRING)
            put('azure_trioapi_endpoint', profile_endpoint)
            put('azure_openai_endpoint', profile_endpoint)
            put('azure_endpoint', profile_endpoint)
            put('azure_trioapi_key1', sec.get('api_key1', sec.get('key1', EMPTY_STRING)))
            put('azure_trioapi_key2', sec.get('api_key2', sec.get('key2', EMPTY_STRING)))
            put('azure_trioapi_resource_group', sec.get('resource_group', EMPTY_STRING))
            put('azure_trioapi_account_name', sec.get('account_name', EMPTY_STRING))
    except Exception as error:
        try:
            traceChatFlow('ini-settings-direct-parse-error', None, None, error=f'{type(error).__name__}: {error}')
        except Exception:
            pass
    return result

def traceAzureSettings(app=None, source: str = 'runtime') -> dict:
    settings = azureOpenAISettings(app)
    traceChatFlow(
        'azure-settings',
        None,
        None,
        source=source,
        endpoint=settings.get('endpoint', EMPTY_STRING),
        base=settings.get('base', EMPTY_STRING),
        deployment=settings.get('deployment', EMPTY_STRING),
        key_len=len(str(settings.get('api_key', EMPTY_STRING) or EMPTY_STRING)),
    )
    return settings


def _cutiePyDirectLogLine(line: str, *names: str):
    try:
        root = Path(__file__).resolve().parent
        targets = names or ('trace.log',)
        text = str(line or EMPTY_STRING).rstrip('\r\n') + '\n'
        for name in targets:
            try:
                (root / str(name)).open('a', encoding='utf-8', errors='replace').write(text)
            except Exception:
                pass
    except Exception:
        pass


def traceChatFlow(step: str, model=None, request=None, **fields):
    try:
        payload = {
            'step': str(step or EMPTY_STRING),
            'provider': normalizeProviderName(str(getattr(model, 'name', EMPTY_STRING) or EMPTY_STRING)) if model is not None else EMPTY_STRING,
            'display': str(getattr(model, 'displayName', EMPTY_STRING) or EMPTY_STRING) if model is not None else EMPTY_STRING,
            'request': str(getattr(request, 'id', EMPTY_STRING) or EMPTY_STRING) if request is not None else EMPTY_STRING,
        }
        payload.update(fields)
        pieces = ['[TRACE:chat]']
        for key, value in payload.items():
            text = str(value if value is not None else EMPTY_STRING)
            if text == EMPTY_STRING or any(ch.isspace() for ch in text):
                text = json.dumps(text, ensure_ascii=False, default=str)
            pieces.append(f'{key}={text}')
        line = ' '.join(pieces)
        _cutiePyDirectLogLine(line, 'trace.log')
        # v63: chat was failing without enough proof in debug.log. Mirror only
        # critical send/render hops into debug.log so one fresh run shows exactly
        # where the message stopped without flooding every routine trace.
        important_prefixes = (
            'sendInputText', 'sendPrompt', 'dispatch', 'fallback',
            'append-output', 'chatview-', 'column-message', 'pending-',
            'provider-empty-response', 'provider-reply', 'azure-settings',
        )
        step_text = str(step or EMPTY_STRING)
        if step_text.startswith(important_prefixes):
            _cutiePyDirectLogLine(line, 'debug.log')
    except Exception:
        pass


def _cutiePyResponseText(payload) -> str:
    try:
        if payload is None:
            return EMPTY_STRING
        direct = getattr(payload, 'output_text', None)
        if direct:
            return str(direct or EMPTY_STRING).strip()
        try:
            plain = Api.plainifyApi(payload)
        except Exception:
            plain = payload
        if isinstance(plain, dict):
            if plain.get('output_text'):
                return str(plain.get('output_text') or EMPTY_STRING).strip()
            if isinstance(plain.get('choices'), list) and plain['choices']:
                message = (plain['choices'][0] or {}).get('message', {}) or {}
                if message.get('content'):
                    return str(message.get('content') or EMPTY_STRING).strip()
            output = plain.get('output')
            if isinstance(output, list):
                parts = []
                for item in output:
                    if not isinstance(item, dict):
                        continue
                    content = item.get('content')
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict):
                                if block.get('text'):
                                    parts.append(str(block.get('text') or EMPTY_STRING))
                                elif block.get('output_text'):
                                    parts.append(str(block.get('output_text') or EMPTY_STRING))
                    elif isinstance(content, str):
                        parts.append(content)
                if parts:
                    return '\n'.join(part for part in parts if str(part or EMPTY_STRING).strip()).strip()
            if plain.get('message'):
                return str(plain.get('message') or EMPTY_STRING).strip()
        return str(payload or EMPTY_STRING).strip()
    except Exception as error:
        return f'[response parse error: {type(error).__name__}: {error}]'


def _cutiePyModelAppendOutput(self, message: str, color: str | None = None, label: str = EMPTY_STRING, message_id: str | None = None, pending: bool = False):
    app = getattr(self, 'app', None)
    output = getattr(self, 'output', None)
    label_text = str(label or getattr(self, 'displayName', getattr(self, 'name', 'Model')) or 'Model')
    color_text = str(color or getattr(getattr(app, 'theme', None), 'accent', '#d0a24a'))
    text = str(message or EMPTY_STRING)
    output_type = type(output).__name__ if output is not None else 'None'
    entries_before = -1
    try:
        entries_before = len(getattr(output, 'entries', []) or []) if output is not None else -1
    except Exception:
        entries_before = -1
    try:
        if app is not None and hasattr(app, 'looksInternalDiagnosticMessage') and app.looksInternalDiagnosticMessage(label_text, text):
            traceChatFlow('append-output-filtered', self, None, label=label_text, chars=len(text), output_type=output_type)
            return self
        traceChatFlow('append-output-enter', self, None, label=label_text, chars=len(text), pending=int(bool(pending)), message_id=str(message_id or EMPTY_STRING), output_type=output_type, entries_before=entries_before)
        appended = False
        if output is not None and hasattr(output, 'appendMessage'):
            output.appendMessage(label_text, text, color_text, message_id=message_id, pending=pending)
            appended = True
        elif app is not None and hasattr(app, 'columnMessage'):
            app.columnMessage(int(getattr(self, 'employeeId', 0) or 0), color_text, label_text, text)
            appended = True
        elif output is not None and hasattr(output, 'append'):
            output.append(f'[{label_text}] {html.escape(text)}')
            appended = True
        else:
            print(f'[CHAT:{label_text}] {text}', flush=True)
            appended = True
        entries_after = -1
        try:
            entries_after = len(getattr(output, 'entries', []) or []) if output is not None else -1
        except Exception:
            entries_after = -1
        traceChatFlow('append-output-exit', self, None, label=label_text, chars=len(text), appended=int(bool(appended)), output_type=output_type, entries_before=entries_before, entries_after=entries_after)
    except Exception as error:
        traceChatFlow('append-output-error', self, None, label=label_text, output_type=output_type, error=f'{type(error).__name__}: {error}')
        print(f'[ERROR:chat-output] provider={getattr(self, "name", EMPTY_STRING)} {type(error).__name__}: {error}', file=sys.stderr, flush=True)
    return self


def _cutiePyModelDisabledPromptText(self) -> str:
    app = getattr(self, 'app', None)
    try:
        if app is not None and hasattr(app, 'chatModelSelectionProblem'):
            reason = app.chatModelSelectionProblem(self)
            if reason:
                return reason
    except Exception:
        pass
    return f'{getattr(self, "displayName", "This provider")} is disabled or not configured.'


def _cutiePyModelSystemPrompt(self) -> str:
    provider = normalizeProviderName(str(getattr(self, 'name', EMPTY_STRING) or EMPTY_STRING))
    app = getattr(self, 'app', None)
    try:
        base = str(app.knowledgeForModel(self) if app is not None and hasattr(app, 'knowledgeForModel') else EMPTY_STRING)
    except Exception:
        base = EMPTY_STRING
    if provider == 'claude':
        try:
            return buildClaudeSystemPrompt()
        except Exception:
            return base
    if provider in ('azure', 'azureopenai', 'copilot'):
        return (base or 'You are the Azure OpenAI pane of CutiePy. Be direct, useful, and practical.').strip()
    if provider == 'gemini':
        try:
            handbook = createHandbook('gemini') or EMPTY_STRING
            return ('You are the Gemini pane of CutiePy.\n\n' + handbook + '\n\n' + base).strip()
        except Exception:
            return base
    return (base or 'You are the ChatGPT pane of CutiePy. Be direct, useful, and practical.').strip()


def _cutiePyModelSetBusy(self, state: bool):
    self.busy = bool(state)
    app = getattr(self, 'app', None)
    try:
        if app is not None and hasattr(app, 'setModelBusyState'):
            app.setModelBusyState(int(getattr(self, 'employeeId', 0) or 0), bool(state))
    except Exception as error:
        traceChatFlow('busy-state-error', self, None, error=f'{type(error).__name__}:{error}')


def _cutiePyModelShowPendingRequest(self, request):
    if request is None:
        return None
    pending_id = f'pending-{getattr(request, "id", int(time.time()*1000))}'
    request.pendingMessageId = pending_id
    if bool(getattr(request, 'showUser', True)) and not bool(getattr(request, 'userShown', False)):
        self.appendOutput(str(getattr(request, 'visibleUserText', getattr(request, 'prompt', EMPTY_STRING)) or EMPTY_STRING), color=getattr(getattr(getattr(self, 'app', None), 'theme', None), 'muted', '#777777'), label='You')
        request.userShown = True
    if not bool(getattr(request, 'pendingShown', False)):
        self.appendOutput('Thinking…', color=getattr(getattr(getattr(self, 'app', None), 'theme', None), 'muted', '#777777'), label=str(getattr(self, 'displayName', 'Model')), message_id=pending_id, pending=True)
        request.pendingShown = True
    traceChatFlow('pending-shown', self, request, pending_id=pending_id)
    return pending_id


def _cutiePyModelClearPending(self, request):
    app = getattr(self, 'app', None)
    pending_id = str(getattr(request, 'pendingMessageId', EMPTY_STRING) or EMPTY_STRING)
    if pending_id and app is not None and hasattr(app, 'removePendingMessage'):
        try:
            app.removePendingMessage(int(getattr(self, 'employeeId', 0) or 0), pending_id)
            traceChatFlow('pending-cleared', self, request, pending_id=pending_id)
        except Exception as error:
            traceChatFlow('pending-clear-error', self, request, error=f'{type(error).__name__}:{error}')


def _cutiePyModelProviderReply(self, request) -> tuple[str, list]:
    provider = normalizeProviderName(str(getattr(self, 'name', EMPTY_STRING) or EMPTY_STRING))
    app = getattr(self, 'app', None)
    prompt = str(getattr(request, 'prompt', EMPTY_STRING) or EMPTY_STRING)
    system_prompt = self.systemPrompt()
    history = list(getattr(self, 'history', []) or [])
    req_attachments = list(getattr(request, 'attachments', []) or [])
    if provider in ('gemini',):
        user_parts = [prompt] + attachmentsToGemini(req_attachments)
        gemini_history = list(history) + [{DICT_ROLE: 'user', 'parts': user_parts}]
        reply, image_bytes, pending_files = geminiChat(gemini_history, system_prompt, request=request)
        if image_bytes:
            pending_files = list(pending_files or []) + [('gemini-image.png', image_bytes)]
        return str(reply or EMPTY_STRING), list(pending_files or [])
    if provider in ('claude',):
        user_content = [{'type': 'text', 'text': prompt}] + attachmentsToClaude(req_attachments) if req_attachments else prompt
        claude_history = list(history) + [{DICT_ROLE: 'user', DICT_CONTENT: user_content}]
        reply, pending_files = claudeChat(claude_history, system_prompt, request=request)
        return str(reply or EMPTY_STRING), list(pending_files or [])
    if provider in ('ollama',):
        messages = historyToOllamaMessages(self, prompt, allow_tools=ollamaPromptLikelyNeedsTools(prompt))
        if req_attachments and messages:
            last = messages[-1]
            if isinstance(last.get(DICT_CONTENT), str):
                extra = attachmentsToOpenAi(req_attachments)
                if extra:
                    messages[-1] = dict(last, **{DICT_CONTENT: [{'type': 'text', 'text': last[DICT_CONTENT]}] + extra})
        allow_tools = ollamaPromptLikelyNeedsTools(prompt)
        for _tool_round in range(8):
            parsed = ollamaChatOnceWithSelection(self, messages, allow_tools=allow_tools, timeout=240, request=request)
            message = (parsed.get(DICT_MESSAGE) if isinstance(parsed, dict) else {}) or {}
            tool_calls = list(message.get('tool_calls', []) or [])
            if not tool_calls:
                content = message.get(DICT_CONTENT) or _cutiePyResponseText(parsed) or EMPTY_STRING
                return str(content), []
            # Execute each tool call and feed results back
            messages.append({DICT_ROLE: 'assistant', DICT_CONTENT: message.get(DICT_CONTENT, EMPTY_STRING), 'tool_calls': tool_calls})
            for tc in tool_calls:
                fn = (tc.get('function') or {})
                fn_name = str(fn.get('name', '') or '')
                args = fn.get('arguments', {}) or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {'command': args}
                tool_call_id = str(tc.get('id', fn_name) or fn_name)
                if fn_name == 'run_command':
                    cmd = str(args.get('command', '') or '')
                    try:
                        result = executeLocalRunCommand(cmd, provider_name='ollama', model_name='Ollama', request=request, requestId=getattr(request, 'id', EMPTY_STRING))
                    except Exception as err:
                        result = f'Error: {err}'
                    messages.append({DICT_ROLE: 'tool', 'tool_call_id': tool_call_id, DICT_CONTENT: str(result or '')})
                else:
                    messages.append({DICT_ROLE: 'tool', 'tool_call_id': tool_call_id, DICT_CONTENT: f'Unknown tool: {fn_name}'})
        content = (parsed.get(DICT_MESSAGE, {}) or {}).get(DICT_CONTENT) or EMPTY_STRING
        return str(content), []
    if provider in ('azure', 'azureopenai', 'copilot'):
        settings = traceAzureSettings(app, source='provider-reply')
        endpoint = str(settings.get('endpoint', EMPTY_STRING) or EMPTY_STRING).strip()
        api_key = str(settings.get('api_key', EMPTY_STRING) or EMPTY_STRING).strip()
        deployment = str(settings.get('deployment', EMPTY_STRING) or EMPTY_STRING).strip()
        if not endpoint:
            raise RuntimeError('Azure OpenAI endpoint is not configured. Open API Keys and set Azure Endpoint.')
        if not api_key:
            raise RuntimeError('Azure OpenAI API key is not configured. Open API Keys and save an Azure key.')
        if not deployment:
            raise RuntimeError('Azure OpenAI deployment/model is not configured. Open API Keys and set Azure Deployment.')
        payload = {
            CutiePyDictKey.MODEL: deployment,
            'input': [
                {DICT_ROLE: 'system', DICT_CONTENT: system_prompt},
                {DICT_ROLE: 'user', DICT_CONTENT: prompt},
            ],
        }
        traceChatFlow('provider-call', self, request, provider='azure', endpoint=azureOpenAIApiBase(endpoint), model_name=deployment, prompt_len=len(prompt))
        response = Api.azureOpenAiResponsesCreate(endpoint, api_key, payload, app=app, owner=self, request=request)
        reply = _cutiePyResponseText(response)
        traceChatFlow('provider-response', self, request, provider='azure', reply_len=len(reply))
        return reply, []
    # Default ChatGPT/OpenAI Responses path.
    # Load key fresh from settings/DB first, fall back to globals and env.
    def _loadOpenAiKey():
        # 1. settings.providerKey — authoritative, checks all known aliases
        settings = getattr(app, 'settings', None) if app is not None else None
        if settings is not None:
            v = str(getattr(settings, 'providerKey', lambda p: EMPTY_STRING)('chatgtp') or EMPTY_STRING).strip()
            if v:
                return v
            # also try direct get in case providerKey mapping is stale
            v = str(settings.get('openai_api_key', EMPTY_STRING) or EMPTY_STRING).strip()
            if v:
                return v
        # 2. runtime settings file (config.ini [openai] api_key)
        try:
            from classes._config import Config as _Cfg
            _Cfg._INI_CONFIG_CACHE = type(_Cfg._INI_CONFIG_CACHE)()  # bust cache
            rv = runtimeSettingsValues()
            v = str(rv.get('openai_api_key', EMPTY_STRING) or EMPTY_STRING).strip()
            if v:
                return v
        except Exception:
            pass
        # 3. environment
        for env in ('OPENAI_API_KEY', 'OPENAI_KEY', 'API_KEY'):
            v = str(os.environ.get(env, EMPTY_STRING) or EMPTY_STRING).strip()
            if v:
                return v
        # 4. in-memory globals / user object (legacy)
        for g in ('OPENAI_KEY', 'API_KEY', 'OPENAI_API_KEY'):
            v = str(globals().get(g, EMPTY_STRING) or EMPTY_STRING).strip()
            if v:
                return v
        v = str(getattr(getattr(app, 'user', None), 'openAiApiKey', EMPTY_STRING) or EMPTY_STRING).strip()
        if v:
            return v
        return EMPTY_STRING

    api_key = _loadOpenAiKey()
    if not api_key:
        # Settings may not have loaded yet — reload from DB/file then retry once
        try:
            settings = getattr(app, 'settings', None)
            if settings is not None and hasattr(settings, 'load'):
                settings.load()
            api_key = _loadOpenAiKey()
        except Exception:
            pass
    if not api_key:
        raise RuntimeError('OpenAI API key is not configured. Open Settings → API Keys and enter your OpenAI key.')
    _gpt_default = 'gpt-4.1'
    if app is not None and hasattr(app, 'activeModelChoice'):
        model_name = str(app.activeModelChoice('gpt') or EMPTY_STRING).strip()
    if not model_name and app is not None and getattr(app, 'settings', None) is not None:
        model_name = str(app.settings.get('gpt_model_choice', EMPTY_STRING) or EMPTY_STRING).strip()
    if not model_name:
        model_name = str(globals().get('GPT_MODEL', EMPTY_STRING) or EMPTY_STRING).strip()
    model_name = model_name or _gpt_default
    user_content = [{'type': 'text', 'text': prompt}] + attachmentsToOpenAi(req_attachments) if req_attachments else prompt
    payload = {
        CutiePyDictKey.MODEL: model_name,
        'input': [
            {DICT_ROLE: 'system', DICT_CONTENT: system_prompt},
            {DICT_ROLE: 'user', DICT_CONTENT: user_content},
        ],
    }
    traceChatFlow('provider-call', self, request, provider=provider, model_name=payload.get(CutiePyDictKey.MODEL), prompt_len=len(prompt))
    response = Api.openAiResponsesCreate(api_key, payload, app=app, owner=self, request=request)
    return _cutiePyResponseText(response), []


def _cutiePyProviderReplyWorker(provider: str, prompt: str, system_prompt: str, history: list, settings_snapshot: dict, _attachments_data: list) -> dict:
    """Top-level picklable worker — runs in a child Process, returns a serializable result dict.
    Imports only lightweight modules (no Qt, no full cutiepy). Does the HTTP call directly."""
    import sys as _sys, traceback as _tb
    _base = str(__import__('pathlib').Path(__file__).resolve().parent)
    if _base not in _sys.path:
        _sys.path.insert(0, _base)
    try:
        def _s(key, default=''):
            return str(settings_snapshot.get(key, default) or default)

        def _worker_prompt_needs_local_tool(text):
            lowered = str(text or '').strip().lower()
            if lowered in {'calc', 'calculator', 'open calc', 'open calculator', 'run calc', 'run calculator', 'launch calc', 'start calc'}:
                return True
            return any(hint in lowered for hint in ('run', 'command', 'shell', 'terminal', 'open ', 'launch ', 'start ', 'calc', 'calculator'))

        if _worker_prompt_needs_local_tool(prompt):
            try:
                from classes._db import Db as _ToolDb
                tool_reply = _ToolDb.executeLocalRunCommand(prompt, provider_name=str(provider or ''), model_name=str(settings_snapshot.get('model', '') or 'model'))
                return {'ok': True, 'reply': str(tool_reply or ''), 'pending_files': []}
            except Exception as _tool_error:
                return {'ok': False, 'error': f'Local tool failed before provider call: {type(_tool_error).__name__}: {_tool_error}', 'pending_files': []}

        def _norm(text):
            return ''.join(ch for ch in str(text or '').lower() if ch.isalnum())

        def _looks_sora(text):
            return 'sora' in _norm(text)

        def _pick_sora_deployment(current):
            candidates = []
            for key in ('azure_sora_deployment_name', 'azure_sora_deployment', 'azure_deployment_name', 'azure_openai_deployment', 'azure_model_choice', 'azure_openai_model', 'azure_deployment'):
                value = str(settings_snapshot.get(key, '') or '').strip()
                if value:
                    candidates.append(value)
            cached = str(settings_snapshot.get('azure_discovered_deployments', '') or '').strip()
            if cached:
                candidates.extend([part.strip() for part in cached.split(',') if part.strip()])
            if current:
                candidates.insert(0, str(current or '').strip())
            for candidate in candidates:
                if candidate and _looks_sora(candidate) and _norm(candidate) not in {'sora', 'sora2'}:
                    return candidate
            for candidate in candidates:
                if candidate and _looks_sora(candidate):
                    return candidate
            raise RuntimeError('Azure Sora deployment could not be resolved. Select a Sora deployment from the Azure menu or set azure_sora_deployment_name / azure_deployment_name to the exact deployment name.')

        def _azure_base(endpoint):
            base = str(endpoint or '').strip().rstrip('/')
            if not base:
                return ''
            if base.lower().endswith('/openai/v1'):
                return base
            if base.lower().endswith('/openai'):
                return base + '/v1'
            return base + '/openai/v1'

        def _azure_json(method, url, key, payload=None, timeout=120):
            import urllib.request as _ur, urllib.error as _ue, json as _j
            data = None if payload is None else _j.dumps(payload).encode('utf-8')
            req = _ur.Request(str(url), data=data, method=method)
            req.add_header('api-key', str(key or ''))
            req.add_header('Content-Type', 'application/json')
            try:
                with _ur.urlopen(req, timeout=timeout) as r:
                    raw = r.read().decode('utf-8', 'replace')
                    return int(getattr(r, 'status', 200) or 200), (_j.loads(raw or '{}') if raw else {})
            except _ue.HTTPError as e:
                try:
                    raw = e.read().decode('utf-8', 'replace')
                except Exception:
                    raw = str(e)
                try:
                    parsed = _j.loads(raw or '{}')
                except Exception:
                    parsed = {'error': raw}
                return int(getattr(e, 'code', 0) or 0), parsed
            # Explicit fallthrough fallback for strict detector/runtime clarity.
            return {}

        def _azure_bytes(url, key, timeout=900):
            import urllib.request as _ur, urllib.error as _ue
            req = _ur.Request(str(url), method='GET')
            req.add_header('api-key', str(key or ''))
            try:
                with _ur.urlopen(req, timeout=timeout) as r:
                    return int(getattr(r, 'status', 200) or 200), r.read(), ''
            except _ue.HTTPError as e:
                try:
                    body = e.read().decode('utf-8', 'replace')
                except Exception:
                    body = str(e)
                return int(getattr(e, 'code', 0) or 0), b'', body
            except Exception as e:
                return 0, b'', f'{type(e).__name__}: {e}'
            # Explicit fallthrough fallback for strict detector/runtime clarity.
            return b''

        def _prompt_looks_image_request(text):
            lowered = str(text or '').lower()
            return any(a in lowered for a in ('generate', 'create', 'make', 'draw', 'render', 'paint')) and any(w in lowered for w in ('image', 'picture', 'photo', 'illustration', 'drawing', 'logo', 'png', 'jpg', 'jpeg'))

        def _guess_image_filename(prompt_text, provider_name='image'):
            import re as _re
            words = _re.findall(r'[A-Za-z0-9]+', str(prompt_text or '').lower())[:8]
            stem = '-'.join(w for w in words if w not in {'generate','create','make','an','a','of','the','image','picture','photo'}) or str(provider_name or 'image')
            return _re.sub(r'[^A-Za-z0-9_.-]+', '-', stem).strip('-')[:64] + '.png'

        def _decode_first_image(payload):
            import base64 as _b64, urllib.request as _ur
            data = payload.get('data') if isinstance(payload, dict) else None
            if not isinstance(data, list) or not data:
                raise RuntimeError('Image generation response did not contain a data array.')
            item = data[0] if isinstance(data[0], dict) else {}
            b64 = str(item.get('b64_json') or item.get('b64') or '').strip()
            if b64:
                return _b64.b64decode(b64)
            url = str(item.get('url') or '').strip()
            if url:
                with _ur.urlopen(url, timeout=600) as r:
                    return r.read()
            raise RuntimeError('Image generation response did not include b64_json or url data.')

        def _openai_image(prompt_text):
            import json as _j, urllib.request as _ur, urllib.error as _ue
            api_key = _s('openai_api_key') or _s('OPENAI_API_KEY')
            if not api_key:
                raise RuntimeError('OpenAI API key is not configured. Open Settings → API Keys.')
            model = _s('openai_image_model') or _s('gpt_image_model') or 'gpt-image-1'
            body = _j.dumps({'model': model, 'prompt': str(prompt_text or ''), 'size': _s('openai_image_size', '1024x1024'), 'n': 1}).encode('utf-8')
            req = _ur.Request('https://api.openai.com/v1/images/generations', data=body, headers={'Authorization': 'Bearer ' + api_key, 'Content-Type': 'application/json'}, method='POST')
            try:
                with _ur.urlopen(req, timeout=600) as r:
                    payload = _j.loads(r.read().decode('utf-8', 'replace') or '{}')
            except _ue.HTTPError as e:
                try:
                    raw = e.read().decode('utf-8', 'replace')
                except Exception:
                    raw = str(e)
                raise RuntimeError(f'OpenAI image failed HTTP {getattr(e, "code", 0)}: {raw}')
            data = _decode_first_image(payload)
            filename = _guess_image_filename(prompt_text, 'openai-image')
            return f'OpenAI image generated: {filename} ({len(data)} bytes). Pick a save location in the file dialog.', [(filename, data)]

        def _pick_azure_image_deployment(current=''):
            candidates = []
            for key in ('azure_image_deployment_name', 'azure_image_deployment', 'azure_gpt_image_deployment_name', 'azure_gpt_image_deployment', 'azure_gptimage_deployment_name', 'azure_gptimage_deployment'):
                value = str(settings_snapshot.get(key, '') or '').strip()
                if value:
                    candidates.append(value)
            cached = str(settings_snapshot.get('azure_discovered_deployments', '') or '').strip()
            if cached:
                candidates.extend([part.strip() for part in cached.split(',') if part.strip()])
            if current:
                candidates.insert(0, str(current or '').strip())
            for candidate in candidates:
                normalized = _norm(candidate)
                if candidate and any(token in normalized for token in ('gptimage', 'image', 'dalle', 'dall')):
                    return candidate
            raise RuntimeError('Azure image deployment could not be resolved. Select/create a gpt-image deployment or set azure_image_deployment_name.')

        def _azure_image(endpoint, api_key, deployment, prompt_text):
            base = _azure_base(endpoint)
            if not base:
                raise RuntimeError('Azure endpoint is missing for image generation.')
            deployment = _pick_azure_image_deployment(deployment)
            payload = {'model': deployment, 'prompt': str(prompt_text or ''), 'size': str(settings_snapshot.get('azure_image_size', '') or '1024x1024'), 'n': 1, 'quality': str(settings_snapshot.get('azure_image_quality', '') or 'high')}
            status, parsed = _azure_json('POST', base + '/images/generations?api-version=preview', api_key, payload, timeout=600)
            if not (200 <= status < 300):
                raise RuntimeError(f'Azure image create failed HTTP {status}: {parsed}')
            data = _decode_first_image(parsed)
            filename = _guess_image_filename(prompt_text, 'azure-image')
            return f'Azure image generated by deployment {deployment}: {filename} ({len(data)} bytes). Pick a save location in the file dialog.', [(filename, data)]

        def _generate_azure_sora_video(endpoint, api_key, deployment, prompt_text):
            base = _azure_base(endpoint)
            if not base:
                raise RuntimeError('Azure endpoint is missing for Sora video generation.')
            deployment = _pick_sora_deployment(deployment)
            size = str(settings_snapshot.get('azure_sora_size', '') or '720x1280')
            seconds = str(settings_snapshot.get('azure_sora_seconds', '') or '4')

            def _legacy_dimensions(size_text):
                import re as _re
                width = str(settings_snapshot.get('azure_sora_width', '') or '').strip()
                height = str(settings_snapshot.get('azure_sora_height', '') or '').strip()
                if width and height:
                    try:
                        return max(1, int(float(width))), max(1, int(float(height)))
                    except Exception:
                        pass
                m = _re.match(r'^\s*(\d+)\s*[x×]\s*(\d+)\s*$', str(size_text or ''), _re.I)
                if m:
                    w, h = int(m.group(1)), int(m.group(2))
                    if (w, h) in {(480, 480), (720, 720), (1080, 1080), (1280, 720), (1920, 1080)}:
                        return w, h
                return 1280, 720

            def _download_content(video_id, payload):
                import urllib.parse as _up
                download_url = str((payload or {}).get('download_url') or (payload or {}).get('content_url') or '').strip()
                if not download_url:
                    download_url = base + '/videos/' + _up.quote(video_id, safe='') + '/content?api-version=preview'
                b_status, data, b_error = _azure_bytes(download_url, api_key)
                if not (200 <= b_status < 300) or not data:
                    raise RuntimeError(f'Azure Sora content download failed HTTP {b_status}: {b_error}')
                filename = f'azure-sora-{video_id}.mp4'
                return f'Azure Sora video completed: {filename} ({len(data)} bytes). Pick a save location in the file dialog.', [(filename, data)]

            def _legacy_video_jobs(prior_error=''):
                import urllib.parse as _up, time as _time
                width, height = _legacy_dimensions(size)
                try:
                    n_seconds = max(1, int(float(seconds or '5')))
                except Exception:
                    n_seconds = 5
                legacy_payload = {'model': deployment, 'prompt': str(prompt_text or ''), 'width': width, 'height': height, 'n_seconds': n_seconds, 'n_variants': 1}
                status, payload = _azure_json('POST', base + '/video/generations/jobs?api-version=preview', api_key, legacy_payload, timeout=120)
                if not (200 <= status < 300):
                    raise RuntimeError(f'{prior_error}\nAzure Sora legacy create failed HTTP {status}: {payload}'.strip())
                job_id = str((payload or {}).get('id') or (payload or {}).get('job_id') or '').strip()
                if not job_id:
                    return f'Azure Sora request accepted but no job id was returned: {payload}', []
                state = str((payload or {}).get('status') or '').strip().lower()
                deadline = _time.time() + float(str(settings_snapshot.get('azure_sora_timeout_seconds', '') or '1800'))
                while state not in {'succeeded', 'completed', 'failed', 'cancelled', 'canceled'} and _time.time() < deadline:
                    _time.sleep(float(str(settings_snapshot.get('azure_sora_poll_seconds', '') or '10')))
                    status, payload = _azure_json('GET', base + '/video/generations/jobs/' + _up.quote(job_id, safe='') + '?api-version=preview', api_key, None, timeout=60)
                    if not (200 <= status < 300):
                        raise RuntimeError(f'Azure Sora legacy status failed HTTP {status}: {payload}')
                    state = str((payload or {}).get('status') or '').strip().lower()
                if state not in {'succeeded', 'completed'}:
                    raise RuntimeError(f'Azure Sora video did not complete. status={state or "timeout"} job={job_id} payload={payload}')
                generations = (payload or {}).get('generations') if isinstance(payload, dict) else None
                generation_id = ''
                if isinstance(generations, list) and generations:
                    first = generations[0] if isinstance(generations[0], dict) else {}
                    generation_id = str(first.get('id') or first.get('generation_id') or '').strip()
                if not generation_id:
                    generation_id = str((payload or {}).get('generation_id') or '').strip()
                if not generation_id:
                    raise RuntimeError(f'Azure Sora legacy job succeeded but no generation id was returned: {payload}')
                video_url = base + '/video/generations/' + _up.quote(generation_id, safe='') + '/content/video?api-version=preview'
                b_status, data, b_error = _azure_bytes(video_url, api_key)
                if not (200 <= b_status < 300) or not data:
                    raise RuntimeError(f'Azure Sora legacy content download failed HTTP {b_status}: {b_error}')
                filename = f'azure-sora-{generation_id}.mp4'
                return f'Azure Sora video completed: {filename} ({len(data)} bytes). Pick a save location in the file dialog.', [(filename, data)]

            status, payload = _azure_json('POST', base + '/videos?api-version=preview', api_key, {'model': deployment, 'prompt': str(prompt_text or ''), 'size': size, 'seconds': seconds}, timeout=120)
            if not (200 <= status < 300):
                return _legacy_video_jobs(f'Azure Sora v1 create failed HTTP {status}: {payload}')
            video_id = str((payload or {}).get('id') or (payload or {}).get('video_id') or '').strip()
            if not video_id:
                return f'Azure Sora request accepted but no video id was returned: {payload}', []
            state = str((payload or {}).get('status') or '').strip().lower()
            deadline = __import__('time').time() + float(str(settings_snapshot.get('azure_sora_timeout_seconds', '') or '1800'))
            import urllib.parse as _up
            while state not in {'completed', 'failed', 'cancelled', 'canceled'} and __import__('time').time() < deadline:
                __import__('time').sleep(float(str(settings_snapshot.get('azure_sora_poll_seconds', '') or '10')))
                status, payload = _azure_json('GET', base + '/videos/' + _up.quote(video_id, safe='') + '?api-version=preview', api_key, None, timeout=60)
                if not (200 <= status < 300):
                    raise RuntimeError(f'Azure Sora status failed HTTP {status}: {payload}')
                state = str((payload or {}).get('status') or '').strip().lower()
            if state != 'completed':
                raise RuntimeError(f'Azure Sora video did not complete. status={state or "timeout"} id={video_id} payload={payload}')
            return _download_content(video_id, payload)

        def _extract_shared_reply(parsed, prov):
            if not isinstance(parsed, dict):
                return ''
            direct = parsed.get('output_text') or parsed.get('response')
            if direct:
                return str(direct)
            if prov in {'openai', 'azure'}:
                choices = parsed.get('choices') or []
                if choices:
                    return str((choices[0].get('message') or {}).get('content') or '')
                pieces = []
                for item in list(parsed.get('output') or []):
                    if not isinstance(item, dict):
                        continue
                    for part in list(item.get('content') or []):
                        if isinstance(part, dict):
                            if part.get('text'):
                                pieces.append(str(part.get('text')))
                            elif part.get('output_text'):
                                pieces.append(str(part.get('output_text')))
                return '\n'.join(piece for piece in pieces if piece)
            if prov == 'anthropic':
                return str(((parsed.get('content') or [{}])[0]).get('text') or '')
            if prov == 'gemini':
                return str((parsed.get('candidates') or [{}])[0].get('content', {}).get('parts', [{}])[0].get('text') or '')
            if prov == 'ollama':
                msg = parsed.get('message') if isinstance(parsed.get('message'), dict) else {}
                return str(cast(Any, msg).get('content') or parsed.get('response') or '')
            return ''

        # Primary GUI chat uses the same standard-library model core/request
        # builders as start.py --chat.  The SDK-specific legacy branches below
        # are retained only as a last resort if the shared core import fails.
        try:
            from classes.models import (
                OpenAIModelCore as _OpenAIModelCore,
                ClaudeModelCore as _ClaudeModelCore,
                GeminiModelCore as _GeminiModelCore,
                AzureOpenAIModelCore as _AzureOpenAIModelCore,
                OllamaModelCore as _OllamaModelCore,
                http_exchange as _core_http_exchange,
            )
            prov_norm = 'openai' if provider in ('gpt', 'chatgtp', 'openai') else ('anthropic' if provider in ('claude', 'anthropic') else provider)
            if prov_norm == 'openai':
                if _prompt_looks_image_request(prompt):
                    reply, pending = _openai_image(prompt)
                    return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
                key = _s('openai_api_key')
                if not key:
                    raise RuntimeError('OpenAI API key is not configured. Open Settings → API Keys.')
                model = _s('gpt_model_choice', 'gpt-4.1')
                url, headers, body = _OpenAIModelCore(settings_snapshot).buildResponsesRequest(model, prompt, key)
            elif prov_norm == 'gemini':
                key = _s('gemini_api_key')
                if not key:
                    raise RuntimeError('Gemini API key is not configured. Open Settings → API Keys.')
                model = _s('gem_model_choice', 'gemini-2.5-flash')
                url, headers, body = _GeminiModelCore(settings_snapshot).buildGenerateContentRequest(model, prompt, key)
            elif prov_norm == 'anthropic':
                key = _s('anthropic_api_key')
                if not key:
                    raise RuntimeError('Anthropic API key is not configured. Open Settings → API Keys and enter your Claude key.')
                model = _s('claude_model_choice', 'claude-opus-4-5')
                url, headers, body = _ClaudeModelCore(settings_snapshot).buildMessagesRequest(model, prompt, key)
            elif prov_norm in ('azure', 'azureopenai', 'copilot'):
                endpoint = _s('azure_openai_endpoint')
                key = _s('azure_openai_api_key') or _s('azure_openai_key') or _s('azure_openai_key1')
                deployment = _s('azure_openai_deployment') or _s('azure_deployment_name') or _s('azure_model_choice')
                if not endpoint:
                    raise RuntimeError('Azure OpenAI endpoint is not configured. Open API Keys and set Azure Endpoint.')
                if not key:
                    raise RuntimeError('Azure OpenAI API key is not configured. Open API Keys and save an Azure key.')
                if _prompt_looks_image_request(prompt):
                    reply, pending = _azure_image(endpoint, key, deployment, prompt)
                    return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
                if not deployment:
                    raise RuntimeError('Azure OpenAI deployment/model is not configured. Select a deployment first.')
                if _looks_sora(deployment):
                    reply, pending = _generate_azure_sora_video(endpoint, key, deployment, prompt)
                    return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
                url, headers, body = _AzureOpenAIModelCore(settings_snapshot).buildResponsesRequest(deployment, prompt, endpoint, key)
                prov_norm = 'azure'
            elif prov_norm == 'ollama':
                model = _s('ollama_model_choice', 'gpt-oss:20b')
                host = _s('ollama_host', 'http://127.0.0.1:11434')
                url, headers, body = _OllamaModelCore(settings_snapshot).buildGenerateRequest(model, prompt, host)
            else:
                raise RuntimeError(f'Unknown provider: {provider!r}')
            result = _core_http_exchange(url, method='POST', headers=headers, payload=body, timeout=240.0)
            if not result.get('ok'):
                raise RuntimeError(f'HTTP {result.get("status", 0)}: {result.get("content") or result.get("error") or "provider request failed"}')
            reply = _extract_shared_reply(result.get('json') if isinstance(result, dict) else {}, prov_norm)
            if not str(reply or '').strip():
                raise RuntimeError('Primary provider returned an empty response')
            return {'ok': True, 'reply': str(reply or ''), 'pending_files': [], 'error': None}
        except Exception as core_error:
            print(f'[WARN:chat-primary-core] falling back to legacy provider worker: {type(core_error).__name__}: {core_error}', file=_sys.stderr, flush=True)

        if provider in ('gpt', 'chatgtp', 'openai'):
            if _prompt_looks_image_request(prompt):
                reply, pending = _openai_image(prompt)
                return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
            from openai import OpenAI as _OAI
            api_key = _s('openai_api_key')
            if not api_key:
                raise RuntimeError('OpenAI API key is not configured. Open Settings → API Keys.')
            client = _OAI(api_key=api_key)
            model = _s('gpt_model_choice', 'gpt-4.1')
            msgs = [{'role': 'system', 'content': system_prompt}] if system_prompt else []
            msgs += list(history)
            msgs.append({'role': 'user', 'content': prompt})
            resp = client.responses.create(model=model, input=msgs)
            reply = str(getattr(resp, 'output_text', None) or '')

        elif provider == 'gemini':
            _genai = importlib.import_module('google.genai')
            api_key = _s('gemini_api_key')
            if not api_key:
                raise RuntimeError('Gemini API key is not configured. Open Settings → API Keys.')
            client = _genai.Client(api_key=api_key)
            model = _s('gem_model_choice', 'gemini-2.5-flash')
            msgs = list(history) + [{'role': 'user', 'parts': [prompt]}]
            resp = client.models.generate_content(model=model, contents=msgs)
            reply = str(getattr(resp, 'text', None) or '')

        elif provider in ('claude', 'anthropic'):
            import anthropic as _ant
            api_key = _s('anthropic_api_key')
            if not api_key:
                raise RuntimeError('Anthropic API key is not configured. Open Settings → API Keys and enter your Claude key.')
            client = _ant.Anthropic(api_key=api_key)
            model = _s('claude_model_choice', 'claude-opus-4-5')
            msgs = list(history) + [{'role': 'user', 'content': prompt}]
            create_kwargs = dict(model=model, max_tokens=8096, messages=msgs)
            if system_prompt:
                create_kwargs['system'] = system_prompt
            resp = cast(Any, client.messages).create(**cast(Any, create_kwargs))
            reply = str((resp.content[0].text if resp.content else '') or '')

        elif provider == 'ollama':
            import urllib.request as _ur, json as _j
            host = _s('ollama_host', 'http://localhost:11434').rstrip('/')
            model = _s('ollama_model_choice', 'llama3')
            msgs = list(history) + [{'role': 'user', 'content': prompt}]
            body = _j.dumps({'model': model, 'messages': msgs, 'stream': False}).encode()
            req = _ur.Request(f'{host}/api/chat', data=body, headers={'Content-Type': 'application/json'}, method='POST')
            with _ur.urlopen(req, timeout=240) as r:
                parsed = _j.loads(r.read().decode('utf-8', 'replace'))
            reply = str((parsed.get('message', {}) or {}).get('content', '') or '')

        elif provider in ('azure', 'azureopenai', 'copilot'):
            import urllib.request as _ur, json as _j
            endpoint = (_s('azure_openai_endpoint') or _s('azure_endpoint') or _s('azure_openai_base_url') or _s('azure_base_url')).rstrip('/')
            api_key = _s('azure_openai_api_key') or _s('azure_openai_key') or _s('azure_openai_key1') or _s('azure_openai_key2')
            deployment = _s('azure_openai_deployment') or _s('azure_deployment_name') or _s('azure_model_choice') or _s('azure_openai_model')
            if not endpoint:
                raise RuntimeError('Azure OpenAI endpoint is missing from GUI chat settings snapshot; config.ini [azure] endpoint was not loaded.')
            if not api_key:
                raise RuntimeError('Azure OpenAI API key is missing from GUI chat settings snapshot; config.ini [azure] api_key was not loaded.')
            if not deployment:
                raise RuntimeError('Azure OpenAI deployment is missing from GUI chat settings snapshot; config.ini [azure] deployment_name was not loaded.')
            if _prompt_looks_image_request(prompt):
                reply, pending = _azure_image(endpoint, api_key, deployment, prompt)
                return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
            if _looks_sora(deployment):
                reply, pending = _generate_azure_sora_video(endpoint, api_key, deployment, prompt)
                return {'ok': True, 'reply': str(reply or ''), 'pending_files': list(pending or []), 'error': None}
            url = f'{endpoint}/openai/deployments/{deployment}/chat/completions?api-version=2024-12-01-preview'
            msgs = [{'role': 'system', 'content': system_prompt}] if system_prompt else []
            msgs += list(history) + [{'role': 'user', 'content': prompt}]
            body = _j.dumps({'messages': msgs}).encode()
            req = _ur.Request(url, data=body, headers={'Content-Type': 'application/json', 'api-key': api_key}, method='POST')
            with _ur.urlopen(req, timeout=120) as r:
                parsed = _j.loads(r.read().decode('utf-8', 'replace'))
            reply = str(((parsed.get('choices') or [{}])[0].get('message', {}) or {}).get('content', '') or '')

        else:
            raise RuntimeError(f'Unknown provider: {provider!r}')

        return {'ok': True, 'reply': reply, 'pending_files': [], 'error': None}
    except Exception as e:
        return {'ok': False, 'reply': '', 'pending_files': [], 'error': f'{type(e).__name__}: {e}', 'traceback': _tb.format_exc()}



def _cutiePySelectedCliModelId(model_ref, provider: str, settings_snapshot: dict | None = None) -> str:
    """Return the selected model/deployment ID for GUI → start.py --chat fallback."""
    provider_key = normalizeProviderName(str(provider or EMPTY_STRING))
    app = getattr(model_ref, 'app', None)
    settings_snapshot = dict(settings_snapshot or {})

    def _setting(*names: str, default: str = EMPTY_STRING) -> str:
        for name in names:
            value = str(settings_snapshot.get(name, EMPTY_STRING) or EMPTY_STRING).strip()
            if value:
                return value
        settings = getattr(app, 'settings', None) if app is not None else None
        if settings is not None:
            for name in names:
                try:
                    value = str(settings.get(name, EMPTY_STRING) or EMPTY_STRING).strip()
                    if value:
                        return value
                except Exception:
                    pass
        return str(default or EMPTY_STRING).strip()

    try:
        if app is not None and hasattr(app, 'activeModelChoice'):
            if provider_key in ('azure', 'azureopenai', 'copilot'):
                value = str(app.activeModelChoice('azure') or EMPTY_STRING).strip()
            elif provider_key in ('chatgtp', 'gpt', 'openai'):
                value = str(app.activeModelChoice('gpt') or EMPTY_STRING).strip()
            else:
                value = str(app.activeModelChoice(provider_key) or EMPTY_STRING).strip()
            if value:
                return value
    except Exception as error:
        traceChatFlow('fallback-model-active-choice-error', model_ref, None, error=f'{type(error).__name__}:{error}')

    if provider_key in ('azure', 'azureopenai', 'copilot'):
        return _setting('azure_openai_deployment', 'azure_model_choice', 'azure_deployment_name', 'azure_openai_model', default='')
    if provider_key in ('gemini',):
        return _setting('gem_model_choice', 'gemini_model_choice', default='gemini-2.5-flash')
    if provider_key in ('claude', 'anthropic'):
        return _setting('claude_model_choice', 'anthropic_model_choice', default='claude-opus-4-5')
    if provider_key in ('ollama',):
        return _setting('ollama_model_choice', default='gpt-oss:20b')
    return _setting('gpt_model_choice', 'openai_model_choice', default='gpt-4.1')


def _cutiePyCliChatFallbackWorker(provider: str, model_id: str, prompt: str, root_dir: str) -> dict:
    try:
        from classes.models import run_start_chat_fallback
        return dict(run_start_chat_fallback(root_dir, provider, model_id, prompt, timeout=360.0) or {})
    except Exception as error:
        return {'ok': False, 'reply': '', 'error': f'{type(error).__name__}: {error}', 'stderr': f'{type(error).__name__}: {error}', 'returncode': -1}


def _cutiePyModelDispatchRequest(self, request):
    if request is None:
        raise RuntimeError('dispatchRequest called with no request')
    app = getattr(self, 'app', None)
    request.model = self
    request.app = app
    traceChatFlow('dispatch-enter', self, request, status=getattr(request, 'status', EMPTY_STRING), prompt_len=len(str(getattr(request, 'prompt', EMPTY_STRING) or EMPTY_STRING)))
    self.activeRequest = request
    self.setBusy(True)
    self.showPendingRequest(request)
    request.status = 'running'
    request.startedAt = time.time()

    model_ref = self
    provider = normalizeProviderName(str(getattr(self, 'name', EMPTY_STRING) or EMPTY_STRING))
    prompt_text = str(getattr(request, 'prompt', EMPTY_STRING) or EMPTY_STRING)
    try:
        _system_prompt_obj = getattr(self, 'systemPrompt', None)
        system_prompt = str(_system_prompt_obj() if callable(_system_prompt_obj) else (_system_prompt_obj or getattr(self, 'system', EMPTY_STRING) or EMPTY_STRING))
    except Exception:
        system_prompt = str(getattr(self, 'system', EMPTY_STRING) or EMPTY_STRING)
    history = list(getattr(self, 'history', []) or [])
    settings_snap = {}
    if app is not None and getattr(app, 'settings', None) is not None:
        try:
            app.settings.load()
        except Exception:
            pass
        for _k in ('openai_api_key', 'gemini_api_key', 'anthropic_api_key', 'ollama_host', 'ollama_model_choice',
                   'azure_openai_api_key', 'azure_openai_key', 'azure_openai_endpoint', 'azure_openai_deployment',
                   'azure_deployment_name', 'azure_openai_key1', 'azure_openai_key2', 'azure_subscription_id',
                   'azure_resource_group', 'azure_account_name', 'azure_tenant_id', 'azure_client_id',
                   'azure_client_secret', 'azure_access_token', 'gpt_model_choice', 'gem_model_choice',
                   'claude_model_choice', 'azure_model_choice', 'azure_sora_deployment_name',
                   'azure_sora_deployment', 'azure_sora_size', 'azure_sora_seconds'):
            settings_snap[_k] = str(app.settings.get(_k, EMPTY_STRING) or EMPTY_STRING)
    try:
        azure_cache = list(getattr(app, 'azureDeploymentCache', []) or []) if app is not None else []
        sora_names = []
        for _row in azure_cache:
            if isinstance(_row, dict):
                _name = str(_row.get('name') or _row.get('api_string') or EMPTY_STRING).strip()
                if _name:
                    sora_names.append(_name)
        if sora_names and not str(settings_snap.get('azure_discovered_deployments', EMPTY_STRING) or EMPTY_STRING).strip():
            settings_snap['azure_discovered_deployments'] = ','.join(sora_names)
    except Exception as _cache_error:
        traceChatFlow('azure-cache-snapshot-error', model_ref, request, error=f'{type(_cache_error).__name__}: {_cache_error}')
    # Also pull directly from config.ini as ground truth for API keys and
    # provider endpoints. Settings rows can lag behind config.ini after deploys;
    # CLI chat already reads config.ini correctly, so GUI chat must too.
    try:
        _ini_settings = _cutiePyIniSettingsSnapshot(forceReload=True)
        for _k, _v in _ini_settings.items():
            if _k not in settings_snap or not settings_snap[_k]:
                settings_snap[str(_k)] = str(_v or EMPTY_STRING)
    except Exception as _ini_error:
        traceChatFlow('settings-snapshot-ini-error', model_ref, request, error=f'{type(_ini_error).__name__}: {_ini_error}')

    def _on_complete(reply: str, pending_files: list):
        try:
            request.response = reply
            request.status = 'complete'
            request.completedAt = time.time()
            traceChatFlow('dispatch-on-complete-enter', model_ref, request, reply_len=len(str(reply or EMPTY_STRING)), files=len(pending_files or []))
            model_ref.clearPendingRequest(request)
            if not request.response.strip():
                request.response = NO_RESPONSE_SENTINEL
                traceChatFlow('provider-empty-response', model_ref, request)
            try:
                model_ref.appendOutput(request.response, color=getattr(getattr(app, 'theme', None), 'accent', '#d0a24a'), label=str(getattr(model_ref, 'displayName', 'Model')))
                traceChatFlow('dispatch-append-ok', model_ref, request, reply_len=len(str(request.response or EMPTY_STRING)))
            except Exception as append_error:
                traceChatFlow('dispatch-append-error', model_ref, request, error=f'{type(append_error).__name__}: {append_error}')
                raise
            model_ref.history = list(getattr(model_ref, 'history', []) or [])
            model_ref.history.append({DICT_ROLE: 'user', DICT_CONTENT: prompt_text})
            model_ref.history.append({DICT_ROLE: 'assistant', DICT_CONTENT: request.response})
            model_ref.lastReplyText = request.response
            model_ref.lastMessage = request.response
            if pending_files and app is not None and hasattr(app, 'deliverModelFiles'):
                try:
                    app.deliverModelFiles(int(getattr(model_ref, 'employeeId', 0) or 0), pending_files)
                except Exception as fileError:
                    model_ref.appendOutput(f'File delivery failed: {type(fileError).__name__}: {fileError}', color=app.warnColor() if hasattr(app, 'warnColor') else '#ff4444', label='WARN')
            if app is not None and hasattr(app, 'handleModelReply'):
                app.handleModelReply(model_ref, request.response)
            traceChatFlow('dispatch-complete', model_ref, request, reply_len=len(request.response), files=len(pending_files or []))
        finally:
            model_ref.setBusy(False)
            model_ref.activeRequest = None

    def _finish_error(error_text: str):
        try:
            request.status = 'error'
            request.error = error_text
            request.completedAt = time.time()
            model_ref.clearPendingRequest(request)
            traceChatFlow('dispatch-error', model_ref, request, error=error_text)
            err_obj = RuntimeError(error_text)
            if app is not None and hasattr(app, 'warnModelApiError'):
                app.warnModelApiError(model_ref, err_obj, request=request)
            else:
                model_ref.appendOutput(error_text, color='#ff4444', label='ERROR')
        except Exception:
            model_ref.appendOutput(error_text, color='#ff4444', label='ERROR')
        finally:
            model_ref.setBusy(False)
            model_ref.activeRequest = None

    def _start_cli_fallback(error_text: str):
        if bool(getattr(request, 'fallbackAttempted', False)):
            return _finish_error(error_text)
        request.fallbackAttempted = True
        request.status = 'fallback'
        request.error = str(error_text or EMPTY_STRING)
        model_id = _cutiePySelectedCliModelId(model_ref, provider, settings_snap)
        root_dir = str(Path(__file__).resolve().parent)
        warning = (
            'Primary chat failed; using fallback chat through start.py --chat.\n'
            f'Provider: {provider}\n'
            f'Model/deployment: {model_id or "(default)"}\n'
            f'Primary error: {error_text}'
        )
        try:
            model_ref.appendOutput(warning, color='#ffb84d', label='WARN')
        except Exception:
            print('[WARN:chat-fallback] ' + warning, flush=True)
        traceChatFlow('fallback-start', model_ref, request, provider=provider, model_id=model_id, error=error_text)
        fallback_proc = Process(  # phase-owned-process-ok
            target=_functools.partial(_cutiePyCliChatFallbackWorker, provider, model_id, prompt_text, root_dir),
            name=f'fallback-chat-{provider}',
            ttl=420.0,
        )

        def _poll_fallback():
            status, value = fallback_proc.pollResult()
            if status == 'ok' and value is not None:
                if value.get('ok') and str(value.get('reply', EMPTY_STRING) or EMPTY_STRING).strip():
                    traceChatFlow('fallback-complete', model_ref, request, provider=provider, model_id=model_id, returncode=value.get('returncode'))
                    _on_complete(str(value.get('reply', EMPTY_STRING) or EMPTY_STRING), [])
                else:
                    err = str(value.get('error') or value.get('stderr') or value.get('stdout') or 'Fallback chat failed')
                    traceChatFlow('fallback-error', model_ref, request, provider=provider, model_id=model_id, error=err[:800])
                    _finish_error(str(error_text or 'Primary chat failed') + '\n\nFallback chat also failed:\n' + err)
            elif status == 'error':
                err = str(value or 'Fallback process error')
                traceChatFlow('fallback-process-error', model_ref, request, provider=provider, model_id=model_id, error=err)
                _finish_error(str(error_text or 'Primary chat failed') + '\n\nFallback chat process failed:\n' + err)
            elif fallback_proc.isAlive():
                QTimer.singleShot(150, _poll_fallback)
            else:
                _finish_error(str(error_text or 'Primary chat failed') + '\n\nFallback chat ended without result')

        fallback_phase_key = f'ai-fallback-{provider}-{int(time.time()*1000)}'
        fallback_phase = Phase(key=fallback_phase_key, processes=[fallback_proc], group='ai-dispatch', ttl_seconds=420.0, timeout_seconds=420.0)
        lc = getattr(app, 'lifecycleController', None) or getattr(app, '_lifecycleController', None) if app is not None else None
        started = False
        if lc is not None and hasattr(lc, 'startRegisteredProcessPhase'):
            try:
                lc.startRegisteredProcessPhase(fallback_phase)
                started = True
            except Exception as phase_error:
                traceChatFlow('fallback-phase-start-error', model_ref, request, provider=provider, phase=fallback_phase_key, error=f'{type(phase_error).__name__}: {phase_error}')
        if not started:
            try:
                from classes._process import Process as _Process
                previous = bool(getattr(_Process, '_phaseStartInProgress', False))
                _Process._phaseStartInProgress = True
                try:
                    getattr(fallback_proc, 'start')()
                    fallback_pid = getattr(fallback_proc, 'pid', None)  # pid-ok: captured for lifecycle/debug surfaces
                    if fallback_pid:
                        traceChatFlow('fallback-process-pid', model_ref, request, provider=provider, phase=fallback_phase_key, pid=fallback_pid)
                finally:
                    _Process._phaseStartInProgress = previous
            except Exception as phase_error:
                return _finish_error(str(error_text or 'Primary chat failed') + f'\n\nFallback phase start failed: {type(phase_error).__name__}: {phase_error}')
        traceChatFlow('fallback-spawned', model_ref, request, provider=provider, phase=fallback_phase_key, pid=getattr(fallback_proc, 'processPid', None))
        QTimer.singleShot(150, _poll_fallback)
        return None

    def _on_error(error_text: str):
        return _start_cli_fallback(str(error_text or 'Unknown primary chat error'))

    import functools as _functools
    from classes._phase import Phase
    dispatch_ttl = 1800.0 if provider in ('azure', 'azureopenai', 'copilot') else 300.0
    proc = Process(  # phase-owned-process-ok
        target=_functools.partial(_cutiePyProviderReplyWorker, provider, prompt_text, system_prompt, history, settings_snap, []),
        name=f'dispatch-{provider}',
        ttl=dispatch_ttl,
    )

    # Wrap in a Phase so the lifecycle controller tracks and owns this process.
    # Contract: Phase -> register -> start(process); never naked proc.spawn() from UI.
    phase_key = f'ai-dispatch-{provider}-{int(time.time()*1000)}'
    phase = Phase(key=phase_key, processes=[proc], group='ai-dispatch', ttl_seconds=dispatch_ttl, timeout_seconds=dispatch_ttl)

    traceChatFlow('dispatch-spawning', model_ref, request, provider=provider, phase=phase_key)

    def _poll():
        status, value = proc.pollResult()
        if status == 'ok' and value is not None:
            reply_text = str(value.get('reply', EMPTY_STRING) or EMPTY_STRING)
            if value.get('ok') and reply_text.strip():
                _on_complete(reply_text, list(value.get('pending_files', []) or []))
            else:
                _on_error(str(value.get('error', EMPTY_STRING) or 'Primary chat returned an empty/failed response'))
        elif status == 'error':
            _on_error(str(value or 'Process error'))
        elif proc.isAlive():
            QTimer.singleShot(100, _poll)
        else:
            _on_error('Process ended without result')

    lc = getattr(app, 'lifecycleController', None) or getattr(app, '_lifecycleController', None) if app is not None else None
    started = False
    if lc is not None and hasattr(lc, 'startRegisteredProcessPhase'):
        try:
            lc.startRegisteredProcessPhase(phase)
            started = True
        except Exception as phase_error:
            traceChatFlow('dispatch-phase-start-error', model_ref, request, provider=provider, phase=phase_key, error=f'{type(phase_error).__name__}: {phase_error}')
    if not started:
        try:
            from classes._process import Process as _Process
            previous = bool(getattr(_Process, '_phaseStartInProgress', False))
            _Process._phaseStartInProgress = True
            try:
                getattr(proc, 'start')()
            finally:
                _Process._phaseStartInProgress = previous
        except Exception as phase_error:
            return _on_error(f'Phase-owned chat process failed to start: {type(phase_error).__name__}: {phase_error}')
    traceChatFlow('dispatch-spawned', model_ref, request, provider=provider, phase=phase_key, pid=getattr(proc, 'processPid', None))
    QTimer.singleShot(100, _poll)
    return None


def _cutiePyAttachmentName(item) -> str:
    if isinstance(item, dict):
        return str(item.get(DICT_NAME) or item.get('name') or item.get('filename') or Path(str(item.get('path') or 'file')).name or 'file')
    return str(getattr(item, 'name', EMPTY_STRING) or getattr(item, 'filename', EMPTY_STRING) or Path(str(getattr(item, 'path', EMPTY_STRING) or 'file')).name or 'file')


def _cutiePyNormalizeAttachmentForQueue(item):
    if item is None:
        return None
    if isinstance(item, dict):
        payload = dict(item)
    elif hasattr(item, 'to_dict'):
        payload = dict(item.to_dict())
    elif hasattr(item, 'toDict'):
        payload = dict(item.toDict())
    else:
        payload = {
            CutiePyDictKey.KIND: str(getattr(item, 'kind', 'file') or 'file'),
            DICT_NAME: _cutiePyAttachmentName(item),
            CutiePyDictKey.MIME: str(getattr(item, 'mime', EMPTY_STRING) or getattr(item, 'mimeType', EMPTY_STRING) or EMPTY_STRING),
        }
        data = getattr(item, 'data', None)
        if data is not None:
            payload[CutiePyDictKey.DATA] = data
        path = str(getattr(item, 'path', EMPTY_STRING) or EMPTY_STRING)
        if path:
            payload['path'] = path
    if DICT_NAME not in payload and 'name' in payload:
        payload[DICT_NAME] = str(payload.get('name') or EMPTY_STRING)
    if 'name' not in payload and DICT_NAME in payload:
        payload['name'] = str(payload.get(DICT_NAME) or EMPTY_STRING)
    if CutiePyDictKey.KIND not in payload and 'kind' not in payload:
        payload[CutiePyDictKey.KIND] = 'file'
    return payload


def _cutiePyModelAttachmentRows(self):
    return list(getattr(self, 'pendingAttachments', []) or [])


def _cutiePyModelAttachmentNames(self) -> list[str]:
    return [_cutiePyAttachmentName(item) for item in _cutiePyModelAttachmentRows(self)]


def _cutiePyModelRefreshAttachmentCombo(self):
    rows = _cutiePyModelAttachmentRows(self)
    combo = getattr(self, 'attachmentCombo', None)
    if combo is not None:
        try:
            if hasattr(combo, 'set_attachments'):
                combo.set_attachments(rows)
            else:
                combo.clear()
                if rows:
                    for item in rows:
                        combo.addItem('📎 ' + _cutiePyAttachmentName(item), item)
                    combo.setEnabled(True)
                else:
                    combo.addItem('No attachments', None)
                    combo.setEnabled(False)
        except Exception as error:
            traceChatFlow('attachment-combo-refresh-error', self, None, error=f'{type(error).__name__}:{error}')
    inp = getattr(self, 'input', None)
    names = ', '.join(_cutiePyModelAttachmentNames(self))
    try:
        if inp is not None and hasattr(inp, 'setPlaceholderText'):
            prompt_token = getattr(CutiePyLocalizationTokenEnum, 'UI_TYPE_A_PROMPT', getattr(CutiePyLocalizationTokenEnum, 'UI_SEND_TEST_PROMPT_TO', None))
            inp.setPlaceholderText(localizationFormatText(getattr(self, 'app', None), CutiePyLocalizationTokenEnum.UI_ATTACHED_PLACEHOLDER, 'Attached: {names}', names=names) if names else localizationKeyText(getattr(self, 'app', None), prompt_token, 'Type a prompt…'))  # // localized
    except Exception as error:
        traceChatFlow('attachment-placeholder-error', self, None, error=f'{type(error).__name__}:{error}')
    return rows


def _cutiePyModelQueueAttachments(self, attachments):
    if not hasattr(self, 'pendingAttachments'):
        self.pendingAttachments = []
    added = []
    for item in list(attachments or []):
        normalized = _cutiePyNormalizeAttachmentForQueue(item)
        if normalized is None:
            continue
        self.pendingAttachments.append(normalized)
        added.append(normalized)
    _cutiePyModelRefreshAttachmentCombo(self)
    try:
        traceChatFlow('attachments-queued', self, None, count=len(added), total=len(getattr(self, 'pendingAttachments', []) or []), names=','.join(_cutiePyModelAttachmentNames(self)))
    except Exception:
        pass
    return added


def _cutiePyModelRemoveAttachmentAt(self, index: int = -1):
    rows = list(getattr(self, 'pendingAttachments', []) or [])
    if not rows:
        _cutiePyModelRefreshAttachmentCombo(self)
        return None
    idx = int(index if index is not None else -1)
    if idx < 0:
        combo = getattr(self, 'attachmentCombo', None)
        try:
            idx = int(combo.currentIndex()) if combo is not None else len(rows) - 1
        except Exception:
            idx = len(rows) - 1
    if idx < 0 or idx >= len(rows):
        return None
    removed = rows.pop(idx)
    self.pendingAttachments = rows
    _cutiePyModelRefreshAttachmentCombo(self)
    try:
        traceChatFlow('attachment-removed', self, None, index=idx, name=_cutiePyAttachmentName(removed), remaining=len(rows))
    except Exception:
        pass
    return removed


def _cutiePyModelConsumeAttachments(self):
    rows = list(getattr(self, 'pendingAttachments', []) or [])
    self.pendingAttachments = []
    _cutiePyModelRefreshAttachmentCombo(self)
    return rows


def _cutiePyModelSendPrompt(self, prompt: str = EMPTY_STRING, show_user: bool = True, attachments=None, visible_user_text: str = EMPTY_STRING, request_type: str = 'prompt', **_kwargs):
    text = str(prompt or EMPTY_STRING)
    visible_text = str(visible_user_text or text)
    traceChatFlow('sendPrompt-enter', self, None, text_len=len(text), show_user=int(bool(show_user)))
    if not text.strip() and not attachments:
        self.appendOutput('Nothing to send: prompt text is blank.', color=getattr(getattr(getattr(self, 'app', None), 'theme', None), 'muted', '#777777'), label='WARN')
        traceChatFlow('sendPrompt-blank', self, None)
        return None
    request_id = f'{normalizeProviderName(getattr(self, "name", "model"))}-{int(time.time() * 1000)}'
    request = Request(request_id, normalizeProviderName(getattr(self, 'name', EMPTY_STRING)), str(getattr(self, 'displayName', EMPTY_STRING)), text, text, visible_text, show_user=show_user, request_type=request_type)
    request.attachments = list(attachments or [])
    request.attachmentNames = [_cutiePyAttachmentName(item) for item in request.attachments]
    return self.dispatchRequest(request)


def _cutiePyModelSendInputText(self, *args, **kwargs):
    inp = getattr(self, 'input', None)
    try:
        text = str(inp.text() if inp is not None and hasattr(inp, 'text') else EMPTY_STRING)
    except Exception as error:
        text = EMPTY_STRING
        traceChatFlow('sendInputText-read-error', self, None, error=f'{type(error).__name__}:{error}')
    source = str(kwargs.pop('source', 'direct') or 'direct')
    pending_attachments = list(kwargs.pop('attachments', None) or self.consumeAttachments() or [])
    traceChatFlow('sendInputText-enter', self, None, source=source, text_len=len(text), has_input=int(inp is not None), attachment_count=len(pending_attachments))
    if not text.strip() and not pending_attachments:
        traceChatFlow('sendInputText-blank', self, None, source=source)
        return self.sendPrompt(text, show_user=True, visible_user_text=text, **kwargs)
    if not text.strip() and pending_attachments:
        names = ', '.join(_cutiePyAttachmentName(item) for item in pending_attachments)
        kwargs['attachments'] = pending_attachments
        kwargs['visible_user_text'] = localizationFormatText(getattr(self, 'app', None), CutiePyLocalizationTokenEnum.UI_ATTACHED_PLACEHOLDER, 'Attached: {names}', names=names)
    elif pending_attachments:
        kwargs['attachments'] = pending_attachments

    # Critical UI contract: a click that reached the handler clears the prompt immediately,
    # before any API/provider/database work can block or fail. This makes button binding
    # visible to the user even when the send path later fails.
    if inp is not None:
        try:
            if hasattr(inp, 'rememberSentPrompt'):
                inp.rememberSentPrompt(text)
            traceChatFlow('input-clear-before-send', self, None, source=source, text_len=len(text))
            if hasattr(inp, 'clear'):
                inp.clear()
            elif hasattr(inp, 'setText'):
                inp.setText(EMPTY_STRING)
            traceChatFlow('input-cleared', self, None, source=source)
        except Exception as error:
            traceChatFlow('input-clear-error', self, None, source=source, error=f'{type(error).__name__}:{error}')
    else:
        traceChatFlow('input-clear-skipped', self, None, source=source, reason='no-input-widget')

    try:
        result = self.sendPrompt(text, show_user=True, visible_user_text=kwargs.pop('visible_user_text', text), **kwargs)
        traceChatFlow('sendInputText-exit', self, None, source=source, result_type=type(result).__name__ if result is not None else 'None')
        return result
    except Exception as error:
        traceChatFlow('sendInputText-error', self, None, source=source, error=f'{type(error).__name__}:{error}')
        raise


def _cutiePyModelStopActiveRequest(self):
    request = getattr(self, 'activeRequest', None)
    if request is not None:
        request.stopRequested = True
        try:
            request.stopEvent.set()
        except Exception:
            pass
    traceChatFlow('stop-request', self, request)
    return True


def _cutiePyInstallAIModelRuntimeMethods():
    patches = {
        'appendOutput': _cutiePyModelAppendOutput,
        'disabledPromptText': _cutiePyModelDisabledPromptText,
        'systemPrompt': _cutiePyModelSystemPrompt,
        'setBusy': _cutiePyModelSetBusy,
        'showPendingRequest': _cutiePyModelShowPendingRequest,
        'clearPendingRequest': _cutiePyModelClearPending,
        'providerReply': _cutiePyModelProviderReply,
        'dispatchRequest': _cutiePyModelDispatchRequest,
        'sendPrompt': _cutiePyModelSendPrompt,
        'sendInputText': _cutiePyModelSendInputText,
        'queueAttachments': _cutiePyModelQueueAttachments,
        'removeAttachmentAt': _cutiePyModelRemoveAttachmentAt,
        'consumeAttachments': _cutiePyModelConsumeAttachments,
        'refreshAttachmentCombo': _cutiePyModelRefreshAttachmentCombo,
        'attachmentRows': _cutiePyModelAttachmentRows,
        'attachmentNames': _cutiePyModelAttachmentNames,
        'stopActiveRequest': _cutiePyModelStopActiveRequest,
    }
    for name, fn in patches.items():
        setattr(AIModel, name, fn)
    if not hasattr(AIModel, 'SILENT_SAY_PROMPT'):
        AIModel.SILENT_SAY_PROMPT = 0
    if not hasattr(AIModel, 'SILENT_SAY_AUTOPROMPT'):
        AIModel.SILENT_SAY_AUTOPROMPT = 1
    traceChatFlow('runtime-methods-installed', None, None, count=len(patches))


_cutiePyInstallAIModelRuntimeMethods()


_PROVIDER_SEND_MAP_COPILOT = {}



# Copilot settings dialog section — add to PreferencesDialog if present
def addCopilotSettingsRow(dialog, app):  # stub-ok — hook not yet wired into PreferencesDialog
    return None


# --- Model logos beside column headers + bigger inner-beveled buttons ---

# Inline SVG logos as base64 data URIs (monochrome, white fill for dark UI)
# OpenAI / ChatGPT
_LOGO_SVG_CHATGPT = (
    'PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+'
    'PHBhdGggZmlsbD0id2hpdGUiIGQ9Ik0yMi4yODIgOS44MjFhNS45ODUgNS45ODUgMCAwIDAtLjQ3Ny0'
    'uNzEyIDYuMDAzIDYuMDAzIDAgMCAwLTEwLjI2NS0yLjcyMyA2LjAwMiA2LjAwMiAwIDAgMC0xMC4wN'
    'jQgMi44MzIgNS45ODQgNS45ODQgMCAwIDAtMS43OTcgNi4zNTkgNiA2IDAgMCAwIC43MzYgMTMuNTQg'
    'NiA2IDAgMCAwIDEwLjI2NSAyLjcyMyA2LjAwMiA2LjAwMiAwIDAgMCAxMC4wNjQtMi44MzIgNS45OD'
    'UgNS45ODUgMCAwIDAgMS43OTctNi4zNTkgNiA2IDAgMCAwLS4yNTktLjcwMnptLTMuNjE1IDguMzc4'
    'YTQuOTY1IDQuOTY1IDAgMCAxLTIuODk2Ljk3NiA0Ljk3IDQuOTcgMCAwIDEtMi44MTgtLjg2OGwtLjY'
    'zNS0uMzY3IDEuNzgzLTMuMDg2LjYzNS4zNjdhMi45OTcgMi45OTcgMCAwIDAgMS4wMTUuMzkgMi45O'
    'TMgMi45OTMgMCAwIDAgMS4wOS0uMDA5IDMgMyAwIDAgMCAuOTcxLS4zNjggMi45OTggMi45OTggMCAw'
    'IDAgMS4zNDQtMy4zMjMgMyAzIDAgMCAwLTEuMTA2LTEuNDQ4bC0uNjM1LS4zNjcuNjM1LS4zNjdBMi'
    '45OTggMi45OTggMCAwIDAgMTkgMTAuNWEzIDMgMCAwIDAtMS4zNDQtMy4zMjMgMi45OTggMi45OTgg'
    'MCAwIDAtLjk3MS0uMzY4IDIuOTkzIDIuOTkzIDAgMCAwLTEuMDkuMDA5IDIuOTk3IDIuOTk3IDAgMCA'
    'wLTEuMDE1LjM5bC0uNjM1LjM2N0wxMi4xNjIgNC41bC42MzUtLjM2N2E0Ljk3IDQuOTcgMCAwIDEgM'
    'i44MTgtLjg2OCA0Ljk2NSA0Ljk2NSAwIDAgMSAyLjg5Ni45NzYgNC45NjggNC45NjggMCAwIDEgMS44'
    'MDQgMi4zMzIgNC45NyA0Ljk3IDAgMCAxLS4yNiAyLjgzNiA0Ljk3IDQuOTcgMCAwIDEtMS44MDkgMi4'
    'wNjV6bS0xMC45MS4wNjVhNS4wMDIgNS4wMDIgMCAwIDEtMy4wMjMtMi44IDUgNSAwIDAgMSAuMjE2L'
    'TMuNTYybC4yMTgtLjYzMiAzLjA4NiAxLjc4My0uMjE4LjYzMmEyLjk5NiAyLjk5NiAwIDAgMCAuMjQ'
    '1IDIuMTUgMy4wMDEgMy4wMDEgMCAwIDAgMS43NTMgMS4zNiAzIDMgMCAwIDAgMS4wNDIuMTEgMy4wMD'
    'EgMy4wMDEgMCAwIDAgLjk5LS4yNzhsLjczNS0uMjE5di43MzZhMiAyIDAgMCAwIC4wNzguNTQ2IDIgMi'
    'AwIDAgMCAuMjc4LjQ5bC0uNzM1LjIxOWE0Ljk2OSA0Ljk2OSAwIDAgMS0xLjY0Ni4yNzZjLS4zMzUg'
    'MC0uNjctLjAzMy0xLS4xek0xMiAxNi41bC0xLjA0My0xLjgwNEgxMy4wNDN6bS0xLjA0My01LjgwNH'
    'YtMy42MDhsMS4wNDMgMS44MDR6bTIuMDg2IDBoMy4wODZsLTEuNTQzIDIuNjkyek0xMiA3LjVsMS4wN'
    'DMgMS44MDRIMTAuOTU3eiIvPjwvc3ZnPg=='
)
# Simpler: just use text emoji/unicode brand chars as logo labels since SVG embedding
# in QGroupBox title is complex. Use a small colored QLabel approach instead.

def getBrandAssets():
    ba = getattr(EmbeddedData, 'BrandAssets', None)
    return ba

_PROVIDER_LOGO_CHARS = getattr(getBrandAssets(), 'PROVIDER_CHARS', {
    CutiePyDictKey.CHATGTP: ('\u2b1b', '#10a37f'),
    CutiePyDictKey.CHATGPT: ('\u2b1b', '#10a37f'),
    CutiePyDictKey.GPT:     ('\u2b1b', '#10a37f'),
    CutiePyDictKey.GEMINI:  ('\u2726', '#4285f4'),
    CutiePyDictKey.CLAUDE:  ('\u2726', '#d97757'),
    CutiePyDictKey.OLLAMA:  ('\U0001f999', '#FFFBE6'),
    CutiePyDictKey.COPILOT: ('\u229e', '#0078d4'),
})

# SVG brand icons — loaded from embed, fallback inline
_PROVIDER_LOGO_SVG = getattr(getBrandAssets(), 'PROVIDER_SVG', {})
if not _PROVIDER_LOGO_SVG:
    _PROVIDER_LOGO_SVG = {

    # OpenAI — white background, black spiral/flower (6 interlocked arcs)
    CutiePyDictKey.CHATGTP: (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" rx="5" fill="#FFFBE6"/>'
        '<path fill="#000000" d="'
        'M21.4 9.9a5.4 5.4 0 0 0-.47-4.42 5.5 5.5 0 0 0-5.9-2.63'
        ' 5.48 5.48 0 0 0-4.13-1.84 5.5 5.5 0 0 0-5.24 3.81'
        ' 5.48 5.48 0 0 0-3.64 2.64 5.5 5.5 0 0 0 .68 6.45'
        ' 5.48 5.48 0 0 0 .46 4.42 5.5 5.5 0 0 0 5.9 2.63'
        ' 5.48 5.48 0 0 0 4.13 1.84 5.5 5.5 0 0 0 5.24-3.82'
        ' 5.48 5.48 0 0 0 3.64-2.63 5.5 5.5 0 0 0-.67-6.45z'
        'M13.85 20.76a3.63 3.63 0 0 1-2.33-.84l.11-.07 3.87-2.23a.63.63 0 0 0 .32-.55V11.6l1.63.94a.06.06 0 0 1 .03.04v4.52a3.64 3.64 0 0 1-3.63 3.66z'
        'M4.05 17.4a3.62 3.62 0 0 1-.43-2.44l.11.07 3.87 2.24a.63.63 0 0 0 .63 0l4.73-2.73v1.89a.06.06 0 0 1-.03.05l-3.92 2.26a3.64 3.64 0 0 1-4.96-1.34z'
        'M3.22 8.36A3.62 3.62 0 0 1 5.1 6.77v4.6a.62.62 0 0 0 .31.55l4.71 2.72-1.64.95a.06.06 0 0 1-.06 0L4.5 13.13a3.64 3.64 0 0 1-1.28-4.77z'
        'M17.57 11.64l-4.73-2.73 1.64-.95a.06.06 0 0 1 .06 0l3.92 2.26a3.64 3.64 0 0 1-.55 6.56v-4.6a.62.62 0 0 0-.34-.54z'
        'M19.18 9.65l-.11-.07-3.87-2.24a.63.63 0 0 0-.63 0L9.84 10.07V8.18a.06.06 0 0 1 .02-.05l3.93-2.27a3.64 3.64 0 0 1 5.4 3.79z'
        'M8.9 13.08l-1.64-.95a.06.06 0 0 1-.03-.04V7.57a3.64 3.64 0 0 1 5.97-2.79l-.11.07-3.87 2.23a.63.63 0 0 0-.32.55z'
        'M9.89 10.9l2.11-1.22 2.11 1.22v2.43l-2.11 1.22-2.11-1.22z'
        '"/>'
        '</svg>'
    ),

    # Google Gemini — white background, blue 4-pointed elongated star + gradient
    CutiePyDictKey.GEMINI: (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" rx="5" fill="#FFFBE6"/>'
        '<defs>'
        '<linearGradient id="gg1" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#4285f4"/>'
        '<stop offset="50%" stop-color="#1a73e8"/>'
        '<stop offset="100%" stop-color="#0d47a1"/>'
        '</linearGradient>'
        '</defs>'
        '<path fill="url(#gg1)" d="'
        'M12 2.5 C12 2.5 13.1 8.9 17.5 12 C13.1 15.1 12 21.5 12 21.5'
        ' C12 21.5 10.9 15.1 6.5 12 C10.9 8.9 12 2.5 12 2.5Z'
        '"/>'
        '</svg>'
    ),

    # Anthropic Claude — cream/white background, orange multi-arm starburst
    CutiePyDictKey.CLAUDE: (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" rx="5" fill="#f5ede6"/>'
        '<path fill="#d97757" d="'
        'M12 3.5 L13.1 9.2 L17.5 5.5 L14.8 10.6 L20.5 11.1'
        ' L15.2 13.2 L18.8 17.9 L13.3 15.6 L13.5 21.5'
        ' L11 16.7 L7.8 21.3 L8.8 15.4 L3.2 17.2'
        ' L7.2 13.0 L2.2 11.5 L7.9 9.8'
        ' L5.1 5.0 L10.5 8.5 Z'
        '"/>'
        '</svg>'
    ),

    # Ollama — dark olive background, white stylized llama head
    CutiePyDictKey.OLLAMA: (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" rx="5" fill="#1a1a1a"/>'
        # llama head - simplified pixel-art style
        '<rect x="8"  y="4"  width="8"  height="7"  rx="2" fill="#FFFBE6"/>'   # head
        '<rect x="7"  y="9"  width="10" height="6"  rx="1" fill="#FFFBE6"/>'   # neck
        '<rect x="6"  y="15" width="12" height="5"  rx="1" fill="#FFFBE6"/>'   # body top
        '<rect x="10" y="3"  width="2"  height="3"  rx="1" fill="#FFFBE6"/>'   # left ear
        '<rect x="13" y="3"  width="2"  height="3"  rx="1" fill="#FFFBE6"/>'   # right ear
        '<rect x="10" y="7"  width="2"  height="2"  rx="1" fill="#1a1a1a"/>'   # left eye
        '<rect x="13" y="7"  width="2"  height="2"  rx="1" fill="#1a1a1a"/>'   # right eye
        '<rect x="11" y="10" width="3"  height="1"  rx="0" fill="#888888"/>'   # nose
        '</svg>'
    ),

    # Microsoft Copilot / Azure AI — blue background, white Copilot-style icon
    CutiePyDictKey.COPILOT: (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" rx="5" fill="#0078d4"/>'
        # simplified Copilot icon: circle head + ears
        '<circle cx="12" cy="10" r="5" fill="none" stroke="#FFFBE6" stroke-width="2"/>'
        '<rect x="5"  y="9"  width="2.5" height="4" rx="1.2" fill="#FFFBE6"/>'
        '<rect x="16.5" y="9" width="2.5" height="4" rx="1.2" fill="#FFFBE6"/>'
        '<path d="M8 15 Q12 20 16 15" fill="none" stroke="#FFFBE6" stroke-width="1.8" stroke-linecap="round"/>'
        '</svg>'
    ),
}  # end fallback


_PROVIDER_LOGO_FILES = {
    'chatgtp': 'chatgpt.png',
    'chatgpt': 'chatgpt.png',
    'gpt': 'chatgpt.png',
    'openai': 'chatgpt.png',
    'gemini': 'gemini.png',
    'claude': 'claude.png',
    'azure': 'azure.png',
    'azureopenai': 'azure.png',
    'azure_openai': 'azure.png',
    'copilot': 'copilot.png',
    'grok': 'grok.png',
}


def providerLogoPath(providerKey: str):
    key = str(providerKey or EMPTY_STRING).lower().strip().replace(' ', '').replace('-', '_')
    aliases = {CutiePyDictKey.CHATGPT: 'chatgpt', CutiePyDictKey.CHATGTP: 'chatgtp', CutiePyDictKey.GPT: 'gpt', CutiePyDictKey.GPT_OSS: 'ollama', CutiePyDictKey.QWEN: 'ollama', CutiePyDictKey.LLAMA: 'ollama', CutiePyDictKey.AZUREOPENAI: 'azure', CutiePyDictKey.COPILOT: 'copilot'}
    key = aliases.get(key, key)
    filename = _PROVIDER_LOGO_FILES.get(key)
    if not filename:
        return None
    for folder in ('icons', 'providers'):
        candidate = Path(HERE) / 'assets' / folder / filename
        if candidate.exists():
            return candidate
    return None


def logoPixmapForProvider(providerKey: str, size: int = 20):
    """Return a provider logo pixmap, preferring user-supplied asset PNGs."""
    try:
        path = providerLogoPath(providerKey)
        if path is not None:
            pixmap = QPixmap(str(path))
            if pixmap is not None and not pixmap.isNull():
                return pixmap.scaled(int(size or 20), int(size or 20), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    except Exception as error:
        warnRuntime('providerLogoPath', error)
    key = str(providerKey or EMPTY_STRING).lower().strip()
    aliases = {CutiePyDictKey.CHATGPT: 'chatgtp', CutiePyDictKey.GPT: 'chatgtp', CutiePyDictKey.GPT_OSS: 'ollama', CutiePyDictKey.QWEN: 'ollama', CutiePyDictKey.LLAMA: 'ollama', CutiePyDictKey.AZUREOPENAI: 'azure', CutiePyDictKey.COPILOT: 'azure'}
    key = aliases.get(key, key)
    svg_str = _PROVIDER_LOGO_SVG.get(key, EMPTY_STRING)
    if not svg_str:
        return None
    try:
        renderer = QSvgRenderer(svg_str.encode('utf-8'))
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return pixmap
    except Exception:
        return None


def logoIconForProvider(providerKey: str, size: int = 20):
    try:
        path = providerLogoPath(providerKey)
        if path is not None:
            return QIcon(str(path))
        pixmap = logoPixmapForProvider(providerKey, size=size)
        if pixmap is not None and not pixmap.isNull():
            return QIcon(pixmap)
    except Exception as error:
        warnRuntime('logoIconForProvider', error)
    return QIcon()


def addModelLogoToHeader(box, model, app):
    """Insert a small logo QLabel at the very top of the panel box layout."""
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        try:
            from PyQt5.QtSvg import QSvgRenderer
        except ImportError:
            return
    try:
        providerKey = normalizeProviderName(str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
        aliases = {CutiePyDictKey.CHATGPT: 'chatgtp', CutiePyDictKey.GPT: 'chatgtp', CutiePyDictKey.AZUREOPENAI: 'azure', CutiePyDictKey.COPILOT: 'azure'}
        providerKey = str(aliases.get(providerKey, providerKey) or EMPTY_STRING)
        assetPixmap = logoPixmapForProvider(providerKey, size=22)
        if assetPixmap is not None and not assetPixmap.isNull():
            logoLabel = QLabel()
            logoLabel.setPixmap(assetPixmap)
            logoLabel.setFixedSize(22, 22)
            logoLabel.setToolTip(str(getattr(model, 'displayName', EMPTY_STRING) or EMPTY_STRING))  # // localized dynamic display name
            lay = box.layout()
            if lay is None:
                return
            headerRow = QHBoxLayout()
            headerRow.setSpacing(6)
            headerRow.setContentsMargins(0, 0, 0, 0)
            headerRow.addStretch(1)
            headerRow.addWidget(logoLabel, 0, Qt.AlignmentFlag.AlignCenter)
            headerRow.addStretch(1)
            lay.insertLayout(0, headerRow)
            return
        svg_str = _PROVIDER_LOGO_SVG.get(str(providerKey or EMPTY_STRING), EMPTY_STRING)
        if not svg_str:
            return
        renderer = QSvgRenderer(svg_str.encode('utf-8'))
        size = 22
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        logoLabel = QLabel()
        logoLabel.setPixmap(pixmap)
        logoLabel.setFixedSize(size, size)
        logoLabel.setToolTip(str(getattr(model, 'displayName', EMPTY_STRING) or EMPTY_STRING))  # // localized dynamic display name
        # Insert logo label into the box title area by placing it in a header row
        lay = box.layout()
        if lay is None:
            return
        # Add logo + title row at position 0 (before subheader)
        headerRow = QHBoxLayout()
        headerRow.setSpacing(6)
        headerRow.setContentsMargins(0, 0, 0, 0)
        headerRow.addWidget(logoLabel)
        accent = str(app.theme.panelColor(model.name) if hasattr(app.theme, 'panelColor') else '#aaaaaa')
        nameLabel = QLabel(str(getattr(model, 'displayName', EMPTY_STRING) or EMPTY_STRING))  # // localized dynamic display name
        nameLabel.setStyleSheet(f'color:{accent};font-weight:700;font-size:11pt;background:transparent;')
        headerRow.addWidget(nameLabel, 1)
        lay.insertLayout(0, headerRow)
        box._logoRow = headerRow
    except Exception as error:
        warnRuntime('addModelLogo', error)






# --- Speech bubble CSS fix: user messages had white text on white background ---


# Inline JS widget system — always embedded in every chat page.
# Provides window.CutiePyChatWidgets AND calls chatBridge.pageReady()
# so BrowserLifecycleController.pageReady flips True and queued messages flush.
__CHAT_WIDGETS_JS = r"""
(function(){
  var root=null;
  function getRoot(){return root||(root=document.getElementById('chat-root'));}

  function animateBubble(node){
    if(!node)return;
    node.style.opacity='0';
    node.style.transform='translateY(18px)';
    var start=null;
    function step(ts){
      if(!start)start=ts;
      var t=(ts-start)/1000;
      var slide=Math.min(t/2,1);
      var fade=Math.min(t/1,1);
      var ease=1-Math.pow(1-slide,3);
      node.style.transform='translateY('+(18*(1-ease))+'px)';
      node.style.opacity=String(Math.min(fade,1));
      if(slide<1||fade<1){requestAnimationFrame(step);}
      else{node.style.transform='';node.style.opacity='';}
    }
    requestAnimationFrame(step);
  }

  window.CutiePyChatWidgets={
    prependBubble:function(html){
      var r=getRoot(); if(!r)return;
      var tmp=document.createElement('div');
      tmp.innerHTML=html||'';
      var node=tmp.firstElementChild;
      if(!node)return;
      r.insertBefore(node,r.firstChild);
      animateBubble(node);
    },
    removeBubble:function(id){
      var el=document.querySelector('[data-id="'+String(id)+'"]');
      if(el&&el.parentNode)el.parentNode.removeChild(el);
    }
  };

  // Signal Python that the page is ready so queued messages are flushed.
  function signalReady(bridge){
    try{ if(typeof bridge.pageReady==='function') bridge.pageReady(); } catch(_){}
  }

  function installUiBridge(channel){
    try{
      var bridge = channel && channel.objects ? channel.objects.cutiebridge : null;
      window.CutiePyUi = {
        bridge: bridge,
        showModal: function(target, section, provider){
          try{
            if(bridge && typeof bridge.showModal === 'function'){
              bridge.showModal(String(target||'preferences'), String(section||'all'), String(provider||''));
              return false;
            }
          }catch(_e){}
          return true;
        }
      };
    }catch(_e){}
  }

  function boot(){
    // Try QWebChannel first (WebEngine mode)
    if(typeof QWebChannel!=='undefined' && window.qt && window.qt.webChannelTransport){
      try{
        new QWebChannel(qt.webChannelTransport,function(channel){
          var b=channel.objects&&channel.objects.chatBridge;
          installUiBridge(channel);
          if(b) signalReady(b);
        });
        return;
      }catch(_){}
    }
    // Fallback: fire pageReady immediately (QTextBrowser / no webchannel)
    window.CutiePyUi = window.CutiePyUi || { showModal:function(){ return true; } };
    if(window.chatBridge) signalReady(window.chatBridge);
  }

  if(document.readyState==='loading'){
    document.addEventListener('DOMContentLoaded',boot,{once:true});
  }else{
    boot();
  }
})();
"""





# --- SpeechSettingsDialog: STT test phrase + ✓ Complete after engine selection ---

_STT_TEST_PHRASE = "The quick brown fox jumped over the lazy dog"



runEarlyCliInfo = Debugger.runEarlyCliInfo
headlessSqlWriteVerification = Debugger.headlessSqlWriteVerification



def runDirectInfoCliIfRequested(launchArgv) -> int | None:
    tokens = normalizedCliTokens(launchArgv)
    infoHandlers = (
        (CLI_HELP_FLAGS, lambda: print(cliHelpText(cliManSectionName(tokens))) or 0),
        (CLI_USAGE_FLAGS, lambda: print(cliUsageText()) or 0),
        (CLI_ABOUT_FLAGS, lambda: print(cliAboutText()) or 0),
        (CLI_VERSION_FLAGS, lambda: print(cliVersionText()) or 0),
    )
    for flags, handler in infoHandlers:
        if bool(readCliOption(tokens, flags, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
            return int(handler() or 0)
    return None


# --headless runs main() through the real ApplicationLifecycleController and
# skips only phases marked includesQT or canRunHeadless=False.

def main(argv=None):
    _installTrace()
    launchArgv = list(argv or sys.argv)
    infoResult = runDirectInfoCliIfRequested(launchArgv)
    if infoResult is not None:
        return int(infoResult)
    app = application(launchArgv)
    try:
        cliArgs = list(getattr(getattr(app, 'args', None), 'tokens', []) or launchArgv[1:])
        lifecycle = getattr(app, 'applicationLifecycle', None) or getattr(app, 'applicationLifeCycle', None)
        if lifecycle is None or not callable(getattr(lifecycle, 'runApplication', None)):
            raise RuntimeError('ApplicationLifecycleController.runApplication is unavailable')
        result = int(lifecycle.runApplication(cliArgs))
        if bool(HEADLESS) and str(os.environ.get('CUTIEPY_HEADLESS_NO_FORCE_EXIT', EMPTY_STRING) or EMPTY_STRING).strip().lower() not in {'1', 'true', 'yes', 'on'}:
            try:
                globals()['CUTIEPY_INSTANCE'] = None
                print(f'[TRACE:headless-exit] force exit after lifecycle result={result}', flush=True)
                sys.stdout.flush()
                sys.stderr.flush()
            finally:
                os._exit(result)
        return result
    finally:
        try:
            globals()['CUTIEPY_INSTANCE'] = None
        except Exception:
            pass


if __name__ == '__main__':
    raise SystemExit(int(main(list(sys.argv or []))))
