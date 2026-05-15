#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import json, os, sys, time, traceback, subprocess, shutil, platform
from pathlib import Path
try:
    from File import File
except Exception:
    File = None
from ._fallbacks import FallbackContainer, EMPTY_STRING, warnRuntime, ucwords

TODO_STATUS_OPTIONS = ('pending', 'active', 'done', 'blocked')
_dbWarnCache = set()

class _Record:
    def __init__(self, **values):
        for key, value in values.items():
            setattr(self, key, value)


class _Repository:
    def __init__(self, name: str = EMPTY_STRING):
        self.name = name
        self._rows: list[_Record] = []
        self._nextId = 1
    def load(self, *args, **kwargs): return []
    def loadLatest(self, limit=100, *args, **kwargs):
        try:
            limit_value = max(0, int(limit or 100))
        except Exception:
            recordException('classes/_db.py:26', None)
            limit_value = 100
        rows = list(self._rows)[-limit_value:] if limit_value else []
        rows.reverse()
        return rows
    def all(self, *args, **kwargs): return list(self._rows)
    def get(self, *args, **kwargs):
        rowId = kwargs.get('rowId') or kwargs.get('id') or (args[0] if args else None)
        for row in self._rows:
            if getattr(row, 'id', None) == rowId:
                return row
        return None
    def save(self, *args, **kwargs): return None
    def replaceAll(self, *args, **kwargs): return []
    def delete(self, *args, **kwargs): return False
    def insert(self, **kwargs):
        row = _Record(id=self._nextId, **kwargs)
        self._nextId += 1
        self._rows.append(row)
        return row.id
    def updateStatus(self, rowId=None, status=EMPTY_STRING, exitedAt=None, runtimeSeconds=None, error=None, **kwargs):
        row = self.get(rowId=rowId)
        if row is None:
            return None
        if status:
            row.status = status
        if exitedAt is not None:
            row.exitedAt = exitedAt
        if runtimeSeconds is not None:
            row.runtimeSeconds = runtimeSeconds
        if error is not None:
            row.error = error
        for key, value in kwargs.items():
            setattr(row, key, value)
        return row
    def errored(self, *args, **kwargs):
        return [row for row in self._rows if str(getattr(row, 'status', EMPTY_STRING) or EMPTY_STRING).lower() in {'error', 'errored', 'faulted', 'timeout'}]
    def allRunning(self, *args, **kwargs):
        return [row for row in self._rows if str(getattr(row, 'status', EMPTY_STRING) or EMPTY_STRING).lower() == 'running']
    def markErrored(self, *args, **kwargs):
        return self.updateStatus(status='errored', *args, **kwargs)
    def createOrUpdate(self, *args, **kwargs): return None
    def backfillMissingOwners(self, default_owner='local', *args, **kwargs):
        count = 0
        for row in self._rows:
            if not str(getattr(row, 'owner', '') or '').strip():
                row.owner = str(default_owner or 'local')
                count += 1
        return count

class DatabaseService:
    def __init__(self, *args, **kwargs):
        for name in ('models','settings','prompts','promptHistory','promptMacros','tasks','workflows','workflowSteps','snapshots','messages','shellCommands','knowledge','processes','debuggerProcesses'):
            setattr(self, name, _Repository(name))

_SERVICE = DatabaseService()

