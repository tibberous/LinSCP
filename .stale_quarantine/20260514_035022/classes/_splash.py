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
from ._fileio import tracedOpen

_EARLY_ARGV = [str(token or "").strip().lower() for token in list(sys.argv or [])[1:] if str(token or "").strip()]
if any(token in {"--debugger-query-surfaces", "-debugger-query-surfaces", "/debugger-query-surfaces", "debugger-query-surfaces"} for token in _EARLY_ARGV):
    print("heartbeat vardump poll debugger-exec-command debugger-cron-command accepts-proxy")
    raise SystemExit(0)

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
    recordException('classes/_splash.py:39', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]
try:
    from PySide6.QtCore import Signal, QTimer, Qt, QRect
    from PySide6.QtGui import QPixmap, QColor, QPainter, QLinearGradient, QBrush, QFont, QPen, QGuiApplication
    from PySide6.QtWidgets import QWidget, QFrame, QLabel, QFormLayout, QLineEdit, QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QProgressBar, QDialog, QApplication
    class _CutieSplashAppProxy:
        @staticmethod
        def instance(*args, **kwargs):
            return QApplication.instance()
        @staticmethod
        def primaryScreen(*args, **kwargs):
            return QGuiApplication.primaryScreen()
        @staticmethod
        def processEvents(*args, **kwargs):
            app = QApplication.instance()
            if app is not None:
                return app.processEvents(*args, **kwargs)
            return None
    QCutiePy = _CutieSplashAppProxy
except Exception:
    recordException('classes/_splash.py:53', None)
    class _DummySignal:
        def connect(self, *args, **kwargs): return None
        def emit(self, *args, **kwargs): return None
    class _SignalFactory:
        def __call__(self, *args, **kwargs): return _DummySignal()
    Signal = _SignalFactory()
    class QTimer:
        @staticmethod
        def singleShot(*args, **kwargs):
            cb = args[-1] if args else None
            if callable(cb):
                try: cb()
                except Exception:
                    recordException('classes/_splash.py:66', None)
                    pass
    class Qt:
        class WindowType:
            FramelessWindowHint = 0
            WindowStaysOnTopHint = 0
            Tool = 0
        class AspectRatioMode:
            KeepAspectRatioByExpanding = 0
        class TransformationMode:
            SmoothTransformation = 0
        class AlignmentFlag:
            AlignHCenter = 0
            AlignLeft = 0
            AlignVCenter = 0
    class QRect:
        def __init__(self,*args,**kwargs): pass
    class _QtDummy:
        def __init__(self,*args,**kwargs): pass
        def __getattr__(self, name):
            return self
        def __call__(self,*args,**kwargs):
            return None
    QPixmap = QColor = QPainter = QLinearGradient = QBrush = QFont = QPen = QGuiApplication = _QtDummy
    class QWidget:
        def __init__(self,*args,**kwargs): pass
    class QFrame(QWidget):
        class Shape:
            NoFrame = 0
    class QLabel(QWidget):
        def setWordWrap(self,*args,**kwargs): return None
        def setText(self,*args,**kwargs): return None
    class QFormLayout:
        def addRow(self,*args,**kwargs): return None
    class QLineEdit(QWidget):
        class EchoMode:
            Password = 0
        def setEchoMode(self,*args,**kwargs): return None
        def text(self): return ''
    class QCheckBox(QWidget):
        def __init__(self,*args,**kwargs): self.toggled=_DummySignal()
        def isChecked(self): return False
    class QHBoxLayout:
        def addWidget(self,*args,**kwargs): return None
        def addStretch(self,*args,**kwargs): return None
    class QPushButton(QWidget):
        def __init__(self,*args,**kwargs): self.clicked=_DummySignal()
        def setEnabled(self,*args,**kwargs): return None
    class QVBoxLayout(QHBoxLayout):
        def _returnNone(self,*args,**kwargs): return None
        setContentsMargins = setSpacing = addLayout = _returnNone
    class QProgressBar(QWidget):
        def setRange(self,*a,**k): return None
        def setValue(self,*a,**k): return None
        def setTextVisible(self,*a,**k): return None
        def setFixedHeight(self,*a,**k): return None
    class QDialog(QWidget):
        def setModal(self,*a,**k): return None
        def exec(self,*a,**k): return 0
    class QApplication(_QtDummy):
        @staticmethod
        def instance(*args, **kwargs): return None
    class _CutieSplashAppProxy:
        @staticmethod
        def instance(*args, **kwargs): return None
        @staticmethod
        def primaryScreen(*args, **kwargs): return None
        @staticmethod
        def processEvents(*args, **kwargs): return None
    QCutiePy = _CutieSplashAppProxy

