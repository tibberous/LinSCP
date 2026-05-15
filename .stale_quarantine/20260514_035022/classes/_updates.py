#!/usr/bin/env python3
from __future__ import annotations
import json as _json
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from ._fallbacks import FallbackContainer

class Updates(FallbackContainer):
    @staticmethod
    def _httpJson(url: str, payload=None, headers=None, method: str = 'POST', timeout: int = 60, **_kwargs) -> dict:
        import urllib.request as _ur
        import urllib.error as _ue
        body = _json.dumps(payload or {}).encode('utf-8')
        req = _ur.Request(url, data=body, headers={**{'Content-Type': 'application/json'}, **(headers or {})}, method=method)
        try:
            with _ur.urlopen(req, timeout=timeout) as resp:
                return _json.loads(resp.read().decode('utf-8', 'replace'))
        except _ue.HTTPError as err:
            body_text = err.read().decode('utf-8', 'replace') if hasattr(err, 'read') else str(err)
            raise RuntimeError(f'HTTP {err.code}: {body_text}')
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return {}

    @staticmethod
    def ollamaListInstalledModels(app=None, allowNetwork: bool = True, forceRefresh: bool = False) -> list[str]:
        import time as _time
        import urllib.request as _ur
        cache = Updates._ollamaModelCache
        if not forceRefresh and cache['models'] and (_time.monotonic() - cache['ts']) < 30.0:
            return list(cache['models'])
        if not allowNetwork:
            return list(cache['models'])
        try:
            host = 'http://localhost:11434'
            if app is not None:
                try:
                    from .._config import Config  # type: ignore[import]
                    host = str(Config.loadRuntimeSettingsFile().get('settings', {}).get('ollama_host', host) or host)
                except Exception:
                    pass
            with _ur.urlopen(host.rstrip('/') + '/api/tags', timeout=4) as resp:
                data = _json.loads(resp.read().decode('utf-8', 'replace'))
            models = [str(m.get('name', '') or '') for m in list(data.get('models', []) or [])]
            models = [m for m in models if m]
            if models:
                cache['models'] = models
                cache['ts'] = _time.monotonic()
            return models
        except Exception:
            return list(cache['models'])

    _ollamaModelCache: dict = {'models': [], 'ts': 0.0}

_httpJson = Updates._httpJson
ollamaListInstalledModels = Updates.ollamaListInstalledModels
