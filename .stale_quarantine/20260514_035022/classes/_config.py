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
from ._fileio import tracedOpen, tracedReadText, tracedWriteText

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
    recordException('classes/_config.py:39', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]
from ._cli import cliHasAnyFlag, CLI_DEBUG_FLAGS

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING
CONFIG_MODULE_DIR = Path(__file__).resolve().parent
CONFIG_APP_DIR = CONFIG_MODULE_DIR.parent
# Keys that must be readable before DB is up (connection params, API keys).
# These are stored in config.ini, not in a JSON file.
_RUNTIME_SETTING_KEYS = (
    'ollama_host', 'ollama_model_choice',
    'azure_openai_endpoint', 'azure_openai_api_key', 'azure_openai_key',
    'azure_openai_key1', 'azure_openai_key2',
    'azure_openai_deployment', 'azure_deployment_name', 'azure_openai_model', 'azure_model_choice',
    'azure_subscription_id', 'azure_resource_group', 'azure_account_name',
    'azure_tenant_id', 'azure_client_id', 'azure_client_secret', 'azure_access_token',
    'openai_api_key', 'gemini_api_key', 'anthropic_api_key', 'xai_api_key', 'grok_api_key', 'xai_base_url', 'grok_model_choice',
    'db_backend', 'sqlite_path',
    'db_host', 'db_port', 'db_user', 'db_password', 'db_database',
)

# Maps config.ini [section] key -> _RUNTIME_SETTING_KEYS name
_INI_SETTINGS_MAP: tuple[tuple[str, str, str], ...] = (
    ('azure',     'endpoint',        'azure_openai_endpoint'),
    ('azure',     'cognitive_services_endpoint', 'azure_openai_endpoint'),
    ('azure_trioapi', 'endpoint',    'azure_openai_endpoint'),
    ('azure',     'api_key',         'azure_openai_api_key'),
    ('azure',     'key',             'azure_openai_key'),
    ('azure',     'api_key1',        'azure_openai_key1'),
    ('azure',     'key1',            'azure_openai_key1'),
    ('azure',     'api_key2',        'azure_openai_key2'),
    ('azure',     'key2',            'azure_openai_key2'),
    ('azure',     'deployment_name', 'azure_openai_deployment'),
    ('azure',     'deployment_name', 'azure_deployment_name'),
    ('azure',     'deployment',      'azure_openai_deployment'),
    ('azure',     'subscription_id', 'azure_subscription_id'),
    ('azure',     'resource_group',  'azure_resource_group'),
    ('azure',     'account_name',    'azure_account_name'),
    ('azure',     'tenant_id',       'azure_tenant_id'),
    ('azure',     'client_id',       'azure_client_id'),
    ('azure',     'client_secret',   'azure_client_secret'),
    ('azure',     'access_token',    'azure_access_token'),
    ('api_keys',  'openai_api_key',    'openai_api_key'),
    ('api_keys',  'gemini_api_key',    'gemini_api_key'),
    ('api_keys',  'anthropic_api_key', 'anthropic_api_key'),
    ('api_keys',  'xai_api_key',       'xai_api_key'),
    ('api_keys',  'grok_api_key',      'xai_api_key'),
    ('api_keys',  'xai_base_url',      'xai_base_url'),
    ('api_keys',  'grok_model_choice', 'grok_model_choice'),
    ('openai',    'api_key',           'openai_api_key'),
    ('gemini',    'api_key',           'gemini_api_key'),
    ('anthropic', 'api_key',           'anthropic_api_key'),
    ('xai',       'api_key',           'xai_api_key'),
    ('xai',       'base_url',          'xai_base_url'),
    ('grok',      'api_key',           'xai_api_key'),
    ('grok',      'model_choice',      'grok_model_choice'),
    ('ollama',    'host',     'ollama_host'),
    ('ollama',    'model',    'ollama_model_choice'),
)
# App-preference keys that live only in the DB (never overridden by runtime file).
_DB_ONLY_SETTING_KEYS = (
    'offline_mode', 'show_help_center', 'language', 'theme', 'sound_enabled',
)


def _looksBrokenEndpoint(raw) -> bool:
    value = str(raw or EMPTY_STRING).strip().strip('\"\'').rstrip('/')
    if not value:
        return True
    compact = value.lower().rstrip('/')
    if compact in {'http:', 'https:', 'http://http', 'http://https', 'https://http', 'https://https', 'https://https:'}:
        return True
    probe = value
    if probe.startswith('//'):
        probe = 'https:' + probe
    elif '://' not in probe:
        probe = 'https://' + probe
    try:
        parsed = urllib.parse.urlparse(probe)
        host = str(parsed.netloc or EMPTY_STRING).split(':', 1)[0].strip().lower()
        return (not parsed.scheme) or (not host) or host in {'http', 'https'} or '.' not in host
    except Exception:
        return True


def _normalizeEndpoint(raw) -> str:
    value = str(raw or EMPTY_STRING).strip().strip('\"\'').rstrip('/')
    if not value or _looksBrokenEndpoint(value):
        return EMPTY_STRING
    if value.startswith('//'):
        value = 'https:' + value
    elif '://' not in value:
        value = 'https://' + value
    return value.rstrip('/') + '/'


def _iniLocationForSettingKey(key: str) -> tuple[str, str]:
    key_text = str(key or EMPTY_STRING).strip()
    for section, ini_key, settings_key in _INI_SETTINGS_MAP:
        if str(settings_key) == key_text:
            return str(section), str(ini_key)
    if '.' in key_text:
        section, option = key_text.split('.', 1)
        return section.strip() or 'settings', option.strip() or key_text.replace('.', '_')
    return 'settings', key_text


from dataclasses import dataclass, field as _dc_field

@dataclass
class SettingsEntry:
    value: str = EMPTY_STRING
    label: str = EMPTY_STRING
    modified: float = 0.0
    row: tuple = _dc_field(default_factory=tuple)

    @classmethod
    def from_row(cls, row) -> 'SettingsEntry':
        if isinstance(row, cls):
            return row
        value = row[0] if isinstance(row, (list, tuple)) and len(row) > 0 else (row if isinstance(row, str) else EMPTY_STRING)
        label = row[1] if isinstance(row, (list, tuple)) and len(row) > 1 else EMPTY_STRING
        modified_raw = row[2] if isinstance(row, (list, tuple)) and len(row) > 2 else 0.0
        modified = Config.parseModifiedTimestamp(modified_raw) if 'Config' in globals() else 0.0
        return cls(value=str(value or EMPTY_STRING), label=str(label or EMPTY_STRING), modified=float(modified or 0.0), row=tuple(row) if isinstance(row, (list, tuple)) else (value,))


@dataclass
class IniConfigCache:
    path: str | None = None
    mtime_ns: int | None = None
    size: int | None = None
    data: dict | None = None

    def is_valid(self, path: str, mtime_ns, size) -> bool:
        return self.data is not None and self.path == path and self.mtime_ns == mtime_ns and self.size == size


_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)


