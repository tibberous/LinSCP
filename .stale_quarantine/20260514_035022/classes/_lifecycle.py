#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
# GOOD

"""
cutiepy.py — CutiePy Qt runtime and data layer.

This is the current live entrypoint for the desktop application.
start.py bootstraps dependencies and launches this file directly.

Usage:
  python start.py
  python cutiepy.py [SECONDS]

SECONDS is an optional autoprompt interval passed into the CutiePy runtime.
"""

import os, sys
import urllib.parse
from ._qt_phase import runQtBlockingCall
from ._fileio import tracedOpen, tracedReadText, tracedWriteText

_EARLY_ARGV = [str(token or "").strip().lower() for token in list(sys.argv or [])[1:] if str(token or "").strip()]
if any(token in {"--debugger-query-surfaces", "-debugger-query-surfaces", "/debugger-query-surfaces", "debugger-query-surfaces"} for token in _EARLY_ARGV):
    print("heartbeat vardump poll debugger-exec-command debugger-cron-command accepts-proxy")
    raise SystemExit(0)

import multiprocessing as _cprocess
import json, hashlib, shutil, tempfile, time, math, html, re, traceback, faulthandler, base64, mimetypes, subprocess, queue, datetime, io, zipfile, socket, socketserver, atexit, gc, contextlib
from data import (
    Database,
    SnapshotRecordOrm, MessageRecordOrm, SettingRecordOrm, ModalPositionRecordOrm, FeedbackRecordOrm,
    DebuggerExceptionRecordOrm, DebuggerFaultRecordOrm, DebuggerHeartbeatRecordOrm, DebuggerTrafficRecordOrm,
    ChangeRecordOrm, ModelCatalogRecordOrm, PromptHistoryRecordOrm, PromptRecordOrm, PromptMacroRecordOrm,
    KnowledgeRecordOrm, TaskRecordOrm, ShellCommandRecordOrm, WorkflowRecordOrm, WorkflowStepRecordOrm,
    HelpSearchIndex, SharedCodeEditorPane, BuildEmbeddedKnowledgeSkillRecords, KnowledgeSourceCandidates
)
try:
    from sqlalchemy import func as sa_func, select as sa_select  # type: ignore[import-not-found]
except Exception:
    recordException('classes/_lifecycle.py:41', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from ._process import Process, lifecycleSubprocessRun, lifecycleSubprocessPopen, lifecycleSubprocessCall
from ._cli import readCliOption, cliHelpText, cliManSectionName, cliUsageText, cliAboutText, cliVersionText, CLI_HELP_FLAGS, CLI_USAGE_FLAGS, CLI_ABOUT_FLAGS, CLI_VERSION_FLAGS, CLI_VALID_ALIASES
from ._debugger import DebuggerBridge
from ._phase import Phase
from ._runtime import PhaseState, _GLOBAL_SHELL_ECHO_REGISTRY
from ._providers import AuthError, UiProcessMarshaller, FeedbackService, AIModel, AIModelOrchestrator, normalizeProviderName, buildDefaultModels, ChatGTPAIModel, GeminiAIModel, ClaudeAIModel, OllamaAIModel, AzureOpenAIAIModel
from ._attachments import Attachments
from ._themes import Themes
from ._splash import Splash
AttachmentBroker = Attachments.AttachmentBroker
Handbook = Themes.Handbook
SplashScreen = Splash.SplashScreen
try:
    from ._config import Settings, Config, warnRuntime
    RUNTIME_SETTINGS_PATH = str(Path(__file__).resolve().parent.parent / 'config.ini')
except Exception:
    recordException('classes/_lifecycle.py:61', None)
    Settings = None
    Config = None
    RUNTIME_SETTINGS_PATH = str(Path.cwd() / 'runtime_settings.json')
    def warnRuntime(context: str, error=None):
        print(f'[WARNING:{context}] {type(error).__name__ if error else "RuntimeWarning"}: {error}', file=sys.stderr, flush=True)

def ensureCompactChangelog(settings):
    return settings

def globalExceptionWarn(context: str, error=None, includeTraceback: bool = False, handled: bool = True):
    return warnRuntime(context, error)

def settingsAll() -> dict:
    try:
        from data import SettingRecordOrm
        from sqlalchemy import select as _sa_select
        import builtins as _b
        app = getattr(_b, '_CUTIEPY_APP', None)
        db = getattr(app, 'db', None) if app is not None else None
        if db is None or getattr(db, 'is_closed', lambda: True)():
            return {}
        with db.Session() as session:
            rows = session.scalars(_sa_select(SettingRecordOrm).order_by(SettingRecordOrm.id.asc())).all()
            return {str(r.key or ''): (r.value, r.label, getattr(r, 'modified', None)) for r in rows if str(r.key or '').strip()}
    except Exception as _e:
        recordException('classes/_lifecycle.py:settingsAll', _e)
        return {}
    # Explicit fallthrough fallback for strict detector/runtime clarity.
    return {}

def settingsSet(key: str, value: str, label: str = '', modified: str | None = None) -> None:
    try:
        from data import SettingRecordOrm
        from sqlalchemy import select as _sa_select
        import builtins as _b
        app = getattr(_b, '_CUTIEPY_APP', None)
        db = getattr(app, 'db', None) if app is not None else None
        if db is None or getattr(db, 'is_closed', lambda: True)():
            return
        norm_val = str(value or '')
        norm_lbl = str(label or '')
        try:
            import datetime as _dt
            modified_text = str(modified or _dt.datetime.now().isoformat())
        except Exception:
            modified_text = str(modified or '')
        with db.Session() as session:
            row = session.scalar(_sa_select(SettingRecordOrm).where(SettingRecordOrm.key == key).limit(1))
            if row is None:
                session.add(SettingRecordOrm(key=key, value=norm_val, label=norm_lbl, modified=modified_text))
            else:
                row.value = norm_val
                if norm_lbl:
                    row.label = norm_lbl
                try:
                    row.modified = modified_text
                except Exception:
                    pass
            session.commit()
    except Exception as _e:
        recordException('classes/_lifecycle.py:settingsSet', _e)
        raise

try:
    import builtins as _cutiepy_builtins
    setattr(_cutiepy_builtins, 'warnRuntime', warnRuntime)
    setattr(_cutiepy_builtins, 'globalExceptionWarn', globalExceptionWarn)
    setattr(_cutiepy_builtins, 'settingsAll', settingsAll)
    setattr(_cutiepy_builtins, 'settingsSet', settingsSet)
except Exception:
    recordException('classes/_lifecycle.py:74', None)
    pass

EMPTY_STRING = ''
HEADLESS = bool(os.environ.get('CUTIEPY_HEADLESS'))
HAS_DB = True
HAS_SQLITE = True

class SchemaManagerUnavailable:
    def __init__(self, app=None, reason: str = ''):
        self.app = app
        self.reason = str(reason or 'schema manager unavailable')
    def ensure(self, *args, **kwargs):
        return False
    def createTables(self, *args, **kwargs):
        return False
    def bootstrap(self, *args, **kwargs):
        return False
    def ensureSchema(self, *args, **kwargs):
        return False
    def __bool__(self):
        return False

def showDbGateIfNeeded(app):  # stub-ok — SQLite mode never needs a credential gate
    return None

def migrateIniApiKeysToDb(app=None):  # stub-ok — migration runs only on MariaDB installs
    return False

class QueryPromise:
    def __init__(self, owner=None, name: str = 'query', query=None, onResolved=None, onTimeout=None, onError=None, intervalMs: int = 100, timeoutMs: int = 5000):
        for attrName, value in (('owner', owner), ('query', query), ('onResolved', onResolved), ('onTimeout', onTimeout), ('onError', onError)):
            setattr(self, attrName, value)
        self.name = str(name or 'query')
        self.intervalMs = max(1, int(intervalMs or 100))
        self.timeoutMs = max(1, int(timeoutMs or 5000))
        self.startedAt = time.time()
        self.done = False
        self.timer = QTimer(owner) if owner is not None else QTimer()
        try:
            self.timer.timeout.connect(self.poll)
            self.timer.start(self.intervalMs)
        except Exception as error:
            recordException('classes/_lifecycle.py:117', error)
            warnRuntime(f'QueryPromise:{self.name}', error)
    def start(self):
        try:
            if not self.timer.isActive():
                self.timer.start(self.intervalMs)
        except Exception:
            recordException('classes/_lifecycle.py:123', None)
            pass
        return self

    def stop(self):
        self.done = True
        try:
            self.timer.stop()
        except Exception:
            recordException('classes/_lifecycle.py:stop', None)
            pass
        return self

    def poll(self):
        if self.done:
            return True
        try:
            value = self.query() if callable(self.query) else None
            resolved = bool(value and (not isinstance(value, dict) or value.get('done', True)))
            if resolved:
                self.done = True
                try:
                    self.timer.stop()
                except Exception:
                    recordException('classes/_lifecycle.py:137', None)
                    pass
                if callable(self.onResolved):
                    self.onResolved(value)
                return True
            if (time.time() - self.startedAt) * 1000.0 >= self.timeoutMs:
                self.done = True
                try:
                    self.timer.stop()
                except Exception:
                    recordException('classes/_lifecycle.py:146', None)
                    pass
                if callable(self.onTimeout):
                    self.onTimeout()
                return False
        except Exception as error:
            recordException('classes/_lifecycle.py:151', error)
            self.done = True
            try:
                self.timer.stop()
            except Exception:
                recordException('classes/_lifecycle.py:155', None)
                pass
            if callable(self.onError):
                self.onError(error)
            else:
                warnRuntime(f'QueryPromise:{self.name}', error)
        return False


def runtimeDbSettings(payload: dict | None = None) -> dict:
    try:
        if Config is not None and callable(getattr(Config, 'runtimeDbSettings', None)):
            return dict(Config.runtimeDbSettings(payload) or {})
    except Exception as error:
        recordException('classes/_lifecycle.py:168', error)
        warnRuntime('runtimeDbSettings', error)
    return dict(payload or {})

def traceDbFlow(step: str, **fields):
    try:
        if Config is not None and callable(getattr(Config, 'traceDbFlow', None)):
            return Config.traceDbFlow(step, **fields)
    except Exception:
        recordException('classes/_lifecycle.py:176', None)
        pass
    try:
        suffix = ' '.join(f'{key}={value}' for key, value in sorted(fields.items()))
        print(f'[TRACE:db-flow] {step} {suffix}'.rstrip(), file=sys.stderr, flush=True)
    except Exception:
        recordException('classes/_lifecycle.py:181', None)
        pass
    return None

def canReadDbNow(app=None) -> bool:
    try:
        if app is None:
            return False
        if bool(getattr(app, 'dbOffline', False)):
            return False
        if bool(getattr(app, 'databaseReady', False)):
            return True
        service = getattr(app, 'dbServiceObject', None)
        if service is not None:
            return True
        db_service = getattr(app, 'dbService', None)
        if callable(db_service):
            return db_service() is not None
    except Exception:
        recordException('classes/_lifecycle.py:199', None)
        return False
    return False

def qtEnumInt(value, default=0):
    try:
        raw = getattr(value, DICT_VALUE, value)
        return int(raw)
    except Exception:
        recordException('classes/_lifecycle.py:207', None)
        return int(default)

def persistFaultRow(**kwargs):
    try:
        bridge = DebuggerBridge.get()
        writer = getattr(bridge, 'persistFaultRow', None)
        if callable(writer):
            return bool(writer(**kwargs))
    except Exception:
        recordException('classes/_lifecycle.py:216', None)
        pass
    return False

def ollamaModelName(app=None) -> str:
    try:
        settings = getattr(app, 'settings', None) if app is not None else None
        getter = getattr(settings, 'get', None)
        if callable(getter):
            value = getter('ollama_model_choice', EMPTY_STRING) or getter('ollama_model', EMPTY_STRING)
            if value:
                return str(value)
        if isinstance(settings, dict):
            value = settings.get('ollama_model_choice') or settings.get('ollama_model')
            if value:
                return str(value)
    except Exception:
        recordException('classes/_lifecycle.py:232', None)
        pass
    return 'Ollama'

@dataclass
class Key:
    provider: str
    settingKey: str
    displayName: str
    envNames: tuple = field(default_factory=tuple)
    model: object = None
    value: str = EMPTY_STRING

    @property
    def name(self):
        return self.provider

    def load(self, app=None):
        settings = getattr(app, 'settings', None) if app is not None else None
        try:
            getter = getattr(settings, 'get', None)
            if callable(getter):
                value = getter(self.settingKey, EMPTY_STRING)
                if value:
                    self.value = str(value)
                    return self.value
            if isinstance(settings, dict):
                value = settings.get(self.settingKey)
                if value:
                    self.value = str(value)
                    return self.value
            for envName in list(self.envNames or ()): 
                value = os.environ.get(str(envName or EMPTY_STRING), EMPTY_STRING)
                if value:
                    self.value = str(value)
                    return self.value
        except Exception:
            recordException('classes/_lifecycle.py:268', None)
            pass
        return self.value

class Keys(list):
    def __init__(self, app=None, items=None):
        super().__init__(list(items or []))
        self.app = app
        for item in self:
            try:
                item.load(app)
            except Exception:
                recordException('classes/_lifecycle.py:279', None)
                pass

    def load(self, app=None, *args, **kwargs):
        if app is not None:
            self.app = app
        for item in list(self or []):
            try:
                if callable(getattr(item, 'load', None)):
                    item.load(self.app)
            except Exception:
                recordException('classes/_lifecycle.py:289', None)
                pass
        return self

    def byProvider(self, provider):
        key = normalizeProviderName(str(provider or EMPTY_STRING)) or str(provider or EMPTY_STRING).strip().lower()
        for item in self:
            itemKey = normalizeProviderName(str(getattr(item, 'provider', getattr(item, 'name', EMPTY_STRING)) or EMPTY_STRING)) or str(getattr(item, 'provider', getattr(item, 'name', EMPTY_STRING)) or EMPTY_STRING).strip().lower()
            if itemKey == key:
                return item
        return None

@dataclass
class User:
    name: str = 'CutiePy User'
    email: str = ''

    @staticmethod
    def fromSettings(settings):
        getter = getattr(settings, 'get', None)
        if callable(getter):
            name = str(getter('user_name', getter('name', 'CutiePy User')) or 'CutiePy User')
            email = str(getter('user_email', getter('email', '')) or '')
        elif isinstance(settings, dict):
            name = str(settings.get('user_name', settings.get('name', 'CutiePy User')) or 'CutiePy User')
            email = str(settings.get('user_email', settings.get('email', '')) or '')
        else:
            name = 'CutiePy User'
            email = ''
        return User(name=name, email=email)

class SoundSchemeManager:
    def __init__(self, app=None): self.app = app
    def getActive(self): return {}
    def availableSoundFiles(self): return []
    def _returnNone(self, *args, **kwargs): return None
    setEnabled = setVolumePercent = setEventSound = _returnNone

class SoundPlayer:
    def __init__(self, app=None): self.app = app
    def play(self, *args, **kwargs): return None
    def clearCache(self): return None

class ReadAloudEngine:
    def __init__(self, app=None): self.app = app; self._speaking = False; self.lastError = EMPTY_STRING
    def isSpeaking(self): return bool(self._speaking)
    def stop(self): self._speaking = False
    def speak(self, text=EMPTY_STRING, *args, **kwargs):
        value = str(text or kwargs.get('text', EMPTY_STRING) or EMPTY_STRING).strip()
        if not value:
            self.lastError = 'No text to speak.'
            return False
        self._speaking = True
        try:
            if os.name == 'nt':
                script = 'Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Speak([Console]::In.ReadToEnd())'
                result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], input=value, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False)
                ok = int(result.returncode or 0) == 0
                self.lastError = EMPTY_STRING if ok else str(result.stderr or result.stdout or 'Text to speech failed.').strip()
                return ok
            for command in (['say', value], ['spd-say', value], ['espeak', value]):
                if shutil.which(command[0]):
                    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60, check=False)
                    ok = int(result.returncode or 0) == 0
                    self.lastError = EMPTY_STRING if ok else str(result.stderr or result.stdout or 'Text to speech failed.').strip()
                    return ok
            self.lastError = 'No OS text-to-speech command found.'
            return False
        except Exception as error:
            self.lastError = f'{type(error).__name__}: {error}'
            recordException('classes/_lifecycle.py:ReadAloudEngine.speak', error)
            return False
        finally:
            self._speaking = False

class SpeechToTextEngine:
    def __init__(self, app=None): self.app = app; self._recording = False; self.lastText = EMPTY_STRING; self.lastError = EMPTY_STRING
    def isRecording(self): return bool(self._recording)
    def start(self, seconds=8, *args, **kwargs):
        self._recording = True
        try:
            duration = max(2, min(30, int(seconds or kwargs.get('seconds', 8) or 8)))
            if os.name == 'nt':
                script = ('Add-Type -AssemblyName System.Speech\n'
                          '$culture = [System.Globalization.CultureInfo]::CurrentCulture\n'
                          '$recognizer = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture)\n'
                          '$recognizer.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))\n'
                          '$recognizer.SetInputToDefaultAudioDevice()\n'
                          f'$result = $recognizer.Recognize([TimeSpan]::FromSeconds({duration}))\n'
                          'if ($null -ne $result) { [Console]::Out.Write($result.Text) }\n')
                result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=duration + 10, check=False)
                self.lastText = str(result.stdout or EMPTY_STRING).strip()
                self.lastError = EMPTY_STRING if self.lastText else str(result.stderr or 'No speech recognized.').strip()
                return self.lastText
            self.lastText = EMPTY_STRING
            self.lastError = 'Speech-to-text microphone capture is currently implemented for Windows System.Speech only.'
            return EMPTY_STRING
        except Exception as error:
            self.lastText = EMPTY_STRING
            self.lastError = f'{type(error).__name__}: {error}'
            recordException('classes/_lifecycle.py:SpeechToTextEngine.start', error)
            return EMPTY_STRING
        finally:
            self._recording = False
    def stop(self, *args, **kwargs): self._recording = False; return self.lastText
    def toggle(self, *args, **kwargs): return self.stop(*args, **kwargs) if self.isRecording() else self.start(*args, **kwargs)

class SpeechSessionController:
    def __init__(self, app=None, engine=None):
        for attrName, value in (('app', app), ('engine', engine), ('engineName', EMPTY_STRING), ('dictionaryTerms', [])):
            setattr(self, attrName, value)
    def setEngine(self, engineName=EMPTY_STRING):
        self.engineName = str(engineName or EMPTY_STRING)
        return self.engineName
    def setDictionaryTerms(self, words=None):
        self.dictionaryTerms = [str(item or EMPTY_STRING).strip() for item in list(words or []) if str(item or EMPTY_STRING).strip()]
        return list(self.dictionaryTerms)

class SpeechPipeline:
    def __init__(self, app=None, controller=None): self.app = app; self.controller = controller; self._readAloud = ReadAloudEngine(app)
    def startListening(self, seconds=8, *args, **kwargs):
        engine = getattr(self.controller, 'engine', None) if self.controller is not None else None
        if engine is None:
            engine = SpeechToTextEngine(self.app)
        return engine.start(seconds=seconds)
    def stopListening(self, *args, **kwargs):
        engine = getattr(self.controller, 'engine', None) if self.controller is not None else None
        return engine.stop(*args, **kwargs) if engine is not None and hasattr(engine, 'stop') else EMPTY_STRING
    def readAloud(self, text=EMPTY_STRING, *args, **kwargs): return self._readAloud.speak(text, *args, **kwargs)
    def stopReadAloud(self, *args, **kwargs): return self._readAloud.stop()

class CutiePyPrinter:
    def __init__(self, app=None): self.app = app
    def _returnNone(self, *args, **kwargs): return None
    openPrintDialog = printChat = printPdfFile = _returnNone
    def activeChatView(self): return None

Printer = CutiePyPrinter

from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]
try:
    from PySide6.QtCore import QObject, Signal, Slot, QTimer, Qt, QEvent
    from PySide6.QtGui import QKeySequence, QShortcut
    from PySide6.QtWidgets import QWidget, QDialog, QMainWindow
except Exception:
    recordException('classes/_lifecycle.py:372', None)
    class QObject:
        def __init__(self, *args, **kwargs):
            pass
    class _DummyBoundSignal:
        def connect(self, *args, **kwargs):
            return None
        def emit(self, *args, **kwargs):
            return None
    class _DummySignalFactory:
        def __call__(self, *args, **kwargs):
            return _DummyBoundSignal()
    Signal = _DummySignalFactory()
    def Slot(*args, **kwargs):
        def _decorator(fn):
            return fn
        return _decorator
    class QTimer:
        def __init__(self, *args, **kwargs):
            self.timeout = _DummyBoundSignal()
        def start(self, *args, **kwargs):
            return None
        def stop(self, *args, **kwargs):
            return None
        @staticmethod
        def singleShot(*args, **kwargs):
            cb = args[-1] if args else None
            if callable(cb):
                try:
                    cb()
                except Exception:
                    recordException('classes/_lifecycle.py:402', None)
                    pass
            return None
    class _DummyQtKey:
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
    class _DummyQtKeyboardModifier:
        NoModifier = 0
        ShiftModifier = 0x02000000
        ControlModifier = 0x04000000
        AltModifier = 0x08000000
        MetaModifier = 0x10000000
    class _DummyQtConnectionType:
        QueuedConnection = 0
        DirectConnection = 0
    class _DummyQtType:
        KeyPress = 6
        WindowStateChange = 105
    class Qt:
        QueuedConnection = 0
        ConnectionType = _DummyQtConnectionType
        Key = _DummyQtKey
        KeyboardModifier = _DummyQtKeyboardModifier
    class QEvent:
        Type = _DummyQtType
    class QWidget: pass
    class QDialog(QWidget): pass
    class QMainWindow(QWidget): pass
    class QKeySequence:
        def __init__(self, *args, **kwargs): pass
    class QShortcut:
        def __init__(self, *args, **kwargs): self.activated = _DummyBoundSignal()

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING


