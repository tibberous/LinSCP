#!/usr/bin/env python3
from __future__ import annotations

"""Provider compatibility container.

The real model/provider classes live in classes.models. This module keeps the
historic Providers namespace and flat aliases for older CutiePy imports.
"""

from ._fallbacks import FallbackContainer
from .models import (
    AzureOpenAIModelCore,
    ChatGTPModelCore,
    ClaudeModelCore,
    CopilotModelCore,
    GeminiModelCore,
    GrokModelCore,
    ModelCore,
    OllamaModelCore,
    OllamaRuntime,
    ProviderModelCatalogCore,
    dedupe_rows,
    normalize_provider_key,
    provider_label_from_id,
)
from .models.app import (
    AIModel,
    AIModelOrchestrator,
    AuthError,
    AzureOpenAIAIModel,
    CapabilityFlags,
    ChatGTPAIModel,
    ClaudeAIModel,
    CopilotAIModel,
    FeedbackService,
    GPTAIModel,
    GeminiAIModel,
    GrokAIModel,
    ModelCapabilityProfile,
    OllamaAIModel,
    UiProcessMarshaller,
    buildDefaultModels,
    mariaAdminChangeRootPassword,
    modelClassForProvider,
    normalizeProviderName,
)


class Providers(FallbackContainer):
    AuthError = AuthError
    ModelCapabilityProfile = ModelCapabilityProfile
    CapabilityFlags = CapabilityFlags
    FeedbackService = FeedbackService
    UiProcessMarshaller = UiProcessMarshaller
    AIModel = AIModel
    ChatGTPAIModel = ChatGTPAIModel
    GPTAIModel = GPTAIModel
    GeminiAIModel = GeminiAIModel
    ClaudeAIModel = ClaudeAIModel
    GrokAIModel = GrokAIModel
    OllamaAIModel = OllamaAIModel
    AzureOpenAIAIModel = AzureOpenAIAIModel
    CopilotAIModel = CopilotAIModel
    AIModelOrchestrator = AIModelOrchestrator
    normalizeProviderName = staticmethod(normalizeProviderName)
    mariaAdminChangeRootPassword = staticmethod(mariaAdminChangeRootPassword)
    buildDefaultModels = staticmethod(buildDefaultModels)
    modelClassForProvider = staticmethod(modelClassForProvider)


__all__ = [
    'Providers', 'AuthError', 'ModelCapabilityProfile', 'CapabilityFlags', 'FeedbackService',
    'UiProcessMarshaller', 'AIModel', 'ChatGTPAIModel', 'GPTAIModel', 'GeminiAIModel',
    'ClaudeAIModel', 'GrokAIModel', 'OllamaAIModel', 'AzureOpenAIAIModel', 'CopilotAIModel',
    'AIModelOrchestrator', 'normalizeProviderName', 'mariaAdminChangeRootPassword',
    'buildDefaultModels', 'modelClassForProvider', 'ModelCore', 'ChatGTPModelCore',
    'AzureOpenAIModelCore', 'CopilotModelCore', 'GeminiModelCore', 'ClaudeModelCore', 'GrokModelCore',
    'OllamaModelCore', 'OllamaRuntime', 'ProviderModelCatalogCore', 'normalize_provider_key',
    'provider_label_from_id', 'dedupe_rows',
]
