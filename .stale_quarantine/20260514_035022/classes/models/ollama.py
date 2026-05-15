#!/usr/bin/env python3
from __future__ import annotations

import os
import shutil
import subprocess
from classes._process import lifecycleSubprocessRun
import sys
import time
from pathlib import Path

from .base import EMPTY_STRING, JsonDict, ModelCore, ModelDefinitionCore, Rows, dedupe_rows, http_exchange


class Registry:
    """Small Windows registry reader used by Ollama discovery.

    readKey("") returns the default value for the key, matching the launcher
    convention the user asked for. On non-Windows platforms it returns ''.
    """

    def __init__(self, root: str = 'HKCU', path: str = ''):
        self.root = str(root or 'HKCU').upper()
        self.path = str(path or '')

    def _root_handle(self):
        if sys.platform != 'win32':
            return None
        try:
            import winreg  # type: ignore
            return getattr(winreg, self.root, winreg.HKEY_CURRENT_USER)
        except Exception:
            return None

    def readKey(self, name: str = EMPTY_STRING) -> str:
        if sys.platform != 'win32':
            return EMPTY_STRING
        try:
            import winreg  # type: ignore
            root = self._root_handle()
            if root is None:
                return EMPTY_STRING
            with winreg.OpenKey(root, self.path) as key:
                value, _kind = winreg.QueryValueEx(key, str(name or EMPTY_STRING))
                return str(value or EMPTY_STRING).strip()
        except Exception:
            return EMPTY_STRING
        # Explicit fallthrough fallback for strict detector/runtime clarity.
        return EMPTY_STRING if 'EMPTY_STRING' in globals() else ''