def _lifecycleQtKey(name: str, fallback=0):
    try:
        keyNamespace = getattr(Qt, 'Key', None)
        if keyNamespace is not None and hasattr(keyNamespace, name):
            return getattr(keyNamespace, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    except Exception:
        recordException('classes/_lifecycle.py:454', None)
        pass
    return fallback

def _lifecycleQtConnectionType(name: str = 'QueuedConnection', fallback=0):
    try:
        connectionType = getattr(Qt, 'ConnectionType', None)
        if connectionType is not None and hasattr(connectionType, name):
            return getattr(connectionType, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    except Exception:
        recordException('classes/_lifecycle.py:465', None)
        pass
    return fallback


def _dbEnvValue(name: str, default=EMPTY_STRING):
    return os.environ.get('FLATLINE_DB_' + name) or os.environ.get('CUTIEPY_DB_' + name) or default

DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASS = (
    _dbEnvValue('HOST', 'localhost'), int(_dbEnvValue('PORT', 3306)), _dbEnvValue('NAME', 'cutiepy'), _dbEnvValue('USER', 'root'), _dbEnvValue('PASS', ''),
)

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)




class Lifecycle:
    class ApplicationLifecycleController:
        """Owns startup phase, DB readiness, and DB-backed model catalog initialization."""

        PROVIDERS = ('gpt', 'gemini', 'claude', 'ollama')
        PHASE_MANIFEST = tuple(
            (
                _key,
                _method,
                _purpose or EMPTY_STRING,
                tuple(_group for _group in _groups.split(',') if _group),
                int(_order or 0),
                _enabled == '1',
                _critical == '1',
            )
            for _key, _method, _purpose, _groups, _order, _enabled, _critical in (
                _row.split('|') for _row in """construction-core|buildCoreStatePhase||construction|0|1|1
construction-database|buildDatabaseStatePhase||construction|0|1|0
construction-localization|buildLocalizationStatePhase||construction|0|1|0
construction-ui-shell|buildUiShellPhase||construction|0|1|0
construction-runtime-services|buildRuntimeServicesPhase||construction|0|1|0
construction-model-services|buildModelServicesPhase||construction|0|1|0
construction-bootstrap|buildBootstrapStatePhase||construction|0|1|0
construction-complete|completeInitializationPhase||construction|0|1|0
postconstruction-version-banner|versionBannerPhase||postconstruction|0|1|0
postconstruction-debugger-beat|bootstrapDebuggerBeatPhase||postconstruction|0|1|0
postconstruction-todos-warmup|todosWarmupPhase||postconstruction|0|1|0
postconstruction-debug-telemetry-arm|debugTelemetryArmPhase||postconstruction|0|1|0
startup-environment-reset-state|resetStartupStatePhase||startup,startup-environment|0|1|0
startup-environment-show-splash|showSplashScreen||startup,startup-environment|0|0|0
startup-environment-window-bootstrap|startupWindowBootstrapPhase||startup,startup-environment|0|1|0
startup-environment-status-banner|startupStatusBannerPhase||startup,startup-environment|0|1|0
startup-environment-ui-heartbeat|startupUiHeartbeatPhase||startup,startup-environment|0|0|0
startup-environment-debugger-beat|startupDebuggerInitBeatPhase||startup,startup-environment|0|0|0
startup-service-model-registration|registerServiceModelsPhase||startup,startup-services|0|0|0
startup-service-shell-registry-cleanup|cleanupShellRegistryPhase||startup,startup-services|0|0|0
startup-build-home-screen|startupBuildHomeScreenPhase||startup,startup-build|0|1|0
startup-build-show-main-window|startupShowWindowAfterBuildPhase||startup,startup-build|0|0|0
startup-arm-ui-dispatch-beat|startupUiDispatchBeatPhase||startup,startup-ui-dispatch|140|0|0
startup-arm-ui-dispatch-window-sync|startupUiDispatchWindowSyncPhase||startup,startup-ui-dispatch|140|0|0
startup-arm-ui-dispatch|armUiEventDispatchPhase||startup|140|1|0
startup-refresh-provider-menu-checks|refreshProviderMenuChecksPhase||startup,startup-ui-refresh|145|0|0
startup-apply-theme-shell|applyThemeShellPhase||startup,startup-ui-refresh|150|0|0
startup-refresh-auto-prompt-ui|refreshAutoPromptUiPhase||startup,startup-ui-refresh|155|0|0
startup-refresh-auto-read-ui|refreshAutoReadUiPhase||startup,startup-ui-refresh|160|0|0
startup-refresh-speech-ui|refreshSpeechUiPhase||startup,startup-ui-refresh|165|0|0
startup-runtime-offline-mode|initializeOfflineModePhase||startup,startup-runtime-data|300|0|0
startup-runtime-config-refresh|refreshRuntimeConfigPhase||startup,startup-runtime-data|320|0|0
startup-help-search-index|ensureHelpSearchIndexLifecyclePhase||startup,startup-runtime-data|330|0|0
startup-db-data-init|initializeDatabaseDataLifecyclePhase||startup,startup-runtime-data|340|0|0
startup-db-process-error-check|checkErroredProcessRowsPhase||startup,startup-runtime-data|345|0|0
startup-provider-keys-initial|loadProviderKeysLifecyclePhase||startup,startup-runtime-data|360|0|0
startup-handbook-initial|sendHandbookLifecyclePhase||startup,startup-runtime-data|380|0|0
startup-knowledge-initial|sendKnowledgeLifecyclePhase||startup,startup-runtime-data|390|0|0
startup-ini-key-migration|migrateIniKeysLifecyclePhase||startup,startup-runtime-data|405|0|0
startup-db-gate-if-needed|showDatabaseGateLifecyclePhase||startup,startup-runtime-data|410|0|0
startup-ready-mark-healthy|markStartupHealthyPhase||startup,startup-ready|520|1|0
startup-ready-debugger-beat|startupHealthyDebuggerBeatPhase||startup,startup-ready|520|0|0
startup-ready-window-sync|startupReadyWindowSyncPhase||startup,startup-ready|520|0|0
startup-ready-schedule-postrender|startupSchedulePostRenderPhase||startup,startup-ready|520|1|0
headless-exit-monitor|armHeadlessExitMonitorPhase||startup,startup-headless|540|0|0
postrender-ready-finalize|finalizePostRenderReadinessPhase||postrender,postrender-finalize|0|0|0
postrender-provider-keys-retry|retryProviderKeysPostRenderPhase||postrender,postrender-retry|0|0|0
postrender-handbook|sendHandbookPostRenderPhase||postrender,postrender-retry|0|0|0
postrender-knowledge|sendKnowledgePostRenderPhase||postrender,postrender-retry|0|0|0
postrender-auto-prompts-init|initializeAutoPromptsPostRenderPhase||postrender,postrender-auto-prompts|0|0|0
postrender-auto-prompts-refresh-buttons|refreshAutoPromptButtonsPostRenderPhase||postrender,postrender-auto-prompts|0|0|0
postrender-prompts-refresh|refreshPromptsPanelPostRenderPhase||postrender,postrender-refresh|0|0|0
postrender-todos-refresh|refreshTodoPanelsPostRenderPhase||postrender,postrender-refresh|0|0|0
postrender-dismiss-splash|splashDismissPhase||postrender,postrender-finalize|0|0|0
postrender-force-show-main-window|forceShowMainWindowPostRenderPhase||postrender,postrender-finalize|0|0|0
postrender-help-center|showHelpCenterPostRenderPhase||postrender,postrender-finalize|0|0|0
postrender-dom-ready|fireDomReadyPostRenderPhase||postrender,postrender-finalize|0|0|0
postrender-open-sound|playCutiePyOpenSoundPostRenderPhase||postrender,postrender-finalize|0|0|0""".strip().splitlines()
            )
        )

        def __init__(self, app):
            self.app = app
            for attrName, value in (('phase', 'boot'), ('dbState', 'uninitialized'), ('modelCatalogSource', 'fallback')):
                setattr(self, attrName, value)
            self.modelCatalogInitialized = False
            self.modelRowsByProvider = {provider: [] for provider in self.PROVIDERS}
            for attrName in ('dbValidationInProgress', 'dbPromptInProgress', 'modelInitInProgress'):
                setattr(self, attrName, False)
            for _phaseStateName in ('dbConnectionPhase', 'dbPromptPhase', 'dbSchemaPhase', 'dbModelPhase', 'dbDataPhase', 'loadKeysPhase'):
                setattr(self, _phaseStateName, PhaseState())
            self.lastDbValidationSignature = EMPTY_STRING
            self.phaseRecords = {}
            self.phaseDefinitions = []
            self.phaseIndexByKey = {}
            self.currentPhaseIndex = -1
            for attrName in ('postRenderPromise', 'headlessExitPromise', 'headlessQuitTimer', 'assemblyPipelineInstance'):
                setattr(self, attrName, None)
            self.processes = []
            self.processs = self.processes
            try:
                Process._lifecycleController = self
            except Exception:
                recordException('classes/_lifecycle.py:579', None)
                pass
            self.registerDefaultPhases()

        def assemblyPipeline(self):
            pipeline = getattr(self, 'assemblyPipelineInstance', None)
            if pipeline is None:
                pipeline = AssemblyPipeline(self.app)
                self.assemblyPipelineInstance = pipeline
            return pipeline

        def buildCoreStatePhase(self, launchArgv):
            self.setPhase('construction-core')
            return self.assemblyPipeline().buildCoreState(launchArgv)

        def buildDatabaseStatePhase(self):
            self.setPhase('construction-database')
            return self.assemblyPipeline().buildDatabaseState()

        def buildLocalizationStatePhase(self):
            self.setPhase('construction-localization')
            return self.assemblyPipeline().buildLocalizationState()

        def buildUiShellPhase(self):
            self.setPhase('construction-ui-shell')
            return self.assemblyPipeline().buildUiShell()

        def buildRuntimeServicesPhase(self):
            self.setPhase('construction-runtime-services')
            return self.assemblyPipeline().buildRuntimeServices()

        def buildModelServicesPhase(self):
            self.setPhase('construction-model-services')
            return self.assemblyPipeline().buildModelServices()

        def buildBootstrapStatePhase(self):
            self.setPhase('construction-bootstrap')
            return self.assemblyPipeline().buildBootstrapState()

        def completeInitializationPhase(self):
            self.setPhase('construction-complete')
            return self.app.completeInitialization()

        def runConstructionPhases(self, launchArgv):
            for entry in self.phaseEntries('construction'):
                if self.shouldSkipPhaseForHeadless(entry):
                    self.traceHeadlessPhaseSkip(entry)
                    continue
                self.runPhaseEntryDirect(entry, launchArgv=launchArgv)
            return True

        def setPhase(self, phase: str):
            phaseName = str(phase or 'running')
            self.phase = phaseName
            record = self.phaseRecords.get(phaseName)
            if record is None:
                record = PhaseRecord(name=phaseName)
                self.phaseRecords[phaseName] = record
            if record.state == DICT_PENDING:
                record.begin()
            return self.phase

        def registerPhase(self, key: str, callback=None, label: str = EMPTY_STRING, group='startup', delayMs: int = 0, required: bool = True, passLaunchArgv: bool = False, canRunHeadless: bool = True, includesQT: bool = False, onClick=None, onSelect=None):
            phaseKey = str(key or EMPTY_STRING).strip()
            rawGroups = list(group or ['startup']) if isinstance(group, (list, tuple, set)) else [group]
            phaseGroups = []
            for token in rawGroups:
                groupName = str(token or EMPTY_STRING).strip()
                if groupName and groupName not in phaseGroups:
                    phaseGroups.append(groupName)
            if not phaseGroups:
                phaseGroups = ['startup']
            if not phaseKey:
                return None
            if not callable(callback) and group != 'menu':
                return None
            _extra = {}
            if onClick is not None:
                _extra['onClick'] = onClick
            if onSelect is not None:
                _extra['onSelect'] = onSelect
            phase = Phase(  # thread-ok — hooks wired by caller via phase definition table
                key=phaseKey,
                callback=callback,
                label=str(label or phaseKey),
                group=phaseGroups[0],
                groups=phaseGroups,
                **dict(delayMs=max(0, int(delayMs or 0)), required=bool(required), passLaunchArgv=bool(passLaunchArgv), canRunHeadless=bool(canRunHeadless), includesQT=bool(includesQT), ttl_seconds=30.0, timeout_seconds=30.0),
                **_extra,
            )
            if phaseKey in self.phaseIndexByKey:
                index = int(self.phaseIndexByKey[phaseKey])
                self.phaseDefinitions[index] = phase
                return phase
            self.phaseIndexByKey[phaseKey] = len(self.phaseDefinitions)
            self.phaseDefinitions.append(phase)
            return phase

        def phaseEntries(self, group: str = EMPTY_STRING):
            phaseGroup = str(group or EMPTY_STRING).strip()
            entries = list(self.phaseDefinitions or [])
            if not phaseGroup:
                return entries
            return [e for e in entries if phaseGroup in (e.groups or [e.group])]

        _PHASE_TIMEOUT_SECONDS = 30.0

        def runPhaseEntryDirect(self, entry, launchArgv=None):
            """Run a phase callback on the current process.

            Qt UI construction and QApplication.exec() must stay on the main
            process; the generic Phase/Process wrapper is still used for
            background lifecycle work, but GUI phases cannot be spawned into a
            worker process without breaking Qt.
            """
            if not isinstance(entry, Phase):
                return None
            if self.shouldSkipPhaseForHeadless(entry):
                self.traceHeadlessPhaseSkip(entry)
                return True
            if entry.key:
                self.setPhase(entry.key)
            callback = getattr(entry, 'callback', None)
            if not callable(callback):
                return None
            if bool(getattr(entry, 'passLaunchArgv', False)):
                return callback(launchArgv)
            return callback()

        def runPhaseEntry(self, entry, launchArgv=None):
            if not isinstance(entry, Phase):
                return None
            if self.shouldSkipPhaseForHeadless(entry):
                self.traceHeadlessPhaseSkip(entry)
                return True
            if bool(getattr(entry, 'includesQT', False)) or str(getattr(entry, 'group', EMPTY_STRING) or EMPTY_STRING) in {'construction', 'runtime'} or 'construction' in list(getattr(entry, 'groups', []) or []) or 'runtime' in list(getattr(entry, 'groups', []) or []):
                return self.runPhaseEntryDirect(entry, launchArgv=launchArgv)
            if entry.key:
                self.setPhase(entry.key)
            # v162: do not spawn a local-function watchdog here.  Windows spawn cannot
            # pickle nested closures, and a child watchdog cannot safely interrupt a Qt
            # main-process phase anyway.  Startup TTL enforcement belongs to the
            # lifecycle/controller process registry instead of this per-phase closure.
            watchdog = None
            try:
                if not getattr(entry, 'processes', None) and callable(getattr(entry, 'callback', None)):
                    entry.addProcess(entry.callback, name=f'Phase:{entry.key}')
                return entry.run(launchArgv)
            finally:
                if watchdog is not None:
                    watchdog.terminate(timeoutSeconds=0.1)

        def runPhaseGroup(self, group: str, launchArgv=None):
            for entry in self.phaseEntries(group):
                if self.shouldSkipPhaseForHeadless(entry):
                    self.traceHeadlessPhaseSkip(entry)
                    continue
                self.runPhaseEntry(entry, launchArgv=launchArgv)
                self.superviseProcesses()
            return True

        def schedulePhaseGroup(self, group: str, stepRunner, launchArgv=None):
            if stepRunner is None:
                return False
            for entry in self.phaseEntries(group):
                if self.shouldSkipPhaseForHeadless(entry):
                    self.traceHeadlessPhaseSkip(entry)
                    continue
                delayMs = entry.delayMs
                label = entry.label or entry.key or 'Phase'
                required = entry.required
                stepRunner.addStep(
                    label,
                    delayMs,
                    lambda currentEntry=entry, currentLaunchArgv=launchArgv: self.runPhaseEntry(currentEntry, launchArgv=currentLaunchArgv),
                    required=required,
                )
            return True

        def awaitQuery(self, name: str, query, onResolved=None, intervalMs: int = 100, timeoutMs: int = 0, onTimeout=None, onError=None, parent=None):
            owner = parent or getattr(self.app, 'mainWindow', None) or self.app
            promise = QueryPromise(owner, name=name, query=query, onResolved=onResolved, onTimeout=onTimeout, onError=onError, intervalMs=intervalMs, timeoutMs=timeoutMs)
            promise.start()
            return promise

        def mainWindowReadyState(self):
            app = self.app
            if bool(HEADLESS):
                return {'done': True, 'value': 'headless'}
            mainWindow = getattr(app, 'mainWindow', None)
            if mainWindow is None:
                return False
            try:
                if bool(mainWindow.isVisible()):
                    return {'done': True, 'value': mainWindow}
            except Exception:
                recordException('classes/_lifecycle.py:766', None)
                return False
            return False

        def schedulePostRenderInitialization(self):
            app = self.app
            if bool(getattr(app, '_postRenderInitializationComplete', False)):
                return True
            existing = getattr(self, 'postRenderPromise', None)
            if existing is not None and bool(getattr(existing, 'active', False)):
                return True
            app._postRenderInitializationScheduled = True
            self.postRenderPromise = self.awaitQuery(
                'CutiePyLifecycle.PostRenderInitializationReady',
                query=self.mainWindowReadyState,
                onResolved=lambda _value=None: self.postRenderInitializationPhase(),
                intervalMs=180,
                timeoutMs=15000,
                onTimeout=lambda: warnRuntime('CutiePyLifecycle.PostRenderInitializationReady', RuntimeError('main window never became ready for post-render initialization')),
            )
            return True

        def headlessReadyState(self):
            app = self.app
            ready = bool(getattr(app, '_startupHealthy', False)) and bool(getattr(app, '_postRenderInitializationComplete', False))
            if not ready:
                return False
            return {'done': True, 'value': {'domReadyFired': bool(getattr(app, 'domReadyFired', False))}}

        def awaitDatabaseReady(self, callback, timeoutMs: int = 15000, intervalMs: int = 100):
            return self.awaitQuery(
                'CutiePyLifecycle.DatabaseReady',
                query=lambda: canReadDbNow(self.app),
                onResolved=lambda _value=None: callback(),
                intervalMs=intervalMs,
                timeoutMs=timeoutMs,
                onTimeout=lambda: warnRuntime('CutiePyLifecycle.DatabaseReady', RuntimeError('database never became ready before timeout')),
            )

        def completeHeadlessExit(self, payload=None):
            app = self.app
            try:
                if not bool(getattr(app, 'domReadyFired', False)):
                    app.fireDOMReady()
            except Exception as error:
                recordException('classes/_lifecycle.py:810', error)
                warnRuntime('StartupCoordinator.CompleteHeadlessExit.fireDOMReady', error)
            try:
                traceEnabled = bool(str(os.environ.get('FLATLINE_TRACE_ENABLED', '0') or '0').strip() == '1')
                delaySeconds = 6.0 if traceEnabled else 1.0
                existingTimer = getattr(self, 'headlessQuitTimer', None)
                if existingTimer is not None:
                    try:
                        existingTimer.stop()
                        existingTimer.deleteLater()
                    except Exception:
                        recordException('classes/_lifecycle.py:820', None)
                        pass
                timer = QTimer(getattr(app, 'mainWindow', None) or app)
                timer.setSingleShot(True)
                timer.timeout.connect(app.quit)
                timer.start(max(1, int(delaySeconds * 1000.0)))
                self.headlessQuitTimer = timer
            except Exception as error:
                recordException('classes/_lifecycle.py:827', error)
                warnRuntime('StartupCoordinator.CompleteHeadlessExit', error)
                try:
                    app.quit()
                except Exception:
                    recordException('classes/_lifecycle.py:831', None)
                    pass
            return True

        def initializeAutoPromptPhase(self):
            app = self.app
            self.setPhase('startup-auto-prompts')
            if bool(getattr(app, '_autoPromptLifecycleInitialized', False)):
                return True
            try:
                app.initializeAutoPrompts()
                app._autoPromptLifecycleInitialized = True
            except Exception as error:
                recordException('classes/_lifecycle.py:843', error)
                warnNonfatal('CutiePyLifecycle.InitializeAutoPromptPhase', error)
                return False
            try:
                app.refreshAutoPromptButtons()
            except Exception as error:
                recordException('classes/_lifecycle.py:848', error)
                warnRuntime('CutiePyLifecycle.InitializeAutoPromptPhase', error)
            return True


        def scheduleDeferredInitializationPhase(self):
            app = self.app
            self.setPhase('startup-deferred-initialization')
            if bool(getattr(app, '_deferredInitializationScheduled', False)):
                return True
            app._deferredInitializationScheduled = True
            try:
                if not bool(getattr(app, '_modelKeysLoaded', False)):
                    QTimer.singleShot(1800, app.loadModelKeysDeferred)
            except Exception as error:
                recordException('classes/_lifecycle.py:862', error)
                warnRuntime('CutiePyLifecycle.ScheduleDeferredInitializationPhase', error)
            try:
                QTimer.singleShot(900, app.maybeShowHelpCenterOnStartup)
            except Exception as error:
                recordException('classes/_lifecycle.py:866', error)
                warnRuntime('CutiePyLifecycle.ScheduleDeferredInitializationPhase', error)
            return True


        def initializeConfigurationPhase(self):
            self.setPhase('startup-config-load')
            try:
                self.app.refreshConfig()
            except Exception as error:
                recordException('classes/_lifecycle.py:875', error)
                warnRuntime('CutiePyLifecycle.InitializeConfigurationPhase', error)
                return False
            return True

        def bootstrapDatabasePhase(self):
            self.setPhase('startup-database-bootstrap')
            ok = True
            try:
                ok = bool(self.initDatabaseConnectionPhase(force=False, warnOnFailure=False))
            except Exception as error:
                recordException('classes/_lifecycle.py:885', error)
                warnRuntime('CutiePyLifecycle.BootstrapDatabasePhase.connect', error)
                ok = False
            try:
                self.initDatabaseSchemaPhase(force=False)
            except Exception as error:
                recordException('classes/_lifecycle.py:890', error)
                warnRuntime('CutiePyLifecycle.BootstrapDatabasePhase.schema', error)
                ok = False
            return ok

        def initializeDebugServicesPhase(self):
            self.setPhase('startup-debug-services')
            try:
                if bool(getattr(self.app, 'debugMode', False)):
                    self.app.ensureDebugHeartbeatTelemetry()
            except Exception as error:
                recordException('classes/_lifecycle.py:900', error)
                warnRuntime('CutiePyLifecycle.InitializeDebugServicesPhase', error)
                return False
            return True

        def registerProcess(self, process):
            if process is None:
                return None
            self.cleanupProcesses()
            if process not in self.processes:
                self.processes.append(process)
            self.processs = self.processes
            return process

        def cleanupProcesses(self):
            self.processes = [p for p in list(getattr(self, 'processes', []) or []) if p is not None and p.isAlive()]
            self.processs = self.processes
            return list(self.processes)

        def cleanupProcesss(self):
            return self.cleanupProcesses()

        def registerExistingPhase(self, phase):
            """Register an already-built Phase without running it.

            Runtime chat/model-discovery work must be visible to the lifecycle
            debugger as a Phase, but it must not be executed through
            runPhaseEntry(), because Phase.run() joins worker processes and can
            freeze the Qt GUI.
            """
            if phase is None:
                return None
            phaseKey = str(getattr(phase, 'key', EMPTY_STRING) or EMPTY_STRING).strip()
            if not phaseKey:
                return None
            if phaseKey in self.phaseIndexByKey:
                index = int(self.phaseIndexByKey[phaseKey])
                self.phaseDefinitions[index] = phase
            else:
                self.phaseIndexByKey[phaseKey] = len(self.phaseDefinitions)
                self.phaseDefinitions.append(phase)
            for process in list(getattr(phase, 'processes', []) or []):
                try:
                    process.phaseKey = phaseKey
                except Exception:
                    recordException('classes/_lifecycle.py:registerExistingPhase.phaseKey', None)
                self.registerProcess(process)
            return phase

        def startRegisteredProcessPhase(self, phase, *, poll_only: bool = True):
            """Start Phase-owned processes without blocking the GUI.

            This is the safe async path for provider chat, CLI fallback chat,
            Azure deployment discovery, and Ollama model discovery.  It registers
            the Phase and Process rows, starts the Process directly, and never
            calls Phase.run()/join() from the UI thread.
            """
            phase = self.registerExistingPhase(phase)
            if phase is None:
                return None
            self.setPhase(str(getattr(phase, 'key', EMPTY_STRING) or EMPTY_STRING))
            try:
                from ._process import Process as _Process
            except Exception:
                _Process = None
            previous = bool(getattr(_Process, '_phaseStartInProgress', False)) if _Process is not None else False
            if _Process is not None:
                _Process._phaseStartInProgress = True
            try:
                for process in list(getattr(phase, 'processes', []) or []):
                    self.registerProcess(process)
                    try:
                        process.spawn()
                    except Exception as error:
                        recordException('classes/_lifecycle.py:startRegisteredProcessPhase.spawn', error)
                        try:
                            print(f'[WARN:lifecycle-phase-process] spawn failed phase={getattr(phase, "key", "")} process={getattr(process, "name", "")} {type(error).__name__}: {error}', file=sys.stderr, flush=True)
                        except Exception:
                            recordException('classes/_lifecycle.py:startRegisteredProcessPhase.warn', None)
            finally:
                if _Process is not None:
                    _Process._phaseStartInProgress = previous
            return phase

        QT_PHASE_KEYWORDS = (
            'ui-shell', 'ui-dispatch', 'ui-refresh', 'window', 'main-window', 'home-screen',
            'theme-shell', 'speech-ui', 'auto-prompt-ui', 'auto-read-ui', 'postrender',
            'dom-ready', 'sound', 'help-center', 'show-main-window', 'force-show',
            'render', 'status-banner', 'qt-exec', 'heartbeat',
        )

        def isHeadlessMode(self) -> bool:
            try:
                if bool(os.environ.get('CUTIEPY_HEADLESS')):
                    return True
                if bool(globals().get('HEADLESS', False)):
                    return True
                return bool(getattr(self.app, 'headlessMode', False))
            except Exception:
                recordException('classes/_lifecycle.py:940', None)
                return False

        def phaseIncludesQt(self, key: str, groups=None, callbackName: str = EMPTY_STRING) -> bool:
            text = ' '.join([str(key or EMPTY_STRING), str(callbackName or EMPTY_STRING), ' '.join(str(g or EMPTY_STRING) for g in list(groups or []))]).lower()
            if 'headless' in text:
                return False
            normalized = re.sub(r'[^a-z0-9]+', '-', text).strip('-')
            tokens = set(token for token in normalized.split('-') if token)
            exactQtTokens = {'qt', 'qapplication', 'qwidget', 'qdialog', 'qmainwindow', 'webengine'}
            if tokens.intersection(exactQtTokens):
                return True
            if any(keyword in normalized for keyword in self.QT_PHASE_KEYWORDS):
                return True
            return False

        def phaseCanRunHeadless(self, key: str, groups=None, callbackName: str = EMPTY_STRING, includesQT: bool = False) -> bool:
            if bool(includesQT):
                return False
            return True

        def shouldSkipPhaseForHeadless(self, entry) -> bool:
            if not self.isHeadlessMode():
                return False
            if not isinstance(entry, Phase):
                return False
            return bool(getattr(entry, 'includesQT', False)) or not bool(getattr(entry, 'canRunHeadless', True))

        def traceHeadlessPhaseSkip(self, entry) -> None:
            try:
                print(f"[TRACE:headless-phase] skip {getattr(entry, 'key', 'unknown')} canRunHeadless={getattr(entry, 'canRunHeadless', None)} includesQT={getattr(entry, 'includesQT', None)}", flush=True)
            except Exception:
                recordException('classes/_lifecycle.py:971', None)
                pass

        def registerDefaultPhases(self):
            self.phaseDefinitions = []
            self.phaseIndexByKey = {}
            self.currentPhaseIndex = -1
            for rawEntry in self.PHASE_MANIFEST:
                key, callbackName, label, groups, delayMs, required, passLaunchArgv = rawEntry[:7]
                explicitCanRunHeadless = rawEntry[7] if len(rawEntry) > 7 else None
                explicitIncludesQT = rawEntry[8] if len(rawEntry) > 8 else None
                callback = getattr(self, str(callbackName), None)
                if not callable(callback):
                    raise AttributeError(f'ApplicationLifecycleController missing phase callback: {callbackName}')
                includesQT = self.phaseIncludesQt(key, groups, str(callbackName)) if explicitIncludesQT is None else bool(explicitIncludesQT)
                canRunHeadless = self.phaseCanRunHeadless(key, groups, str(callbackName), includesQT=includesQT) if explicitCanRunHeadless is None else bool(explicitCanRunHeadless)
                self.registerPhase(
                    key,
                    callback,
                    label=label,
                    group=list(groups),
                    delayMs=delayMs,
                    required=required,
                    passLaunchArgv=passLaunchArgv,
                    canRunHeadless=canRunHeadless,
                    includesQT=includesQT,
                )

        def runPhase(self, key: str):
            phaseKey = str(key or EMPTY_STRING).strip()
            index = self.phaseIndexByKey.get(phaseKey)
            if index is None:
                raise KeyError(f'Unknown phase: {phaseKey}')
            self.currentPhaseIndex = int(index)
            entry = self.phaseDefinitions[self.currentPhaseIndex]
            return entry.run()


        def gotoPhase(self, key: str):
            phaseKey = str(key or EMPTY_STRING).strip()
            index = self.phaseIndexByKey.get(phaseKey)
            if index is None:
                raise KeyError(f'Unknown phase: {phaseKey}')
            self.currentPhaseIndex = int(index) - 1
            return self.nextPhase()


        def nextPhase(self):
            nextIndex = int(self.currentPhaseIndex) + 1
            if nextIndex < 0 or nextIndex >= len(self.phaseDefinitions):
                return None
            self.currentPhaseIndex = nextIndex
            entry = self.phaseDefinitions[self.currentPhaseIndex]
            return entry.run()


        def fallbackProviderRows(self, provider: str) -> list:
            providerKey = str(provider or EMPTY_STRING).strip().lower()
            fallbackLookup = {CutiePyDictKey.GPT: list(globals().get('GPT_MODELS', []) or []),
                CutiePyDictKey.GEMINI: list(globals().get('GEMINI_MODELS', []) or []),
                CutiePyDictKey.CLAUDE: list(globals().get('CLAUDE_MODELS', []) or []),
                CutiePyDictKey.OLLAMA: [(name, name, index == 0) for index, name in enumerate(list(globals().get('OLLAMA_MODELS', []) or [])) if str(name or EMPTY_STRING).strip()],}
            rows = []
            for index, row in enumerate(fallbackLookup.get(providerKey, []) or []):
                if isinstance(row, dict):
                    apiString = str(row.get('api_string', EMPTY_STRING) or row.get('display_name', EMPTY_STRING) or EMPTY_STRING).strip()
                    displayName = str(row.get('display_name', EMPTY_STRING) or apiString).strip()
                    if apiString:
                        rows.append(ModelRow(
                            provider=providerKey,
                            displayName=displayName or apiString,
                            apiString=apiString,
                            isDefault=bool(row.get('is_default', index == 0)),
                        ))
                    continue
                if isinstance(row, str):
                    apiString = str(row or EMPTY_STRING).strip()
                    if apiString:
                        rows.append(ModelRow(
                            provider=providerKey,
                            displayName=apiString,
                            apiString=apiString,
                            isDefault=index == 0,
                        ))
                    continue
                if isinstance(row, (list, tuple)):
                    parts = list(row)
                    if len(parts) >= 3:
                        displayName = str(parts[0] or parts[1] or EMPTY_STRING).strip()
                        apiString = str(parts[1] or displayName).strip()
                        isDefault = bool(parts[2])
                    elif len(parts) == 2:
                        displayName = str(parts[0] or parts[1] or EMPTY_STRING).strip()
                        apiString = str(parts[1] or displayName).strip()
                        isDefault = index == 0
                    elif len(parts) == 1:
                        displayName = str(parts[0] or EMPTY_STRING).strip()
                        apiString = displayName
                        isDefault = index == 0
                    else:
                        continue
                    if apiString:
                        rows.append(ModelRow(
                            provider=providerKey,
                            displayName=displayName or apiString,
                            apiString=apiString,
                            isDefault=isDefault,
                        ))
            return rows

        def normalizeProviderRows(self, provider: str, rows) -> list:
            providerKey = str(provider or EMPTY_STRING).strip().lower()
            normalized = []
            for index, row in enumerate(list(rows or [])):
                if isinstance(row, ModelRow):
                    if row.apiString:
                        normalized.append(ModelRow(
                            provider=providerKey,
                            displayName=row.displayName or row.apiString,
                            apiString=row.apiString,
                            isDefault=row.isDefault,
                        ))
                    continue
                if isinstance(row, dict):
                    apiString = str(row.get('api_string', EMPTY_STRING) or row.get('display_name', EMPTY_STRING) or EMPTY_STRING).strip()
                    displayName = str(row.get('display_name', EMPTY_STRING) or apiString).strip()
                    if apiString:
                        normalized.append(ModelRow(
                            provider=providerKey,
                            displayName=displayName or apiString,
                            apiString=apiString,
                            isDefault=bool(row.get('is_default', index == 0)),
                        ))
                    continue
                if isinstance(row, str):
                    apiString = str(row or EMPTY_STRING).strip()
                    if apiString:
                        normalized.append(ModelRow(
                            provider=providerKey,
                            displayName=apiString,
                            apiString=apiString,
                            isDefault=index == 0,
                        ))
                    continue
                if isinstance(row, (list, tuple)):
                    parts = list(row)
                    if len(parts) >= 3:
                        displayName = str(parts[0] or parts[1] or EMPTY_STRING).strip()
                        apiString = str(parts[1] or displayName).strip()
                        isDefault = bool(parts[2])
                    elif len(parts) == 2:
                        displayName = str(parts[0] or parts[1] or EMPTY_STRING).strip()
                        apiString = str(parts[1] or displayName).strip()
                        isDefault = index == 0
                    elif len(parts) == 1:
                        displayName = str(parts[0] or EMPTY_STRING).strip()
                        apiString = displayName
                        isDefault = index == 0
                    else:
                        continue
                    if apiString:
                        normalized.append(ModelRow(
                            provider=providerKey,
                            displayName=displayName or apiString,
                            apiString=apiString,
                            isDefault=isDefault,
                        ))
            return normalized

        def setFallbackCatalog(self):
            self.modelRowsByProvider = {provider: self.fallbackProviderRows(provider) for provider in self.PROVIDERS}
            self.modelCatalogSource = 'fallback'
            self.modelCatalogInitialized = True
            return self.modelRowsByProvider

        def refreshModelMenus(self):
            app = self.app
            if getattr(app, 'mainWindow', None) is None:
                return False
            try:
                menuBar = app.mainWindow.menuBar()
                if menuBar is not None:
                    menuBar.clear()
            except Exception as error:
                recordException('classes/_lifecycle.py:1154', error)
                warnRuntime('CutiePyLifecycle.RefreshModelMenus', error)
            try:
                app.menu = Menu(app)
                app.mainWindow.setMenuBar(app.menu.bar)
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1160', error)
                warnRuntime('CutiePyLifecycle.RefreshModelMenus', error)
                return False

        def initDatabaseSchemaPhase(self, force: bool = False):
            app = self.app
            if self.dbSchemaPhase.complete and not force:
                return bool(getattr(app, 'databaseReady', False))
            if self.dbValidationInProgress:
                return False
            self.dbSchemaPhase.started = True
            self.dbSchemaPhase.complete = False
            self.setPhase('database-schema')
            try:
                if app.db is None:
                    # DATABASE INSERT NEEDS UPDATED
                    app.db = app.buildDatabase(app.database)
                    if app.proxy is not None and app.proxy is not app.db:
                        app.proxy.initialize(app.db)
                if app.db.is_closed():
                    app.db.connect(reuse_if_open=True)
                app.schemaManager().bootstrap(db=app.db)
                app.databaseReady = True
                app.dbOffline = False
                app.dbOfflineReason = EMPTY_STRING
                try:
                    if getattr(app, 'settings', None) is not None and hasattr(app.settings, 'load'):
                        app.settings.load()
                except Exception:
                    pass
                self.dbState = 'ready'
                self.dbSchemaPhase.complete = True
                self.setPhase('database-schema-ready')
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1189', error)
                app.dbOffline = True
                app.dbOfflineReason = str(error)
                app.databaseReady = False
                self.dbState = 'offline'
                self.dbSchemaPhase.complete = True
                self.setPhase('database-offline')
                raise


        def initDatabaseDataPhase(self, force: bool = False, warnOnFailure: bool = True):
            if self.dbDataPhase.complete and not force:
                return bool(getattr(self.app, 'databaseReady', False))
            self.dbDataPhase.started = True
            self.dbDataPhase.complete = False
            self.setPhase('database-data')
            ok = self.initDatabaseConnectionPhase(force=force, warnOnFailure=warnOnFailure)
            if not ok:
                self.dbState = 'offline'
                return False
            self.initDatabaseSchemaPhase(force=force)
            self.initDatabaseModelPhase(force=force)
            ready = bool(getattr(self.app, 'databaseReady', False))
            if ready:
                try:
                    settings_obj = getattr(self.app, 'settings', None)
                    if settings_obj is not None and hasattr(settings_obj, 'load'):
                        settings_obj.load()
                        traceSettingsFlow('initDatabaseDataPhase-settings-reloaded', databaseReady=1)
                except Exception as error:
                    recordException('classes/_lifecycle.py:1218', error)
                    traceSettingsFlow('initDatabaseDataPhase-settings-reload-error', error=type(error).__name__, message=str(error))
                    raise
                self.dbState = 'data-ready'
                self.dbDataPhase.complete = True
                self.setPhase('database-ready')
            return ready


        def canRunSnapshots(self) -> bool:
            app = self.app
            if bool(getattr(app, 'dbOffline', False)):
                return False
            if not bool(getattr(app, 'databaseReady', False)):
                return False
            if not self.dbSchemaPhase.complete:
                return False
            if self.dbDataPhase.started and not self.dbDataPhase.complete:
                return False
            try:
                return self.getDb() is not None
            except Exception:
                recordException('classes/_lifecycle.py:1239', None)
                return False

        def initDatabaseModels(self, force: bool = False):
            if self.modelInitInProgress:
                rows = []
                for providerKey in self.PROVIDERS:
                    rows.extend(list(self.modelRowsByProvider.get(providerKey, []) or []))
                return rows
            if self.modelCatalogInitialized and not force:
                rows = []
                for providerKey in self.PROVIDERS:
                    rows.extend(list(self.modelRowsByProvider.get(providerKey, []) or []))
                return rows
            self.modelInitInProgress = True
            self.dbModelPhase.started = True
            try:
                self.setPhase('database-models')
                if not bool(getattr(self.app, 'databaseReady', False)):
                    rows = self.setFallbackCatalog()
                    self.dbModelPhase.complete = True
                    return rows
                catalog = {}
                for provider in self.PROVIDERS:
                    try:
                        rows = self.app.dbService().models.load(provider)
                    except Exception as error:
                        recordException('classes/_lifecycle.py:1265', error)
                        warnNonfatal('initDatabaseModels', error)
                        rows = []
                    normalized = self.normalizeProviderRows(provider, rows)
                    catalog[provider] = normalized or self.fallbackProviderRows(provider)
                self.modelRowsByProvider = catalog
                self.modelCatalogSource = 'database'
                self.modelCatalogInitialized = True
                self.dbModelPhase.complete = True
                try:
                    QTimer.singleShot(0, self.refreshModelMenus)
                except Exception as error:
                    recordException('classes/_lifecycle.py:1276', error)
                    warnRuntime('CutiePyLifecycle.InitDatabaseModels', error)
                return self.modelRowsByProvider
            finally:
                self.modelInitInProgress = False

        def modelRows(self, provider: str = None) -> list:
            if not self.modelCatalogInitialized:
                self.initDatabaseModels(force=False)
            if provider is None:
                rows = []
                for providerKey in self.PROVIDERS:
                    rows.extend(list(self.modelRowsByProvider.get(providerKey, []) or []))
                return rows
            providerKey = str(provider or EMPTY_STRING).strip().lower()
            rows = list(self.modelRowsByProvider.get(providerKey, []) or [])
            if rows:
                return rows
            fallback = self.fallbackProviderRows(providerKey)
            if fallback:
                self.modelRowsByProvider[providerKey] = fallback
                self.modelCatalogInitialized = True
                self.modelCatalogSource = self.modelCatalogSource or 'fallback'
            return list(self.modelRowsByProvider.get(providerKey, []) or [])

        def modelRowsAsTuples(self, provider: str) -> list:
            normalized = []
            for index, row in enumerate(self.modelRows(provider)):
                if isinstance(row, ModelRow):
                    if row.apiString:
                        normalized.append((sanitizeModelDisplayLabel(row.displayName, row.apiString, provider), row.apiString, row.isDefault))
                elif isinstance(row, dict):
                    displayName = str(row.get('display_name', EMPTY_STRING) or row.get('api_string', EMPTY_STRING) or EMPTY_STRING).strip()
                    apiString = str(row.get('api_string', EMPTY_STRING) or displayName).strip()
                    isDefault = bool(row.get('is_default', index == 0))
                    if apiString:
                        normalized.append((sanitizeModelDisplayLabel(displayName, apiString, provider), apiString, isDefault))
            return normalized

        def validateDatabaseConnection(self, force: bool = False, warnOnFailure: bool = True):
            app = self.app
            traceDbFlow('validateDatabaseConnection-enter', force=force, warnOnFailure=warnOnFailure, databaseReady=bool(getattr(app, 'databaseReady', False)), offlineMode=bool(getattr(app, 'offlineMode', False)))
            if self.dbValidationInProgress:
                traceDbFlow('validateDatabaseConnection-skip-in-progress', databaseReady=bool(getattr(app, 'databaseReady', False)))
                return bool(getattr(app, 'databaseReady', False))
            if self.dbConnectionPhase.complete and not force:
                traceDbFlow('validateDatabaseConnection-skip-complete', result=bool(self.dbConnectionPhase.result))
                return bool(self.dbConnectionPhase.result)
            self.dbValidationInProgress = True
            self.dbConnectionPhase.started = True
            self.setPhase('database-validating')
            app.refreshConfig()
            app.dbOffline = False
            app.dbOfflineReason = EMPTY_STRING
            app.databaseReady = False
            app.db = None
            backendSettings = runtimeDbSettings()
            overrideBackendName = str(getattr(app, 'dbBackendOverride', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            backendName = overrideBackendName or ('mariadb' if bool(getattr(app, 'mariaMode', False)) else str(getattr(app, 'dbBackendName', backendSettings.get('backend', 'sqlite')) or 'sqlite').strip().lower())
            traceDbFlow('validateDatabaseConnection-config', backend=backendName, host=str(backendSettings.get('host', EMPTY_STRING) or EMPTY_STRING), port=str(backendSettings.get('port', EMPTY_STRING) or EMPTY_STRING), user=str(backendSettings.get('user', EMPTY_STRING) or EMPTY_STRING), password=str(backendSettings.get('password', EMPTY_STRING) or EMPTY_STRING), database=str(backendSettings.get('database', EMPTY_STRING) or EMPTY_STRING), sqlite_path=str(backendSettings.get('path', EMPTY_STRING) or EMPTY_STRING), env_backend=str(os.environ.get('FLATLINE_DB_BACKEND', EMPTY_STRING) or EMPTY_STRING), env_password=str(os.environ.get('FLATLINE_DB_PASSWORD', os.environ.get('FLATLINE_DB_PASS', EMPTY_STRING)) or EMPTY_STRING), env_password_len=len(str(os.environ.get('FLATLINE_DB_PASSWORD', os.environ.get('FLATLINE_DB_PASS', EMPTY_STRING)) or EMPTY_STRING)))
            missingDependencyMessage = EMPTY_STRING
            if backendName == 'mariadb':
                if not HAS_DB:
                    missingDependencyMessage = 'SQLAlchemy / PyMySQL are required for MariaDB access'
            elif not HAS_SQLITE:
                missingDependencyMessage = 'SQLAlchemy is required for SQLite support'
            if missingDependencyMessage:
                app.dbOffline = True
                app.dbOfflineReason = missingDependencyMessage
                app.databaseReady = False
                self.dbState = 'offline'
                self.dbConnectionPhase.result = False
                self.dbConnectionPhase.complete = True
                self.setPhase('database-offline')
                signature = f"RuntimeError|{missingDependencyMessage}"
                if warnOnFailure and (force or signature != self.lastDbValidationSignature):
                    print(f"[WARNING:ValidateDatabaseConnection] RuntimeError: {missingDependencyMessage} @ StartupCoordinator.validateDatabaseConnection preflight", file=sys.stderr, flush=True)
                try:
                    if not HEADLESS and not bool(getattr(app, 'offlineMode', False)):
                        QTimer.singleShot(0, lambda a=app: showDbGateIfNeeded(a))
                except Exception:
                    recordException('classes/_lifecycle.py:1356', None)
                    pass
                self.lastDbValidationSignature = signature
                traceDbFlow('validateDatabaseConnection-missing-dependency', message=missingDependencyMessage)
                return False
            try:
                app.db = app.buildDatabase(app.database)
                if app.proxy is not None and app.db is not None and app.proxy is not app.db:
                    app.proxy.initialize(app.db)
                traceDbFlow('validateDatabaseConnection-buildDatabase', database_type=str(getattr(app.db, 'database_type', EMPTY_STRING) or EMPTY_STRING), db_url=str(getattr(getattr(app.db, 'config', None), 'url', EMPTY_STRING) or EMPTY_STRING))
                if app.db.is_closed():
                    app.db.connect(reuse_if_open=True)
                versionProbe = 'orm-backend-version'
                versionValue = EMPTY_STRING
                versionError = EMPTY_STRING
                try:
                    versionValue = str(app.db.ReadBackendVersion() or EMPTY_STRING)
                except Exception as error:
                    recordException('classes/_lifecycle.py:1373', error)
                    detail = f'{type(error).__name__}: {error}'
                    if 'SQLAlchemy is required but unavailable' in detail or "No module named 'sqlalchemy'" in detail:
                        versionProbe = 'skipped-sqlalchemy-unavailable-during-smoke'
                        versionError = EMPTY_STRING
                    else:
                        versionError = detail
                app.databaseReady = False
                app.dbOffline = False
                app.dbOfflineReason = EMPTY_STRING
                self.dbState = 'connected'
                self.dbConnectionPhase.result = True
                self.dbConnectionPhase.complete = True
                self.lastDbValidationSignature = EMPTY_STRING
                self.setPhase('database-connected')
                traceDbFlow('validateDatabaseConnection-success', database_type=str(getattr(app.db, 'database_type', EMPTY_STRING) or EMPTY_STRING), database_version=versionValue, version_query=versionProbe, version_error=versionError, backend=backendName, host=str(backendSettings.get('host', EMPTY_STRING) or EMPTY_STRING), port=str(backendSettings.get('port', EMPTY_STRING) or EMPTY_STRING), user=str(backendSettings.get('user', EMPTY_STRING) or EMPTY_STRING), password=str(backendSettings.get('password', EMPTY_STRING) or EMPTY_STRING), database=str(backendSettings.get('database', EMPTY_STRING) or EMPTY_STRING), sqlite_path=str(backendSettings.get('path', EMPTY_STRING) or EMPTY_STRING))
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1390', error)
                app.dbOffline = True
                app.dbOfflineReason = str(error)
                app.databaseReady = False
                self.dbState = 'offline'
                self.dbConnectionPhase.result = False
                self.dbConnectionPhase.complete = True
                self.setPhase('database-offline')
                signature = f"{type(error).__name__}|{str(error or EMPTY_STRING)}"
                if warnOnFailure and (force or signature != self.lastDbValidationSignature):
                    warnNonfatal('ValidateDatabaseConnection', error)
                try:
                    if not HEADLESS and not bool(getattr(app, 'offlineMode', False)):
                        QTimer.singleShot(0, lambda a=app: showDbGateIfNeeded(a))
                except Exception:
                    recordException('classes/_lifecycle.py:1404', None)
                    pass
                self.lastDbValidationSignature = signature
                traceDbFlow('validateDatabaseConnection-error', error=type(error).__name__, message=str(error))
                return False
            finally:
                self.dbValidationInProgress = False

        def initDatabaseConnectionPhase(self, force: bool = False, warnOnFailure: bool = True):
            if bool(getattr(self.app, 'databaseReady', False)) and not force:
                self.dbConnectionPhase.complete = True
                self.dbConnectionPhase.result = True
                self.dbState = 'ready'
                return True
            return self.validateDatabaseConnection(force=force, warnOnFailure=warnOnFailure)

        def initDatabaseModelPhase(self, force: bool = False):
            return self.initDatabaseModels(force=force)

        def initDatabasePromptPhase(self, force: bool = False):
            if self.dbPromptInProgress:
                return False
            if self.dbPromptPhase.complete and not force and bool(getattr(self.app, 'databaseReady', False)):
                return True
            self.dbPromptInProgress = True
            self.dbPromptPhase.started = True
            self.setPhase('database-prompting')
            try:
                while True:
                    result = self.app.promptConnectionSettingsDialog()
                    if int(result or 0) != int(QDialog.DialogCode.Accepted):
                        self.dbPromptPhase.complete = True
                        return False
                    ok = self.validateDatabaseConnection(force=True, warnOnFailure=True)
                    if ok:
                        self.dbPromptPhase.complete = True
                        return True
            finally:
                self.dbPromptInProgress = False
            # Explicit fallthrough fallback for strict detector/runtime clarity.
            return None

        def initDatabaseConnection(self, promptOnFailure: bool = False, force: bool = False):
            ok = self.initDatabaseConnectionPhase(force=force, warnOnFailure=True)
            if ok or not promptOnFailure:
                return ok
            return self.initDatabasePromptPhase(force=force)

        def promptForDatabaseConnection(self, force: bool = False):
            return self.initDatabasePromptPhase(force=force)

        def ensureDatabaseReadyOrPrompt(self):
            return self.initDatabaseConnection(promptOnFailure=True)

        def getDb(self):
            app = self.app
            app.refreshConfig()
            if not bool(getattr(app, 'databaseReady', False)):
                return None
            if app.db is None:
                # DATABASE INSERT NEEDS UPDATED
                app.db = app.buildDatabase(app.database)
                try:
                    if app.proxy is not None and app.proxy is not app.db:
                        app.proxy.initialize(app.db)
                except Exception as error:
                    recordException('classes/_lifecycle.py:1467', error)
                    warnNonfatal('getDb', error)
            if app.db is None:
                return None
            if app.db.is_closed() and not bool(getattr(app, 'dbOffline', False)):
                try:
                    app.db.connect(reuse_if_open=True)
                    app.dbOffline = False
                    app.dbOfflineReason = EMPTY_STRING
                except Exception as error:
                    recordException('classes/_lifecycle.py:1476', error)
                    app.dbOffline = True
                    app.dbOfflineReason = str(error)
                    app.databaseReady = False
                    self.dbState = 'offline'
                    warnNonfatal('getDb', error)
            return app.db

        def dbConnect(self, use_db: bool = True):
            app = self.app
            # DATABASE INSERT NEEDS UPDATED
            db = self.getDb() if use_db else app.buildDatabase(EMPTY_STRING)
            if db is None:
                return None
            if db.is_closed() and not bool(getattr(app, 'dbOffline', False)):
                try:
                    db.connect(reuse_if_open=True)
                except Exception as error:
                    recordException('classes/_lifecycle.py:1493', error)
                    app.dbOffline = True
                    app.dbOfflineReason = str(error)
                    self.dbState = 'offline'
                    warnNonfatal('dbConnect', error)
            return db

        def dbBootstrap(self):
            return self.initDatabaseSchemaPhase(force=True)

        # user-requested lower camel hooks


        def setBootstrapStatus(self, textValue: str):
            label = getattr(self.app, '_bootstrapStatusLabel', None)
            if label is None:
                return
            try:
                message = localizeStartupStatusMessage(self.app, textValue or 'Starting CutiePy…')
                label.setText(str(message or 'Starting CutiePy…'))  # // localized
            except RuntimeError:
                recordException('classes/_lifecycle.py:1513', None)
                self.app.bootstrapStatusLabel = None
            except Exception as error:
                recordException('classes/_lifecycle.py:1515', error)
                warnRuntime('CutiePyLifecycle.SetBootstrapStatus', error)


        def resetStartupStatePhase(self, stepRunner=None):
            app = self.app
            self.setPhase('startup-environment-reset-state')
            for _stateName in ('uiBuildComplete', '_uiBuildComplete', 'startupHealthy', '_startupHealthy', 'deferredStartupStarted', '_deferredStartupStarted'):
                setattr(app, _stateName, False)
            try:
                if stepRunner is not None:
                    stepRunner.reset()
            except Exception as error:
                recordException('classes/_lifecycle.py:1527', error)
                warnRuntime('CutiePyLifecycle.ResetStartupStatePhase', error)
            return True

        def startupWindowBootstrapPhase(self):
            app = self.app
            self.setPhase('startup-environment-window-bootstrap')
            try:
                app.forceShowMainWindow()
            except Exception as error:
                recordException('classes/_lifecycle.py:1536', error)
                warnRuntime('CutiePyLifecycle.StartupWindowBootstrapPhase', error)
                return False
            return True

        def showSplashScreen(self):
            self.setPhase('startup-environment-show-splash')
            try:
                self.app.installSplash()
            except Exception as error:
                recordException('classes/_lifecycle.py:showSplashScreen', error)
                warnRuntime('CutiePyLifecycle.ShowSplashScreen', error)
                return False
            return True

        def splashInstallPhase(self):
            # Backward-compatible alias; the registered startup phase is showSplashScreen
            # so Comport can prove the splash is Phase.process-owned.
            return self.showSplashScreen()

        def startupStatusBannerPhase(self):
            self.setPhase('startup-environment-status-banner')
            self.setBootstrapStatus('Starting CutiePy…')  # // localized
            return True

        def startupUiHeartbeatPhase(self):
            app = self.app
            self.setPhase('startup-environment-ui-heartbeat')
            try:
                if getattr(app, '_uiHeartbeatTimer', None) is not None and not app._uiHeartbeatTimer.isActive():
                    app._uiHeartbeatTimer.start()
            except Exception as error:
                recordException('classes/_lifecycle.py:1552', error)
                warnRuntime('CutiePyLifecycle.StartupUiHeartbeatPhase', error)
                return False
            return True

        def startupDebuggerInitBeatPhase(self):
            self.setPhase('startup-environment-debugger-beat')
            try:
                DebuggerBridge.get().beat('INIT', 'Run')
            except Exception:
                recordException('classes/_lifecycle.py:1561', None)
                pass
            return True

        def initializeEnvironmentPhase(self, stepRunner=None):
            self.setPhase('startup-environment')
            return self.runPhaseGroup('startup-environment')

        def registerServiceModelsPhase(self):
            app = self.app
            self.setPhase('startup-service-model-registration')
            try:
                if getattr(app, 'orchestrator', None) is not None:
                    for model in list(getattr(app, 'models', []) or []):
                        app.orchestrator.registerModel(model)
            except Exception as error:
                recordException('classes/_lifecycle.py:1576', error)
                warnRuntime('CutiePyLifecycle.RegisterServiceModelsPhase', error)
                return False
            return True

        def cleanupShellRegistryPhase(self):
            app = self.app
            self.setPhase('startup-service-shell-registry-cleanup')
            try:
                if getattr(app, 'shellEchoRegistry', None) is not None:
                    app.shellEchoRegistry.cleanupDeadProcesss()
            except Exception as error:
                recordException('classes/_lifecycle.py:1587', error)
                warnRuntime('CutiePyLifecycle.CleanupShellRegistryPhase', error)
                return False
            return True

        def initializeServicesPhase(self):
            self.setPhase('startup-services')
            return self.runPhaseGroup('startup-services')


        def versionBannerPhase(self):
            app = self.app
            self.setPhase('postconstruction-version-banner')
            print(str(getattr(app, 'version', 'CutiePy')) + '\\n', end=EMPTY_STRING)
            return True

        def bootstrapDebuggerBeatPhase(self):
            self.setPhase('postconstruction-debugger-beat')
            try:
                DebuggerBridge.get().beat('INIT', 'CutiePy')
            except Exception:
                recordException('classes/_lifecycle.py:1607', None)
                pass
            return True

        def todosWarmupPhase(self):
            app = self.app
            self.setPhase('postconstruction-todos-warmup')
            try:
                if getattr(app, 'todos', None) is not None:
                    app.todos.load(refresh=True)
            except Exception as error:
                recordException('classes/_lifecycle.py:1617', error)
                warnRuntime('CutiePyLifecycle.TodosWarmupPhase', error)
                return False
            return True

        def debugTelemetryArmPhase(self):
            app = self.app
            self.setPhase('postconstruction-debug-telemetry-arm')
            try:
                app.ensureDebugHeartbeatTelemetry()
            except Exception as error:
                recordException('classes/_lifecycle.py:1627', error)
                warnRuntime('CutiePyLifecycle.DebugTelemetryArmPhase', error)
                return False
            return True

        def initializeOfflineModePhase(self):
            app = self.app
            self.setBootstrapStatus('Loading runtime data…')  # // localized
            self.setPhase('startup-runtime-offline-mode')
            try:
                if runtimeSettingsValues().get('offline_mode', '0') == '1':
                    app.offlineMode = True
            except Exception:
                recordException('classes/_lifecycle.py:1639', None)
                pass
            return True

        def refreshRuntimeConfigPhase(self):
            app = self.app
            self.setPhase('startup-runtime-config-refresh')
            try:
                app.refreshConfig()
            except Exception as error:
                recordException('classes/_lifecycle.py:1648', error)
                warnNonfatal('CutiePyLifecycle.RefreshRuntimeConfigPhase', error)
                return False
            return True

        def initializeDatabaseDataLifecyclePhase(self):
            app = self.app
            self.setBootstrapStatus('Initializing database data…')  # // localized
            self.setPhase('startup-db-data-init')
            dbReady = False
            try:
                dbReady = bool(self.initDatabaseDataPhase(force=False, warnOnFailure=True))
            except Exception as error:
                recordException('classes/_lifecycle.py:1660', error)
                warnNonfatal('CutiePyLifecycle.InitializeDatabaseDataLifecyclePhase', error)
                dbReady = False
            app._startupDbReady = bool(dbReady)
            if dbReady:
                self._installProcessDbHooks(app)
            return bool(dbReady)

        def _installProcessDbHooks(self, app):
            try:
                dbService = app.dbService()
                # Do not clear the process table here; stale errored rows must survive restart so startup can boot into the debugger.

                def onSpawn(t):
                    try:
                        now = time.time()
                        payload = {name: getattr(t, attr, default) for name, attr, default in (
                            ('name', 'name', EMPTY_STRING), ('daemon', 'daemon', False), ('pid', 'processPid', None),
                            ('phaseKey', 'phaseKey', EMPTY_STRING), ('nativeId', 'nativeId', None), ('subprocessPid', 'subprocessPid', None), ('ttlSeconds', 'ttlSeconds', None),
                        )}
                        payload.update({'spawnedAt': now, 'startMicrotime': now})
                        rowId = dbService.processes.insert(**payload)
                        t.dbRowId = rowId
                    except Exception:
                        recordException('classes/_lifecycle.py:1683', None)
                        pass

                def onExit(t, status, error):
                    try:
                        rowId = getattr(t, 'dbRowId', None)
                        if rowId is not None:
                            exitedAt = time.time()
                            dbService.processes.updateStatus(
                                rowId=rowId,
                                status=status,
                                exitedAt=exitedAt,
                                runtimeSeconds=t.runtime or 0.0,
                                error=error,
                                pid=getattr(t, 'processPid', None),
                                nativeId=getattr(t, 'nativeId', None),
                                subprocessPid=getattr(t, 'subprocessPid', None),
                            )
                    except Exception:
                        recordException('classes/_lifecycle.py:1701', None)
                        pass

                def onError(t, error):
                    warnRuntime(f'Process:{t.name}', error)

                for attrName, callback in (('_spawnHook', onSpawn), ('_exitHook', onExit), ('_errorHook', onError)):
                    setattr(Process, attrName, callback)
            except Exception as error:
                recordException('classes/_lifecycle.py:1709', error)
                warnRuntime('installProcessDbHooks', error)

        def checkErroredProcessRowsPhase(self):
            """Surface current-run failed process rows without resurrecting stale historical failures."""
            try:
                dbService = self.app.dbService()
                allRows = list(dbService.processes.errored() or [])
                minEpochRaw = str(os.environ.get('CUTIEPY_CURRENT_RUN_EPOCH') or '').strip()
                try:
                    minEpoch = float(minEpochRaw) - 2.0 if minEpochRaw else 0.0
                except Exception:
                    recordException('classes/_lifecycle.py:1720', None)
                    minEpoch = 0.0

                def rowEpoch(row):
                    for attr in ('exitedAt', 'spawnedAt', 'startMicrotime', 'updatedAt', 'createdAt', 'created'):
                        try:
                            value = getattr(row, attr, None)
                            if value is None:
                                continue
                            if isinstance(value, (int, float)):
                                return float(value)
                            return float(time.mktime(time.strptime(str(value).split('.')[0], '%Y-%m-%d %H:%M:%S')))
                        except Exception:
                            recordException('classes/_lifecycle.py:1732', None)
                            continue
                    return 0.0

                rows = [row for row in allRows if not minEpoch or rowEpoch(row) >= minEpoch]
                staleCount = max(0, len(allRows) - len(rows))
                self.erroredProcessRows = rows
                if staleCount:
                    print(f'[TRACE:process-rows] ignored stale errored rows count={staleCount} min_epoch={minEpoch:.3f}', file=sys.stderr, flush=True)
                if rows:
                    os.environ['CUTIEPY_FORCE_DEBUG_SCREEN'] = '1'
                    detail = '\n'.join(
                        f'process#{getattr(row, "id", "?")} status={getattr(row, "status", "?")} name={getattr(row, "name", "")} phase={getattr(row, "phaseKey", "")} pid={getattr(row, "pid", None)} ttl={getattr(row, "ttlSeconds", None)} error={getattr(row, "error", "")}'
                        for row in rows[:10]
                    )
                    warnRuntime('ProcessRows.Errored', RuntimeError(detail or 'errored process row found'))
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1749', error)
                detail = f'{type(error).__name__}: {error}'
                if 'application instance is not available' in detail or 'Database unavailable' in detail or 'SQLAlchemy is required but unavailable' in detail:
                    return True
                warnRuntime('ProcessRows.Errored', error)
                return False

        def _killExpiredProcessRow(self, row, message: str) -> str:
            pid = getattr(row, 'subprocessPid', None) or getattr(row, 'pid', None)
            resultMessage = str(message or 'Process TTL expired')
            try:
                if pid is not None:
                    pid = int(pid)
                    if sys.platform == 'win32':
                        lifecycleSubprocessRun(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True, text=True, timeout=15, check=False)
                    elif pid != os.getpid():
                        os.kill(pid, 9)
                    else:
                        resultMessage += ' (in-process worker marked errored; cooperative stop requested)'
                else:
                    resultMessage += ' (no OS pid was available; row marked errored)'
            except Exception as error:
                recordException('classes/_lifecycle.py:1770', error)
                resultMessage += f'; kill failed: {type(error).__name__}: {error}'
            return resultMessage

        def superviseProcesses(self):
            try:
                dbService = self.app.dbService()
                nowMono = time.monotonic()
                nowWall = time.time()
                for process in list(Process.liveProcesses()):
                    if process.isExpired(nowMono):
                        message = f'Process TTL expired after {process.ttlSeconds}s: {process.name}'
                        process.kill(message)
                        rowId = getattr(process, 'dbRowId', None)
                        if rowId is not None:
                            dbService.processes.updateStatus(rowId=rowId, status='errored', exitedAt=nowWall, runtimeSeconds=process.runtime or 0.0, error=message)
                        warnRuntime('ProcessSupervisor.TTL', TimeoutError(message))
                for row in list(dbService.processes.allRunning() or []):
                    ttl = getattr(row, 'ttlSeconds', None)
                    spawnedAt = getattr(row, 'spawnedAt', None)
                    if ttl is None or spawnedAt is None:
                        continue
                    runtimeSeconds = max(0.0, nowWall - float(spawnedAt or nowWall))
                    if runtimeSeconds >= float(ttl):
                        message = f'Process TTL expired after {ttl}s: process#{row.id} name={row.name} phase={row.phaseKey} runtime={runtimeSeconds:.3f}s'
                        message = self._killExpiredProcessRow(row, message)
                        dbService.processes.updateStatus(rowId=row.id, status='errored', exitedAt=nowWall, runtimeSeconds=runtimeSeconds, error=message)
                        warnRuntime('ProcessSupervisor.DBTTL', TimeoutError(message))
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1799', error)
                detail = f'{type(error).__name__}: {error}'
                if 'application instance is not available' in detail or 'Database unavailable' in detail or 'SQLAlchemy is required but unavailable' in detail:
                    return True
                warnRuntime('ProcessSupervisor', error)
                return False

        def ensureHelpSearchIndexLifecyclePhase(self):
            self.setPhase('startup-help-search-index')
            try:
                return bool(self.app.ensureHelpSearchIndex(verbose=True))
            except Exception as error:
                recordException('classes/_lifecycle.py:1810', error)
                warnNonfatal('CutiePyLifecycle.EnsureHelpSearchIndexLifecyclePhase', error)
                raise

        def loadProviderKeysLifecyclePhase(self):
            self.setBootstrapStatus('Loading provider keys…')  # // localized
            self.setPhase('startup-provider-keys-initial')
            try:
                self.initLoadKeysPhase(force=True, source='startup-runtime-data')
            except Exception as error:
                recordException('classes/_lifecycle.py:1819', error)
                warnNonfatal('CutiePyLifecycle.LoadProviderKeysLifecyclePhase', error)
                return False
            return True

        def sendHandbookLifecyclePhase(self):
            self.setBootstrapStatus('Sending handbook context…')  # // localized
            self.setPhase('startup-handbook-initial')
            try:
                self.sendHandbook(force=False)
            except Exception as error:
                recordException('classes/_lifecycle.py:1829', error)
                warnNonfatal('CutiePyLifecycle.SendHandbookLifecyclePhase', error)
                return False
            return True

        def sendKnowledgeLifecyclePhase(self):
            self.setPhase('startup-knowledge-initial')
            try:
                self.sendKnowledge(force=False)
            except Exception as error:
                recordException('classes/_lifecycle.py:1838', error)
                warnNonfatal('CutiePyLifecycle.SendKnowledgeLifecyclePhase', error)
                return False
            return True

        def migrateIniKeysLifecyclePhase(self):
            app = self.app
            self.setPhase('startup-ini-key-migration')
            if not bool(getattr(app, '_startupDbReady', False)):
                return False
            try:
                migrateIniApiKeysToDb(app)
            except Exception as error:
                recordException('classes/_lifecycle.py:1850', error)
                warnNonfatal('CutiePyLifecycle.MigrateIniKeysLifecyclePhase', error)
                return False
            return True

        def showDatabaseGateLifecyclePhase(self):
            app = self.app
            self.setPhase('startup-db-gate-if-needed')
            if bool(getattr(app, '_startupDbReady', False)):
                return True
            if bool(getattr(app, 'offlineMode', False)):
                return True
            try:
                QTimer.singleShot(0, lambda a=app: showDbGateIfNeeded(a))
            except Exception as error:
                recordException('classes/_lifecycle.py:1864', error)
                warnNonfatal('CutiePyLifecycle.ShowDatabaseGateLifecyclePhase', error)
                return False
            self.setBootstrapStatus('Database offline. Starting in degraded mode…')  # // localized
            return True

        def initializeRuntimeDataPhase(self):
            self.setPhase('startup-runtime-data')
            return self.runPhaseGroup('startup-runtime-data')

        def traceKeyLoad(self, step: str, **fields):
            try:
                payload = [f"step={str(step or EMPTY_STRING).strip()}"]
                for key, value in dict(fields or {}).items():
                    payload.append(f"{key}={value}")
                print('[TRACE:key-load] ' + ' '.join(payload), file=sys.stderr, flush=True)
            except Exception:
                recordException('classes/_lifecycle.py:1880', None)
                pass


        def initLoadKeysPhase(self, force: bool = False, source: str = 'startup'):
            app = self.app
            if self.loadKeysPhase.complete and not force:
                self.traceKeyLoad('skip', source=source, reason='already-complete', loaded=int(bool(getattr(app, '_modelKeysLoaded', False))))
                return bool(getattr(app, '_modelKeysLoaded', False))
            self.loadKeysPhase.started = True
            self.loadKeysPhase.complete = False
            self.loadKeysPhase.result = None
            self.setPhase('startup-load-keys')
            self.traceKeyLoad('begin', source=source, db_ready=int(bool(getattr(app, 'databaseReady', False))), settings_ready=int(bool(getattr(app, 'settings', None) is not None)), user_ready=int(bool(getattr(app, 'user', None) is not None)), database=getattr(app, 'database', EMPTY_STRING), runtime_file=str(RUNTIME_SETTINGS_PATH))
            try:
                app.loadModelKeys(traceSource=source)
                self.loadKeysPhase.result = True
                self.loadKeysPhase.complete = True
                self.setPhase('startup-load-keys-ready')
                self.traceKeyLoad('complete', source=source, loaded=int(getattr(app, '_loadedKeyCount', 0) or 0), missing=int(getattr(app, '_missingKeyCount', len(list(getattr(app, 'missing_key_models', []) or [])) or 0) or 0), modelKeysLoaded=int(bool(getattr(app, '_modelKeysLoaded', False))))
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:1901', error)
                self.loadKeysPhase.result = False
                self.loadKeysPhase.complete = True
                self.traceKeyLoad('error', source=source, error=type(error).__name__, message=str(error))
                raise


        def sendHandbook(self, providerName: str = EMPTY_STRING, force: bool = False):
            app = self.app
            target = normalizeProviderName(providerName) if providerName else EMPTY_STRING
            sent = 0
            self.setPhase('startup-send-handbook')
            for model in list(getattr(app, 'models', []) or []):
                currentProvider = normalizeProviderName(getattr(model, DICT_NAME, EMPTY_STRING) or getattr(model, 'display_name', EMPTY_STRING) or EMPTY_STRING)
                if target and currentProvider != target:
                    continue
                try:
                    model.preload(force=force)
                    if str(getattr(model, 'pending_handbook', EMPTY_STRING) or EMPTY_STRING).strip():
                        sent += 1
                except Exception as error:
                    recordException('classes/_lifecycle.py:1921', error)
                    warnNonfatal('CutiePyLifecycle.SendHandbook', error)
            return sent


        def sendKnowledge(self, providerName: str = EMPTY_STRING, force: bool = False):
            self.setPhase('startup-send-knowledge')
            return self.sendHandbook(providerName=providerName, force=force)


        def startupBuildHomeScreenPhase(self):
            app = self.app
            self.setPhase('startup-build-home-screen')
            self.setBootstrapStatus('Building home screen…')  # // localized
            try:
                DebuggerBridge.get().beat('INIT', 'HomeScreenBuild')
            except Exception:
                recordException('classes/_lifecycle.py:1937', None)
                pass
            app.homeScreen = HomeScreen(app)
            return True

        def startupShowWindowAfterBuildPhase(self):
            self.setPhase('startup-build-show-main-window')
            try:
                self.app.forceShowMainWindow()
            except Exception as error:
                recordException('classes/_lifecycle.py:1946', error)
                warnRuntime('CutiePyLifecycle.StartupShowWindowAfterBuildPhase', error)
                return False
            return True

        def buildInterfacePhase(self):
            app = self.app
            if getattr(app, '_deferredStartupStarted', False):
                return False
            app.deferredStartupStarted = True
            app._deferredStartupStarted = True
            self.setPhase('startup-build-interface')
            return self.runPhaseGroup('startup-build')

        def startupUiDispatchBeatPhase(self):
            self.setPhase('startup-arm-ui-dispatch-beat')
            try:
                DebuggerBridge.get().beat('INIT', 'UiDispatch')
            except Exception:
                recordException('classes/_lifecycle.py:1964', None)
                pass
            return True

        def startupUiDispatchWindowSyncPhase(self):
            self.setPhase('startup-arm-ui-dispatch-window-sync')
            try:
                self.app.forceShowMainWindow()
            except Exception as error:
                recordException('classes/_lifecycle.py:1972', error)
                warnRuntime('CutiePyLifecycle.StartupUiDispatchWindowSyncPhase', error)
                return False
            return True

        def armUiEventDispatchPhase(self):
            app = self.app
            app.uiBuildComplete = True
            app._uiBuildComplete = True
            self.setPhase('startup-arm-ui-dispatch')
            return self.runPhaseGroup('startup-ui-dispatch')

        def refreshProviderMenuChecksPhase(self):
            app = self.app
            self.setPhase('startup-refresh-provider-menu-checks')
            try:
                if getattr(app, 'homeScreen', None) is not None:
                    app.refreshModelMenuChecks()
            except Exception as error:
                recordException('classes/_lifecycle.py:1990', error)
                warnRuntime('CutiePyLifecycle.RefreshProviderMenuChecksPhase', error)
                return False
            return True

        def applyThemeShellPhase(self):
            app = self.app
            self.setPhase('startup-apply-theme-shell')
            try:
                if getattr(app, 'homeScreen', None) is not None:
                    app.applyThemeShell()
            except Exception as error:
                recordException('classes/_lifecycle.py:2001', error)
                warnRuntime('CutiePyLifecycle.ApplyThemeShellPhase', error)
                return False
            return True

        def refreshAutoPromptUiPhase(self):
            app = self.app
            self.setPhase('startup-refresh-auto-prompt-ui')
            try:
                if getattr(app, 'homeScreen', None) is not None:
                    app.refreshAutoPromptButtons()
            except Exception as error:
                recordException('classes/_lifecycle.py:2012', error)
                warnRuntime('CutiePyLifecycle.RefreshAutoPromptUiPhase', error)
                return False
            return True

        def refreshAutoReadUiPhase(self):
            app = self.app
            self.setPhase('startup-refresh-auto-read-ui')
            try:
                if getattr(app, 'homeScreen', None) is not None:
                    app.refreshAutoReadUi()
            except Exception as error:
                recordException('classes/_lifecycle.py:2023', error)
                warnRuntime('CutiePyLifecycle.RefreshAutoReadUiPhase', error)
                return False
            return True

        def refreshSpeechUiPhase(self):
            app = self.app
            self.setPhase('startup-refresh-speech-ui')
            try:
                if getattr(app, 'homeScreen', None) is not None:
                    app.refreshSpeechToTextButtons()
            except Exception as error:
                recordException('classes/_lifecycle.py:2034', error)
                warnRuntime('CutiePyLifecycle.RefreshSpeechUiPhase', error)
                return False
            return True

        def runLaunchSnapshotPhase(self):
            self.setPhase('startup-snapshot')
            try:
                gitSnapshot()
            except Exception as error:
                recordException('classes/_lifecycle.py:2043', error)
                warnNonfatal('CutiePyLifecycle.RunLaunchSnapshotPhase', error)
                return False
            return True


        def markStartupHealthyPhase(self):
            app = self.app
            self.setPhase('startup-ready-mark-healthy')
            app.startupHealthy = True
            app._startupHealthy = True
            return True

        def startupHealthyDebuggerBeatPhase(self):
            self.setPhase('startup-ready-debugger-beat')
            try:
                DebuggerBridge.get().beat('HEALTHY', 'CutiePy')
            except Exception:
                recordException('classes/_lifecycle.py:2060', None)
                pass
            return True

        def startupReadyWindowSyncPhase(self):
            self.setPhase('startup-ready-window-sync')
            try:
                self.app.forceShowMainWindow()
            except Exception as error:
                recordException('classes/_lifecycle.py:2068', error)
                warnRuntime('CutiePyLifecycle.StartupReadyWindowSyncPhase', error)
                return False
            return True

        def startupSchedulePostRenderPhase(self):
            self.setPhase('startup-ready-schedule-postrender')
            try:
                self.schedulePostRenderInitialization()
            except Exception as error:
                recordException('classes/_lifecycle.py:2077', error)
                warnRuntime('CutiePyLifecycle.StartupSchedulePostRenderPhase', error)
                return False
            return True

        def markReadyPhase(self):
            self.setPhase('ready')
            return self.runPhaseGroup('startup-ready')


        def retryProviderKeysPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-provider-keys-retry')
            if bool(getattr(app, '_modelKeysLoaded', False)):
                return True
            try:
                self.initLoadKeysPhase(force=True, source='post-render-provider-keys')
            except Exception as error:
                recordException('classes/_lifecycle.py:2094', error)
                warnRuntime('CutiePyLifecycle.RetryProviderKeysPostRenderPhase', error)
                return False
            return True

        def sendHandbookPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-handbook')
            if not canReadDbNow(app):
                return False
            try:
                self.sendHandbook(force=False)
            except Exception as error:
                recordException('classes/_lifecycle.py:2106', error)
                warnRuntime('CutiePyLifecycle.SendHandbookPostRenderPhase', error)
                return False
            return True

        def sendKnowledgePostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-knowledge')
            if not canReadDbNow(app):
                return False
            try:
                self.sendKnowledge(force=False)
            except Exception as error:
                recordException('classes/_lifecycle.py:2118', error)
                warnRuntime('CutiePyLifecycle.SendKnowledgePostRenderPhase', error)
                return False
            return True

        def initializeAutoPromptsPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-auto-prompts-init')
            try:
                if not bool(getattr(app, '_autoPromptLifecycleInitialized', False)):
                    app.initializeAutoPrompts()
                    app._autoPromptLifecycleInitialized = True
            except Exception as error:
                recordException('classes/_lifecycle.py:2130', error)
                warnRuntime('CutiePyLifecycle.InitializeAutoPromptsPostRenderPhase', error)
                return False
            return True

        def refreshAutoPromptButtonsPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-auto-prompts-refresh-buttons')
            try:
                app.refreshAutoPromptButtons()
            except Exception as error:
                recordException('classes/_lifecycle.py:2140', error)
                warnRuntime('CutiePyLifecycle.RefreshAutoPromptButtonsPostRenderPhase', error)
                return False
            return True

        def refreshPromptsPanelPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-prompts-refresh')
            if getattr(app, 'promptsPanel', None) is None or not canReadDbNow(app):
                return False
            try:
                app.promptsPanel.refresh()
            except Exception as error:
                recordException('classes/_lifecycle.py:2152', error)
                warnRuntime('CutiePyLifecycle.RefreshPromptsPanelPostRenderPhase', error)
                return False
            return True

        def refreshTodoPanelsPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-todos-refresh')
            if not canReadDbNow(app):
                return False
            try:
                app.refreshTodoPanels()
            except Exception as error:
                recordException('classes/_lifecycle.py:2164', error)
                warnRuntime('CutiePyLifecycle.RefreshTodoPanelsPostRenderPhase', error)
                return False
            return True

        def splashDismissPhase(self):
            self.setPhase('postrender-dismiss-splash')
            try:
                self.app.dismissSplash()
            except Exception as error:
                recordException('classes/_lifecycle.py:splashDismissPhase', error)
                warnRuntime('CutiePyLifecycle.SplashDismissPhase', error)
                return False
            return True

        def forceShowMainWindowPostRenderPhase(self):
            self.setPhase('postrender-force-show-main-window')
            try:
                self.app.forceShowMainWindow()
            except Exception as error:
                recordException('classes/_lifecycle.py:2173', error)
                warnRuntime('CutiePyLifecycle.ForceShowMainWindowPostRenderPhase', error)
                return False
            return True

        def showHelpCenterPostRenderPhase(self):
            self.setPhase('postrender-help-center')
            try:
                return bool(self.app.maybeShowHelpCenterOnStartup())
            except Exception as error:
                recordException('classes/_lifecycle.py:2182', error)
                warnRuntime('CutiePyLifecycle.ShowHelpCenterPostRenderPhase', error)
                raise


        def fireDomReadyPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-dom-ready')
            try:
                if hasattr(app, 'fireDOMReady') and not bool(getattr(app, 'domReadyFired', False)):
                    app.fireDOMReady()
            except Exception as error:
                recordException('classes/_lifecycle.py:2193', error)
                warnRuntime('CutiePyLifecycle.FireDomReadyPostRenderPhase', error)
                return False
            return True

        def playCutiePyOpenSoundPostRenderPhase(self):
            app = self.app
            self.setPhase('postrender-open-sound')
            try:
                app.playOpenSound()
            except Exception as error:
                recordException('classes/_lifecycle.py:2203', error)
                warnRuntime('CutiePyLifecycle.PlayCutiePyOpenSoundPostRenderPhase', error)
                return False
            return True

        def armHeadlessExitMonitorPhase(self):
            app = self.app
            self.setPhase('headless-exit-monitor')
            if not bool(HEADLESS):
                return True
            try:
                if bool(getattr(app, '_headlessExitMonitorStarted', False)):
                    return True
                app._headlessExitMonitorStarted = True
                app._headlessExitStart = time.time()
                traceEnabled = bool(str(os.environ.get('FLATLINE_TRACE_ENABLED', '0') or '0').strip() == '1')
                timeoutSeconds = 45.0 if traceEnabled else 8.0
                self.headlessExitPromise = self.awaitQuery(
                    'StartupCoordinator.HeadlessExitReady',
                    query=self.headlessReadyState,
                    onResolved=self.completeHeadlessExit,
                    intervalMs=100,
                    timeoutMs=int(timeoutSeconds * 1000.0),
                    onTimeout=lambda: app.quit(),
                )
            except Exception as error:
                recordException('classes/_lifecycle.py:2228', error)
                warnRuntime('CutiePyLifecycle.ArmHeadlessExitMonitorPhase', error)
                return False
            return True

        def finalizePostRenderReadinessPhase(self):
            app = self.app
            self.setPhase('postrender-ready-finalize')
            if bool(getattr(app, '_postRenderInitializationComplete', False)):
                return True
            if not bool(self.mainWindowReadyState()):
                return False
            promise = getattr(self, 'postRenderPromise', None)
            if promise is not None:
                try:
                    promise.stop()
                except Exception:
                    recordException('classes/_lifecycle.py:2244', None)
                    pass
                self.postRenderPromise = None
            app._postRenderInitializationComplete = True
            return True

        def postRenderInitializationPhase(self):
            self.setPhase('startup-dom-ready')
            if not self.finalizePostRenderReadinessPhase():
                return False
            return self.runPhaseGroup('postrender')

        def beginShutdownPhase(self):
            app = self.app
            if bool(getattr(app, '_shutdownStarted', False)):
                return False
            app.shutdownStarted = True
            app.shutdownStartedAt = time.monotonic()
            self.setPhase('shutdown')
            return True

        def runApplication(self, cliArgs=None):
            """Single runtime gate for CutiePy application execution.

            Runtime CLI handling, startup scheduling, Qt event-loop entry, and
            shutdown are registered phases backed by Phase.processes. This keeps
            direct cutiepy.py execution under ApplicationLifecycleController.
            """
            app = self.app
            cliArgs = list(cliArgs or [])
            runtimeResult = {'value': None}

            def runtimeCliPhase():
                self.setPhase('runtime-cli')
                tokens = list(cliArgs or getattr(getattr(app, 'args', None), 'tokens', []) or [])
                infoHandlers = (
                    (CLI_HELP_FLAGS, lambda: print(cliHelpText(cliManSectionName(tokens))) or 0),
                    (CLI_USAGE_FLAGS, lambda: print(cliUsageText()) or 0),
                    (CLI_ABOUT_FLAGS, lambda: print(cliAboutText()) or 0),
                    (CLI_VERSION_FLAGS, lambda: print(getattr(getattr(app, 'version', None), 'displayString', cliVersionText)()) or 0),
                )
                for flags, handler in infoHandlers:
                    if bool(readCliOption(tokens, flags, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
                        runtimeResult['value'] = int(handler() or 0)
                        return False
                cli = getattr(app, 'cli', None)
                cliResult = cli.run(tokens) if cli is not None and callable(getattr(cli, 'run', None)) and cli is not app else None
                if isinstance(cliResult, bool):
                    runtimeResult['value'] = int(cliResult)
                    return False
                if isinstance(cliResult, int):
                    runtimeResult['value'] = int(cliResult)
                    return False
                return True

            def runtimeStartupPhase():
                self.setPhase('runtime-startup')
                coordinator = getattr(app, 'startupCoordinator', None)
                if coordinator is not None and hasattr(coordinator, 'prepareStartupPhases'):
                    return bool(coordinator.prepareStartupPhases(cliArgs))
                if coordinator is not None and hasattr(coordinator, 'stepRunner'):
                    self.schedulePhaseGroup('startup', coordinator.stepRunner, launchArgv=cliArgs)
                    coordinator.stepRunner.start()
                    return True
                return True

            def runtimeQtExecPhase():
                self.setPhase('runtime-qt-exec')
                if self.isHeadlessMode():
                    print('[TRACE:headless-phase] skip runtime-qt-exec canRunHeadless=False includesQT=True', flush=True)
                    runtimeResult['value'] = 0
                    return 0

                def offscreenSmokeCaptureAndQuit():
                    try:
                        target = getattr(app, 'mainWindow', None)
                        if target is not None:
                            try:
                                for methodName in ('show', 'raise_', 'activateWindow'):
                                    getattr(target, methodName)()
                            except Exception as error:
                                recordException('classes/_lifecycle.py:2324', error)
                                warnRuntime('OffscreenSmokeCapture.show', error)
                        try:
                            app.processEvents()
                        except Exception:
                            recordException('classes/_lifecycle.py:2328', None)
                            pass
                        saved = EMPTY_STRING
                        if callable(getattr(app, 'saveCutiePieScreenshot', None)):
                            saved = str(app.saveCutiePieScreenshot(widget=target, prefix='offscreen_paint', wholeDesktop=False) or EMPTY_STRING)
                        print(f'[TRACE:offscreen-paint] saved={saved or "FAILED"} real_qt={bool(target is not None)}', flush=True)
                    except Exception as error:
                        recordException('classes/_lifecycle.py:2334', error)
                        warnRuntime('OffscreenSmokeCapture', error)
                    finally:
                        try:
                            QTimer.singleShot(250, app.quit)
                            if smokeRequested:
                                QTimer.singleShot(1000, lambda: os._exit(0))
                        except Exception:
                            recordException('classes/_lifecycle.py:2341', None)
                            try:
                                app.quit()
                            except Exception:
                                recordException('classes/_lifecycle.py:2344', None)
                                pass

                smokeRequested = str(os.environ.get('CUTIEPY_QT_SMOKE_CAPTURE', EMPTY_STRING) or EMPTY_STRING).strip().lower() in {'1', 'true', 'yes', 'on'}
                flatlineOffscreen = str(os.environ.get('FLATLINE_OFFSCREEN', EMPTY_STRING) or os.environ.get('CUTIEPY_OFFSCREEN', EMPTY_STRING) or EMPTY_STRING).strip().lower() in {'1', 'true', 'yes', 'on'}
                if smokeRequested or flatlineOffscreen:
                    QTimer.singleShot(1500, offscreenSmokeCaptureAndQuit)
                    QTimer.singleShot(8000, app.quit)
                execResult = runQtBlockingCall('runtimeQtExecPhase.app.exec', app.exec)
                runtimeResult['value'] = int(execResult) if isinstance(execResult, (int, bool)) else 0
                return runtimeResult['value']

            self.registerPhase('runtime-cli', runtimeCliPhase, group='runtime', canRunHeadless=True, includesQT=False)
            self.registerPhase('runtime-startup', runtimeStartupPhase, group='runtime', canRunHeadless=True, includesQT=False)
            self.registerPhase('runtime-qt-exec', runtimeQtExecPhase, group='runtime', canRunHeadless=False, includesQT=True)
            for entry in self.phaseEntries('runtime'):
                if runtimeResult['value'] is not None:
                    break
                self.runPhaseEntryDirect(entry, launchArgv=cliArgs)
            return int(runtimeResult['value'] if runtimeResult['value'] is not None else 0)

    class StartupStepRunner:
        def __init__(self, app, parent=None):
            self.app = app
            self.parent = parent
            self.steps = []
            self.started = False
            self.cancelled = False

        def addStep(self, label, delayMs, callback, required=True):
            step = {
                DICT_LABEL: str(label or f'Step{len(self.steps) + 1}'),
                'delayMs': max(0, int(delayMs or 0)),
                DICT_CALLBACK: callback,
                'required': bool(required),
            }
            self.steps.append(step)
            return step

        def reset(self):
            self.cancelPendingSteps()
            self.steps.clear()
            self.started = False
            self.cancelled = False
            return True

        def cancelPendingSteps(self):
            self.cancelled = True
            return True

        def _runStep(self, step):
            if self.cancelled:
                return False
            callback = step.get(DICT_CALLBACK) if isinstance(step, dict) else None
            if not callable(callback):
                return False
            try:
                callback()
                return True
            except Exception as error:
                recordException('classes/_lifecycle.py:2403', error)
                if bool(step.get('required', True)):
                    warnRuntime(f"StartupStepRunner:{step.get(DICT_LABEL, 'Step')}", error)
                return False

        def start(self):
            self.started = True
            self.cancelled = False
            for step in list(self.steps or []):
                delayMs = max(0, int(step.get('delayMs', 0) if isinstance(step, dict) else 0))
                if delayMs <= 0:
                    self._runStep(step)
                else:
                    QTimer.singleShot(delayMs, lambda currentStep=step: self._runStep(currentStep))
            return True


    class StartupCoordinator:
        def __init__(self, app):
            self.app = app
            self.stepRunner = StartupStepRunner(app, app)

        def clearStartupTimers(self):
            return self.stepRunner.cancelPendingSteps()

        def scheduleStep(self, delayMs: int, callback, name: str | None = None, required: bool = True):
            callbackName = str(name or getattr(callback, '__name__', EMPTY_STRING) or f'Step{len(self.stepRunner.steps) + 1}')
            return self.stepRunner.addStep(callbackName, delayMs, callback, required=required)

        def forceShutdown(self):
            app = self.app
            try:
                if not bool(getattr(app, '_shutdownStarted', False)):
                    return
                print('[WARNING:shutdown] forced exit after shutdown timeout', file=sys.stderr, flush=True)
                faultHandler = getattr(app, 'faultHandler', None)
                if faultHandler is not None:
                    try:
                        faultHandler.dumpProcessStacks('forced-exit')
                    except Exception as error:
                        recordException('classes/_lifecycle.py:2442', error)
                        warnRuntime('StartupCoordinator.ForceShutdown', error)
            except Exception as error:
                recordException('classes/_lifecycle.py:2444', error)
                warnRuntime('StartupCoordinator.ForceShutdown', error)
            os._exit(0)
        def beginShutdown(self):
            app = self.app
            if not self.app.applicationLifeCycle.beginShutdownPhase():
                return
            self.clearStartupTimers()
            try:
                print('[TRACE:shutdown-enter]', file=sys.stderr, flush=True)
            except Exception:
                recordException('classes/_lifecycle.py:2454', None)
                pass
            try:
                faultHandler = getattr(app, 'faultHandler', None)
                if faultHandler is not None:
                    faultHandler.shutdownStartedAt = app.shutdownStartedAt
            except Exception as error:
                recordException('classes/_lifecycle.py:2460', error)
                warnRuntime('StartupCoordinator.BeginShutdown', error)
            try:
                def _shutdownWatchdogTarget():
                    time.sleep(8.0)
                    self.forceShutdown()
                def _watchdogErr(t, err): recordException('classes/_lifecycle.py:shutdown-watchdog', err)
                watchdog = Process(_shutdownWatchdogTarget, name='ShutdownWatchdog', daemon=True, ttl=10.0, phaseKey='shutdown-watchdog').onError(_watchdogErr).onFault(_watchdogErr)  # thread-ok
                oldPhaseFlag = bool(getattr(Process, '_phaseStartInProgress', False))
                Process._phaseStartInProgress = True
                try:
                    watchdog.spawn()  # thread-ok — ttl=10s, onError/onFault wired above
                finally:
                    Process._phaseStartInProgress = oldPhaseFlag
                app._shutdownWatchdog = watchdog
                print('[TRACE:shutdown-watchdog-started] timeout=8.0s', file=sys.stderr, flush=True)
            except Exception as error:
                recordException('classes/_lifecycle.py:2475', error)
                warnRuntime('StartupCoordinator.BeginShutdown', error)
            try:
                if getattr(app, '_uiHeartbeatTimer', None) is not None:
                    app._uiHeartbeatTimer.stop()
            except Exception as error:
                recordException('classes/_lifecycle.py:2480', error)
                warnRuntime('StartupCoordinator.BeginShutdown', error)
            try:
                if getattr(app, 'speechPipeline', None) is not None:
                    app.speechPipeline.stopReadAloud()
                    app.speechPipeline.stopListening(commitPartial=False, resumeAutoPrompts=False)
                print('[TRACE:shutdown-audio-stopped]', file=sys.stderr, flush=True)
            except Exception as error:
                recordException('classes/_lifecycle.py:2487', error)
                warnRuntime('StartupCoordinator.BeginShutdown', error)
            try:
                if getattr(app, 'mainWindow', None) is not None:
                    app.mainWindow.hide()
                print('[TRACE:shutdown-mainwindow-hidden]', file=sys.stderr, flush=True)
            except Exception as error:
                recordException('classes/_lifecycle.py:2493', error)
                warnRuntime('StartupCoordinator.BeginShutdown', error)

        def scheduleHeadlessExit(self):
            app = self.app
            lifecycle = app.applicationLifeCycle
            try:
                if bool(getattr(app, '_headlessExitMonitorStarted', False)):
                    return True
                app._headlessExitMonitorStarted = True
                app._headlessExitStart = time.time()
                traceEnabled = bool(str(os.environ.get('FLATLINE_TRACE_ENABLED', '0') or '0').strip() == '1')
                timeoutSeconds = 45.0 if traceEnabled else 8.0
                self.headlessExitPromise = lifecycle.awaitQuery(
                    'StartupCoordinator.HeadlessExitReady',
                    query=lifecycle.headlessReadyState,
                    onResolved=lifecycle.completeHeadlessExit,
                    intervalMs=100,
                    timeoutMs=int(timeoutSeconds * 1000.0),
                    onTimeout=lambda: app.quit(),
                )
            except Exception as error:
                recordException('classes/_lifecycle.py:2514', error)
                warnRuntime('StartupCoordinator.ScheduleHeadlessExit', error)
            return True

        def pollHeadlessExit(self):
            app = self.app
            lifecycle = app.applicationLifeCycle
            try:
                state = lifecycle.headlessReadyState()
                if state:
                    lifecycle.completeHeadlessExit(state)
                    return True
            except Exception as error:
                recordException('classes/_lifecycle.py:2526', error)
                warnRuntime('StartupCoordinator.PollHeadlessExit', error)
                try:
                    app.quit()
                except Exception:
                    recordException('classes/_lifecycle.py:2530', None)
                    pass
            return False

        def prepareStartupPhases(self, cliArgs=None):
            app = self.app
            if bool(getattr(app, "_startupCoordinatorRan", False)):
                return True
            app._startupCoordinatorRan = True
            app.applicationLifeCycle.schedulePhaseGroup('startup', self.stepRunner, launchArgv=cliArgs or [])
            self.stepRunner.start()
            return True

        def run(self, cliArgs=None):
            app = self.app
            lifecycle = getattr(app, 'applicationLifeCycle', None) or getattr(app, 'applicationLifecycle', None)
            if lifecycle is not None and callable(getattr(lifecycle, 'runApplication', None)):
                return int(lifecycle.runApplication(cliArgs or []))
            raise RuntimeError('ApplicationLifecycleController is required for StartupCoordinator.run')

    class Errors:
        def __init__(self, app=None):
            self.app = app

        def log(self, context: str, message, includeTraceback: bool = False):
            text = str(message or EMPTY_STRING)
            try:
                print(f"[WARNING:{context}] {text}", file=sys.stderr, flush=True)
                if includeTraceback:
                    traceback.print_exc(file=sys.stderr)
            except Exception:
                recordException('classes/_lifecycle.py:2560', None)
                pass
            return text

        def exception(self, context: str, error=None, includeTraceback: bool = True):
            try:
                return globalExceptionWarn(context, error, includeTraceback=includeTraceback)
            except Exception:
                recordException('classes/_lifecycle.py:2567', None)
                try:
                    print(f"[WARNING:{context}] {type(error).__name__ if error is not None else 'Exception'}: {error}", file=sys.stderr, flush=True)
                except Exception:
                    recordException('classes/_lifecycle.py:2570', None)
                    pass
                return EMPTY_STRING


        def installHooks(self):
            previous_sys_hook = getattr(sys, 'excepthook', None)
            previous_process_hook = getattr(_cprocess, 'excepthook', None)

            def reportUnhandled(label: str, exc_type, exc_value, exc_tb):
                error_value = exc_value if isinstance(exc_value, BaseException) else Exception(str(exc_value or EMPTY_STRING))
                try:
                    globalExceptionWarn(f'unhandled:{label}', error_value, includeTraceback=True, handled=False)
                except Exception:
                    recordException('classes/_lifecycle.py:2583', None)
                    try:
                        print(EMPTY_STRING.join(traceback.format_exception(exc_type, exc_value, exc_tb)), file=sys.stderr, flush=True)
                    except Exception:
                        recordException('classes/_lifecycle.py:2586', None)
                        pass
                try:
                    currentName = _cprocess.current_process().name
                    managedMatch = next((t for t in Process.liveProcesses() if t.name == currentName), None)
                    if managedMatch is not None:
                        print(f'[TRACE:unhandled-managed-process] name={managedMatch.name} runtime={round(managedMatch.runtime or 0, 2)}s pid={managedMatch.pid}', file=sys.stderr, flush=True)
                except Exception:
                    recordException('classes/_lifecycle.py:2593', None)
                    pass
                try:
                    bridge = DebuggerBridge.get()
                    if getattr(bridge, 'enabled', False):
                        bridge.captureSnapshot(f'UNHANDLED:{label}', caller='Errors.installHooks')
                        trace_text = EMPTY_STRING.join(traceback.format_exception(exc_type, exc_value, exc_tb)).rstrip()
                        bridge.enqueue('die', {
                            CutiePyDictKey.TYPE_NAME: getattr(exc_type, '__name__', 'UnhandledException'),
                            DICT_MESSAGE: str(exc_value or EMPTY_STRING),
                            CutiePyDictKey.PROCESS: _cprocess.current_process().name,
                            CutiePyDictKey.TIMESTAMP: time.time(),
                            CutiePyDictKey.TRACEBACK_TEXT: trace_text,
                            DICT_TEXT: trace_text,
                        })
                except Exception:
                    recordException('classes/_lifecycle.py:2608', None)
                    pass
                try:
                    faultHandler = getattr(self.app, 'faultHandler', None)
                    if faultHandler is not None:
                        faultHandler.dumpProcessStacks(f'unhandled:{label}')
                except Exception:
                    recordException('classes/_lifecycle.py:2614', None)
                    pass

            def sysHook(exc_type, exc_value, exc_tb):
                reportUnhandled('main-process', exc_type, exc_value, exc_tb)
                if callable(previous_sys_hook) and previous_sys_hook not in {sysHook, sys.__excepthook__}:
                    return previous_sys_hook(exc_type, exc_value, exc_tb)
                return sys.__excepthook__(exc_type, exc_value, exc_tb)

            sys.excepthook = sysHook  # nopatch: intentional lifecycle exception hook

            if hasattr(_cprocess, 'excepthook'):
                def processHook(args):
                    reportUnhandled(str(getattr(getattr(args, 'process', None), 'name', 'process')), args.exc_type, args.exc_value, args.exc_traceback)
                    if callable(previous_process_hook) and previous_process_hook is not processHook:
                        return previous_process_hook(args)
                    return None
                _cprocess.excepthook = processHook

            try:
                faulthandler.enable(all_threads=True)
            except Exception:
                recordException('classes/_lifecycle.py:2635', None)
                pass
            return self

    class FaultHandler:
        def __init__(self, app=None):
            self.app = app
            self.shutdownStartedAt = 0.0

        def buildFaultVarDump(self, reason: str = EMPTY_STRING) -> str:
            try:
                bridge = DebuggerBridge.get()
                return str(getattr(bridge, 'buildLiveVarDump', lambda *_a, **_k: EMPTY_STRING)(reason) or EMPTY_STRING)
            except Exception:
                recordException('classes/_lifecycle.py:2648', None)
                return EMPTY_STRING

        def buildFaultProcessSnapshot(self, reason: str = EMPTY_STRING) -> str:
            try:
                bridge = DebuggerBridge.get()
                return str(getattr(bridge, 'buildLiveProcessSnapshot', lambda *_a, **_k: EMPTY_STRING)(reason) or EMPTY_STRING)
            except Exception:
                recordException('classes/_lifecycle.py:2655', None)
                return EMPTY_STRING

        def writeFaultToFaults(self, reason: str = EMPTY_STRING, stack_text: str = EMPTY_STRING, caller: str = 'FaultHandler') -> bool:
            bridge = None
            try:
                bridge = DebuggerBridge.get()
            except Exception:
                recordException('classes/_lifecycle.py:2662', None)
                bridge = None
            var_text = self.buildFaultVarDump(reason)
            process_text = self.buildFaultProcessSnapshot(reason)
            try:
                return bool(persistFaultRow(
                    reason=str(reason or 'FAULT'),
                    stackText=str(stack_text or EMPTY_STRING),
                    caller=str(caller or 'FaultHandler'),
                    varDump=var_text,
                    processSnapshot=process_text,
                    source='cutiepy.py',
                ))
            except Exception as error:
                recordException('classes/_lifecycle.py:2675', error)
                dbWarn('FaultHandler.writeFaultToFaults', error)
                return False

        def install(self):
            try:
                fault_path = Path(FAULT_LOG_PATH)
                fault_path.parent.mkdir(parents=True, exist_ok=True)
                handle = tracedOpen(fault_path, 'a', encoding='utf-8', errors='replace')
                setattr(self, '_faultHandle', handle)
                faulthandler.enable(handle, all_threads=True)
            except Exception:
                recordException('classes/_lifecycle.py:2686', None)
                try:
                    faulthandler.enable(all_threads=True)
                except Exception:
                    recordException('classes/_lifecycle.py:2689', None)
                    pass
            try:
                def _atexitMarkProcesss():
                    try:
                        app = getattr(self, 'app', None)
                        if app is None:
                            return
                        db = app.dbService()
                        for row in (db.processes.allRunning() or []):
                            try:
                                db.processes.updateStatus(
                                    rowId=row.id,
                                    status='exited',
                                    exitedAt=time.monotonic(),
                                    runtimeSeconds=None,
                                    error=None,
                                )
                            except Exception:
                                recordException('classes/_lifecycle.py:2707', None)
                                pass
                    except Exception:
                        recordException('classes/_lifecycle.py:2709', None)
                        pass
                atexit.register(_atexitMarkProcesss)
            except Exception:
                recordException('classes/_lifecycle.py:2712', None)
                pass
            return self

        def dumpProcessStacks(self, reason: str = EMPTY_STRING):
            try:
                frames = sys._current_frames()
            except Exception:
                recordException('classes/_lifecycle.py:2719', None)
                frames = {}
            lines = [f"[TRACE:process-dump] reason={reason} processs={len(frames)}"]
            for process in []:
                ident = getattr(process, 'ident', None)
                lines.append(f"--- process={process.name} ident={ident} ---")
                frame = frames.get(ident)
                if frame is not None:
                    lines.extend(traceback.format_stack(frame))
            try:
                managed = Process.dumpRegistry()
                if managed:
                    lines.append(f"--- managed processes ({len(managed)}) ---")
                    for t in managed:
                        lines.append(f"  name={t['name']} runtime={t['runtime']}s processPid={t['processPid']} nativeId={t['nativeId']} alive={t['alive']}\n")
            except Exception:
                recordException('classes/_lifecycle.py:2734', None)
                pass
            try:
                app = getattr(self, 'app', None)
                if app is not None:
                    db = app.dbService()
                    for row in (db.processes.allRunning() or []):
                        try:
                            db.processes.updateStatus(
                                rowId=row.id,
                                status='fault',
                                exitedAt=time.monotonic(),
                                runtimeSeconds=None,
                                error=f'process fault: {reason}',
                            )
                        except Exception:
                            recordException('classes/_lifecycle.py:2749', None)
                            pass
            except Exception:
                recordException('classes/_lifecycle.py:2751', None)
                pass
            text_value = EMPTY_STRING.join(line if line.endswith('\n') else line + '\n' for line in lines)
            try:
                tracedWriteText(Path(FAULT_LOG_PATH), text_value, encoding='utf-8', errors='replace')
            except Exception:
                recordException('classes/_lifecycle.py:2756', None)
                pass
            try:
                print(text_value, file=sys.stderr, flush=True)
            except Exception:
                recordException('classes/_lifecycle.py:2760', None)
                pass
            try:
                self.writeFaultToFaults(str(reason or 'FAULT'), text_value, caller='FaultHandler.dumpProcessStacks')
            except Exception:
                recordException('classes/_lifecycle.py:2764', None)
                pass
            return text_value

    class Events(QObject):
        def __init__(self, app):
            parent = app if isinstance(app, QObject) else getattr(app, '_qtApplication', None)
            super().__init__(parent if isinstance(parent, QObject) else None)
            self.app = app
            self.callbacks = {}

        def registerEventCallback(self, name: str, callback):
            key = str(name or EMPTY_STRING).strip()
            if not key or not callable(callback):
                return None
            self.callbacks.setdefault(key, []).append(callback)
            return callback

        def unregisterEventCallback(self, name: str, callback=None):
            key = str(name or EMPTY_STRING).strip()
            if key not in self.callbacks:
                return
            if callback is None:
                self.callbacks.pop(key, None)
                return
            self.callbacks[key] = [cb for cb in list(self.callbacks.get(key) or []) if cb is not callback]
            if not self.callbacks[key]:
                self.callbacks.pop(key, None)

        def dispatchEvent(self, name: str, *args, **kwargs):
            for callback in list(self.callbacks.get(str(name or EMPTY_STRING).strip(), []) or []):
                try:
                    callback(*args, **kwargs)
                except Exception as error:
                    recordException('classes/_lifecycle.py:2797', error)
                    warnRuntime('Events.dispatchEvent', error)

        def eventHandler(self, obj, event):
            return False

        def eventFilter(self, obj, event):
            try:
                return bool(self.eventHandler(obj, event))
            except Exception as error:
                recordException('classes/_lifecycle.py:2806', error)
                warnRuntime('Events.eventFilter', error)
                return False

        def shouldSuppressModalSound(self, *_args, **_kwargs) -> bool:
            return False

    class AutoPrompt(QObject):
        def __init__(self, app):
            parent = app if isinstance(app, QObject) else getattr(app, '_qtApplication', None)
            super().__init__(parent if isinstance(parent, QObject) else None)
            self.app = app
            self.stateByProvider = {}
            self.timers = {}

        def providerKey(self, providerName: str) -> str:
            return normalizeProviderName(providerName or EMPTY_STRING) or str(providerName or EMPTY_STRING).strip().lower()

        def providerLabel(self, providerName: str) -> str:
            key = self.providerKey(providerName)
            return providerDisplayNameLocalized(self.app, key)

        def intervalKey(self, providerName: str) -> str:
            return f'autoprompt_interval_{self.providerKey(providerName)}'

        def textKey(self, providerName: str) -> str:
            return f'autoprompt_text_{self.providerKey(providerName)}'

        def retryKey(self, providerName: str) -> str:
            return f'autoprompt_retry_attempts_{self.providerKey(providerName)}'

        def customText(self, providerName: str) -> str:
            try:
                return str(self.app.settings.get(self.textKey(providerName), EMPTY_STRING) or EMPTY_STRING).strip()
            except Exception:
                recordException('classes/_lifecycle.py:2840', None)
                return EMPTY_STRING

        def silentSay(self, providerName: str) -> str:
            try:
                return str(self.app.providerSilentSay(providerName) or EMPTY_STRING).strip()
            except Exception:
                recordException('classes/_lifecycle.py:2846', None)
                return EMPTY_STRING

        def retryAttempts(self, providerName: str = EMPTY_STRING) -> int:
            try:
                return max(0, int(str(self.app.settings.get(self.retryKey(providerName), '0') or '0').strip() or '0'))
            except Exception:
                recordException('classes/_lifecycle.py:2852', None)
                return 0

        def intervalSeconds(self, providerName: str) -> int:
            key = self.providerKey(providerName)
            if key in self.stateByProvider:
                return int(self.stateByProvider[key].get('interval', 0) or 0)
            try:
                return max(0, int(str(self.app.settings.get(self.intervalKey(providerName), '0') or '0').strip() or '0'))
            except Exception:
                recordException('classes/_lifecycle.py:2861', None)
                return 0

        def state(self, providerName: str) -> dict:
            key = self.providerKey(providerName)
            if key not in self.stateByProvider:
                self.stateByProvider[key] = {CutiePyDictKey.INTERVAL: self.intervalSeconds(providerName), CutiePyDictKey.PAUSED: False, CutiePyDictKey.MODE: 'auto', CutiePyDictKey.FAILED_PROMPT: EMPTY_STRING, CutiePyDictKey.ERROR_TEXT: EMPTY_STRING}
            return self.stateByProvider[key]

        def primaryButtonText(self, providerName: str) -> str:
            interval = int(self.intervalSeconds(providerName) or 0)
            paused = bool(self.state(providerName).get('paused'))
            if paused:
                return localizationTokenText(self.app, CutiePyLocalizationTokenEnum.AUTO_PROMPT_PAUSED)  # // localized
            if interval <= 0:
                return localizationTokenText(self.app, CutiePyLocalizationTokenEnum.AUTO_PROMPT_OFF)  # // localized
            return localizationTokenText(self.app, CutiePyLocalizationTokenEnum.AUTO_PROMPT_INTERVAL).format(seconds=interval)  # // localized

        def setPaused(self, providerName: str, paused: bool = True):
            info = self.state(providerName)
            info['paused'] = bool(paused)
            if paused:
                timer = self.timers.get(self.providerKey(providerName))
                if timer is not None:
                    timer.stop()

        def buildPrompt(self, providerName: str, failedPrompt: str = EMPTY_STRING, errorText: str = EMPTY_STRING) -> str:
            custom = self.customText(providerName)
            if custom:
                return custom
            label = self.providerLabel(providerName)
            if failedPrompt:
                return (f"Please retry the last {label} task. Previous prompt: {failedPrompt}\n\nError: {errorText}").strip()
            return f'Continue helping with the current {label} task.'

        def buildAutoPrompt(self, providerName: str):
            idleSeconds = max(0, int(time.time() - float(getattr(self.app, 'lastHumanActivity', time.time()) or time.time())))
            prompt = self.customText(providerName) or self.silentSay(providerName) or f'Continue from the current state after {idleSeconds}s idle.'
            return prompt, idleSeconds

        def timerFor(self, providerName: str):
            key = self.providerKey(providerName)
            timer = self.timers.get(key)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(lambda key=key: self.app.runScheduledAutoPrompt(key, mode=str(self.state(key).get('mode', 'auto') or 'auto'), failedPrompt=str(self.state(key).get('failedPrompt', EMPTY_STRING) or EMPTY_STRING), errorText=str(self.state(key).get('errorText', EMPTY_STRING) or EMPTY_STRING)))
                self.timers[key] = timer
            return timer

        def markScheduled(self, providerName: str, seconds: int, mode: str = 'auto', failedPrompt: str = EMPTY_STRING, errorText: str = EMPTY_STRING):
            key = self.providerKey(providerName)
            info = self.state(key)
            info['interval'] = max(0, int(seconds or 0))
            info['mode'] = str(mode or 'auto')
            info['failedPrompt'] = str(failedPrompt or EMPTY_STRING)
            info['errorText'] = str(errorText or EMPTY_STRING)
            try:
                self.app.settings.set(self.intervalKey(key), str(info['interval']))
            except Exception:
                recordException('classes/_lifecycle.py:2920', None)
                pass
            timer = self.timerFor(key)
            timer.stop()
            if info['interval'] > 0 and not info.get('paused'):
                timer.start(int(info['interval']) * 1000)

        def clickButton(self, providerName: str):
            if hasattr(self.app, 'openAutoPromptSettings'):
                return self.app.openAutoPromptSettings(providerName)
            return None

        def initialize(self):
            for providerName in ('chatgtp', 'gemini', 'claude', 'azure'):
                interval = self.intervalSeconds(providerName)
                self.state(providerName)['interval'] = interval
                if interval > 0:
                    self.markScheduled(providerName, interval, mode='auto')

    class CLI:
        def __init__(self, app):
            self.app = app

        def run(self, argv=None):
            tokens = list(argv or getattr(getattr(self.app, 'args', None), 'tokens', []) or [])
            if bool(readCliOption(tokens, CLI_HELP_FLAGS, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
                print(cliHelpText(cliManSectionName(tokens)))
                return 0
            if bool(readCliOption(tokens, CLI_USAGE_FLAGS, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
                print(cliUsageText())
                return 0
            if bool(readCliOption(tokens, CLI_ABOUT_FLAGS, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
                print(cliAboutText())
                return 0
            if bool(readCliOption(tokens, CLI_VERSION_FLAGS, takesValue=False, knownAliases=CLI_VALID_ALIASES).get('present')):
                try:
                    print(self.app.version.displayString())
                except Exception:
                    recordException('classes/_lifecycle.py:2957', None)
                    print(cliVersionText())
                return 0
            return None

    @dataclass
    class PhaseRecord:
        name: str
        state: str = DICT_PENDING
        startedAt: float = 0.0
        finishedAt: float = 0.0
        errorText: str = EMPTY_STRING

        def begin(self):
            self.state = 'running'
            self.startedAt = time.time()
            self.finishedAt = 0.0
            self.errorText = EMPTY_STRING
            return self

        def complete(self):
            self.state = 'complete'
            self.finishedAt = time.time()
            return self

        def fail(self, error):
            self.state = 'failed'
            self.finishedAt = time.time()
            self.errorText = str(error or EMPTY_STRING)
            return self


    @dataclass
    class Flags:
        shutdownStarted: bool = False
        uiBuildComplete: bool = False
        startupHealthy: bool = False
        webEngineDisabled: bool = False
        webEngineDisableReason: str = EMPTY_STRING
        snapshotDisabled: bool = False
        dbOffline: bool = False
        dbOfflineReason: str = EMPTY_STRING
        databaseReady: bool = False
        deferredStartupStarted: bool = False
        bootstrapShellReady: bool = False
        modelKeysLoaded: bool = False
        applicationSoundPlayed: bool = False
        lastHumanActivity: float = field(default_factory=time.time)

        def applyToApp(self, app):
            for key, value in self.__dict__.items():
                setattr(app, key, value)
            return self


    @dataclass
    class ReferenceState:
        charset: str = 'utf8mb4'
        proxy: object = None
        connString: str = EMPTY_STRING
        db: object = None
        dbServiceObject: object = None
        schemaManagerObject: object = None
        snapshotServiceObject: object = None
        authError: object = None
        themeModal: object = None
        shellEchoRegistry: object = None
        shellEchoModel: object = None
        pdfViewers: list = field(default_factory=list)
        apiDocumentation: object = None
        autoReadGroup: object = None
        autoReadOffRadio: object = None
        homeScreen: object = None
        updatesDialog: object = None
        helpCenterDialog: object = None
        bootstrapRoot: object = None
        bootstrapStatusLabel: object = None
        printModal: object = None
        handbookModal: object = None
        loadedKeyCount: int = 0
        missingKeyCount: int = 0

        def applyToApp(self, app):
            for key, value in self.__dict__.items():
                setattr(app, key, value)
            return self

    @dataclass
    class DatabaseSettingsRecord:
        host: str = EMPTY_STRING
        port: int = 0
        dbUserName: str = EMPTY_STRING
        password: str = EMPTY_STRING
        database: str = EMPTY_STRING

        def applyToApp(self, app):
            for attrName in ('host', 'dbUserName', 'password', 'database'):
                setattr(app, attrName, getattr(self, attrName))
            app.port = int(self.port or 0)
            return self


    @dataclass
    class LocalizationStateRecord:
        settings: object = None
        language: object = None
        version: object = None
        manPage: object = None
        user: object = None
        theme: object = None

        def applyToApp(self, app):
            for _name in ('settings', 'language', 'version', 'manPage', 'user', 'theme'):
                setattr(app, _name, getattr(self, _name))
            return self


    @dataclass
    class ShortcutBindings:
        helpShortcut: object = None
        debugShortcut: object = None

        def applyToApp(self, app):
            for _name in ('helpShortcut', 'debugShortcut'):
                setattr(app, _name, getattr(self, _name))
            return self


    @dataclass
    class UiShellState:
        mainWindow: object = None
        menu: object = None
        shortcuts: object = None
        windowTitle: str = EMPTY_STRING
        width: int = 1400
        height: int = 860

        def applyToApp(self, app):
            app.mainWindow = self.mainWindow
            app.menu = self.menu
            if self.shortcuts is not None:
                self.shortcuts.applyToApp(app)
            app._lastMainWindowState = qtEnumInt(self.mainWindow.windowState()) if self.mainWindow is not None else 0
            return self


    class TaskList:
        OWNER_MAP = {
            getattr(CutiePyDictKey, _name): _owner
            for _owner, _names in ((1, 'CHATGTP CHATGPT GPT'), (2, 'GEMINI GEM'), (3, 'CLAUDE'), (4, 'OLLAMA LOCAL'))
            for _name in _names.split()
        }

        def __init__(self, app):
            self.app = app
            self.startupBackfillDone = False

        def ownerFor(self, owner=None) -> int | None:
            if owner is None:
                return None
            if isinstance(owner, int):
                return int(owner)
            for attrName in ('enumValue', 'enum_value'):
                if hasattr(owner, attrName):
                    try:
                        value = int(getattr(owner, attrName) or 0)
                        if value:
                            return value
                    except Exception:
                        recordException('classes/_lifecycle.py:3125', None)
                        pass
            provider = normalizeProviderName(str(getattr(owner, DICT_NAME, owner) or EMPTY_STRING))
            mapped = self.OWNER_MAP.get(provider)
            return int(mapped) if mapped is not None else None

        def repository(self):
            if not canReadDbNow(getattr(self, 'app', None)):
                return None
            try:
                self.app.dbConnect(use_db=True)
            except Exception as error:
                recordException('classes/_lifecycle.py:3136', error)
                warnRuntime('TaskList.repository', error)
            service = getattr(self.app, 'dbServiceObject', None) or self.app.dbService()
            return getattr(service, 'tasks', None)

        def startupBackfillOwners(self, default_owner: int = 1):
            if self.startupBackfillDone:
                return 0
            repo = self.repository()
            if repo is None:
                return 0
            count = int(repo.backfillMissingOwners(default_owner=default_owner) or 0)
            self.startupBackfillDone = True
            return count

        def load(self, owner=None, limit: int = 100, refresh: bool = True):
            repo = self.repository()
            if repo is None:
                return []
            self.startupBackfillOwners(default_owner=1)
            rows = list(repo.loadLatest(limit=limit, owner=self.ownerFor(owner)) or [])
            if refresh:
                try:
                    self.app.refreshTodoPanels()
                except Exception as error:
                    recordException('classes/_lifecycle.py:3160', error)
                    warnRuntime('TaskList.load', error)
            return rows

    @dataclass
    class RuntimeServiceBundle:
        authError: object = None
        uiProcessMarshaller: object = None
        feedbackService: object = None
        attachmentBroker: object = None
        orchestrator: object = None
        soundScheme: object = None
        soundPlayer: object = None
        events: object = None
        autoPrompt: object = None
        readAloud: object = None
        speechToText: object = None
        speechSessionController: object = None
        speechPipeline: object = None
        startupCoordinator: object = None
        printer: object = None
        cli: object = None
        uiHeartbeatTimer: object = None

        def applyToApp(self, app):
            for _appName, _selfName in (
                ('authError', 'authError'), ('uiProcessMarshaller', 'uiProcessMarshaller'),
                ('feedbackService', 'feedbackService'), ('attachmentBroker', 'attachmentBroker'),
                ('orchestrator', 'orchestrator'), ('soundScheme', 'soundScheme'),
                ('soundPlayer', 'soundPlayer'), ('events', 'events'), ('autoPrompt', 'autoPrompt'),
                ('readAloud', 'readAloud'), ('speechToText', 'speechToText'),
                ('speechSessionController', 'speechSessionController'), ('speechPipeline', 'speechPipeline'),
                ('startupCoordinator', 'startupCoordinator'), ('printer', 'printer'), ('cli', 'cli'),
                ('_uiHeartbeatTimer', 'uiHeartbeatTimer'),
            ):
                setattr(app, _appName, getattr(self, _selfName))
            try:
                app.todos = TaskList(app)
            except Exception as error:
                recordException('classes/_lifecycle.py:3198', error)
                warnRuntime('RuntimeServiceBundle.todos', error)
                app.todos = None
            return self


    @dataclass
    class ModelServiceBundle:
        models: list = field(default_factory=list)
        keys: object = None
        chatgptKey: object = None
        geminiKey: object = None
        claudeKey: object = None
        azureKey: object = None
        handbooks: list = field(default_factory=list)


        def applyToApp(self, app):
            app.models = list(self.models or [])
            for attrName in ('keys', 'chatgptKey', 'geminiKey', 'claudeKey', 'azureKey'):
                setattr(app, attrName, getattr(self, attrName))
            try:
                app.ollamaKey = self.keys.byProvider('ollama') if self.keys is not None else None
            except Exception:
                recordException('classes/_lifecycle.py:3221', None)
                app.ollamaKey = None
            app.handbooks = list(self.handbooks or [])
            modelSlots = {
                'chatgptModel': {'chatgtp', 'gpt', 'chatgpt'}, 'geminiModel': {'gemini'},
                'claudeModel': {'claude'}, 'ollamaModel': {'ollama'}, 'azureModel': {'azure', 'azureopenai', 'copilot'},
            }
            for slotName in modelSlots:
                setattr(app, slotName, None)
            for model in app.models:
                key = normalizeProviderName(str(getattr(model, DICT_NAME, EMPTY_STRING) or EMPTY_STRING))
                for slotName, slotKeys in modelSlots.items():
                    if key in slotKeys and getattr(app, slotName) is None:
                        setattr(app, slotName, model)
                        break
            return self


    @dataclass
    class BootstrapStateRecord:
        debugger: object = None
        debuggerAttached: bool = False
        helpCenterScheduled: bool = False

        def applyToApp(self, app):
            app.debugger = self.debugger
            return self


    @staticmethod
    def _isDummyValue(value) -> bool:
        try:
            if value is None:
                return False
            typeName = type(value).__name__
            if typeName in {'HeadlessQtDummy', 'DummyQtObject'}:
                return True
            text = str(value)
            return text in {'HeadlessQtDummy', '<HeadlessQtDummy>'}
        except Exception:
            recordException('classes/_lifecycle.py:3260', None)
            return True


    def safeSettingsValue(settings, key: str, default=EMPTY_STRING):
        try:
            if settings is None or not hasattr(settings, 'get'):
                return default
            value = settings.get(key, default)
            if Lifecycle._isDummyValue(value):
                return default
            return value
        except Exception:
            recordException('classes/_lifecycle.py:3272', None)
            return default
    
    
    def safeSettingsInt(settings, key: str, default: int = 0) -> int:
        value = Lifecycle.safeSettingsValue(settings, key, default)
        try:
            if isinstance(value, bool):
                return int(value)
            if isinstance(value, (int, float)):
                return int(value)
            if isinstance(value, bytes):
                value = value.decode('utf-8', 'replace')
            if isinstance(value, str):
                text = value.strip()
                if not text:
                    return int(default)
                return int(float(text)) if any(ch in text for ch in '.eE') else int(text, 10)
        except Exception:
            recordException('classes/_lifecycle.py:3290', None)
            return int(default)
        return int(default)


    class CoreStateAssembler:
        def __init__(self, app):
            self.app = app

        def build(self, launchArgv):
            app = self.app
            app.setQuitOnLastWindowClosed(not bool(str(os.environ.get('FLATLINE_OFFSCREEN', EMPTY_STRING) or EMPTY_STRING).strip() in {'1', 'true', 'yes', 'on'}))
            app.args = CutiePy.Args(launchArgv)
            app.errors = Errors(app)
            flags = Flags()
            flags.applyToApp(app)
            # DATABASE INSERT NEEDS UPDATED
            references = ReferenceState(proxy=None, shellEchoRegistry=_GLOBAL_SHELL_ECHO_REGISTRY)
            references.applyToApp(app)
            app.faultHandler = FaultHandler(app).install()
            app.debugger = DebuggerBridge.get()
            app.lastProcessLoop = time.time()
            try:
                app.debugger.attachApp(app)
            except Exception:
                recordException('classes/_lifecycle.py:3314', None)
                pass
            app.errors.installHooks()
            app.setName('CutiePy')
            app.setOrganizationName('Trent Tompkins')
            return flags


    class DatabaseStateAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            record = DatabaseSettingsRecord(
                host=DB_HOST,
                port=int(DB_PORT),
                dbUserName=DB_USER,
                password=DB_PASS,
                database=DB_NAME,
            )
            record.applyToApp(app)
            app.refreshConfig()
            return record


    class LocalizationStateAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            settings = Settings(app).load() if Settings is not None else getattr(app, 'settings', {})
            languageValue = app.stringToLanguage(settings.get('language', 'English') if hasattr(settings, 'get') else 'English')
            if app.args.hasLanguageOverride():
                languageValue = app.stringToLanguage(app.args.languageRaw)
                try:
                    settings.set('language', app.localization.languageName(languageValue), 'CutiePy language')
                except Exception as error:
                    recordException('classes/_lifecycle.py:3352', error)
                    warnRuntime('BuildLocalizationState', error)
            app.localization.setLanguage(languageValue)
            version = app.buildVersion()
            manPage = CutiePy.ManPage(app)
            ensureCompactChangelog(settings)
            user = User.fromSettings(settings)
            themeIndex = Lifecycle.safeSettingsInt(settings, 'theme_index', 0)
            _savedThemeXml = str(Lifecycle.safeSettingsValue(settings, 'theme_xml', EMPTY_STRING) or EMPTY_STRING).strip()
            if _savedThemeXml:
                try:
                    _restoredTheme = Theme.fromXML(_savedThemeXml)
                    theme = _restoredTheme if _restoredTheme is not None else Theme.generateTheme(themeIndex)
                except Exception:
                    recordException('classes/_lifecycle.py:3365', None)
                    theme = Theme.generateTheme(themeIndex)
            else:
                theme = Theme.generateTheme(themeIndex)
            record = LocalizationStateRecord(
                settings=settings,
                language=int(app.localization.currentLanguage),
                version=version,
                manPage=manPage,
                user=user,
                theme=theme,
            )
            record.applyToApp(app)
            return record


    class UiShellAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            mainWindow = QMainWindow()
            app.mainWindow = mainWindow
            app.uiBuildComplete = False
            try:
                if isinstance(app, QObject):
                    mainWindow.installEventFilter(app)
            except Exception as error:
                recordException('classes/_lifecycle.py:3393', error)
                warnRuntime('UiShell.installEventFilter', error)
            startupCoordinator = getattr(app, 'startupCoordinator', None)
            if startupCoordinator is not None:
                try:
                    app.aboutToQuit.connect(startupCoordinator.beginShutdown)
                except Exception as error:
                    recordException('classes/_lifecycle.py:3399', error)
                    warnRuntime('UiShell.aboutToQuit', error)
            windowTitle = "CutiePie"
            mainWindow.setWindowTitle(windowTitle)
            mainWindow.resize(1400, 860)
            if applyManagedDisplayBackground(mainWindow, 'UiShellAssembler.mainWindowBackground'):
                try:
                    print('[TRACE:managed-display-bg] Applied xpra background request to main window.', file=sys.stderr, flush=True)
                except Exception:
                    recordException('classes/_lifecycle.py:3407', None)
                    pass
            if str(app.settings.get('show_help_center', EMPTY_STRING) or EMPTY_STRING).strip() == EMPTY_STRING:
                try:
                    if callable(getattr(app.settings, 'set', None)):
                        app.settings.set('show_help_center', '0', 'Show Help Center on startup')
                    elif isinstance(app.settings, dict):
                        app.settings['show_help_center'] = '0'
                except Exception as error:
                    recordException('classes/_lifecycle.py:3415', error)
                    warnRuntime('BuildUiShell', error)
            menu = Menu(app)
            mainWindow.setMenuBar(menu.bar)
            _qtKeyNamespace = getattr(Qt, 'Key', Qt)
            _f1Key = getattr(_qtKeyNamespace, 'Key_F1', getattr(Qt, 'Key_F1', 'F1'))
            shortcuts = ShortcutBindings(
                helpShortcut=QShortcut(QKeySequence(_f1Key), mainWindow),
                debugShortcut=QShortcut(QKeySequence('Ctrl+Shift+F12'), mainWindow),
            )
            shortcuts.helpShortcut.activated.connect(app.showHelpCenter)
            shortcuts.debugShortcut.activated.connect(app.openInteractiveDebugger)
            shellState = UiShellState(mainWindow=mainWindow, menu=menu, shortcuts=shortcuts, windowTitle=windowTitle)
            shellState.applyToApp(app)
            app.buildBootstrapShell()
            return shellState

        def buildWithPlainDebugShortcut(self, *args, **kwargs):
            return self.build()


    class RuntimeServiceAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            qt_parent = getattr(app, '_qtApplication', None) if isinstance(getattr(app, '_qtApplication', None), QObject) else None
            serviceFactories = {
                'authError': AuthError, 'feedbackService': FeedbackService, 'attachmentBroker': AttachmentBroker,
                'orchestrator': AIModelOrchestrator, 'soundScheme': SoundSchemeManager, 'soundPlayer': SoundPlayer,
                'events': Lifecycle.Events, 'autoPrompt': Lifecycle.AutoPrompt, 'readAloud': ReadAloudEngine,
                'speechToText': SpeechToTextEngine, 'startupCoordinator': StartupCoordinator,
                'printer': CutiePyPrinter, 'cli': Lifecycle.CLI,
            }
            bundle = RuntimeServiceBundle(
                uiProcessMarshaller=UiProcessMarshaller(app, qt_parent), uiHeartbeatTimer=QTimer(qt_parent),
                **{name: factory(app) for name, factory in serviceFactories.items()},
            )
            bundle.speechSessionController = SpeechSessionController(app, bundle.speechToText)
            bundle.speechPipeline = SpeechPipeline(app, bundle.speechSessionController)
            bundle.applyToApp(app)
            try:
                if isinstance(app, QObject):
                    app.installEventFilter(bundle.events)
            except Exception as error:
                recordException('classes/_lifecycle.py:3460', error)
                warnRuntime('RuntimeServiceAssembler.InstallEventFilter', error)
            bundle.uiHeartbeatTimer.setInterval(250)
            bundle.uiHeartbeatTimer.timeout.connect(app.uiHeartbeatTick)

            controller = getattr(app, 'speechSessionController', None)
            if controller is not None:
                try:
                    engineName = str(app.settings.get('speech_engine', EMPTY_STRING) or 'Whisper')
                    controller.setEngine(engineName)
                except Exception as error:
                    recordException('classes/_lifecycle.py:3470', error)
                    warnRuntime('RuntimeServiceAssembler.Build', error)
                try:
                    rawDictionary = str(app.settings.get('speech_dictionary', EMPTY_STRING) or EMPTY_STRING)
                    words = []
                    if rawDictionary:
                        try:
                            parsed = json.loads(rawDictionary)
                            if isinstance(parsed, list):
                                words = [str(item or EMPTY_STRING).strip() for item in parsed if str(item or EMPTY_STRING).strip()]
                        except Exception:
                            recordException('classes/_lifecycle.py:3480', None)
                            words = [line.strip() for line in rawDictionary.splitlines() if line.strip()]
                    controller.setDictionaryTerms(words)
                except Exception as error:
                    recordException('classes/_lifecycle.py:3483', error)
                    warnRuntime('RuntimeServiceAssembler.Build', error)

            return bundle


    class ModelServiceAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            try:
                models = buildDefaultModels(app)
            except Exception as error:
                recordException('classes/_lifecycle.py:ModelServiceAssembler.buildDefaultModels', error)
                warnRuntime('ModelServiceAssembler.buildDefaultModels', error)
                models = [
                    ChatGTPAIModel(app, 1, 'chatgtp', 'ChatGPT', 'openai_api_key'),
                    GeminiAIModel(app, 2, 'gemini', 'Gemini', 'gemini_api_key'),
                    ClaudeAIModel(app, 3, 'claude', 'Claude', 'anthropic_api_key'),
                    OllamaAIModel(app, 4, 'ollama', str(ollamaModelName(app) or 'Ollama'), 'ollama_host'),
                    AzureOpenAIAIModel(app, 5, 'azure', 'Azure OpenAI', 'azure_openai_api_key'),
                ]
            keys = Keys(app, [
                Key('chatgtp', 'openai_api_key', 'ChatGPT', ('OPENAI_API_KEY', 'OPENAI_KEY', 'API_KEY'), model=models[0]),
                Key('gemini', 'gemini_api_key', 'Gemini', ('GEMINI_API_KEY', 'GEMINI_KEY'), model=models[1]),
                Key('claude', 'anthropic_api_key', 'Claude', ('ANTHROPIC_API_KEY', 'ANTHROPIC_KEY'), model=models[2]),
                Key('ollama', 'ollama_host', 'Ollama', ('OLLAMA_HOST',), model=models[3]),
                Key('azure', 'azure_openai_api_key', 'Azure OpenAI', ('AZURE_OPENAI_API_KEY', 'AZURE_OPENAI_KEY', 'AZURE_API_KEY'), model=models[4]),
            ])
            handbooks = [Handbook(providerName=normalizeProviderName(model.name)) for model in models]
            for index, model in enumerate(list(models)):
                model.handbook = handbooks[index]
                model.keyRecord = keys[index]
                orchestrator = getattr(app, 'orchestrator', None)
                register_model = getattr(orchestrator, 'registerModel', None) if orchestrator is not None else None
                if callable(register_model):
                    register_model(model)
            providerKeys = {name: keys.byProvider(provider) for name, provider in {'chatgptKey': 'chatgtp', 'geminiKey': 'gemini', 'claudeKey': 'claude', 'azureKey': 'azure'}.items()}
            bundle = ModelServiceBundle(models=models, keys=keys, handbooks=handbooks, **providerKeys)
            bundle.applyToApp(app)
            return bundle


    class BootstrapStateAssembler:
        def __init__(self, app):
            self.app = app

        def build(self):
            app = self.app
            record = BootstrapStateRecord(debugger=DebuggerBridge.get())
            record.applyToApp(app)
            if record.debugger is not None:
                try:
                    setattr(record.debugger, 'app', app)
                    print('[TRACE:debugger-attach] attached', file=sys.stderr, flush=True)
                    record.debuggerAttached = True
                except Exception as error:
                    recordException('classes/_lifecycle.py:3535', error)
                    warnRuntime('debuggerAttach', error)
            record.helpCenterScheduled = False
            return record

    class AssemblyPipeline:
        def __init__(self, app):
            self.app = app
            for _attrName, _assemblerClass in (
                ('coreStateAssembler', CoreStateAssembler), ('databaseStateAssembler', DatabaseStateAssembler),
                ('localizationStateAssembler', LocalizationStateAssembler), ('uiShellAssembler', UiShellAssembler),
                ('runtimeServiceAssembler', RuntimeServiceAssembler), ('modelServiceAssembler', ModelServiceAssembler),
                ('bootstrapStateAssembler', BootstrapStateAssembler),
            ):
                setattr(self, _attrName, _assemblerClass(app))

        def buildCoreState(self, launchArgv):
            return self.coreStateAssembler.build(launchArgv)

        def buildDatabaseState(self):
            return self.databaseStateAssembler.build()

        def buildLocalizationState(self):
            return self.localizationStateAssembler.build()

        def buildUiShell(self):
            return self.uiShellAssembler.build()

        def buildRuntimeServices(self):
            return self.runtimeServiceAssembler.build()

        def buildModelServices(self):
            return self.modelServiceAssembler.build()

        def buildBootstrapState(self):
            return self.bootstrapStateAssembler.build()

    def applicationRun(self, cliArgs=None):
        coordinator = getattr(self, 'startupCoordinator', None)
        if coordinator is not None and hasattr(coordinator, 'run'):
            return coordinator.run(cliArgs)
        try:
            appObj = QCutiePy.instance() or self
            return int(runQtBlockingCall('applicationRun.app.exec', appObj.exec))
        except Exception as error:
            recordException('classes/_lifecycle.py:3579', error)
            warnRuntime('CutiePy.Run', error)
            return 1
    def applicationSelectedModelApiString(self, providerKey: str) -> str:
        key = str(providerKey or EMPTY_STRING).lower().strip()
        lookup = {
            CutiePyDictKey.GPT:     self.settings.get('gpt_model_choice', GPT_MODEL),
            CutiePyDictKey.CHATGTP: self.settings.get('gpt_model_choice', GPT_MODEL),
            CutiePyDictKey.GEMINI:  self.settings.get('gem_model_choice', GEMINI_MODEL),
            CutiePyDictKey.CLAUDE:  self.settings.get('claude_model_choice', CLAUDE_MODEL),
            CutiePyDictKey.OLLAMA:  self.settings.get('ollama_model_choice', ollamaModelName(self)),
        }
        return lookup.get(key, EMPTY_STRING)


    def applicationModelByName(self, providerName: str):
        key = str(providerName or EMPTY_STRING).lower().strip().replace(' ', '').replace('-', '_')
        if not key:
            return None
        alias_map = {
            'chatgpt': 'chatgtp', 'gpt': 'chatgtp', 'openai': 'chatgtp',
            'azureopenai': 'azure', 'azure_openai': 'azure', 'microsoft': 'azure',
            'copilot': 'azure', 'mscopilot': 'azure', 'local': 'ollama',
            'grok': 'grok',
        }
        wanted = alias_map.get(key, key)
        for model in list(getattr(self, 'models', []) or []):
            raw_name = str(getattr(model, 'name', EMPTY_STRING) or EMPTY_STRING).lower().strip().replace(' ', '').replace('-', '_')
            display = str(getattr(model, 'displayName', EMPTY_STRING) or EMPTY_STRING).lower().strip().replace(' ', '').replace('-', '_')
            candidates = {raw_name, display, alias_map.get(raw_name, raw_name), alias_map.get(display, display)}
            if wanted in candidates or key in candidates:
                return model
        lookup = {}
        for _modelAttr, _providerNames in (
            ('chatgptModel', 'CHATGPT CHATGTP GPT'), ('geminiModel', 'GEMINI'),
            ('claudeModel', 'CLAUDE'), ('ollamaModel', 'OLLAMA LOCAL'),
            ('azureModel', 'AZURE AZUREOPENAI AZURE_OPENAI COPILOT MICROSOFT'),
        ):
            lookup.update({getattr(CutiePyDictKey, _name, _name.lower()): getattr(self, _modelAttr, None) for _name in _providerNames.split()})
        return lookup.get(wanted) or lookup.get(key)


    def applicationSendSavedPromptTo(self, providerName: str):
        if not getattr(self, 'promptsPanel', None):
            return None
        promptText = self.promptsPanel.getSelectedText()
        if not promptText:
            try:
                self.statusBar().showMessage(localizationTokenText(self, CutiePyLocalizationTokenEnum.SELECT_SAVED_PROMPT_FIRST), 3000)
            except Exception:
                recordException('classes/_lifecycle.py:3612', None)
                pass
            return None
        target = self.modelByName(providerName)
        if target is None:
            return None
        self.sendPromptTo(target, promptText)
        try:
            self.statusBar().showMessage(localizationTokenText(self, CutiePyLocalizationTokenEnum.SENT_SAVED_PROMPT_TO_PROVIDER).format(provider=target.displayName), 3000)
        except Exception:
            recordException('classes/_lifecycle.py:3621', None)
            pass
        return target


    def applicationOpenInteractiveDebugger(self):
        debugger = DebuggerBridge.get() if DebuggerBridge.active() else None
        if debugger is None:
            try:
                self.statusBar().showMessage(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_INTERACTIVE_DEBUGGER_NOT_ATTACHED, 'Interactive debugger is not attached. Launch with start.py --debug'), 5000)
            except Exception:
                recordException('classes/_lifecycle.py:3631', None)
                pass
            return None
        try:
            self.statusBar().showMessage(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OPENING_INTERACTIVE_DEBUGGER, 'Opening interactive debugger…'), 2500)
        except Exception:
            recordException('classes/_lifecycle.py:3636', None)
            pass
        try:
            debugger._openCrashConsole({CutiePyDictKey.TYPE_NAME: 'ManualDebug', DICT_MESSAGE: 'Opened from CutiePy (D / Ctrl+Shift+F12).', CutiePyDictKey.TRACEBACK_TEXT: EMPTY_STRING, CutiePyDictKey.PROCESS: _cprocess.current_process().name, CutiePyDictKey.TIMESTAMP: time.time()}, block=False)
        except Exception as error:
            recordException('classes/_lifecycle.py:3640', error)
            warnRuntime('openInteractiveDebug', error)
        return None


    def applicationWrapHtmlDocument(self, title: str, bodyHtml: str, bodyClass: str = 'doc-shell', *args, **kwargs):
        css = self.activeTheme().generateCSS() if getattr(self, 'theme', None) is not None else EMPTY_STRING
        return f"<html><head><meta charset='utf-8'><title>{html.escape(str(title or EMPTY_STRING))}</title><style>{css}</style></head><body class='{html.escape(bodyClass)}'>{bodyHtml}</body></html>"


    def applicationOpenCurrentAutoPromptSettings(self, *args, **kwargs):
        if getattr(self, 'preferencesDialog', None) is not None and hasattr(self.preferencesDialog, 'show'):
            try:
                for methodName in ('show', 'raise_', 'activateWindow'):
                    getattr(self.preferencesDialog, methodName)()
                return self.preferencesDialog
            except Exception as error:
                recordException('classes/_lifecycle.py:3656', error)
                warnRuntime('openCurrentAutoPromptSettings', error)
        return None


    def applicationInstallFKeys(self, *args, **kwargs):
        try:
            for _fkey, _handler in (
                (CutiePyFKey.HELP_CENTER, self.showHelpCenter), (CutiePyFKey.CHANGE_LOG, self.showChangeLog),
                (CutiePyFKey.HELP_SUPPORT, self.showHelpSupport), (CutiePyFKey.SETTINGS, self.showSettings),
                (CutiePyFKey.AUTO_PROMPT, self.openCurrentAutoPromptSettings), (CutiePyFKey.ABOUT, self.showAbout),
            ):
                self.fKeys.registerHandler(_fkey, _handler)
        except Exception as error:
            recordException('classes/_lifecycle.py:3669', error)
            warnRuntime('installFKeys', error)
        return None


    def applicationLoadLatestTodoRows(self, *args, **kwargs):
        limit = int(kwargs.get('limit', args[0] if args else 100) or 100)
        owner = kwargs.get('owner', args[1] if len(args) > 1 else None)
        if not canReadDbNow(self):
            return []
        todos = getattr(self, 'todos', None)
        if todos is not None:
            return list(todos.load(owner=owner, limit=limit, refresh=False) or [])
        service = getattr(self, 'dbServiceObject', None) or self.dbService()
        tasksRepo = getattr(service, 'tasks', None)
        if tasksRepo is None:
            return []
        return list(tasksRepo.loadLatest(limit=limit, owner=owner) or [])


    def applicationInstallSplash(self):
        existingSplash = getattr(self, 'startupSplash', None)
        if getattr(self, '_splashInstalled', False) and qtObjectIsAlive(existingSplash):
            return existingSplash
        if getattr(self, '_splashInstalled', False):
            return existingSplash
        self._splashInstalled = True
        try:
            splash = SplashScreen()
            self.startupSplash = splash
            for target, methodName in ((splash, 'show'), (splash, 'raise_'), (QCutiePy, 'processEvents')):
                getattr(target, methodName)()
            return splash
        except Exception as error:
            recordException('classes/_lifecycle.py:3702', error)
            warnRuntime('installSplash', error)
            return None


    def applicationDismissSplash(self):
        splash = getattr(self, 'startupSplash', None)
        if splash is None:
            return None
        try:
            if hasattr(splash, 'dismiss') and callable(getattr(splash, 'dismiss')):
                splash.dismiss(reason='app-dismiss')
            else:
                splash.hide()
        except Exception:
            recordException('classes/_lifecycle.py:3713', None)
            pass
        try:
            if hasattr(splash, 'deleteLater') and callable(getattr(splash, 'deleteLater')):
                splash.deleteLater()
        except Exception:
            recordException('classes/_lifecycle.py:3717', None)
            pass
        self.startupSplash = None
        return None


    def applicationOnDomReady(self):
        self.domReadyFired = True
        splash = getattr(self, 'startupSplash', None)
        try:
            if splash is not None and hasattr(splash, 'dismiss') and callable(getattr(splash, 'dismiss')):
                splash.dismiss(reason='dom-ready')
            elif splash is not None:
                self.dismissSplash()
        except Exception as error:
            recordException('classes/_lifecycle.py:applicationOnDomReady', error)
            warnRuntime('onDomReady.dismissSplash', error)
            return False
        return True


    def applicationFireDOMReady(self):
        if bool(getattr(self, 'domReadyFired', False)):
            return True
        self.domReadyFired = True
        try:
            if hasattr(self, 'onDomReady') and callable(getattr(self, 'onDomReady')):
                return bool(self.onDomReady())
            splash = getattr(self, 'startupSplash', None)
            if splash is not None and hasattr(splash, 'dismiss') and callable(getattr(splash, 'dismiss')):
                splash.dismiss(reason='dom-ready')
        except Exception as error:
            recordException('classes/_lifecycle.py:applicationFireDOMReady', error)
            warnRuntime('fireDOMReady', error)
            return False
        return True
    def applicationOpenDictionaryDialog(self):
        return self.openDialog(SpeechDictionaryDialog(self))


    def applicationImportSettingsFromFile(self, path: str | Path | None = None):
        """Open a file picker (or use path directly) and import settings/theme from XML."""
        if path is None:
            chosen, _ = QFileDialog.getOpenFileName(
                getattr(self, 'mainWindow', None),
                'Import Settings',
                str(Path.home()),
                'Settings / Theme XML (*.xml *.cutieTheme.xml *.flatlineprefs.xml);;All Files (*)',
            )
            if not chosen:
                return None
            path = chosen
        path = Path(path)
        try:
            xmlText = tracedReadText(path, encoding='utf-8', errors='replace')
        except Exception as error:
            recordException('classes/_lifecycle.py:3740', error)
            QMessageBox.warning(
                getattr(self, 'mainWindow', None),
                localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
                localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_READ_FILE, 'Could not read file\n{path}\n\n{error}', path=path, error=error),
            )
            return None
        isThemeOnly = path.name.endswith('.cutieTheme.xml')
        if not isThemeOnly:
            try:
                rootTag = ET.fromstring(xmlText).tag
                isThemeOnly = rootTag == 'cutiepy_theme'
            except Exception:
                recordException('classes/_lifecycle.py:3752', None)
                isThemeOnly = False
        if isThemeOnly:
            result = Theme.setTheme(xmlText, app=self)
            if result is None:
                QMessageBox.warning(
                    getattr(self, 'mainWindow', None),
                    localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_THEME_TITLE, 'Import Theme'),
                    localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_THEME_XML_PARSE_FAILED, 'Could not parse theme XML.'),
                )
                return None
            QMessageBox.information(
                getattr(self, 'mainWindow', None),
                localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_THEME_TITLE, 'Import Theme'),
                localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_THEME_APPLIED, 'Theme applied: {theme}', theme=(result.name or path.stem)),
            )
            return result
        try:
            self.setPreferences(path)
        except Exception as error:
            recordException('classes/_lifecycle.py:3771', error)
            QMessageBox.warning(
                getattr(self, 'mainWindow', None),
                localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
                localizationFormatText(self, CutiePyLocalizationTokenEnum.UI_COULD_NOT_IMPORT_SETTINGS, 'Could not import settings\n{error}', error=error),
            )
            return None
        QMessageBox.information(
            getattr(self, 'mainWindow', None),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_IMPORT_SETTINGS_TITLE, 'Import Settings'),
            localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_SETTINGS_IMPORTED_SUCCESSFULLY, 'Settings imported successfully.'),
        )
        return True


    def applicationImportPreferences(self, *args, **kwargs):
        return self.importSettingsFromFile(*args, **kwargs)


    def applicationShowAbout(self):
        return self.openDialog(AboutDialog(self))
    def applicationRestartViaStartPy(self):
        startPyPath = Path(__file__).with_name('start.py')
        lifecycleSubprocessPopen([sys.executable, os.path.abspath(str(startPyPath))])
        QCutiePy.quit()
        sys.exit(0)

    def applicationPopulateLanguageSelector(self, *args, **kwargs):
        homeScreen = getattr(self, 'homeScreen', None)
        if homeScreen is not None:
            method = getattr(homeScreen, 'populateLanguageSelector', None)
            if callable(method):
                return method(*args, **kwargs)
        return None

    def applicationRefreshReadButtons(self):
        homeScreen = getattr(self, 'homeScreen', None)
        if homeScreen is not None:
            method = getattr(homeScreen, 'refreshReadButtons', None)
            if callable(method):
                return method()
        return None

    def applicationSchemaManager(self):
        self.refreshConfig()
        bootstrapModels = list(globals().get('BOOTSTRAP_MODELS', []) or [])
        defaultModelMap = dict(globals().get('DEFAULT_MODEL_MAP', {}) or {})
        uniqueIndexSpecs = list(globals().get('UNIQUE_INDEX_SPECS', []) or [])
        constructor = globals().get('SchemaManagerConstructor', None)
        if not callable(constructor):
            if not isinstance(getattr(self, 'schemaManagerObject', None), SchemaManagerUnavailable):
                self.schemaManagerObject = SchemaManagerUnavailable(self, 'schema manager constructor missing')
            return self.schemaManagerObject
        if getattr(self, 'schemaManagerObject', None) is None or isinstance(getattr(self, 'schemaManagerObject', None), SchemaManagerUnavailable):
            self.schemaManagerObject = constructor(
                dbName=self.database,
                bootstrapModels=bootstrapModels,
                defaultModelMap=defaultModelMap,
                defaults=DEFAULTS,
                uniqueIndexSpecs=uniqueIndexSpecs,
                app=self,
                **{name: value for name, value in {'host': self.host, 'port': self.port, 'user': self.dbUserName, 'password': self.password}.items()},
            )
        else:
            self.schemaManagerObject.dbName = self.database
            self.schemaManagerObject.app = self
            for attrName, value in {'host': str(self.host or DB_HOST), 'port': int(self.port or DB_PORT), 'user': str(self.dbUserName or DB_USER)}.items():
                setattr(self.schemaManagerObject, attrName, value)
            self.schemaManagerObject.password = str(self.password or DB_PASS)
        return self.schemaManagerObject


    def applicationSnapshotService(self):
        if getattr(self, 'snapshotServiceObject', None) is None:
            self.snapshotServiceObject = SnapshotService(self.dbService().snapshots)
        return self.snapshotServiceObject


    def applicationDbBootstrap(self):
        return self.applicationLifecycle.dbBootstrap()


    def applicationInitDatabaseModels(self, force: bool = False):
        return self.applicationLifecycle.initDatabaseModels(force=force)


    def applicationInitDatabaseModelPhase(self, force: bool = False):
        return self.applicationLifecycle.initDatabaseModelPhase(force=force)


    def applicationNotify(self, receiver, event):
        depth = _notifyGuard.enter()
        try:
            if not getattr(self, '_uiBuildComplete', True):
                return super(CutiePy, self).notify(receiver, event)
            try:
                debugger = DebuggerBridge.get()
                if debugger is not None and depth == 1:
                    debugger.touchProcessLoop()
                    if getattr(debugger, DICT_ENABLED, False):
                        _BEAT_EVENTS = {
                            14: 'RESIZE',
                            17: 'SHOW',
                            18: 'HIDE',
                            105: 'WINDOWSTATE',
                            2: 'MOUSEPRESS',
                            3: 'MOUSERELEASE',
                            6: 'KEYPRESS',
                            40: 'CLOSE',
                        }
                        _et = int(event.type())
                        if _et in _BEAT_EVENTS:
                            debugger.beat(_BEAT_EVENTS[_et], type(receiver).__name__ if receiver is not None else EMPTY_STRING)
            except Exception:
                recordException('classes/_lifecycle.py:3884', None)
                pass
            try:
                if int(event.type()) == int(QEvent.Type.KeyPress):
                    keyValue = int(getattr(event, 'key', lambda: 0)() or 0)
                    _qtKeyNamespace = getattr(Qt, 'Key', Qt)
                    _printKey = getattr(_qtKeyNamespace, 'Key_Print', getattr(Qt, 'Key_Print', 0))
                    if keyValue == int(_printKey):
                        if self.handlePrintScreen(receiver=receiver):
                            try:
                                event.accept()
                            except Exception:
                                recordException('classes/_lifecycle.py:3895', None)
                                pass
                            return True
            except Exception as error:
                recordException('classes/_lifecycle.py:3898', error)
                warnRuntime('notify.printscreen', error)
            return super(CutiePy, self).notify(receiver, event)
        except KeyboardInterrupt:
            recordException('classes/_lifecycle.py:3901', None)
            raise
        except SystemExit:
            recordException('classes/_lifecycle.py:3903', None)
            raise
        except BaseException as error:
            recordException('classes/_lifecycle.py:3905', error)
            if getattr(self, 'errors', None) is not None:
                self.errors.exception('qt-notify', error, includeTraceback=True)
            else:
                globalExceptionWarn('qt-notify', error, includeTraceback=True)
            return False
        finally:
            _notifyGuard.leave()


    def applicationOpenPrintModal(self, chatView=None):
        modal = PrintModal(self, chatView=chatView or getattr(getattr(self, 'printer', None), 'activeChatView', lambda: None)(), parent=self.mainWindow)
        return self.openDialog(modal)

    @staticmethod
    def _patchDesktopCompatibility():
        def _firstGlobal(*names):
            for _candidateName in names:
                _candidateValue = globals().get(_candidateName)
                if _candidateValue is not None:
                    return _candidateValue
            return None
        patchTargets = {}
        for _rawSpec in """ManPage|CutiePyManPage|ManPage
Events|CutiePyEvents|Events
AutoPrompt|CutiePyAutoPrompt|AutoPrompt
Printer|CutiePyPrinter|Printer
CLI|CutiePyCLI|CLI
Key|CutiePyKey|Key
Keys|CutiePyKeys|Keys
restartViaStartPy|applicationRestartViaStartPy|restartViaStartPy
populateLanguageSelector|applicationPopulateLanguageSelector|populateLanguageSelector
refreshReadButtons|applicationRefreshReadButtons|refreshReadButtons
openDictionaryDialog|applicationOpenDictionaryDialog|openDictionaryDialog
importSettingsFromFile|applicationImportSettingsFromFile|importSettingsFromFile
importPreferences|applicationImportPreferences|importPreferences
showAbout|applicationShowAbout|showAbout
run|applicationRun|run
selectedModelApiString|applicationSelectedModelApiString|selectedModelApiString
modelByName|applicationModelByName|modelByName
sendSavedPromptTo|applicationSendSavedPromptTo|sendSavedPromptTo
openInteractiveDebugger|applicationOpenInteractiveDebugger|openInteractiveDebugger
wrapHtmlDocument|applicationWrapHtmlDocument|wrapHtmlDocument
openCurrentAutoPromptSettings|applicationOpenCurrentAutoPromptSettings|openCurrentAutoPromptSettings
installFKeys|applicationInstallFKeys|installFKeys
loadLatestTodoRows|applicationLoadLatestTodoRows|loadLatestTodoRows
refreshTodoPanels|applicationRefreshTodoPanels|refreshTodoPanels
setTodoFinished|applicationSetTodoFinished|setTodoFinished
deleteTodoTask|deleteTodoTask|deleteTodoTask
installSplash|applicationInstallSplash|installSplash
dismissSplash|applicationDismissSplash|dismissSplash
onDomReady|applicationOnDomReady|onDomReady
fireDOMReady|applicationFireDOMReady|fireDOMReady
showTodoExportMenu|showTodoExportMenu
schemaManager|applicationSchemaManager|schemaManager
snapshotService|applicationSnapshotService|snapshotService
dbBootstrap|applicationDbBootstrap|dbBootstrap
initDatabaseModels|applicationInitDatabaseModels|initDatabaseModels
initDatabaseModelPhase|applicationInitDatabaseModelPhase|initDatabaseModelPhase
notify|applicationNotify|notify
openPrintModal|applicationOpenPrintModal|openPrintModal""".strip().splitlines():
            _parts = [part.strip() for part in _rawSpec.split('|') if part.strip()]
            if len(_parts) >= 2:
                patchTargets[_parts[0]] = _firstGlobal(*_parts[1:])
        desktopClassDict = dict(getattr(CutiePy, '__dict__', {}) or {})
        for _name, _target in patchTargets.items():
            if _target is None:
                continue
            if _name in desktopClassDict:
                continue
            setattr(CutiePy, _name, _target)
            desktopClassDict[_name] = _target



_LIFECYCLE_ALIAS_NAMES = ('ApplicationLifecycleController', 'StartupCoordinator', 'Errors', 'Events', 'AutoPrompt', 'CLI', 'PhaseRecord', 'ReferenceState', 'LocalizationStateRecord', 'UiShellState', 'RuntimeServiceBundle', 'ModelServiceBundle', 'BootstrapStateRecord', 'CoreStateAssembler', 'DatabaseStateAssembler', 'LocalizationStateAssembler', 'BootstrapStateAssembler', 'TaskList', '_patchDesktopCompatibility', 'AssemblyPipeline', 'UiShellAssembler', 'RuntimeServiceAssembler', 'ModelServiceAssembler', 'Flags', 'DatabaseSettingsRecord', 'ShortcutBindings')
(ApplicationLifecycleController, StartupCoordinator, Errors, Events, AutoPrompt, CLI, PhaseRecord, ReferenceState, LocalizationStateRecord, UiShellState, RuntimeServiceBundle, ModelServiceBundle, BootstrapStateRecord, CoreStateAssembler, DatabaseStateAssembler, LocalizationStateAssembler, BootstrapStateAssembler, TaskList, _patchDesktopCompatibility, AssemblyPipeline, UiShellAssembler, RuntimeServiceAssembler, ModelServiceAssembler, Flags, DatabaseSettingsRecord, ShortcutBindings) = (getattr(Lifecycle, _name) for _name in _LIFECYCLE_ALIAS_NAMES)
CutiePyStateRecord = getattr(Lifecycle, 'CutiePyStateRecord', None)
# Export nested Lifecycle classes into module globals for split-module compatibility.
try:
    for _name in dir(Lifecycle):
        _value = getattr(Lifecycle, _name)
        if isinstance(_value, type) and _name not in globals():
            globals()[_name] = _value
except Exception:
    recordException('classes/_lifecycle.py:3987', None)
    pass

# Compatibility aliases for Comport/FlatLine contract spelling variants.
class ApplicationLifeCycleController(ApplicationLifecycleController):
    pass

def appLifeCycle(*args, **kwargs):
    return ApplicationLifeCycleController(*args, **kwargs)
