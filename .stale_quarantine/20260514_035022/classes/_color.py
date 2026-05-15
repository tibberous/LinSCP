#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
try:
    from data import EmbeddedData
except Exception:
    EmbeddedData = None  # swallow-ok: optional dependency, callers guard with try/except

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
    recordException('classes/_color.py:38', None)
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




class Colors:
    class Color:
        COLOR_NAME_ALIASES = {
            'burnt almond': '#ff9966',
            'burnt_almond': '#ff9966',
            'burntalmond': '#ff9966',
            'light grey': '#d3d3d3',
            'light_gray': '#d3d3d3',
            'dark grey': '#a9a9a9',
            'dark_gray': '#a9a9a9',
            'grey': '#808080',
            'gray': '#808080',
            'transparent': '#00000000',
        }

        def __init__(self, value=EMPTY_STRING):
            self.source = value
            self.qcolor = self._toQColor(value)

        @classmethod
        def _aliasKey(cls, value) -> str:
            text = str(value or EMPTY_STRING).strip().lower().replace('-', ' ').replace('_', ' ')
            return re.sub(r'\s+', ' ', text).strip()

        @classmethod
        def _lookupNamedHex(cls, value) -> str:
            alias_key = cls._aliasKey(value)
            if not alias_key:
                return EMPTY_STRING
            alias_value = cls.COLOR_NAME_ALIASES.get(alias_key, EMPTY_STRING)
            if alias_value:
                return str(alias_value or EMPTY_STRING).lower()
            try:
                resolved = EmbeddedData.ColorLibrary.ResolveHex(alias_key)
                if resolved:
                    return str(resolved or EMPTY_STRING).lower()
            except Exception:
                recordException('classes/_color.py:93', None)
                pass
            compact_key = alias_key.replace(' ', EMPTY_STRING)
            if compact_key != alias_key:
                try:
                    resolved = EmbeddedData.ColorLibrary.ResolveHex(compact_key)
                    if resolved:
                        return str(resolved or EMPTY_STRING).lower()
                except Exception:
                    recordException('classes/_color.py:101', None)
                    pass
            return EMPTY_STRING

        @classmethod
        def parseAlphaParamToFloat(cls, value, default: float = 1.0) -> float:
            text = str(value or EMPTY_STRING).strip()
            if not text:
                try:
                    return max(0.0, min(1.0, float(default or 0.0)))
                except Exception:
                    recordException('classes/_color.py:111', None)
                    return 0.0
            lowered = text.lower()
            if lowered in {'none', 'clear', 'transparent'}:
                return 0.0
            numeric = None
            byte_mode = False
            if lowered.startswith('#'):
                raw = lowered[1:]
                if re.fullmatch(r'[0-9a-f]{1,2}', raw):
                    numeric = int(raw, 16)
                    byte_mode = True
            elif lowered.startswith('0x'):
                raw = lowered[2:]
                if re.fullmatch(r'[0-9a-f]{1,2}', raw):
                    numeric = int(raw, 16)
                    byte_mode = True
            elif re.fullmatch(r'0[0-9]+', lowered):
                numeric = int(lowered, 10)
                byte_mode = True
            if numeric is None:
                try:
                    numeric = float(lowered.rstrip('%').strip())
                except Exception:
                    recordException('classes/_color.py:134', None)
                    try:
                        return max(0.0, min(1.0, float(default or 0.0)))
                    except Exception:
                        recordException('classes/_color.py:137', None)
                        return 0.0
                if lowered.endswith('%'):
                    numeric = float(numeric) / 100.0
                elif float(numeric) <= 1.0:
                    numeric = float(numeric)
                else:
                    numeric = float(numeric) / 100.0
                return max(0.0, min(1.0, float(numeric)))
            return max(0.0, min(1.0, float(numeric) / 255.0))

        @classmethod
        def parseBgColorParamToHex(cls, value, fallback: str = EMPTY_STRING, includeAlpha: bool = True) -> str:
            text = str(value or EMPTY_STRING).strip()
            if not text:
                if fallback not in (None, EMPTY_STRING):
                    return cls.parseBgColorParamToHex(fallback, EMPTY_STRING, includeAlpha=includeAlpha)
                return EMPTY_STRING
            normalized = cls._normalizedText(text)
            color = cls(normalized)
            if color.isValid():
                return color.toHex(includeAlpha=includeAlpha)
            if fallback not in (None, EMPTY_STRING):
                return cls.parseBgColorParamToHex(fallback, EMPTY_STRING, includeAlpha=includeAlpha)
            return EMPTY_STRING

        @classmethod
        def _expandHexText(cls, text: str) -> str:
            raw = str(text or EMPTY_STRING).strip()
            if not raw:
                return EMPTY_STRING
            if raw.startswith('#'):
                raw = raw[1:]
            if not re.fullmatch(r'[0-9a-fA-F]{1,8}', raw):
                return EMPTY_STRING
            raw = raw.lower()
            if len(raw) == 1:
                channel = raw * 2
                return '#' + channel * 3
            if len(raw) == 2:
                return '#' + raw * 3
            if len(raw) in {3, 4}:
                return '#' + ''.join(ch * 2 for ch in raw)
            if len(raw) in {6, 8}:
                return '#' + raw
            return EMPTY_STRING

        @classmethod
        def _normalizedText(cls, value) -> str:
            text = str(value or EMPTY_STRING).strip()
            if not text:
                return EMPTY_STRING
            lowered = text.lower()
            if lowered.startswith('qlineargradient(') or lowered.startswith('linear-gradient('):
                return text
            named_hex = cls._lookupNamedHex(text)
            if named_hex:
                return named_hex
            expanded_hex = cls._expandHexText(text)
            if expanded_hex:
                return expanded_hex
            rgb_match = re.fullmatch(r'rgba?\(([^\)]*)\)', text, flags=re.IGNORECASE)
            if rgb_match:
                return text
            if all(part in lowered for part in ('r=', 'g=', 'b=')):
                try:
                    def _channel(name: str) -> int:
                        match = re.search(rf'{name}\s*=\s*([^,\s]+)', text, flags=re.IGNORECASE)
                        raw = str(match.group(1) if match else '0').strip()
                        if raw.lower().startswith('0x'):
                            return max(0, min(255, int(raw, 16)))
                        if raw.startswith('#'):
                            return max(0, min(255, int(raw[1:], 16)))
                        if re.fullmatch(r'[0-9a-fA-F]{2}', raw):
                            return max(0, min(255, int(raw, 16)))
                        return max(0, min(255, int(float(raw))))
                    r, g, b = (_channel(name) for name in ('r', 'g', 'b'))
                    return f'rgb({r}, {g}, {b})'
                except Exception:
                    recordException('classes/_color.py:215', None)
                    return text
            return text

        @classmethod
        def isStandaloneColorValue(cls, value) -> bool:
            text = str(value or EMPTY_STRING).strip()
            if not text:
                return False
            lowered = text.lower()
            css_tokens = (';', ':', 'border', 'background', 'gradient(', 'url(', 'svg', 'stroke=', 'fill=', 'qlineargradient(')
            if any(token in lowered for token in css_tokens):
                return False
            return cls.looksLikeColor(text)

        @staticmethod
        def _toQColor(value):
            if isinstance(value, Color):
                return QColor(value.qcolor)
            if isinstance(value, QColor):
                return QColor(value)
            text = Color._normalizedText(value)
            if not text:
                return QColor()
            color = QColor(text)
            if color.isValid():
                return color
            alias_value = Color._lookupNamedHex(text)
            return QColor(str(alias_value or EMPTY_STRING)) if alias_value else QColor()

        @classmethod
        def fromValue(cls, value=EMPTY_STRING):
            return cls(value)

        @classmethod
        def normalize(cls, value=EMPTY_STRING, fallback: str = EMPTY_STRING, includeAlpha: bool | None = None) -> str:
            normalized_text = cls._normalizedText(value)
            color = cls(value)
            if color.isValid():
                return color.toHex(includeAlpha=includeAlpha)
            if normalized_text and normalized_text != str(value or EMPTY_STRING).strip() and not normalized_text.lower().startswith(('qlineargradient(', 'linear-gradient(')):
                return normalized_text
            if fallback not in (None, EMPTY_STRING):
                fallbackColor = cls(fallback)
                if fallbackColor.isValid():
                    return fallbackColor.toHex(includeAlpha=includeAlpha)
                fallback_text = cls._normalizedText(fallback)
                if fallback_text and fallback_text != str(fallback or EMPTY_STRING).strip():
                    return fallback_text
            return str(value if value not in (None, EMPTY_STRING) else fallback or EMPTY_STRING)

        @classmethod
        def looksLikeColor(cls, value) -> bool:
            try:
                normalized_text = cls._normalizedText(value)
                if normalized_text and normalized_text != str(value or EMPTY_STRING).strip():
                    return True
                return bool(cls(value).isValid())
            except Exception:
                recordException('classes/_color.py:273', None)
                return False

        def isValid(self) -> bool:
            try:
                return bool(self.qcolor.isValid())
            except Exception:
                recordException('classes/_color.py:279', None)
                return False

        def getRGB(self):
            if not self.isValid():
                return None
            return (int(self.qcolor.red()), int(self.qcolor.green()), int(self.qcolor.blue()))

        def toHex(self, includeAlpha: bool | None = None) -> str:
            if not self.isValid():
                return str(self.source or EMPTY_STRING)
            alpha = int(self.qcolor.alpha())
            if includeAlpha is None:
                includeAlpha = alpha < 255
            nameFormat = QColor.NameFormat.HexArgb if includeAlpha else QColor.NameFormat.HexRgb
            return str(self.qcolor.name(nameFormat) or EMPTY_STRING)

        def toString(self) -> str:
            return self.toHex()

        def withBrightness(self, level: int = 100):
            if not self.isValid():
                return Color(self.source)
            ratio = max(0, min(100, int(level or 100))) / 100.0
            color = QColor(self.qcolor)
            for getterName, setterName in (('red', 'setRed'), ('green', 'setGreen'), ('blue', 'setBlue')):
                getattr(color, setterName)(max(0, min(255, int(getattr(color, getterName)() * ratio))))
            return Color(color)

        @staticmethod
        def brightness(value, level: int = 100, fallback: str = EMPTY_STRING) -> str:
            try:
                base = Color(value)
                if not base.isValid() and fallback not in (None, EMPTY_STRING):
                    base = Color(fallback)
                return base.withBrightness(level).toString() if base.isValid() else str(value or fallback or EMPTY_STRING)
            except Exception as error:
                recordException('classes/_color.py:315', error)
                warnRuntime('runtime', error)
                return str(value or fallback or EMPTY_STRING)

