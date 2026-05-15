#!/usr/bin/env python3
from __future__ import annotations

"""Debugger-safe provider/model base classes.

This package is intentionally standard-library-only so start.py can import it
for --chat, model discovery, and tool routes without importing the Qt app.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

EMPTY_STRING = ''
DEFAULT_NETWORK_TIMEOUT = 45.0
MODEL_CATALOG_NETWORK_TIMEOUT = 20.0

JsonDict = dict[str, Any]
Rows = list[dict[str, Any]]


def mask_secret(value: object, *, keep: int = 4) -> str:
    text = str(value or EMPTY_STRING)
    if not text:
        return EMPTY_STRING
    if len(text) <= keep * 2:
        return '*' * len(text)
    return f'{text[:keep]}...{text[-keep:]}'


def provider_label_from_id(model_id: str) -> str:
    text = str(model_id or EMPTY_STRING).strip()
    if not text:
        return EMPTY_STRING
    return text.replace('-', ' ').replace('_', ' ').strip().title()


def normalize_provider_key(provider: str) -> str:
    text = str(provider or EMPTY_STRING).strip().lower().replace('-', '_')
    aliases = {
        'openai': 'gpt',
        'chatgpt': 'gpt',
        'chatgtp': 'gpt',
        'gpt': 'gpt',
        'azure': 'copilot',
        'azure_openai': 'copilot',
        'microsoft': 'copilot',
        'copilot': 'copilot',
        'anthropic': 'claude',
        'claude': 'claude',
        'google': 'gemini',
        'gemini': 'gemini',
        'ollama': 'ollama',
        'xai': 'grok',
        'grok': 'grok',
        'grokai': 'grok',
        'x_ai': 'grok',
    }
    return aliases.get(text, text)


def dedupe_rows(provider: str, rows: Rows, *, source: str = EMPTY_STRING) -> Rows:
    provider_key = normalize_provider_key(provider)
    seen: set[str] = set()
    out: Rows = []
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        api = str(row.get('api_string') or row.get('apiString') or row.get('id') or row.get('name') or row.get('model') or EMPTY_STRING).strip()
        if not api or api in seen:
            continue
        seen.add(api)
        display = str(row.get('display_name') or row.get('displayName') or row.get('label') or provider_label_from_id(api) or api).strip()
        out.append({
            'provider': provider_key,
            'display_name': display,
            'api_string': api,
            'is_default': bool(row.get('is_default', not out)),
            'source': str(row.get('source') or source or 'models.py'),
        })
    return out


def http_exchange(
    url: str,
    *,
    method: str = 'GET',
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: float = DEFAULT_NETWORK_TIMEOUT,
) -> JsonDict:
    body: bytes | None = None
    if payload is not None:
        body = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(str(url), data=body, method=str(method or 'GET').upper())
    for key, value in dict(headers or {}).items():
        request.add_header(str(key), str(value))
    try:
        with urllib.request.urlopen(request, timeout=float(timeout or DEFAULT_NETWORK_TIMEOUT)) as response:
            content_bytes = response.read()
            text = content_bytes.decode('utf-8', errors='replace')
            parsed: Any = None
            if text.strip():
                try:
                    parsed = json.loads(text)
                except Exception:
                    parsed = None
            return {
                'ok': True,
                'status': int(getattr(response, 'status', 200) or 200),
                'headers': dict(response.headers.items()),
                'content': text,
                'json': parsed,
            }
    except urllib.error.HTTPError as error:
        content = error.read().decode('utf-8', errors='replace') if hasattr(error, 'read') else str(error)
        parsed = None
        if str(content or EMPTY_STRING).strip():
            try:
                parsed = json.loads(content)
            except Exception:
                parsed = None
        return {
            'ok': False,
            'status': int(getattr(error, 'code', 0) or 0),
            'headers': dict(getattr(error, 'headers', {}) or {}),
            'content': content,
            'json': parsed,
            'error': str(error),
        }
    except Exception as error:
        return {'ok': False, 'status': 0, 'headers': {}, 'content': EMPTY_STRING, 'json': None, 'error': f'{type(error).__name__}: {error}'}
    # Explicit fallthrough fallback for strict detector/runtime clarity.
    return {}


class ModelCore:
    """Qt-free base class for provider protocol/discovery code."""

    provider_key = 'provider'
    display_name = 'Provider'

    def __init__(self, values: dict[str, Any] | None = None, *, trace: Callable[[str], None] | None = None):
        self.values = values if isinstance(values, dict) else {}
        self.trace = trace

    def log(self, message: str) -> None:
        if callable(self.trace):
            try:
                self.trace(str(message))
                return
            except Exception:
                pass
        print(str(message), file=sys.stderr, flush=True)

    def get(self, *names: str, default: str = EMPTY_STRING) -> str:
        for name in names:
            if not name:
                continue
            value = self.values.get(name)
            if value is None:
                value = os.environ.get(str(name).upper(), None)
            text = str(value or EMPTY_STRING).strip()
            if text:
                return text
        return str(default or EMPTY_STRING)

    def persistable(self) -> dict[str, str]:
        return {}

    def version(self) -> str:
        return EMPTY_STRING

    def discover(self) -> dict[str, Any]:
        rows = self.discoverModels()
        return {'provider': self.provider_key, 'models': rows, 'model_count': len(rows)}

    def discoverModels(self) -> Rows:
        return []

    def getInstalledModels(self, forceRefresh: bool = False) -> list[str]:
        return [str(row.get('api_string') or EMPTY_STRING) for row in self.discoverModels() if str(row.get('api_string') or EMPTY_STRING).strip()]

    def getInstalledModel(self, index: int = 0) -> str:
        models = self.getInstalledModels()
        if not models:
            return EMPTY_STRING
        safe_index = max(0, min(int(index or 0), len(models) - 1))
        return models[safe_index]


@dataclass(frozen=True)
class ModelDefinitionCore:
    """One reusable model/deployment definition row.

    Each concrete subclass represents exactly one known/static model choice. Live
    provider discovery still returns dynamic rows, but defaults, prompts, and
    shortcuts are owned by classes instead of anonymous dictionaries.
    """

    provider_key = 'provider'
    display_name = 'Provider model'
    api_string = 'model'
    source = 'class-definition'
    shortcut_key = ''
    is_default = False

    @classmethod
    def row(cls) -> dict[str, Any]:
        return {
            'provider': normalize_provider_key(cls.provider_key),
            'display_name': str(cls.display_name),
            'api_string': str(cls.api_string),
            'is_default': bool(cls.is_default),
            'source': str(cls.source),
        }

    @classmethod
    def chat_tuple(cls) -> tuple[str, str, str]:
        row = cls.row()
        return (str(row['display_name']), normalize_provider_key(str(row['provider'])), str(row['api_string']))


__all__ = [
    'EMPTY_STRING', 'DEFAULT_NETWORK_TIMEOUT', 'MODEL_CATALOG_NETWORK_TIMEOUT',
    'JsonDict', 'Rows', 'ModelCore', 'ModelDefinitionCore', 'mask_secret',
    'provider_label_from_id', 'normalize_provider_key', 'dedupe_rows', 'http_exchange',
]
