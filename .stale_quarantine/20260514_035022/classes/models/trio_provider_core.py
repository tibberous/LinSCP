#!/usr/bin/env python3
from __future__ import annotations

"""
trio_provider_core.py — debugger-safe CutiePy provider/model compatibility core.

This module intentionally imports only Python standard-library modules.  start.py
can import it for --chat / --testchat / model discovery without importing the
Qt-heavy CutiePy application, and cutiepy.py can import it for shared provider
protocol/discovery behavior.
"""

import base64
import datetime
from dataclasses import dataclass, field
import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

EMPTY_STRING = ''
DEFAULT_NETWORK_TIMEOUT = 45.0
MODEL_CATALOG_NETWORK_TIMEOUT = 20.0
MODEL_CATALOG_CACHE_VERSION = 6
DEFAULT_MODEL_CATALOG_CACHE_PATH = Path(__file__).resolve().parents[2] / 'cutiepy_model_catalog.json'


def record_model_exception(context: str, error: BaseException | None = None, *, handled: bool = True) -> int:
    """Persist model/runtime exceptions into the debugger-visible DB when data.py is available."""
    caught = error if isinstance(error, BaseException) else sys.exc_info()[1]
    try:
        from data import recordException as _record_exception  # lazy: keeps normal models.py import light
        return int(_record_exception(str(context or 'models.py'), caught, handled=handled, source='models.py') or 0)
    except Exception:  # swallow-ok: fallback recorder cannot recurse into itself
        try:
            detail = ''.join(traceback.format_exception(type(caught), caught, getattr(caught, '__traceback__', None))) if caught else str(context or '')
            log_path = Path(os.environ.get('CUTIEPY_RUNTIME_LOG_PATH') or os.environ.get('CUTIEPY_DEBUG_LOG_PATH') or (Path(__file__).resolve().parent / 'debug.log'))
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open('a', encoding='utf-8', errors='replace') as handle:
                handle.write(f'[{datetime.datetime.now().isoformat(timespec="seconds")}] {context}: {detail}\n')
        except Exception:  # swallow-ok: final fallback recorder cannot recurse
            pass
    return 0



def model_file_read_text(path: str | Path) -> str:
    try:
        from data import File as _File
        return _File(path).readText()
    except Exception as error:
        record_model_exception('models.py:model-file-read-text', error)
        try:
            return Path(path).read_text(encoding='utf-8', errors='replace')  # file-wrapper-ok: fallback only if data.File unavailable
        except Exception as fallback_error:
            record_model_exception('models.py:model-file-read-text-fallback', fallback_error)
            return EMPTY_STRING


def model_file_write_text(path: str | Path, text: str) -> bool:
    try:
        from data import File as _File
        return bool(_File(path).writeText(str(text or EMPTY_STRING)))
    except Exception as error:
        record_model_exception('models.py:model-file-write-text', error)
        try:
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(text or EMPTY_STRING), encoding='utf-8', errors='replace')  # file-wrapper-ok: fallback only if data.File unavailable
            return True
        except Exception as fallback_error:
            record_model_exception('models.py:model-file-write-text-fallback', fallback_error)
            return False


def taskkill_process(proc: Any | None, *, reason: str = '', log_callback: Callable[[str], Any] | None = None) -> bool:
    """Cross-platform process/tree shutdown for models.py workers without importing start.py."""
    if proc is None:
        return False
    try:
        pid = int(getattr(proc, 'pid', 0) or 0)
    except Exception as error:
        record_model_exception('models.py:taskkill-process-pid', error)
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    def _log(message: str) -> None:
        if callable(log_callback):
            try:
                log_callback(message)
            except Exception as callback_error:
                record_model_exception('models.py:taskkill-process-log-callback', callback_error)
    try:
        _log(f'[TRACE:models-taskkill] pid={pid} reason={reason or "process cleanup"}')
        if os.name == 'nt':
            completed = subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)  # lifecycle-bypass-ok: canonical taskkill wrapper.  # phase-ownership-ok: canonical models.py taskkill wrapper with timeout and DB exception persistence
            if completed.stdout:
                _log(str(completed.stdout).rstrip())
            return int(completed.returncode or 0) == 0
        try:
            os.killpg(pid, signal.SIGTERM)
        except Exception as pg_error:
            record_model_exception('models.py:taskkill-process-killpg-term', pg_error)
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception as term_error:
                record_model_exception('models.py:taskkill-process-sigterm', term_error)
        deadline = time.time() + 5.0
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if proc.poll() is None:
            try:
                os.killpg(pid, signal.SIGKILL)
            except Exception as pg_error:
                record_model_exception('models.py:taskkill-process-killpg-kill', pg_error)
                try:
                    os.kill(pid, signal.SIGKILL)
                except Exception as kill_error:
                    record_model_exception('models.py:taskkill-process-sigkill', kill_error)
        return True
    except Exception as error:
        record_model_exception('models.py:taskkill-process', error)
        return False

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
    return text.replace('models/', EMPTY_STRING).replace('-', ' ').replace('_', ' ').strip().title()