class DialogBase(QWidget):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self.accepted = _DummySignal() if '_DummySignal' in globals() else None
    def createRootLayout(self, *args, **kwargs):
        return QVBoxLayout()

def dbWarn(*args, **kwargs):
    return None


def _setGradientStops(gradient, stops):
    for position, colorArgs in stops:
        gradient.setColorAt(float(position), QColor(*colorArgs))
    return gradient

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING

def _dbEnvValue(name: str, default=EMPTY_STRING):
    return os.environ.get('FLATLINE_DB_' + name) or os.environ.get('CUTIEPY_DB_' + name) or default

DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASS = (
    _dbEnvValue('HOST', 'localhost'), int(_dbEnvValue('PORT', 3306)), _dbEnvValue('NAME', 'cutiepy'), _dbEnvValue('USER', 'root'), _dbEnvValue('PASS', ''),
)

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)




class Splash:
    class DbStartupGateDialog(DialogBase):
        """Blocking startup dialog shown when DB can't connect. User must connect or go offline."""
        _connectedSignal = Signal()

        def __init__(self, app, parent=None):
            super().__init__(app, modal=True, defaultW=520, defaultH=360, deleteOnClose=False, owner=(parent or getattr(app, 'mainWindow', None)), title=localizationKeyText(app, CutiePyLocalizationTokenEnum.UI_DATABASE_CONNECTION_REQUIRED_TITLE, 'Database Connection Required'))
            self.app = app
            self.setMinimumWidth(500)
            layout = self.createRootLayout((20, 16, 20, 16), 10)
            layout.setContentsMargins(20, 16, 20, 16)
            layout.setSpacing(10)

            msg = QLabel(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_DATABASE_CONNECTION_REQUIRED_MESSAGE, 'CutiePy could not connect to the database.\nFix the connection settings and click Connect, or enable Offline Mode to continue without a database.'))  # // localized
            msg.setWordWrap(True)
            layout.addWidget(msg)

            form = QFormLayout()
            ini = loadIniDbSettings()
            self.hostEdit = QLineEdit(ini.get('host', EMPTY_STRING) or DB_HOST)  # // localized internal ini key
            self.portEdit = QLineEdit(str(ini.get('port', EMPTY_STRING) or DB_PORT))  # // localized internal ini key
            self.dbEdit   = QLineEdit(ini.get('database', EMPTY_STRING) or DB_NAME)  # // localized
            self.userEdit = QLineEdit(ini.get('user', EMPTY_STRING) or DB_USER)  # // localized internal ini key
            self.passEdit = QLineEdit(ini.get('password', EMPTY_STRING) or DB_PASS)  # // localized internal ini key
            self.passEdit.setEchoMode(QLineEdit.EchoMode.Password)
            formRows = ((CutiePyLocalizationTokenEnum.UI_HOST_LABEL, 'Host:', self.hostEdit), (CutiePyLocalizationTokenEnum.UI_PORT_LABEL, 'Port:', self.portEdit), (CutiePyLocalizationTokenEnum.UI_DATABASE_LABEL, 'Database:', self.dbEdit), (CutiePyLocalizationTokenEnum.UI_USER_LABEL, 'User:', self.userEdit), (CutiePyLocalizationTokenEnum.UI_PASSWORD_LABEL, 'Password:', self.passEdit))
            for token, fallback, widget in formRows:
                form.addRow(localizationKeyText(self, token, fallback), widget)  # // localized
            layout.addLayout(form)

            self.offlineCheck = QCheckBox(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OFFLINE_MODE_OLLAMA_ALL_MODELS, 'Work Offline — use Ollama for all AI models'))  # // localized
            self.offlineCheck.toggled.connect(self._onOffline)
            layout.addWidget(self.offlineCheck)

            self.newRootPasswordEdit = QLineEdit('password')
            self.newRootPasswordEdit.setEchoMode(QLineEdit.EchoMode.Password)
            form.addRow('New Root Password:', self.newRootPasswordEdit)

            self.statusLabel = QLabel(EMPTY_STRING)
            self.statusLabel.setWordWrap(True)
            layout.addWidget(self.statusLabel)

            btnRow = QHBoxLayout()
            self.testBtn = QPushButton(localizationKeyText(self, CutiePyLocalizationTokenEnum.TEST_CONNECTION, 'Test Connection'))
            self.testBtn.clicked.connect(self._testOnly)
            btnRow.addWidget(self.testBtn)
            self.resetRootBtn = QPushButton(localizationKeyText(self, CutiePyLocalizationTokenEnum.RESET_MARIADB_ROOT_PASSWORD, 'Force Root Password Reset'))
            self.resetRootBtn.clicked.connect(self._resetRootPassword)
            btnRow.addWidget(self.resetRootBtn)
            self.connectBtn = QPushButton(localizationKeyText(self, CutiePyLocalizationTokenEnum.CONNECT, 'Connect'))  # // localized
            self.connectBtn.setDefault(True)
            self.connectBtn.clicked.connect(self._tryConnect)
            btnRow.addWidget(self.connectBtn)
            layout.addLayout(btnRow)

        def _onOffline(self, checked):
            for w in (self.hostEdit, self.portEdit, self.dbEdit, self.userEdit, self.passEdit, self.newRootPasswordEdit, self.connectBtn, self.testBtn, self.resetRootBtn):
                w.setEnabled(not checked)
            if checked:
                self.statusLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_OFFLINE_MODE_SELECTED_CLICK_CONNECT, 'Offline mode selected. Click Connect to continue.'))  # // localized
                self.connectBtn.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_CONTINUE_OFFLINE, 'Continue Offline'))  # // localized
                self.connectBtn.setEnabled(True)
            else:
                self.connectBtn.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.CONNECT, 'Connect'))  # // localized

        def _currentPayload(self):
            fieldSpecs = ((CutiePyDictKey.HOST, self.hostEdit, DB_HOST, True), (CutiePyDictKey.PORT, self.portEdit, DB_PORT, True), (CutiePyDictKey.DATABASE, self.dbEdit, DB_NAME, True), (CutiePyDictKey.USER, self.userEdit, DB_USER, True), (CutiePyDictKey.PASSWORD, self.passEdit, EMPTY_STRING, False))
            return {key: (str(widget.text() or EMPTY_STRING).strip() or default if strip else str(widget.text() or EMPTY_STRING)) for key, widget, default, strip in fieldSpecs}

        def _applyPayloadToApp(self, db: dict):
            saveIniSection('mariadb', db)
            traceDbFlow('DbStartupGateDialog.applyPayload', host=db.get('host', EMPTY_STRING), port=db.get('port', EMPTY_STRING), user=db.get('user', EMPTY_STRING), password=db.get('password', EMPTY_STRING), database=db.get('database', EMPTY_STRING), password_len=len(str(db.get('password', EMPTY_STRING) or EMPTY_STRING)), backend='mariadb', activate_backend=0)
            self.app.dbConnectPayloadOverride = dict(db)
            self.app.dbBackendOverride = 'mariadb'
            for appName, dbName in (('host', 'host'), ('database', 'database'), ('dbUserName', 'user'), ('password', 'password')):
                setattr(self.app, appName, db[dbName])
            try:
                self.app.port = int(str(db['port']).strip())
            except Exception:
                recordException('classes/_splash.py:226', None)
                self.app.port = int(DB_PORT)
            self.app.schemaManagerObject = None
            self.app.refreshConfig()
            return db

        def _testOnly(self):
            db = self._currentPayload()
            traceDbFlow('DbStartupGateDialog.test-click', host=db.get('host', EMPTY_STRING), port=db.get('port', EMPTY_STRING), user=db.get('user', EMPTY_STRING), password=db.get('password', EMPTY_STRING), database=db.get('database', EMPTY_STRING), password_len=len(str(db.get('password', EMPTY_STRING) or EMPTY_STRING)))
            originalDb = getattr(self.app, 'db', None)
            originalReady = bool(getattr(self.app, 'databaseReady', False))
            originalOffline = bool(getattr(self.app, 'dbOffline', False))
            originalReason = str(getattr(self.app, 'dbOfflineReason', EMPTY_STRING) or EMPTY_STRING)
            originalBackendOverride = str(getattr(self.app, 'dbBackendOverride', EMPTY_STRING) or EMPTY_STRING)
            originalConnectOverride = dict(getattr(self.app, 'dbConnectPayloadOverride', {}) or {})
            try:
                self._applyPayloadToApp(db)
                ok = self.app.validateDatabaseConnection(force=True, warnOnFailure=True)
                if ok:
                    self.statusLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_CONNECTED_EXCLAMATION, 'Connected!'))
                    traceDbFlow('DbStartupGateDialog.test-success')
                else:
                    reason = str(getattr(self.app, 'dbOfflineReason', EMPTY_STRING) or 'Connection failed.')
                    self.statusLabel.setText(reason)
                    traceDbFlow('DbStartupGateDialog.test-failed', reason=reason)
                return ok
            finally:
                try:
                    if getattr(self.app, 'db', None) is not None and getattr(self.app, 'db', None) is not originalDb:
                        self.app.db.close()
                except Exception:
                    recordException('classes/_splash.py:256', None)
                    pass
                for attrName, value in (('db', originalDb), ('databaseReady', originalReady), ('dbOffline', originalOffline), ('dbOfflineReason', originalReason), ('dbBackendOverride', originalBackendOverride), ('dbConnectPayloadOverride', dict(originalConnectOverride))):
                    setattr(self.app, attrName, value)
                self.app.refreshConfig()

        def _resetRootPassword(self):
            db = self._currentPayload()
            host = str(db.get('host', DB_HOST) or DB_HOST)
            try:
                port = int(str(db.get('port', DB_PORT) or DB_PORT).strip() or DB_PORT)
            except Exception:
                recordException('classes/_splash.py:267', None)
                port = int(DB_PORT)
            user = str(db.get('user', DB_USER) or DB_USER).strip() or DB_USER
            currentPassword = str(db.get('password', EMPTY_STRING) or EMPTY_STRING)
            newPassword = str(self.newRootPasswordEdit.text() or 'password')
            traceDbFlow('DbStartupGateDialog.resetRoot-click', host=host, port=port, user=user, password_len=len(currentPassword), new_password_len=len(newPassword))
            if str(user).strip().lower() != 'root':
                self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_RESET_ONLY_WORKS_WHEN_USER_IS_ROOT))
                return
            if not newPassword:
                self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.NEW_PASSWORD_CANNOT_BE_EMPTY))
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
                self.passEdit.setText(newPassword)
                self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_UPDATED_CLICK_SAVE_TO_STORE_THE_NEW_PASSWORD_FOR_APPLICATION))
                traceDbFlow('DbStartupGateDialog.resetRoot-success', changed=changed)
            except Exception as error:
                recordException('classes/_splash.py:292', error)
                self.statusLabel.setText(localizationTokenText(self.app, CutiePyLocalizationTokenEnum.ROOT_PASSWORD_RESET_FAILED).format(error=error))
                traceDbFlow('DbStartupGateDialog.resetRoot-error', error=type(error).__name__, message=str(error))
                raise

        def _tryConnect(self):
            offline = self.offlineCheck.isChecked()
            if offline:
                self.app.offlineMode = True
                try:
                    rs = loadRuntimeSettingsFile()
                    rs.setdefault('settings', {})['offline_mode'] = '1'
                    saveRuntimeSettingsFile(rs)
                except Exception:
                    recordException('classes/_splash.py:305', None)
                    pass
                applyOfflineMode(self.app, True)
                self.accept()
                return
            db = self._currentPayload()
            traceDbFlow('DbStartupGateDialog.connect-click', host=db.get('host', EMPTY_STRING), port=db.get('port', EMPTY_STRING), user=db.get('user', EMPTY_STRING), password=db.get('password', EMPTY_STRING), database=db.get('database', EMPTY_STRING), password_len=len(str(db.get('password', EMPTY_STRING) or EMPTY_STRING)))
            self._applyPayloadToApp(db)
            try:
                ok = self.app.validateDatabaseConnection(force=True, warnOnFailure=False)
            except Exception as error:
                recordException('classes/_splash.py:315', error)
                traceDbFlow('DbStartupGateDialog.connect-error', error=type(error).__name__, message=str(error))
                raise
            if ok:
                self.app.offlineMode = False
                try:
                    rs = loadRuntimeSettingsFile()
                    rs.setdefault('settings', {})['offline_mode'] = '0'
                    saveRuntimeSettingsFile(rs)
                except Exception:
                    recordException('classes/_splash.py:324', None)
                    pass
                self.statusLabel.setText(localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_CONNECTED_EXCLAMATION, 'Connected!'))  # // localized
                QTimer.singleShot(600, self.accept)
            else:
                reason = str(getattr(self.app, 'dbOfflineReason', EMPTY_STRING) or 'Connection failed.')
                self.statusLabel.setText(reason)


    @staticmethod
    def showDbGateIfNeeded(app):
        """Called after DB init fails. Blocks in a dialog until user connects or goes offline."""
        if bool(getattr(app, 'databaseReady', False)):
            return
        if bool(getattr(app, 'offlineMode', False)):
            return
        if runtimeSettingsValues().get('offline_mode', '0') == '1':
            app.offlineMode = True
            return
        if bool(getattr(app, '_dbGateVisible', False)):
            return
        activeBackend = str(getattr(app, 'dbBackendName', runtimeDbSettings().get('backend', 'sqlite')) or 'sqlite').strip().lower() or 'sqlite'
        if activeBackend != 'mariadb' and not bool(getattr(app, 'mariaMode', False)):
            traceDbFlow('showDbGateIfNeeded-skip-backend', backend=activeBackend, reason=str(getattr(app, 'dbOfflineReason', EMPTY_STRING) or EMPTY_STRING))
            return
        try:
            app._dbGateVisible = True
            dlg = DbStartupGateDialog(app)
            dlg.exec()
        except Exception as e:
            recordException('classes/_splash.py:353', e)
            warnRuntime('dbStartupGate', e)
        finally:
            try:
                app._dbGateVisible = False
            except Exception:
                recordException('classes/_splash.py:358', None)
                pass


    # Database startup gate helpers

    @staticmethod
    def migrateIniApiKeysToDb(app):
        """One-time migration: move API keys from old ini sections into DB settings."""
        try:
            import configparser as _cp
            ini_path = ensureIniConfigExists()
            if not ini_path.exists():
                return
            cfg = _cp.ConfigParser(interpolation=None, )
            cfg.read(str(ini_path), encoding='utf-8')
            _mapping = {CutiePyDictKey.OPENAI: 'openai_api_key', CutiePyDictKey.GEMINI: 'gemini_api_key', CutiePyDictKey.ANTHROPIC: 'anthropic_api_key'}
            changed = False
            for section, setting_key in _mapping.items():
                if cfg.has_section(section):
                    key_val = cfg.get(section, 'api_key', fallback=EMPTY_STRING).strip()
                    if key_val:
                        try:
                            existing = str(app.settings.get(setting_key, EMPTY_STRING) or EMPTY_STRING).strip()
                            if not existing:
                                app.settings.set(setting_key, key_val)
                        except Exception:
                            recordException('classes/_splash.py:384', None)
                            pass
                    cfg.remove_section(section)
                    changed = True
            if changed:
                with tracedOpen(ini_path, 'w', encoding='utf-8') as f:
                    cfg.write(f)
        except Exception:
            recordException('classes/_splash.py:391', None)
            pass


    # ── SQL error handler → show DB dialog ────────────────────────────────────────

    _orig_dbWarn = dbWarn if callable(globals().get('dbWarn')) else None

    @staticmethod
    def dbWarnWithGate(label: str, error):
        if _orig_dbWarn:
            _orig_dbWarn(label, error)
        err_str = str(type(error).__name__)
        if any(t in err_str for t in ('OperationalError', 'InterfaceError', 'ProgrammingError', 'DatabaseError')):
            try:
                app = application()
                if app and not bool(getattr(app, 'databaseReady', False)):
                    QTimer.singleShot(0, lambda a=app: showDbGateIfNeeded(a))
            except Exception:
                recordException('classes/_splash.py:409', None)
                pass

    @staticmethod
    def loadSplashPixmap(targetW: int = 860, targetH: int = 560):
        """Load and scale the startup image from EmbeddedData.SplashAsset."""
        try:
            b64 = getattr(getattr(EmbeddedData, 'SplashAsset', None), 'SPLASH_JPEG_B64', None)
            if b64:
                raw = _base64.b64decode(b64)
                px = QPixmap()
                ok = px.loadFromData(raw)
                if ok and not px.isNull():
                    return px.scaled(targetW, targetH,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
                print(f'[splash] QPixmap.loadFromData failed (ok={ok}, null={px.isNull()}, bytes={len(raw)})', flush=True)
            else:
                print('[splash] SplashAsset.SPLASH_JPEG_B64 not found; using generated fallback', flush=True)
        except Exception as e:
            recordException('classes/_splash.py:428', e)
            print(f'[splash] loadSplashPixmap error: {e}; using generated fallback', flush=True)
        try:
            fallback = QPixmap(targetW, targetH)
            fallback.fill(QColor(14, 12, 10))
            painter = QPainter(fallback)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            background = QLinearGradient(0, 0, 0, targetH)
            _setGradientStops(background, ((0.0, (30, 24, 14)), (0.5, (20, 16, 10)), (1.0, (10, 8, 6))))
            painter.fillRect(fallback.rect(), QBrush(background))
            accent = QLinearGradient(0, 0, targetW, targetH)
            _setGradientStops(accent, ((0.0, (140, 110, 28, 80)), (0.5, (220, 178, 40, 28)), (1.0, (0, 0, 0, 0))))
            painter.fillRect(fallback.rect(), QBrush(accent))
            panelRect = QRect(40, 48, targetW - 80, 120)
            painter.fillRect(panelRect, QColor(0, 0, 0, 58))
            painter.setPen(QPen(QColor(220, 188, 92, 150), 2))
            painter.drawRoundedRect(panelRect, 12, 12)
            titleFont = QFont()
            titleFont.setPointSizeF(20.0)
            titleFont.setWeight(QFont.Weight.Bold)
            painter.setFont(titleFont)
            painter.setPen(QColor(245, 223, 150, 240))
            painter.drawText(QRect(72, 72, targetW - 144, 36), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 'CutiePy')
            subtitleFont = QFont()
            subtitleFont.setPointSizeF(10.5)
            subtitleFont.setWeight(QFont.Weight.DemiBold)
            painter.setFont(subtitleFont)
            painter.setPen(QColor(233, 219, 182, 205))
            painter.drawText(QRect(74, 112, targetW - 148, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 'Initializing application shell…')
            painter.end()
            return fallback
        except Exception:
            recordException('classes/_splash.py:460', None)
            return None


    @staticmethod
    def buildSplashPixmapWithBar(w: int = 860, targetH: int = 560):
        """Compose the final splash pixmap: image + dark gradient + beveled bar."""
        from PyQt6.QtGui import QPainter, QColor, QLinearGradient, QBrush, QFont, QPen
        from PyQt6.QtCore import QRect
        bg = loadSplashPixmap(w, targetH)
        canvas = QPixmap(w, targetH)
        canvas.fill(QColor(14, 12, 10))
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if bg and not bg.isNull():
            x = (w - bg.width()) // 2
            y = (targetH - bg.height()) // 2
            painter.drawPixmap(x, y, bg)
        # dark gradient overlay
        grad = QLinearGradient(0, 0, 0, targetH)
        _setGradientStops(grad, ((0.0, (0, 0, 0, 40)), (0.60, (0, 0, 0, 80)), (1.0, (0, 0, 0, 220))))
        painter.fillRect(canvas.rect(), QBrush(grad))
        # beveled status panel at bottom
        panelH = 52
        panelY = targetH - panelH
        panelRect = QRect(0, panelY, w, panelH)
        painter.fillRect(panelRect, QColor(16, 14, 10, 228))
        # bevel highlight top edge
        painter.setPen(QPen(QColor(90, 75, 40, 180), 1))
        painter.drawLine(0, panelY, w, panelY)
        # bevel shadow below highlight
        painter.setPen(QPen(QColor(20, 16, 8, 220), 1))
        painter.drawLine(0, panelY + 1, w, panelY + 1)
        # status text
        font = QFont()
        font.setPointSizeF(8.5)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(240, 215, 140, 242))
        painter.drawText(QRect(0, panelY + 4, w, 18), Qt.AlignmentFlag.AlignHCenter, localizationKeyText(self, CutiePyLocalizationTokenEnum.UI_STARTING_APPLICATION, 'Starting CutiePy…'))  # // localized
        # progress bar background (beveled inset)
        barMargin = 24
        barH = 8
        barY = panelY + 26
        barW = w - barMargin * 2
        barRect = QRect(barMargin, barY, barW, barH)
        painter.fillRect(barRect, QColor(28, 22, 10, 240))
        painter.setPen(QPen(QColor(15, 12, 5, 255), 1))
        painter.drawLine(barMargin, barY, barMargin + barW, barY)          # top shadow
        painter.drawLine(barMargin, barY, barMargin, barY + barH)          # left shadow
        painter.setPen(QPen(QColor(70, 60, 30, 200), 1))
        painter.drawLine(barMargin, barY + barH, barMargin + barW, barY + barH)   # bottom highlight
        painter.drawLine(barMargin + barW, barY, barMargin + barW, barY + barH)   # right highlight
        painter.end()
        return canvas

    class SplashScreen(QWidget):
        """
        Frameless splash screen shown at startup — floats above everything.
        Extends QWidget so it never blocks the event loop or the menu bar.
        Loads assets/splash.png; falls back to embedded data if missing.
        """
        SPLASH_W = 860
        SPLASH_H = 560
        _SPLASH_ASSET_PATH = Path(__file__).resolve().parent.parent / 'assets' / 'splash.png'

        def __init__(self):
            super().__init__(
                None,
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.Tool,
            )
            try:
                self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            except Exception:
                pass
            self.dismissed = False
            self.dismissReason = ''
            self._timeoutArmed = False
            self.currentMessage = 'Starting CutiePy…'
            self.currentProgress = 0
            self.bgPixmap = self._loadSplashAsset()
            self.resize(self.SPLASH_W, self.SPLASH_H)
            try:
                screen = QCutiePy.primaryScreen()
                if screen:
                    sg = screen.geometry()
                    self.move(sg.center().x() - self.SPLASH_W // 2,
                              sg.center().y() - self.SPLASH_H // 2)
            except Exception:
                recordException('classes/_splash.py:544', None)
            self._buildStatusBar()

        @classmethod
        def _loadSplashAsset(cls) -> 'QPixmap | None':
            try:
                if cls._SPLASH_ASSET_PATH.exists():
                    px = QPixmap(str(cls._SPLASH_ASSET_PATH))
                    if not px.isNull():
                        return px.scaled(
                            cls.SPLASH_W, cls.SPLASH_H,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
            except Exception as e:
                recordException('classes/_splash.py:_loadSplashAsset', e)
            return loadSplashPixmap(cls.SPLASH_W, cls.SPLASH_H)

        def _buildStatusBar(self):
            root = QVBoxLayout(self)
            root.setContentsMargins(0, 0, 0, 0)
            root.addStretch(1)
            barFrame = QFrame(self)
            barFrame.setStyleSheet(
                'QFrame{'
                'background:rgba(10,20,10,0.92);'
                'border-top:2px solid rgba(20,60,20,1);'
                'border-left:2px solid rgba(20,60,20,1);'
                'border-right:1px solid rgba(40,120,40,0.7);'
                'border-bottom:1px solid rgba(40,120,40,0.7);'
                '}'
            )
            barLay = QVBoxLayout(barFrame)
            barLay.setContentsMargins(16, 8, 16, 10)
            barLay.setSpacing(5)
            self.statusLabel = QLabel(self.currentMessage, barFrame)
            self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.statusLabel.setStyleSheet(
                'background:transparent;border:none;'
                'color:rgba(120,240,120,0.95);font-size:8.5pt;font-weight:600;'
            )
            barLay.addWidget(self.statusLabel)
            self.progressBar = QProgressBar(barFrame)
            self.progressBar.setRange(0, 100)
            self.progressBar.setValue(0)
            self.progressBar.setTextVisible(False)
            self.progressBar.setFixedHeight(8)
            self.progressBar.setStyleSheet(
                'QProgressBar{'
                'background:rgba(10,30,10,0.9);'
                'border-top:1px solid rgba(5,20,5,1);border-left:1px solid rgba(5,20,5,1);'
                'border-right:1px solid rgba(30,80,30,0.8);border-bottom:1px solid rgba(30,80,30,0.8);'
                'border-radius:4px;}'
                'QProgressBar::chunk{'
                'background:qlineargradient(x1:0,y1:0,x2:1,y2:0,'
                'stop:0 #1a6b1a,stop:0.5 #2ecc2e,stop:1 #7fff7f);'
                'border-radius:4px;}'
            )
            barLay.addWidget(self.progressBar)
            root.addWidget(barFrame)

        def _armTimeout(self):
            if self.dismissed or self._timeoutArmed:
                return
            self._timeoutArmed = True
            try:
                QTimer.singleShot(5000, self._timeoutDismiss)
            except Exception as error:
                recordException('classes/_splash.py:_armTimeout', error)

        def _timeoutDismiss(self):
            if self.dismissed:
                return
            try:
                print('WARN: SplashScreen timed out: App not loaded after 5 seconds.', file=sys.stderr, flush=True)
            except Exception:
                recordException('classes/_splash.py:_timeoutDismiss.warn', None)
            self.dismiss(reason='timeout')

        def paintEvent(self, event):
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self.bgPixmap and not self.bgPixmap.isNull():
                scaled = self.bgPixmap.scaled(
                    self.width(), self.height(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                x = (self.width() - scaled.width()) // 2
                y = (self.height() - scaled.height()) // 2
                painter.drawPixmap(x, y, scaled)
            else:
                painter.fillRect(self.rect(), QColor(14, 12, 10))
            grad = QLinearGradient(0, 0, 0, self.height())
            _setGradientStops(grad, ((0.0, (0, 0, 0, 30)), (0.65, (0, 0, 0, 70)), (1.0, (0, 0, 0, 200))))
            painter.fillRect(self.rect(), QBrush(grad))
            painter.end()

        def _playSound(self, soundName: str):
            try:
                app = QCutiePy.instance()
                if app is not None and hasattr(app, 'playSoundEvent'):
                    app.playSoundEvent(soundName)
            except Exception:
                recordException('classes/_splash.py:_playSound', None)

        def showEvent(self, event):
            super().showEvent(event)
            self._armTimeout()
            QTimer.singleShot(120, lambda: self._playSound('application'))

        def mousePressEvent(self, event):
            self._playSound('click')
            super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            try:
                self._playSound('close_modal')
                self.dismiss(reason='double-click')
                if hasattr(event, 'accept'):
                    event.accept()
                    return
            except Exception as error:
                recordException('classes/_splash.py:mouseDoubleClickEvent', error)
            super().mouseDoubleClickEvent(event)

        def updateStatus(self, message: str, progress: int | None = None):
            if self.dismissed:
                return
            try:
                self.currentMessage = str(message or self.currentMessage)
                self.statusLabel.setText(self.currentMessage)
                if progress is not None:
                    self.currentProgress = max(0, min(100, int(progress)))
                    self.progressBar.setValue(self.currentProgress)
                QCutiePy.processEvents()
            except RuntimeError:
                recordException('classes/_splash.py:updateStatus', None)

        def finish(self, mainWindow):
            """Drop-in for QSplashScreen.finish() — hides after main window shows."""
            self.dismiss()

        def dismiss(self, reason: str = 'dismiss'):
            if self.dismissed:
                return
            self.dismissed = True
            self.dismissReason = str(reason or 'dismiss')
            if self.dismissReason != 'timeout':
                self._playSound('close_modal')
            try:
                self.hide()
                self.deleteLater()
            except RuntimeError:
                recordException('classes/_splash.py:dismiss', None)


    # StartupSplashOverlay and _SplashCentralWidget removed — dead code, lifecycle consolidation orphaned them.


    # ── Also route setBootstrapStatus progress through statusUpdate ───────────

    @staticmethod
    def localizeStartupStatusMessage(app, message):
        raw = str(message or EMPTY_STRING)
        lowered = raw.strip().lower()
        mapping = {
            getattr(CutiePyDictKey, _dictName): localizationTokenText(app, getattr(CutiePyLocalizationTokenEnum, _tokenName))  # // localized
            for _dictName, _tokenName in (
                ('READY_BANG', 'STARTUP_READY'), ('SUCCESS_BANG', 'STARTUP_SUCCESS'),
                ('LOADING_RUNTIME_DATA_UNICODE', 'STARTUP_LOADING_RUNTIME'), ('LOADING_RUNTIME_DATA_ASCII', 'STARTUP_LOADING_RUNTIME'),
                ('SENDING_HANDBOOKS_UNICODE', 'STARTUP_SENDING_HANDBOOKS'), ('HANDBOOKS_READY_DOT', 'STARTUP_HANDBOOKS_READY'),
            )
        }
        if lowered in mapping:
            return mapping[lowered]
        if lowered.startswith('startup_'):
            pretty = raw.replace('startup_', EMPTY_STRING).replace('_', ' ').strip().capitalize()
            return pretty
        return raw


# Module-level aliases for bare-name calls inside Splash methods
loadSplashPixmap = Splash.loadSplashPixmap
SplashScreen = Splash.SplashScreen
