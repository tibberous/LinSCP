#!/usr/bin/env python3
from __future__ import annotations

"""Application-facing model classes.

These are UI/runtime wrappers around the debugger-safe provider cores. They live
outside classes/_providers.py so the app can import and test each concrete model
class directly instead of depending on a nested container implementation.
"""

from . import (
    AzureOpenAIModelCore,
    ChatGTPModelCore,
    ClaudeModelCore,
    CopilotModelCore,
    GeminiModelCore,
    GrokModelCore,
    OllamaModelCore,
    dedupe_rows,
    normalize_provider_key,
    provider_label_from_id,
)
from .._exception_recording import recordException
from .._fallbacks import EMPTY_STRING, ucwords


class AuthError(Exception):
    pass


class ModelCapabilityProfile:
    def __init__(self, provider: str = EMPTY_STRING, model: str = EMPTY_STRING, capabilities=None):
        self.provider = str(provider or EMPTY_STRING)
        self.model = str(model or EMPTY_STRING)
        self.capabilities = set(capabilities or {'text', 'vision', 'files', 'tool_combination'})

    @classmethod
    def forModel(cls, provider: str, model: str):
        return cls(provider, model)

    def supports(self, capability: str) -> bool:
        return str(capability or EMPTY_STRING) in self.capabilities or not self.capabilities


class CapabilityFlags:
    pass


class FeedbackService:
    def __init__(self, app=None):
        self.app = app

    def submit(self, *args, **kwargs):
        return None


class UiProcessMarshaller:
    def __init__(self, app=None, owner=None):
        self.app = app
        self.owner = owner

    def invokeOnUiProcess(self, callback, *args, **kwargs):
        return callback(*args, **kwargs) if callable(callback) else None


