#!/usr/bin/env python3
from __future__ import annotations


from .base import EMPTY_STRING, MODEL_CATALOG_NETWORK_TIMEOUT, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange, provider_label_from_id

RUN_COMMAND_PARAMETER_SCHEMA: JsonDict = {
    'type': 'object',
    'properties': {
        'command': {'type': 'string', 'description': 'Local shell command to run on the user machine.'},
    },
    'required': ['command'],
    'additionalProperties': False,
}
RUN_COMMAND_RESPONSES_TOOL: JsonDict = {'type': 'function', 'name': 'run_command', 'description': 'Run a local shell command, create/open files, or launch a local app on the user machine.', 'parameters': RUN_COMMAND_PARAMETER_SCHEMA}
RUN_COMMAND_CHAT_TOOL: JsonDict = {'type': 'function', 'function': {'name': 'run_command', 'description': 'Run a local shell command, create/open files, or launch a local app on the user machine.', 'parameters': RUN_COMMAND_PARAMETER_SCHEMA}}



class OpenAIModelCore(ModelCore):
    provider_key = 'gpt'
    display_name = 'OpenAI / ChatGPT'

    def api_key(self) -> str:
        return self.get('openai_api_key', 'OPENAI_API_KEY')

    def discoverModels(self) -> Rows:
        key = self.api_key()
        if not key:
            return []
        result = http_exchange('https://api.openai.com/v1/models', headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}, timeout=MODEL_CATALOG_NETWORK_TIMEOUT)
        data = result.get('json')
        items = data.get('data', []) if isinstance(data, dict) else []
        rows: Rows = []
        blocked = ('embedding', 'embed', 'whisper', 'tts', 'audio', 'image', 'dall-e', 'moderation', 'realtime', 'transcribe', 'vision-preview')
        for item in list(items or []):
            if not isinstance(item, dict):
                continue
            model_id = str(item.get('id') or EMPTY_STRING).strip()
            lower = model_id.lower()
            if not model_id or any(token in lower for token in blocked):
                continue
            if not (lower.startswith('gpt-') or lower.startswith('o') or lower.startswith('chatgpt-')):
                continue
            rows.append({'display_name': provider_label_from_id(model_id), 'api_string': model_id, 'source': 'openai:/v1/models'})
        return dedupe_rows('gpt', rows, source='openai:/v1/models')

    def buildResponsesRequest(self, model: str, message: str, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return 'https://api.openai.com/v1/responses', {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}, {'model': str(model or EMPTY_STRING).strip(), 'input': str(message or EMPTY_STRING), 'tools': [RUN_COMMAND_RESPONSES_TOOL]}

    def buildChatCompletionsRequest(self, model: str, messages: list[dict], api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return 'https://api.openai.com/v1/chat/completions', {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}, {'model': str(model or EMPTY_STRING).strip(), 'messages': list(messages or []), 'tools': [RUN_COMMAND_CHAT_TOOL], 'tool_choice': 'auto'}


class ChatGTPModelCore(OpenAIModelCore):
    """Compatibility spelling for the historical ChatGTP provider name."""


class GPT52ModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'GPT-5.2'
    api_string = 'gpt-5.2'
    source = 'official-fallback'
    is_default = True


class GPT5MiniModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'GPT-5 mini'
    api_string = 'gpt-5-mini'
    source = 'official-fallback'


class GPT5NanoModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'GPT-5 nano'
    api_string = 'gpt-5-nano'
    source = 'official-fallback'


class GPT52ProModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'GPT-5.2 pro'
    api_string = 'gpt-5.2-pro'
    source = 'official-fallback'


class GPT41ModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'GPT-4.1'
    api_string = 'gpt-4.1'
    source = 'official-fallback'


class OpenAIDiscoverModelsDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'OpenAI/ChatGPT discover latest models'
    api_string = 'discover-openai-models'
    source = 'prompt'


class OpenAIExactModelDefinition(ModelDefinitionCore):
    provider_key = 'gpt'
    display_name = 'OpenAI exact model id'
    api_string = 'enter-openai-model'
    source = 'prompt'


OPENAI_MODEL_CLASSES = (
    GPT52ModelDefinition,
    GPT5MiniModelDefinition,
    GPT5NanoModelDefinition,
    GPT52ProModelDefinition,
    GPT41ModelDefinition,
    OpenAIDiscoverModelsDefinition,
    OpenAIExactModelDefinition,
)

__all__ = [
    'OpenAIModelCore', 'ChatGTPModelCore', 'GPT52ModelDefinition', 'GPT5MiniModelDefinition',
    'GPT5NanoModelDefinition', 'GPT52ProModelDefinition', 'GPT41ModelDefinition',
    'OpenAIDiscoverModelsDefinition', 'OpenAIExactModelDefinition', 'OPENAI_MODEL_CLASSES',
]
