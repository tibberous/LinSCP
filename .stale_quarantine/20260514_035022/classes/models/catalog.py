#!/usr/bin/env python3
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

from .azure import AZURE_MODEL_CLASSES, AzureOpenAIModelCore, CopilotModelCore
from .base import EMPTY_STRING, ModelDefinitionCore, Rows, dedupe_rows, normalize_provider_key
from .claude import CLAUDE_MODEL_CLASSES, ClaudeModelCore
from .gemini import GEMINI_MODEL_CLASSES, GeminiModelCore
from .grok import GROK_MODEL_CLASSES, GrokModelCore
from .ollama import OLLAMA_MODEL_CLASSES, OllamaModelCore
from .openai import OPENAI_MODEL_CLASSES, ChatGTPModelCore, OpenAIModelCore


MODEL_CATALOG_CACHE_VERSION = 8
DEFAULT_MODEL_CATALOG_CACHE_PATH = Path(__file__).resolve().parents[2] / 'cutiepy_model_catalog.json'

def _read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8', errors='replace')

def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(text or ''), encoding='utf-8', errors='replace')


class ProviderModelCatalogCore:
    """Provider catalog built from provider classes and per-model definition classes."""

    MODEL_CLASSES: tuple[type[ModelDefinitionCore], ...] = (
        *OPENAI_MODEL_CLASSES,
        *AZURE_MODEL_CLASSES,
        *GEMINI_MODEL_CLASSES,
        *CLAUDE_MODEL_CLASSES,
        *GROK_MODEL_CLASSES,
        *OLLAMA_MODEL_CLASSES,
    )

    PROVIDER_CLASSES = {
        'gpt': OpenAIModelCore,
        'copilot': AzureOpenAIModelCore,
        'gemini': GeminiModelCore,
        'claude': ClaudeModelCore,
        'grok': GrokModelCore,
        'ollama': OllamaModelCore,
    }

    def __init__(self, values: dict[str, Any] | None = None, *, trace=None, cache_path: str | Path | None = None, cache_version: int = MODEL_CATALOG_CACHE_VERSION):
        self.values = values if isinstance(values, dict) else {}
        self.trace = trace
        self.errors: list[str] = []
        self.cache_path = Path(cache_path) if cache_path else DEFAULT_MODEL_CATALOG_CACHE_PATH
        self.cache_version = int(cache_version or MODEL_CATALOG_CACHE_VERSION)

    @classmethod
    def modelClassesForProvider(cls, provider: str) -> tuple[type[ModelDefinitionCore], ...]:
        provider_key = normalize_provider_key(provider)
        return tuple(model_class for model_class in cls.MODEL_CLASSES if normalize_provider_key(model_class.provider_key) == provider_key)

    @classmethod
    def fallbackRowsForProvider(cls, provider: str) -> Rows:
        provider_key = normalize_provider_key(provider)
        return dedupe_rows(provider_key, [model_class.row() for model_class in cls.modelClassesForProvider(provider_key) if str(model_class.source) != 'shortcut'], source='fallback')

    @classmethod
    def azureShortcutMap(cls) -> dict[str, type[ModelDefinitionCore]]:
        shortcuts: dict[str, type[ModelDefinitionCore]] = {}
        for model_class in AZURE_MODEL_CLASSES:
            keys = [str(getattr(model_class, 'shortcut_key', '') or '').strip()]
            keys.extend(str(alias or '').strip() for alias in tuple(getattr(model_class, 'aliases', ()) or ()))
            for key in keys:
                if key:
                    shortcuts[key.lower()] = model_class
        return shortcuts

    def fallbackRows(self, provider: str) -> Rows:
        return self.fallbackRowsForProvider(provider)

    def loadProvider(self, provider: str, *, allowNetwork: bool = True) -> Rows:
        provider_key = normalize_provider_key(provider)
        rows: Rows = []
        if allowNetwork:
            cls = self.PROVIDER_CLASSES.get(provider_key)
            if cls is not None:
                try:
                    rows = cls(self.values, trace=self.trace).discoverModels()
                except Exception as error:
                    self.errors.append(f'{provider_key}: {type(error).__name__}: {error}')
        rows = dedupe_rows(provider_key, rows, source='live')
        if not rows:
            rows = self.readCache().get(provider_key, [])
        if not rows:
            rows = self.fallbackRows(provider_key)
        return rows

    def loadLatestDeployableVersions(self, provider: str = EMPTY_STRING, *, allowNetwork: bool = True) -> dict[str, Rows]:
        wanted = normalize_provider_key(provider) if provider else EMPTY_STRING
        results: dict[str, Rows] = {}
        for provider_key in ('gpt', 'copilot', 'gemini', 'claude', 'grok', 'ollama'):
            if wanted and provider_key != wanted:
                continue
            rows = self.loadProvider(provider_key, allowNetwork=allowNetwork)
            if rows:
                results[provider_key] = rows
        if results:
            self.writeCache(results, source='live-or-fallback')
        return results

    def log(self, message: str) -> None:
        if callable(self.trace):
            try:
                self.trace(str(message))
                return
            except Exception:
                pass
        print(str(message), flush=True)

    def readCache(self) -> dict[str, Rows]:
        try:
            if not self.cache_path.exists():
                return {}
            payload = json.loads(_read_text(self.cache_path) or '{}')
            if int(payload.get('version', 0) or 0) != self.cache_version:
                return {}
            providers = payload.get('providers') if isinstance(payload, dict) else {}
            if not isinstance(providers, dict):
                return {}
            return {normalize_provider_key(k): dedupe_rows(k, v if isinstance(v, list) else [], source='cache') for k, v in providers.items()}
        except Exception as error:
            self.errors.append(f'read-cache: {type(error).__name__}: {error}')
            return {}

    def writeCache(self, providers: dict[str, Rows], *, source: str = 'dynamic') -> bool:
        try:
            normalized = {normalize_provider_key(provider): dedupe_rows(provider, rows, source=source) for provider, rows in dict(providers or {}).items()}
            payload = {
                'version': self.cache_version,
                'created': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'source': source,
                'providers': normalized,
                'errors': list(self.errors),
            }
            _write_text(self.cache_path, json.dumps(payload, indent=2, ensure_ascii=False))
            return True
        except Exception as error:
            self.errors.append(f'write-cache: {type(error).__name__}: {error}')
            return False

    def chatChoices(self, providers: dict[str, Rows]) -> Rows:
        labels = {'gpt': 'ChatGPT', 'copilot': 'Azure', 'gemini': 'Gemini', 'claude': 'Claude', 'grok': 'Grok', 'ollama': 'Ollama'}
        kinds = {'gpt': 'openai', 'copilot': 'azure', 'gemini': 'gemini', 'claude': 'anthropic', 'grok': 'grok', 'ollama': 'ollama'}
        choices: Rows = []
        for provider_key in ('gpt', 'copilot', 'gemini', 'claude', 'grok', 'ollama'):
            rows = list(dict(providers or {}).get(provider_key, []) or [])
            if provider_key == 'gpt' and len(rows) < 5:
                seen_api = {str(row.get('api_string') or EMPTY_STRING).strip() for row in rows if isinstance(row, dict)}
                for fallback in self.fallbackRows('gpt'):
                    api = str(fallback.get('api_string') or EMPTY_STRING).strip()
                    if api and api not in seen_api:
                        rows.append(fallback)
                        seen_api.add(api)
                    if len(rows) >= 5:
                        break
            if provider_key == 'copilot' and not rows:
                rows = [{'display_name': 'Discover/enter Azure deployment', 'api_string': EMPTY_STRING, 'is_default': True, 'source': 'prompt'}]
            for row in rows:
                if not isinstance(row, dict):
                    continue
                api = str(row.get('api_string') or EMPTY_STRING).strip()
                label = str(row.get('display_name') or api or 'Discover/enter Azure deployment').strip()
                choices.append({'provider': labels.get(provider_key, provider_key), 'label': label, 'model': api, 'kind': kinds.get(provider_key, provider_key), 'source': str(row.get('source') or EMPTY_STRING)})
        return choices


__all__ = ['ProviderModelCatalogCore']