class AIModel:
    coreClass = None
    providerKeyName = EMPTY_STRING
    defaultDisplayName = EMPTY_STRING
    defaultApiKeyName = EMPTY_STRING

    def __init__(self, app=None, employeeId: int = 0, name: str = EMPTY_STRING, displayName: str = EMPTY_STRING, apiKeyName: str = EMPTY_STRING, *args, **kwargs):
        self.app = app
        self.employeeId = int(employeeId or 0)
        self.id = self.employeeId
        self.name = str(name or self.providerKeyName or EMPTY_STRING)
        self.displayName = str(displayName or self.defaultDisplayName or ucwords(self.name or 'model'))
        self.display_name = self.displayName
        self.apiKeyName = str(apiKeyName or self.defaultApiKeyName or EMPTY_STRING)
        self.api_key_name = self.apiKeyName
        self.enabled = True
        self.disabled = False
        self.temporaryDisabled = False
        self.columnVisible = True
        self.key = EMPTY_STRING
        self.lastReplyText = EMPTY_STRING
        self.lastMessage = EMPTY_STRING
        self.history = []
        self.activeRequest = None
        self.handbook = None
        self.keyRecord = None
        for attrName in ('output', 'input', 'header'):
            setattr(self, attrName, None)

    def _settingsValues(self) -> dict:
        values = {}
        app = getattr(self, 'app', None)
        settings = getattr(app, 'settings', None)
        if settings is not None:
            keys = (
                'openai_api_key', 'gemini_api_key', 'anthropic_api_key', 'xai_api_key', 'grok_api_key', 'xai_base_url', 'grok_model_choice',
                'azure_openai_api_key', 'azure_openai_key', 'azure_openai_key1', 'azure_openai_key2',
                'azure_openai_endpoint', 'azure_openai_deployment', 'azure_model_choice', 'azure_deployment_name',
                'azure_subscription_id', 'azure_resource_group', 'azure_account_name', 'azure_tenant_id',
                'azure_client_id', 'azure_client_secret', 'azure_client_secret_id', 'azure_access_token',
                'ollama_host', 'ollama_model_choice', 'ollama_executable',
            )
            for key in keys:
                try:
                    value = settings.get(key, EMPTY_STRING)
                except Exception:
                    value = EMPTY_STRING
                if value not in (None, EMPTY_STRING):
                    values[key] = value
        user = getattr(app, 'user', None)
        for attr, key in (
            ('openAiApiKey', 'openai_api_key'),
            ('geminiApiKey', 'gemini_api_key'),
            ('anthropicApiKey', 'anthropic_api_key'),
            ('xaiApiKey', 'xai_api_key'),
            ('grokApiKey', 'xai_api_key'),
        ):
            value = getattr(user, attr, EMPTY_STRING) if user is not None else EMPTY_STRING
            if value and not values.get(key):
                values[key] = value
        return values

    def providerCore(self):
        cls = self.coreClass
        if cls is None:
            return None
        try:
            return cls(self._settingsValues(), trace=self._traceProviderCore)
        except Exception as error:
            recordException('classes/models/app.py:providerCore', error)
            return None

    def _traceProviderCore(self, message: str) -> None:
        try:
            print(str(message), flush=True)
        except Exception:
            pass

    def discoverModels(self):
        core = self.providerCore()
        if core is not None and hasattr(core, 'discoverModels'):
            try:
                return list(core.discoverModels() or [])
            except Exception as error:
                recordException('classes/models/app.py:discoverModels', error)
        return []

    def getInstalledModels(self, forceRefresh: bool = False):
        core = self.providerCore()
        if core is not None and hasattr(core, 'getInstalledModels'):
            try:
                return list(core.getInstalledModels(forceRefresh) or [])
            except TypeError:
                try:
                    return list(core.getInstalledModels() or [])
                except Exception as error:
                    recordException('classes/models/app.py:getInstalledModels', error)
            except Exception as error:
                recordException('classes/models/app.py:getInstalledModels', error)
        rows = self.discoverModels()
        return [str(row.get('api_string') or EMPTY_STRING) for row in rows if isinstance(row, dict) and str(row.get('api_string') or EMPTY_STRING).strip()]

    def getInstalledModel(self, index: int = 0):
        models = self.getInstalledModels()
        if not models:
            return EMPTY_STRING
        safeIndex = max(0, min(int(index or 0), len(models) - 1))
        return str(models[safeIndex] or EMPTY_STRING)

    def providerKey(self):
        return self.name

    def normalizedProviderKey(self):
        return normalizeProviderName(self.name)

    def catalogProviderKey(self):
        return normalize_provider_key(self.name)

    def panelTitleText(self):
        return str(self.displayName or provider_label_from_id(self.name) or 'Model')

    def isColumnVisible(self):
        return bool(self.columnVisible)

    def setColumnVisible(self, value=True):
        self.columnVisible = bool(value)
        return self

    def isConfiguredDisabled(self):
        return bool(self.disabled) or not bool(self.enabled)

    def isTemporaryDisabled(self):
        return bool(getattr(self, 'temporaryDisabled', False))

    def isDisabled(self):
        return self.isConfiguredDisabled() or self.isTemporaryDisabled()

    def setConfiguredDisabled(self, value=False):
        self.disabled = bool(value)
        self.enabled = not self.disabled
        return self

    def setConfiguredEnabled(self, value=True):
        self.enabled = bool(value)
        self.disabled = not self.enabled
        return self

    def setTemporaryDisabled(self, value=False, refresh: bool = True):
        self.temporaryDisabled = bool(value)
        if refresh:
            try:
                self.refreshDisabledState()
            except Exception as error:
                recordException('classes/models/app.py:setTemporaryDisabled', error)
        return self

    def setOutput(self, widget):
        self.output = widget
        return self

    def setInput(self, widget):
        self.input = widget
        return self

    def sendInputText(self, *args, **kwargs):
        return self.sendPrompt(str(getattr(self.input, 'text', lambda: '')() if self.input is not None and callable(getattr(self.input, 'text', None)) else ''), show_user=True)

    def sendPrompt(self, *args, **kwargs):
        return None

    def stop(self, *args, **kwargs):
        stopper = getattr(self, 'stopActiveRequest', None)
        return stopper(*args, **kwargs) if callable(stopper) else None

    def refreshDisabledState(self, *args, **kwargs):
        return not self.isConfiguredDisabled()

    def refreshMenuChecks(self, *args, **kwargs):
        disabled = bool(self.isDisabled())
        visible = bool(self.isColumnVisible())
        for attr, checked in (
            ('disableAction', disabled),
            ('disabledAction', disabled),
            ('enableAction', not disabled),
            ('visibleAction', visible),
            ('showAction', visible),
            ('columnVisibleAction', visible),
            ('autoReadAction', bool(getattr(self, 'autoReadRadio', None) is not None and getattr(self.autoReadRadio, 'isChecked', lambda: False)())),
        ):
            action = getattr(self, attr, None)
            if action is None:
                continue
            try:
                if hasattr(action, 'setChecked'):
                    action.setChecked(bool(checked))
                if hasattr(action, 'setEnabled'):
                    action.setEnabled(True)
            except Exception:
                recordException('classes/models/app.py:refreshMenuChecks', None)
        try:
            radio = getattr(self, 'autoReadRadio', None)
            if radio is not None and hasattr(radio, 'setEnabled'):
                radio.setEnabled(not disabled)
        except Exception:
            recordException('classes/models/app.py:refreshMenuChecks.radio', None)
        return True

    def preload(self, *args, **kwargs):
        return True

    def __repr__(self):
        return f"{type(self).__name__}({self.name!r}, {self.displayName!r})"