def normalize_provider_key(provider: str) -> str:
    text = str(provider or EMPTY_STRING).strip().lower().replace('-', '_')
    aliases = {
        'openai': 'gpt',
        'chatgpt': 'gpt',
        'chatgtp': 'gpt',
        'gpt': 'gpt',
        'azure': 'copilot',
        'azure_openai': 'copilot',
        'azureopenai': 'copilot',
        'microsoft': 'copilot',
        'copilot': 'copilot',
        'anthropic': 'claude',
        'claude': 'claude',
        'google': 'gemini',
        'gemini': 'gemini',
        'ollama': 'ollama',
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


def rows_from_cache_payload(payload: Any, provider: str = EMPTY_STRING) -> dict[str, Rows]:
    rows_by_provider: dict[str, Rows] = {}
    if not isinstance(payload, dict):
        return rows_by_provider
    providers = payload.get('providers')
    if not isinstance(providers, dict):
        return rows_by_provider
    wanted = normalize_provider_key(provider) if provider else EMPTY_STRING
    for raw_provider, raw_rows in providers.items():
        provider_key = normalize_provider_key(str(raw_provider or EMPTY_STRING))
        if wanted and provider_key != wanted:
            continue
        if not isinstance(raw_rows, list):
            continue
        normalized = dedupe_rows(provider_key, raw_rows, source='dynamic-cache')
        if normalized:
            rows_by_provider[provider_key] = normalized
    return rows_by_provider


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
                except Exception as parse_error:
                    record_model_exception('models.py:http-exchange-json-parse', parse_error)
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
            except Exception as parse_error:
                record_model_exception('models.py:http-exchange-error-json-parse', parse_error)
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
        record_model_exception('models.py:http-exchange', error)
        return {'ok': False, 'status': 0, 'headers': {}, 'content': EMPTY_STRING, 'json': None, 'error': f'{type(error).__name__}: {error}'}



def http_bytes_exchange(
    url: str,
    *,
    method: str = 'GET',
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: float = DEFAULT_NETWORK_TIMEOUT,
) -> JsonDict:
    """Fetch raw bytes without corrupting binary provider file downloads."""
    body: bytes | None = None
    if payload is not None:
        if isinstance(payload, (bytes, bytearray)):
            body = bytes(payload)
        else:
            body = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(str(url), data=body, method=str(method or 'GET').upper())
    for key, value in dict(headers or {}).items():
        request.add_header(str(key), str(value))
    try:
        with urllib.request.urlopen(request, timeout=float(timeout or DEFAULT_NETWORK_TIMEOUT)) as response:
            content_bytes = response.read()
            return {
                'ok': True,
                'status': int(getattr(response, 'status', 200) or 200),
                'headers': dict(response.headers.items()),
                'bytes': content_bytes,
                'content': content_bytes.decode('utf-8', errors='replace'),
                'json': None,
            }
    except urllib.error.HTTPError as error:
        content_bytes = error.read() if hasattr(error, 'read') else bytes(str(error), 'utf-8')
        return {
            'ok': False,
            'status': int(getattr(error, 'code', 0) or 0),
            'headers': dict(getattr(error, 'headers', {}) or {}),
            'bytes': content_bytes,
            'content': content_bytes.decode('utf-8', errors='replace'),
            'json': None,
            'error': str(error),
        }
    except Exception as error:
        record_model_exception('models.py:http-bytes-exchange', error)
        return {'ok': False, 'status': 0, 'headers': {}, 'bytes': b'', 'content': EMPTY_STRING, 'json': None, 'error': f'{type(error).__name__}: {error}'}

def http_form_exchange(
    url: str,
    form: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_NETWORK_TIMEOUT,
) -> JsonDict:
    request_headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    request_headers.update({str(key): str(value) for key, value in dict(headers or {}).items()})
    encoded = urllib.parse.urlencode({str(key): str(value) for key, value in dict(form or {}).items()}).encode('utf-8')
    request = urllib.request.Request(str(url), data=encoded, method='POST')
    for key, value in request_headers.items():
        request.add_header(str(key), str(value))
    try:
        with urllib.request.urlopen(request, timeout=float(timeout or DEFAULT_NETWORK_TIMEOUT)) as response:
            text = response.read().decode('utf-8', errors='replace')
            parsed: Any = None
            if text.strip():
                try:
                    parsed = json.loads(text)
                except Exception as parse_error:
                    record_model_exception('models.py:http-exchange-json-parse', parse_error)
                    parsed = None
            return {'ok': True, 'status': int(getattr(response, 'status', 200) or 200), 'headers': dict(response.headers.items()), 'content': text, 'json': parsed}
    except urllib.error.HTTPError as error:
        content = error.read().decode('utf-8', errors='replace') if hasattr(error, 'read') else str(error)
        parsed = None
        if str(content or EMPTY_STRING).strip():
            try:
                parsed = json.loads(content)
            except Exception as parse_error:
                record_model_exception('models.py:http-exchange-error-json-parse', parse_error)
                parsed = None
        return {'ok': False, 'status': int(getattr(error, 'code', 0) or 0), 'headers': dict(getattr(error, 'headers', {}) or {}), 'content': content, 'json': parsed, 'error': str(error)}
    except Exception as error:
        record_model_exception('models.py:http-exchange', error)
        return {'ok': False, 'status': 0, 'headers': {}, 'content': EMPTY_STRING, 'json': None, 'error': f'{type(error).__name__}: {error}'}


def exchange_to_start_result(result: JsonDict, *, url: str = EMPTY_STRING, request_headers: dict[str, str] | None = None, request_body: Any = None) -> JsonDict:
    body_text = EMPTY_STRING
    if request_body is not None:
        try:
            body_text = json.dumps(request_body, indent=2, ensure_ascii=False)
        except Exception as error:
            record_model_exception('models.py:exchange-to-start-result-body', error)
            body_text = str(request_body)
    return {
        'url': str(url or result.get('url') or EMPTY_STRING),
        'requestHeaders': dict(request_headers or {}),
        'requestBody': body_text,
        'status': int(result.get('status', 0) or 0),
        'responseHeaders': dict(result.get('headers') or result.get('responseHeaders') or {}),
        'content': str(result.get('content') or EMPTY_STRING),
        'json': result.get('json'),
        'error': str(result.get('error') or EMPTY_STRING),
    }


def azure_deployment_rows_from_payload(payload: Any, *, source: str = EMPTY_STRING) -> Rows:
    rows: Rows = []
    if isinstance(payload, dict):
        raw_items = payload.get('value') or payload.get('data') or payload.get('deployments') or []
    elif isinstance(payload, list):
        raw_items = payload
    else:
        raw_items = []
    if not isinstance(raw_items, list):
        return rows
    for item in list(raw_items or []):
        if not isinstance(item, dict):
            continue
        properties = item.get('properties') if isinstance(item.get('properties'), dict) else {}
        raw_model = properties.get('model') if isinstance(properties.get('model'), dict) else item.get('model')
        model_info = raw_model if isinstance(raw_model, dict) else {}
        name = str(item.get('name') or item.get('id') or EMPTY_STRING).strip()
        model_name = str(model_info.get('name') or (raw_model if isinstance(raw_model, str) else EMPTY_STRING) or EMPTY_STRING).strip()
        model_version = str(model_info.get('version') if isinstance(model_info, dict) else item.get('version') or EMPTY_STRING).strip()
        provisioning = str(properties.get('provisioningState') or item.get('status') or EMPTY_STRING).strip()
        if name:
            label = name if not model_name else f'{name} ({model_name}{" " + model_version if model_version else ""})'
            rows.append({'name': name, 'api_string': name, 'display_name': label, 'model': model_name, 'version': model_version, 'status': provisioning, 'source': source})
    return rows


def ollama_content_to_openai_compat(content: Any, *, role: str = 'user', encode_image: Callable[[bytes], str] | None = None) -> Any:
    if not isinstance(content, list):
        return str(content or EMPTY_STRING)
    blocks: list[dict[str, Any]] = []
    text_chunks: list[str] = []

    def flush_text() -> None:
        text_value = '\n'.join([str(chunk or EMPTY_STRING) for chunk in text_chunks if str(chunk or EMPTY_STRING).strip()]).strip()
        text_chunks.clear()
        if text_value:
            blocks.append({'type': 'text', 'text': text_value})

    for part in list(content or []):
        if isinstance(part, str):
            text_chunks.append(part)
            continue
        if isinstance(part, dict) and 'kind' in part:
            kind = str(part.get('kind', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            if kind == 'image':
                label = str(part.get('name', 'image') or 'image')
                if role == 'assistant':
                    text_chunks.append(f'[Attached image: {label}]')
                else:
                    image_bytes = part.get('data', b'') or b''
                    image_b64 = encode_image(image_bytes) if callable(encode_image) and image_bytes else EMPTY_STRING
                    text_chunks.append(f'[Attached image: {label}]')
                    flush_text()
                    if image_b64:
                        blocks.append({'type': 'image_url', 'image_url': {'url': f"data:{part.get('mime', 'image/png')};base64,{image_b64}"}})
                continue
            if kind == 'pdf':
                label = str(part.get('name', 'document.pdf') or 'document.pdf')
                text_chunks.append(f'[PDF attachment not natively supported by Ollama API: {label}]')
                continue
            if kind == 'text':
                label = str(part.get('name', 'file') or 'file')
                text_chunks.append(f"[File: {label}]\n\n{part.get('text', EMPTY_STRING)}")
                continue
        if isinstance(part, dict):
            if 'text' in part:
                text_chunks.append(str(part.get('text', EMPTY_STRING) or EMPTY_STRING))
            elif 'content' in part:
                text_chunks.append(str(part.get('content', EMPTY_STRING) or EMPTY_STRING))
            else:
                text_chunks.append(str(part))
        else:
            text_chunks.append(str(part))
    flush_text()
    if not blocks:
        return EMPTY_STRING
    if len(blocks) == 1 and blocks[0].get('type') == 'text':
        return str(blocks[0].get('text', EMPTY_STRING) or EMPTY_STRING)
    return blocks


def ollama_messages_require_openai_compat(messages: list[Any]) -> bool:
    for item in list(messages or []):
        if isinstance(item, dict) and isinstance(item.get('content'), list):
            return True
    return False


def ollama_model_likely_supports_tools(model_name: str) -> bool:
    value = str(model_name or EMPTY_STRING).strip().lower()
    return any(marker in value for marker in ('gpt-oss', 'tool', 'agent', 'coder', 'qwen3', 'qwen2.5-coder', 'glm-4.7', 'minimax', 'deepseek'))


def ollama_prompt_likely_needs_tools(prompt: str) -> bool:
    return prompt_likely_needs_local_tool(prompt)


def prompt_likely_needs_local_tool(prompt: str) -> bool:
    text = str(prompt or EMPTY_STRING).strip().lower()
    if not text:
        return False
    markers = (
        'tool', 'tools', 'function', 'functions', 'tool call', 'toolcall',
        'use the shell', 'run command', 'execute command', 'terminal', 'bash',
        'powershell', 'cmd', 'command prompt', 'shell command',
        'save file', 'write file', 'read file', 'search files', 'list files',
        'open file', 'patch file', 'edit file', 'grep', 'ripgrep', 'find in files',
        'search the web', 'browser', 'fetch', 'download', 'api', 'json',
        'program', 'programming', 'code', 'coding', 'script', 'debug', 'fix bug',
        'open calculator', 'calculator app', 'calc.exe', 'notepad', 'explorer.exe',
    )
    if any(marker in text for marker in markers):
        return True
    action_words = ('run', 'open', 'launch', 'start', 'execute')
    local_targets = ('calculator', 'calc', 'notepad', 'app', 'program', 'file', 'folder', 'script', 'command')
    return any(f'{action} ' in text for action in action_words) and any(target in text for target in local_targets)


# ── Chat attachment and tool-call core ──────────────────────────────────────
# These classes/functions must stay Qt-free.  cutiepy.py, start.py, tests, and any
# future model worker can import them without importing the main application.

DEFAULT_RUN_COMMAND_DESCRIPTION = (
    "Run a local shell command through the host application tool executor. "
    "Returns stdout and stderr. Use for file browsing, reading files, running scripts, "
    "checking system state, opening local apps when the host permits it, and installing packages."
)

RUN_COMMAND_TOOL = {
    'type': 'function',
    'name': 'run_command',
    'description': DEFAULT_RUN_COMMAND_DESCRIPTION,
    'parameters': {
        'type': 'object',
        'properties': {
            'command': {'type': 'string', 'description': 'The local shell command string to execute.'},
        },
        'required': ['command'],
        'additionalProperties': False,
    },
    'strict': True,
}

GEMINI_RUN_COMMAND_TOOL = {
    'name': 'run_command',
    'description': DEFAULT_RUN_COMMAND_DESCRIPTION,
    'parametersJsonSchema': {
        'type': 'object',
        'properties': {
            'command': {'type': 'string', 'description': 'The local shell command string to execute.'},
        },
        'required': ['command'],
        'additionalProperties': False,
        'propertyOrdering': ['command'],
    },
}

CLAUDE_RUN_COMMAND_TOOL = {
    'name': 'run_command',
    'description': DEFAULT_RUN_COMMAND_DESCRIPTION,
    'input_schema': {
        'type': 'object',
        'properties': {
            'command': {'type': 'string', 'description': 'The local shell command string to execute.'},
        },
        'required': ['command'],
        'additionalProperties': False,
    },
}


TOOL_USE_SYSTEM_PROMPT = (
    "You are running inside CutiePy with client-side tool calling enabled. "
    "When the user asks you to run, open, inspect, list, grep, read, write, patch, execute, build, test, or otherwise operate on local files/programs, "
    "call the available run_command tool instead of saying you cannot access the computer. "
    "For Windows app launches, use PowerShell commands; for Calculator, call run_command with Start-Process calc.exe. "
    "The host application executes the command, shows the ToolCall and ToolCall Output to the user, and sends the tool result back to you so you can continue. "
    "After a tool result, explain what happened and continue with additional tool calls if needed. "
    "Use normal text answers when no tool is needed."
)


def tool_use_system_prompt() -> str:
    return TOOL_USE_SYSTEM_PROMPT


def ensure_chat_completions_tool_system_message(messages: list[dict[str, Any]], *, tools_enabled: bool = False) -> list[dict[str, Any]]:
    """Return Chat Completions messages with CutiePy's tool-use instructions attached once.

    The API-level `tools` array exposes callable tools.  This system message keeps
    the model honest in CutiePy/CLI by telling it those tools are actually
    client-side host tools and that results will be returned for continuation.
    """
    out = [dict(item or {}) for item in list(messages or []) if isinstance(item, dict)]
    if not tools_enabled:
        return out
    instructions = tool_use_system_prompt()
    for item in out:
        if str(item.get('role') or EMPTY_STRING).strip().lower() == 'system':
            content = str(item.get('content') or EMPTY_STRING)
            if 'run_command' not in content:
                item['content'] = (content.rstrip() + '\n\n' + instructions).strip()
            return out
    return [{'role': 'system', 'content': instructions}, *out]


@dataclass
class Attachment:
    kind: str = 'file'
    name: str = 'file'
    mime: str = EMPTY_STRING
    path: str = EMPTY_STRING
    size: int = 0

    @classmethod
    def from_path(cls, path: str | Path) -> 'Attachment':
        p = Path(path)
        mime, _encoding = mimetypes.guess_type(str(p))
        mime = mime or 'application/octet-stream'
        if mime.startswith('image/'):
            kind = 'image'
        elif mime == 'application/pdf' or p.name.lower().endswith('.pdf'):
            kind = 'pdf'
        elif mime.startswith('text/'):
            kind = 'text'
        else:
            kind = 'file'
        try:
            size = int(p.stat().st_size) if p.exists() else 0
        except Exception as error:
            record_model_exception('models.py:Attachment.from_path.size', error)
            size = 0
        return cls(kind=kind, name=p.name or 'file', mime=mime, path=str(p), size=size)

    @classmethod
    def from_payload(cls, payload: Any) -> 'Attachment':
        if isinstance(payload, Attachment):
            return payload
        if isinstance(payload, dict):
            path = str(payload.get('path') or payload.get('file_path') or EMPTY_STRING)
            name = str(payload.get('name') or payload.get('filename') or (Path(path).name if path else 'file') or 'file')
            mime = str(payload.get('mime') or payload.get('mimeType') or mimetypes.guess_type(name)[0] or EMPTY_STRING)
            kind = str(payload.get('kind') or AttachmentTypeClassifier.classify(payload) or 'file')
            raw_size = payload.get('size')
            if not raw_size:
                data = payload.get('data')
                if isinstance(data, (bytes, bytearray, memoryview)):
                    raw_size = len(data)
            try:
                size = int(raw_size or 0)
            except Exception as error:
                record_model_exception('models.py:Attachment.from_payload.size', error)
                size = 0
            return cls(kind=kind, name=name, mime=mime, path=path, size=size)
        return cls(name=str(payload or 'file'))

    # Compatibility with older modal names.
    fromPath = from_path
    fromPayload = from_payload

    def label(self) -> str:
        suffix = f' ({self.kind})' if self.kind and self.kind != 'file' else EMPTY_STRING
        return f'{self.name}{suffix}'

    def to_payload(self) -> dict[str, Any]:
        payload = {'kind': self.kind, 'name': self.name, 'mime': self.mime, 'path': self.path, 'size': int(self.size or 0)}
        return {key: value for key, value in payload.items() if value not in (EMPTY_STRING, 0, None)}

    toPayload = to_payload


@dataclass
class ImageAttachment(Attachment):
    data: bytes = b''
    width: int = 0
    height: int = 0


@dataclass
class PdfAttachment(Attachment):
    data: bytes = b''
    pageCount: int = 0


@dataclass
class AttachmentItem:
    kind: str = 'file'
    name: str = 'file'
    mime: str = EMPTY_STRING
    data: object = None
    path: str = EMPTY_STRING
    size: int = 0

    @classmethod
    def from_payload(cls, payload: Any) -> 'AttachmentItem | None':
        if payload is None:
            return None
        if isinstance(payload, AttachmentItem):
            return payload
        if isinstance(payload, Attachment):
            return cls(kind=payload.kind, name=payload.name, mime=payload.mime, path=payload.path, size=payload.size)
        if not isinstance(payload, dict):
            return None
        data = payload.get('data')
        path = str(payload.get('path') or payload.get('file_path') or EMPTY_STRING)
        size = 0
        try:
            if isinstance(data, (bytes, bytearray, memoryview)):
                size = len(data)
            elif payload.get('size') is not None:
                size = int(payload.get('size') or 0)
            elif path and Path(path).exists():
                size = int(Path(path).stat().st_size)
        except Exception as error:
            record_model_exception('models.py:AttachmentItem.from_payload.size', error)
            size = 0
        name = str(payload.get('name') or payload.get('filename') or (Path(path).name if path else 'file') or 'file')
        mime = str(payload.get('mime') or payload.get('mimeType') or mimetypes.guess_type(name)[0] or EMPTY_STRING)
        return cls(kind=AttachmentTypeClassifier.classify({**payload, 'name': name, 'mime': mime}), name=name, mime=mime, data=data, path=path, size=size)

    fromPayload = from_payload

    def toDict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'kind': self.kind, 'name': self.name, 'mime': self.mime}
        if self.data is not None:
            payload['data'] = self.data
        if self.path:
            payload['path'] = self.path
        if self.size:
            payload['size'] = int(self.size)
        return payload


@dataclass
class AttachmentBundle:
    items: list[AttachmentItem] = field(default_factory=list)

    def toRequestPayload(self) -> list[dict[str, Any]]:
        return [item.toDict() if hasattr(item, 'toDict') else dict(item) for item in self.items]


class AttachmentTypeClassifier:
    @classmethod
    def classify(cls, item: dict[str, Any] | None) -> str:
        payload = item or {}
        mime = str(payload.get('mime') or payload.get('mimeType') or EMPTY_STRING).strip().lower()
        name = str(payload.get('name') or payload.get('filename') or payload.get('path') or EMPTY_STRING).strip().lower()
        if mime.startswith('image/') or name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif', '.tiff')):
            return 'image'
        if mime == 'application/pdf' or name.endswith('.pdf'):
            return 'pdf'
        if mime.startswith('text/') or name.endswith(('.txt', '.md', '.py', '.json', '.xml', '.csv', '.html', '.css', '.js', '.ts', '.php', '.sql', '.log')):
            return 'text'
        return str(payload.get('kind') or 'file')


class AttachmentBroker:
    """Qt-free attachment normalization service.

    The optional app argument is accepted for compatibility with CutiePy's
    older UI broker, but the broker does not import or call the GUI.
    """
    def __init__(self, app: Any | None = None):
        self.app = app
        self.typeClassifier = AttachmentTypeClassifier()

    def normalizeItem(self, item: Any) -> AttachmentItem | None:
        return AttachmentItem.from_payload(item)

    def normalizeAttachments(self, attachments: Any) -> list[dict[str, Any]]:
        bundle = AttachmentBundle()
        for item in list(attachments or []):
            normalized = self.normalizeItem(item)
            if normalized is not None:
                bundle.items.append(normalized)
        return bundle.toRequestPayload()


def normalize_chat_attachments(attachments: Any, broker: AttachmentBroker | None = None) -> list[dict[str, Any]]:
    """Normalize UI/file picker attachments without importing the application."""
    active_broker = broker if broker is not None else AttachmentBroker()
    try:
        return active_broker.normalizeAttachments(attachments or [])
    except Exception as error:
        record_model_exception('models.py:normalize-chat-attachments', error)
        return AttachmentBroker().normalizeAttachments(attachments or [])


def attachment_names(attachments: Any) -> list[str]:
    names: list[str] = []
    for item in list(attachments or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or item.get('filename') or item.get('path') or 'file').strip()
        if name:
            names.append(Path(name).name if ('/' in name or '\\' in name) else name)
    return names


def build_user_history_content(prompt: str, attachments: Any) -> str | list[Any]:
    normalized = normalize_chat_attachments(attachments or [])
    text = str(prompt or EMPTY_STRING)
    if not normalized:
        return text
    content_items: list[Any] = []
    if text:
        content_items.append(text)
    content_items.extend(normalized)
    return content_items


def build_user_history_turn(prompt: str, attachments: Any, *, role: str = 'user') -> dict[str, Any]:
    return {'role': str(role or 'user'), 'content': build_user_history_content(prompt, attachments)}


def visible_attachment_summary(attachments: Any, *, prefix: str = '[Attached files: ', suffix: str = ']') -> str:
    names = attachment_names(attachments)
    if not names:
        return EMPTY_STRING
    return f"{prefix}{', '.join(names)}{suffix}"


def _attachment_inline_text(item: dict[str, Any], *, max_bytes: int = 24000) -> str:
    """Return safe inline text for command-line fallback attachments.

    The CLI fallback accepts a single prompt string, not GUI attachment objects.
    To preserve useful attachment context without importing the app, text-like
    attachments are embedded with a size cap while binary files are summarized.
    """
    try:
        name = str(item.get('name') or item.get('filename') or item.get('path') or 'file').strip() or 'file'
        mime = str(item.get('mime') or item.get('mimeType') or mimetypes.guess_type(name)[0] or EMPTY_STRING).strip()
        kind = str(item.get('kind') or AttachmentTypeClassifier.classify(item) or 'file').strip()
        data = item.get('data')
        raw: bytes | None = None
        if isinstance(data, str):
            raw = data.encode('utf-8', 'replace')
        elif isinstance(data, (bytes, bytearray, memoryview)):
            raw = bytes(data)
        path_text = str(item.get('path') or item.get('file_path') or EMPTY_STRING).strip()
        if raw is None and path_text:
            path = Path(path_text)
            if path.exists() and path.is_file():
                try:
                    size = int(path.stat().st_size)
                except Exception as size_error:
                    record_model_exception('models.py:attachment-inline-size', size_error)
                    size = 0
                if size <= max_bytes and (kind == 'text' or (mime.startswith('text/') if mime else False) or path.suffix.lower() in {'.txt', '.md', '.py', '.json', '.xml', '.csv', '.html', '.css', '.js', '.ts', '.php', '.sql', '.log', '.ini', '.toml', '.yaml', '.yml'}):
                    from data import File as _File
                    raw = _File(path).readBytes()
        size_text = EMPTY_STRING
        try:
            size = int(item.get('size') or (len(raw) if raw is not None else 0) or 0)
            if size:
                size_text = f' size={size}'
        except Exception as size_error:
            record_model_exception('models.py:attachment-inline-size2', size_error)
            size_text = EMPTY_STRING
        header = f'--- attachment: {Path(name).name} kind={kind or "file"} mime={mime or "unknown"}{size_text} ---'
        if raw is None:
            return header + '\n[Binary or unavailable attachment content was not embedded in the CLI fallback prompt.]'
        truncated = len(raw) > max_bytes
        raw = raw[:max_bytes]
        body = raw.decode('utf-8', 'replace')
        if truncated:
            body += f'\n[Attachment truncated for CLI fallback at {max_bytes} bytes.]'
        return header + '\n' + body
    except Exception as error:
        record_model_exception('models.py:attachment-inline-text', error)
        return '[Attachment could not be rendered for CLI fallback.]'


def build_cli_fallback_prompt(prompt: object, attachments: Any, *, max_total_bytes: int = 64000, max_attachment_bytes: int = 24000) -> str:
    """Build a single prompt string for start.py --chat fallback.

    Native provider sends can pass rich attachment objects.  The command-line
    fallback cannot, so this helper keeps the fallback Qt-free and reusable by
    appending attachment names plus inline text/code contents where safe.
    """
    base = str(prompt or EMPTY_STRING).strip()
    normalized = normalize_chat_attachments(attachments or [])
    if not normalized:
        return base
    chunks = [base] if base else []
    chunks.append('')
    chunks.append('[Command-line fallback attachment context]')
    for item in normalized:
        if not isinstance(item, dict):
            continue
        chunks.append(_attachment_inline_text(item, max_bytes=max_attachment_bytes))
        current = '\n'.join(chunks)
        if len(current.encode('utf-8', 'replace')) >= max_total_bytes:
            chunks.append(f'[Remaining attachments omitted after {max_total_bytes} bytes for CLI fallback.]')
            break
    return '\n'.join(chunks).strip()


def _b64(data: bytes) -> str:
    return base64.standard_b64encode(bytes(data or b'')).decode('ascii')


def build_openai_responses_history(history: list[Any], *, include_image_detail: bool = False, pdf_data_prefix: str = EMPTY_STRING) -> list[dict[str, Any]]:
    """Build OpenAI/Azure Responses API input from normalized CutiePy history."""
    response_input: list[dict[str, Any]] = []
    for item in list(history or []):
        if not isinstance(item, dict):
            continue
        role = 'assistant' if str(item.get('role', 'user') or 'user').strip().lower() == 'assistant' else 'user'
        content = item.get('content', EMPTY_STRING)
        if isinstance(content, list):
            parts: list[dict[str, Any]] = []
            for part in list(content or []):
                if isinstance(part, str):
                    if part.strip():
                        parts.append({'type': 'input_text' if role == 'user' else 'output_text', 'text': part})
                    continue
                if not isinstance(part, dict):
                    text = str(part or EMPTY_STRING)
                    if text.strip():
                        parts.append({'type': 'input_text' if role == 'user' else 'output_text', 'text': text})
                    continue
                kind = str(part.get('kind') or part.get('type') or EMPTY_STRING).strip().lower()
                data = part.get('data')
                mime = str(part.get('mime') or EMPTY_STRING).strip() or 'application/octet-stream'
                if kind == 'image' and isinstance(data, (bytes, bytearray, memoryview)):
                    image_part: dict[str, Any] = {'type': 'input_image', 'image_url': f'data:{mime};base64,{_b64(bytes(data))}'}
                    if include_image_detail:
                        image_part['detail'] = 'auto'
                    parts.append(image_part)
                    continue
                if kind == 'pdf' and isinstance(data, (bytes, bytearray, memoryview)):
                    prefix = str(pdf_data_prefix or f'data:{mime or "application/pdf"};base64,')
                    parts.append({'type': 'input_file', 'filename': str(part.get('name') or 'document.pdf'), 'file_data': f'{prefix}{_b64(bytes(data))}'})
                    continue
                text = part.get('text') if kind == 'text' else None
                if text is None:
                    text = str(part) if data is None else f"[Attached {kind or 'file'}: {part.get('name', 'file')}]"
                parts.append({'type': 'input_text' if role == 'user' else 'output_text', 'text': str(text or EMPTY_STRING)})
            response_input.append({'role': role, 'content': parts or [{'type': 'input_text' if role == 'user' else 'output_text', 'text': EMPTY_STRING}]})
            continue
        response_input.append({'role': role, 'content': str(content or EMPTY_STRING)})
    return response_input


def build_gemini_provider_history(history: list[Any]) -> list[dict[str, Any]]:
    gemini_history: list[dict[str, Any]] = []
    for item in list(history or []):
        if not isinstance(item, dict):
            continue
        role = 'model' if str(item.get('role', 'user') or 'user').strip().lower() == 'assistant' else 'user'
        content = item.get('content', EMPTY_STRING)
        if isinstance(content, list):
            parts: list[Any] = []
            for part in list(content or []):
                if isinstance(part, (str, dict)):
                    parts.append(part)
                    continue
                text_part = getattr(part, 'text', None)
                if text_part:
                    parts.append(str(text_part))
            gemini_history.append({'role': role, 'parts': parts or [EMPTY_STRING]})
            continue
        gemini_history.append({'role': role, 'parts': [str(content or EMPTY_STRING)]})
    return gemini_history


def _bytes_for_provider_attachment(item: dict[str, Any]) -> bytes:
    data = item.get('data')
    if isinstance(data, (bytes, bytearray, memoryview)):
        return bytes(data)
    if isinstance(data, str):
        return data.encode('utf-8', 'replace')
    data_b64 = str(item.get('data_b64') or EMPTY_STRING).strip()
    if data_b64:
        try:
            return base64.standard_b64decode(data_b64.encode('ascii'))
        except Exception as error:
            record_model_exception('models.py:attachment-b64-decode', error)
            return b''
    path_text = str(item.get('path') or item.get('file_path') or EMPTY_STRING).strip()
    if path_text:
        try:
            path = Path(path_text)
            if path.exists() and path.is_file():
                return path.read_bytes()
        except Exception as error:
            record_model_exception('models.py:attachment-path-bytes', error)
    return b''


def _claude_content_blocks(content: Any) -> list[dict[str, Any]] | str:
    """Convert CutiePy history content into Anthropic Messages content blocks.

    Anthropic accepts plain string content, but when content is a list every
    element must be an object block.  Passing a raw string as one list item
    while attachments are present causes HTTP 400.
    """
    if not isinstance(content, list):
        return str(content or EMPTY_STRING)
    blocks: list[dict[str, Any]] = []
    for part in list(content or []):
        if isinstance(part, str):
            if part.strip():
                blocks.append({'type': 'text', 'text': part})
            continue
        if not isinstance(part, dict):
            text = str(part or EMPTY_STRING)
            if text.strip():
                blocks.append({'type': 'text', 'text': text})
            continue
        kind = str(part.get('kind') or part.get('type') or AttachmentTypeClassifier.classify(part) or 'file').strip().lower()
        name = str(part.get('name') or part.get('filename') or part.get('path') or 'file').strip() or 'file'
        mime = str(part.get('mime') or part.get('mimeType') or mimetypes.guess_type(name)[0] or 'application/octet-stream').strip()
        if kind == 'image':
            raw = _bytes_for_provider_attachment(part)
            if raw:
                blocks.append({'type': 'image', 'source': {'type': 'base64', 'media_type': mime or 'image/png', 'data': _b64(raw)}})
            else:
                blocks.append({'type': 'text', 'text': f'[Attached image unavailable: {Path(name).name}]'})
            continue
        if kind == 'pdf':
            raw = _bytes_for_provider_attachment(part)
            if raw:
                blocks.append({'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': _b64(raw)}})
            else:
                blocks.append({'type': 'text', 'text': f'[Attached PDF unavailable: {Path(name).name}]'})
            continue
        text = part.get('text')
        if text is None and isinstance(part.get('data'), str):
            text = part.get('data')
        if text is None:
            text = _attachment_inline_text(part)
        blocks.append({'type': 'text', 'text': f'[File: {Path(name).name}]\n\n{str(text or EMPTY_STRING)}'})
    return blocks or [{'type': 'text', 'text': EMPTY_STRING}]


def build_claude_provider_messages(history: list[Any]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for item in list(history or []):
        if not isinstance(item, dict):
            continue
        role = 'assistant' if str(item.get('role', 'user') or 'user').strip().lower() == 'assistant' else 'user'
        messages.append({'role': role, 'content': _claude_content_blocks(item.get('content', EMPTY_STRING))})
    return messages


def responses_tool_to_chat_completion_tool(tool: dict[str, Any]) -> dict[str, Any]:
    source = dict(tool or {})
    if str(source.get('type') or EMPTY_STRING) != 'function':
        return {}
    name = str(source.get('name') or EMPTY_STRING).strip()
    if not name:
        return {}
    function_payload = {
        'name': name,
        'description': str(source.get('description') or EMPTY_STRING),
        'parameters': source.get('parameters') or {'type': 'object', 'properties': {}, 'additionalProperties': False},
    }
    if bool(source.get('strict', False)):
        function_payload['strict'] = True
    return {'type': 'function', 'function': function_payload}


CHAT_COMPLETIONS_RUN_COMMAND_TOOL = responses_tool_to_chat_completion_tool(RUN_COMMAND_TOOL)


def chat_completions_tools() -> list[dict[str, Any]]:
    converted = dict(CHAT_COMPLETIONS_RUN_COMMAND_TOOL or {})
    return [converted] if converted else []


def azure_chat_completions_tools() -> list[dict[str, Any]]:
    return chat_completions_tools()


def chat_message_content_as_text(content: Any) -> str:
    if isinstance(content, str):
        return str(content or EMPTY_STRING)
    if isinstance(content, list):
        chunks: list[str] = []
        for part in list(content or []):
            if isinstance(part, str):
                chunks.append(part)
                continue
            if isinstance(part, dict):
                kind = str(part.get('kind') or part.get('type') or EMPTY_STRING).strip().lower()
                if kind == 'image':
                    chunks.append(f"[Attached image: {part.get('name', 'image')}]")
                elif kind == 'pdf':
                    chunks.append(f"[PDF attachment: {part.get('name', 'document.pdf')}]")
                elif kind == 'text':
                    chunks.append(f"[File: {part.get('name', 'file')}]\n\n{part.get('text', part.get('content', EMPTY_STRING))}")
                else:
                    chunks.append(str(part))
                continue
            chunks.append(str(part))
        return '\n\n'.join(chunk for chunk in chunks if str(chunk or EMPTY_STRING).strip())
    return str(content or EMPTY_STRING)


def build_azure_chat_completions_messages(history: list[Any], prompt: str, *, system_prompt: str = EMPTY_STRING) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    if str(system_prompt or EMPTY_STRING).strip():
        messages.append({'role': 'system', 'content': str(system_prompt or EMPTY_STRING).strip()})
    for item in list(history or []):
        if not isinstance(item, dict):
            continue
        role = 'assistant' if str(item.get('role', 'user') or 'user').strip().lower() == 'assistant' else 'user'
        content = chat_message_content_as_text(item.get('content', EMPTY_STRING))
        if str(content or EMPTY_STRING).strip():
            messages.append({'role': role, 'content': str(content or EMPTY_STRING)})
    prompt_text = str(prompt or EMPTY_STRING).strip()
    if prompt_text:
        if messages and messages[-1].get('role') == 'user' and str(messages[-1].get('content') or EMPTY_STRING).strip() == prompt_text:
            return messages
        messages.append({'role': 'user', 'content': prompt_text})
    return messages


def chat_completion_message(result: Any) -> dict[str, Any]:
    payload = result
    if hasattr(payload, 'model_dump'):
        try:
            payload = payload.model_dump()
        except Exception as error:
            record_model_exception('models.py:chat-completion-message-model-dump', error)
    elif hasattr(payload, 'to_dict'):
        try:
            payload = payload.to_dict()
        except Exception as error:
            record_model_exception('models.py:chat-completion-message-to-dict', error)
    if isinstance(payload, dict):
        choices = payload.get('choices')
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict) and isinstance(first.get('message'), dict):
                return dict(first.get('message') or {})
        if isinstance(payload.get('message'), dict):
            return dict(payload.get('message') or {})
    return {}


def chat_completion_text(result: Any) -> str:
    message = chat_completion_message(result)
    content = message.get('content', EMPTY_STRING)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        pieces: list[str] = []
        for part in content:
            if isinstance(part, dict):
                pieces.append(str(part.get('text', part.get('content', EMPTY_STRING)) or EMPTY_STRING))
            else:
                pieces.append(str(part or EMPTY_STRING))
        return '\n'.join(piece for piece in pieces if piece.strip()).strip()
    return str(content or EMPTY_STRING).strip()


def chat_completion_tool_calls(result: Any) -> list[dict[str, Any]]:
    message = chat_completion_message(result)
    calls = message.get('tool_calls') or []
    return [dict(item) for item in list(calls or []) if isinstance(item, dict)]


def parse_tool_arguments(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return dict(raw_args)
    text = str(raw_args or '{}')
    try:
        parsed = json.loads(text or '{}')
        return dict(parsed) if isinstance(parsed, dict) else {'command': text}
    except Exception as error:
        record_model_exception('models.py:parse-tool-arguments', error)
        return {'command': text}


def build_chat_completions_tool_results(tool_calls: list[dict[str, Any]], *, execute_command: Callable[[str, dict[str, Any]], Any] | None = None, provider_name: str = EMPTY_STRING, model_name: str = EMPTY_STRING, request_id: str = EMPTY_STRING) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    if tool_calls:
        messages.append({'role': 'assistant', 'content': None, 'tool_calls': list(tool_calls or [])})
    for call in list(tool_calls or []):
        function_info = call.get('function') if isinstance(call.get('function'), dict) else {}
        tool_name = str(function_info.get('name') or call.get('name') or EMPTY_STRING)
        tool_call_id = str(call.get('id') or call.get('call_id') or EMPTY_STRING)
        if tool_name != 'run_command':
            output = json.dumps({'error': f'Unsupported tool: {tool_name}'}, ensure_ascii=False)
        else:
            args = parse_tool_arguments(function_info.get('arguments') or call.get('arguments') or '{}')
            command = str(args.get('command') or EMPTY_STRING)
            if callable(execute_command):
                output = execute_command(command, {'provider': provider_name, 'model': model_name, 'request_id': request_id, 'tool_call': call, 'arguments': args})
            else:
                output = json.dumps({'error': 'No execute_command callback was provided for run_command'}, ensure_ascii=False)
        messages.append({'role': 'tool', 'tool_call_id': tool_call_id, 'content': str(output or EMPTY_STRING)})
    return messages


def build_responses_api_tool_results(tool_calls: list[Any], *, execute_command: Callable[[str, dict[str, Any]], Any] | None = None, provider_name: str = EMPTY_STRING, model_name: str = EMPTY_STRING, request_id: str = EMPTY_STRING) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for call in list(tool_calls or []):
        call_id = str(getattr(call, 'call_id', EMPTY_STRING) or getattr(call, 'id', EMPTY_STRING) or EMPTY_STRING)
        tool_name = str(getattr(call, 'name', EMPTY_STRING) or EMPTY_STRING)
        raw_args = getattr(call, 'arguments', '{}')
        if isinstance(call, dict):
            call_id = str(call.get('call_id') or call.get('id') or call_id or EMPTY_STRING)
            tool_name = str(call.get('name') or call.get('function', {}).get('name') if isinstance(call.get('function'), dict) else call.get('name') or tool_name)
            raw_args = call.get('arguments') or (call.get('function', {}).get('arguments') if isinstance(call.get('function'), dict) else raw_args)
        if tool_name != 'run_command':
            output = json.dumps({'error': f'Unsupported tool: {tool_name}'}, ensure_ascii=False)
        else:
            args = parse_tool_arguments(raw_args)
            command = str(args.get('command') or EMPTY_STRING)
            if callable(execute_command):
                output = execute_command(command, {'provider': provider_name, 'model': model_name, 'request_id': request_id, 'tool_call': call, 'arguments': args})
            else:
                output = json.dumps({'error': 'No execute_command callback was provided for run_command'}, ensure_ascii=False)
        results.append({'type': 'function_call_output', 'call_id': call_id, 'output': str(output or EMPTY_STRING)})
    return results


def should_fallback_to_chat_completions(error: object) -> bool:
    lowered = str(error or EMPTY_STRING).lower()
    markers = ('404', 'not found', 'resource not found', 'operationnotsupported', 'operation not supported', 'unsupported', 'responses', '/responses', 'api-version', 'preview feature', 'next-generation', 'bad request', 'invalid request', 'unknown endpoint')
    return any(marker in lowered for marker in markers)


def append_created_files_notice(reply_text: str, pending_files: list[tuple[str, object]] | None = None) -> str:
    file_names = ', '.join(name for name, _data in list(pending_files or []) if name)
    if not file_names:
        return str(reply_text or EMPTY_STRING)
    suffix = f'\n\nFiles created: {file_names}'
    return (str(reply_text or EMPTY_STRING) + suffix) if str(reply_text or EMPTY_STRING) else suffix.strip()


def append_provider_image_notice(reply_text: str, provider_label: str) -> str:
    notice = f'[{provider_label} returned an image output.]'
    return ((str(reply_text or EMPTY_STRING) + '\n\n' + notice) if str(reply_text or EMPTY_STRING) else notice)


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
            except Exception as error:
                record_model_exception('models.py:ProviderModelCatalogCore.log.trace', error)
        try:
            log_path = Path(os.environ.get('CUTIEPY_RUNTIME_LOG_PATH') or os.environ.get('CUTIEPY_DEBUG_LOG_PATH') or (Path(__file__).resolve().parent / 'debug.log'))
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open('a', encoding='utf-8', errors='replace') as handle:
                handle.write(str(message).rstrip('\r\n') + '\n')
        except Exception as log_error:
            record_model_exception('models.py:ModelCore.log.local-log', log_error)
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

    def _call_json_transport(self, url: str, payload: Any, headers: dict[str, str], *, method: str = 'POST', timeout: float = DEFAULT_NETWORK_TIMEOUT, transport: Callable[..., Any] | None = None, description: str = EMPTY_STRING) -> Any:
        if callable(transport):
            return transport(url, payload, headers, method, timeout, description)
        result = http_exchange(url, method=method, headers=headers, payload=payload, timeout=timeout)
        return result.get('json') if result.get('ok') else result

    def _call_bytes_transport(self, url: str, headers: dict[str, str], *, method: str = 'GET', timeout: float = DEFAULT_NETWORK_TIMEOUT, transport: Callable[..., Any] | None = None, description: str = EMPTY_STRING) -> bytes:
        if callable(transport):
            return transport(url, headers, method, timeout, description)
        result = http_bytes_exchange(url, method=method, headers=headers, timeout=timeout)
        if not result.get('ok'):
            raise RuntimeError(f'{description or "provider binary download"} failed status={result.get("status", 0)} error={result.get("error", EMPTY_STRING)}')
        return bytes(result.get('bytes') or b'')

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

    def headers(self, api_key: str | None = None) -> dict[str, str]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}

    def responses_url(self) -> str:
        return 'https://api.openai.com/v1/responses'

    def images_url(self) -> str:
        return 'https://api.openai.com/v1/images/generations'

    def container_file_content_url(self, container_id: str, file_id: str) -> str:
        return f'https://api.openai.com/v1/containers/{urllib.parse.quote(str(container_id or EMPTY_STRING), safe="")}/files/{urllib.parse.quote(str(file_id or EMPTY_STRING), safe="")}/content'

    def buildResponsesRequest(self, model: str, message: str | list[Any], api_key: str | None = None, tools: list[dict[str, Any]] | None = None, previous_response_id: str | None = None, instructions: str | None = None, tool_choice: str | dict[str, Any] | None = None) -> tuple[str, dict[str, str], JsonDict]:
        payload: JsonDict = {'model': str(model or EMPTY_STRING).strip(), 'input': message if isinstance(message, list) else str(message or EMPTY_STRING)}
        if instructions:
            payload['instructions'] = str(instructions or EMPTY_STRING)
        if tools:
            payload['tools'] = list(tools or [])
            if tool_choice is not None:
                payload['tool_choice'] = tool_choice
        if previous_response_id:
            payload['previous_response_id'] = str(previous_response_id or EMPTY_STRING)
        return self.responses_url(), self.headers(api_key), payload

    def chat_completions_url(self) -> str:
        return 'https://api.openai.com/v1/chat/completions'

    def buildChatCompletionsRequest(self, model: str, messages: list[dict[str, Any]], api_key: str | None = None, tools: list[dict[str, Any]] | None = None, tool_choice: str | dict[str, Any] | None = None) -> tuple[str, dict[str, str], JsonDict]:
        payload: JsonDict = {'model': str(model or EMPTY_STRING).strip(), 'messages': list(messages or [])}
        if tools:
            payload['tools'] = list(tools or [])
            payload['tool_choice'] = tool_choice if tool_choice is not None else 'auto'
        return self.chat_completions_url(), self.headers(api_key), payload

    def chatCompletions(self, payload: JsonDict, *, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.chat_completions_url(), payload, self.headers(api_key), timeout=timeout, transport=transport, description='openai chat.completions')

    def responsesCreate(self, payload: JsonDict, *, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.responses_url(), payload, self.headers(api_key), timeout=timeout, transport=transport, description='openai responses.create')

    def imagesGenerate(self, payload: JsonDict, *, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.images_url(), payload, self.headers(api_key), timeout=timeout, transport=transport, description='openai images.generate')

    def containerFileContent(self, container_id: str, file_id: str, *, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 120.0) -> bytes:
        headers = dict(self.headers(api_key))
        headers.pop('Content-Type', None)
        return self._call_bytes_transport(self.container_file_content_url(container_id, file_id), headers, timeout=timeout, transport=transport, description='openai container file download')


class ChatGTPModelCore(OpenAIModelCore):
    """Compatibility spelling for CutiePy's historical ChatGTP name."""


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

    def headers(self) -> dict[str, str]:
        return {'Content-Type': 'application/json'}

    def generate_content_url(self, model: str, api_key: str | None = None) -> str:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        model_id = str(model or EMPTY_STRING).strip()
        return f'https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model_id)}:generateContent?key={urllib.parse.quote(key)}'

    def buildGenerateContentPayload(self, contents: Any, *, system_prompt: str = EMPTY_STRING, tools: Any = None, response_modalities: list[str] | tuple[str, ...] | None = None) -> JsonDict:
        payload: JsonDict = {'contents': contents}
        if tools:
            payload['tools'] = tools
        if system_prompt:
            payload['systemInstruction'] = {'parts': [{'text': str(system_prompt or EMPTY_STRING)}]}
        if response_modalities:
            payload['generationConfig'] = {'responseModalities': list(response_modalities)}
        return payload

    def buildGenerateContentRequest(self, model: str, message: str, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        return self.generate_content_url(model, api_key), self.headers(), {'contents': [{'parts': [{'text': str(message or EMPTY_STRING)}]}]}

    def generateContent(self, model: str, contents: Any, *, api_key: str | None = None, system_prompt: str = EMPTY_STRING, tools: Any = None, response_modalities: list[str] | tuple[str, ...] | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        payload = self.buildGenerateContentPayload(contents, system_prompt=system_prompt, tools=tools, response_modalities=response_modalities)
        return self._call_json_transport(self.generate_content_url(model, api_key), payload, self.headers(), timeout=timeout, transport=transport, description='gemini generateContent')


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

    def headers(self, api_key: str | None = None, beta_headers: list[str] | tuple[str, ...] | None = None) -> dict[str, str]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        headers = {'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}
        betas = [str(item or EMPTY_STRING).strip() for item in list(beta_headers or []) if str(item or EMPTY_STRING).strip()]
        if betas:
            headers['anthropic-beta'] = ','.join(betas)
        return headers

    def messages_url(self) -> str:
        return 'https://api.anthropic.com/v1/messages'

    def file_metadata_url(self, file_id: str) -> str:
        return 'https://api.anthropic.com/v1/files/' + urllib.parse.quote(str(file_id or EMPTY_STRING), safe='')

    def file_content_url(self, file_id: str) -> str:
        return self.file_metadata_url(file_id) + '/content'

    def buildMessagesPayload(self, model: str, messages: Any, *, system_prompt: str = EMPTY_STRING, tools: Any = None, max_tokens: int = 1024) -> JsonDict:
        payload: JsonDict = {'model': str(model or EMPTY_STRING).strip(), 'max_tokens': int(max_tokens or 1024), 'messages': messages}
        if system_prompt:
            payload['system'] = str(system_prompt or EMPTY_STRING)
        if tools:
            payload['tools'] = tools
        return payload

    def buildMessagesRequest(self, model: str, message: str, api_key: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        return self.messages_url(), self.headers(api_key), {'model': str(model or EMPTY_STRING).strip(), 'max_tokens': 1024, 'messages': [{'role': 'user', 'content': str(message or EMPTY_STRING)}]}

    def messagesCreate(self, payload: JsonDict, *, api_key: str | None = None, beta_headers: list[str] | tuple[str, ...] | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.messages_url(), payload, self.headers(api_key, beta_headers=beta_headers), timeout=timeout, transport=transport, description='anthropic messages.create')

    def fileMetadata(self, file_id: str, *, api_key: str | None = None, beta_headers: list[str] | tuple[str, ...] | None = None, transport: Callable[..., Any] | None = None, timeout: float = 120.0) -> Any:
        return self._call_json_transport(self.file_metadata_url(file_id), None, self.headers(api_key, beta_headers=beta_headers), method='GET', timeout=timeout, transport=transport, description='anthropic file metadata')


class AzureOpenAIModelCore(ModelCore):
    provider_key = 'copilot'
    display_name = 'Microsoft Azure OpenAI'

    def endpoint(self) -> str:
        return self.api_base(self.get('azure_openai_endpoint', 'azure_endpoint', 'AZURE_OPENAI_ENDPOINT')).rstrip('/')

    def endpoint_from_account_name(self) -> str:
        name = self.get('azure_account_name', 'azure_openai_account_name', 'account_name', 'AZURE_ACCOUNT_NAME', 'AZURE_OPENAI_ACCOUNT_NAME')
        clean = ''.join(ch for ch in str(name or EMPTY_STRING).strip() if ch.isalnum() or ch == '-')
        return f'https://{clean}.openai.azure.com' if clean else EMPTY_STRING

    def api_key(self) -> str:
        return self.get('azure_openai_key1', 'azure_openai_key', 'azure_api_key', 'AZURE_OPENAI_API_KEY')

    def account_name_from_endpoint(self, endpoint: str | None = None) -> str:
        text = str(endpoint or self.endpoint() or EMPTY_STRING).strip()
        try:
            parsed = urllib.parse.urlparse(text)
            host = str(parsed.netloc or parsed.path or EMPTY_STRING).split(':', 1)[0]
            if host and '.' in host:
                return host.split('.', 1)[0]
        except Exception as error:
            record_model_exception('models.py:azure-account-from-endpoint', error)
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
                token = str(payload.get('access_token') or EMPTY_STRING).strip()
                if token:
                    self.values['azure_access_token'] = token
                return token
        except Exception as error:
            self.log(f'[WARN:azure] Service-principal token request failed: {type(error).__name__}: {error}')
            return EMPTY_STRING

    def cli_access_token(self) -> str:
        az = shutil.which('az')
        if not az:
            return EMPTY_STRING
        try:
            completed = subprocess.run([az, 'account', 'get-access-token', '--resource', 'https://management.azure.com/', '--output', 'json'], text=True, capture_output=True, timeout=30, check=False)  # lifecycle-bypass-ok: optional Azure CLI probe has fixed 30s timeout and only runs inside provider/catalog phase.  # phase-ownership-ok
            if completed.returncode == 0 and completed.stdout.strip():
                return str(json.loads(completed.stdout).get('accessToken') or EMPTY_STRING).strip()
        except Exception as error:
            record_model_exception('models.py:azure-cli-access-token', error)
            return EMPTY_STRING
        return EMPTY_STRING

    def management_access_token(self) -> str:
        cfg = self.management_config()
        return str(cfg.get('access_token') or EMPTY_STRING).strip() or self.service_principal_access_token() or self.cli_access_token()

    def data_plane_deployment_discovery_urls(self, endpoint: str | None = None) -> list[str]:
        base = self.api_base(endpoint)
        if not base:
            return []
        return [
            f'{base}/openai/deployments?api-version=2023-03-15-preview',
            f'{base}/openai/deployments?api-version=2024-10-21',
            f'{base}/openai/models?api-version=2024-10-21',
            f'{base}/openai/v1/models',
        ]

    def discoverDeploymentRows(self) -> Rows:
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
        rows = azure_deployment_rows_from_payload(result.get('json'), source='azure-management:/deployments')
        if not rows and result.get('content'):
            self.log(f'[WARN:azure] Azure management deployment list returned no rows: {str(result.get("content") or EMPTY_STRING)[:500]}')
        return rows

    def discoverDeployments(self) -> Rows:
        rows = self.discoverDeploymentRows()
        if rows:
            return dedupe_rows('copilot', rows, source='azure-management:/deployments')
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


    def availableModels(self, *, token: str | None = None) -> Rows:
        """List base model families available to an Azure OpenAI account via ARM."""
        cfg = self.management_config()
        bearer = str(token or cfg.get('access_token') or EMPTY_STRING).strip() or self.management_access_token()
        missing = [key for key in ('subscription_id', 'resource_group', 'account_name') if not cfg.get(key)]
        if missing or not bearer:
            if missing:
                self.log(f'[TRACE:azure] available model list skipped; missing {", ".join(missing)}')
            return []
        url = (
            'https://management.azure.com/subscriptions/' + urllib.parse.quote(cfg['subscription_id'], safe='') +
            '/resourceGroups/' + urllib.parse.quote(cfg['resource_group'], safe='') +
            '/providers/Microsoft.CognitiveServices/accounts/' + urllib.parse.quote(cfg['account_name'], safe='') +
            '/models?api-version=2024-10-01'
        )
        result = http_exchange(url, headers={'Authorization': f'Bearer {bearer}', 'Content-Type': 'application/json'}, timeout=DEFAULT_NETWORK_TIMEOUT)
        data = result.get('json')
        values = data.get('value', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(values or []):
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or EMPTY_STRING).strip()
            fmt = str(item.get('format') or EMPTY_STRING).strip()
            version = str(item.get('version') or EMPTY_STRING).strip()
            if name:
                rows.append({'name': name, 'model': name, 'format': fmt, 'version': version, 'source': 'azure-management:/models'})
        if not rows and result.get('content'):
            self.log(f'[WARN:azure] Azure management model list returned no rows: {str(result.get("content") or EMPTY_STRING)[:500]}')
        return rows

    def createDeployment(self, deployment_name: str, model_name: str, model_version: str, *, capacity: int = 1, token: str | None = None) -> bool:
        """Create/update an Azure OpenAI deployment via ARM PUT."""
        cfg = self.management_config()
        bearer = str(token or cfg.get('access_token') or EMPTY_STRING).strip() or self.management_access_token()
        if not (cfg.get('subscription_id') and cfg.get('resource_group') and cfg.get('account_name') and bearer):
            self.log('[WARN:azure] create deployment skipped; management scope/token is incomplete.')
            return False
        deployment = str(deployment_name or EMPTY_STRING).strip()
        model = str(model_name or EMPTY_STRING).strip()
        version = str(model_version or EMPTY_STRING).strip()
        if not (deployment and model and version):
            self.log('[WARN:azure] create deployment skipped; deployment/model/version is incomplete.')
            return False
        url = (
            'https://management.azure.com/subscriptions/' + urllib.parse.quote(cfg['subscription_id'], safe='') +
            '/resourceGroups/' + urllib.parse.quote(cfg['resource_group'], safe='') +
            '/providers/Microsoft.CognitiveServices/accounts/' + urllib.parse.quote(cfg['account_name'], safe='') +
            '/deployments/' + urllib.parse.quote(deployment, safe='') +
            '?api-version=2024-10-01'
        )
        body = {
            'sku': {'name': 'Standard', 'capacity': int(capacity or 1)},
            'properties': {'model': {'format': 'OpenAI', 'name': model, 'version': version}},
        }
        result = http_exchange(url, method='PUT', headers={'Authorization': f'Bearer {bearer}', 'Content-Type': 'application/json'}, payload=body, timeout=60.0)
        ok = bool(result.get('ok')) and 200 <= int(result.get('status', 0) or 0) < 300
        if not ok:
            self.log(f'[WARN:azure] create deployment failed status={result.get("status")} error={result.get("error") or str(result.get("content") or EMPTY_STRING)[:500]}')
        return ok


    def discoverModels(self) -> Rows:
        return self.discoverDeployments()

    def api_base(self, endpoint: str | None = None) -> str:
        base = str(endpoint or EMPTY_STRING).strip().strip('\"\'').rstrip('/')
        if not base:
            account_base = self.endpoint_from_account_name()
            return account_base.rstrip('/') if account_base else EMPTY_STRING
        compact = base.strip().lower().rstrip('/')
        if compact in {'http:', 'https:', 'http://http', 'http://https', 'https://http', 'https://https', 'https://https:'}:
            account_base = self.endpoint_from_account_name()
            if account_base:
                self.log(f'[WARN:azure] repaired invalid endpoint {base!r} from Azure account name.')
                return account_base.rstrip('/')
            self.log(f'[WARN:azure] invalid endpoint value with no account-name fallback: {base!r}')
            return EMPTY_STRING
        if base.startswith('//'):
            base = 'https:' + base
        elif '://' not in base:
            base = 'https://' + base
        parsed = urllib.parse.urlparse(base)
        host = str(parsed.netloc or parsed.path or EMPTY_STRING).split(':', 1)[0].strip().lower()
        if not parsed.scheme or not parsed.netloc or host in {'http', 'https'} or '.' not in host:
            account_base = self.endpoint_from_account_name()
            if account_base:
                self.log(f'[WARN:azure] repaired malformed endpoint {base!r} from Azure account name.')
                return account_base.rstrip('/')
            self.log(f'[WARN:azure] invalid endpoint, no usable Azure host: {base!r}')
            return EMPTY_STRING
        lower = base.lower()
        for suffix in ('/openai/v1/responses', '/openai/v1/chat/completions', '/openai/v1/videos', '/openai/v1', '/openai', '/models/chat/completions', '/models'):
            if lower.endswith(suffix):
                return base[: -len(suffix)].rstrip('/')
        return base

    def v1_base_url(self, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base.rstrip('/') + '/openai/v1'

    def videos_url(self, endpoint: str | None = None) -> str:
        base = self.v1_base_url(endpoint)
        if not base:
            return EMPTY_STRING
        return base + '/videos?api-version=preview'

    def video_status_url(self, video_id: str, endpoint: str | None = None) -> str:
        base = self.v1_base_url(endpoint)
        if not base:
            return EMPTY_STRING
        return base + '/videos/' + urllib.parse.quote(str(video_id or EMPTY_STRING), safe='') + '?api-version=preview'

    def video_content_urls(self, video_id: str, endpoint: str | None = None) -> list[str]:
        base = self.v1_base_url(endpoint)
        if not base:
            return []
        safe_id = urllib.parse.quote(str(video_id or EMPTY_STRING), safe='')
        return [
            base + '/videos/' + safe_id + '/content?variant=video&api-version=preview',
            base + '/videos/' + safe_id + '/content/video?api-version=preview',
        ]

    def legacy_video_generation_jobs_url(self, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base.rstrip('/') + '/openai/v1/video/generations/jobs?api-version=preview'

    def legacy_video_generation_job_status_url(self, job_id: str, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base.rstrip('/') + '/openai/v1/video/generations/jobs/' + urllib.parse.quote(str(job_id or EMPTY_STRING), safe='') + '?api-version=preview'

    def legacy_video_generation_content_url(self, generation_id: str, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base.rstrip('/') + '/openai/v1/video/generations/' + urllib.parse.quote(str(generation_id or EMPTY_STRING), safe='') + '/content/video?api-version=preview'

    def is_foundry_models_endpoint(self, endpoint: str | None = None) -> bool:
        """Return True for Microsoft Foundry model-inference endpoints.

        Azure currently exposes two related but different chat routes:
        * Azure OpenAI resources: /openai/deployments/<deployment>/chat/completions
        * Foundry model endpoints: /models/chat/completions

        CutiePy users may paste either endpoint from the portal.  The build-tested
        start.py --chat path should therefore choose the URL shape from the
        host instead of silently posting Foundry traffic to the OpenAI route.
        """
        text = str(endpoint or self.endpoint() or EMPTY_STRING).strip().lower()
        try:
            parsed = urllib.parse.urlparse(text)
            host = str(parsed.netloc or parsed.path or EMPTY_STRING).split(':', 1)[0].lower()
            path = str(parsed.path or EMPTY_STRING).lower()
            if host.endswith('.services.ai.azure.com') or host.endswith('.models.ai.azure.com'):
                return True
            return '/models/chat/completions' in path or path.endswith('/models')
        except Exception as error:
            record_model_exception('models.py:azure-foundry-endpoint-detect', error)
            return 'services.ai.azure.com' in text or '/models/chat/completions' in text

    def headers(self, api_key: str | None = None) -> dict[str, str]:
        key = str(api_key or self.api_key() or EMPTY_STRING).strip()
        return {'api-key': key, 'Content-Type': 'application/json'}

    def responses_url(self, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base + '/openai/v1/responses'

    def chat_completions_url(self, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        if self.is_foundry_models_endpoint(endpoint):
            return base + '/models/chat/completions?api-version=2024-05-01-preview'
        return base + '/openai/v1/chat/completions'

    def legacy_chat_completions_url(self, deployment: str, endpoint: str | None = None, api_version: str = '2024-10-21') -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        if self.is_foundry_models_endpoint(endpoint):
            return base + '/models/chat/completions?api-version=2024-05-01-preview'
        deployment_name = urllib.parse.quote(str(deployment or EMPTY_STRING).strip(), safe='')
        version = urllib.parse.quote(str(api_version or '2024-10-21').strip(), safe='')
        return f'{base}/openai/deployments/{deployment_name}/chat/completions?api-version={version}'

    def buildLegacyChatCompletionsRequest(self, deployment: str, messages: list[dict[str, Any]], endpoint: str | None = None, api_key: str | None = None, tools: list[dict[str, Any]] | None = None, tool_choice: str | dict[str, Any] | None = None) -> tuple[str, dict[str, str], JsonDict]:
        payload: JsonDict = {'messages': list(messages or [])}
        # Azure's legacy deployment route uses the deployment in the URL. Keeping
        # model here is harmless for v1-compatible gateways and useful in traces.
        if str(deployment or EMPTY_STRING).strip():
            payload['model'] = str(deployment or EMPTY_STRING).strip()
        if tools:
            payload['tools'] = list(tools or [])
            payload['tool_choice'] = tool_choice if tool_choice is not None else 'auto'
        return self.legacy_chat_completions_url(deployment, endpoint), self.headers(api_key), payload

    def buildV1ChatCompletionsRequest(self, deployment: str, messages: list[dict[str, Any]], endpoint: str | None = None, api_key: str | None = None, tools: list[dict[str, Any]] | None = None, tool_choice: str | dict[str, Any] | None = None) -> tuple[str, dict[str, str], JsonDict]:
        payload: JsonDict = {'model': str(deployment or EMPTY_STRING).strip(), 'messages': list(messages or [])}
        if tools:
            payload['tools'] = list(tools or [])
            payload['tool_choice'] = tool_choice if tool_choice is not None else 'auto'
        return self.chat_completions_url(endpoint), self.headers(api_key), payload

    def legacyChatCompletions(self, deployment: str, payload: JsonDict, *, endpoint: str | None = None, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.legacy_chat_completions_url(deployment, endpoint), payload, self.headers(api_key), timeout=timeout, transport=transport, description='azure openai legacy chat.completions')

    def container_file_content_url(self, container_id: str, file_id: str, endpoint: str | None = None) -> str:
        base = self.api_base(endpoint)
        if not base:
            return EMPTY_STRING
        return base + '/openai/v1/containers/' + urllib.parse.quote(str(container_id or EMPTY_STRING), safe='') + '/files/' + urllib.parse.quote(str(file_id or EMPTY_STRING), safe='') + '/content'

    def buildResponsesRequest(self, deployment: str, message: str | list[Any], endpoint: str | None = None, api_key: str | None = None, tools: list[dict[str, Any]] | None = None, previous_response_id: str | None = None, instructions: str | None = None, tool_choice: str | dict[str, Any] | None = None) -> tuple[str, dict[str, str], JsonDict]:
        payload: JsonDict = {'model': str(deployment or EMPTY_STRING).strip(), 'input': message if isinstance(message, list) else str(message or EMPTY_STRING)}
        if instructions:
            payload['instructions'] = str(instructions or EMPTY_STRING)
        if tools:
            payload['tools'] = list(tools or [])
            if tool_choice is not None:
                payload['tool_choice'] = tool_choice
        if previous_response_id:
            payload['previous_response_id'] = str(previous_response_id or EMPTY_STRING)
        return self.responses_url(endpoint), self.headers(api_key), payload

    def responsesCreate(self, payload: JsonDict, *, endpoint: str | None = None, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.responses_url(endpoint), payload, self.headers(api_key), timeout=timeout, transport=transport, description='azure openai responses.create')

    def chatCompletions(self, payload: JsonDict, *, endpoint: str | None = None, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 240.0) -> Any:
        return self._call_json_transport(self.chat_completions_url(endpoint), payload, self.headers(api_key), timeout=timeout, transport=transport, description='azure openai chat.completions')

    def containerFileContent(self, container_id: str, file_id: str, *, endpoint: str | None = None, api_key: str | None = None, transport: Callable[..., Any] | None = None, timeout: float = 120.0) -> bytes:
        headers = dict(self.headers(api_key))
        headers.pop('Content-Type', None)
        return self._call_bytes_transport(self.container_file_content_url(container_id, file_id, endpoint), headers, timeout=timeout, transport=transport, description='azure openai container file download')


class CopilotModelCore(AzureOpenAIModelCore):
    provider_key = 'copilot'
    display_name = 'Copilot / Azure OpenAI'


class OllamaRuntime:
    """Qt-free local Ollama runtime manager shared by start.py and cutiepy.py."""
    DEFAULT_HOST = 'http://127.0.0.1:11434'
    DEFAULT_PORTS = (11434,)
    COMMON_HOSTS = (
        'http://127.0.0.1:11434',
        'http://localhost:11434',
    )

    def __init__(self, values: dict[str, Any] | None = None, *, trace: Callable[[str], None] | None = None):
        self.values = values if isinstance(values, dict) else {}
        self.trace = trace
        self.lastError = EMPTY_STRING
        self.lastVersion = EMPTY_STRING
        self.lastHost = EMPTY_STRING
        self.lastModels: Rows = []
        self.lastProcessId = 0

    def log(self, message: str) -> None:
        if callable(self.trace):
            try:
                self.trace(str(message))
                return
            except Exception as error:
                record_model_exception('models.py:ProviderModelCatalogCore.log.trace', error)
        print(str(message), file=sys.stderr, flush=True)

    @classmethod
    def normalizeHost(cls, host: str | None) -> str:
        text = str(host or EMPTY_STRING).strip().strip('\"')
        if not text:
            return cls.DEFAULT_HOST
        lower = text.lower()
        if lower in {'http', 'https', 'http:', 'https:', 'http://', 'https://'}:
            return cls.DEFAULT_HOST
        if not lower.startswith(('http://', 'https://')):
            text = 'http://' + text
        try:
            parsed = urllib.parse.urlparse(text)
            hostname = str(parsed.hostname or EMPTY_STRING).strip().lower()
            if not hostname or hostname in {'http', 'https'}:
                return cls.DEFAULT_HOST
        except Exception as error:
            record_model_exception('models.py:ollama-normalize-host', error)
            return cls.DEFAULT_HOST
        return text.rstrip('/')

    def configuredHost(self) -> str:
        return self.normalizeHost(
            self.values.get('ollama_host')
            or self.values.get('ollama_base_url')
            or os.environ.get('OLLAMA_HOST')
            or os.environ.get('OLLAMA_BASE_URL')
            or self.DEFAULT_HOST
        )

    def candidateHosts(self) -> list[str]:
        raw: list[str] = [
            str(self.values.get('ollama_host') or EMPTY_STRING),
            str(self.values.get('ollama_base_url') or EMPTY_STRING),
            str(os.environ.get('OLLAMA_HOST', EMPTY_STRING) or EMPTY_STRING),
            str(os.environ.get('OLLAMA_BASE_URL', EMPTY_STRING) or EMPTY_STRING),
            *self.COMMON_HOSTS,
        ]
        for port in self.DEFAULT_PORTS:
            raw.append(f'http://127.0.0.1:{port}')
            raw.append(f'http://localhost:{port}')
        out: list[str] = []
        for item in raw:
            host = self.normalizeHost(item)
            if host and host not in out:
                out.append(host)
        return out

    def _getJson(self, host: str, endpoint: str, *, timeout: float = 3.0) -> JsonDict:
        normalized = self.normalizeHost(host)
        suffix = '/' + str(endpoint or EMPTY_STRING).lstrip('/')
        return http_exchange(normalized + suffix, headers={'Content-Type': 'application/json'}, timeout=timeout)

    def probeHost(self, host: str, *, timeout: float = 2.0) -> tuple[bool, JsonDict]:
        normalized = self.normalizeHost(host)
        try:
            result = self._getJson(normalized, '/api/tags', timeout=timeout)
            ok = bool(result.get('ok')) and isinstance(result.get('json'), dict)
            if not ok:
                version_result = self._getJson(normalized, '/api/version', timeout=timeout)
                if bool(version_result.get('ok')):
                    result = version_result
                    ok = True
            if ok:
                self.lastHost = normalized
                self.log(f'[TRACE:ollama] probe ok host={normalized}')
                return True, result
            message = str(result.get('error') or result.get('content') or EMPTY_STRING).strip()
            if message:
                self.lastError = message
            self.log(f'[TRACE:ollama] probe failed host={normalized} status={result.get("status")} error={message[:240]}')
            return False, result
        except Exception as error:
            self.lastError = f'{type(error).__name__}: {error}'
            self.log(f'[WARN:ollama] probe exception host={normalized}: {self.lastError}')
            return False, {'ok': False, 'status': 0, 'json': None, 'error': self.lastError}

    def ping(self, host: str | None = None, *, timeout: float = 2.0) -> bool:
        ok, _result = self.probeHost(host or self.configuredHost(), timeout=timeout)
        return ok

    def discoverHost(self) -> str:
        for host in self.candidateHosts():
            ok, _result = self.probeHost(host, timeout=2.0)
            if ok:
                normalized = self.normalizeHost(host)
                self.values['ollama_host'] = normalized
                self.lastHost = normalized
                return normalized
        return EMPTY_STRING

    def discoverURLandPort(self) -> str:
        return self.ensureRunning(startIfNeeded=True)

    def executableCandidates(self) -> list[str]:
        env_candidate = str(os.environ.get('OLLAMA_EXE', os.environ.get('OLLAMA_PATH', EMPTY_STRING)) or EMPTY_STRING).strip()
        config_candidate = str(
            self.values.get('ollama_executable')
            or self.values.get('ollama_exe')
            or self.values.get('ollama_path')
            or EMPTY_STRING
        ).strip()
        candidates: list[str] = []
        if config_candidate:
            candidates.append(config_candidate)
        if env_candidate:
            candidates.append(env_candidate)
        found = shutil.which('ollama')
        if found:
            candidates.append(found)
        if os.name == 'nt':
            local = os.environ.get('LOCALAPPDATA', EMPTY_STRING)
            program_files = os.environ.get('ProgramFiles', EMPTY_STRING)
            program_files_x86 = os.environ.get('ProgramFiles(x86)', EMPTY_STRING)
            for base in (local, program_files, program_files_x86):
                if base:
                    candidates.extend([
                        str(Path(base) / 'Programs' / 'Ollama' / 'ollama.exe'),
                        str(Path(base) / 'Programs' / 'Ollama' / 'Ollama.exe'),
                        str(Path(base) / 'Ollama' / 'ollama.exe'),
                        str(Path(base) / 'Ollama' / 'Ollama.exe'),
                    ])
        out: list[str] = []
        for candidate in candidates:
            text = str(candidate or EMPTY_STRING).strip().strip('"')
            if text and text not in out and (Path(text).exists() or shutil.which(text)):
                out.append(text)
        return out

    def executable(self) -> str:
        candidates = self.executableCandidates()
        return candidates[0] if candidates else EMPTY_STRING

    def startServer(self, host: str = EMPTY_STRING) -> bool:
        exe_candidates = self.executableCandidates()
        if not exe_candidates:
            self.log('[WARN:ollama] Ollama executable was not found on PATH or common install locations. Install Ollama or set OLLAMA_EXE.')
            return False
        exe = exe_candidates[0]
        normalized = self.normalizeHost(host or self.values.get('ollama_host') or self.DEFAULT_HOST)
        env = dict(os.environ)
        env.setdefault('OLLAMA_HOST', urllib.parse.urlparse(normalized).netloc or '127.0.0.1:11434')
        try:
            kwargs: dict[str, Any] = {
                'stdout': subprocess.DEVNULL,
                'stderr': subprocess.DEVNULL,
                'stdin': subprocess.DEVNULL,
                'env': env,
            }
            if os.name == 'nt':
                kwargs['creationflags'] = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
            else:
                kwargs['start_new_session'] = True
            proc = subprocess.Popen([exe, 'serve'], **kwargs)  # lifecycle-bypass-ok: Ollama daemon is launched from start.py parent-bootstrap-start-ollama phase with timeout/probe ownership.  # phase-ownership-ok
            self.lastProcessId = int(getattr(proc, 'pid', 0) or 0)
            self.log(f'[TRACE:ollama] launched ollama serve pid={self.lastProcessId} exe={exe} host={normalized}')
            return True
        except Exception as error:
            record_model_exception('models.py:ollama-start-server', error)
            self.lastError = f'{type(error).__name__}: {error}'
            self.log(f'[WARN:ollama] Failed to launch ollama serve: {self.lastError}')
            return False

    def start(self, *, waitSeconds: float = 15.0) -> str:
        host = self.discoverHost() or self.configuredHost()
        if self.ping(host):
            return self.normalizeHost(host)
        if not self.startServer(host):
            return self.normalizeHost(host)
        deadline = time.time() + float(waitSeconds or 15.0)
        while time.time() < deadline:
            host = self.discoverHost() or host
            if host and self.ping(host):
                return self.normalizeHost(host)
            time.sleep(0.5)
        return self.normalizeHost(host)

    def ensureRunning(self, *, startIfNeeded: bool = True, waitSeconds: float = 15.0) -> str:
        host = self.discoverHost()
        if host:
            return self.normalizeHost(host)
        configured = self.configuredHost()
        if self.ping(configured):
            return self.normalizeHost(configured)
        if startIfNeeded:
            return self.start(waitSeconds=waitSeconds)
        return self.normalizeHost(configured)

    def version(self, *, startIfNeeded: bool = True) -> str:
        host = self.ensureRunning(startIfNeeded=startIfNeeded)
        result = self._getJson(host, '/api/version', timeout=5.0)
        data = result.get('json')
        version = str(data.get('version') or EMPTY_STRING).strip() if isinstance(data, dict) else EMPTY_STRING
        self.lastVersion = version
        return version

    def listModels(self, *, startIfNeeded: bool = True) -> Rows:
        host = self.ensureRunning(startIfNeeded=startIfNeeded)
        result = self._getJson(host, '/api/tags', timeout=10.0)
        data = result.get('json')
        items = data.get('models', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(items or []):
            if isinstance(item, dict):
                name = str(item.get('name') or item.get('model') or EMPTY_STRING).strip()
                if name:
                    rows.append({'display_name': name, 'api_string': name, 'source': 'ollama:/api/tags'})
        self.lastModels = dedupe_rows('ollama', rows, source='ollama:/api/tags')
        return list(self.lastModels)

    def getInstalledModels(self, *, startIfNeeded: bool = True) -> Rows:
        return self.listModels(startIfNeeded=startIfNeeded)

    def getInstalledModel(self, index: int = 0, *, startIfNeeded: bool = True) -> str:
        rows = self.listModels(startIfNeeded=startIfNeeded)
        if not rows:
            return EMPTY_STRING
        safe_index = max(0, min(int(index or 0), len(rows) - 1))
        return str(rows[safe_index].get('api_string') or EMPTY_STRING)

    def discover(self) -> dict[str, Any]:
        host = self.ensureRunning(startIfNeeded=True)
        rows = self.listModels(startIfNeeded=False)
        return {'provider': 'ollama', 'host': host, 'version': self.version(startIfNeeded=False), 'models': rows, 'model_count': len(rows)}


class OllamaModelCore(ModelCore):
    provider_key = 'ollama'
    display_name = 'Ollama'

    def runtime(self) -> OllamaRuntime:
        return OllamaRuntime(self.values, trace=self.trace)

    def discoverModels(self) -> Rows:
        return self.runtime().listModels(startIfNeeded=True)

    def discoverURLandPort(self) -> str:
        return self.runtime().discoverURLandPort()

    def start(self) -> str:
        return self.runtime().start()

    def version(self) -> str:
        return self.runtime().version()

    def getInstalledModels(self, forceRefresh: bool = False) -> list[str]:
        return [str(row.get('api_string') or EMPTY_STRING) for row in self.runtime().listModels(startIfNeeded=True)]

    def getInstalledModel(self, index: int = 0) -> str:
        return self.runtime().getInstalledModel(index, startIfNeeded=True)

    def headers(self) -> dict[str, str]:
        headers = {'Content-Type': 'application/json'}
        api_key = str(os.environ.get('OLLAMA_API_KEY', EMPTY_STRING) or EMPTY_STRING).strip()
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'
        return headers

    def buildGenerateRequest(self, model: str, message: str, host: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        target = OllamaRuntime.normalizeHost(host or self.runtime().ensureRunning(startIfNeeded=True))
        return target + '/api/generate', self.headers(), {'model': str(model or EMPTY_STRING).strip(), 'prompt': str(message or EMPTY_STRING), 'stream': False}

    def buildChatPayload(self, model: str, messages: list[Any], *, allow_tools: bool = False, tools: Any = None) -> JsonDict:
        payload: JsonDict = {'model': str(model or EMPTY_STRING).strip(), 'messages': messages, 'stream': False}
        if allow_tools:
            payload['tools'] = tools if tools is not None else [{'type': 'function', 'function': {'name': 'run_command'}}]
        return payload

    def chatOnce(self, model: str, messages: list[Any], *, host: str | None = None, allow_tools: bool = False, tools: Any = None, transport: Callable[..., Any] | None = None, timeout: float = 180.0) -> Any:
        target = OllamaRuntime.normalizeHost(host or self.runtime().ensureRunning(startIfNeeded=True))
        payload = self.buildChatPayload(model, messages, allow_tools=allow_tools, tools=tools)
        return self._call_json_transport(target + '/api/chat', payload, self.headers(), timeout=timeout, transport=transport, description='ollama api/chat')

    @staticmethod
    def contentToOpenAiCompat(content: Any, *, role: str = 'user', encode_image: Callable[[bytes], str] | None = None) -> Any:
        return ollama_content_to_openai_compat(content, role=role, encode_image=encode_image)

    @staticmethod
    def messagesRequireOpenAiCompat(messages: list[Any]) -> bool:
        return ollama_messages_require_openai_compat(messages)

    @staticmethod
    def modelLikelySupportsTools(model_name: str) -> bool:
        return ollama_model_likely_supports_tools(model_name)

    @staticmethod
    def promptLikelyNeedsTools(prompt: str) -> bool:
        return ollama_prompt_likely_needs_tools(prompt)


class ProviderModelCatalogCore:
    """Shared provider model/deployment catalog used by start.py and cutiepy.py."""

    FALLBACKS: dict[str, Rows] = {
        'gpt': [
            {'display_name': 'GPT-5.5', 'api_string': 'gpt-5.5', 'is_default': True, 'source': 'official-fallback'},
            {'display_name': 'GPT-5.5 pro', 'api_string': 'gpt-5.5-pro', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'GPT-5.4', 'api_string': 'gpt-5.4', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'GPT-5.2', 'api_string': 'gpt-5.2', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'GPT-4.1', 'api_string': 'gpt-4.1', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'OpenAI/ChatGPT discover latest models', 'api_string': 'discover-openai-models', 'is_default': False, 'source': 'prompt'},
            {'display_name': 'OpenAI exact model id', 'api_string': 'enter-openai-model', 'is_default': False, 'source': 'prompt'},
        ],
        'copilot': [
            {'display_name': 'Azure: discover/select deployment', 'api_string': 'enter-azure-deployment', 'is_default': True, 'source': 'prompt'},
        ],
        'gemini': [
            {'display_name': 'Gemini 3 Pro Preview', 'api_string': 'gemini-3-pro-preview', 'is_default': True, 'source': 'official-fallback'},
            {'display_name': 'Gemini 2.5 Pro', 'api_string': 'gemini-2.5-pro', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'Gemini 2.5 Flash', 'api_string': 'gemini-2.5-flash', 'is_default': False, 'source': 'official-fallback'},
            {'display_name': 'Gemini discover latest models', 'api_string': 'discover-gemini-models', 'is_default': False, 'source': 'prompt'},
            {'display_name': 'Gemini exact model id', 'api_string': 'enter-gemini-model', 'is_default': False, 'source': 'prompt'},
        ],
        'claude': [
            {'display_name': 'Claude discover latest models', 'api_string': 'discover-claude-models', 'is_default': True, 'source': 'prompt'},
            {'display_name': 'Claude exact model id', 'api_string': 'enter-claude-model', 'is_default': False, 'source': 'prompt'},
        ],
        'ollama': [
            {'display_name': 'Ollama discover installed models', 'api_string': 'discover-ollama-models', 'is_default': True, 'source': 'prompt'},
            {'display_name': 'Ollama exact installed model id', 'api_string': 'enter-ollama-model', 'is_default': False, 'source': 'prompt'},
            {'display_name': 'gpt-oss:20b', 'api_string': 'gpt-oss:20b', 'is_default': False, 'source': 'fallback'},
        ],
    }

    PROVIDER_CLASSES = {
        'gpt': OpenAIModelCore,
        'copilot': AzureOpenAIModelCore,
        'gemini': GeminiModelCore,
        'claude': ClaudeModelCore,
        'ollama': OllamaModelCore,
    }

    def __init__(
        self,
        values: dict[str, Any] | None = None,
        *,
        trace: Callable[[str], None] | None = None,
        cache_path: str | Path | None = None,
        cache_version: int = MODEL_CATALOG_CACHE_VERSION,
    ):
        self.values = values if isinstance(values, dict) else {}
        self.trace = trace
        self.errors: list[str] = []
        self.cache_path = Path(cache_path) if cache_path else DEFAULT_MODEL_CATALOG_CACHE_PATH
        self.cache_version = int(cache_version or MODEL_CATALOG_CACHE_VERSION)

    def log(self, message: str) -> None:
        if callable(self.trace):
            try:
                self.trace(str(message))
                return
            except Exception as error:
                record_model_exception('models.py:ProviderModelCatalogCore.log.trace', error)
        print(str(message), file=sys.stderr, flush=True)

    @staticmethod
    def _dedupe(provider: str, rows: Rows, *, source: str) -> Rows:
        return dedupe_rows(provider, rows, source=source)

    def fallbackRows(self, provider: str) -> Rows:
        return self._dedupe(provider, [dict(row) for row in self.FALLBACKS.get(normalize_provider_key(provider), [])], source='fallback')

    def readCache(self) -> dict[str, Rows]:
        try:
            if not self.cache_path.exists():
                return {}
            payload = json.loads(model_file_read_text(self.cache_path) or '{}')
            if int(payload.get('version', 0) or 0) != self.cache_version:
                self.log(f'[TRACE:model-catalog] ignoring stale cache version={payload.get("version")} expected={self.cache_version}')
                return {}
            return rows_from_cache_payload(payload)
        except Exception as error:
            self.errors.append(f'read-cache: {type(error).__name__}: {error}')
            self.log(f'[WARN:model-catalog] read cache failed: {type(error).__name__}: {error}')
            return {}

    def writeCache(self, providers: dict[str, Rows], *, source: str = 'dynamic') -> bool:
        try:
            normalized = {normalize_provider_key(provider): self._dedupe(provider, rows, source=source) for provider, rows in dict(providers or {}).items()}
            payload = {
                'version': self.cache_version,
                'created': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'source': source,
                'providers': normalized,
                'errors': list(self.errors),
            }
            model_file_write_text(self.cache_path, json.dumps(payload, indent=2, ensure_ascii=False))
            return True
        except Exception as error:
            self.errors.append(f'write-cache: {type(error).__name__}: {error}')
            self.log(f'[WARN:model-catalog] write cache failed: {type(error).__name__}: {error}')
            return False

    def _load_gpt(self) -> Rows:
        return list(OpenAIModelCore(self.values, trace=self.trace).discoverModels() or [])

    def _load_copilot(self) -> Rows:
        return list(AzureOpenAIModelCore(self.values, trace=self.trace).discoverDeployments() or [])

    def _load_gemini(self) -> Rows:
        return list(GeminiModelCore(self.values, trace=self.trace).discoverModels() or [])

    def _load_claude(self) -> Rows:
        return list(ClaudeModelCore(self.values, trace=self.trace).discoverModels() or [])

    def _load_ollama(self) -> Rows:
        return list(OllamaRuntime(self.values, trace=self.trace).listModels(startIfNeeded=True) or [])

    def loadProvider(self, provider: str, *, allowNetwork: bool = True) -> Rows:
        provider_key = normalize_provider_key(provider)
        rows: Rows = []
        if allowNetwork:
            try:
                loader = getattr(self, f'_load_{provider_key}')
                rows = list(loader() or [])
            except Exception as error:
                self.errors.append(f'{provider_key}: {type(error).__name__}: {error}')
                self.log(f'[WARN:model-catalog] {provider_key} discovery failed: {type(error).__name__}: {error}')
        rows = self._dedupe(provider_key, rows, source='live')
        if not rows:
            cached = self.readCache().get(provider_key, [])
            rows = self._dedupe(provider_key, cached, source='cache')
        if not rows:
            rows = self.fallbackRows(provider_key)
        return rows

    def loadLatestDeployableVersions(self, provider: str = EMPTY_STRING, *, allowNetwork: bool = True) -> dict[str, Rows]:
        wanted = normalize_provider_key(provider) if provider else EMPTY_STRING
        results: dict[str, Rows] = {}
        for provider_key in ('gpt', 'copilot', 'gemini', 'claude', 'ollama'):
            if wanted and provider_key != wanted:
                continue
            rows = self.loadProvider(provider_key, allowNetwork=allowNetwork)
            if rows:
                results[provider_key] = rows
        if results:
            self.writeCache(results, source='live-or-fallback')
        return results

    def chatChoices(self, providers: dict[str, Rows]) -> Rows:
        labels = {'gpt': 'ChatGPT', 'copilot': 'Azure', 'gemini': 'Gemini', 'claude': 'Claude', 'ollama': 'Ollama'}
        kinds = {'gpt': 'openai', 'copilot': 'azure', 'gemini': 'gemini', 'claude': 'anthropic', 'ollama': 'ollama'}
        choices: Rows = []
        for provider_key in ('gpt', 'copilot', 'gemini', 'claude', 'ollama'):
            rows = list(providers.get(provider_key, []) or [])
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
                api = str(row.get('api_string') or EMPTY_STRING).strip()
                label = str(row.get('display_name') or api or 'Discover/enter Azure deployment').strip()
                choices.append({'provider': labels.get(provider_key, provider_key), 'label': label, 'model': api, 'kind': kinds.get(provider_key, provider_key), 'source': str(row.get('source') or EMPTY_STRING)})
        return choices


ANSI_ESCAPE_RE = None
CHAT_FAILURE_MARKERS = (
    '401', '403', '408', '429', '500', '502', '503', '504',
    'unauthorized', 'forbidden', 'authentication', 'auth error', 'api key',
    'rate limit', 'rate_limit', 'timeout', 'timed out', 'connection refused',
    'connection reset', 'connection error', 'service unavailable', 'bad gateway',
    'gateway timeout', 'failed to send', 'primary chat failed', 'errors / exceptions',
)


def strip_ansi(text: object) -> str:
    """Remove ANSI escapes from start.py --chat transcripts without importing Qt."""
    global ANSI_ESCAPE_RE
    value = str(text or EMPTY_STRING)
    if not value:
        return EMPTY_STRING
    if ANSI_ESCAPE_RE is None:
        import re
        ANSI_ESCAPE_RE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
    return ANSI_ESCAPE_RE.sub(EMPTY_STRING, value)


def chat_result_failed(result: object, *, status: int | None = None) -> bool:
    """Best-effort provider failure detector shared by GUI and start.py fallback glue."""
    try:
        if status is not None and int(status or 0) and not (200 <= int(status or 0) < 300):
            return True
    except Exception as status_error:
        record_model_exception('models.py:chat-result-status', status_error)
    text = strip_ansi(result).strip()
    if not text:
        return True
    lowered = text.lower()
    if lowered in {'none', 'null', 'false', 'failed!', 'no response', '[no response]'}:
        return True
    # Strong markers only: avoid marking a useful answer as failed merely because
    # it explains an "error" concept.
    strong_prefixes = ('azure openai error:', 'openai error:', 'gemini error:', 'claude error:', 'ollama error:', 'runtimeerror:', 'traceback ')
    if lowered.startswith(strong_prefixes):
        return True
    if any(marker in lowered for marker in CHAT_FAILURE_MARKERS):
        return True
    return False


def extract_text_from_chat_payload(payload: Any) -> str:
    """Extract user-visible text from common provider response JSON shapes."""
    try:
        if payload is None:
            return EMPTY_STRING
        if isinstance(payload, str):
            stripped = payload.strip()
            if not stripped:
                return EMPTY_STRING
            if stripped[:1] in {'{', '['}:
                try:
                    return extract_text_from_chat_payload(json.loads(stripped)) or stripped  # recursion-ok: recursive JSON/chat payload descent
                except Exception as parse_error:
                    record_model_exception('models.py:extract-text-json-string', parse_error)
                    return stripped
            return stripped
        if isinstance(payload, list):
            parts = [extract_text_from_chat_payload(item) for item in payload]  # recursion-ok: recursive JSON/chat payload descent
            return '\n'.join(part for part in parts if part).strip()
        if not isinstance(payload, dict):
            return str(payload or EMPTY_STRING).strip()
        for direct_key in ('output_text', 'response', 'text'):
            direct = payload.get(direct_key)
            if isinstance(direct, str) and direct.strip():
                return direct.strip()
        error_payload = payload.get('error')
        if isinstance(error_payload, dict):
            for error_key in ('message', 'code', 'type'):
                direct = error_payload.get(error_key)
                if isinstance(direct, str) and direct.strip():
                    return direct.strip()
        elif isinstance(error_payload, str) and error_payload.strip():
            return error_payload.strip()
        message = payload.get('message')
        if isinstance(message, dict):
            content = message.get('content')
            extracted = extract_text_from_chat_payload(content)  # recursion-ok: recursive JSON/chat payload descent
            if extracted:
                return extracted
        choices = payload.get('choices')
        if isinstance(choices, list) and choices:
            extracted = extract_text_from_chat_payload(choices[0])  # recursion-ok: recursive JSON/chat payload descent
            if extracted:
                return extracted
        candidates = payload.get('candidates')
        if isinstance(candidates, list) and candidates:
            extracted = extract_text_from_chat_payload(candidates[0])  # recursion-ok: recursive JSON/chat payload descent
            if extracted:
                return extracted
        content = payload.get('content')
        if isinstance(content, dict):
            # Gemini returns candidates[0].content as an object with a parts list.
            # Without this branch, the CLI falls back to printing the full JSON
            # envelope ({candidates, usageMetadata, modelVersion, responseId}).
            extracted = extract_text_from_chat_payload(content)  # recursion-ok: recursive JSON/chat payload descent
            if extracted:
                return extracted
        if isinstance(content, list):
            pieces = []
            for item in content:
                if isinstance(item, dict):
                    item_type = str(item.get('type') or EMPTY_STRING)
                    if item_type in {'text', 'output_text'} and str(item.get('text') or EMPTY_STRING).strip():
                        pieces.append(str(item.get('text') or EMPTY_STRING).strip())
                    else:
                        extracted = extract_text_from_chat_payload(item.get('text') if 'text' in item else item.get('content'))  # recursion-ok: recursive JSON/chat payload descent
                        if extracted:
                            pieces.append(extracted)
                else:
                    extracted = extract_text_from_chat_payload(item)  # recursion-ok: recursive JSON/chat payload descent
                    if extracted:
                        pieces.append(extracted)
            if pieces:
                return '\n'.join(pieces).strip()
        output = payload.get('output')
        if isinstance(output, list):
            pieces = []
            for item in output:
                if isinstance(item, dict):
                    extracted = extract_text_from_chat_payload(item.get('content') if 'content' in item else item)  # recursion-ok: recursive JSON/chat payload descent
                    if extracted:
                        pieces.append(extracted)
            if pieces:
                return '\n'.join(pieces).strip()
        parts = payload.get('parts')
        if isinstance(parts, list):
            extracted = extract_text_from_chat_payload(parts)  # recursion-ok: recursive JSON/chat payload descent
            if extracted:
                return extracted
    except Exception as error:
        record_model_exception('models.py:extract-text-from-chat-payload', error)
        return EMPTY_STRING
    return EMPTY_STRING


def extract_chat_cli_response_text(transcript: object) -> str:
    """Parse `start.py --chat` output and return the assistant text when possible."""
    text = strip_ansi(transcript)
    if not text.strip():
        return EMPTY_STRING
    marker = 'Response content:'
    if marker in text:
        segment = text.rsplit(marker, 1)[1]
        for stop_marker in ('\nErrors / exceptions:', '\n=== ', '\nRequest headers:', '\nRequest body:'):
            if stop_marker in segment:
                segment = segment.split(stop_marker, 1)[0]
        segment = segment.strip()
    else:
        segment = text.strip()
    if not segment:
        return EMPTY_STRING
    # Trim status-only lines around the JSON/body.
    cleaned_lines = []
    for line in segment.splitlines():
        stripped = line.strip()
        if stripped in {'SUCCESS!', 'FAILED!'}:
            continue
        cleaned_lines.append(line)
    segment = '\n'.join(cleaned_lines).strip()
    if not segment:
        return EMPTY_STRING
    decoder = json.JSONDecoder()
    for opener in ('{', '['):
        idx = segment.find(opener)
        if idx >= 0:
            candidate = segment[idx:].strip()
            try:
                # raw_decode accepts one leading JSON value and ignores trailing
                # shell prompts/status lines. This fixes Gemini CLI output that
                # arrived as a full JSON envelope followed by PowerShell text.
                parsed, _end = decoder.raw_decode(candidate)
                extracted = extract_text_from_chat_payload(parsed)  # recursion-ok: recursive JSON/chat payload descent
                if extracted:
                    return extracted
            except Exception as parse_error:
                record_model_exception('models.py:extract-chat-cli-json-candidate', parse_error)
    try:
        parsed = json.loads(segment)
        extracted = extract_text_from_chat_payload(parsed)  # recursion-ok: recursive JSON/chat payload descent
        if extracted:
            return extracted
    except Exception as parse_error:
        record_model_exception('models.py:extract-chat-cli-json-segment', parse_error)
    return segment.strip()


class StartPyChatCliCore:
    """Small, Qt-free wrapper around the known-good start.py --chat path.

    The GUI uses this as a second layer after the in-process provider call.  It
    streams child output as it arrives and returns the parsed assistant text,
    so the caller can pipe the result back into the chat UI while still keeping
    the exact same provider behavior that start.py --chat uses.
    """

    def __init__(self, start_path: str | os.PathLike[str] | None = None, *, python_executable: str | None = None, timeout: float = 660.0, cwd: str | os.PathLike[str] | None = None):
        self.start_path = Path(start_path).resolve() if start_path else (Path(__file__).resolve().parent / 'start.py').resolve()
        self.python_executable = str(python_executable or sys.executable or 'python')
        self.timeout = float(timeout or 660.0)
        self.cwd = str(Path(cwd).resolve()) if cwd else str(self.start_path.parent)

    @staticmethod
    def normalize_provider(provider: object) -> str:
        text = normalize_provider_key(str(provider or EMPTY_STRING).strip())
        if text in {'copilot', 'azure_openai', 'azure'}:
            return 'azure'
        if text in {'chatgtp', 'chatgpt', 'gpt', 'openai'}:
            return 'openai'
        if text == 'claude':
            return 'claude'
        if text == 'gemini':
            return 'gemini'
        if text == 'ollama':
            return 'ollama'
        return text or 'openai'

    def command(self, provider: object, model: object, message: object) -> list[str]:
        provider_name = self.normalize_provider(provider)
        command = [self.python_executable, str(self.start_path), '--chat', provider_name]
        model_text = str(model or EMPTY_STRING).strip()
        if model_text:
            command.append(model_text)
        command.append(str(message or EMPTY_STRING))
        return command

    def run(self, provider: object, model: object, message: object, *, stream_callback: Callable[[str], Any] | None = None, trace_callback: Callable[[str], Any] | None = None) -> dict[str, Any]:
        command = self.command(provider, model, message)
        env = os.environ.copy()
        env.setdefault('PYTHONUNBUFFERED', '1')
        env.setdefault('PYTHONIOENCODING', 'utf-8')
        env.setdefault('PYTHONUTF8', '1')
        env.setdefault('CUTIEPY_CHAT_FALLBACK', '1')
        started = time.time()
        lines: list[str] = []
        proc = None
        try:
            if callable(trace_callback):
                trace_callback('[TRACE:chat-cli-fallback] launching ' + ' '.join(str(part) for part in command[:4]) + f' message_len={len(str(message or EMPTY_STRING))}')
            proc = subprocess.Popen(command, cwd=self.cwd, env=env, text=True, encoding='utf-8', errors='replace', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1)  # lifecycle-bypass-ok: fallback chat runs start.py --chat as an isolated child process with timeout/kill and streamed output.  # phase-ownership-ok
            assert proc.stdout is not None
            while True:
                line = proc.stdout.readline()
                if line:
                    lines.append(line)
                    if callable(stream_callback):
                        try:
                            stream_callback(line)
                        except Exception as callback_error:
                            record_model_exception('models.py:chat-cli-stream-callback', callback_error)
                if line == '' and proc.poll() is not None:
                    break
                if self.timeout and (time.time() - started) > self.timeout:
                    taskkill_process(proc, reason='chat-cli-fallback-timeout', log_callback=trace_callback)
                    lines.append(f'\n[ERROR:chat-cli-fallback] timeout after {self.timeout:.1f}s\n')
                    break
            try:
                remaining = proc.communicate(timeout=3)[0] if proc.poll() is None else EMPTY_STRING
            except Exception as communicate_error:
                record_model_exception('models.py:chat-cli-communicate', communicate_error)
                remaining = EMPTY_STRING
            if remaining:
                lines.append(remaining)
                if callable(stream_callback):
                    try:
                        stream_callback(remaining)
                    except Exception as callback_error:
                        record_model_exception('models.py:chat-cli-remaining-callback', callback_error)
            rc = int(proc.returncode if proc.returncode is not None else 124)
        except Exception as error:
            record_model_exception('models.py:chat-cli-run', error)
            rc = 125
            lines.append(f'\n[ERROR:chat-cli-fallback] {type(error).__name__}: {error}\n')
        transcript = ''.join(lines)
        reply = extract_chat_cli_response_text(transcript)
        failed = bool(rc != 0 and chat_result_failed(reply or transcript, status=rc)) or (not str(reply or EMPTY_STRING).strip())
        return {'ok': not failed, 'returncode': rc, 'reply': reply, 'transcript': transcript, 'command': command, 'elapsed': time.time() - started}


__all__ = [
    'ModelCore', 'OpenAIModelCore', 'ChatGTPModelCore', 'AzureOpenAIModelCore',
    'CopilotModelCore', 'GeminiModelCore', 'ClaudeModelCore', 'OllamaRuntime',
    'OllamaModelCore', 'ProviderModelCatalogCore', 'dedupe_rows', 'normalize_provider_key',
    'provider_label_from_id', 'rows_from_cache_payload', 'http_exchange', 'http_bytes_exchange', 'http_form_exchange', 'exchange_to_start_result', 'azure_deployment_rows_from_payload', 'mask_secret', 'strip_ansi', 'chat_result_failed', 'extract_text_from_chat_payload', 'extract_chat_cli_response_text', 'build_cli_fallback_prompt',
    'MODEL_CATALOG_CACHE_VERSION', 'DEFAULT_MODEL_CATALOG_CACHE_PATH', 'StartPyChatCliCore', 'ollama_content_to_openai_compat', 'ollama_messages_require_openai_compat', 'ollama_model_likely_supports_tools', 'ollama_prompt_likely_needs_tools', 'prompt_likely_needs_local_tool',
    'RUN_COMMAND_TOOL', 'GEMINI_RUN_COMMAND_TOOL', 'CLAUDE_RUN_COMMAND_TOOL', 'TOOL_USE_SYSTEM_PROMPT', 'tool_use_system_prompt', 'ensure_chat_completions_tool_system_message',
    'Attachment', 'ImageAttachment', 'PdfAttachment', 'AttachmentItem', 'AttachmentBundle', 'AttachmentTypeClassifier', 'AttachmentBroker',
    'build_openai_responses_history', 'build_gemini_provider_history', 'build_claude_provider_messages', '_claude_content_blocks', '_bytes_for_provider_attachment',
    'responses_tool_to_chat_completion_tool', 'chat_completions_tools', 'CHAT_COMPLETIONS_RUN_COMMAND_TOOL', 'azure_chat_completions_tools', 'chat_message_content_as_text',
    'build_azure_chat_completions_messages', 'chat_completion_message', 'chat_completion_text', 'chat_completion_tool_calls',
    'parse_tool_arguments', 'build_chat_completions_tool_results', 'build_responses_api_tool_results',
    'should_fallback_to_chat_completions', 'append_created_files_notice', 'append_provider_image_notice',
]
