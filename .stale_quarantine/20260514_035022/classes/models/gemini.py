#!/usr/bin/env python3
from __future__ import annotations

import urllib.parse

from .base import EMPTY_STRING, MODEL_CATALOG_NETWORK_TIMEOUT, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange, provider_label_from_id


class GeminiModelCore(ModelCore):
    provider_key = 'gemini'
    display_name = 'Google Gemini'

    def api_key(self) -> str:
        return self.get('gemini_api_key', 'GEMINI_API_KEY', 'GOOGLE_API_KEY')

    def discoverModels(self) -> Rows:
        key = self.api_key()
        if not key:
            return []
        url = 'https://generativelanguage.googleapis.com/v1beta/models?key=' + urllib.parse.quote(key, safe='')
        result = http_exchange(url, headers={'Content-Type': 'application/json'}, timeout=MODEL_CATALOG_NETWORK_TIMEOUT)
        data = result.get('json')
        items = data.get('models', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(items or []):
            if not isinstance(item, dict):
                continue
            methods = item.get('supportedGenerationMethods') if isinstance(item.get('supportedGenerationMethods'), list) else []
            if methods and 'generateContent' not in methods:
                continue
            raw_name = str(item.get('name') or EMPTY_STRING).strip()
            model_id = raw_name.split('/', 1)[1] if raw_name.startswith('models/') else raw_name
            if model_id:
                rows.append({'display_name': str(item.get('displayName') or provider_label_from_id(model_id)), 'api_string': model_id, 'source': 'gemini:/v1beta/models'})
        return dedupe_rows('gemini', rows, source='gemini:/v1beta/models')

    def buildGenerateContentRequest(self, model: str, message: str, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        model_id = str(model or EMPTY_STRING).strip()
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model_id)}:generateContent?key={urllib.parse.quote(key)}'
        return url, {'Content-Type': 'application/json'}, {'contents': [{'parts': [{'text': str(message or EMPTY_STRING)}]}]}


class GeminiDiscoverModelsDefinition(ModelDefinitionCore):
    provider_key = 'gemini'
    display_name = 'Gemini discover latest models'
    api_string = 'discover-gemini-models'
    source = 'prompt'
    is_default = True


class GeminiExactModelDefinition(ModelDefinitionCore):
    provider_key = 'gemini'
    display_name = 'Gemini exact model id'
    api_string = 'enter-gemini-model'
    source = 'prompt'


GEMINI_MODEL_CLASSES = (GeminiDiscoverModelsDefinition, GeminiExactModelDefinition)

__all__ = ['GeminiModelCore', 'GeminiDiscoverModelsDefinition', 'GeminiExactModelDefinition', 'GEMINI_MODEL_CLASSES']