class ChatGTPAIModel(AIModel):
    coreClass = ChatGTPModelCore
    providerKeyName = 'chatgtp'
    defaultDisplayName = 'ChatGPT'
    defaultApiKeyName = 'openai_api_key'


class GPTAIModel(ChatGTPAIModel):
    pass


class GeminiAIModel(AIModel):
    coreClass = GeminiModelCore
    providerKeyName = 'gemini'
    defaultDisplayName = 'Gemini'
    defaultApiKeyName = 'gemini_api_key'


class ClaudeAIModel(AIModel):
    coreClass = ClaudeModelCore
    providerKeyName = 'claude'
    defaultDisplayName = 'Claude'
    defaultApiKeyName = 'anthropic_api_key'


class GrokAIModel(AIModel):
    coreClass = GrokModelCore
    providerKeyName = 'grok'
    defaultDisplayName = 'Grok / xAI'
    defaultApiKeyName = 'xai_api_key'


class OllamaAIModel(AIModel):
    coreClass = OllamaModelCore
    providerKeyName = 'ollama'
    defaultDisplayName = 'Ollama'
    defaultApiKeyName = 'ollama_host'


class AzureOpenAIAIModel(AIModel):
    coreClass = AzureOpenAIModelCore
    providerKeyName = 'azure'
    defaultDisplayName = 'Azure OpenAI'
    defaultApiKeyName = 'azure_openai_api_key'


class CopilotAIModel(AzureOpenAIAIModel):
    coreClass = CopilotModelCore
    providerKeyName = 'azure'
    defaultDisplayName = 'Azure OpenAI'


MODEL_CLASS_SPECS = (
    (ChatGTPAIModel, 1),
    (GeminiAIModel, 2),
    (ClaudeAIModel, 3),
    (GrokAIModel, 4),
    (OllamaAIModel, 5),
    (AzureOpenAIAIModel, 6),
)


class AIModelOrchestrator:
    def __init__(self, app=None):
        self.app = app
        self.models = []

    def registerModel(self, model):
        if model is not None and model not in self.models:
            self.models.append(model)
        return model

    def modelHandbookCandidates(self, model):
        return []


def normalizeProviderName(value: str) -> str:
    text = str(value or EMPTY_STRING).strip().lower().replace('chatgpt', 'chatgtp')
    aliases = {'gpt': 'chatgtp', 'openai': 'chatgtp', 'azureopenai': 'azure', 'azure_openai': 'azure', 'copilot': 'azure', 'ms': 'azure', 'microsoft': 'azure', 'xai': 'grok'}
    return aliases.get(text, text)


def buildDefaultModels(app=None):
    models = []
    for cls, employeeId in MODEL_CLASS_SPECS:
        model = cls(app, employeeId, cls.providerKeyName, cls.defaultDisplayName, cls.defaultApiKeyName)
        if cls.providerKeyName == 'ollama':
            try:
                settings = getattr(app, 'settings', None)
                current = settings.get('ollama_model_choice', EMPTY_STRING) if settings is not None else EMPTY_STRING
                if current:
                    model.displayName = str(current)
                    model.display_name = model.displayName
                host = settings.get('ollama_host', EMPTY_STRING) if settings is not None else EMPTY_STRING
                if host:
                    model.key = str(host)
            except Exception as error:
                recordException('classes/models/app.py:buildDefaultModels.ollama', error)
        models.append(model)
    return models


def modelClassForProvider(provider: str):
    key = normalizeProviderName(provider)
    lookup = {
        'chatgtp': ChatGTPAIModel,
        'gpt': ChatGTPAIModel,
        'gemini': GeminiAIModel,
        'claude': ClaudeAIModel,
        'grok': GrokAIModel,
        'xai': GrokAIModel,
        'ollama': OllamaAIModel,
        'azure': AzureOpenAIAIModel,
        'copilot': AzureOpenAIAIModel,
    }
    return lookup.get(key, AIModel)


def mariaAdminChangeRootPassword(*args, **kwargs):
    return False


__all__ = [
    'AuthError', 'ModelCapabilityProfile', 'CapabilityFlags', 'FeedbackService', 'UiProcessMarshaller',
    'AIModel', 'ChatGTPAIModel', 'GPTAIModel', 'GeminiAIModel', 'ClaudeAIModel', 'GrokAIModel', 'OllamaAIModel',
    'AzureOpenAIAIModel', 'CopilotAIModel', 'AIModelOrchestrator', 'MODEL_CLASS_SPECS',
    'normalizeProviderName', 'mariaAdminChangeRootPassword', 'buildDefaultModels', 'modelClassForProvider',
]