class Db(FallbackContainer):
    DatabaseService = DatabaseService
    RepositoryBase = _Repository
    TODO_STATUS_OPTIONS = TODO_STATUS_OPTIONS

    @staticmethod
    def dbService(*args, **kwargs):
        return _SERVICE
    @staticmethod
    def dbWarn(label: str, error=None):
        key = (str(label), str(type(error).__name__ if error else EMPTY_STRING), str(error or EMPTY_STRING))
        if key in _dbWarnCache:
            return
        _dbWarnCache.add(key)
        warnRuntime(label, error)
    @staticmethod
    def formatApiWarning(name=EMPTY_STRING, error=None, authCode=EMPTY_STRING, *args, **kwargs):
        label = str(name or 'API').strip()
        err_text = str(error or EMPTY_STRING).strip()
        if not err_text and error is not None:
            err_text = f'{type(error).__name__}'
        if authCode:
            return f'{label}: {err_text} (auth={authCode})' if err_text else f'{label}: auth error (auth={authCode})'
        return f'{label}: {err_text}' if err_text else f'{label}: unknown error'
    @staticmethod
    def isRateLimitedError(error): return 'rate' in str(error or EMPTY_STRING).lower()
    @staticmethod
    def isTransientSendError(error): return False
    @staticmethod
    def retryDelay(*args, **kwargs): return 1.0
    @staticmethod
    def normalizeTodoStatusType(value):
        text = str(value or 'pending').strip().lower()
        return text if text in TODO_STATUS_OPTIONS else 'pending'
    @staticmethod
    def checkForUpdate(*args, **kwargs): return None
    @staticmethod
    def downloadUpdateZip(*args, **kwargs): return None
    @staticmethod
    def applyDownloadedUpdate(*args, **kwargs): return False
    @staticmethod
    def readFileForApi(path, *args, **kwargs):
        try: return File(path).readBytes() if File is not None else Path(path).read_bytes()
        except Exception:
            recordException('classes/_db.py:119', None)
            return b''
    @staticmethod
    def saveInstalledInfo(*args, **kwargs): return None
    @staticmethod
    def attachmentsToGemini(*args, **kwargs): return []
    @staticmethod
    def geminiExtractFileOutputs(*args, **kwargs): return []
    @staticmethod
    def attachmentsToClaude(*args, **kwargs): return []
    @staticmethod
    def traceShellCommand(label=EMPTY_STRING, message=EMPTY_STRING, **kwargs):
        try:
            details = ' '.join(f'{k}={v}' for k, v in sorted((kwargs or {}).items()))
            line = f'[TRACE:shell-tool] {label} {message} {details}'.strip()
            root = Path(__file__).resolve().parent.parent
            trace_path = root / 'trace.log'
            if File is not None:
                File(trace_path).appendText(line.rstrip('\r\n') + '\n')
            else:
                with trace_path.open('a', encoding='utf-8', errors='replace') as fh:
                    fh.write(line.rstrip('\r\n') + '\n')
        except Exception:
            recordException('classes/_db.py:traceShellCommand', None)
        return None

    @staticmethod
    def logShellCommand(command=EMPTY_STRING, output=EMPTY_STRING, exitCode=0, provider_name=EMPTY_STRING, **kwargs):
        try:
            repo = getattr(Db.dbService(), 'shellCommands', None)
            if repo is not None and hasattr(repo, 'insert'):
                repo.insert(command=str(command or EMPTY_STRING), output=str(output or EMPTY_STRING), exitCode=int(exitCode or 0), provider=str(provider_name or EMPTY_STRING), createdAt=time.time())
        except Exception:
            recordException('classes/_db.py:logShellCommand', None)
        return None

    @staticmethod
    def _calculatorCommand():
        system = platform.system().lower()
        if system.startswith('win'):
            return ['cmd.exe', '/c', 'start', '', 'calc.exe']
        if system == 'darwin':
            return ['open', '-a', 'Calculator']
        for candidate in ('gnome-calculator', 'kcalc', 'xcalc'):
            exe = shutil.which(candidate)
            if exe:
                return [exe]
        return []

    @staticmethod
    def _normalizeLocalCommand(command):
        text = str(command or EMPTY_STRING).strip()
        lowered = text.lower().strip()
        for prefix in ('run ', 'open ', 'launch ', 'start '):
            if lowered.startswith(prefix):
                lowered = lowered[len(prefix):].strip()
        if lowered in {'calc', 'calculator', 'calc.exe'}:
            return Db._calculatorCommand(), 'calculator'
        if not text:
            return [], 'empty'
        if platform.system().lower().startswith('win'):
            return ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', text], 'shell'
        return ['/bin/sh', '-lc', text], 'shell'

    @staticmethod
    def executeLocalRunCommand(command=EMPTY_STRING, *args, **kwargs):
        provider_name = str(kwargs.get('provider_name', kwargs.get('provider', EMPTY_STRING)) or EMPTY_STRING)
        timeout = max(1, int(kwargs.get('timeout', 60) or 60))
        run_as = str(kwargs.get('run_as', kwargs.get('runAs', 'user')) or 'user').strip().lower()
        cmd_text = str(command or kwargs.get('command', EMPTY_STRING) or EMPTY_STRING).strip()
        Db.traceShellCommand('request', cmd_text, provider=provider_name, run_as=run_as)
        argv, kind = Db._normalizeLocalCommand(cmd_text)
        if not argv:
            result = 'Local tool failed: missing command.' if kind == 'empty' else 'Local tool failed: no runnable command was found.'
            Db.logShellCommand(cmd_text, result, 2, provider_name=provider_name)
            return result
        try:
            creationflags = 0; startupinfo = None
            if platform.system().lower().startswith('win'):
                creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                try:
                    startupinfo = subprocess.STARTUPINFO(); startupinfo.dwFlags |= getattr(subprocess, 'STARTF_USESHOWWINDOW', 1); startupinfo.wShowWindow = 0
                except Exception:
                    startupinfo = None
            proc = managedSubprocessRun(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', timeout=timeout, creationflags=creationflags, startupinfo=startupinfo, check=False)
            exit_code = int(proc.returncode or 0)
            pieces = [x for x in (str(proc.stdout or EMPTY_STRING).strip(), ('[stderr] ' + str(proc.stderr or EMPTY_STRING).strip()) if str(proc.stderr or EMPTY_STRING).strip() else EMPTY_STRING) if x]
            if not pieces:
                pieces = [f'Command completed with exit code {exit_code}.']
            result = '\n'.join(pieces)
            if exit_code != 0:
                result = f'Command failed with exit code {exit_code}.\n{result}'
            Db.logShellCommand(cmd_text, result, exit_code, provider_name=provider_name)
            Db.traceShellCommand('complete', cmd_text, provider=provider_name, exit_code=exit_code)
            return result
        except subprocess.TimeoutExpired:
            result = f'Local tool timed out after {timeout} second(s): {cmd_text}'
            Db.logShellCommand(cmd_text, result, 124, provider_name=provider_name)
            return result
        except Exception as error:
            recordException('classes/_db.py:executeLocalRunCommand', error)
            result = f'Local tool failed: {type(error).__name__}: {error}'
            Db.logShellCommand(cmd_text, result, 1, provider_name=provider_name)
            return result
    @staticmethod
    def refreshRuntimeSettings(*args, **kwargs): return {}
    @staticmethod
    def reloadRuntimeGlobals(*args, **kwargs):
        try:
            import sys
            for mod_name in list(sys.modules):
                mod = sys.modules.get(mod_name)
                instance = getattr(mod, 'CUTIEPY_INSTANCE', None)
                if instance is None:
                    continue
                fn = getattr(instance, 'refreshRuntimeConfig', None)
                if callable(fn):
                    fn()
                    return {}
        except Exception:
            recordException('classes/_db.py:reloadRuntimeGlobals', None)
        return {}
    @staticmethod
    def settingsGet(key, default=EMPTY_STRING, *args, **kwargs): return default
    @staticmethod
    def _runtimeStorePath():
        raw = str(os.environ.get('CUTIEPY_RUNTIME_STORE_PATH') or os.environ.get('CUTIEPY_SAVED_PROMPTS_PATH') or EMPTY_STRING).strip()
        if raw:
            return Path(raw).expanduser()
        return Path(__file__).resolve().parent.parent / 'data' / 'cutiepy_runtime_store.json'

    @staticmethod
    def _loadRuntimeStore():
        path = Db._runtimeStorePath()
        try:
            if not path.exists():
                return {'prompts': [], 'prompt_history': {}, 'prompt_macros': []}
            text = path.read_text(encoding='utf-8', errors='replace')
            payload = json.loads(text or '{}')
            if not isinstance(payload, dict):
                payload = {}
            payload.setdefault('prompts', [])
            payload.setdefault('prompt_history', {})
            payload.setdefault('prompt_macros', [])
            return payload
        except Exception:
            recordException('classes/_db.py:loadRuntimeStore', None)
            return {'prompts': [], 'prompt_history': {}, 'prompt_macros': []}

    @staticmethod
    def _saveRuntimeStore(payload):
        path = Db._runtimeStorePath()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(payload or {}, indent=2, ensure_ascii=False, sort_keys=True)
            path.write_text(text + '\n', encoding='utf-8')
            return True
        except Exception:
            recordException('classes/_db.py:saveRuntimeStore', None)
            return False

    @staticmethod
    def promptMacrosLoad(*args, **kwargs):
        payload = Db._loadRuntimeStore()
        rows = payload.get('prompt_macros', [])
        return rows if isinstance(rows, list) else []

    @staticmethod
    def promptMacrosReplaceAll(rows=None, *args, **kwargs):
        payload = Db._loadRuntimeStore()
        payload['prompt_macros'] = list(rows or [])
        Db._saveRuntimeStore(payload)
        return payload['prompt_macros']

    @staticmethod
    def promptHistoryLoad(source=EMPTY_STRING, limit=200, *args, **kwargs):
        payload = Db._loadRuntimeStore()
        source_key = str(source or 'default')
        history = payload.get('prompt_history', {})
        rows = history.get(source_key, []) if isinstance(history, dict) else []
        try:
            max_rows = max(1, int(limit or 200))
        except Exception:
            max_rows = 200
        return [str(item or EMPTY_STRING) for item in list(rows or [])[:max_rows] if str(item or EMPTY_STRING).strip()]

    @staticmethod
    def promptHistorySourceForModel(model): return str(getattr(model, 'name', model) or EMPTY_STRING)

    @staticmethod
    def promptHistorySave(source=EMPTY_STRING, text=EMPTY_STRING, *args, **kwargs):
        value = str(text or EMPTY_STRING).strip()
        if not value:
            return None
        payload = Db._loadRuntimeStore()
        history = payload.setdefault('prompt_history', {})
        if not isinstance(history, dict):
            history = {}; payload['prompt_history'] = history
        source_key = str(source or 'default')
        rows = [str(item or EMPTY_STRING) for item in list(history.get(source_key, []) or []) if str(item or EMPTY_STRING).strip() and str(item or EMPTY_STRING) != value]
        rows.insert(0, value)
        history[source_key] = rows[:200]
        Db._saveRuntimeStore(payload)
        return None

    @staticmethod
    def promptsLoad(*args, **kwargs):
        payload = Db._loadRuntimeStore()
        prompts = payload.get('prompts', [])
        rows = []
        for index, item in enumerate(list(prompts or []), start=1):
            if not isinstance(item, dict):
                continue
            prompt_id = item.get('id', index)
            name = str(item.get('name', EMPTY_STRING) or EMPTY_STRING).strip()
            text = str(item.get('text', EMPTY_STRING) or EMPTY_STRING)
            if name or text:
                rows.append((prompt_id, name or f'Prompt {prompt_id}', text))
        return rows

    @staticmethod
    def promptsSave(name=EMPTY_STRING, text=EMPTY_STRING, *args, **kwargs):
        prompt_name = str(name or kwargs.get('promptName', EMPTY_STRING) or 'Saved Prompt').strip() or 'Saved Prompt'
        prompt_text = str(text or kwargs.get('promptText', EMPTY_STRING) or EMPTY_STRING)
        payload = Db._loadRuntimeStore()
        prompts = payload.setdefault('prompts', [])
        if not isinstance(prompts, list):
            prompts = []; payload['prompts'] = prompts
        existing = None
        for item in prompts:
            if isinstance(item, dict) and str(item.get('name', EMPTY_STRING) or EMPTY_STRING) == prompt_name:
                existing = item; break
        if existing is None:
            next_id = 1
            for item in prompts:
                if isinstance(item, dict):
                    try: next_id = max(next_id, int(item.get('id', 0) or 0) + 1)
                    except Exception: pass
            existing = {'id': next_id, 'name': prompt_name, 'text': prompt_text, 'created_at': time.time()}
            prompts.append(existing)
        else:
            existing['text'] = prompt_text
            existing['updated_at'] = time.time()
        Db._saveRuntimeStore(payload)
        return existing.get('id')

    @staticmethod
    def promptsDelete(promptId=None, *args, **kwargs):
        payload = Db._loadRuntimeStore()
        prompts = payload.get('prompts', [])
        target = str(promptId if promptId is not None else kwargs.get('id', EMPTY_STRING))
        kept = []
        deleted = False
        for item in list(prompts or []):
            if isinstance(item, dict) and (str(item.get('id', EMPTY_STRING)) == target or str(item.get('name', EMPTY_STRING)) == target):
                deleted = True
                continue
            kept.append(item)
        payload['prompts'] = kept
        if deleted:
            Db._saveRuntimeStore(payload)
        return deleted
    @staticmethod
    def sanitizeModelDisplayLabel(value): return str(value or EMPTY_STRING).strip()
    @staticmethod
    def dbLoadModels(providerKey: str = EMPTY_STRING):
        key = str(providerKey or EMPTY_STRING).lower()
        defaults = {
            _provider: [(_label, _model, True)]
            for _provider, _label, _model in (
                ('chatgtp', 'GPT-5.5 Thinking', 'gpt-5.5-thinking'), ('gpt', 'GPT-5.5 Thinking', 'gpt-5.5-thinking'),
                ('gemini', 'Gemini', 'gemini-2.5-pro'), ('claude', 'Claude', 'claude-sonnet-4-6'),
                ('ollama', 'Ollama', 'gpt-oss:20b'), ('azure', 'Azure OpenAI', 'azure-openai'),
            )
        }
        return defaults.get(key, [(ucwords(key or 'model'), key or 'model', True)])
    @staticmethod
    def dbLoadModelsAsTuples(providerKey: str = EMPTY_STRING):
        return list(Db.dbLoadModels(providerKey) or [])
    @staticmethod
    def getChangelog(*args, **kwargs): return []

_DB_ALIAS_NAMES = ('DatabaseService', 'RepositoryBase', 'dbService', 'dbWarn', 'formatApiWarning', 'isRateLimitedError', 'isTransientSendError', 'retryDelay', 'TODO_STATUS_OPTIONS', 'normalizeTodoStatusType', 'checkForUpdate', 'downloadUpdateZip', 'applyDownloadedUpdate', 'readFileForApi', 'saveInstalledInfo', 'attachmentsToGemini', 'geminiExtractFileOutputs', 'executeLocalRunCommand', 'logShellCommand', 'attachmentsToClaude', 'promptMacrosLoad', 'promptMacrosReplaceAll', 'promptHistoryLoad', 'promptHistorySourceForModel', 'promptHistorySave', 'promptsLoad', 'promptsSave', 'promptsDelete', 'refreshRuntimeSettings', 'reloadRuntimeGlobals', 'settingsGet', 'dbLoadModels', 'dbLoadModelsAsTuples', 'getChangelog', 'traceShellCommand')
(DatabaseService, RepositoryBase, dbService, dbWarn, formatApiWarning, isRateLimitedError, isTransientSendError, retryDelay, TODO_STATUS_OPTIONS, normalizeTodoStatusType, checkForUpdate, downloadUpdateZip, applyDownloadedUpdate, readFileForApi, saveInstalledInfo, attachmentsToGemini, geminiExtractFileOutputs, executeLocalRunCommand, logShellCommand, attachmentsToClaude, promptMacrosLoad, promptMacrosReplaceAll, promptHistoryLoad, promptHistorySourceForModel, promptHistorySave, promptsLoad, promptsSave, promptsDelete, refreshRuntimeSettings, reloadRuntimeGlobals, settingsGet, dbLoadModels, dbLoadModelsAsTuples, getChangelog, traceShellCommand) = (getattr(Db, _name) for _name in _DB_ALIAS_NAMES)
