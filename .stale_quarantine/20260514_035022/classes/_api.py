#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
# GOOD

"""
cutiepy.py — CutiePy Qt runtime and data layer.

This is the current live entrypoint for the desktop application.
start.py bootstraps dependencies and launches this file directly.

Usage:
  python start.py
  python cutiepy.py [SECONDS]

SECONDS is an optional autoprompt interval passed into the CutiePy runtime.
"""

import os, sys
import urllib.parse

_EARLY_ARGV = [str(token or "").strip().lower() for token in list(sys.argv or [])[1:] if str(token or "").strip()]
if any(token in {"--debugger-query-surfaces", "-debugger-query-surfaces", "/debugger-query-surfaces", "debugger-query-surfaces"} for token in _EARLY_ARGV):
    print("heartbeat vardump poll debugger-exec-command debugger-cron-command accepts-proxy")
    raise SystemExit(0)

import json, hashlib, shutil, tempfile, time, math, html, re, traceback, faulthandler, base64, mimetypes, subprocess, queue, datetime, io, zipfile, socket, socketserver, atexit, gc, contextlib
from data import (
    Database,
    SnapshotRecordOrm, MessageRecordOrm, SettingRecordOrm, ModalPositionRecordOrm, FeedbackRecordOrm,
    DebuggerExceptionRecordOrm, DebuggerFaultRecordOrm, DebuggerHeartbeatRecordOrm, DebuggerTrafficRecordOrm,
    ChangeRecordOrm, ModelCatalogRecordOrm, PromptHistoryRecordOrm, PromptRecordOrm, PromptMacroRecordOrm,
    KnowledgeRecordOrm, TaskRecordOrm, ShellCommandRecordOrm, WorkflowRecordOrm, WorkflowStepRecordOrm,
    HelpSearchIndex, SharedCodeEditorPane, BuildEmbeddedKnowledgeSkillRecords, KnowledgeSourceCandidates
)
try:
    from sqlalchemy import func as sa_func, select as sa_select  # type: ignore[import-not-found]
except Exception:
    recordException('classes/_api.py:38', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)



def azureOpenAIApiBase(endpoint: str) -> str:
    """Normalize an Azure OpenAI resource endpoint to the OpenAI-compatible /openai/v1 base."""
    base = str(endpoint or EMPTY_STRING).strip().rstrip('/')
    if not base:
        return EMPTY_STRING
    if base.endswith('/openai/v1'):
        return base
    if base.endswith('/openai'):
        return base + '/v1'
    return base + '/openai/v1'


@dataclass
class Callback:
    def __init__(self, fn=None, *, dest=EMPTY_STRING, data=None, headers=None, retryAttempts=0, retriesLeft=0, timeoutSeconds=0.0):
        self._fn = fn if callable(fn) else None
        self.dest = str(dest or EMPTY_STRING)
        self.data = data
        self.headers = dict(headers or {})
        self.retryAttempts = int(retryAttempts or 0)
        self.retriesLeft = int(retriesLeft or 0)
        self.timeoutSeconds = float(timeoutSeconds or 0.0)

    def __call__(self, *args, **kwargs):
        if self._fn is not None:
            try:
                return self._fn(*args, **kwargs)
            except Exception:
                recordException('classes/_api.py:Callback.__call__', None)
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return None

    def __bool__(self):
        return self._fn is not None


