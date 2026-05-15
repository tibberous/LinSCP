#!/usr/bin/env python3
from __future__ import annotations

"""xAI/Grok provider core.

The xAI REST API is OpenAI-compatible for chat-style requests.  Keep this
module standard-library-only so start.py can import it during early CLI routes,
model discovery, and debugger tests without importing Qt or provider SDKs.
"""

from .base import EMPTY_STRING, MODEL_CATALOG_NETWORK_TIMEOUT, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange, provider_label_from_id
from .openai import RUN_COMMAND_CHAT_TOOL

XAI_BASE_URL = 'https://api.x.ai/v1'
XAI_RESPONSES_URL = f'{XAI_BASE_URL}/responses'
XAI_CHAT_COMPLETIONS_URL = f'{XAI_BASE_URL}/chat/completions'
XAI_MODELS_URL = f'{XAI_BASE_URL}/models'
XAI_LANGUAGE_MODELS_URL = f'{XAI_BASE_URL}/language-models'


class GrokModelCore(ModelCore):
    provider_key = 'grok'
    display_name = 'xAI / Grok'

    def api_key(self) -> str:
        return self.get('xai_api_key', 'grok_api_key', 'XAI_API_KEY', 'GROK_API_KEY')

    def base_url(self) -> str:
        raw = self.get('xai_base_url', 'grok_base_url', 'XAI_BASE_URL', 'GROK_BASE_URL', default=XAI_BASE_URL)
        text = str(raw or XAI_BASE_URL).strip().rstrip('/') or XAI_BASE_URL
        if not text.endswith('/v1'):
            text = text.rstrip('/') + '/v1'
        return text

    def _headers(self, api_key: str | None = None) -> dict[str, str]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}

    def discoverModels(self) -> Rows:
        key = self.api_key()
        if not key:
            return []
        rows: Rows = []
        # Prefer /language-models because it filters to chat/image-understanding
        # models and returns aliases; fall back to /models for older accounts.
        for url, list_key, source in (
            (self.base_url() + '/language-models', 'models', 'xai:/v1/language-models'),
            (self.base_url() + '/models', 'data', 'xai:/v1/models'),
        ):
            result = http_exchange(url, headers=self._headers(key), timeout=MODEL_CATALOG_NETWORK_TIMEOUT)
            data = result.get('json')
            items = data.get(list_key, []) if isinstance(data, dict) else []
            if not items:
                continue
            for item in list(items or []):
                if not isinstance(item, dict):
                    continue
                model_id = str(item.get('id') or item.get('name') or EMPTY_STRING).strip()
                if not model_id:
                    continue
                lower = model_id.lower()
                # Keep the Grok language models and skip pure image/video/voice rows
                # when a broader /models response is used.
                if not lower.startswith('grok'):
                    continue
                rows.append({'display_name': str(item.get('display_name') or item.get('displayName') or provider_label_from_id(model_id)), 'api_string': model_id, 'source': source})
                aliases = item.get('aliases') if isinstance(item.get('aliases'), list) else []
                for alias in aliases:
                    alias_id = str(alias or EMPTY_STRING).strip()
                    if alias_id and alias_id != model_id:
                        rows.append({'display_name': provider_label_from_id(alias_id), 'api_string': alias_id, 'source': source + ':alias'})
            if rows:
                break
        return dedupe_rows('grok', rows, source='xai:/v1/models')

    def buildResponsesRequest(self, model: str, input_payload, api_key: str | None = None, *, tools: list[dict] | None = None, previous_response_id: str | None = None, instructions: str | None = None, reasoning: dict | None = None) -> tuple[str, dict[str, str], JsonDict]:
        """Build an xAI Responses API request.

        xAI marks Chat Completions as legacy; public Grok chat should use
        /v1/responses.  input_payload may be a plain string, a Responses input
        list, or a list of chat-style messages.
        """
        body: JsonDict = {
            'model': str(model or EMPTY_STRING).strip() or 'grok-4.20-reasoning',
            'input': input_payload if input_payload not in (None, EMPTY_STRING) else EMPTY_STRING,
        }
        if instructions:
            body['instructions'] = str(instructions or EMPTY_STRING)
        if tools:
            body['tools'] = list(tools or [])
        if previous_response_id:
            body['previous_response_id'] = str(previous_response_id or EMPTY_STRING)
        if reasoning:
            body['reasoning'] = dict(reasoning or {})
        return self.base_url() + '/responses', self._headers(api_key), body

    def buildChatCompletionsRequest(self, model: str, messages: list[dict], api_key: str | None = None, *, tools: bool = False) -> tuple[str, dict[str, str], JsonDict]:
        body: JsonDict = {
            'model': str(model or EMPTY_STRING).strip() or 'grok-4.20-reasoning',
            'messages': list(messages or []),
        }
        if tools:
            body['tools'] = [RUN_COMMAND_CHAT_TOOL]
            body['tool_choice'] = 'auto'
        return self.base_url() + '/chat/completions', self._headers(api_key), body


class Grok43ModelDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok 4.20 Reasoning'
    api_string = 'grok-4.20-reasoning'
    source = 'official-fallback'
    is_default = True


class Grok420MultiAgentModelDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok 4.20 Multi-Agent'
    api_string = 'grok-4.20-multi-agent-0309'
    source = 'official-fallback'


class Grok420ReasoningModelDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok 4.20 Reasoning'
    api_string = 'grok-4.20-0309-reasoning'
    source = 'official-fallback'


class Grok41FastReasoningModelDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok 4.1 Fast Reasoning'
    api_string = 'grok-4-1-fast-reasoning'
    source = 'official-fallback'


class GrokDiscoverModelsDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok discover latest models'
    api_string = 'discover-grok-models'
    source = 'prompt'


class GrokExactModelDefinition(ModelDefinitionCore):
    provider_key = 'grok'
    display_name = 'Grok exact model id'
    api_string = 'enter-grok-model'
    source = 'prompt'


GROK_MODEL_CLASSES = (
    Grok43ModelDefinition,
    Grok420MultiAgentModelDefinition,
    Grok420ReasoningModelDefinition,
    Grok41FastReasoningModelDefinition,
    GrokDiscoverModelsDefinition,
    GrokExactModelDefinition,
)

__all__ = [
    'GrokModelCore', 'Grok43ModelDefinition', 'Grok420MultiAgentModelDefinition',
    'Grok420ReasoningModelDefinition', 'Grok41FastReasoningModelDefinition',
    'GrokDiscoverModelsDefinition', 'GrokExactModelDefinition', 'GROK_MODEL_CLASSES',
    'XAI_BASE_URL', 'XAI_RESPONSES_URL', 'XAI_CHAT_COMPLETIONS_URL', 'XAI_MODELS_URL', 'XAI_LANGUAGE_MODELS_URL',
]