class INI:
    COMMENT_PREFIXES = ('#', '//', '--', ';', '<!--')

    def __init__(self, path=None):
        self.path = Path(path or (CONFIG_APP_DIR / 'config.ini'))
        self.parser = None
        self.modified: float = 0.0
        self.mtime_ns: int = 0
        self.data: dict[str, dict[str, str]] = {}
        self.settings: dict[str, str] = {}

    @staticmethod
    def stripBlockComments(text: str) -> str:
        payload = str(text or '')
        payload = re.sub(r'/\*.*?\*/', '', payload, flags=re.S)
        payload = re.sub(r'<!--.*?-->', '', payload, flags=re.S)
        # Perl POD-style comments: =pod ... =cut and =begin NAME ... =end NAME.
        # CutiePy config traces showed =begin trace_notes blocks leaking into
        # INI parsing; CutiePy accepts and strips those blocks here too.
        payload = re.sub(r'(?ms)^\s*=pod\b.*?^\s*=cut\b.*?(?:\n|$)', '', payload)
        payload = re.sub(r'(?ms)^\s*=begin\s+([^\r\n]+).*?^\s*=end\s+\1\s*(?:\n|$)', '', payload)
        payload = re.sub(r'(?m)^\s*=(?:for|head\d)\b.*(?:\n|$)', '', payload)
        return payload

    @classmethod
    def stripLineComment(cls, line: str) -> str:
        text = str(line or '')
        quote = None
        index = 0
        while index < len(text):
            ch = text[index]
            if ch in {'\"', "'"}:
                quote = None if quote == ch else (ch if quote is None else quote)
            if quote is None:
                for prefix in cls.COMMENT_PREFIXES:
                    if text.startswith(prefix, index) and (index == 0 or text[index - 1].isspace()):
                        return text[:index]
            index += 1
        return text

    @staticmethod
    def splitKeyValue(line: str) -> tuple[str, str]:
        for separator in ('=', ':', '\t', ','):
            if separator in line:
                key, value = line.split(separator, 1)
                return key.strip(), value.strip()
        parts = str(line or '').split(None, 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
        return EMPTY_STRING, EMPTY_STRING

    def load(self):
        import configparser as _cp
        parser = _cp.ConfigParser(interpolation=None, delimiters=('=',), strict=False)
        try:
            stat = self.path.stat()
            self.modified = float(getattr(stat, 'st_mtime', 0.0) or 0.0)
            self.mtime_ns = int(getattr(stat, 'st_mtime_ns', int(self.modified * 1_000_000_000)) or 0)
        except Exception:
            self.modified = 0.0
            self.mtime_ns = 0
        if self.path.exists():
            current = 'default'
            normalized = []
            text = self.stripBlockComments(tracedReadText(self.path, encoding='utf-8', errors='replace'))
            for rawLine in text.splitlines():
                line = self.stripLineComment(rawLine).strip()
                if not line:
                    continue
                if line.startswith('[') and ']' in line:
                    current = line[1:line.index(']')].strip() or 'default'
                    normalized.append(f'[{current}]')
                    continue
                key, value = self.splitKeyValue(line)
                if key:
                    normalized.append(f'{key} = {value}')
            if normalized:
                parser.read_string('\n'.join(normalized))
        self.parser = parser
        self.data = self.asDict()
        self.settings = self._settingsFromData(self.data)
        return self

    def get(self, section: str, key: str, default: str = EMPTY_STRING) -> str:
        try:
            if self.parser is not None and self.parser.has_section(str(section)):
                return str(self.parser.get(str(section), str(key), fallback=default) or default)
        except Exception:
            recordException('classes/_config.py:INI.get', None)
        return str(default or EMPTY_STRING)

    @staticmethod
    def _settingsFromData(data: dict[str, dict[str, str]]) -> dict[str, str]:
        settings: dict[str, str] = {}
        try:
            payload = dict(data or {})
            generic_settings = dict(payload.get('settings', {}) or {})
            for key, value in generic_settings.items():
                value_text = str(value or EMPTY_STRING).strip()
                if value_text:
                    settings[str(key)] = value_text
            api_keys = dict(payload.get('api_keys', {}) or {})
            for key, value in api_keys.items():
                value_text = str(value or EMPTY_STRING).strip()
                if value_text:
                    settings[str(key)] = value_text
            for section, ini_key, settings_key in _INI_SETTINGS_MAP:
                sec = dict(payload.get(section, {}) or {})
                value_text = str(sec.get(ini_key, EMPTY_STRING) or EMPTY_STRING).strip()
                if settings_key == 'azure_openai_endpoint':
                    value_text = _normalizeEndpoint(value_text)
                    if not value_text:
                        continue
                if value_text and (settings_key not in settings or settings_key == 'azure_openai_endpoint'):
                    settings[str(settings_key)] = value_text
        except Exception:
            recordException('classes/_config.py:INI._settingsFromData', None)
        return settings


    def asDict(self) -> dict[str, dict[str, str]]:
        data: dict[str, dict[str, str]] = {}
        try:
            if self.parser is None:
                return data
            for section in self.parser.sections():
                data[str(section)] = {str(k): str(v) for k, v in self.parser.items(section)}
        except Exception:
            recordException('classes/_config.py:INI.asDict', None)
        return data

    def writeValues(self, updates: dict[str, dict[str, str]]) -> None:
        updates = {str(sec): {str(k): str(v) for k, v in dict(vals or {}).items()} for sec, vals in dict(updates or {}).items()}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        original = tracedReadText(self.path, encoding='utf-8', errors='replace') if self.path.exists() else EMPTY_STRING
        lines = original.splitlines()
        section_ranges: dict[str, list[int]] = {}
        for idx, raw in enumerate(lines):
            stripped = str(raw or EMPTY_STRING).strip()
            if stripped.startswith('[') and ']' in stripped:
                for span in section_ranges.values():
                    if span[1] == len(lines):
                        span[1] = idx
                current = stripped[1:stripped.index(']')].strip()
                section_ranges.setdefault(current, [idx, len(lines)])
        used: dict[str, set[str]] = {sec: set() for sec in updates}
        for sec, values in updates.items():
            span = section_ranges.get(sec)
            if span is None:
                continue
            for idx in range(span[0] + 1, span[1]):
                raw = lines[idx]
                body = self.stripLineComment(raw).strip()
                key, _old_value = self.splitKeyValue(body)
                key_l = str(key or EMPTY_STRING).strip()
                if key_l in values:
                    indent = raw[:len(raw) - len(raw.lstrip())]
                    lines[idx] = f'{indent}{key_l} = {values[key_l]}'
                    used.setdefault(sec, set()).add(key_l)
        for sec, values in updates.items():
            missing = [(k, v) for k, v in values.items() if k not in used.get(sec, set())]
            if not missing:
                continue
            span = section_ranges.get(sec)
            insert_at = span[1] if span is not None else len(lines)
            new_lines = []
            if span is None:
                if lines and lines[-1].strip():
                    new_lines.append(EMPTY_STRING)
                new_lines.append(f'[{sec}]')
            for k, v in missing:
                new_lines.append(f'{k} = {v}')
            lines[insert_at:insert_at] = new_lines
        text = '\n'.join(lines).rstrip() + '\n'
        tracedWriteText(self.path, text, encoding='utf-8')
        self.load()

    def syncWithSettingsDb(self, reason: str = 'ini-load') -> dict[str, int]:
        """Two-way newest-wins sync between config.ini and the local settings DB.

        The INI file is read first. Every setting has a modified timestamp in
        [settings_last_modified]; older files fall back to the config.ini file
        mtime. The SQLite settings.modified value is compared per key. Newest
        wins and the older store is updated.
        """
        stats = {'config_to_db': 0, 'db_to_config': 0, 'created_timestamps': 0, 'settings_seen': 0, 'skipped': 0}
        if os.environ.get('CUTIEPY_INI_DB_SYNC_ACTIVE'):
            return stats
        os.environ['CUTIEPY_INI_DB_SYNC_ACTIVE'] = '1'
        try:
            self.load()
            data = dict(self.data or {})
            config_values = dict(self.settings or {})
            modified_section = dict(data.get('settings_last_modified', {}) or {})
            file_modified = float(self.modified or 0.0)
            def ts_for(key: str) -> float:
                raw = modified_section.get('modified_' + key, modified_section.get(key, EMPTY_STRING))
                parsed = Config.parseModifiedTimestamp(raw)
                return float(parsed or file_modified or 0.0)
            sqlite_section = dict(data.get('sqlite', {}) or {})
            db_raw = str(sqlite_section.get('path', EMPTY_STRING) or 'cutiepy.db').strip() or 'cutiepy.db'
            db_path = Path(db_raw)
            if not db_path.is_absolute():
                db_path = CONFIG_APP_DIR / db_path
            db_path.parent.mkdir(parents=True, exist_ok=True)
            import sqlite3
            conn = sqlite3.connect(str(db_path))
            try:
                Config.ensureSettingsTableSqlite(conn)
                db_rows: dict[str, SettingsEntry] = {}
                for key, value, label, modified in conn.execute('SELECT key, value, label, modified FROM settings'):
                    db_rows[str(key or EMPTY_STRING)] = SettingsEntry(value=str(value or EMPTY_STRING), label=str(label or EMPTY_STRING), modified=Config.parseModifiedTimestamp(modified), row=(value, label, modified))
                updates: dict[str, dict[str, str]] = {}
                timestamp_updates: dict[str, str] = {}
                all_keys = set(config_values.keys()) | set(db_rows.keys())
                stats['settings_seen'] = len(all_keys)
                for key in sorted(all_keys):
                    if not key:
                        continue
                    config_value = str(config_values.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
                    config_time = ts_for(key) if config_value else 0.0
                    db_entry = db_rows.get(key)
                    db_value = str(getattr(db_entry, 'value', EMPTY_STRING) or EMPTY_STRING).strip() if db_entry else EMPTY_STRING
                    db_time = float(getattr(db_entry, 'modified', 0.0) or 0.0) if db_entry else 0.0
                    if config_value and (db_entry is None or config_time >= db_time or not db_value):
                        conn.execute('INSERT INTO settings(key,value,label,modified) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,label=excluded.label,modified=excluded.modified', (key, config_value, key, Config.formatModifiedTimestamp(config_time or time.time())))
                        timestamp_updates['modified_' + key] = Config.formatModifiedTimestamp(config_time or time.time())
                        stats['config_to_db'] += 1
                    elif db_value:
                        section, option = _iniLocationForSettingKey(key)
                        updates.setdefault(section, {})[option] = db_value
                        timestamp_updates['modified_' + key] = Config.formatModifiedTimestamp(db_time or time.time())
                        stats['db_to_config'] += 1
                    else:
                        stats['skipped'] += 1
                conn.commit()
            finally:
                conn.close()
            if timestamp_updates:
                updates.setdefault('settings_last_modified', {}).update(timestamp_updates)
            if updates:
                self.writeValues(updates)
            Config._INI_CONFIG_CACHE = IniConfigCache()
            Config.traceDbFlow('ini-sync-settings-db', reason=reason, stats=str(stats), db_path=str(db_path))
        except Exception as error:
            recordException('classes/_config.py:INI.syncWithSettingsDb', error)
            Config.traceDbFlow('ini-sync-settings-db-error', reason=reason, error=type(error).__name__, message=str(error))
        finally:
            os.environ.pop('CUTIEPY_INI_DB_SYNC_ACTIVE', None)
        return stats

    def regenerateConfig(self, defaultText: str, overwrite: bool = False):
        if overwrite or not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tracedWriteText(self.path, str(defaultText or EMPTY_STRING), encoding='utf-8')
        return self.load()




class Config:
    @staticmethod
    def loadRuntimeSettingsFile() -> dict:
        # config.ini is the primary store — JSON file is a legacy fallback only.
        result: dict = {}
        try:
            ini = Config.loadIniConfig()
            if ini:
                if 'db' in ini:
                    result['db'] = ini['db']
                if 'settings' in ini:
                    result['settings'] = dict(ini['settings'])
                if 'settings_last_modified' in ini:
                    result['settings_last_modified'] = dict(ini.get('settings_last_modified', {}) or {})
                if '_file_modified' in ini:
                    result['_file_modified'] = ini.get('_file_modified', 0.0)
        except Exception:
            recordException('classes/_config.py:150', None)
        return result


    @staticmethod
    def runtimeSettingsValues(payload: dict | None = None) -> dict:
        data = dict(payload or Config.loadRuntimeSettingsFile() or {})
        nested = dict(data.get('settings', {}) or {})
        merged = dict(nested)
        for key in _RUNTIME_SETTING_KEYS:
            if key in data and str(data.get(key, EMPTY_STRING) or EMPTY_STRING):
                merged[key] = str(data.get(key, EMPTY_STRING) or EMPTY_STRING)
        return merged


    @staticmethod
    def parseModifiedTimestamp(value) -> float:
        try:
            if value is None:
                return 0.0
            if isinstance(value, (int, float)):
                return float(value)
            text = str(value or EMPTY_STRING).strip()
            if not text:
                return 0.0
            try:
                return float(text)
            except Exception:
                pass
            try:
                return datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()
            except Exception:
                return 0.0
        except Exception:
            recordException('classes/_config.py:parseModifiedTimestamp', None)
            return 0.0


    @staticmethod
    def formatModifiedTimestamp(value: float | None = None) -> str:
        try:
            return datetime.datetime.fromtimestamp(float(time.time() if value is None else value)).isoformat()
        except Exception:
            return datetime.datetime.now().isoformat()


    @staticmethod
    def runtimeSettingsRows(payload: dict | None = None) -> dict[str, SettingsEntry]:
        data = dict(payload or Config.loadRuntimeSettingsFile() or {})
        values = Config.runtimeSettingsValues(data)
        modified_section = dict(data.get('settings_last_modified', {}) or {}) if isinstance(data.get('settings_last_modified', {}), dict) else {}
        file_modified = Config.parseModifiedTimestamp(data.get('_file_modified', 0.0))
        rows: dict[str, SettingsEntry] = {}
        for key, value in values.items():
            k = str(key)
            modified = Config.parseModifiedTimestamp(modified_section.get(f'modified_{k}', modified_section.get(k, file_modified))) or file_modified
            rows[k] = SettingsEntry(value=str(value or EMPTY_STRING), label=EMPTY_STRING, modified=float(modified or 0.0), row=(str(value or EMPTY_STRING), EMPTY_STRING, float(modified or 0.0)))
        return rows


    @staticmethod
    def settingsDbPath() -> Path:
        try:
            db = Config.runtimeDbSettings()
            raw = str((db or {}).get('path', EMPTY_STRING) or EMPTY_STRING).strip() or 'cutiepy.db'
            path = Path(raw)
            return path if path.is_absolute() else CONFIG_APP_DIR / path
        except Exception:
            return CONFIG_APP_DIR / 'cutiepy.db'


    @staticmethod
    def ensureSettingsTableSqlite(conn) -> None:
        cur = conn.cursor()
        cur.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, value TEXT, label TEXT, modified TEXT)')
        cols = [str(row[1]) for row in cur.execute('PRAGMA table_info(settings)').fetchall()]
        if 'modified' not in cols:
            cur.execute('ALTER TABLE settings ADD COLUMN modified TEXT')
        conn.commit()


    @staticmethod
    def readSettingsTableRows() -> dict[str, SettingsEntry]:
        rows: dict[str, SettingsEntry] = {}
        try:
            import sqlite3
            path = Config.settingsDbPath()
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path))
            try:
                Config.ensureSettingsTableSqlite(conn)
                for key, value, label, modified in conn.execute('SELECT key, value, label, modified FROM settings'):
                    rows[str(key or EMPTY_STRING)] = SettingsEntry(value=str(value or EMPTY_STRING), label=str(label or EMPTY_STRING), modified=Config.parseModifiedTimestamp(modified), row=(str(value or EMPTY_STRING), str(label or EMPTY_STRING), Config.parseModifiedTimestamp(modified)))
            finally:
                conn.close()
        except Exception as error:
            recordException('classes/_config.py:readSettingsTableRows', error)
        return rows


    @staticmethod
    def writeSettingsTableValue(key: str, value: str, label: str = EMPTY_STRING, modified: float | None = None) -> None:
        try:
            import sqlite3
            modified_seconds = float(time.time() if modified is None else modified)
            path = Config.settingsDbPath()
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path))
            try:
                Config.ensureSettingsTableSqlite(conn)
                conn.execute('INSERT INTO settings(key,value,label,modified) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,label=excluded.label,modified=excluded.modified', (str(key), str(value or EMPTY_STRING), str(label or EMPTY_STRING), Config.formatModifiedTimestamp(modified_seconds)))
                conn.commit()
            finally:
                conn.close()
        except Exception as error:
            recordException('classes/_config.py:writeSettingsTableValue', error)


    DEFAULT_CUTIEPY_CONFIG_TEXT = '# -----------------------------------------------------------------------------\n# CutiePy configuration file\n# -----------------------------------------------------------------------------\n# This file is meant to be edited by humans. It follows the Apache/httpd.conf\n# idea: settings are grouped by section, and the important options explain\n# themselves before you change them.\n#\n# Supported comments:\n#   # shell / Perl comments\n#   ; INI comments\n#   // C++ comments when used at the start of a line or after whitespace\n#   /* ... */ C-style block comments\n#   <!-- ... --> HTML/XML-style block comments\n#   =pod ... =cut and =begin ... =end Perl POD-style blocks\n#\n# Important: secrets are stored here only because the local desktop app needs\n# them. Do not paste this file into email, tickets, screenshots, or public repos.\n[about]\napplication = CutiePy / QDpie\ndebugger = FlatLine Debugger\ncreator = Trenton Tompkins\ncodebot = ChatGPT / CutiePy CodeBot\nwebsite = https://CutiePy.local\npersonal_website = https://TrentonTompkins.com\ngit_repository = not published in this config yet\nconfig_style = Apache-style commented INI with provider keys and startup comments\n\n# -----------------------------------------------------------------------------\n# Database selection\n# -----------------------------------------------------------------------------\n# backend chooses where CutiePy stores launcher/app settings and debugger\n# records. Use sqlite for the bundled local file database or mariadb/mysql for\n# an external MariaDB server.\n[database]\n# backend = sqlite or mariadb.\nbackend = sqlite\n\n# SQLite settings used when database.backend = sqlite.\n[sqlite]\n# Local SQLite database path, relative to this folder unless absolute.\npath = cutiepy.db\nbackend = sqlite\n\n# MariaDB/MySQL settings used when database.backend = mariadb.\n[mariadb]\nhost = 127.0.0.1\nport = 3306\nuser = root\n# Leave blank if your local MariaDB root account has no password.\npassword = \ndatabase = cutiepy\n\n# -----------------------------------------------------------------------------\n# Direct provider API keys\n# -----------------------------------------------------------------------------\n# These keys call the normal provider APIs. They do not grant Azure management\n# access and cannot list Azure OpenAI deployments by themselves.\n[api_keys]\n# OpenAI/ChatGPT API key for api.openai.com.\nopenai_api_key = \n# Google Gemini API key for generativelanguage.googleapis.com.\ngemini_api_key = \n# Claude / Anthropic API key.\nanthropic_api_key = \n# xAI/Grok API key for api.x.ai.\nxai_api_key = \n# xAI OpenAI-compatible API base URL.\nxai_base_url = https://api.x.ai/v1\n# Default Grok model for --chat grok.\ngrok_model_choice = grok-4.20-reasoning\n\n# -----------------------------------------------------------------------------\n# Microsoft Azure OpenAI / Azure AI Services\n# -----------------------------------------------------------------------------\n# endpoint and api_key call an already-known Azure OpenAI deployment.\n#\n# Deployment discovery is different: it uses Azure Resource Manager, so it\n# needs subscription_id, resource_group, account_name, tenant_id, client_id,\n# and client_secret, or a temporary access_token / az login fallback.\n#\n# In App registrations, client_id is the Application (client) ID. client_secret\n# is the secret VALUE from Certificates & secrets. client_secret_id is optional\n# metadata and is not accepted by OAuth in place of the secret value.\n[azure]\n# Example: https://YOUR-RESOURCE.openai.azure.com/\nendpoint = \n# Azure OpenAI inference key for calling a known deployment.\napi_key = \napi_key1 = \napi_key2 = \n# Exact deployed Azure deployment name. This is not the base model name.\ndeployment_name = \n# Azure subscription UUID that owns the Azure OpenAI/Azure AI resource.\nsubscription_id = \n# Resource group containing the Azure OpenAI/Azure AI Services account.\nresource_group = \n# Azure AI/Cognitive Services account name, e.g. CutiePy.\naccount_name = \n# Optional temporary Azure management bearer token. Usually leave blank.\naccess_token = \n# Friendly app registration name. This is not used as the OAuth client_id.\napp_name = CutiePy\n# Directory (tenant) ID from Microsoft Entra ID. Required for client-secret auth.\ntenant_id = \n# Application (client) ID from the App Registration Overview page.\nclient_id = \n# Client secret VALUE from Certificates & secrets. Keep private and rotate if exposed.\nclient_secret = \n# Optional secret ID metadata. OAuth needs the secret VALUE above, not this ID.\nclient_secret_id = \n\n# -----------------------------------------------------------------------------\n# Ollama local model runtime\n# -----------------------------------------------------------------------------\n# Ollama runs locally. CutiePy should discover/start the daemon and list\n# installed models from /api/tags instead of asking for a host or assuming\n# one hardcoded model. Set executable only if ollama is not on PATH.\n[ollama]\n# Base URL for the local Ollama daemon. Default port is 11434.\nhost = http://127.0.0.1:11434\n# Last selected installed model. Leave blank to ask from the discovered model list.\nmodel_choice = gpt-oss:20b\n# Optional full path to ollama.exe/ollama when it is not discoverable on PATH.\nexecutable = \n# 1 lets CutiePy start ollama serve when the daemon is off.\nauto_start = 1\n\n# Per-setting timestamps used by newest-wins DB <-> config.ini sync.\n# Normally you do not edit these by hand. CutiePy updates them when it\n# writes settings from the UI, chat test, DB sync, or startup repair code.\n[settings_last_modified]\nmodified_azure_app_name = 2026-04-30T01:42:47.018209\nmodified_azure_client_secret =\nmodified_azure_account_name =\nmodified_azure_client_secret_id =\nmodified_ollama_host = 2026-04-30T03:48:35.606995\nmodified_ollama_model_choice = 2026-04-30T03:05:14.174014\nmodified_about.application = 2026-05-01T22:10:30\nmodified_about.codebot = 2026-05-01T22:10:30\nmodified_about.config_style = 2026-05-01T22:10:30\nmodified_about.creator = 2026-05-01T22:10:30\nmodified_about.debugger = 2026-05-01T22:10:30\nmodified_about.git_repository = 2026-05-01T22:10:30\nmodified_about.personal_website = 2026-05-01T22:10:30\nmodified_about.website = 2026-05-01T22:10:30\nmodified_anthropic_api_key =\nmodified_azure_access_token =\nmodified_azure_client_id =\nmodified_azure_deployment_name =\nmodified_azure_openai_endpoint = 2026-05-01T18:16:05.424739\nmodified_azure_openai_key = \nmodified_azure_openai_key1 = \nmodified_azure_openai_key2 = \nmodified_azure_resource_group =\nmodified_azure_subscription_id =\nmodified_azure_tenant_id =\nmodified_database.backend = 2026-05-01T22:10:30\nmodified_gemini_api_key =\nmodified_mariadb.database = 2026-05-01T22:10:30\nmodified_mariadb.host = 2026-05-01T22:10:30\nmodified_mariadb.port = 2026-05-01T22:10:30\nmodified_mariadb.user = 2026-05-01T22:10:30\nmodified_ollama_auto_start = 2026-05-01T22:10:30\nmodified_ollama_executable = 2026-05-01T18:16:05.424739\nmodified_openai_api_key =\nmodified_snapshots.save = 2026-05-01T22:10:30\nmodified_sqlite.backend = 2026-05-01T22:10:30\nmodified_sqlite.path = 2026-05-01T22:10:30\nmodified_startup.show_help_on_startup = 2026-05-01T22:10:30\nmodified_terminal_font.color = 2026-05-01T22:10:30\nmodified_terminal_font.color_face = 2026-05-01T22:10:30\nmodified_terminal_font.color_file = 2026-05-01T22:10:30\nmodified_terminal_font.colored_font = 2026-05-01T22:10:30\nmodified_terminal_font.colored_fonts = 2026-05-01T22:10:30\nmodified_terminal_font.console_host_height = 2026-05-01T22:10:30\nmodified_terminal_font.console_host_width = 2026-05-01T22:10:30\nmodified_terminal_font.default_color_otf_file = 2026-05-01T22:10:30\nmodified_terminal_font.default_color_woff2_file = 2026-05-01T22:10:30\nmodified_terminal_font.default_color_wolf2_file = 2026-05-01T22:10:30\nmodified_terminal_font.default_otf_file = 2026-05-01T22:10:30\nmodified_terminal_font.default_woff2_file = 2026-05-01T22:10:30\nmodified_terminal_font.default_wolf2_file = 2026-05-01T22:10:30\nmodified_terminal_font.mono_face = 2026-05-01T22:10:30\nmodified_terminal_font.mono_file = 2026-05-01T22:10:30\nmodified_terminal_font.repair_ascender = 2026-05-01T22:10:30\nmodified_terminal_font.repair_descender = 2026-05-01T22:10:30\nmodified_terminal_font.repair_padding = 2026-05-01T22:10:30\nmodified_terminal_font.repair_target_width = 2026-05-01T22:10:30\nmodified_terminal_font.repair_win_ascent = 2026-05-01T22:10:30\nmodified_terminal_font.repair_win_descent = 2026-05-01T22:10:30\nmodified_terminal_font.show_preview_on_change = 2026-05-01T22:10:30\nmodified_terminal_font.windows_terminal_size = 2026-05-01T22:10:30\nmodified_trace.buffer_size = 2026-05-01T22:10:30\nmodified_updates.auto_check = 2026-05-01T22:10:30\nmodified_updates.channel = 2026-05-01T22:10:30\n\n# Update channel and auto-check behavior.\n[updates]\n# 1 enables update checks; 0 disables them.\nauto_check = 1\n# stable, beta, dev, or another update channel name.\nchannel = stable\n\n=pod\nStartup UI options\n\nshow_help_on_startup controls whether CutiePy opens the Help Center modal\nafter the main window is built. Valid values include true/false, yes/no,\non/off, or 1/0. Leave false while debugging offscreen startup.\n=cut\n[startup]\n# true opens Help Center automatically after startup.\nshow_help_on_startup = false\n\n=begin trace_notes\nTrace buffering notes\n\nbuffer_size is a line count, not kilobytes. Larger values reduce write churn\nduring verbose startup traces; smaller values make crashes appear sooner.\n=end trace_notes\n[trace]\n# Number of trace lines to buffer before flushing.\nbuffer_size = 50\n\n/*\nSnapshot save targets are bitmask-style names, not sizes.\nAllowed target names: database, text, series_zips.\nExamples: save = text | database, save = eAll & ~series_zips, save = none.\n*/\n[snapshots]\n# Where runtime snapshots are saved. Default: text.\nsave = text\n\n=pod\nFlatLine / PowerShell terminal font settings\n\nThese settings control the font that start.py installs/applies before the\ndebugger banner relies on box glyphs, Braille, and emoji. The mono font is\nthe safest ConsoleHost default; the color font is intended for terminals\nthat can actually render color emoji glyphs.\n\nUseful flags: --font, --fonts, --repair-font, --extract-glyph.\n=cut\n[terminal_font]\n# off/mono uses default.otf. on/color uses default-color.otf.\ncolor = off\ncolored_font = 0\ncolored_fonts = 0\ndefault_otf_file = fonts/default.otf\ndefault_color_otf_file = fonts/default-color.otf\ndefault_woff2_file = fonts/default.otf\ndefault_color_woff2_file = fonts/default-color.otf\ndefault_wolf2_file = fonts/default.otf\ndefault_color_wolf2_file = fonts/default-color.otf\nmono_face = default.otf\ncolor_face = default-color.otf\nmono_file = fonts/default.otf\ncolor_file = fonts/default-color.otf\n# Font size written to Windows Terminal profile defaults.\nwindows_terminal_size = 18\nconsole_host_width = 0\nconsole_host_height = 28\nrepair_target_width = 600\nrepair_ascender = 800\nrepair_descender = -250\nrepair_padding = 20\nrepair_win_ascent = 800\nrepair_win_descent = 250\n# 1 shows a preview after font repairs/changes; 0 suppresses it.\nshow_preview_on_change = 1\n\n# Miscellaneous app settings that do not yet have a dedicated section.\n# If a DB setting uses section.option form, the sync code writes it to that\n# named section instead of dumping everything here.\n[settings]\n\n# -----------------------------------------------------------------------------\n# Optional second Azure OpenAI account profile\n# -----------------------------------------------------------------------------\n# Kept for future account/deployment switching. The app may not use this yet.\n[azure_secondary]\nendpoint = \napi_key1 = \napi_key2 = \nresource_group = \naccount_name = \n\n# -----------------------------------------------------------------------------\n# Legacy compatibility sections\n# -----------------------------------------------------------------------------\n[terminal]\nflatline_terminal = true\n\n[fonts]\ncolored_font = true\n'


    @staticmethod
    def cutiepyConfigPath() -> Path:
        return CONFIG_APP_DIR / 'config.ini'


    @staticmethod
    def canonicalCutiePyConfigPath() -> Path:
        return CONFIG_APP_DIR / 'config.ini'


    @staticmethod
    def ensureIniConfigExists() -> Path:
        ini_path = Config.cutiepyConfigPath()
        canonical_path = Config.canonicalCutiePyConfigPath()
        try:
            canonical_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            recordException('classes/_config.py:231', None)
            pass
        if ini_path.exists() and ini_path != canonical_path:
            try:
                tracedWriteText(canonical_path, tracedReadText(ini_path, encoding='utf-8'), encoding='utf-8')
                Config.traceDbFlow('ensureIniConfigExists-migrated', from_path=str(ini_path), ini_path=str(canonical_path), backend='sqlite')
                try:
                    ini_path.unlink()
                except Exception:
                    recordException('classes/_config.py:239', None)
                    pass
                return canonical_path
            except Exception as error:
                recordException('classes/_config.py:242', error)
                Config.traceDbFlow('ensureIniConfigExists-migrate-error', from_path=str(ini_path), ini_path=str(canonical_path), error=type(error).__name__, message=str(error))
                return ini_path
        if canonical_path.exists():
            return canonical_path
        try:
            tracedWriteText(canonical_path, DEFAULT_CUTIEPY_CONFIG_TEXT, encoding='utf-8')
            Config.traceDbFlow('ensureIniConfigExists-created', ini_path=str(canonical_path), backend='sqlite')
        except Exception as error:
            recordException('classes/_config.py:250', error)
            Config.traceDbFlow('ensureIniConfigExists-error', ini_path=str(canonical_path), error=type(error).__name__, message=str(error))
            raise
        return canonical_path



    _INI_CONFIG_CACHE = IniConfigCache()


    @staticmethod
    def _cloneIniConfigData(data: dict | None) -> dict:
        payload = dict(data or {})
        cloned = {}
        for key, value in payload.items():
            if isinstance(value, dict):
                cloned[str(key)] = dict(value)
            else:
                cloned[str(key)] = value
        return cloned


    @staticmethod
    def loadIniConfig(forceReload: bool = False) -> dict:
        """Read config.ini next to cutiepy.py. Supports [database], [sqlite], and [mariadb]."""
        try:
            import configparser as _cp
            ini = Config.ensureIniConfigExists()
            try:
                stat = ini.stat()
                cache_path = str(ini.resolve())
                cache_mtime = int(getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1_000_000_000)))
                cache_size = int(getattr(stat, 'st_size', 0) or 0)
            except Exception:
                recordException('classes/_config.py:288', None)
                cache_path = str(ini)
                cache_mtime = None
                cache_size = None
            cache = Config._INI_CONFIG_CACHE
            if (not forceReload) and cache.is_valid(cache_path, cache_mtime, cache_size):
                return Config._cloneIniConfigData(cache.data)
            ini_obj = INI(ini).load()
            if str(os.environ.get('CUTIEPY_SKIP_INI_DB_SYNC', EMPTY_STRING) or EMPTY_STRING).strip().lower() not in {'1', 'true', 'yes', 'on'}:
                ini_obj.syncWithSettingsDb(reason='loadIniConfig')
            cfg = ini_obj.parser
            if cfg is None:
                cfg = _cp.ConfigParser(interpolation=None, delimiters=('=',), strict=False)
            Config.traceDbFlow('loadIniConfig-read', ini_path=str(ini), sections=','.join(cfg.sections()))
            result = {'_file_modified': float((cache_mtime or 0) / 1_000_000_000) if cache_mtime else 0.0}
            database_section = cfg['database'] if 'database' in cfg else None
            sqlite_section = cfg['sqlite'] if 'sqlite' in cfg else None
            mariadb_section = cfg['mariadb'] if 'mariadb' in cfg else (cfg['mysql'] if 'mysql' in cfg else None)
            backend_name = 'sqlite'
            if database_section is not None:
                backend_name = str(database_section.get('backend', backend_name) or backend_name).strip().lower() or 'sqlite'
            result['database'] = {CutiePyDictKey.BACKEND: backend_name}
            if sqlite_section is not None:
                result['sqlite'] = {
                    CutiePyDictKey.PATH: str(sqlite_section.get('path', EMPTY_STRING) or EMPTY_STRING).strip(),
                }
            if mariadb_section is not None:
                result['mariadb'] = {
                    CutiePyDictKey.HOST: str(mariadb_section.get('host', EMPTY_STRING) or EMPTY_STRING).strip(),
                    CutiePyDictKey.PORT: str(mariadb_section.get('port', EMPTY_STRING) or EMPTY_STRING).strip(),
                    CutiePyDictKey.USER: str(mariadb_section.get('user', EMPTY_STRING) or EMPTY_STRING).strip(),
                    CutiePyDictKey.PASSWORD: str(mariadb_section.get('password', EMPTY_STRING) or EMPTY_STRING),
                    CutiePyDictKey.DATABASE: str(mariadb_section.get('database', EMPTY_STRING) or EMPTY_STRING).strip(),
                }
            if backend_name == 'mariadb':
                result['db'] = dict(result.get('mariadb', {}) or {})
                result['db'][CutiePyDictKey.BACKEND] = 'mariadb'
            else:
                result['db'] = {CutiePyDictKey.PATH: str((result.get('sqlite', {}) or {}).get('path', EMPTY_STRING) or EMPTY_STRING).strip(), CutiePyDictKey.BACKEND: backend_name}
            # Read API key sections into result['settings']
            # Also read [api_keys] section directly — keys may be stored there
            ini_settings: dict[str, str] = {}
            api_keys_sec = cfg['api_keys'] if 'api_keys' in cfg else None
            if api_keys_sec is not None:
                for key in api_keys_sec:
                    val = str(api_keys_sec.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
                    if val:
                        ini_settings[str(key)] = val
            for section, ini_key, settings_key in _INI_SETTINGS_MAP:
                # Skip if already loaded from [api_keys] with a non-empty value
                if settings_key in ini_settings:
                    continue
                sec = cfg[section] if section in cfg else None
                if sec is not None:
                    val = str(sec.get(ini_key, EMPTY_STRING) or EMPTY_STRING).strip()
                    if settings_key == 'azure_openai_endpoint':
                        val = _normalizeEndpoint(val)
                        if not val:
                            continue
                    if val:
                        ini_settings[settings_key] = val
            if ini_settings:
                result['settings'] = ini_settings
            if 'settings_last_modified' in cfg:
                result['settings_last_modified'] = {str(k): str(v) for k, v in cfg['settings_last_modified'].items()}
            Config._INI_CONFIG_CACHE = IniConfigCache(
                path=cache_path,
                mtime_ns=cache_mtime,
                size=cache_size,
                data=Config._cloneIniConfigData(result),
            )
            Config.traceDbFlow('loadIniConfig-result', ini_path=str(ini), backend=backend_name, has_sqlite=int('sqlite' in result), has_mariadb=int('mariadb' in result), db_keys=','.join(sorted((result.get('db', {}) or {}).keys())))
            return Config._cloneIniConfigData(result)
        except Exception as error:
            recordException('classes/_config.py:332', error)
            Config.traceDbFlow('loadIniConfig-error', error=type(error).__name__, message=str(error))
            raise


    @staticmethod
    def loadIniDbSettings() -> dict:
        return Config.loadIniConfig().get('db', {})


    @staticmethod
    def runtimeDbSettings(payload: dict | None = None) -> dict:
        data = dict(payload or Config.loadRuntimeSettingsFile() or {})
        nested = dict(data.get('db', {}) or {})
        settingsNested = dict(data.get('settings', {}) or {}) if isinstance(data.get('settings', {}), dict) else {}
        settingsDb = dict(settingsNested.get('db', {}) or {}) if isinstance(settingsNested.get('db', {}), dict) else {}
        ini_config = Config.loadIniConfig()
        env_backend = str(os.environ.get('FLATLINE_DB_BACKEND', EMPTY_STRING) or EMPTY_STRING).strip().lower()
        ini_backend = str((ini_config.get('database', {}) or {}).get('backend', EMPTY_STRING) or EMPTY_STRING).strip().lower()
        backend = str(data.get('db_backend', data.get('dbBackend', nested.get('backend', settingsDb.get('backend', env_backend or ini_backend or 'sqlite')))) or 'sqlite').strip().lower()
        merged = {}
        for source in (settingsDb, nested):
            for key, value in dict(source or {}).items():
                if value not in (None, EMPTY_STRING):
                    merged[str(key)] = value
        merged['backend'] = backend or 'sqlite'
        if merged['backend'] == 'mariadb':
            compatibility_values = {
                CutiePyDictKey.HOST: str(data.get('db_host', data.get('dbHost', settingsNested.get('db_host', settingsNested.get('dbHost', merged.get('host', os.environ.get('FLATLINE_DB_HOST', EMPTY_STRING)))))) or EMPTY_STRING).strip(),
                CutiePyDictKey.PORT: str(data.get('db_port', data.get('dbPort', settingsNested.get('db_port', settingsNested.get('dbPort', merged.get('port', os.environ.get('FLATLINE_DB_PORT', EMPTY_STRING)))))) or EMPTY_STRING).strip(),
                CutiePyDictKey.USER: str(data.get('db_user', data.get('dbUser', settingsNested.get('db_user', settingsNested.get('dbUser', merged.get('user', os.environ.get('FLATLINE_DB_USER', EMPTY_STRING)))))) or EMPTY_STRING).strip(),
                CutiePyDictKey.PASSWORD: str(data.get('db_password', data.get('dbPass', settingsNested.get('db_password', settingsNested.get('dbPass', merged.get('password', os.environ.get('FLATLINE_DB_PASS', EMPTY_STRING)))))) or EMPTY_STRING),
                CutiePyDictKey.DATABASE: str(data.get('db_database', data.get('db_name', data.get('dbName', settingsNested.get('db_database', settingsNested.get('db_name', settingsNested.get('dbName', merged.get('database', os.environ.get('FLATLINE_DB_NAME', EMPTY_STRING)))))))) or EMPTY_STRING).strip(),
            }
            for key, value in compatibility_values.items():
                if value not in (None, EMPTY_STRING):
                    merged[key] = value
            if not merged.get('host') or not merged.get('database'):
                merged.update(dict(ini_config.get('mariadb', {}) or {}))
            elif not merged.get('password'):
                ini_maria = dict(ini_config.get('mariadb', {}) or {})
                if ini_maria.get('password'):
                    merged['password'] = ini_maria['password']
        else:
            sqlite_compatibility_values = {
                CutiePyDictKey.PATH: str(data.get('sqlite_path', data.get('sqlitePath', settingsNested.get('sqlite_path', settingsNested.get('sqlitePath', merged.get('path', os.environ.get('FLATLINE_SQLITE_PATH', EMPTY_STRING)))))) or EMPTY_STRING).strip(),
            }
            for key, value in sqlite_compatibility_values.items():
                if value not in (None, EMPTY_STRING):
                    merged[key] = value
            if not merged.get('path'):
                merged.update(dict(ini_config.get('sqlite', {}) or {}))
            for _maria_only_key in ('host', 'port', 'user', 'password', 'database'):
                merged.pop(_maria_only_key, None)
        return merged


    @staticmethod
    def saveIniSection(section: str, values: dict):
        """Write values to config.ini while preserving comments and untouched sections."""
        try:
            ini_path = Config.ensureIniConfigExists()
            Config.traceDbFlow('saveIniSection-write', ini_path=str(ini_path), section=str(section), keys=','.join(sorted(str(k) for k in dict(values or {}).keys())))
            INI(ini_path).load().writeValues({str(section): {str(k): str(v) for k, v in dict(values or {}).items()}})
            Config._INI_CONFIG_CACHE = IniConfigCache()
        except Exception as err:
            recordException('classes/_config.py:411', err)
            Config.traceDbFlow('saveIniSection-error', section=str(section), error=type(err).__name__, message=str(err))
            raise


    @staticmethod
    def saveRuntimeSettingsFile(payload: dict | None) -> dict:
        current = Config.loadRuntimeSettingsFile()
        merged = dict(current | dict(payload or {}))
        db_payload = dict(merged.get('db', {}) or {}) if isinstance(merged.get('db', {}), dict) else {}
        if db_payload:
            try:
                backend_name = str(db_payload.get('backend', EMPTY_STRING) or EMPTY_STRING).strip().lower()
                if backend_name == 'mariadb':
                    Config.saveIniSection('mariadb', db_payload)
                elif backend_name == 'sqlite':
                    Config.saveIniSection('sqlite', db_payload)
                else:
                    Config.saveIniSection('database', db_payload)
                merged.pop('db', None)
            except Exception:
                recordException('classes/_config.py:431', None)
        # Write API key settings back to their config.ini sections
        settings_payload = dict(merged.get('settings', {}) or {})
        if settings_payload:
            try:
                # Build per-section dicts from _INI_SETTINGS_MAP
                sections: dict[str, dict[str, str]] = {}
                for section, ini_key, settings_key in _INI_SETTINGS_MAP:
                    val = str(settings_payload.get(settings_key, EMPTY_STRING) or EMPTY_STRING).strip()
                    if val:
                        sections.setdefault(section, {})[ini_key] = val
                now_seconds = Config.parseModifiedTimestamp((dict(merged.get('settings_last_modified', {}) or {}) or {}).get('_modified_epoch', 0.0)) or time.time()
                timestamp_updates = {f'modified_{str(k)}': Config.formatModifiedTimestamp(now_seconds) for k, v in settings_payload.items() if str(v or EMPTY_STRING)}
                for section, values in sections.items():
                    Config.saveIniSection(section, values)
                if timestamp_updates:
                    Config.saveIniSection('settings_last_modified', timestamp_updates)
                merged.pop('settings', None)
            except Exception as error:
                recordException('classes/_config.py:435', error)
                Config.warnNonfatal('saveRuntimeSettingsFile', error)
        return merged


    @staticmethod
    def callOrValue(target, *args, **kwargs):
        if callable(target):
            try:
                return target(*args, **kwargs)
            except TypeError:
                recordException('classes/_config.py:445', None)
                return target
        return target


    @staticmethod
    def storedWidgetTemplate(name: str, replacements: dict | None = None) -> str:
        library = embeddedWidgetLibrary()
        if library is None:
            return EMPTY_STRING
        text = EMPTY_STRING
        try:
            text = str(library.getStoredHTMLWidget(name, replacements or {}) or EMPTY_STRING)
        except Exception:
            recordException('classes/_config.py:458', None)
            text = EMPTY_STRING
        if not text:
            try:
                text = str(library.toString(name) or EMPTY_STRING)
            except Exception:
                recordException('classes/_config.py:463', None)
                text = EMPTY_STRING
        for key, value in dict(replacements or {}).items():
            text = text.replace(str(key), str(value))
        if '{{' in text or '}}' in text:
            text = text.replace('{{', '{').replace('}}', '}')
        return text

    @staticmethod
    def reconfigureConsoleStream(stream):
        try:
            reconfigure = getattr(stream, 'reconfigure', None)
            if callable(reconfigure):
                reconfigure(errors='replace')
        except Exception:
            recordException('classes/_config.py:477', None)
            pass


    @staticmethod
    def safeConsolePrint(*parts, file=None, sep=' ', end='\n', flush=False):
        stream = file if file is not None else sys.stdout
        try:
            encoding = str(getattr(stream, 'encoding', EMPTY_STRING) or 'utf-8')
        except Exception:
            recordException('classes/_config.py:486', None)
            encoding = 'utf-8'
        try:
            text = sep.join(str(part) for part in parts)
        except Exception:
            recordException('classes/_config.py:490', None)
            text = ' '.join(repr(part) for part in parts)
        try:
            safeText = text.encode(encoding, 'replace').decode(encoding, 'replace')
        except Exception:
            recordException('classes/_config.py:494', None)
            safeText = text.encode('utf-8', 'replace').decode('utf-8', 'replace')
        try:
            stream.write(safeText)
            if end:
                stream.write(str(end))
            if flush:
                stream.flush()
        except Exception:
            recordException('classes/_config.py:502', None)
            try:
                fallback = safeText.encode('ascii', 'replace').decode('ascii', 'replace')
                stream.write(fallback)
                if end:
                    stream.write(str(end))
                if flush:
                    stream.flush()
            except Exception:
                recordException('classes/_config.py:510', None)
                pass


    # console streams are reconfigured after class construction


    PS_BRIGHT_GREEN_SUCCESS = '\x1b[1;38;2;17;255;17mSUCCESS!\x1b[0m'  # bold neon green #1F1 / RGB(17,255,17)
    PS_BRIGHT_RED_FAILED = '\x1b[1;38;2;255;17;17mFAILED!\x1b[0m'  # bold bright red
    PS_BRIGHT_YELLOW_PARTIAL = '\x1b[1;93mPARTIAL!\x1b[0m'

    @staticmethod
    def warnNonfatal(context: str, error=None):
        try:
            _globalExceptionWarn = getattr(__builtins__ if isinstance(__builtins__, dict) else __builtins__, 'globalExceptionWarn', None) or globals().get('globalExceptionWarn')
            if callable(_globalExceptionWarn):
                return _globalExceptionWarn(context, error, includeTraceback=False)
        except Exception:
            recordException('classes/_config.py:525', None)
        try:
            print(f"[WARNING:{context}] {error}", file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_config.py:528', None)
        return EMPTY_STRING

    @staticmethod
    def warnRuntime(context: str, error=None):
        return Config.warnNonfatal(context, error)


    @staticmethod
    def traceSettingsFlow(step: str, **fields):
        try:
            parts = []
            for key, value in dict(fields or {}).items():
                if value is None:
                    rendered = 'None'
                elif isinstance(value, bool):
                    rendered = '1' if value else '0'
                else:
                    rendered = str(value)
                parts.append(f"{key}={rendered}")
            suffix = (' ' + ' '.join(parts)) if parts else EMPTY_STRING
            print(f"[TRACE:settings] step={step}{suffix}", file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_config.py:551', None)
            pass


    @staticmethod
    def traceSettingsSql(step: str, sql: str = EMPTY_STRING, params=None, **fields):
        try:
            payload = dict(fields or {})
            payload['sql'] = str(sql or EMPTY_STRING)
            if params is not None:
                try:
                    if isinstance(params, dict):
                        rendered_params = {str(k): (None if v is None else str(v)) for k, v in params.items()}
                    elif isinstance(params, (list, tuple)):
                        rendered_params = [None if v is None else str(v) for v in params]
                    else:
                        rendered_params = str(params)
                except Exception:
                    recordException('classes/_config.py:568', None)
                    rendered_params = str(params)
                payload['params'] = rendered_params
            Config.traceSettingsFlow(step, **payload)
        except Exception:
            recordException('classes/_config.py:572', None)
            pass


    @staticmethod
    def traceDbFlow(step: str, **fields):
        try:
            parts = []
            for key, value in dict(fields or {}).items():
                if value is None:
                    rendered = 'None'
                elif isinstance(value, bool):
                    rendered = '1' if value else '0'
                else:
                    rendered = str(value)
                parts.append(f"{key}={rendered}")
            suffix = (' ' + ' '.join(parts)) if parts else EMPTY_STRING
            print(f"[TRACE:db] step={step}{suffix}", file=sys.stderr, flush=True)
        except Exception:
            recordException('classes/_config.py:590', None)
            pass


    @staticmethod
    def ucwords(value: str) -> str:
        textValue = str(value or EMPTY_STRING).replace('_', ' ').replace('-', ' ').strip()
        return ' '.join(part[:1].upper() + part[1:] for part in textValue.split()) if textValue else EMPTY_STRING


    @staticmethod
    def warnMissingFile(path, context="FILE READ"):
        try:
            name = Path(path).name
        except Exception:
            recordException('classes/_config.py:604', None)
            name = str(path)
        print(f"[WARNING:{context}] missing file: {name}", file=sys.stderr, flush=True)


    @staticmethod
    def safeReadTextFile(path, encoding="utf-8", errors="replace", default=EMPTY_STRING, context="FILE READ"):
        try:
            target = Path(path)
            if not target.exists():
                warnMissingFile(target, context=context)
                return default
            return tracedReadText(target, encoding=encoding, errors=errors)
        except Exception as error:
            recordException('classes/_config.py:617', error)
            print(f"[WARNING:{context}] read failed for {path}: {error}", file=sys.stderr, flush=True)
            return default


    @staticmethod
    def safeReadBytesFile(path, default=b"", context="FILE READ"):
        try:
            target = Path(path)
            if not target.exists():
                warnMissingFile(target, context=context)
                return default
            return target.read_bytes()
        except Exception as error:
            recordException('classes/_config.py:630', error)
            print(f"[WARNING:{context}] read failed for {path}: {error}", file=sys.stderr, flush=True)
            return default


    @staticmethod
    def qtEnumInt(value, default=0):
        try:
            raw = getattr(value, DICT_VALUE, value)
            return int(raw)
        except Exception:
            recordException('classes/_config.py:640', None)
            return int(default)


    class Settings:
        """Runtime settings bag loaded from the MariaDB settings table."""
        def __init__(self, app):
            self.app = app
            self._entries: dict[str, SettingsEntry] = {}

        # Backward-compatible accessors (read-only views over _entries).
        @property
        def rows(self) -> dict:
            return {k: e.row for k, e in self._entries.items()}

        @property
        def values(self) -> dict:
            return {k: e.value for k, e in self._entries.items()}

        @property
        def labels(self) -> dict:
            return {k: e.label for k, e in self._entries.items()}

        def load(self):
            Config.traceSettingsFlow('Settings.load-enter', databaseReady=bool(getattr(self.app, 'databaseReady', False)))
            runtime = Config.loadRuntimeSettingsFile()
            iniRows = Config.runtimeSettingsRows(runtime)
            dbRows = Config.readSettingsTableRows()
            self._entries = {}
            iniWins = dbWins = 0
            for key in sorted(set(iniRows.keys()) | set(dbRows.keys())):
                iniEntry = iniRows.get(key)
                dbEntry = dbRows.get(key)
                chosen = iniEntry or dbEntry
                if key not in _DB_ONLY_SETTING_KEYS and iniEntry is not None and dbEntry is not None:
                    iniValue = str(iniEntry.value or EMPTY_STRING)
                    dbValue = str(dbEntry.value or EMPTY_STRING)
                    if iniValue and (not dbValue or float(iniEntry.modified or 0.0) >= float(dbEntry.modified or 0.0)):
                        chosen = iniEntry; iniWins += 1
                    elif dbValue:
                        chosen = dbEntry; dbWins += 1
                    elif iniValue:
                        chosen = iniEntry; iniWins += 1
                elif key in _DB_ONLY_SETTING_KEYS and dbEntry is not None:
                    chosen = dbEntry; dbWins += 1
                elif iniEntry is not None:
                    chosen = iniEntry; iniWins += 1
                elif dbEntry is not None:
                    chosen = dbEntry; dbWins += 1
                if chosen is None:
                    continue
                self._entries[key] = SettingsEntry(value=str(chosen.value or EMPTY_STRING), label=str(chosen.label or EMPTY_STRING), modified=float(chosen.modified or 0.0), row=(str(chosen.value or EMPTY_STRING), str(chosen.label or EMPTY_STRING), float(chosen.modified or 0.0)))
                try:
                    if key not in _DB_ONLY_SETTING_KEYS and iniEntry is not None and (dbEntry is None or str(dbEntry.value or EMPTY_STRING) != str(chosen.value or EMPTY_STRING) or abs(float(dbEntry.modified or 0.0) - float(chosen.modified or 0.0)) > 0.001):
                        Config.writeSettingsTableValue(key, chosen.value, chosen.label, chosen.modified or time.time())
                    elif key not in _DB_ONLY_SETTING_KEYS and dbEntry is not None and chosen is dbEntry and (iniEntry is None or str(iniEntry.value or EMPTY_STRING) != str(chosen.value or EMPTY_STRING) or abs(float(iniEntry.modified or 0.0) - float(chosen.modified or 0.0)) > 0.001):
                        Config.saveRuntimeSettingsFile({'settings': {key: chosen.value}, 'settings_last_modified': {'_modified_epoch': chosen.modified or time.time()}})
                except Exception as sync_error:
                    recordException('classes/_config.py:Settings.load-sync', sync_error)
            Config.traceSettingsFlow('Settings.load-exit', ini_rows=len(iniRows), db_rows=len(dbRows), effective_rows=len(self._entries), ini_wins=iniWins, db_wins=dbWins)
            return self

        def get(self, key: str, default: str = EMPTY_STRING) -> str:
            entry = self._entries.get(key)
            value = entry.value if entry is not None else default
            return str(value or default)

        def set(self, key: str, value: str, label: str = EMPTY_STRING):
            existing = self._entries.get(key)
            resolved_label = label or (existing.label if existing is not None else EMPTY_STRING)
            normalized_value = str(value or EMPTY_STRING)
            normalized_label = str(resolved_label or EMPTY_STRING)
            modified_seconds = time.time()
            if existing is not None and str(existing.value or EMPTY_STRING) == normalized_value and str(existing.label or EMPTY_STRING) == normalized_label:
                Config.traceSettingsFlow('Settings.set-nochange', key=key, value_len=len(normalized_value), label=normalized_label)
                return normalized_value
            Config.traceSettingsFlow('Settings.set-enter', key=key, value_len=len(normalized_value), label=normalized_label, modified=modified_seconds)
            Config.writeSettingsTableValue(key, normalized_value, normalized_label, modified_seconds)
            if key not in _DB_ONLY_SETTING_KEYS:
                try:
                    runtime = Config.loadRuntimeSettingsFile()
                    runtimeSettings = Config.runtimeSettingsValues(runtime)
                    runtimeSettings[str(key)] = normalized_value
                    runtime['settings'] = runtimeSettings
                    runtime[str(key)] = normalized_value
                    runtime.setdefault('settings_last_modified', {})
                    runtime['settings_last_modified'][f'modified_{key}'] = Config.formatModifiedTimestamp(modified_seconds)
                    runtime['settings_last_modified']['_modified_epoch'] = str(modified_seconds)
                    Config.saveRuntimeSettingsFile(runtime)
                except Exception as error:
                    recordException('classes/_config.py:Settings.set-saveRuntime', error)
            self._entries[key] = SettingsEntry(row=(normalized_value, normalized_label, modified_seconds), value=normalized_value, label=normalized_label, modified=modified_seconds)
            Config.traceSettingsFlow('Settings.set-exit', key=key, runtime_saved=int(key not in _DB_ONLY_SETTING_KEYS))
            return normalized_value

        def providerKey(self, provider_name: str) -> str:
            lookup = dict((key, value) for key, value in (
                (CutiePyDictKey.CHATGTP, "openai_api_key"), (CutiePyDictKey.GEMINI, "gemini_api_key"),
                (CutiePyDictKey.CLAUDE, "anthropic_api_key"), ('grok', "xai_api_key"), ('xai', "xai_api_key"), (CutiePyDictKey.OLLAMA, "ollama_host"),
                (CutiePyDictKey.AZURE, "azure_openai_api_key"), (CutiePyDictKey.AZUREOPENAI, "azure_openai_api_key"),
                (CutiePyDictKey.COPILOT, "azure_openai_api_key"),
            ))
            normalized = normalizeProviderName(provider_name)
            if str(normalized) in {'grok', 'xai'}:
                return self.get('xai_api_key', EMPTY_STRING) or self.get('grok_api_key', EMPTY_STRING)
            if normalized in (CutiePyDictKey.COPILOT, CutiePyDictKey.AZURE, CutiePyDictKey.AZUREOPENAI):
                for candidate in ('azure_openai_api_key', 'azure_openai_key1', 'azure_openai_key2', 'azure_openai_key'):
                    value = self.get(candidate, EMPTY_STRING)
                    if str(value or EMPTY_STRING).strip():
                        return str(value or EMPTY_STRING)
                return EMPTY_STRING
            return self.get(lookup.get(normalized, normalized), EMPTY_STRING)



# Public compatibility exports. Several split modules import Settings directly
# from classes._config; keep that import path wired to the nested runtime class.
Settings = Config.Settings
loadRuntimeSettingsFile = Config.loadRuntimeSettingsFile
runtimeSettingsValues = Config.runtimeSettingsValues
runtimeDbSettings = Config.runtimeDbSettings
saveRuntimeSettingsFile = Config.saveRuntimeSettingsFile
loadIniConfig = Config.loadIniConfig

_CONFIG_ALIAS_NAMES = ('reconfigureConsoleStream', 'safeConsolePrint', 'warnNonfatal', 'warnRuntime', 'traceSettingsFlow', 'traceSettingsSql')
(reconfigureConsoleStream, safeConsolePrint, warnNonfatal, warnRuntime, traceSettingsFlow, traceSettingsSql) = (getattr(Config, _name) for _name in _CONFIG_ALIAS_NAMES)

try:
    reconfigureConsoleStream(sys.stdout)
    reconfigureConsoleStream(sys.stderr)
    if cliHasAnyFlag(sys.argv, CLI_DEBUG_FLAGS):
        print('[HEARTBEAT] EARLY-BOOT', flush=True)
except Exception:
    recordException('classes/_config.py:759', None)
    pass