class Api:
    class Connections:
        def __init__(self, app=None, proxyAddress: str = EMPTY_STRING):
            self.app = app
            self.proxyAddress = str(proxyAddress or EMPTY_STRING).strip()

        def proxyUrl(self) -> str:
            address = str(getattr(self, 'proxyAddress', EMPTY_STRING) or EMPTY_STRING).strip()
            if not address:
                return EMPTY_STRING
            if address.startswith('http://') or address.startswith('https://'):
                return address.rstrip('/') + '/send'
            return 'http://' + address.rstrip('/') + '/send'

        def callbackObject(self, value, dest: str = EMPTY_STRING, data=None, headers=None, retryAttempts: int = 0, retriesLeft: int = 0, timeoutSeconds: float = 0.0):
            if isinstance(value, Callback):
                value.dest = str(dest or value.dest or EMPTY_STRING)
                value.data = data if data is not None else value.data
                value.headers = dict(headers or value.headers or {})
                value.retryAttempts = int(retryAttempts if retryAttempts is not None else value.retryAttempts or 0)
                value.retriesLeft = int(retriesLeft if retriesLeft is not None else value.retriesLeft or 0)
                value.timeoutSeconds = float(timeoutSeconds if timeoutSeconds is not None else value.timeoutSeconds or 0.0)
                return value
            return Callback(fn=value, dest=dest, data=data, headers=headers, retryAttempts=retryAttempts, retriesLeft=retriesLeft, timeoutSeconds=timeoutSeconds)

        def encodePayload(self, data) -> tuple[str, str, int]:
            if data is None:
                return ('text', EMPTY_STRING, 0)
            if isinstance(data, (bytes, bytearray)):
                raw = bytes(data)
                return ('base64', base64.standard_b64encode(raw).decode('ascii'), len(raw))
            if isinstance(data, str):
                raw = data.encode('utf-8', 'replace')
                return ('text', data, len(raw))
            text = json.dumps(data, ensure_ascii=False, default=str)
            raw = text.encode('utf-8', 'replace')
            return ('text', text, len(raw))

        def decodeResponseBody(self, payload: dict) -> bytes:
            encoding = str(payload.get('response_encoding', 'text') or 'text').strip().lower()
            body_text = payload.get('response_data', EMPTY_STRING)
            if encoding == 'base64':
                return base64.standard_b64decode(str(body_text or EMPTY_STRING)) if body_text else b''
            return str(body_text or EMPTY_STRING).encode('utf-8', 'replace')

        def inferCaller(self, stack_offset: int = 2) -> str:
            try:
                frame = sys._getframe(int(stack_offset or 2))
                while frame is not None:
                    code = getattr(frame, 'f_code', None)
                    func_name = str(getattr(code, 'co_name', EMPTY_STRING) or EMPTY_STRING)
                    if func_name in {'send', 'inferCaller', 'httpRequest', 'jsonRequest', 'httpBytes'}:
                        frame = frame.f_back
                        continue
                    filename = str(Path(getattr(code, 'co_filename', EMPTY_STRING) or EMPTY_STRING).name or EMPTY_STRING)
                    lineno = int(getattr(frame, 'f_lineno', 0) or 0)
                    local_self = getattr(frame, 'f_locals', {}).get('self')
                    if local_self is not None:
                        return f"{filename}:{lineno} {type(local_self).__name__}.{func_name}(...)"
                    local_cls = getattr(frame, 'f_locals', {}).get('cls')
                    if local_cls is not None and hasattr(local_cls, '__name__'):
                        return f"{filename}:{lineno} {local_cls.__name__}.{func_name}(...)"
                    if func_name:
                        return f"{filename}:{lineno} {func_name}(...)"
                    frame = frame.f_back
            except Exception:
                recordException('classes/_api.py:133', None)
                return EMPTY_STRING
            return EMPTY_STRING

        def send(self, dest, data, headers=False, onComplete=None, onError=None, retry=None, retryAttempts=0, onTimeout=None, method: str = 'POST', timeout: float = 60.0, caller: str = EMPTY_STRING, description: str = EMPTY_STRING):
            destination = str(dest or EMPTY_STRING).strip()
            header_map = dict(headers or {}) if headers not in (False, None) else {}
            retries_total = max(0, int(retryAttempts or 0))
            callbackContext = dict(dest=destination, data=data, headers=header_map, retryAttempts=retries_total, retriesLeft=retries_total, timeoutSeconds=timeout)
            onCompleteCb, onErrorCb, onRetryCb, onTimeoutCb = (self.callbackObject(cb, **callbackContext) for cb in (onComplete, onError, retry, onTimeout))
            app = getattr(self, 'app', None)
            proxy_url = self.proxyUrl()
            payload_encoding, payload_text, payload_length = self.encodePayload(data)
            caller_text = str(caller or EMPTY_STRING).strip() or self.inferCaller(stack_offset=3)
            description_text = str(description or EMPTY_STRING).strip()
            if description_text:
                caller_text = f"{caller_text} // {description_text}" if caller_text else description_text
            last_error = None
            for attempt in range(retries_total + 1):
                started = time.time()
                response_meta = {
                    'dest': destination,
                    'headers': dict(header_map),
                    'attempt': int(attempt + 1),
                    'retryAttempts': retries_total,
                    'retriesLeft': max(0, retries_total - attempt),
                    'caller': caller_text,
                    'description': description_text,
                }
                try:
                    if proxy_url:
                        request_payload = {
                            'dest': destination,
                            'method': str(method or 'POST').upper(),
                            'headers': dict(header_map),
                            'data': payload_text,
                            'data_encoding': payload_encoding,
                            'timeout': float(timeout or 60.0),
                            'caller': caller_text,
                        }
                        raw_body = json.dumps(request_payload, ensure_ascii=False).encode('utf-8')
                        req = urllib.request.Request(proxy_url, data=raw_body, headers={'Content-Type': 'application/json; charset=utf-8'}, method='POST')
                        with urllib.request.urlopen(req, timeout=max(0.25, float(timeout or 60.0) + 2.0)) as response:
                            envelope = json.loads(response.read().decode('utf-8', 'replace') or '{}')
                        body_bytes = self.decodeResponseBody(envelope)
                        response_meta.update({
                            'ok': bool(envelope.get('ok', False)),
                            'status': str(envelope.get('status', EMPTY_STRING) or EMPTY_STRING),
                            'error': str(envelope.get('error', EMPTY_STRING) or EMPTY_STRING),
                            'length': int(envelope.get('length', len(body_bytes)) or len(body_bytes)),
                            'destination': str(envelope.get('destination', destination) or destination),
                            'roundtrip_microtime': float(envelope.get('roundtrip_microtime', (time.time() - started) * 1000000.0) or 0.0),
                            'response_headers': dict(envelope.get('response_headers', {}) or {}),
                            'response_bytes': body_bytes,
                            'response_text': body_bytes.decode('utf-8', 'replace'),
                        })
                        if not bool(response_meta.get('ok')):
                            raise RuntimeError(str(response_meta.get('error') or 'proxy request failed'))
                    else:
                        request_data = None
                        if payload_encoding == 'base64':
                            request_data = base64.standard_b64decode(payload_text) if payload_text else b''
                        elif data is None:
                            request_data = None
                        else:
                            request_data = str(payload_text or EMPTY_STRING).encode('utf-8', 'replace')
                        req = urllib.request.Request(destination, data=request_data, headers=header_map, method=str(method or 'POST').upper())
                        with urllib.request.urlopen(req, timeout=max(0.25, float(timeout or 60.0))) as response:
                            body_bytes = response.read()
                            response_headers = dict(getattr(response, 'headers', {}) or {})
                            status_code = getattr(response, 'status', getattr(response, 'code', 200))
                        response_meta.update({
                            'ok': True,
                            'status': str(status_code),
                            'error': EMPTY_STRING,
                            'length': len(body_bytes),
                            'destination': destination,
                            'roundtrip_microtime': float((time.time() - started) * 1000000.0),
                            'response_headers': response_headers,
                            'response_bytes': body_bytes,
                            'response_text': body_bytes.decode('utf-8', 'replace'),
                        })
                        if app is not None and hasattr(app, 'writeTrafficRowToDB'):
                            try:
                                preview_text = str(body_bytes.decode('utf-8', 'replace') if body_bytes is not None else EMPTY_STRING)
                                if len(preview_text) > 160:
                                    preview_text = preview_text[:160] + '...'
                                app.writeTrafficRowToDB(
                                    headersText=json.dumps(header_map, ensure_ascii=False, default=str),
                                    dataText=str(payload_text or EMPTY_STRING),
                                    statusText=str(status_code),
                                    errorText=EMPTY_STRING,
                                    lengthValue=len(body_bytes),
                                    destinationText=destination,
                                    roundtripMicrotime=float(response_meta.get('roundtrip_microtime', 0.0) or 0.0),
                                    callerText=str(caller_text or EMPTY_STRING),
                                    responsePreviewText=preview_text,
                                )
                            except Exception:
                                recordException('classes/_api.py:231', None)
                                pass
                    onCompleteCb.retriesLeft = max(0, retries_total - attempt)
                    onCompleteCb(response_meta)
                    return response_meta
                except Exception as error:
                    recordException('classes/_api.py:236', error)
                    last_error = error
                    response_meta.update({
                        'ok': False,
                        'error': f'{type(error).__name__}: {error}',
                        'status': 'timeout' if isinstance(error, TimeoutError) else 'error',
                        'length': payload_length,
                        'destination': destination,
                        'roundtrip_microtime': float((time.time() - started) * 1000000.0),
                    })
                    if app is not None and hasattr(app, 'writeTrafficRowToDB'):
                        try:
                            app.writeTrafficRowToDB(headersText=json.dumps(header_map, ensure_ascii=False, default=str), dataText=str(payload_text or EMPTY_STRING), statusText=str(response_meta.get('status', EMPTY_STRING) or EMPTY_STRING), errorText=str(response_meta.get('error', EMPTY_STRING) or EMPTY_STRING), lengthValue=int(response_meta.get('length', payload_length) or payload_length or 0), destinationText=str(response_meta.get('destination', destination) or destination), roundtripMicrotime=float(response_meta.get('roundtrip_microtime', 0.0) or 0.0), callerText=str(caller_text or EMPTY_STRING), responsePreviewText=EMPTY_STRING)
                        except Exception:
                            recordException('classes/_api.py:249', None)
                            pass
                    if isinstance(error, TimeoutError):
                        onTimeoutCb.retriesLeft = max(0, retries_total - attempt)
                        onTimeoutCb(response_meta)
                    else:
                        onErrorCb.retriesLeft = max(0, retries_total - attempt)
                        onErrorCb(response_meta)
                    if attempt < retries_total:
                        onRetryCb.retriesLeft = max(0, retries_total - attempt - 1)
                        onRetryCb(response_meta)
                        continue
                    raise
            if last_error is not None:
                raise last_error
            raise RuntimeError('send failed')


    @staticmethod
    def connections(app=None):
        target = app if app is not None else globals().get('CUTIEPY_INSTANCE')
        if target is not None:
            existing = getattr(target, 'connections', None)
            if existing is not None:
                return existing
        proxy_address = str(os.environ.get('FLATLINE_CONNECTION_PROXY', EMPTY_STRING) or EMPTY_STRING).strip()
        if proxy_address:
            return Connections(target, proxy_address)
        return None

    class ApiObject(dict):
        def __getattr__(self, name):
            if name in self:
                return self[name]
            raise AttributeError(name)

        def __setattr__(self, name, value):
            self[name] = value

        def to_dict(self):
            return plainifyApi(self)

        def model_dump(self):
            return self.to_dict()


    @staticmethod
    def camelToSnake(name: str) -> str:
        text = str(name or EMPTY_STRING)
        if not text:
            return EMPTY_STRING
        text = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', text)
        text = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', text)
        return text.replace('-', '_').lower()


    @staticmethod
    def plainifyApi(value):
        def _coerce_plain(item):
            if isinstance(item, ApiObject):
                return dict(item)
            if isinstance(item, bytes):
                return item
            if hasattr(item, 'model_dump'):
                try:
                    return item.model_dump(by_alias=True, exclude_none=True)
                except TypeError as typeError:
                    recordException('classes/_api.py:326', typeError)
                    try:
                        return item.model_dump()
                    except Exception as dumpError:
                        recordException('classes/_api.py:330', dumpError)
                except Exception as dumpError:
                    recordException('classes/_api.py:332', dumpError)
            if hasattr(item, 'to_dict'):
                try:
                    return item.to_dict()
                except Exception as dictError:
                    recordException('classes/_api.py:337', dictError)
            if hasattr(item, '__dict__') and not isinstance(item, type):
                try:
                    items = {}
                    for key, nested in dict(vars(item)).items():
                        if not str(key).startswith('_'):
                            items[str(key)] = nested
                    if items:
                        return items
                except Exception as varsError:
                    recordException('classes/_api.py:348', varsError)
            return item

        root = _coerce_plain(value)
        if isinstance(root, dict):
            result = {}
            stack = [(root, result)]
        elif isinstance(root, (list, tuple)):
            result = [None] * len(list(root))
            stack = [(list(root), result)]
        else:
            return root

        while stack:
            source, target = stack.pop()
            if isinstance(source, dict):
                for key, item in dict(source).items():
                    key_text = str(key)
                    snake_key = camelToSnake(key_text)
                    if snake_key != key_text and snake_key in source:
                        continue
                    child = _coerce_plain(item)
                    if isinstance(child, dict):
                        container = {}
                        target[key_text] = container
                        stack.append((child, container))
                    elif isinstance(child, (list, tuple)):
                        child_list = list(child)
                        container = [None] * len(child_list)
                        target[key_text] = container
                        stack.append((child_list, container))
                    else:
                        target[key_text] = child
            else:
                for index, item in enumerate(list(source)):
                    child = _coerce_plain(item)
                    if isinstance(child, dict):
                        container = {}
                        target[index] = container
                        stack.append((child, container))
                    elif isinstance(child, (list, tuple)):
                        child_list = list(child)
                        container = [None] * len(child_list)
                        target[index] = container
                        stack.append((child_list, container))
                    else:
                        target[index] = child
        return result


    @staticmethod
    def objectifyApi(value):
        if isinstance(value, ApiObject):
            return value
        if isinstance(value, dict):
            root = ApiObject()
            stack = [(value, root)]
        elif isinstance(value, list):
            root = [None] * len(value)
            stack = [(value, root)]
        else:
            return value
        while stack:
            source, target = stack.pop()
            if isinstance(source, dict):
                for key, item in dict(source).items():
                    key_text = str(key)
                    if isinstance(item, ApiObject):
                        converted = item
                    elif isinstance(item, dict):
                        converted = ApiObject()
                        stack.append((item, converted))
                    elif isinstance(item, list):
                        converted = [None] * len(item)
                        stack.append((item, converted))
                    else:
                        converted = item
                    target[key_text] = converted
                    snake_key = camelToSnake(key_text)
                    if snake_key and snake_key not in target:
                        target[snake_key] = converted
            else:
                for index, item in enumerate(list(source)):
                    if isinstance(item, ApiObject):
                        converted = item
                    elif isinstance(item, dict):
                        converted = ApiObject()
                        stack.append((item, converted))
                    elif isinstance(item, list):
                        converted = [None] * len(item)
                        stack.append((item, converted))
                    else:
                        converted = item
                    target[index] = converted
        return root




    @staticmethod
    def requestDescription(owner=None, request=None, fallback: str = EMPTY_STRING) -> str:
        try:
            request_id = str(getattr(request, DICT_ID, EMPTY_STRING) or EMPTY_STRING).strip()
            provider = str(getattr(getattr(owner, 'model', None), DICT_NAME, getattr(owner, 'name', EMPTY_STRING)) or EMPTY_STRING).strip()
            pieces = []
            if provider:
                pieces.append(f'provider={provider}')
            if request_id:
                pieces.append(f'id={request_id}')
            if fallback:
                pieces.append(str(fallback))
            return ' '.join(pieces).strip()
        except Exception:
            recordException('classes/_api.py:386', None)
            return str(fallback or EMPTY_STRING).strip()


    @staticmethod
    def callerLabel(owner=None, request=None, fallback: str = EMPTY_STRING) -> str:
        try:
            frame = sys._getframe(1)
            while frame is not None:
                code = getattr(frame, 'f_code', None)
                func_name = str(getattr(code, 'co_name', EMPTY_STRING) or EMPTY_STRING)
                if func_name in {'callerLabel', 'requestDescription', 'httpRequest', 'jsonRequest', 'httpBytes'}:
                    frame = frame.f_back
                    continue
                filename = str(Path(getattr(code, 'co_filename', EMPTY_STRING) or EMPTY_STRING).name or EMPTY_STRING)
                lineno = int(getattr(frame, 'f_lineno', 0) or 0)
                local_self = getattr(frame, 'f_locals', {}).get('self')
                if local_self is not None:
                    base = f"{filename}:{lineno} {type(local_self).__name__}.{func_name}(...)"
                else:
                    local_cls = getattr(frame, 'f_locals', {}).get('cls')
                    if local_cls is not None and hasattr(local_cls, '__name__'):
                        base = f"{filename}:{lineno} {local_cls.__name__}.{func_name}(...)"
                    else:
                        base = f"{filename}:{lineno} {func_name}(...)" if func_name else str(fallback or EMPTY_STRING)
                desc = Api.requestDescription(owner=owner, request=request, fallback=fallback)
                return f"{base} // {desc}" if desc else base
        except Exception:
            recordException('classes/_api.py:413', None)
            return str(fallback or EMPTY_STRING).strip()
        return str(fallback or EMPTY_STRING).strip()

    @staticmethod
    def resolveApp(app=None, owner=None, request=None):
        candidates = [
            app,
            getattr(owner, 'app', None),
            getattr(request, 'app', None),
            getattr(getattr(request, 'model', None), 'app', None),
            globals().get('CUTIEPY_INSTANCE'),
            globals().get('CUTIEPY_INSTANCE'),
        ]
        for candidate in candidates:
            if candidate is not None:
                return candidate
        try:
            instance = QCutiePy.instance() if 'QCutiePy' in globals() else None
        except Exception:
            recordException('classes/_api.py:432', None)
            instance = None
        return instance


    @staticmethod
    def httpRequest(dest: str, data=None, headers=None, method: str = 'POST', timeout: float = 60.0, app=None, owner=None, request=None, caller: str = EMPTY_STRING, description: str = EMPTY_STRING):
        target_url = str(dest or EMPTY_STRING).strip()
        if not target_url:
            raise RuntimeError('empty request destination')
        target_app = Api.resolveApp(app=app, owner=owner, request=request)
        connections = Api.connections(target_app) if hasattr(Api, 'connections') else None
        caller_text = str(caller or EMPTY_STRING).strip() or Api.callerLabel(owner=owner, request=request, fallback=str(description or EMPTY_STRING))
        description_text = str(description or EMPTY_STRING).strip()
        if connections is not None:
            return connections.send(target_url, data, headers=headers or {}, method=str(method or 'POST').upper(), timeout=max(0.25, float(timeout or 60.0)), caller=caller_text, description=description_text)
        request_data = data
        if isinstance(data, dict):
            request_data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        elif isinstance(data, str):
            request_data = data.encode('utf-8', 'replace')
        req = urllib.request.Request(target_url, data=request_data, headers=dict(headers or {}), method=str(method or 'POST').upper())
        started = time.time()
        with urllib.request.urlopen(req, timeout=max(0.25, float(timeout or 60.0))) as response:
            body = response.read()
            status_text = str(getattr(response, 'status', getattr(response, 'code', 200)))
            response_headers = dict(getattr(response, 'headers', {}) or {})
        roundtrip_microtime = float((time.time() - started) * 1000000.0)
        if target_app is not None and hasattr(target_app, 'writeTrafficRowToDB'):
            try:
                preview_text = body.decode('utf-8', 'replace') if body else EMPTY_STRING
                if len(preview_text) > 160:
                    preview_text = preview_text[:160] + '...'
                target_app.writeTrafficRowToDB(
                    headersText=json.dumps(dict(headers or {}), ensure_ascii=False, default=str),
                    dataText=(json.dumps(data, ensure_ascii=False, default=str) if isinstance(data, dict) else str(data or EMPTY_STRING)),
                    statusText=status_text,
                    errorText=EMPTY_STRING,
                    lengthValue=len(body),
                    destinationText=target_url,
                    roundtripMicrotime=roundtrip_microtime,
                    callerText=caller_text,
                    responsePreviewText=preview_text,
                )
            except Exception:
                recordException('classes/_api.py:476', None)
                pass
        return {
            'ok': True,
            'status': status_text,
            'response_headers': response_headers,
            'response_bytes': body,
            'response_text': body.decode('utf-8', 'replace'),
            'length': len(body),
            'destination': target_url,
            'roundtrip_microtime': roundtrip_microtime,
            'caller': caller_text,
        }


    @staticmethod
    def jsonRequest(dest: str, payload=None, headers=None, method: str = 'POST', timeout: float = 60.0, app=None, owner=None, request=None, caller: str = EMPTY_STRING, description: str = EMPTY_STRING):
        header_map = dict(headers or {})
        header_map.setdefault('Content-Type', 'application/json')
        response = httpRequest(dest, data=payload, headers=header_map, method=method, timeout=timeout, app=app, owner=owner, request=request, caller=caller, description=description)
        text_value = str(response.get('response_text', EMPTY_STRING) or EMPTY_STRING)
        parsed = json.loads(text_value or '{}') if text_value.strip() else {}
        return objectifyApi(parsed)


    @staticmethod
    def httpBytes(dest: str, headers=None, method: str = 'GET', timeout: float = 60.0, app=None, owner=None, request=None, caller: str = EMPTY_STRING, description: str = EMPTY_STRING):
        response = httpRequest(dest, data=None, headers=headers or {}, method=method, timeout=timeout, app=app, owner=owner, request=request, caller=caller, description=description)
        return bytes(response.get('response_bytes', b'') or b'')


    @staticmethod
    def openAiResponsesCreate(api_key: str, payload: dict, app=None, owner=None, request=None):
        headers = {'Authorization': f'Bearer {str(api_key or EMPTY_STRING)}', 'Content-Type': 'application/json'}
        return jsonRequest('https://api.openai.com/v1/responses', payload=payload, headers=headers, method='POST', timeout=240.0, app=app, owner=owner, request=request, description='openai responses.create')


    @staticmethod
    def openAiContainerFileContent(api_key: str, container_id: str, file_id: str, app=None, owner=None, request=None) -> bytes:
        headers = {'Authorization': f'Bearer {str(api_key or EMPTY_STRING)}'}
        url = f'https://api.openai.com/v1/containers/{urllib.parse.quote(str(container_id or EMPTY_STRING), safe="")}/files/{urllib.parse.quote(str(file_id or EMPTY_STRING), safe="")}/content'
        return httpBytes(url, headers=headers, method='GET', timeout=120.0, app=app, owner=owner, request=request, description='openai container file download')


    @staticmethod
    def openAiImagesGenerate(api_key: str, payload: dict, app=None, owner=None, request=None):
        headers = {'Authorization': f'Bearer {str(api_key or EMPTY_STRING)}', 'Content-Type': 'application/json'}
        return jsonRequest('https://api.openai.com/v1/images/generations', payload=payload, headers=headers, method='POST', timeout=240.0, app=app, owner=owner, request=request, description='openai images.generate')


    @staticmethod
    def azureOpenAiChatCompletions(endpoint: str, api_key: str, payload: dict, app=None, owner=None, request=None):
        headers = {'api-key': str(api_key or EMPTY_STRING), 'Content-Type': 'application/json'}
        base = azureOpenAIApiBase(endpoint)
        return jsonRequest(base + '/chat/completions', payload=payload, headers=headers, method='POST', timeout=240.0, app=app, owner=owner, request=request, description='azure openai chat.completions')


    @staticmethod
    def azureOpenAiResponsesCreate(endpoint: str, api_key: str, payload: dict, app=None, owner=None, request=None):
        headers = {'api-key': str(api_key or EMPTY_STRING), 'Content-Type': 'application/json'}
        base = azureOpenAIApiBase(endpoint)
        return jsonRequest(base + '/responses', payload=payload, headers=headers, method='POST', timeout=240.0, app=app, owner=owner, request=request, description='azure openai responses.create')


    @staticmethod
    def azureOpenAiContainerFileContent(endpoint: str, api_key: str, container_id: str, file_id: str, app=None, owner=None, request=None) -> bytes:
        headers = {'api-key': str(api_key or EMPTY_STRING)}
        base = azureOpenAIApiBase(endpoint)
        url = (
            base
            + '/containers/'
            + urllib.parse.quote(str(container_id or EMPTY_STRING), safe='')
            + '/files/'
            + urllib.parse.quote(str(file_id or EMPTY_STRING), safe='')
            + '/content'
        )
        return httpBytes(url, headers=headers, method='GET', timeout=120.0, app=app, owner=owner, request=request, description='azure openai container file download')


    @staticmethod
    def geminiGenerateContent(api_key: str, model_name: str, contents, system_prompt: str = EMPTY_STRING, tools=None, response_modalities=None, app=None, owner=None, request=None):
        payload = {'contents': plainifyApi(contents)}
        if tools:
            payload['tools'] = plainifyApi(tools)
        if system_prompt:
            payload['systemInstruction'] = {'parts': [{'text': str(system_prompt or EMPTY_STRING)}]}
        if response_modalities:
            payload['generationConfig'] = {'responseModalities': list(response_modalities)}
        headers = {'Content-Type': 'application/json'}
        model_text = str(model_name or EMPTY_STRING).strip()
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model_text, safe="")}:generateContent?key=' + urllib.parse.quote(str(api_key or EMPTY_STRING), safe='')
        return jsonRequest(url, payload=payload, headers=headers, method='POST', timeout=240.0, app=app, owner=owner, request=request, description='gemini generateContent')


    @staticmethod
    def anthropicHeaders(api_key: str, beta_headers=None) -> dict:
        headers = {
            'x-api-key': str(api_key or EMPTY_STRING),
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
        }
        betas = [str(item or EMPTY_STRING).strip() for item in list(beta_headers or []) if str(item or EMPTY_STRING).strip()]
        if betas:
            headers['anthropic-beta'] = ','.join(betas)
        return headers


    @staticmethod
    def anthropicMessagesCreate(api_key: str, payload: dict, beta_headers=None, app=None, owner=None, request=None):
        return jsonRequest('https://api.anthropic.com/v1/messages', payload=payload, headers=anthropicHeaders(api_key, beta_headers=beta_headers), method='POST', timeout=240.0, app=app, owner=owner, request=request, description='anthropic messages.create')


    @staticmethod
    def anthropicFileMetadata(api_key: str, file_id: str, beta_headers=None, app=None, owner=None, request=None):
        url = 'https://api.anthropic.com/v1/files/' + urllib.parse.quote(str(file_id or EMPTY_STRING), safe='')
        response = httpRequest(url, data=None, headers=anthropicHeaders(api_key, beta_headers=beta_headers), method='GET', timeout=120.0, app=app, owner=owner, request=request, description='anthropic file metadata')
        text_value = str(response.get('response_text', EMPTY_STRING) or EMPTY_STRING)
        return objectifyApi(json.loads(text_value or '{}') if text_value.strip() else {})


    @staticmethod
    def anthropicFileDownload(api_key: str, file_id: str, beta_headers=None, app=None, owner=None, request=None) -> bytes:
        url = 'https://api.anthropic.com/v1/files/' + urllib.parse.quote(str(file_id or EMPTY_STRING), safe='') + '/download'
        return httpBytes(url, headers=anthropicHeaders(api_key, beta_headers=beta_headers), method='GET', timeout=120.0, app=app, owner=owner, request=request, description='anthropic file download')



# Module-level aliases keep legacy static methods working after this module was split
# out of the old monolithic cutiepy.py file. Methods above intentionally call these
# names as globals, so bind them here to the canonical Api staticmethods.
_API_ALIAS_NAMES = ('plainifyApi', 'objectifyApi', 'httpRequest', 'jsonRequest', 'httpBytes', 'anthropicHeaders')
(plainifyApi, objectifyApi, httpRequest, jsonRequest, httpBytes, anthropicHeaders) = (getattr(Api, _name) for _name in _API_ALIAS_NAMES)
