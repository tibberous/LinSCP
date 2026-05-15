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
    recordException('classes/_qt.py:38', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)






def _qt_pip_install(package: str, timeout: int = 120) -> bool:
    try:
        import os, subprocess, sys
        from ._process import lifecycleSubprocessRun
        if str(os.environ.get('CUTIEPY_DEPS_OFF') or os.environ.get('FLATLINE_DEPS_OFF') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
            return False
        from pathlib import Path
        root = Path(os.environ.get('CUTIEPY_BASE_DIR') or Path(__file__).resolve().parents[1])
        cache_dir = root / '.pip-cache'
        tmp_dir = root / '.pip-tmp'
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.setdefault('PIP_CACHE_DIR', str(cache_dir))
        env.setdefault('PIP_RESUME_RETRIES', '8')
        env.setdefault('PIP_RETRIES', '8')
        env.setdefault('PIP_TIMEOUT', '60')
        env.setdefault('TMPDIR', str(tmp_dir))
        env.setdefault('TEMP', str(tmp_dir))
        env.setdefault('TMP', str(tmp_dir))
        cmd = [sys.executable, '-m', 'pip', 'install', package, '--prefer-binary', '--cache-dir', str(cache_dir), '--retries', '8', '--timeout', '60', '--break-system-packages']
        try:
            help_result = lifecycleSubprocessRun([sys.executable, '-m', 'pip', '--help'], capture_output=True, text=True, timeout=20)
            if '--resume-retries' in ((help_result.stdout or '') + (help_result.stderr or '')):
                cmd.extend(['--resume-retries', '8'])
        except Exception:
            pass
        result = lifecycleSubprocessRun(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return result.returncode == 0
    except Exception:
        return False

class Qt:
    class _HeadlessQtDummyMeta(type):
        def __getattr__(cls, name):
            shared = cls.__dict__.get('_shared_instance')
            if shared is None:
                shared = type.__call__(cls)
                type.__setattr__(cls, '_shared_instance', shared)  # nopatch: Qt singleton fallback cache
            return shared

    class HeadlessQtDummy(metaclass=_HeadlessQtDummyMeta):

        def __init__(self, *args, **kwargs):
            pass

        def __call__(self, *args, **kwargs):
            return self

        def __getattr__(self, name):
            return self
        def __setattr__(self, name, value):
            object.__setattr__(self, name, value)  # nopatch: Qt fallback object storage
        def __iter__(self):
            return iter(())
        def __bool__(self):
            return False
        def __len__(self):
            return 0
        def __int__(self):
            return 0
        def __index__(self):
            return 0
        def __eq__(self, other):
            return int(other) == 0 if isinstance(other, (int, bool)) else False
        def __lt__(self, other):
            return 0 < int(other) if isinstance(other, (int, bool)) else False
        def __le__(self, other):
            return 0 <= int(other) if isinstance(other, (int, bool)) else False
        def __gt__(self, other):
            return 0 > int(other) if isinstance(other, (int, bool)) else False
        def __ge__(self, other):
            return 0 >= int(other) if isinstance(other, (int, bool)) else False
        def __or__(self, other):
            return 0
        def __ror__(self, other):
            return 0
        @classmethod
        def instance(cls, *args, **kwargs):
            return None
        def connect(self, *args, **kwargs):
            return None
        def emit(self, *args, **kwargs):
            return None
        def start(self, *args, **kwargs):
            return None
        def stop(self, *args, **kwargs):
            return None
        def show(self, *args, **kwargs):
            return None
        def hide(self, *args, **kwargs):
            return None
        def raise_(self, *args, **kwargs):
            return None
        def exec(self, *args, **kwargs):
            return 0
        exec_ = exec
        @classmethod
        def processEvents(cls, *args, **kwargs):
            return None
        def singleShot(self, *args, **kwargs):
            if args:
                callback = args[-1]
                if callable(callback):
                    try:
                        callback()
                    except Exception:
                        recordException('classes/_qt.py:131', None)
                        pass
            return None

    @staticmethod
    def qtObjectIsAlive(obj) -> bool:
        if obj is None:
            return False
        checker = getattr(_shiboken6, 'isValid', None) if _shiboken6 is not None else None
        if callable(checker):
            try:
                return bool(checker(obj))
            except Exception:
                recordException('classes/_qt.py:143', None)
                return False
        return True

    try:
        from openai import OpenAI
    except Exception:
        recordException('classes/_qt.py:149', None)
        OpenAI = None

    try:
        import anthropic
    except Exception:
        try:
            import subprocess as _sp, importlib as _il
            _qt_pip_install('anthropic', timeout=120)
            _il.invalidate_caches()
            import anthropic
        except Exception:
            recordException('classes/_qt.py:154', None)
            anthropic = None

    try:
        from google import genai as _genai
        try:
            from google.genai import types as genai_types
        except Exception:
            recordException('classes/_qt.py:161', None)
            genai_types = None
    except Exception:
        try:
            import subprocess as _sp2, importlib as _il2
            _qt_pip_install('google-genai', timeout=120)
            _il2.invalidate_caches()
            from google import genai as _genai
            from google.genai import types as genai_types
        except Exception:
            recordException('classes/_qt.py:163', None)
            _genai = None

    try:
        from PIL import Image as PILImage  # badimport-ok: import name provided by Pillow
    except Exception:
        recordException('classes/_qt.py:168', None)
        PILImage = None

    HAS_OPENAI = OpenAI is not None
    HAS_ANTHROPIC = anthropic is not None
    HAS_GEMINI = _genai is not None and genai_types is not None
    HAS_PIL = PILImage is not None
    MAX_OUTPUT_CHARS = int(str(os.environ.get('FLATLINE_MAX_OUTPUT_CHARS', '12000') or '12000'))
    SHELL_TIMEOUT = max(5, int(str(os.environ.get('FLATLINE_SHELL_TIMEOUT', '30') or '30')))

    # ── Dependencies are installed and validated by start.py before cutiepy.py runs. ──

    # ── Paths ─────────────────────────────────────────────────────────────────────
    HERE = Path(__file__).resolve().parent
    EMBEDDED_DATA_FILE = HERE / "data.py"
    SESSION_FILE = HERE / 'chatgtp.txt'
    GEM_SESSION_FILE = HERE / 'gemini.txt'
    CLAUDE_SESSION_FILE = HERE / 'claude.txt'


    @staticmethod
    def mergeQtLoggingRules(*rules: str):
        existing = str(os.environ.get("QT_LOGGING_RULES", EMPTY_STRING) or EMPTY_STRING).strip()
        tokens = [token.strip() for token in existing.split(";") if str(token or EMPTY_STRING).strip()]
        filtered = []
        for token in tokens:
            lower = token.lower()
            if "ffmpeg" in lower or "multimedia" in lower:
                continue
            filtered.append(token)
        for rule in rules:
            rule = str(rule or EMPTY_STRING).strip()
            if rule and rule not in filtered:
                filtered.append(rule)
        os.environ["QT_LOGGING_RULES"] = ";".join(filtered)


    @staticmethod
    def suppressQtFfmpegDebugSpam():
        os.environ["QT_FFMPEG_DEBUG"] = "0"
        mergeQtLoggingRules(
            "*.ffmpeg.*=false",
            "qt.multimedia.ffmpeg.*=false",
            "*.multimedia.ffmpeg.*=false",
        )



    @staticmethod
    def earlyDebugFlagsFromArgv(argv=None):
        tokens = normalizedCliTokens(argv)
        rawValue = EMPTY_STRING
        debugFlags = CLI_DEBUG_FLAGS
        for index, token in enumerate(tokens):
            lowered = str(token or EMPTY_STRING).strip().lower()
            for flag in debugFlags:
                if lowered == flag:
                    if index + 1 < len(tokens):
                        rawValue = str(tokens[index + 1]).strip()
                    break
                if lowered.startswith(flag + '=') or lowered.startswith(flag + ':'):
                    rawValue = str(token[len(flag) + 1:]).strip()
                    break
            if rawValue:
                break
        if not rawValue:
            return set()
        try:
            parts = re.split(r'[;,|\s]+', rawValue)
        except Exception:
            recordException('classes/_qt.py:237', None)
            parts = [rawValue]
        return {str(part or EMPTY_STRING).strip().lower() for part in parts if str(part or EMPTY_STRING).strip()}


    @staticmethod
    def mergeChromiumFlags(*flags: str):
        existing = str(os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', EMPTY_STRING) or EMPTY_STRING).strip()
        parts = [part.strip() for part in existing.split() if str(part or EMPTY_STRING).strip()]
        for flag in flags:
            value = str(flag or EMPTY_STRING).strip()
            if value and value not in parts:
                parts.append(value)
        os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = ' '.join(parts).strip()


    @staticmethod
    def configureQtWebEngineRuntime():
        debugFlags = earlyDebugFlagsFromArgv()
        if 'webengine_logs' not in debugFlags and 'qtwebengine_logs' not in debugFlags:
            mergeChromiumFlags('--disable-logging', '--log-level=3')
        if str(os.environ.get('FLATLINE_OFFSCREEN', EMPTY_STRING) or EMPTY_STRING).strip() in {'1', 'true', 'yes', 'on'}:
            mergeChromiumFlags('--disable-gpu', '--disable-software-rasterizer', '--disable-gpu-compositing', '--disable-features=Vulkan', '--disable-vulkan', '--no-sandbox')



_QT_ALIAS_NAMES = ('mergeQtLoggingRules', 'suppressQtFfmpegDebugSpam', 'earlyDebugFlagsFromArgv', 'mergeChromiumFlags', 'configureQtWebEngineRuntime', 'qtObjectIsAlive')
(mergeQtLoggingRules, suppressQtFfmpegDebugSpam, earlyDebugFlagsFromArgv, mergeChromiumFlags, configureQtWebEngineRuntime, qtObjectIsAlive) = (getattr(Qt, _name) for _name in _QT_ALIAS_NAMES)

try:
    suppressQtFfmpegDebugSpam()
except Exception:
    recordException('classes/_qt.py:268', None)
    pass
