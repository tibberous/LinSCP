#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
from classes._process import lifecycleSubprocessRun
import subprocess
import urllib.parse
import urllib.request


from .base import DEFAULT_NETWORK_TIMEOUT, EMPTY_STRING, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange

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



class AzureOpenAIModelCore(ModelCore):
    provider_key = 'copilot'
    display_name = 'Microsoft Azure OpenAI'

    def endpoint(self) -> str:
        return self.get('azure_openai_endpoint', 'azure_endpoint', 'AZURE_OPENAI_ENDPOINT').rstrip('/')

    def api_key(self) -> str:
        return self.get('azure_openai_key1', 'azure_openai_key', 'azure_api_key', 'AZURE_OPENAI_API_KEY')

    def account_name_from_endpoint(self, endpoint: str | None = None) -> str:
        text = str(endpoint or self.endpoint() or EMPTY_STRING).strip()
        try:
            parsed = urllib.parse.urlparse(text)
            host = str(parsed.netloc or parsed.path or EMPTY_STRING).split(':', 1)[0]
            if host and '.' in host:
                return host.split('.', 1)[0]
        except Exception:
            pass
        return EMPTY_STRING

    def management_config(self) -> dict[str, str]:
        endpoint = self.endpoint()
        return {
            'endpoint': endpoint,
            'subscription_id': self.get('azure_subscription_id', 'subscription_id', 'AZURE_SUBSCRIPTION_ID'),
            'resource_group': self.get('azure_resource_group', 'resource_group', 'AZURE_RESOURCE_GROUP'),
            'account_name': self.get('azure_account_name', 'azure_openai_account_name', 'account_name', 'AZURE_ACCOUNT_NAME', 'AZURE_OPENAI_ACCOUNT_NAME', default=self.account_name_from_endpoint(endpoint)),
            'tenant_id': self.get('azure_tenant_id', 'tenant_id', 'AZURE_TENANT_ID'),
            'client_id': self.get('azure_client_id', 'client_id', 'AZURE_CLIENT_ID'),
            'client_secret': self.get('azure_client_secret', 'client_secret', 'AZURE_CLIENT_SECRET'),
            'client_secret_id': self.get('azure_client_secret_id', 'client_secret_id', 'AZURE_CLIENT_SECRET_ID'),
            'access_token': self.get('azure_access_token', 'access_token', 'AZURE_ACCESS_TOKEN'),
        }

    def management_missing(self) -> list[str]:
        cfg = self.management_config()
        missing: list[str] = []
        for key in ('subscription_id', 'resource_group', 'account_name'):
            if not cfg.get(key):
                missing.append(key)
        if not cfg.get('access_token') and not (cfg.get('tenant_id') and cfg.get('client_id') and cfg.get('client_secret')):
            missing.append('tenant_id/client_id/client_secret or access_token')
        return missing

    def service_principal_access_token(self) -> str:
        cfg = self.management_config()
        if not (cfg.get('tenant_id') and cfg.get('client_id') and cfg.get('client_secret')):
            if cfg.get('client_secret_id') and not cfg.get('client_secret'):
                self.log('[WARN:azure] Client secret ID is not the secret value. OAuth needs the secret VALUE from Certificates & secrets.')
            return EMPTY_STRING
        token_url = f"https://login.microsoftonline.com/{urllib.parse.quote(cfg['tenant_id'], safe='')}/oauth2/v2.0/token"
        form = urllib.parse.urlencode({
            'client_id': cfg['client_id'],
            'client_secret': cfg['client_secret'],
            'grant_type': 'client_credentials',
            'scope': 'https://management.azure.com/.default',
        }).encode('utf-8')
        request = urllib.request.Request(token_url, data=form, method='POST')
        request.add_header('Content-Type', 'application/x-www-form-urlencoded')
        try:
            with urllib.request.urlopen(request, timeout=DEFAULT_NETWORK_TIMEOUT) as response:
                payload = json.loads(response.read().decode('utf-8', errors='replace') or '{}')
                return str(payload.get('access_token') or EMPTY_STRING).strip()
        except Exception as error:
            self.log(f'[WARN:azure] Service-principal token request failed: {type(error).__name__}: {error}')
            return EMPTY_STRING
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return EMPTY_STRING if 'EMPTY_STRING' in globals() else ''

    def cli_access_token(self) -> str:
        az = shutil.which('az')
        if not az:
            return EMPTY_STRING
        try:
            completed = lifecycleSubprocessRun([az, 'account', 'get-access-token', '--resource', 'https://management.azure.com/', '--output', 'json'], text=True, capture_output=True, timeout=30, check=False)
            if completed.returncode == 0 and completed.stdout.strip():
                return str(json.loads(completed.stdout).get('accessToken') or EMPTY_STRING).strip()
        except Exception:
            return EMPTY_STRING
        return EMPTY_STRING

    def management_access_token(self) -> str:
        cfg = self.management_config()
        return str(cfg.get('access_token') or EMPTY_STRING).strip() or self.service_principal_access_token() or self.cli_access_token()

    def discoverDeployments(self) -> Rows:
        cfg = self.management_config()
        token = self.management_access_token()
        missing = self.management_missing()
        if not token:
            missing = [part for part in missing if 'access_token' not in part]
        if missing or not token:
            if missing:
                self.log(f'[TRACE:azure] deployment discovery skipped; missing {", ".join(missing)}')
            return []
        url = (
            'https://management.azure.com/subscriptions/' + urllib.parse.quote(cfg['subscription_id'], safe='') +
            '/resourceGroups/' + urllib.parse.quote(cfg['resource_group'], safe='') +
            '/providers/Microsoft.CognitiveServices/accounts/' + urllib.parse.quote(cfg['account_name'], safe='') +
            '/deployments?api-version=2024-10-01'
        )
        result = http_exchange(url, headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}, timeout=DEFAULT_NETWORK_TIMEOUT)
        data = result.get('json')
        values = data.get('value', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(values or []):
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or EMPTY_STRING).strip()
            props = item.get('properties') if isinstance(item.get('properties'), dict) else {}
            model = props.get('model') if isinstance(props.get('model'), dict) else {}
            model_name = str(model.get('name') or props.get('modelName') or EMPTY_STRING).strip()
            version = str(model.get('version') or EMPTY_STRING).strip()
            sku = item.get('sku') if isinstance(item.get('sku'), dict) else {}
            label = name if not model_name else f'{name} ({model_name}{" " + version if version else ""})'
            if name:
                rows.append({'display_name': label, 'api_string': name, 'name': name, 'model': model_name, 'version': version, 'sku': str(sku.get('name') or EMPTY_STRING), 'source': 'azure-management:/deployments'})
        return dedupe_rows('copilot', rows, source='azure-management:/deployments')

    def discoverDeploymentRows(self) -> Rows:
        """Compatibility surface used by the FlatLine startup model-catalog warmup."""
        return self.discoverDeployments()

    def discoverModels(self) -> Rows:
        return self.discoverDeployments()

    def api_base(self, endpoint: str | None = None) -> str:
        base = str(endpoint or self.endpoint() or EMPTY_STRING).strip().rstrip('/')
        if not base:
            return EMPTY_STRING
        lower = base.lower()
        if lower.endswith('/openai/v1'):
            return base
        if lower.endswith('/openai'):
            return base + '/v1'
        return base + '/openai/v1'

    def responses_url(self, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint).rstrip('/')
        if not base:
            return EMPTY_STRING
        return base + '/responses'

    def buildResponsesRequest(self, deployment: str, message: str, endpoint: str | None = None, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return self.responses_url(endpoint), {'api-key': key, 'Content-Type': 'application/json'}, {'model': str(deployment or EMPTY_STRING).strip(), 'input': str(message or EMPTY_STRING), 'tools': [RUN_COMMAND_RESPONSES_TOOL]}

    def chat_completions_url(self, endpoint: str | None = None) -> str:
        base = str(endpoint or self.endpoint() or EMPTY_STRING).strip().rstrip('/')
        if not base:
            return EMPTY_STRING
        if base.lower().endswith('/openai/v1'):
            return base + '/chat/completions'
        return base + '/openai/v1/chat/completions'

    def buildV1ChatCompletionsRequest(self, deployment: str, messages: list[dict], endpoint: str | None = None, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return self.chat_completions_url(endpoint), {'api-key': key, 'Content-Type': 'application/json'}, {'model': str(deployment or EMPTY_STRING).strip(), 'messages': list(messages or []), 'tools': [RUN_COMMAND_CHAT_TOOL], 'tool_choice': 'auto'}

    def videos_url(self, endpoint: str | None = None) -> str:
        base = str(endpoint or self.endpoint() or EMPTY_STRING).strip().rstrip('/')
        if not base:
            return EMPTY_STRING
        if base.lower().endswith('/openai/v1'):
            return base + '/videos?api-version=preview'
        return base + '/openai/v1/videos?api-version=preview'

    def buildVideoCreateRequest(self, deployment: str, prompt: str, endpoint: str | None = None, api_key: str | None = None, *, size: str = '720x1280', seconds: str = '4') -> tuple[str, dict[str, str], JsonDict]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return self.videos_url(endpoint), {'api-key': key, 'Content-Type': 'application/json'}, {'model': str(deployment or EMPTY_STRING).strip(), 'prompt': str(prompt or EMPTY_STRING), 'size': str(size or '720x1280'), 'seconds': str(seconds or '4')}


class CopilotModelCore(AzureOpenAIModelCore):
    provider_key = 'copilot'
    display_name = 'Copilot / Azure OpenAI'


class AzureDiscoverDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure: discover/select deployment'
    api_string = 'enter-azure-deployment'
    source = 'prompt'
    is_default = True


class AzureSpinupDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure: create/spin up deployment'
    api_string = 'azure_spinup'
    source = 'shortcut'
    shortcut_key = 'deploy'


class AzureGPT52DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5.2 deployment'
    api_string = 'gpt-5.2'
    source = 'shortcut'
    shortcut_key = 'gpt-5.2'


class AzureGPT5MiniDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5 mini deployment'
    api_string = 'gpt-5-mini'
    source = 'shortcut'
    shortcut_key = 'gpt-5-mini'


class AzureGPT5NanoDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5 nano deployment'
    api_string = 'gpt-5-nano'
    source = 'shortcut'
    shortcut_key = 'gpt-5-nano'


class AzureO3DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: o3 deployment'
    api_string = 'o3'
    source = 'shortcut'
    shortcut_key = 'o3'


class AzureO4MiniDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: o4-mini deployment'
    api_string = 'o4-mini'
    source = 'shortcut'
    shortcut_key = 'o4-mini'


class AzureGrok4ReasoningDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: Grok 4 reasoning deployment'
    api_string = 'grok-4-20-reasoning'
    source = 'shortcut'
    shortcut_key = 'grok'
    aliases = ('grok4', 'grok-4', 'grok-4-20')


class AzureGPT5ChatDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5 chat deployment'
    api_string = 'gpt-5-chat'
    source = 'shortcut'
    shortcut_key = 'chatgpt'
    aliases = ('chatgtp', 'gtp', 'gpt', 'gpt5', 'gpt-5')


class AzureGPT55DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5.5 deployment'
    api_string = 'gpt-5.5'
    source = 'shortcut'
    shortcut_key = 'gpt-5.5'
    aliases = ('gpt5.5',)


class AzureGPT5CodexDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: GPT-5 Codex deployment'
    api_string = 'gpt-5-codex'
    source = 'shortcut'
    shortcut_key = 'codex'
    aliases = ('gpt5codex', '5codex', 'gpt-5-codex')


class AzureSora2DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: Sora 2 deployment'
    api_string = 'sora-2'
    source = 'shortcut'
    shortcut_key = 'sora'
    aliases = ('sora2',)


class AzureDeepSeekR1DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: DeepSeek R1 deployment'
    api_string = 'DeepSeek-R1'
    source = 'shortcut'
    shortcut_key = 'deepseek'
    aliases = ('deepseek-r1',)


class AzureKimiK2ThinkingDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: Kimi K2 Thinking deployment'
    api_string = 'Kimi-K2-Thinking'
    source = 'shortcut'
    shortcut_key = 'kimi'
    aliases = ('kimi-k2',)


class AzureClaudeOpusDeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: Claude Opus deployment'
    api_string = 'claude-opus-4-7'
    source = 'shortcut'
    shortcut_key = 'claude'


class AzureCopilotGPT41DeploymentDefinition(ModelDefinitionCore):
    provider_key = 'copilot'
    display_name = 'Azure shortcut: Copilot GPT-4.1 deployment'
    api_string = 'gpt-4.1'
    source = 'shortcut'
    shortcut_key = 'copilot'


AZURE_MODEL_CLASSES = (
    AzureDiscoverDeploymentDefinition,
    AzureSpinupDeploymentDefinition,
    AzureGPT52DeploymentDefinition,
    AzureGPT5MiniDeploymentDefinition,
    AzureGPT5NanoDeploymentDefinition,
    AzureO3DeploymentDefinition,
    AzureO4MiniDeploymentDefinition,
    AzureGrok4ReasoningDeploymentDefinition,
    AzureGPT5ChatDeploymentDefinition,
    AzureGPT55DeploymentDefinition,
    AzureGPT5CodexDeploymentDefinition,
    AzureSora2DeploymentDefinition,
    AzureDeepSeekR1DeploymentDefinition,
    AzureKimiK2ThinkingDeploymentDefinition,
    AzureClaudeOpusDeploymentDefinition,
    AzureCopilotGPT41DeploymentDefinition,
)

__all__ = [
    'AzureOpenAIModelCore', 'CopilotModelCore', 'AzureDiscoverDeploymentDefinition',
    'AzureSpinupDeploymentDefinition', 'AzureGPT52DeploymentDefinition',
    'AzureGPT5MiniDeploymentDefinition', 'AzureGPT5NanoDeploymentDefinition',
    'AzureO3DeploymentDefinition', 'AzureO4MiniDeploymentDefinition', 'AzureGrok4ReasoningDeploymentDefinition',
    'AzureGPT5ChatDeploymentDefinition', 'AzureGPT55DeploymentDefinition', 'AzureGPT5CodexDeploymentDefinition',
    'AzureSora2DeploymentDefinition', 'AzureDeepSeekR1DeploymentDefinition', 'AzureKimiK2ThinkingDeploymentDefinition',
    'AzureClaudeOpusDeploymentDefinition', 'AzureCopilotGPT41DeploymentDefinition', 'AZURE_MODEL_CLASSES',
]
