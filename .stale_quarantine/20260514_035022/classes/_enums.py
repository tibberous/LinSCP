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
    recordException('classes/_enums.py:38', None)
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




class Enums:
    class ModalTargetEnum(str, Enum):
        PREFERENCES = 'preferences'
        API_KEYS = 'api_keys'
        CONNECTION = 'connection'
        USERS = 'users'
        PROMPT_MACROS = 'prompt_macros'
        UPDATES = 'updates'


    class ModalSectionEnum(str, Enum):
        ALL = 'all'
        STARTUP = 'startup'
        API_KEYS = 'api_keys'

    @staticmethod
    def normalizeModalTarget(value: str | None = None) -> str:
        _T = Enums.ModalTargetEnum
        raw = str(value or _T.PREFERENCES.value).strip().lower()
        target_word_map = {
            _T.PREFERENCES.value: 'settings preferences pref', _T.API_KEYS.value: 'api apikeys api_keys keys',
            _T.CONNECTION.value: 'connection database db', _T.USERS.value: 'users user',
            _T.PROMPT_MACROS.value: 'prompt_macros macros', _T.UPDATES.value: 'updates',
        }
        aliases = {_word: _target for _target, _words in target_word_map.items() for _word in _words.split()}
        return aliases.get(raw, raw or _T.PREFERENCES.value)


    @staticmethod
    def normalizeModalSection(value: str | None = None) -> str:
        _S = Enums.ModalSectionEnum
        raw = str(value or _S.ALL.value).strip().lower()
        aliases = {}
        for _section, _words in ((_S.ALL.value, ' all'), (_S.STARTUP.value, 'startup'), (_S.API_KEYS.value, 'api api_keys keys')):
            aliases.update({_word: _section for _word in _words.split(' ')})
        return aliases.get(raw, raw or _S.ALL.value)


    @staticmethod
    def modalToken(label: str, target: str, section: str = ModalSectionEnum.ALL.value, provider: str = EMPTY_STRING) -> str:
        return f"[[FLATLINE_MODAL:{str(label or 'Open Settings').strip()}|{normalizeModalTarget(target)}|{normalizeModalSection(section)}|{normalizeProviderName(str(provider or EMPTY_STRING))}]]"

