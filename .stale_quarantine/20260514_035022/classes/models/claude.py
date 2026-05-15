#!/usr/bin/env python3
from __future__ import annotations

from .base import EMPTY_STRING, MODEL_CATALOG_NETWORK_TIMEOUT, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange, provider_label_from_id


class ClaudeModelCore(ModelCore):
    provider_key = 'claude'
    display_name = 'Claude / Anthropic'

    def api_key(self) -> str:
        return self.get('anthropic_api_key', 'ANTHROPIC_API_KEY')

    def discoverModels(self) -> Rows:
        key = self.api_key()
        if not key:
            return []
        result = http_exchange('https://api.anthropic.com/v1/models', headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'}, timeout=MODEL_CATALOG_NETWORK_TIMEOUT)
        data = result.get('json')
        items = data.get('data', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(items or []):
            if not isinstance(item, dict):
                continue
            model_id = str(item.get('id') or EMPTY_STRING).strip()
            if model_id:
                rows.append({'display_name': str(item.get('display_name') or item.get('displayName') or provider_label_from_id(model_id)), 'api_string': model_id, 'source': 'anthropic:/v1/models'})
        return dedupe_rows('claude', rows, source='anthropic:/v1/models')

    def buildMessagesRequest(self, model: str, message: str, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return 'https://api.anthropic.com/v1/messages', {'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}, {'model': str(model or EMPTY_STRING).strip(), 'max_tokens': 1024, 'messages': [{'role': 'user', 'content': str(message or EMPTY_STRING)}]}


class ClaudeDiscoverModelsDefinition(ModelDefinitionCore):
    provider_key = 'claude'
    display_name = 'Claude discover latest models'
    api_string = 'discover-claude-models'
    source = 'prompt'
    is_default = True


class ClaudeExactModelDefinition(ModelDefinitionCore):
    provider_key = 'claude'
    display_name = 'Claude exact model id'
    api_string = 'enter-claude-model'
    source = 'prompt'


CLAUDE_MODEL_CLASSES = (ClaudeDiscoverModelsDefinition, ClaudeExactModelDefinition)

__all__ = ['ClaudeModelCore', 'ClaudeDiscoverModelsDefinition', 'ClaudeExactModelDefinition', 'CLAUDE_MODEL_CLASSES']