class OllamaRuntime:
    DEFAULT_HOST = 'http://127.0.0.1:11434'
    DEFAULT_PORTS = (11434,)

    def __init__(self, values: dict[str, object] | None = None, *, trace=None):
        self.values = values if isinstance(values, dict) else {}
        self.trace = trace
        self.exePath = str(self.values.get('ollama_executable') or self.values.get('ollama_exe') or EMPTY_STRING).strip()
        self.host = self.normalizeHost(str(self.values.get('ollama_host') or os.environ.get('OLLAMA_HOST') or self.DEFAULT_HOST))

    def log(self, message: str) -> None:
        if callable(self.trace):
            try:
                self.trace(str(message))
                return
            except Exception:
                pass
        print(str(message), flush=True)

    @classmethod
    def normalizeHost(cls, host: str | None) -> str:
        text = str(host or EMPTY_STRING).strip()
        if text.lower() in {'', 'http', 'https', 'http:', 'https:', 'http://', 'https://'}:
            text = cls.DEFAULT_HOST
        if text.startswith('http://http://') or text.startswith('https://https://') or text.startswith('http://https://'):
            text = text.split('://', 1)[1]
        if not text.startswith(('http://', 'https://')):
            text = 'http://' + text
        # Reject malformed host-only junk such as http://http from bad env/config.
        if text.rstrip('/').lower() in {'http://http', 'http://https', 'https://http', 'https://https'}:
            text = cls.DEFAULT_HOST
        return text.rstrip('/')

    def configuredHost(self) -> str:
        self.host = self.normalizeHost(self.values.get('ollama_host') or os.environ.get('OLLAMA_HOST') or self.host or self.DEFAULT_HOST)
        return self.host

    def ping(self, host: str | None = None, *, timeout: float = 2.0) -> bool:
        target = self.normalizeHost(host or self.configuredHost())
        result = http_exchange(target + '/api/version', timeout=timeout)
        ok = bool(result.get('ok'))
        self.log(f'[TRACE:ollama] ping host={target} ok={int(ok)}')
        return ok

    def _candidateHostsFromSocketTools(self) -> list[str]:
        candidates: list[str] = []
        try:
            if os.name != 'nt':
                for cmd in (['ss', '-ltnp'], ['netstat', '-ltnp']):
                    exe = shutil.which(cmd[0])
                    if not exe:
                        continue
                    try:
                        out = lifecycleSubprocessRun(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=2).stdout
                    except Exception:
                        continue
                    for line in str(out or '').splitlines():
                        low = line.lower()
                        if 'ollama' not in low and ':11434' not in low:
                            continue
                        for host in ('127.0.0.1', 'localhost', '0.0.0.0'):
                            if f'{host}:11434' in low or ':11434' in low:
                                candidates.append('http://127.0.0.1:11434')
                                break
            else:
                # Avoid the old PowerShell Get-Process probe here.  On some
                # Windows builds it can hang inside subprocess.communicate and
                # spam the terminal with TimeoutExpired tracebacks before the GUI.
                # A bounded tasklist/netstat probe is enough; the normal HTTP ping
                # remains the source of truth for Ollama readiness.
                tasklist = shutil.which('tasklist') or 'tasklist'
                try:
                    out = lifecycleSubprocessRun([tasklist, '/FI', 'IMAGENAME eq ollama.exe', '/FO', 'CSV', '/NH'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=2).stdout
                    if 'ollama.exe' in str(out or '').lower():
                        candidates.append('http://127.0.0.1:11434')
                except subprocess.TimeoutExpired:
                    self.log('[TRACE:ollama] tasklist process probe timed out; skipping process probe')
                except Exception as probe_error:
                    self.log(f'[TRACE:ollama] tasklist process probe skipped: {type(probe_error).__name__}: {probe_error}')
                try:
                    out = lifecycleSubprocessRun(['netstat', '-ano'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=2).stdout
                    for line in str(out or '').splitlines():
                        if ':11434' in line and 'LISTEN' in line.upper():
                            candidates.append('http://127.0.0.1:11434')
                            break
                except subprocess.TimeoutExpired:
                    self.log('[TRACE:ollama] netstat probe timed out; skipping socket probe')
                except Exception as socket_error:
                    self.log(f'[TRACE:ollama] netstat socket probe skipped: {type(socket_error).__name__}: {socket_error}')
        except Exception as error:
            self.log(f'[WARN:ollama] socket discovery failed {type(error).__name__}: {error}')
        return candidates

    def discoverServerURL(self) -> str:
        candidates = [self.configuredHost(), os.environ.get('OLLAMA_HOST', EMPTY_STRING), self.DEFAULT_HOST]
        for port in self.DEFAULT_PORTS:
            candidates.extend([f'http://127.0.0.1:{port}', f'http://localhost:{port}'])
        candidates.extend(self._candidateHostsFromSocketTools())
        seen: set[str] = set()
        for raw in candidates:
            if not raw:
                continue
            host = self.normalizeHost(str(raw))
            if host in seen:
                continue
            seen.add(host)
            self.log(f'[TRACE:ollama] discover.server candidate={host}')
            if self.ping(host):
                self.host = host
                self.values['ollama_host'] = host
                self.log(f'[TRACE:ollama] discover.server selected={host}')
                return host
        self.host = self.configuredHost()
        self.log(f'[TRACE:ollama] discover.server default={self.host}')
        return self.host

    def discoverURLandPort(self) -> str:
        return self.discoverServerURL()

    def _registryExecutableCandidates(self) -> list[str]:
        if sys.platform != 'win32':
            return []
        paths = []
        registry_paths = [
            ('HKCU', r'Software\Microsoft\Windows\CurrentVersion\App Paths\ollama.exe'),
            ('HKLM', r'Software\Microsoft\Windows\CurrentVersion\App Paths\ollama.exe'),
            ('HKCU', r'Software\Ollama'),
            ('HKLM', r'Software\Ollama'),
        ]
        for root, key_path in registry_paths:
            reg = Registry(root, key_path)
            for name in (EMPTY_STRING, 'Path', 'InstallLocation'):
                value = reg.readKey(name)
                if not value:
                    continue
                p = Path(value)
                if p.is_dir():
                    paths.append(str(p / 'ollama.exe'))
                else:
                    paths.append(str(p))
        return paths

    def _programFilesExecutableCandidates(self) -> list[str]:
        candidates = []
        if sys.platform == 'win32':
            for env_name in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
                base = os.environ.get(env_name)
                if base:
                    candidates.extend([
                        str(Path(base) / 'Ollama' / 'ollama.exe'),
                        str(Path(base) / 'Programs' / 'Ollama' / 'ollama.exe'),
                    ])
        else:
            candidates.extend(['/usr/local/bin/ollama', '/usr/bin/ollama', '/opt/homebrew/bin/ollama', '/opt/ollama/ollama'])
        return candidates

    def discoverExecutable(self) -> str:
        candidates = []
        configured = str(self.values.get('ollama_executable') or self.values.get('ollama_exe') or os.environ.get('OLLAMA_EXE') or EMPTY_STRING).strip()
        if configured:
            candidates.append(configured)
        path_hit = shutil.which('ollama')
        if path_hit:
            candidates.append(path_hit)
        candidates.extend(self._registryExecutableCandidates())
        candidates.extend(self._programFilesExecutableCandidates())
        seen: set[str] = set()
        for raw in candidates:
            if not raw:
                continue
            path = str(Path(raw).expanduser())
            low = path.lower()
            if low in seen:
                continue
            seen.add(low)
            exists = Path(path).exists()
            self.log(f'[TRACE:ollama] discover.exe candidate={path} exists={int(exists)}')
            if exists or shutil.which(path):
                self.exePath = path
                self.values['ollama_executable'] = path
                self.log(f'[TRACE:ollama] discover.exe selected={path}')
                return path
        self.log('[WARN:ollama] discover.exe selected=<not-found>')
        self.exePath = EMPTY_STRING
        return EMPTY_STRING

    def executable(self) -> str:
        if self.exePath:
            return self.exePath
        return self.discoverExecutable()

    def start(self, *, waitSeconds: float = 15.0) -> str:
        host = self.discoverServerURL()
        if self.ping(host):
            self.log(f'[TRACE:ollama] start already-running host={host}')
            return host
        exe = self.discoverExecutable()
        if not exe:
            self.log('[WARN:ollama] Ollama executable was not found. Install Ollama or set OLLAMA_EXE/config [ollama] executable.')
            return host
        try:
            cmd = [exe, 'serve']
            self.log(f'[TRACE:ollama] start command={cmd!r} host={host}')
            kwargs = {'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'stdin': subprocess.DEVNULL}
            if os.name == 'nt':
                kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            else:
                kwargs['start_new_session'] = True
            proc = subprocess.Popen(cmd, **kwargs)  # lifecycle-bypass-ok external daemon, Phase-owned caller starts this runtime
            self.log(f'[TRACE:ollama] start pid={getattr(proc, "pid", 0) or 0}')
        except Exception as error:
            self.log(f'[WARN:ollama] Failed to launch ollama serve: {type(error).__name__}: {error}')
            return host
        deadline = time.time() + float(waitSeconds or 15.0)
        while time.time() < deadline:
            host = self.discoverServerURL()
            if self.ping(host):
                self.log(f'[TRACE:ollama] start ready host={host}')
                return host
            time.sleep(0.5)
        self.log(f'[WARN:ollama] start timeout host={host}')
        return host

    def ensureRunning(self, *, startIfNeeded: bool = True, waitSeconds: float = 15.0) -> str:
        host = self.discoverServerURL()
        if self.ping(host):
            return host
        if startIfNeeded:
            return self.start(waitSeconds=waitSeconds)
        return host

    def version(self, *, startIfNeeded: bool = True) -> str:
        host = self.ensureRunning(startIfNeeded=startIfNeeded)
        result = http_exchange(host + '/api/version', timeout=5.0)
        data = result.get('json')
        if isinstance(data, dict):
            return str(data.get('version') or EMPTY_STRING).strip()
        return EMPTY_STRING

    def listModels(self, *, startIfNeeded: bool = True) -> Rows:
        host = self.ensureRunning(startIfNeeded=startIfNeeded)
        result = http_exchange(host + '/api/tags', timeout=10.0)
        data = result.get('json')
        items = data.get('models', []) if isinstance(data, dict) else []
        rows: Rows = []
        for item in list(items or []):
            if isinstance(item, dict):
                name = str(item.get('name') or item.get('model') or EMPTY_STRING).strip()
                if name:
                    rows.append({'display_name': name, 'api_string': name, 'source': 'ollama:/api/tags'})
        return dedupe_rows('ollama', rows, source='ollama:/api/tags')

    def getInstalledModels(self, *, startIfNeeded: bool = True) -> Rows:
        return self.listModels(startIfNeeded=startIfNeeded)

    def getInstalledModel(self, index: int = 0, *, startIfNeeded: bool = True) -> str:
        rows = self.listModels(startIfNeeded=startIfNeeded)
        if not rows:
            return EMPTY_STRING
        safe_index = max(0, min(int(index or 0), len(rows) - 1))
        return str(rows[safe_index].get('api_string') or EMPTY_STRING)

    def discover(self) -> dict[str, object]:
        self.log('[TRACE:ollama] discover begin')
        exe = self.discoverExecutable()
        host = self.ensureRunning(startIfNeeded=True)
        rows = self.listModels(startIfNeeded=False)
        info = {'provider': 'ollama', 'host': host, 'exePath': exe, 'version': self.version(startIfNeeded=False), 'models': rows, 'model_count': len(rows)}
        self.log(f'[TRACE:ollama] discover complete host={host} exePath={exe or "<not-found>"} model_count={len(rows)}')
        return info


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

    def buildGenerateRequest(self, model: str, message: str, host: str | None = None) -> tuple[str, dict[str, str], JsonDict]:
        target = OllamaRuntime.normalizeHost(host or self.runtime().ensureRunning(startIfNeeded=True))
        return target + '/api/generate', {'Content-Type': 'application/json'}, {'model': str(model or EMPTY_STRING).strip(), 'prompt': str(message or EMPTY_STRING), 'stream': False}


class OllamaDiscoverInstalledModelsDefinition(ModelDefinitionCore):
    provider_key = 'ollama'
    display_name = 'Ollama discover installed models'
    api_string = 'discover-ollama-models'
    source = 'prompt'
    is_default = True


class OllamaExactInstalledModelDefinition(ModelDefinitionCore):
    provider_key = 'ollama'
    display_name = 'Ollama exact installed model id'
    api_string = 'enter-ollama-model'
    source = 'prompt'


OLLAMA_MODEL_CLASSES = (OllamaDiscoverInstalledModelsDefinition, OllamaExactInstalledModelDefinition)

__all__ = ['Registry', 'OllamaRuntime', 'OllamaModelCore', 'OllamaDiscoverInstalledModelsDefinition', 'OllamaExactInstalledModelDefinition', 'OLLAMA_MODEL_CLASSES']
