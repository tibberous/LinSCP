#!/usr/bin/env python3
"""Prompt Windows release and push pipeline.

This runner is intentionally standalone because start.py execs it early for
release/push commands before the GUI launcher lifecycle starts.

Release rules:
- Existing EXE/install artifacts are treated as source of truth.
- A build happens only when --build is explicitly supplied.
- Push without --build uploads existing artifacts only.
- Pushes are queued through the PushDatabase ORM repository table push_files.
- Push starts a separate Push process.
- Push starts Worker subprocesses; each worker uploads one file with WinSCP.
"""
from __future__ import annotations

import sys as _prompt_sys
from pathlib import Path as _PromptPath
_PROMPT_TOOL_ROOT = _PromptPath(__file__).resolve().parents[1]
if str(_PROMPT_TOOL_ROOT) not in _prompt_sys.path:
    _prompt_sys.path.insert(0, str(_PROMPT_TOOL_ROOT))

from File import File
from PhaseProcess import PhaseProcess
from DebugLog import DebugLog
DebugLog.install(source='run_prompt_release.py')
PROMPT_RELEASE_PATCH = 'V218_BUILD_LOCK_UNIQUE_TEMP_FIX'

import argparse
import configparser
from collections import deque
import contextlib
import datetime as _dt
import hashlib
import getpass
import json
import os
import re
from pathlib import Path
import shutil
import shlex
import subprocess
import tempfile
import sys
import time
import traceback
import zipfile
import urllib.parse
import uuid
import threading  # thread-ok
import queue


_BUILD_SESSION_ID_RAW = os.environ.get('PROMPT_BUILD_SESSION_ID', '').strip()
if not _BUILD_SESSION_ID_RAW:
    _BUILD_SESSION_ID_RAW = f'{os.getpid()}_{uuid.uuid4().hex[:8]}'
    os.environ['PROMPT_BUILD_SESSION_ID'] = _BUILD_SESSION_ID_RAW
_BUILD_SESSION_ID = re.sub(r'[^A-Za-z0-9_.-]+', '_', _BUILD_SESSION_ID_RAW)[:80] or str(os.getpid())

_EXCEPTION_CAPTURE_REENTRANT = False

def _capture_exception_log_path() -> Path:
    try:
        root = Path(__file__).resolve().parents[1] if Path(__file__).resolve().parent.name == 'tools' else Path(__file__).resolve().parent
    except Exception:  # swallow-ok: emergency capture path fallback
        root = Path.cwd()
    return root / 'logs' / 'exceptions.log'


def _capture_exception_db_path() -> Path:
    raw = str(os.environ.get('TRIO_SQLITE_PATH', '') or '').strip()
    if raw:
        return Path(raw).expanduser()
    try:
        root = Path(__file__).resolve().parents[1] if Path(__file__).resolve().parent.name == 'tools' else Path(__file__).resolve().parent
    except Exception:  # swallow-ok: emergency capture path fallback
        root = Path.cwd()
    return root / 'workspaces' / 'prompt_debugger.sqlite3'


def captureException(exc: BaseException | None = None, *, source: str = '', context: str = '', handled: bool = True, extra: str = '') -> int:
    """Trace and persist an exception row for the launcher debugger when SQLAlchemy is available."""
    global _EXCEPTION_CAPTURE_REENTRANT
    if _EXCEPTION_CAPTURE_REENTRANT:
        return 0
    _EXCEPTION_CAPTURE_REENTRANT = True
    row_id = 0
    try:
        if exc is None:
            exc = sys.exc_info()[1]
        type_name = type(exc).__name__ if exc is not None else 'UnknownException'
        message = str(exc or '')
        tb = getattr(exc, '__traceback__', None) if exc is not None else sys.exc_info()[2]
        traceback_text = ''.join(traceback.format_exception(type(exc), exc, tb)) if exc is not None else ''.join(traceback.format_stack())
        created = _dt.datetime.now().isoformat(sep=' ', timespec='microseconds')
        source_text = str(source or Path(__file__).name)
        context_text = str(context or '')
        _append_run_log(f'[CAPTURED-EXCEPTION] source={source_text} context={context_text} handled={int(bool(handled))} type={type_name} message={message}')
        try:
            target = _capture_exception_log_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            with File.tracedOpen(target, 'a', encoding='utf-8', errors='replace') as handle:
                handle.write(f'{created} [CAPTURED-EXCEPTION] source={source_text} context={context_text} handled={int(bool(handled))} type={type_name} message={message}\n')
                if extra:
                    handle.write(f'{created} [CAPTURED-EXCEPTION:EXTRA] {extra}\n')
                handle.write(traceback_text.rstrip() + '\n')
        except Exception:  # swallow-ok: emergency capture must never break the caller
            pass
        try:
            print(f'[CAPTURED-EXCEPTION] source={source_text} context={context_text} type={type_name}: {message}', file=sys.stderr, flush=True)
        except Exception:  # swallow-ok: hidden-console trace fallback
            pass
        try:
            from sqlalchemy import Column, Integer, Text, create_engine
            from sqlalchemy.orm import DeclarativeBase, sessionmaker
            class CaptureBase(DeclarativeBase):
                pass
            class CaptureExceptionRecord(CaptureBase):
                __tablename__ = 'exceptions'
                id = Column(Integer, primary_key=True, autoincrement=True)
                created = Column(Text)
                source = Column(Text)
                context = Column(Text)
                type_name = Column('type_name', Text)
                message = Column(Text)
                traceback_text = Column('traceback_text', Text)
                source_context = Column('source_context', Text)
                thread = Column(Text)
                pid = Column(Integer)
                handled = Column(Integer, default=1)
                processed = Column(Integer, default=0)
            db_path = _capture_exception_db_path()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(f'sqlite:///{db_path}', future=True)
            try:
                CaptureBase.metadata.create_all(engine)
                SessionFactory = sessionmaker(bind=engine, future=True)
                with SessionFactory() as session:
                    row = CaptureExceptionRecord(created=created, source=source_text, context=context_text, type_name=type_name, message=message, traceback_text=traceback_text, source_context=extra, thread=str(getattr(threading.current_thread(), 'name', '') or ''), pid=int(os.getpid()), handled=1 if handled else 0, processed=0)
                    session.add(row)
                    session.flush()
                    row_id = int(getattr(row, 'id', 0) or 0)
                    session.commit()
            finally:
                try:
                    engine.dispose()
                except Exception:  # swallow-ok: cleanup fallback
                    pass
        except Exception as db_error:  # swallow-ok: SQLAlchemy may be unavailable in -S detector mode
            try:
                target = _capture_exception_log_path()
                target.parent.mkdir(parents=True, exist_ok=True)
                with File.tracedOpen(target, 'a', encoding='utf-8', errors='replace') as handle:
                    handle.write(f'{_dt.datetime.now().isoformat(sep=" ", timespec="microseconds")} [CAPTURED-EXCEPTION-DB-FAILED] {type(db_error).__name__}: {db_error}\n')
            except Exception:  # swallow-ok: final fallback
                pass
        return row_id
    finally:
        _EXCEPTION_CAPTURE_REENTRANT = False

APP_NAME = 'Prompt'
VERSION = '1.0.0.0'
REMOTE_PATH = '/home/trentontompkins.com/prompt'
WINSCP_SESSION = 'vps'
PUSH_DATABASE_FILENAME = 'push_files.sqlite3'
PUSH_TABLE_NAME = 'push_files'
CONFIG_FILENAME = 'config.ini'
DIST_DIR_NAME = 'dist'
PYINSTALLER_EXE_NAME = 'Prompt-PyInstaller.exe'
NUITKA_EXE_NAME = 'Prompt-Nuitka.exe'
CXFREEZE_EXE_NAME = 'Prompt-cx_Freeze.exe'
PY2EXE_EXE_NAME = 'Prompt-py2exe.exe'
PYOXIDIZER_EXE_NAME = 'Prompt-PyOxidizer.exe'
PYAPP_EXE_NAME = 'Prompt-PyApp.exe'
BRIEFCASE_EXE_NAME = 'Prompt-Briefcase.exe'
PACKAGE_ALIAS_EXE_NAME = 'Prompt.exe'
RELEASE_LICENSE_FILENAME = 'LICENSE.txt'
RELEASE_NOTICES_FILENAME = 'THIRD_PARTY_NOTICES.md'
RELEASE_README_FILENAME = 'RELEASE_README.md'
RELEASE_MANIFEST_FILENAME = 'Prompt-release-manifest.log'
CXFREEZE_MSI_NAME = 'PromptSetup-cx_Freeze.msi'
BRIEFCASE_MSI_NAME = 'PromptSetup-Briefcase.msi'


def backend_release_modes() -> dict[str, dict[str, object]]:
    return {
        'pyinstaller': {
            'display': 'PyInstaller',
            'mode': 'onefile',
            'standalone': True,
            'bundle_zip': False,
            'note': 'Expected to produce a single runnable EXE using --onefile.',
        },
        'nuitka': {
            'display': 'Nuitka',
            'mode': 'onefile-standalone',
            'standalone': True,
            'bundle_zip': False,
            'note': 'Expected to produce a single runnable EXE using --standalone --onefile.',
        },
        'cx_freeze': {
            'display': 'cx_Freeze',
            'mode': 'onedir-bundle',
            'standalone': False,
            'bundle_zip': True,
            'note': 'cx_Freeze build_exe outputs an application directory; the copied EXE is not standalone without its sibling files.',
        },
        'py2exe': {
            'display': 'py2exe',
            'mode': 'onedir-bundle',
            'standalone': False,
            'bundle_zip': True,
            'note': 'py2exe on Python 3 normally ships EXE plus python DLL, zip archive, extension modules, and supporting DLLs.',
        },
        'pyoxidizer': {
            'display': 'PyOxidizer',
            'mode': 'embedded-python-exe',
            'standalone': True,
            'bundle_zip': False,
            'note': 'PyOxidizer is configured to embed Python resources into the executable where possible.',
        },
        'pyapp': {
            'display': 'PyApp',
            'mode': 'runtime-bootstrap-exe',
            'standalone': True,
            'bundle_zip': False,
            'note': 'PyApp creates a click-to-run bootstrap executable; first run can install/bootstrap the Python app runtime from embedded/configured metadata.',
        },
        'briefcase': {
            'display': 'Briefcase/BeeWare',
            'mode': 'native-app-bundle',
            'standalone': False,
            'bundle_zip': True,
            'note': 'Briefcase produces a native application bundle/installer layout, not just one independent EXE.',
        },
    }


def backend_release_mode(backend: str) -> dict[str, object]:
    return backend_release_modes().get(str(backend or '').lower(), {'display': backend, 'mode': 'unknown', 'standalone': False, 'bundle_zip': True, 'note': 'Unknown backend.'})


def backend_bundle_required(backend: str) -> bool:
    return bool(backend_release_mode(backend).get('bundle_zip'))


def backend_standalone_expected(backend: str) -> bool:
    return bool(backend_release_mode(backend).get('standalone'))




def dist_dir(root: Path) -> Path:
    # Final human-visible outfiles only. The repo root contains start.py;
    # <repo>/dist is the artifact-only shelf for EXEs and installers.
    return Path(root) / DIST_DIR_NAME


def temp_build_root(root: Path) -> Path:
    base = Path(os.environ.get('PROMPT_BUILD_TEMP', '') or tempfile.gettempdir()).expanduser().resolve()
    digest = hashlib.sha1(str(Path(root).resolve()).encode('utf-8', errors='replace')).hexdigest()[:12]
    if _truthy_env('PROMPT_BUILD_SHARED_TEMP'):
        return base / f'PromptBuild_{digest}'
    return base / f'PromptBuild_{digest}_{_BUILD_SESSION_ID}'



def _pid_looks_alive(pid: int) -> bool:
    if int(pid or 0) <= 0:
        return False
    if int(pid) == os.getpid():
        return True
    try:
        if os.name == 'nt':
            completed = subprocess.run(
                ['tasklist', '/FI', f'PID eq {int(pid)}', '/FO', 'CSV', '/NH'],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=10,
                check=False,
            )
            return str(int(pid)) in str(completed.stdout or '')
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


class PromptBuildLock:
    """Root-scoped build lock so two Prompt sessions cannot trample dist/temp."""

    def __init__(self, root: Path, purpose: str = 'build', dry_run: bool = False):
        self.root = Path(root)
        self.purpose = str(purpose or 'build')
        self.dry_run = bool(dry_run)
        self.path = self.root / 'workspaces' / 'prompt_build.lockdir'
        self.acquired = False

    def __enter__(self) -> 'PromptBuildLock':
        if self.dry_run or _truthy_env('PROMPT_DISABLE_BUILD_LOCK'):
            log(f'BUILD:LOCK:SKIP purpose={self.purpose} dry_run={int(self.dry_run)} disabled={int(_truthy_env("PROMPT_DISABLE_BUILD_LOCK"))}')
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stale_after = int(os.environ.get('PROMPT_BUILD_LOCK_STALE_SECONDS', '21600') or '21600')
        deadline = time.monotonic() + max(1, int(os.environ.get('PROMPT_BUILD_LOCK_WAIT_SECONDS', '3') or '3'))
        while True:
            try:
                os.mkdir(self.path)
                self.acquired = True
                info = (
                    f'pid={os.getpid()}\n'
                    f'purpose={self.purpose}\n'
                    f'session={_BUILD_SESSION_ID}\n'
                    f'created={utc_now()}\n'
                    f'argv={json.dumps(sys.argv)}\n'
                )
                File.writeText(self.path / 'owner.log', info, encoding='utf-8')
                log(f'BUILD:LOCK:ACQUIRED path={self.path} pid={os.getpid()} purpose={self.purpose} session={_BUILD_SESSION_ID}')
                return self
            except FileExistsError:
                owner = self.path / 'owner.log'
                text = ''
                try:
                    text = File.readText(owner, encoding='utf-8', errors='replace') if owner.exists() else ''
                except Exception:
                    text = ''
                pid_match = re.search(r'^pid=(\d+)', text, flags=re.M)
                owner_pid = int(pid_match.group(1)) if pid_match else 0
                age = 0.0
                try:
                    age = time.time() - self.path.stat().st_mtime
                except Exception:
                    age = 0.0
                if (owner_pid and not _pid_looks_alive(owner_pid)) or age > stale_after:
                    warn(f'BUILD:LOCK:STALE path={self.path} owner_pid={owner_pid} age={age:.1f}s; removing stale lock')
                    shutil.rmtree(self.path, ignore_errors=True)
                    continue
                if time.monotonic() >= deadline:
                    raise RuntimeError(f'Another Prompt build is already running; lock={self.path} owner_pid={owner_pid} age={age:.1f}s. Close the other build window or wait for it to finish. Owner: {text.strip()}')
                warn(f'BUILD:LOCK:WAIT path={self.path} owner_pid={owner_pid} age={age:.1f}s')
                time.sleep(0.5)

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self.acquired:
            try:
                shutil.rmtree(self.path, ignore_errors=True)
                log(f'BUILD:LOCK:RELEASED path={self.path} pid={os.getpid()} purpose={self.purpose}')
            except Exception as error:
                captureException(error, source='run_prompt_release.py', context='build-lock-release', handled=True)
        return False

def package_stage_dir(root: Path) -> Path:
    return temp_build_root(root) / 'backend_artifacts'


def release_stage_dir(root: Path) -> Path:
    return temp_build_root(root) / 'release_upload'


def installer_script_dir(root: Path) -> Path:
    return temp_build_root(root) / 'installer_scripts'


def wix_work_dir(root: Path) -> Path:
    return temp_build_root(root) / 'wix_work'


def builder_output_dir(root: Path, backend: str) -> Path:
    key = str(backend or '').lower()
    if key in {'pyinstaller', 'py-installer'}:
        return temp_build_root(root) / 'pyinstaller_dist'
    if key in {'nuitka', 'nuitka'}:
        return temp_build_root(root) / 'nuitka_dist'
    return temp_build_root(root) / f'{key or "unknown"}_dist'


def pyinstaller_work_dir(root: Path) -> Path:
    return temp_build_root(root) / 'pyinstaller_work'


def pyinstaller_spec_dir(root: Path) -> Path:
    return temp_build_root(root) / 'pyinstaller_spec'


def reset_backend_scratch(root: Path, backend: str) -> None:
    paths = [builder_output_dir(root, backend)]
    if str(backend or '').lower() in {'pyinstaller', 'py-installer'}:
        paths.extend([pyinstaller_work_dir(root), pyinstaller_spec_dir(root)])
    for path in paths:
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
        log(f'TEMP:SCRATCH:READY backend={backend} path={path}')


def backend_stage_dir(root: Path, backend: str) -> Path:
    return package_stage_dir(root) / str(backend or '')


METADATA = {
    'CompanyName': 'AcquisitionInvest LLC',
    'FileDescription': 'Prompt - prompt generator and programming language for large language models',
    'FileVersion': VERSION,
    'InternalName': 'Prompt',
    'LegalCopyright': 'Copyright (c) Trenton Tompkins. All rights reserved.',
    'LegalTrademarks': 'Prompt',
    'OriginalFilename': 'Prompt.exe',
    'ProductName': 'Prompt',
    'ProductVersion': VERSION,
    'Comments': 'Prompt generator and programming language for large language models.',
}


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def release_log_path(root: Path | None = None) -> Path:
    base = Path(root).resolve() if root is not None else Path(__file__).resolve().parents[1]
    return base / 'logs' / 'build_pipeline.log'



def run_log_path(root: Path | None = None) -> Path:
    raw = str(os.environ.get('PROMPT_RUN_LOG', '') or '').strip()
    if raw:
        return Path(raw).expanduser().resolve()
    base = Path(root).resolve() if root is not None else Path(os.environ.get('PROMPT_RELEASE_ROOT', '') or Path(__file__).resolve().parents[1]).resolve()
    return base / 'run.log'


def _append_run_log(message: str) -> None:
    """Best-effort release child run-log append.

    During ``start.py --build`` the parent process already streams the release
    child stdout/stderr into root ``run.log``.  Having the child open the same
    file on Windows can trigger noisy ``PermissionError`` loops when a prior
    GUI/EXE still has the file handle.  In parent-streamed mode, do nothing;
    in direct-run mode, try a small retry loop and then emit one compact
    debug-log warning instead of a full traceback storm.
    """
    if str(os.environ.get('PROMPT_RELEASE_PARENT_STREAMED', '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        return
    try:
        root = Path(os.environ.get('PROMPT_RELEASE_ROOT', '') or Path(__file__).resolve().parents[1]).resolve()
        path = run_log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().isoformat(timespec='seconds')
        payload = ''.join(
            f'{stamp} [pid={os.getpid()}] {line.rstrip()}\n'
            for line in (str(message or '').splitlines() or [''])
            if line.strip()
        )
        if not payload:
            return
        last_error: BaseException | None = None
        for attempt in range(3):
            try:
                with File.tracedOpen(path, 'a', encoding='utf-8', errors='replace') as handle:
                    handle.write(payload)
                return
            except PermissionError as error:
                last_error = error
                time.sleep(0.15 * (attempt + 1))
        if last_error is not None:
            DebugLog.writeLine(f'[PROMPT-RELEASE] RUNLOG:SKIP locked path={path} error={type(last_error).__name__}: {last_error}', level='WARN', source='run_prompt_release.py', stream='stderr')
            return
    except Exception as error:
        DebugLog.writeLine(f'[PROMPT-RELEASE] RUNLOG:SKIP error={type(error).__name__}: {error}', level='WARN', source='run_prompt_release.py', stream='stderr')


def prepare_release_log(root: Path) -> None:
    if str(os.environ.get('PROMPT_APPEND_BUILD_LOG', '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        return
    if str(os.environ.get('PROMPT_BUILD_LOG_TRUNCATED', '') or '').strip():
        return
    try:
        path = release_log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with File.tracedOpen(path, 'w', encoding='utf-8', errors='replace') as handle:
            handle.write('')
        os.environ['PROMPT_BUILD_LOG_TRUNCATED'] = '1'
    except Exception as error:
        print(f'[WARN:PROMPT-RELEASE] could not truncate build log: {type(error).__name__}: {error}', file=sys.stderr, flush=True)


def _append_release_log(message: str) -> None:
    try:
        root = Path(os.environ.get('PROMPT_RELEASE_ROOT', '') or Path(__file__).resolve().parents[1]).resolve()
        path = release_log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().isoformat(timespec='seconds')
        with File.tracedOpen(path, 'a', encoding='utf-8', errors='replace') as handle:
            handle.write(f'{stamp} {message}\n')
    except Exception:  # swallow-ok: logging must not break release process
        pass


def log(message: str) -> None:
    text = f'[PROMPT-RELEASE] {message}'
    DebugLog.writeLine(text, level='PROMPT-RELEASE', source='run_prompt_release.py', stream='stdout')
    DebugLog._original_print(text, flush=True)
    _append_release_log(text)
    _append_run_log(text)


def warn(message: str) -> None:
    text = f'[WARN:PROMPT-RELEASE] {message}'
    DebugLog.writeLine(text, level='WARN', source='run_prompt_release.py', stream='stderr')
    DebugLog._original_print(text, file=sys.stderr, flush=True)
    _append_release_log(text)
    _append_run_log(text)


def human_size(size: int) -> str:
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024.0 or unit == 'GB':
            return f'{value:.1f}{unit}' if unit != 'B' else f'{int(value)}B'
        value /= 1024.0
    return f'{int(size)}B'


def artifact_digest(path: Path) -> str:
    return md5(path) if path.exists() and path.is_file() else 'missing'


def artifact_success_line(path: Path, label: str) -> str:
    if path.exists() and path.is_file():
        size = path.stat().st_size
        return f'SUCCESS creating {label}: path={path} md5={artifact_digest(path)} bytes={size} human={human_size(size)}'
    return f'FAILED creating {label}: path={path} missing=1'


def log_now_creating(path: Path, source: object, label: str) -> None:
    log(f'Now creating {path} from {source}...')


def log_artifact_success(path: Path, label: str) -> None:
    line = artifact_success_line(path, label)
    if path.exists() and path.is_file():
        log(line)
    else:
        warn(line)


def log_executable_md5_for_backend(root: Path, backend: str, *, context: str = '', reason: str = '') -> None:
    """Write an explicit per-EXE MD5 evidence line into debug.log.

    The generic success line is easy to miss in huge build logs.  The build
    watcher now gets one grep-friendly line for every backend, including
    missing/invalid outputs, so a Windows run can be audited with:

        findstr /C:"EXE:MD5" debug.log
    """
    try:
        path = backend_final_exe_path(root, backend)
        exists = bool(path.exists() and path.is_file())
        valid = bool(exists and is_valid_release_artifact(path))
        size = int(path.stat().st_size) if exists else 0
        digest = artifact_digest(path) if exists else 'missing'
        status = 'ok' if valid else ('invalid' if exists else 'missing')
        parts = [
            f'EXE:MD5 backend={backend}',
            f'name={path.name}',
            f'path={path}',
            f'md5={digest}',
            f'bytes={size}',
            f'human={human_size(size) if exists else "0B"}',
            f'valid={int(valid)}',
            f'status={status}',
        ]
        if context:
            parts.append(f'context={context}')
        if reason:
            parts.append(f'reason={reason}')
        log(' '.join(parts))
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context=f'exe-md5:{backend}', handled=True)
        warn(f'EXE:MD5 backend={backend} status=error error={type(error).__name__}: {error}')


def log_all_executable_md5s(root: Path, backends: tuple[str, ...], *, context: str = '', reason: str = '') -> None:
    for backend in backends:
        log_executable_md5_for_backend(root, backend, context=context, reason=reason)


def quote_cmd(cmd: list[str]) -> str:
    return ' '.join(shlex.quote(str(part)) for part in cmd)


def builder_process_log_path(root: Path, label: str) -> Path:
    safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(label or 'builder').strip()).strip('._') or 'builder'
    return Path(root).resolve() / 'logs' / f'{safe}.raw.log'


def _reset_builder_process_log(path: Path) -> None:
    if str(os.environ.get('PROMPT_APPEND_BUILDER_RAW_LOG', '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with File.tracedOpen(path, 'w', encoding='utf-8', errors='replace') as handle:
            handle.write('')
    except Exception as error:  # swallow-ok: builder raw logging must not kill the build
        captureException(error, source='run_prompt_release.py', context='reset-builder-process-log', handled=True, extra=str(path))


def _builder_raw_log_limit_bytes() -> int:
    raw = str(os.environ.get('PROMPT_BUILDER_RAW_LOG_MAX_MB', '') or '').strip()
    try:
        mb = int(raw) if raw else 25
    except ValueError:
        mb = 25
    return max(1, mb) * 1024 * 1024


def _builder_raw_log_keep_bytes() -> int:
    raw = str(os.environ.get('PROMPT_BUILDER_RAW_LOG_KEEP_MB', '') or '').strip()
    try:
        mb = int(raw) if raw else 5
    except ValueError:
        mb = 5
    return max(1, mb) * 1024 * 1024


def _trim_text_log_if_needed(path: Path, *, label: str = 'log') -> None:
    if str(os.environ.get('PROMPT_DISABLE_LOG_TRIM', '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        return
    try:
        if not path.exists() or not path.is_file():
            return
        limit = _builder_raw_log_limit_bytes()
        size = path.stat().st_size
        if size <= limit:
            return
        keep = min(_builder_raw_log_keep_bytes(), max(1024, limit))
        with File.tracedOpen(path, 'rb') as handle:
            if size > keep:
                handle.seek(-keep, os.SEEK_END)
            data = handle.read()
        marker = (
            f'{_dt.datetime.now().isoformat(timespec="seconds")} [LOG-TRIM] {label} exceeded {limit} bytes; '
            f'kept newest {len(data)} of {size} bytes. Set PROMPT_DISABLE_LOG_TRIM=1 to disable.\n'
        ).encode('utf-8', errors='replace')
        with File.tracedOpen(path, 'wb') as handle:
            handle.write(marker)
            handle.write(data)
    except Exception as error:  # swallow-ok: log trimming must not kill the build
        captureException(error, source='run_prompt_release.py', context='trim-text-log', handled=True, extra=str(path))


def _append_builder_process_log(path: Path, line: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().isoformat(timespec='seconds')
        with File.tracedOpen(path, 'a', encoding='utf-8', errors='replace') as handle:
            handle.write(f'{stamp} {str(line or "").rstrip()}\n')
        # Keep raw build evidence, but bound it to a useful tail so failed
        # packagers cannot create 80 MB+ logs in a single watcher run.
        _trim_text_log_if_needed(path, label='builder-raw-log')
    except Exception as error:  # swallow-ok: builder raw logging must not kill the build
        captureException(error, source='run_prompt_release.py', context='append-builder-process-log', handled=True, extra=str(path))


def _tail_text_file(path: Path, *, limit: int = 80) -> list[str]:
    try:
        if not path.exists() or not path.is_file():
            return []
        rows = path.read_text(encoding='utf-8', errors='replace').splitlines()
        return rows[-max(1, int(limit or 80)):]
    except Exception as error:  # swallow-ok: failure tailing log is itself reported
        captureException(error, source='run_prompt_release.py', context='tail-builder-process-log', handled=True, extra=str(path))
        return [f'[tail-error] {type(error).__name__}: {error}']


def _log_builder_failure_tail(label: str, raw_log: Path, recent_lines: object, *, reason: str) -> None:
    warn(f'{label}:FAILED reason={reason} raw_log={raw_log}')
    lines = list(recent_lines or [])
    if not lines:
        lines = _tail_text_file(raw_log, limit=80)
    for line in lines[-80:]:
        warn(f'{label}:ERROR-TAIL {line}')


def verbose_build_log_enabled() -> bool:
    value = str(os.environ.get('PROMPT_VERBOSE_BUILD_LOG', '') or os.environ.get('PROMPT_VERBOSE_BUILDER_OUTPUT', '') or '').strip().lower()
    return value in {'1', 'true', 'yes', 'on', 'verbose', 'debug'}


def should_log_builder_output(label: str, item: str) -> bool:
    if verbose_build_log_enabled():
        return True
    text = str(item or '').strip()
    if not text:
        return False
    upper = text.upper()
    important_tokens = (
        'ERROR', 'FAILED', 'FATAL', 'TRACEBACK', 'WARNING',
        'BUILD COMPLETE', 'COMPLETED SUCCESSFULLY', 'CREATING ',
        'BUILDING EXE', 'BUILDING MSI', 'BUILDING PKG', 'BUILDING COLLECT',
        'NUITKA', 'SCONS', 'WIX', 'INNO', 'NSIS', 'MAKENSIS',
        'RESULTS ARE AVAILABLE', 'ONEFILE', 'STANDALONE',
    )
    if any(token in upper for token in important_tokens):
        return True
    # Keep the first identifying lines from long packagers, but do not mirror
    # thousands of dependency hook INFO lines into debug.log by default.
    if any(text.startswith(prefix) for prefix in ('PyInstaller:', 'Python:', 'Platform:')):
        return True
    return False


def run(
    cmd: list[str],
    *,
    cwd: Path,
    label: str,
    timeout: int = 1800,
    dry_run: bool = False,
    mirror_all_output_to_debug: bool = False,
    raw_log_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> int:
    raw_log = raw_log_path or builder_process_log_path(cwd, label)
    _reset_builder_process_log(raw_log)
    log(f'{label}:BEGIN cwd={cwd}')
    log(f'{label}:COMMAND {quote_cmd(cmd)}')
    log(f'{label}:RAW-LOG path={raw_log}')
    _append_builder_process_log(raw_log, f'{label}:BEGIN cwd={cwd}')
    _append_builder_process_log(raw_log, f'{label}:COMMAND {quote_cmd(cmd)}')
    if verbose_build_log_enabled():
        log(f'{label}:VERBATIM {json.dumps([str(part) for part in cmd])}')
    if dry_run:
        log(f'{label}:DRY-RUN skipped')
        _append_builder_process_log(raw_log, f'{label}:DRY-RUN skipped')
        return 0
    started = time.monotonic()
    proc = PhaseProcess.popen([str(part) for part in cmd], cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', phase_name=label, window_policy='helper-no-window')
    q: queue.Queue[str | None] = queue.Queue()
    recent_lines: deque[str] = deque(maxlen=80)

    def reader() -> None:
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                text = raw.rstrip('\r\n')
                if text.strip():
                    q.put(text)
        except Exception as error:  # swallow-ok: release runner reports reader failures as log lines
            q.put(f'[reader-error] {type(error).__name__}: {error}')
        finally:
            q.put(None)

    thread = PhaseProcess.thread(target=reader, name=f'{label}-reader', daemon=True, ttl=60.0)
    thread.start()
    last_output = time.monotonic()
    next_heartbeat = started + (10.0 if verbose_build_log_enabled() else 30.0)
    try:
        while True:  # noqa: badcode reviewed detector-style finding
            try:
                item = q.get(timeout=1.0)
            except queue.Empty:
                item = ''
            now = time.monotonic()
            if item is None:
                break
            if item:
                last_output = now
                recent_lines.append(item)
                _append_builder_process_log(raw_log, f'{label}:OUT {item}')
                if mirror_all_output_to_debug or should_log_builder_output(label, item):
                    log(f'{label}:OUT {item}')
            if now >= next_heartbeat:
                elapsed = int(now - started)
                idle = int(now - last_output)
                pid = int(getattr(proc, 'pid', 0) or 0)
                # Heartbeats keep the console reassuring without making a
                # one-run debug.log enormous.  Default cadence is one minute;
                # PROMPT_VERBOSE_BUILD_LOG restores the old ten-second chatter.
                log(f'{label}:HEARTBEAT pid={pid} elapsed={elapsed}s idle={idle}s still-running=1')
                _append_builder_process_log(raw_log, f'{label}:HEARTBEAT pid={pid} elapsed={elapsed}s idle={idle}s still-running=1')
                next_heartbeat = now + (10.0 if verbose_build_log_enabled() else 60.0)
            if timeout and (now - started) > timeout:
                raise subprocess.TimeoutExpired([str(part) for part in cmd], timeout)
            if proc.poll() is not None and q.empty():
                break
        rc = int(proc.wait(timeout=5))
        elapsed = int(time.monotonic() - started)
        log(f'{label}:EXIT code={rc} elapsed={elapsed}s raw_log={raw_log}')
        _append_builder_process_log(raw_log, f'{label}:EXIT code={rc} elapsed={elapsed}s')
        if rc != 0:
            _log_builder_failure_tail(label, raw_log, recent_lines, reason=f'exit-code-{rc}')
        return rc
    except subprocess.TimeoutExpired as error:
        captureException(error, source='run_prompt_release.py', context=f'{label}:timeout')
        _append_builder_process_log(raw_log, f'{label}:TIMEOUT seconds={timeout}')
        _log_builder_failure_tail(label, raw_log, recent_lines, reason=f'timeout-{timeout}s')
        try:
            PhaseProcess._kill_process_tree(proc, reason=f'release-run-timeout label={label}')
        except Exception as kill_error:
            captureException(kill_error, source='run_prompt_release.py', context=f'{label}:timeout-kill-tree', handled=True)
            proc.kill()
        raise RuntimeError(f'{label} timed out after {timeout} seconds; raw_log={raw_log}') from error
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context=f'{label}:run', handled=True, extra=f'raw_log={raw_log}')
        _append_builder_process_log(raw_log, f'{label}:EXCEPTION {type(error).__name__}: {error}')
        _log_builder_failure_tail(label, raw_log, recent_lines, reason=f'{type(error).__name__}: {error}')
        raise


def importable(module: str) -> bool:
    raw_timeout = str(os.environ.get('PROMPT_IMPORT_PROBE_TIMEOUT_SECONDS', '') or '').strip()
    try:
        timeout = max(1, int(raw_timeout)) if raw_timeout else 5
    except ValueError:
        timeout = 5
    try:
        completed = PhaseProcess.run([sys.executable, '-c', f'import {module}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False, phase_name=f'importable:{module}')
        return int(completed.returncode or 0) == 0
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context=f'importable:{module}', handled=True)
        warn(f'DEPENDENCY:IMPORT-PROBE:FAILED module={module} {type(error).__name__}: {error}')
        return False


def _pip_install_timeout_seconds(package: str) -> int:
    raw = str(os.environ.get('PROMPT_PIP_INSTALL_TIMEOUT_SECONDS', '') or '').strip()
    try:
        explicit = int(raw) if raw else 0
    except ValueError:
        explicit = 0
    if explicit > 0:
        return explicit
    text = str(package or '').lower()
    if 'pyside6' in text or 'pyinstaller' in text or 'nuitka' in text:
        return 7200
    return 3600


def _pip_install_retry_count() -> int:
    raw = str(os.environ.get('PROMPT_PIP_INSTALL_RETRIES', '') or '').strip()
    try:
        count = int(raw) if raw else 2
    except ValueError:
        count = 2
    return max(1, count)


def ensure_module(module: str, package: str, root: Path, dry_run: bool) -> None:
    log(f'DEPENDENCY:CHECK module={module} package={package} python={sys.executable} version={sys.version.split()[0]}')
    if dry_run:
        warn(f'Dry run: would verify/install module {module} from package {package}')
        return
    if importable(module):
        log(f'DEPENDENCY:OK module={module} package={package}')
        return
    timeout = _pip_install_timeout_seconds(package)
    retries = _pip_install_retry_count()
    last_rc = 1
    for attempt in range(1, retries + 1):
        log(f'Now installing dependency package={package} for module={module} using pip attempt={attempt}/{retries} timeout={timeout}s...')
        try:
            last_rc = run([sys.executable, '-m', 'pip', 'install', package], cwd=root, label=f'install {package} attempt {attempt}', timeout=timeout, mirror_all_output_to_debug=True)
        except Exception as error:
            captureException(error, source='run_prompt_release.py', context=f'ensure-module:{package}:attempt-{attempt}', handled=True)
            warn(f'DEPENDENCY:INSTALL-ATTEMPT:FAILED package={package} attempt={attempt}/{retries} {type(error).__name__}: {error}')
            last_rc = 1
        if last_rc == 0 and importable(module):
            log(f'DEPENDENCY:OK-AFTER-INSTALL module={module} package={package} attempt={attempt}/{retries}')
            return
        if attempt < retries:
            warn(f'DEPENDENCY:INSTALL-RETRY package={package} module={module} next_attempt={attempt + 1}/{retries}; pip cache/resume will be reused')
    raise RuntimeError(f'Could not install/import {package} after {retries} attempt(s); last_rc={last_rc}')



def _windows_user_cargo_bin() -> Path | None:
    home = os.environ.get('USERPROFILE') or os.environ.get('HOME') or ''
    return (Path(home) / '.cargo' / 'bin') if home else None


def _prepend_process_path(path: Path) -> None:
    try:
        path = path.resolve()
    except Exception:
        path = Path(path)
    current = os.environ.get('PATH', '')
    parts = [part for part in current.split(os.pathsep) if part]
    lower_parts = {part.lower() for part in parts}
    text = str(path)
    if text.lower() not in lower_parts:
        os.environ['PATH'] = text + os.pathsep + current if current else text
        log(f'DEPENDENCY:PATH:PREPEND path={text}')


def command_path(command: str) -> str:
    name = str(command or '').strip()
    if not name:
        return ''
    found = shutil.which(name)
    if found:
        return found
    candidates: list[Path] = []
    cargo_bin = _windows_user_cargo_bin()
    if cargo_bin:
        candidates.append(cargo_bin / name)
        if os.name == 'nt' and not name.lower().endswith('.exe'):
            candidates.append(cargo_bin / f'{name}.exe')
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            _prepend_process_path(candidate.parent)
            return str(candidate)
    return ''


def _bootstrap_cargo_for_backend(root: Path, *, dry_run: bool, label: str) -> str:
    """Return a cargo path, optionally installing Rustup when explicitly allowed."""
    existing = command_path('cargo')
    if existing:
        log(f'DEPENDENCY:OK command=cargo path={existing} label={label}')
        return existing
    if dry_run:
        warn(f'Dry run: would verify/install cargo for {label}')
        return 'cargo'
    auto = _truthy_env('PROMPT_AUTO_INSTALL_RUST') or _truthy_env('PROMPT_AUTO_INSTALL_BUILD_TOOLS')
    if not auto:
        hint = 'Install Rust/rustup so cargo is available, or set PROMPT_AUTO_INSTALL_RUST=1 to let Prompt try winget/rustup-init.'
        raise RuntimeError(f'Required command for {label} was not found on PATH: cargo. Install hint: {hint}')
    log(f'DEPENDENCY:RUST:CARGO-MISSING label={label}; auto_install=1')
    winget = command_path('winget')
    if winget and os.name == 'nt':
        rc = run([
            winget, 'install', '--id', 'Rustlang.Rustup', '-e',
            '--accept-package-agreements', '--accept-source-agreements', '--silent',
        ], cwd=root, label='install rustup via winget', timeout=7200, mirror_all_output_to_debug=True, raw_log_path=root / 'logs' / 'rustup_winget.raw.log')
        if rc == 0:
            path = command_path('cargo')
            if path:
                log(f'DEPENDENCY:RUST:OK-AFTER-WINGET cargo={path}')
                return path
            warn('DEPENDENCY:RUST:WINGET-DONE cargo still not visible in current process; probing user .cargo bin')
        else:
            warn(f'DEPENDENCY:RUST:WINGET-FAILED rc={rc}; will try existing rustup-init/rustup probes')
    rustup = command_path('rustup') or command_path('rustup-init')
    if rustup:
        cmd = [rustup, '-y'] if Path(rustup).name.lower().startswith('rustup-init') else [rustup, 'default', 'stable']
        rc = run(cmd, cwd=root, label='rustup bootstrap stable toolchain', timeout=7200, mirror_all_output_to_debug=True, raw_log_path=root / 'logs' / 'rustup_bootstrap.raw.log')
        if rc == 0:
            path = command_path('cargo')
            if path:
                log(f'DEPENDENCY:RUST:OK-AFTER-RUSTUP cargo={path}')
                return path
    path = command_path('cargo')
    if path:
        return path
    raise RuntimeError(f'Required command for {label} was not found on PATH after Rust bootstrap attempt: cargo')


def ensure_command(command: str, *, label: str, root: Path, dry_run: bool, install_hint: str = '') -> str:
    log(f'DEPENDENCY:CHECK command={command} label={label}')
    if str(command).lower() == 'cargo':
        return _bootstrap_cargo_for_backend(root, dry_run=dry_run, label=label)
    if dry_run:
        warn(f'Dry run: would verify command {command} for {label}')
        return command
    path = command_path(command)
    if path:
        log(f'DEPENDENCY:OK command={command} path={path} label={label}')
        return path
    hint = f' Install hint: {install_hint}' if install_hint else ''
    raise RuntimeError(f'Required command for {label} was not found on PATH: {command}.{hint}')

def data_include_pairs(root: Path) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for item in data_dirs(root):
        pairs.append((str(item.resolve()), item.name))
    for item in data_files(root):
        pairs.append((str(item.resolve()), item.name))
    return pairs


def optional_importable_modules(modules: tuple[str, ...], *, dry_run: bool = False) -> tuple[str, ...]:
    if dry_run:
        # Dry-run is for route/command proof.  Do not spend minutes probing Qt
        # imports in a sandbox that may not even have PySide6 installed.
        log('OPTIONAL-HIDDEN-IMPORT:DRY-RUN assume-present=' + json.dumps(list(modules)))
        return tuple(modules)
    present: list[str] = []
    missing: list[str] = []
    for module in modules:
        if importable(module):
            present.append(module)
        else:
            missing.append(module)
    if missing:
        warn('OPTIONAL-HIDDEN-IMPORT:SKIP missing=' + json.dumps(missing))
    return tuple(present)


def executable_backend_names() -> tuple[str, ...]:
    return ('pyinstaller', 'nuitka', 'cx_freeze', 'py2exe', 'pyoxidizer', 'pyapp', 'briefcase')


def backend_final_exe_name(backend: str) -> str:
    mapping = {
        'pyinstaller': PYINSTALLER_EXE_NAME,
        'nuitka': NUITKA_EXE_NAME,
        'cx_freeze': CXFREEZE_EXE_NAME,
        'py2exe': PY2EXE_EXE_NAME,
        'pyoxidizer': PYOXIDIZER_EXE_NAME,
        'pyapp': PYAPP_EXE_NAME,
        'briefcase': BRIEFCASE_EXE_NAME,
    }
    return mapping[str(backend)]


def backend_final_exe_path(root: Path, backend: str) -> Path:
    return dist_dir(root) / backend_final_exe_name(backend)


def backend_from_exe_name(name: str) -> str | None:
    lower = str(name or '').lower()
    for backend in executable_backend_names():
        if lower == backend_final_exe_name(backend).lower():
            return backend
    return None


def backend_final_bundle_name(backend: str) -> str:
    stem = Path(backend_final_exe_name(backend)).stem
    return f'{stem}-bundle.zip'


def backend_final_bundle_path(root: Path, backend: str) -> Path:
    return dist_dir(root) / backend_final_bundle_name(backend)


def backend_bundle_artifact_names() -> tuple[str, ...]:
    return tuple(backend_final_bundle_name(backend) for backend in executable_backend_names() if backend_bundle_required(backend))


def find_executables_under(path: Path) -> list[Path]:
    if not path.exists():
        return []
    if path.is_file() and path.suffix.lower() == '.exe':
        return [path]
    return sorted(
        [item for item in path.rglob('*.exe') if item.is_file()],
        key=lambda candidate: (
            0 if candidate.name.lower() in {f'{APP_NAME.lower()}.exe', 'prompt.exe'} else 1,
            len(str(candidate)),
            str(candidate).lower(),
        ),
    )


def copy_release_support_files(root: Path, destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for source in release_support_files(root):
        if source.exists() and source.is_file():
            target = destination / source.name
            File.copy2(source, target)
            copied.append(target)
            log(f'RELEASE-SUPPORT:COPY source={source} target={target}')
    return copied


def backend_release_manifest(root: Path, backend: str, artifact: Path, final_exe: Path | None) -> dict[str, object]:
    mode = backend_release_mode(backend)
    files: list[dict[str, object]] = []
    if artifact.exists():
        for path in sorted([p for p in artifact.rglob('*') if p.is_file()], key=lambda p: str(p.relative_to(artifact)).lower()):
            try:
                files.append({
                    'relative_path': str(path.relative_to(artifact)).replace('\\', '/'),
                    'bytes': int(path.stat().st_size),
                    'md5': md5(path),
                })
            except Exception as error:
                captureException(error, source='run_prompt_release.py', context='backend-release-manifest:file', handled=True, extra=str(path))
    return {
        'app': APP_NAME,
        'version': VERSION,
        'backend': backend,
        'backend_display': mode.get('display'),
        'mode': mode.get('mode'),
        'standalone_exe_expected': bool(mode.get('standalone')),
        'bundle_zip_required': bool(mode.get('bundle_zip')),
        'note': mode.get('note'),
        'created_utc': utc_now(),
        'final_exe': str(final_exe) if final_exe else '',
        'final_exe_md5': artifact_digest(final_exe) if final_exe and final_exe.exists() else 'missing',
        'artifact_dir': str(artifact),
        'files': files,
    }


def write_backend_release_manifest(root: Path, backend: str, artifact: Path, final_exe: Path | None) -> Path:
    manifest = backend_release_manifest(root, backend, artifact, final_exe)
    path = artifact / RELEASE_MANIFEST_FILENAME
    File.writeText(path, json.dumps(manifest, indent=2, sort_keys=True), encoding='utf-8')
    log(f'RELEASE-MANIFEST:WRITE backend={backend} path={path} files={len(manifest.get("files", []))}')
    return path


def create_backend_bundle_zip(root: Path, backend: str, artifact: Path) -> Path | None:
    if not backend_bundle_required(backend):
        log(f'BACKEND-BUNDLE:SKIP backend={backend} reason=standalone-exe-mode')
        return None
    final_zip = backend_final_bundle_path(root, backend)
    final_zip.parent.mkdir(parents=True, exist_ok=True)
    log_now_creating(final_zip, artifact, f'{backend} dependency bundle zip')
    if final_zip.exists():
        final_zip.unlink()
    with zipfile.ZipFile(final_zip, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted([p for p in artifact.rglob('*') if p.is_file()], key=lambda p: str(p.relative_to(artifact)).lower()):
            z.write(path, str(path.relative_to(artifact)).replace('\\', '/'))
    if not is_valid_release_artifact(final_zip):
        raise RuntimeError(f'{backend} bundle zip is invalid: {final_zip} validator={release_artifact_label(final_zip)}')
    log_artifact_success(final_zip, f'{backend} dependency bundle zip')
    return final_zip


def publish_release_support_files_to_dist(root: Path) -> None:
    output = dist_dir(root)
    output.mkdir(parents=True, exist_ok=True)
    for source in release_support_files(root):
        target = output / source.name
        File.copy2(source, target)
        log(f'RELEASE-SUPPORT:DIST source={source} target={target}')


def finalize_backend_release(root: Path, backend: str, artifact: Path, final_exe: Path | None, *, label: str) -> Path:
    copy_release_support_files(root, artifact)
    write_backend_release_manifest(root, backend, artifact, final_exe)
    publish_release_support_files_to_dist(root)
    create_backend_bundle_zip(root, backend, artifact)
    mode = backend_release_mode(backend)
    log(f'BACKEND-RELEASE:READY backend={backend} mode={mode.get("mode")} standalone={bool(mode.get("standalone"))} bundle_required={bool(mode.get("bundle_zip"))} artifact={artifact}')
    if backend_bundle_required(backend):
        warn(f'{label}:DEPENDENT-BUNDLE backend={backend} exe_alone_is_not_full_release bundle={backend_final_bundle_path(root, backend)}')
    return artifact


def materialize_first_exe_from_tree(root: Path, backend: str, search_root: Path, final_exe: Path, *, label: str) -> Path:
    artifact = backend_stage_dir(root, backend)
    if artifact.exists():
        shutil.rmtree(artifact, ignore_errors=True)
    artifact.mkdir(parents=True, exist_ok=True)
    candidates = find_executables_under(search_root)
    if not candidates:
        raise RuntimeError(f'{label} produced no executable under {search_root}')
    source = candidates[0]
    bundle_root = source.parent if backend_bundle_required(backend) else source
    if bundle_root.is_dir():
        for child in bundle_root.iterdir():
            dst = artifact / child.name
            if child.is_dir():
                File.copytree(child, dst, dirs_exist_ok=True)
            else:
                File.copy2(child, dst)
        staged = artifact / source.name
    else:
        staged = artifact / source.name
        log_now_creating(staged, source, f'{label} backend staged executable')
        _copy_file_with_retries(source, staged, label=f'{label}:stage')
    if not staged.exists():
        matches = find_executables_under(artifact)
        if not matches:
            raise RuntimeError(f'{label} staging failed; no executable found in {artifact}')
        staged = matches[0]
    log_now_creating(final_exe, staged, label)
    _copy_file_with_retries(staged, final_exe, label=label)
    if not is_valid_release_artifact(final_exe):
        raise RuntimeError(f'{label} output is not a valid Windows executable: {final_exe} validator={release_artifact_label(final_exe)}')
    log_artifact_success(final_exe, label)
    finalize_backend_release(root, backend, artifact, final_exe, label=label)
    log(f'{label} backend artifact ready in temp: path={artifact}')
    return artifact



def write_cxfreeze_setup(root: Path, target: Path) -> Path:
    script = temp_build_root(root) / 'build_scripts' / 'setup_cxfreeze.py'
    script.parent.mkdir(parents=True, exist_ok=True)
    include_pairs = repr(data_include_pairs(root))
    icon = icon_path(root)
    icon_line = f', icon={str(icon)!r}' if icon else ''
    File.writeText(script, f'''from __future__ import annotations
import sys
from cx_Freeze import setup, Executable

build_exe_options = {{
    "build_exe": {str(builder_output_dir(root, "cx_freeze"))!r},
    "include_files": {include_pairs},
    "packages": ["PySide6", "sqlalchemy"],
    "excludes": ["tkinter", "unittest"],
    "zip_include_packages": ["encodings", "PySide6", "shiboken6"],
}}
base = "gui" if sys.platform == "win32" else None
setup(
    name={APP_NAME!r},
    version="1.0.0",
    description="Prompt",
    author="Trenton Tompkins",
    license="Proprietary",
    options={{"build_exe": build_exe_options}},
    executables=[Executable({str(target)!r}, base=base, target_name={APP_NAME + ".exe"!r}{icon_line})],
)
''', encoding='utf-8')
    return script


def write_py2exe_setup(root: Path, target: Path) -> Path:
    script = temp_build_root(root) / 'build_scripts' / 'setup_py2exe.py'
    script.parent.mkdir(parents=True, exist_ok=True)
    data_file_rows = []
    for source, relative in data_include_pairs(root):
        source_path = Path(source)
        if source_path.is_dir():
            for file_path in source_path.rglob('*'):
                if file_path.is_file():
                    rel = str(Path(relative) / file_path.relative_to(source_path))
                    data_file_rows.append((str(Path(rel).parent), [str(file_path)]))
        elif source_path.is_file():
            data_file_rows.append(('.', [str(source_path)]))
    File.writeText(script, f'''from __future__ import annotations
from setuptools import setup
import py2exe

setup(
    name={APP_NAME!r},
    version="1.0.0",
    windows=[{{"script": {str(target)!r}, "dest_base": {APP_NAME!r}}}],
    data_files={repr(data_file_rows)},
    options={{"py2exe": {{
        "dist_dir": {str(builder_output_dir(root, "py2exe"))!r},
        "compressed": True,
        "bundle_files": int(__import__("os").environ.get("PROMPT_PY2EXE_BUNDLE_FILES", "3")),
        "includes": ["PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtPrintSupport", "PySide6.QtWebChannel", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"],
        "packages": ["sqlalchemy"],
    }}}},
)
''', encoding='utf-8')
    return script


def write_pyoxidizer_config(root: Path, target: Path) -> Path:
    work = builder_output_dir(root, 'pyoxidizer')
    work.mkdir(parents=True, exist_ok=True)
    config = work / 'pyoxidizer.bzl'
    run_code = (
        "import runpy, sys; "
        f"root={str(root)!r}; "
        "sys.path.insert(0, root); "
        f"runpy.run_path({str(target)!r}, run_name='__main__')"
    )
    File.writeText(config, f'''# Generated by Prompt release builder. PyOxidizer builds are experimental for this Qt app.
def make_exe():
    dist = default_python_distribution()
    policy = dist.make_python_packaging_policy()
    policy.extension_module_filter = "all"
    policy.include_distribution_resources = True
    policy.resources_location = "filesystem-relative:lib"

    python_config = dist.make_python_interpreter_config()
    python_config.run_command = {run_code!r}
    python_config.filesystem_importer = True

    exe = dist.to_python_executable(
        name={APP_NAME!r},
        packaging_policy=policy,
        config=python_config,
    )
    exe.licenses_filename = "THIRD_PARTY_LICENSES.txt"
    return exe

def make_install(exe):
    files = FileManifest()
    files.add_python_resource(".", exe)
    return files

register_target("exe", make_exe)
register_target("install", make_install, depends=["exe"], default=True)
resolve_targets()
''', encoding='utf-8')
    return config


def write_pyapp_manifest(root: Path, target: Path) -> Path:
    work = builder_output_dir(root, 'pyapp')
    work.mkdir(parents=True, exist_ok=True)
    requirements = work / 'requirements.txt'
    File.writeText(requirements, 'PySide6\nSQLAlchemy\n', encoding='utf-8')
    wrapper = work / 'prompt_pyapp_entry.py'
    File.writeText(wrapper, f'''from __future__ import annotations
import runpy
import sys
from pathlib import Path
ROOT = Path({str(root)!r})
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
runpy.run_path({str(target)!r}, run_name='__main__')
''', encoding='utf-8')
    requested_python = os.environ.get('PROMPT_PYAPP_PYTHON_VERSION', '').strip()
    if requested_python:
        pyapp_python_version = requested_python
    elif sys.version_info >= (3, 14):
        # PyApp fetches/bootstraps its own runtime distribution. Python 3.14 is
        # still a risky packaging target for Qt wheels and runtime bootstraps,
        # so default the PyApp wrapper runtime to 3.13 unless explicitly
        # overridden. The main Prompt build may still run under the current
        # interpreter.
        pyapp_python_version = '3.13'
    else:
        pyapp_python_version = f'{sys.version_info.major}.{sys.version_info.minor}'
    manifest = {
        'PYAPP_PROJECT_NAME': 'prompt',
        'PYAPP_PROJECT_VERSION': '1.0.0',
        'PYAPP_PROJECT_DEPENDENCY_FILE': str(requirements),
        'PYAPP_EXEC_SCRIPT': str(wrapper),
        'PYAPP_PYTHON_VERSION': pyapp_python_version,
        'PYAPP_IS_GUI': '1',
        'PYAPP_PIP_EXTRA_ARGS': '--only-binary :all:',
    }
    env_file = work / 'pyapp-env.txt'
    File.writeText(env_file, '\n'.join(f'{key}={value}' for key, value in manifest.items()) + '\n', encoding='utf-8')
    return env_file


def write_briefcase_project(root: Path, target: Path) -> Path:
    work = builder_output_dir(root, 'briefcase_project')
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    package_root = work / 'src' / 'promptbeeware'
    payload = package_root / 'payload'
    payload.mkdir(parents=True, exist_ok=True)
    for file_name in ('prompt_app.py', 'DebugLog.py', 'File.py', 'Files.py', 'Lifecycle.py', 'Localization.py', 'PhaseProcess.py', 'data.py', 'start.py'):
        source = root / file_name
        if source.exists() and source.is_file():
            File.copy2(source, payload / file_name)
    for folder in data_dirs(root):
        if folder.exists() and folder.is_dir():
            File.copytree(folder, payload / folder.name, dirs_exist_ok=True)
    File.writeText(package_root / '__init__.py', '__version__ = "1.0.0"\n', encoding='utf-8')
    File.writeText(package_root / '__main__.py', '''from __future__ import annotations
import runpy
import sys
from pathlib import Path
PAYLOAD = Path(__file__).resolve().parent / "payload"
if str(PAYLOAD) not in sys.path:
    sys.path.insert(0, str(PAYLOAD))
runpy.run_path(str(PAYLOAD / "prompt_app.py"), run_name="__main__")
''', encoding='utf-8')
    File.writeText(work / 'LICENSE.txt', 'Prompt proprietary distribution build metadata. Third-party dependencies keep their own licenses.\n', encoding='utf-8')
    pyproject = work / 'pyproject.toml'
    File.writeText(pyproject, '''[tool.briefcase]
project_name = "Prompt"
bundle = "com.tristatedigital"
version = "1.0.0"
url = "https://tristatedigital.com"
license.file = "LICENSE.txt"
author = "Trenton Tompkins"
author_email = "support@tristatedigital.com"

[tool.briefcase.app.prompt]
formal_name = "Prompt"
description = "Prompt desktop application"
sources = ["src/promptbeeware"]
requires = [
    "PySide6",
    "SQLAlchemy",
]

[tool.briefcase.app.prompt.windows]
# Explicit Windows App folder backend produces a runnable app directory with a precompiled stub executable.
''', encoding='utf-8')
    return work

def icon_path(root: Path) -> Path | None:
    for name in ('icon.ico', 'favicon.ico'):
        p = root / name
        if p.exists():
            return p.resolve()
    return None


def release_entrypoint_path(root: Path, fallback: Path) -> Path:
    entry = Path(root) / 'frozen_prompt_entry.py'
    if entry.exists():
        return entry
    warn(f'FROZEN-ENTRY:MISSING path={entry}; falling back to {fallback}')
    return Path(fallback)


def data_dirs(root: Path) -> list[Path]:
    # Only source/product data should be bundled into EXEs. Runtime-generated
    # folders like generated/, logs/, workspaces/, reports/, build/, and dist/
    # must never become PyInstaller/Nuitka inputs; they are volatile and can
    # make builds fail or bloat to hundreds of MB. Linux helper payloads are
    # also excluded from Windows EXEs unless explicitly requested.
    names = ['assets', 'doctypes', 'fonts', 'help', 'js', 'prompts', 'vendor', 'workflows']
    if _truthy_env('PROMPT_INCLUDE_DEBS_IN_EXE'):
        names.append('debs')
    if _truthy_env('PROMPT_INCLUDE_LINUX_RUNTIME_IN_EXE'):
        names.append('linux_runtime')
    if _truthy_env('PROMPT_INCLUDE_GENERATED_IN_EXE'):
        names.append('generated')
    out: list[Path] = []
    for name in names:
        p = root / name
        if p.exists():
            out.append(p)
        else:
            log(f'DATA-DIR:SKIP missing path={p}')
    return out


def ensure_release_support_files(root: Path) -> list[Path]:
    # V179: the repo handoff must not ship generated JSON/MD/TXT clutter.
    # License/notice/readme text is carried in EXE/installer metadata and logs,
    # not as root-level repository files.
    return []


def release_support_files(root: Path) -> list[Path]:
    return []


def data_files(root: Path) -> list[Path]:
    # v161: assets/assets.zip is included through the assets/ data directory.
    # Keep root-level generated support notes out of release inputs.
    return []


def version_file(root: Path) -> Path:
    build = temp_build_root(root) / 'build'
    build.mkdir(parents=True, exist_ok=True)
    q = lambda value: repr(str(value or '') + '\0')
    p = build / 'prompt_version_info.txt'
    File.writeText(p, f'''# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers=(1, 0, 0, 0), prodvers=(1, 0, 0, 0), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', {q(METADATA['CompanyName'])}),
    StringStruct('FileDescription', {q(METADATA['FileDescription'])}),
    StringStruct('FileVersion', {q(METADATA['FileVersion'])}),
    StringStruct('InternalName', {q(METADATA['InternalName'])}),
    StringStruct('LegalCopyright', {q(METADATA['LegalCopyright'])}),
    StringStruct('LegalTrademarks', {q(METADATA['LegalTrademarks'])}),
    StringStruct('OriginalFilename', {q(METADATA['OriginalFilename'])}),
    StringStruct('ProductName', {q(METADATA['ProductName'])}),
    StringStruct('ProductVersion', {q(METADATA['ProductVersion'])}),
    StringStruct('Comments', {q(METADATA['Comments'])}),
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
''', encoding='utf-8')
    return p


def executable_artifact_names() -> tuple[str, ...]:
    # --build stops after these executable artifacts. Some backends create a
    # true onefile EXE; cx_Freeze/py2exe/Briefcase may also keep a runnable
    # onedir payload in the temp backend artifact folder.
    return (
        PYINSTALLER_EXE_NAME,
        NUITKA_EXE_NAME,
        CXFREEZE_EXE_NAME,
        PY2EXE_EXE_NAME,
        PYOXIDIZER_EXE_NAME,
        PYAPP_EXE_NAME,
        BRIEFCASE_EXE_NAME,
    )


def installer_artifact_names() -> tuple[str, ...]:
    # --build package creates these installer artifacts from an already-built EXE.
    return ('PromptSetup.exe', 'PromptSetup-Inno.exe', 'PromptSetup-WiX.msi', CXFREEZE_MSI_NAME, BRIEFCASE_MSI_NAME)


def release_support_artifact_names() -> tuple[str, ...]:
    return ()


def release_metadata_artifact_names() -> tuple[str, ...]:
    return ()


def final_artifact_names() -> tuple[str, ...]:
    return (*executable_artifact_names(), *backend_bundle_artifact_names(), *installer_artifact_names(), *release_support_artifact_names(), *release_metadata_artifact_names())


def final_output_names() -> set[str]:
    # Cleanup list: current final artifacts plus old/legacy generated names.
    # Only final_artifact_names() may remain in dist/ after cleanup.
    return {
        *final_artifact_names(),
        APP_NAME,
        PACKAGE_ALIAS_EXE_NAME,
        f'{APP_NAME}.dist',
        'prompt_app',
        'prompt_app.exe',
        'prompt_app.dist',
        f'{APP_NAME}-pyinstaller.exe',
        f'{APP_NAME}-pyinstaller.zip',
        f'{APP_NAME}-nuitka.exe',
        f'{APP_NAME}-nuitka.zip',
        f'{APP_NAME}-cx_freeze.exe',
        f'{APP_NAME}-cx-freeze.exe',
        f'{APP_NAME}-py2exe.exe',
        f'{APP_NAME}-pyoxidizer.exe',
        f'{APP_NAME}-pyapp.exe',
        f'{APP_NAME}-briefcase.exe',
        'PromptSetup.msi',
        'PromptInstaller.nsi',
        'PromptInstaller.iss',
        'PromptInstaller.wxs',
        'selected_backend.log',
        'OUTPUT_PATHS.txt',
        'latest.log',
        RELEASE_LICENSE_FILENAME,
        RELEASE_NOTICES_FILENAME,
        RELEASE_README_FILENAME,
        RELEASE_MANIFEST_FILENAME,
        'release_evidence.log',
        'runtime_state_clean.log',
        'md5s.txt',
        'debug.log',
        'run.log',
        'run_faults.log',
    }


def legacy_builder_junk_candidates(root: Path) -> list[Path]:
    p = dist_dir(root)
    names = {'_internal', 'base_library.zip', 'cryptography', 'fontTools', 'greenlet', 'lxml', 'pathops', 'PySide6', 'shiboken6', 'sqlalchemy', 'zopfli'}
    candidates = [p / name for name in sorted(names)]
    for pattern in ('*.pyd', '*.dll', '*.so', '*.dylib', '*.manifest'):
        candidates.extend(sorted(p.glob(pattern)))
    return candidates


def runtime_log_candidates(root: Path) -> list[Path]:
    p = Path(root)
    names = ('debug.log', 'run.log', 'run_faults.log', 'snapshots.txt', 'Pyrite.log', 'Pyrite.json', 'ruff.txt', 'rough.txt', 'md5s.txt', 'latest.json')
    candidates = [p / name for name in names]
    for folder_name in ('logs', 'reports', 'screenshots'):
        folder = p / folder_name
        if folder.exists():
            candidates.extend([item for item in folder.rglob('*') if item.is_file()])
    return candidates




def release_runtime_state_candidates(root: Path) -> list[Path]:
    p = Path(root)
    patterns = (
        'generated/*.html',
        'generated/source_viewer_debug/*.html',
        'workflows/**/_preview_workflow.html',
        'workflows/**/_runtime_prompt.html',
    )
    out: list[Path] = []
    for pattern in patterns:
        out.extend(sorted(p.glob(pattern)))
    return [path for path in out if path.is_file()]


def release_runtime_state_is_unsafe(path: Path) -> tuple[bool, str]:
    try:
        text = File.readText(path, encoding='utf-8', errors='replace')
    except Exception as error:
        captureException(None, source='run_prompt_release.py', context='runtime-state-read', handled=True, extra=str(path))
        return True, f'unreadable:{type(error).__name__}:{error}'
    if 'window.PromptRuntimeData' in text and re.search(r'"(?:promptTitle|task|context|previousPrompt|doctypeText)"\s*:\s*""', text):
        return True, 'broken-doubled-json-runtime-data'
    markers = (
        '[HANDBOOK]',
        'Azure OpenAI — Environment Handbook',
        'Congratulations! You are fully-configured!',
        'Prompt_CWV_',
        'C:\\Prompt',
    )
    for marker in markers:
        if marker in text:
            return True, f'stale-runtime-marker:{marker}'
    if path.name in {'_preview_workflow.html', '_runtime_prompt.html'} and 'window.PromptRuntimeData' in text:
        return True, 'volatile-workflow-runtime-cache'
    if path.parent.name == 'generated' and path.suffix.lower() == '.html' and ('window.PromptRuntimeData' in text or 'previousPrompt' in text):
        return True, 'volatile-generated-runtime-cache'
    return False, 'safe-static-html'


def clean_release_runtime_state(root: Path, *, dry_run: bool = False) -> dict[str, object]:
    removed: list[dict[str, object]] = []
    kept = 0
    for path in release_runtime_state_candidates(root):
        unsafe, reason = release_runtime_state_is_unsafe(path)
        if not unsafe:
            kept += 1
            continue
        size = path.stat().st_size if path.exists() else 0
        digest = artifact_digest(path) if path.exists() else ''
        removed.append({'path': str(path), 'reason': reason, 'bytes': size, 'md5': digest})
        log(f'RELEASE:RUNTIME-STATE:CLEAN path={path} reason={reason} bytes={size} md5={digest} dry_run={dry_run}')
        if not dry_run:
            try:
                path.unlink()
            except FileNotFoundError as error:
                captureException(error, source='run_prompt_release.py', context='runtime-state-clean-missing', handled=True, extra=str(path))
            except Exception as error:
                captureException(error, source='run_prompt_release.py', context='runtime-state-clean-failed', handled=True, extra=str(path))
                warn(f'RELEASE:RUNTIME-STATE:CLEAN:FAILED path={path} {type(error).__name__}: {error}')
    summary = {'removed_count': len(removed), 'kept_count': kept, 'removed': removed[:200]}
    proof = Path(root) / 'logs' / 'runtime_state_clean.log'
    if not dry_run:
        proof.parent.mkdir(parents=True, exist_ok=True)
        File.writeText(proof, 'RUNTIME-STATE-CLEAN ' + json.dumps(summary, sort_keys=True) + '\n', encoding='utf-8')
    log('RELEASE:RUNTIME-STATE:SUMMARY ' + json.dumps({'removed_count': len(removed), 'kept_count': kept, 'proof': str(proof)}, sort_keys=True))
    return summary

def clean_runtime_logs(root: Path) -> None:
    for path in runtime_log_candidates(root):
        try:
            if path.exists() and path.is_file():
                path.unlink()
        except Exception as error:
            warn(f'LOG:CLEAN:FAILED path={path} {type(error).__name__}: {error}')


def clean_legacy_in_tree_build_folders(root: Path) -> None:
    for name in ('build', 'installer', 'release_upload'):
        candidate = Path(root) / name
        if candidate.exists() and candidate.is_dir() and not str(candidate.resolve()).startswith(str(temp_build_root(root).resolve())):
            shutil.rmtree(candidate, ignore_errors=True)
            log(f'DIST:CLEAN legacy in-tree builder folder path={candidate}')


def clean_dist(root: Path) -> None:
    p = dist_dir(root)
    clean_legacy_in_tree_build_folders(root)
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)
    p.mkdir(parents=True, exist_ok=True)
    package_stage_dir(root).mkdir(parents=True, exist_ok=True)
    log(f'DIST:CLEAN artifact-only shelf reset path={p}')


def enforce_artifact_only_dist(root: Path, *, dry_run: bool = False) -> None:
    p = dist_dir(root)
    p.mkdir(parents=True, exist_ok=True)
    allowed = set(final_artifact_names())
    removed: list[str] = []
    for item in list(p.iterdir()):
        if item.name in allowed:
            continue
        removed.append(str(item))
        if not dry_run:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                try:
                    item.unlink()
                except FileNotFoundError as error:
                    captureException(error, source='run_prompt_release.py', context='enforce-artifact-only-dist:unlink-missing', handled=True, extra=str(item))
    if removed:
        log('DIST:ARTIFACT-ONLY:CLEANED removed=' + json.dumps(removed))
    remaining_bad = [str(item) for item in p.iterdir() if item.name not in allowed]
    if remaining_bad and not dry_run:
        raise RuntimeError('dist/ contains non-artifact files after cleanup: ' + json.dumps(remaining_bad))


def copy_artifacts(root: Path, backend: str) -> Path:
    artifact = backend_stage_dir(root, backend)
    if artifact.exists():
        shutil.rmtree(artifact, ignore_errors=True)
    artifact.mkdir(parents=True, exist_ok=True)
    output = builder_output_dir(root, backend)
    candidates: list[Path] = []
    preferred = [output / APP_NAME, output / f'{APP_NAME}.exe', output / f'{APP_NAME}.dist', output / 'prompt_app.dist', output / 'prompt_app.exe']
    for p in preferred:
        if p.exists() and p not in candidates:
            candidates.append(p)
    if output.exists():
        for p in sorted(output.iterdir(), key=lambda item: item.name.lower()):
            if (p.is_dir() or p.suffix.lower() == '.exe') and p not in candidates:
                candidates.append(p)
    if not candidates:
        raise RuntimeError(f'No build artifacts found under temp builder output {output}')
    for src in candidates:
        dst = artifact / src.name
        if src.is_dir():
            File.copytree(src, dst, dirs_exist_ok=True)
        else:
            File.copy2(src, dst)
        log(f'Copied {backend} artifact: {dst}')
    return artifact


def backend_artifact_exists(root: Path, backend: str) -> bool:
    path = backend_stage_dir(root, backend)
    if not path.exists():
        log(f'BUILD:CHECK backend={backend} exists=False path={path}')
        return False
    exe_count = len(list(path.rglob('*.exe'))) if path.is_dir() else (1 if path.suffix.lower() == '.exe' else 0)
    file_count = len([p for p in path.rglob('*') if p.is_file()]) if path.is_dir() else 1
    exists = exe_count > 0 or file_count > 0
    log(f'BUILD:CHECK backend={backend} exists={exists} exe_count={exe_count} file_count={file_count} path={path}')
    return exists


INSTALLER_EXE_NAMES = ('PromptSetup.exe',)
INSTALLER_MSI_NAMES = ('PromptSetup-WiX.msi',)
APP_EXE_OUTFILE_NAMES = executable_artifact_names()
APP_ZIP_OUTFILE_NAMES: tuple[str, ...] = ()


def outfile_status(path: Path, *, label: str) -> bool:
    exists = path.exists() and path.is_file() and path.stat().st_size > 0
    size = path.stat().st_size if path.exists() and path.is_file() else 0
    valid = is_valid_release_artifact(path) if exists else False
    validator = release_artifact_label(path) if exists else 'missing'
    log(f'OUTFILE:CHECK label={label} exists={exists} valid={valid} validator={validator} size={size} path={path}')
    if exists and not valid:
        warn(f'OUTFILE:SKIP:INVALID label={label} validator={validator} path={path}')
    return bool(exists and valid)


def first_existing_outfile(root: Path, names: tuple[str, ...], *, label: str) -> Path | None:
    output = dist_dir(root)
    for name in names:
        path = output / name
        if outfile_status(path, label=f'{label}:{name}'):
            log(f'OUTFILE:FOUND label={label} path={path}')
            return path
    log(f'OUTFILE:MISSING label={label} names={list(names)}')
    return None


def installer_artifact_exists(root: Path) -> bool:
    exe = first_existing_outfile(root, INSTALLER_EXE_NAMES, label='installer-exe')
    exists = exe is not None
    log(f'BUILD:CHECK installer exists={exists} selected={exe}')
    return exists


def msi_artifact_exists(root: Path) -> bool:
    msi = first_existing_outfile(root, INSTALLER_MSI_NAMES, label='installer-msi')
    exists = msi is not None
    log(f'BUILD:CHECK installer-msi exists={exists} selected={msi}')
    return exists


def app_exe_outfile_exists(root: Path) -> bool:
    exe = first_existing_outfile(root, APP_EXE_OUTFILE_NAMES, label='app-exe-outfile')
    if exe is not None:
        return True
    zip_outfile = first_existing_outfile(root, APP_ZIP_OUTFILE_NAMES, label='app-zip-outfile')
    if zip_outfile is not None:
        log(f'BUILD:CHECK app exists=True reason=valid-zip-outfile selected={zip_outfile}')
        return True
    for backend in executable_backend_names():
        if backend_artifact_exists(root, backend):
            return True
    return False


def pyinstaller_zip_exists(root: Path) -> bool:
    return backend_artifact_exists(root, 'pyinstaller')


def nuitka_zip_exists(root: Path) -> bool:
    return backend_artifact_exists(root, 'nuitka')


def _last_windows_lock_hint(path: Path) -> str:
    if os.name != 'nt':
        return ''
    try:
        return ' On Windows this usually means Defender/indexing is still scanning the EXE, or an older copy is still running. Close the app/process and try again if the retry window expires.'
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='last-windows-lock-hint', handled=True)
        return ''


def _wait_for_file_copy_ready(path: Path, *, label: str, timeout_seconds: float = 75.0) -> None:
    deadline = time.monotonic() + max(1.0, float(timeout_seconds or 75.0))
    last_error: BaseException | None = None
    attempts = 0
    while True:
        attempts += 1
        try:
            if not path.exists() or not path.is_file():
                raise FileNotFoundError(str(path))
            with File.tracedOpen(path, 'rb') as handle:
                handle.read(1)
            if attempts > 1:
                log(f'FILE-LOCK:READY label={label} path={path} attempts={attempts}')
            return
        except BaseException as error:
            last_error = error
            if time.monotonic() >= deadline:
                raise RuntimeError(f'{label} stayed locked/unreadable after {attempts} attempts: {path}; last={type(error).__name__}: {error}{_last_windows_lock_hint(path)}') from error
            if attempts == 1 or attempts % 10 == 0:
                warn(f'FILE-LOCK:WAIT label={label} path={path} attempts={attempts} reason={type(error).__name__}: {error}')
            time.sleep(min(2.0, 0.20 + attempts * 0.10))


def _unlink_with_retries(path: Path, *, label: str, timeout_seconds: float = 45.0) -> None:
    if not path.exists():
        return
    deadline = time.monotonic() + max(1.0, float(timeout_seconds or 45.0))
    attempts = 0
    while path.exists():
        attempts += 1
        try:
            path.unlink()
            if attempts > 1:
                log(f'FILE-LOCK:UNLINKED label={label} path={path} attempts={attempts}')
            return
        except BaseException as error:
            if time.monotonic() >= deadline:
                raise RuntimeError(f'{label} could not replace existing output because it stayed locked: {path}; last={type(error).__name__}: {error}{_last_windows_lock_hint(path)}') from error
            if attempts == 1 or attempts % 10 == 0:
                warn(f'FILE-LOCK:WAIT-UNLINK label={label} path={path} attempts={attempts} reason={type(error).__name__}: {error}')
            time.sleep(min(2.0, 0.20 + attempts * 0.10))


def _copy_file_with_retries(source: Path, output_path: Path, *, label: str, timeout_seconds: float = 90.0) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_name(output_path.name + '.copying')
    deadline = time.monotonic() + max(1.0, float(timeout_seconds or 90.0))
    attempts = 0
    last_error: BaseException | None = None
    _wait_for_file_copy_ready(source, label=f'{label}:source')
    _unlink_with_retries(temp_path, label=f'{label}:temp')
    while True:
        attempts += 1
        try:
            _unlink_with_retries(temp_path, label=f'{label}:temp')
            File.copy2(source, temp_path)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise RuntimeError(f'temporary copy missing/empty: {temp_path}')
            _unlink_with_retries(output_path, label=f'{label}:target')
            os.replace(str(temp_path), str(output_path))
            if attempts > 1:
                log(f'FILE-LOCK:COPIED label={label} source={source} target={output_path} attempts={attempts}')
            return
        except BaseException as error:
            last_error = error
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except BaseException:
                pass
            if time.monotonic() >= deadline:
                pending = output_path.with_name(output_path.stem + '.pending-' + _dt.datetime.now().strftime('%Y%m%d_%H%M%S') + output_path.suffix)
                try:
                    File.copy2(source, pending)
                    warn(f'FILE-LOCK:PENDING-COPY label={label} source={source} locked_target={output_path} pending={pending}; preserving newly built EXE instead of losing it')
                except BaseException as pending_error:
                    captureException(pending_error, source='run_prompt_release.py', context=f'{label}:pending-copy', handled=True, extra=f'source={source} target={pending}')
                raise RuntimeError(f'{label} failed copying final EXE after {attempts} attempts source={source} target={output_path}; last={type(error).__name__}: {error}{_last_windows_lock_hint(output_path)}') from error
            if attempts == 1 or attempts % 10 == 0:
                warn(f'FILE-LOCK:WAIT-COPY label={label} attempts={attempts} source={source} target={output_path} reason={type(error).__name__}: {error}')
            time.sleep(min(2.5, 0.25 + attempts * 0.15))


def run_frozen_import_smoke(root: Path, exe_path: Path, *, dry_run: bool, label: str) -> None:
    if dry_run:
        log(f'FROZEN-IMPORT-SMOKE:DRY-RUN label={label} exe={exe_path}')
        return
    if os.name != 'nt':
        log(f'FROZEN-IMPORT-SMOKE:SKIP label={label} reason=non-windows host exe={exe_path}')
        return
    if not exe_path.exists():
        warn(f'FROZEN-IMPORT-SMOKE:SKIP label={label} reason=missing-exe exe={exe_path}')
        return
    try:
        completed = PhaseProcess.run([str(exe_path), '--frozen-import-smoke'], cwd=str(root), capture_output=True, text=True, timeout=90, check=False, phase_name=f'{label}:frozen-import-smoke')
        stdout_text = str(completed.stdout or '').strip()
        stderr_text = str(completed.stderr or '').strip()
        if stdout_text:
            log(f'FROZEN-IMPORT-SMOKE:STDOUT label={label} {stdout_text[-4000:]}')
        if stderr_text:
            warn(f'FROZEN-IMPORT-SMOKE:STDERR label={label} {stderr_text[-4000:]}')
        if int(completed.returncode or 0) != 0:
            raise RuntimeError(f'frozen import smoke failed rc={completed.returncode} exe={exe_path}')
        log(f'FROZEN-IMPORT-SMOKE:OK label={label} exe={exe_path}')
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context=f'frozen-import-smoke:{label}', handled=True, extra=str(exe_path))
        warn(f'FROZEN-IMPORT-SMOKE:FAILED label={label} {type(error).__name__}: {error}')
        raise


def _copy_first_exe_to_dist(artifact: Path, output_path: Path, *, label: str) -> Path:
    candidates = sorted(
        [p for p in artifact.rglob('*.exe') if p.is_file()],
        key=lambda path: (0 if path.name.lower() == f'{APP_NAME.lower()}.exe' else 1, len(str(path)), str(path).lower()),
    )
    if not candidates:
        raise RuntimeError(f'{label} build produced no executable in backend artifact stage: {artifact}')
    source = candidates[0]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    log_now_creating(output_path, source, label)
    _copy_file_with_retries(source, output_path, label=label)
    if not is_valid_release_artifact(output_path):
        raise RuntimeError(f'{label} output is not a valid Windows executable: {output_path} validator={release_artifact_label(output_path)}')
    log_artifact_success(output_path, label)
    return output_path


def build_pyinstaller(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    final_exe = dist_dir(root) / PYINSTALLER_EXE_NAME
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend=pyinstaller reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, 'pyinstaller', context='skip-existing')
        return backend_stage_dir(root, 'pyinstaller') if backend_stage_dir(root, 'pyinstaller').exists() else final_exe
    ensure_module('PyInstaller', 'pyinstaller', root, dry_run)
    reset_backend_scratch(root, 'pyinstaller')
    log_now_creating(final_exe, target, 'PyInstaller standalone executable')
    log('PYINSTALLER:MODE onefile selected because --build must create a runnable EXE without a sibling _internal folder')
    sep = ';' if os.name == 'nt' else ':'
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--distpath', str(builder_output_dir(root, 'pyinstaller')), '--workpath', str(pyinstaller_work_dir(root)), '--specpath', str(pyinstaller_spec_dir(root)), '--windowed', '--name', APP_NAME, '--version-file', str(version_file(root))]
    icon = icon_path(root)
    if icon:
        cmd.extend(['--icon', str(icon)])
    for d in data_dirs(root):
        cmd.extend(['--add-data', f'{d}{sep}{d.name}'])
    for f in data_files(root):
        cmd.extend(['--add-data', f'{f}{sep}{f.name}'])
    # frozen_prompt_entry imports prompt_app from inside main().  Make it an
    # explicit hidden import so onefile builds carry the real application module.
    # PyInstaller documents --hidden-import for imports not visible to normal
    # analysis, and this exact omission caused the 0-EXE v214 run.
    cmd.extend(['--hidden-import', 'prompt_app'])
    cmd.extend(['--collect-all', 'PySide6'])
    for mod in optional_importable_modules(('PySide6.QtCore','PySide6.QtGui','PySide6.QtWidgets','PySide6.QtPrintSupport','PySide6.QtWebChannel','PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtPdf','PySide6.QtPdfWidgets'), dry_run=dry_run):
        cmd.extend(['--hidden-import', mod])
    cmd.extend(['--collect-all', 'sqlalchemy'])
    for mod in optional_importable_modules(('sqlalchemy', 'sqlalchemy.orm', 'sqlalchemy.orm.strategies', 'sqlalchemy.orm.strategy_options', 'sqlalchemy.orm.loading', 'sqlalchemy.orm.context', 'sqlalchemy.orm.properties', 'sqlalchemy.orm.dependency', 'sqlalchemy.sql.default_comparator'), dry_run=dry_run):
        cmd.extend(['--hidden-import', mod])
    cmd.append(str(target))
    rc = run(cmd, cwd=root, label='PyInstaller build', dry_run=dry_run)
    if rc != 0:
        raise RuntimeError(f'PyInstaller failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from PyInstaller onefile output')
        return None
    artifact = copy_artifacts(root, 'pyinstaller')
    if (artifact / '_internal').exists() or any(child.is_dir() and (child / '_internal').exists() for child in artifact.iterdir()):
        raise RuntimeError('PyInstaller produced a onedir bundle with _internal even though --build requires standalone onefile EXEs. Refusing to copy a broken onedir exe.')
    _copy_first_exe_to_dist(artifact, final_exe, label='PyInstaller standalone executable')
    run_frozen_import_smoke(root, final_exe, dry_run=dry_run, label='PyInstaller')
    finalize_backend_release(root, 'pyinstaller', artifact, final_exe, label='PyInstaller standalone executable')
    log(f'PyInstaller standalone backend artifact ready in temp: path={artifact}')
    return artifact


def build_nuitka(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    final_exe = dist_dir(root) / NUITKA_EXE_NAME
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend=nuitka reason=existing-final-exe path={final_exe}')
        return backend_stage_dir(root, 'nuitka') if backend_stage_dir(root, 'nuitka').exists() else final_exe
    ensure_module('nuitka', 'nuitka', root, dry_run)
    version_rc = run([sys.executable, '-m', 'nuitka', '--version'], cwd=root, label='Nuitka version probe', timeout=90, dry_run=dry_run, mirror_all_output_to_debug=True)
    if version_rc != 0:
        warn(f'NUITKA:VERSION-PROBE:FAILED rc={version_rc}; continuing so the real build captures the actionable compiler error')
    reset_backend_scratch(root, 'nuitka')
    log_now_creating(final_exe, target, 'Nuitka standalone executable')
    log('NUITKA:MODE onefile+standalone selected because --build must create a runnable EXE without sibling DLL folders')
    report_path = temp_build_root(root) / 'nuitka-report.xml'
    cmd = [
        sys.executable, '-m', 'nuitka',
        '--standalone', '--onefile', '--assume-yes-for-downloads', '--enable-plugin=pyside6', '--include-qt-plugins=qml',
        '--include-module=prompt_app',
        '--include-package=sqlalchemy',
        '--include-module=sqlalchemy.orm.strategies',
        '--include-module=sqlalchemy.orm.strategy_options',
        '--include-module=sqlalchemy.orm.loading',
        '--include-module=sqlalchemy.orm.context',
        '--include-module=sqlalchemy.orm.properties',
        '--include-module=sqlalchemy.orm.dependency',
        '--include-module=sqlalchemy.sql.default_comparator',
        f'--output-dir={builder_output_dir(root, "nuitka")}',
        f'--output-filename={APP_NAME}',
        f'--company-name={METADATA["CompanyName"]}',
        f'--product-name={METADATA["ProductName"]}',
        f'--file-version={METADATA["FileVersion"]}',
        f'--product-version={METADATA["ProductVersion"]}',
        f'--file-description={METADATA["FileDescription"]}',
        f'--copyright={METADATA["LegalCopyright"]}',
        f'--trademarks={METADATA["LegalTrademarks"]}',
    ]
    icon = icon_path(root)
    if icon:
        cmd.append(f'--windows-icon-from-ico={icon}')
    for d in data_dirs(root):
        cmd.append(f'--include-data-dir={d}={d.name}')
    for f in data_files(root):
        cmd.append(f'--include-data-file={f}={f.name}')
    cmd.append(str(target))
    if str(os.environ.get('PROMPT_NUITKA_REPORT', '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        warn(f'NUITKA:REPORT:ENABLED path={report_path}; disable PROMPT_NUITKA_REPORT if report-only missing generated files break the build')
        cmd.append(f'--report={report_path}')
    else:
        log('NUITKA:REPORT:DISABLED reason=Nuitka report writing can fail after successful EXE creation when generated log/data files disappear')
    rc = run(cmd, cwd=root, label='Nuitka build', timeout=7200, dry_run=dry_run, mirror_all_output_to_debug=True, raw_log_path=root / 'logs' / 'Nuitka_build.raw.log')
    if rc != 0:
        possible = builder_output_dir(root, 'nuitka') / f'{APP_NAME}.exe'
        if possible.exists() and is_valid_release_artifact(possible):
            warn(f'NUITKA:EXIT-NONZERO-BUT-EXE-EXISTS accepting created EXE path={possible} rc={rc}')
        else:
            raise RuntimeError(f'Nuitka failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from Nuitka onefile output')
        return None
    artifact = copy_artifacts(root, 'nuitka')
    _copy_first_exe_to_dist(artifact, final_exe, label='Nuitka standalone executable')
    run_frozen_import_smoke(root, final_exe, dry_run=dry_run, label='Nuitka')
    finalize_backend_release(root, 'nuitka', artifact, final_exe, label='Nuitka standalone executable')
    log(f'Nuitka standalone backend artifact ready in temp: path={artifact}')
    return artifact



def build_cxfreeze(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    backend = 'cx_freeze'
    final_exe = backend_final_exe_path(root, backend)
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend={backend} reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, backend, context='skip-existing')
        return backend_stage_dir(root, backend) if backend_stage_dir(root, backend).exists() else final_exe
    ensure_module('cx_Freeze', 'cx_Freeze', root, dry_run)
    reset_backend_scratch(root, backend)
    script = write_cxfreeze_setup(root, target)
    log_now_creating(final_exe, script, 'cx_Freeze executable')
    log('CX_FREEZE:MODE onedir backend; final dist receives the backend-generated EXE and temp backend keeps the sibling runtime files')
    rc = run([sys.executable, str(script), 'build_exe'], cwd=root, label='cx_Freeze build', timeout=3600, dry_run=dry_run, raw_log_path=root / 'logs' / 'cx_Freeze_build.raw.log')
    if rc != 0:
        raise RuntimeError(f'cx_Freeze failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from cx_Freeze output')
        return None
    return materialize_first_exe_from_tree(root, backend, builder_output_dir(root, backend), final_exe, label='cx_Freeze executable')


def build_py2exe(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    backend = 'py2exe'
    final_exe = backend_final_exe_path(root, backend)
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend={backend} reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, backend, context='skip-existing')
        return backend_stage_dir(root, backend) if backend_stage_dir(root, backend).exists() else final_exe
    if os.name != 'nt' and not dry_run:
        raise RuntimeError('py2exe is Windows-only; run this backend on Windows')
    if sys.version_info >= (3, 11) and not dry_run:
        raise RuntimeError(f'py2exe currently has no compatible wheel for Python {sys.version_info.major}.{sys.version_info.minor}; use Python 3.10 for this optional backend or omit py2exe from PROMPT_EXE_BACKENDS')
    ensure_module('py2exe', 'py2exe', root, dry_run)
    reset_backend_scratch(root, backend)
    script = write_py2exe_setup(root, target)
    log_now_creating(final_exe, script, 'py2exe executable')
    log('PY2EXE:MODE Windows GUI executable backend; Python 3.12+ uses bundle_files=3, so temp backend keeps sibling runtime files')
    rc = run([sys.executable, str(script), 'py2exe'], cwd=root, label='py2exe build', timeout=3600, dry_run=dry_run, raw_log_path=root / 'logs' / 'py2exe_build.raw.log')
    if rc != 0:
        raise RuntimeError(f'py2exe failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from py2exe output')
        return None
    return materialize_first_exe_from_tree(root, backend, builder_output_dir(root, backend), final_exe, label='py2exe executable')


def build_pyoxidizer(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    backend = 'pyoxidizer'
    final_exe = backend_final_exe_path(root, backend)
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend={backend} reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, backend, context='skip-existing')
        return backend_stage_dir(root, backend) if backend_stage_dir(root, backend).exists() else final_exe
    pyoxidizer_cmd: list[str]
    if dry_run:
        pyoxidizer_cmd = [sys.executable, '-m', 'pyoxidizer']
        ensure_module('pyoxidizer', 'pyoxidizer', root, dry_run)
    elif importable('pyoxidizer'):
        pyoxidizer_cmd = [sys.executable, '-m', 'pyoxidizer']
    else:
        command = command_path('pyoxidizer')
        if not command:
            cargo = ensure_command('cargo', label='PyOxidizer', root=root, dry_run=dry_run, install_hint='Install Rust/rustup; PyOxidizer is a Rust application.')
            install_root = builder_output_dir(root, 'pyoxidizer') / 'cargo_install'
            rc = run([cargo, 'install', 'pyoxidizer', '--force', '--root', str(install_root)], cwd=root, label='PyOxidizer cargo install', timeout=7200, mirror_all_output_to_debug=True, raw_log_path=root / 'logs' / 'PyOxidizer_cargo_install.raw.log')
            if rc != 0:
                raise RuntimeError(f'PyOxidizer cargo install failed with exit code {rc}; install Rust/PyOxidizer or omit pyoxidizer from PROMPT_EXE_BACKENDS')
            command = command_path('pyoxidizer')
            local_command = install_root / 'bin' / ('pyoxidizer.exe' if os.name == 'nt' else 'pyoxidizer')
            if not command and local_command.exists():
                command = str(local_command)
            if not command:
                raise RuntimeError('PyOxidizer command not found after cargo install')
        pyoxidizer_cmd = [command]
    reset_backend_scratch(root, backend)
    config = write_pyoxidizer_config(root, target)
    log_now_creating(final_exe, config, 'PyOxidizer executable')
    log('PYOXIDIZER:MODE generated pyoxidizer.bzl; PyOxidizer may download/cache Python/Rust resources on first run')
    rc = run([*pyoxidizer_cmd, 'build'], cwd=config.parent, label='PyOxidizer build', timeout=7200, dry_run=dry_run, raw_log_path=root / 'logs' / 'PyOxidizer_build.raw.log')
    if rc != 0:
        raise RuntimeError(f'PyOxidizer failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from PyOxidizer output')
        return None
    return materialize_first_exe_from_tree(root, backend, config.parent, final_exe, label='PyOxidizer executable')


def build_pyapp(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    backend = 'pyapp'
    final_exe = backend_final_exe_path(root, backend)
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend={backend} reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, backend, context='skip-existing')
        return backend_stage_dir(root, backend) if backend_stage_dir(root, backend).exists() else final_exe
    cargo = ensure_command('cargo', label='PyApp', root=root, dry_run=dry_run, install_hint='Install Rust/rustup so `cargo install pyapp` can build the PyApp wrapper.')
    manifest = write_pyapp_manifest(root, target)
    work = manifest.parent
    log_now_creating(final_exe, manifest, 'PyApp executable')
    log('PYAPP:MODE cargo install pyapp wrapper with PYAPP_* environment configuration')
    env = os.environ.copy()
    for raw_line in File.readText(manifest, encoding='utf-8', errors='replace').splitlines():
        if '=' not in raw_line or raw_line.strip().startswith('#'):
            continue
        key, value = raw_line.split('=', 1)
        env[key.strip()] = value.strip()
        log(f'PYAPP:ENV {key.strip()}={value.strip()}')
    env['CARGO_TARGET_DIR'] = str(work / 'target')
    install_root = work / 'install'
    label = 'PyApp build'
    raw_log = root / 'logs' / 'PyApp_build.raw.log'
    cmd = [cargo, 'install', 'pyapp', '--force', '--root', str(install_root)]
    rc = run(cmd, cwd=work, label=label, timeout=7200, dry_run=dry_run, mirror_all_output_to_debug=True, raw_log_path=raw_log, env=env)
    if rc != 0:
        raise RuntimeError(f'PyApp failed with exit code {rc}')
    if dry_run:
        return None
    expected = install_root / 'bin' / ('pyapp.exe' if os.name == 'nt' else 'pyapp')
    if expected.exists():
        log(f'PYAPP:OUTPUT expected={expected}')
    return materialize_first_exe_from_tree(root, backend, install_root, final_exe, label='PyApp executable')


def build_briefcase(root: Path, target: Path, dry_run: bool, *, force: bool = False) -> Path | None:
    target = release_entrypoint_path(root, target)
    backend = 'briefcase'
    final_exe = backend_final_exe_path(root, backend)
    if not force and final_exe.exists() and is_valid_release_artifact(final_exe):
        log(f'BUILD:SKIP backend={backend} reason=existing-final-exe path={final_exe}')
        log_executable_md5_for_backend(root, backend, context='skip-existing')
        return backend_stage_dir(root, backend) if backend_stage_dir(root, backend).exists() else final_exe
    ensure_module('briefcase', 'briefcase', root, dry_run)
    reset_backend_scratch(root, backend)
    project = write_briefcase_project(root, target)
    log_now_creating(final_exe, project / 'pyproject.toml', 'Briefcase/BeeWare executable')
    log('BRIEFCASE:MODE explicit windows app backend; create+build produces a Windows App folder containing the stub EXE')
    for label, command, raw_name in (
        ('Briefcase create', [sys.executable, '-m', 'briefcase', 'create', 'windows', 'app', '-v'], 'Briefcase_create.raw.log'),
        ('Briefcase build', [sys.executable, '-m', 'briefcase', 'build', 'windows', 'app', '-u', '-r', '--update-resources', '-v'], 'Briefcase_build.raw.log'),
    ):
        rc = run(command, cwd=project, label=label, timeout=7200, dry_run=dry_run, raw_log_path=root / 'logs' / raw_name)
        if rc != 0:
            raise RuntimeError(f'Briefcase failed with exit code {rc}: {quote_cmd(command)}')
    if dry_run:
        log(f'Dry run: would create {final_exe} from Briefcase output')
        return None
    return materialize_first_exe_from_tree(root, backend, project, final_exe, label='Briefcase/BeeWare executable')


def executable_backend_builders() -> dict[str, object]:
    return {
        'pyinstaller': build_pyinstaller,
        'nuitka': build_nuitka,
        'cx_freeze': build_cxfreeze,
        'py2exe': build_py2exe,
        'pyoxidizer': build_pyoxidizer,
        'pyapp': build_pyapp,
        'briefcase': build_briefcase,
    }

def tree_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file()) if path.exists() else 0


def select_smaller(root: Path) -> Path | None:
    artifact = package_stage_dir(root)
    sizes = {name: tree_size(artifact / name) for name in executable_backend_names() if (artifact / name).exists()}
    if not sizes:
        return None
    selected = min(sizes, key=sizes.get)
    selected_dir = temp_build_root(root) / 'selected_backend'
    if selected_dir.exists():
        shutil.rmtree(selected_dir, ignore_errors=True)
    selected_dir.mkdir(parents=True, exist_ok=True)
    for child in (artifact / selected).iterdir():
        dst = selected_dir / child.name
        if child.is_dir():
            File.copytree(child, dst, dirs_exist_ok=True)
        else:
            File.copy2(child, dst)
    manifest = {'selected_backend': selected, 'sizes': sizes, 'selected_path': str(selected_dir), 'created_utc': utc_now()}
    File.writeText(selected_dir / 'selected_backend.log', json.dumps(manifest, indent=2), encoding='utf-8')
    exe = sorted(selected_dir.rglob('*.exe'), key=lambda path: (0 if path.name.lower() == 'prompt.exe' else 1, len(str(path)), str(path).lower()))
    if exe:
        out_exe = dist_dir(root) / f'{APP_NAME}.exe'
        log_now_creating(out_exe, exe[0], 'selected executable')
        File.copy2(exe[0], out_exe)
        log_artifact_success(out_exe, 'selected executable')
    else:
        warn(f'Selected backend has no executable to copy into {dist_dir(root) / f"{APP_NAME}.exe"}')
    log(f'Selected backend: {selected} ({sizes[selected]} bytes)')
    return selected_dir


def nsis_escape(value: object) -> str:
    return str(value or '').replace('$', '$$').replace('"', '$\\"')


def installer_dir_looks_like_bundle(candidate: Path) -> bool:
    path = Path(candidate)
    if not path.exists() or not path.is_dir():
        return False
    if (path / '_internal').exists():
        return True
    if any((path / name).exists() for name in (f'{APP_NAME}.exe', 'Prompt.exe', 'prompt_app.exe', 'start.exe')):
        return True
    if (path / 'assets' / 'assets.zip').exists() or (path / 'prompts').exists() or (path / 'workflows').exists():
        return True
    return False


def installer_content_root(source: Path | None) -> Path | None:
    if not source:
        return None
    source = Path(source)
    if source.is_file():
        return source
    for child_name in (APP_NAME, 'Prompt'):
        child = source / child_name
        if installer_dir_looks_like_bundle(child):
            return child
    children = [child for child in source.iterdir()] if source.exists() and source.is_dir() else []
    bundle_children = [child for child in children if installer_dir_looks_like_bundle(child)]
    if len(bundle_children) == 1 and not installer_dir_looks_like_bundle(source):
        return bundle_children[0]
    # PyInstaller --onefile creates a single executable. The selected_backend
    # staging directory may also contain metadata such as selected_backend.json;
    # installers must package only the executable, not that metadata. Onedir
    # bundles are still returned as directories because they contain _internal.
    if source.exists() and source.is_dir() and not (source / '_internal').exists():
        preferred_exes = [source / f'{APP_NAME}.exe', source / 'Prompt.exe', source / 'prompt_app.exe']
        for exe in preferred_exes:
            if exe.exists() and exe.is_file():
                return exe
    return source


def app_exe_rel(source: Path | None) -> str:
    source = installer_content_root(source)
    if not source:
        return f'{APP_NAME}.exe'
    if source.is_file():
        return source.name
    matches = sorted(source.rglob('*.exe'), key=lambda p: (0 if p.name.lower() == f'{APP_NAME.lower()}.exe' else 1, len(str(p))))
    return str(matches[0].relative_to(source)).replace('/', '\\') if matches else f'{APP_NAME}.exe'


def nsis_install_commands(source: Path | None) -> str:
    source = installer_content_root(source)
    if not source:
        return '  ; Dry-run placeholder: application files are installed after real build.'
    if source.is_file():
        return f'  File /oname=$INSTDIR\\{nsis_escape(source.name)} "{nsis_escape(source)}"'
    return f'  File /r "{nsis_escape(source / "*")}"'


def find_makensis() -> str:
    log('NSIS:FIND:BEGIN command=makensis.exe')
    candidates: list[str | None] = [shutil.which('makensis'), shutil.which('makensis.exe')]
    for key in ('MAKENSIS_EXE', 'NSIS_MAKENSIS', 'NSIS_HOME', 'NSISDIR', 'ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        value = os.environ.get(key, '')
        log(f'NSIS:FIND:ENV name={key} value={value!r}')
        if value:
            root = Path(value)
            candidates.extend([
                str(root),
                str(root / 'makensis.exe'),
                str(root / 'NSIS' / 'makensis.exe'),
                str(root / 'Programs' / 'NSIS' / 'makensis.exe'),
            ])
    candidates.extend([r'C:\Program Files (x86)\NSIS\makensis.exe', r'C:\Program Files\NSIS\makensis.exe'])
    seen: set[str] = set()
    for c in candidates:
        if not c:
            continue
        key = str(c).lower()
        if key in seen:
            continue
        seen.add(key)
        path = Path(c)
        exists = path.exists()
        log(f'NSIS:FIND:CANDIDATE exists={exists} path={path}')
        if exists and path.is_file():
            selected = str(path.resolve())
            log(f'NSIS:FIND:SELECTED path={selected}')
            return selected
    warn('NSIS:FIND:FAILED makensis.exe not found; install NSIS or set MAKENSIS_EXE/NSIS_MAKENSIS')
    return ''


def write_nsis(root: Path, source: Path | None) -> Path:
    script_dir = installer_script_dir(root)
    script_dir.mkdir(parents=True, exist_ok=True)
    out = dist_dir(root) / 'PromptSetup.exe'
    dist_dir(root).mkdir(parents=True, exist_ok=True)
    icon = icon_path(root)
    icon_lines = f'Icon "{nsis_escape(icon)}"\nUninstallIcon "{nsis_escape(icon)}"' if icon else ''
    script = f'''Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
Name "Prompt"
OutFile "{nsis_escape(out)}"
InstallDir "$LOCALAPPDATA\\Programs\\Prompt"
InstallDirRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "InstallLocation"
RequestExecutionLevel user
VIProductVersion "{VERSION}"
VIAddVersionKey "ProductName" "Prompt"
VIAddVersionKey "CompanyName" "{METADATA['CompanyName']}"
VIAddVersionKey "FileDescription" "{METADATA['FileDescription']}"
VIAddVersionKey "FileVersion" "{VERSION}"
VIAddVersionKey "ProductVersion" "{VERSION}"
{icon_lines}
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
Section "Install"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
{nsis_install_commands(source)}
  ExecWait '"$SYSDIR\\attrib.exe" -R "$INSTDIR\\*.*" /S /D'
  ExecWait '"$SYSDIR\\attrib.exe" -R "$INSTDIR" /D'
  WriteUninstaller "$INSTDIR\\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\\Prompt"
  CreateShortcut "$SMPROGRAMS\\Prompt\\Prompt.lnk" "$INSTDIR\\{app_exe_rel(source)}"
  CreateShortcut "$SMPROGRAMS\\Prompt\\Uninstall.lnk" "$INSTDIR\\Uninstall.exe"
  CreateShortcut "$DESKTOP\\Prompt.lnk" "$INSTDIR\\{app_exe_rel(source)}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "DisplayName" "Prompt"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "DisplayVersion" "{VERSION}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "Publisher" "{METADATA['CompanyName']}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "DisplayIcon" "$INSTDIR\\{app_exe_rel(source)}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "UninstallString" "$\\\"$INSTDIR\\Uninstall.exe$\\\""
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "QuietUninstallString" "$\\\"$INSTDIR\\Uninstall.exe$\\\" /S"
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "NoModify" 1
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "NoRepair" 1
  ${{GetSize}} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt" "EstimatedSize" "$0"
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\\Prompt.lnk"
  RMDir /r "$SMPROGRAMS\\Prompt"
  ExecWait '"$SYSDIR\\attrib.exe" -R "$INSTDIR\\*.*" /S /D'
  ExecWait '"$SYSDIR\\attrib.exe" -R "$INSTDIR" /D'
  ${{If}} "$INSTDIR" != ""
    RMDir /r "$INSTDIR"
  ${{EndIf}}
  DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Prompt"
SectionEnd
'''
    path = script_dir / 'PromptInstaller.nsi'
    File.writeText(path, script, encoding='utf-8')
    return path


def build_installer(root: Path, selected: Path | None, dry_run: bool, *, force: bool = False) -> Path:
    primary = dist_dir(root) / 'PromptSetup.exe'
    legacy = primary
    if not force and installer_artifact_exists(root):
        log('BUILD:SKIP installer-exe reason=existing-outfile delete dist/PromptSetup.exe to rebuild')
        return first_existing_outfile(root, INSTALLER_EXE_NAMES, label='installer-exe-return') or primary
    script = write_nsis(root, selected)
    log(f'NSIS:SCRIPT path={script} output={primary} uninstaller=WriteUninstaller')
    log_now_creating(primary, script, 'NSIS installer')
    if dry_run:
        log(f'Dry run: would create {primary} from {script}')
        return primary
    try:
        from tools.installer_tools import NsisInstallerTool
        makensis = NsisInstallerTool(root, logger=log, dry_run=dry_run).ensure_installed()
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='nsis-ensure-installed')
        raise RuntimeError('NSIS makensis.exe discovery/install failed; cannot build PromptSetup.exe. Install with: winget install -e --id NSIS.NSIS --accept-package-agreements --accept-source-agreements') from error
    if not makensis:
        raise RuntimeError('NSIS makensis.exe not found and automatic install did not resolve it; cannot build PromptSetup.exe. Install with: winget install -e --id NSIS.NSIS --accept-package-agreements --accept-source-agreements')
    rc = run([makensis, str(script)], cwd=root, label='NSIS installer build', timeout=1800)
    if rc != 0:
        raise RuntimeError(f'NSIS failed with exit code {rc}')
    if not is_valid_release_artifact(primary):
        raise RuntimeError(f'NSIS output is not a valid Windows installer: {primary} validator={release_artifact_label(primary) if primary.exists() else "missing"}')
    log(f'NSIS:VALID output={primary} validator={release_artifact_label(primary)} size={primary.stat().st_size} uninstaller=WriteUninstaller')
    log_artifact_success(primary, 'NSIS installer')
    if primary.exists() and primary.is_file() and legacy != primary and not legacy.exists():
        File.copy2(primary, legacy)
        log(f'NSIS:ALIAS action=copy source={primary} alias={legacy}')
    return primary


def wix_id(prefix: str, value: object) -> str:
    digest = hashlib.md5(str(value).encode('utf-8', errors='replace')).hexdigest()
    return f'{prefix}_{digest[:28]}'


def wix_guid(value: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'prompt-installer:' + str(value))).upper()


def find_wix_tools() -> dict[str, str]:
    log('MSI:FIND:BEGIN tools=wix.exe/candle.exe/light.exe')
    env_candidates: list[Path] = []
    for key in ('WIX_EXE', 'WIX', 'WIX_HOME', 'WIXBIN', 'ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        value = os.environ.get(key, '')
        log(f'MSI:FIND:ENV name={key} value={value!r}')
        if value:
            root = Path(value)
            env_candidates.extend([
                root,
                root / 'wix.exe',
                root / 'bin' / 'wix.exe',
                root / 'candle.exe',
                root / 'bin' / 'candle.exe',
                root / 'Wix Toolset v3.14' / 'bin' / 'candle.exe',
                root / 'WiX Toolset v3.14' / 'bin' / 'candle.exe',
            ])
    wix_candidates: list[str | None] = [shutil.which('wix'), shutil.which('wix.exe')]
    candle_candidates: list[str | None] = [shutil.which('candle'), shutil.which('candle.exe')]
    light_candidates: list[str | None] = [shutil.which('light'), shutil.which('light.exe')]
    for candidate in env_candidates:
        s = str(candidate)
        low = s.lower()
        if low.endswith('wix.exe'):
            wix_candidates.append(s)
        if low.endswith('candle.exe'):
            candle_candidates.append(s)
            light_candidates.append(str(Path(s).with_name('light.exe')))
        elif candidate.is_dir():
            wix_candidates.append(str(candidate / 'wix.exe'))
            candle_candidates.append(str(candidate / 'candle.exe'))
            light_candidates.append(str(candidate / 'light.exe'))
    tools: dict[str, str] = {}
    for name, candidates in (('wix', wix_candidates), ('candle', candle_candidates), ('light', light_candidates)):
        seen: set[str] = set()
        for raw in candidates:
            if not raw:
                continue
            key = str(raw).lower()
            if key in seen:
                continue
            seen.add(key)
            path = Path(raw)
            exists = path.exists()
            log(f'MSI:FIND:CANDIDATE tool={name} exists={exists} path={path}')
            if exists and path.is_file() and name not in tools:
                tools[name] = str(path.resolve())
                log(f'MSI:FIND:SELECTED tool={name} path={tools[name]}')
                break
    if 'wix' not in tools and not ({'candle', 'light'} <= set(tools)):
        warn('MSI:FIND:FAILED install WiX Toolset or set WIX_EXE/WIX/WIX_HOME/WIXBIN; install.msi cannot be built yet')
    return tools


def write_wix(root: Path, source: Path | None, *, schema_version: str = 'v3') -> Path:
    script_dir = installer_script_dir(root)
    script_dir.mkdir(parents=True, exist_ok=True)
    wxs = script_dir / 'PromptInstaller.wxs'
    if source is None or not source.exists():
        raise RuntimeError('MSI build needs a selected executable/application folder source')
    files: list[Path]
    base: Path
    if source.is_file():
        base = source.parent
        files = [source]
    else:
        base = source
        files = sorted([path for path in source.rglob('*') if path.is_file()], key=lambda item: str(item.relative_to(base)).lower())
    if not files:
        raise RuntimeError(f'MSI source has no files: {source}')
    directories: dict[Path, str] = {Path('.'): 'INSTALLFOLDER'}
    for file_path in files:
        rel_parent = file_path.relative_to(base).parent
        current = Path('.')
        for part in rel_parent.parts:
            current = current / part
            directories.setdefault(current, wix_id('DIR', current))
    dir_children: dict[Path, list[Path]] = {path: [] for path in directories}
    for dir_path in directories:
        if dir_path == Path('.'):
            continue
        dir_children.setdefault(dir_path.parent, []).append(dir_path)

    def directory_xml_lines(root_dir: Path = Path('.')) -> list[str]:
        lines: list[str] = []
        stack: list[tuple[Path, str, bool]] = [(root_dir, '        ', False)]
        while stack:
            dir_path, indent, closing = stack.pop()
            if closing:
                lines.append(f'{indent}</Directory>')
                continue
            children = sorted(dir_children.get(dir_path, []), key=lambda item: str(item).lower())
            for child in reversed(children):
                lines.append(f'{indent}<Directory Id="{directories[child]}" Name="{child.name}">')
                stack.append((child, indent, True))
                stack.append((child, indent + '  ', False))
        return lines


    components: list[str] = []
    for file_path in files:
        rel = file_path.relative_to(base)
        dir_id = directories.get(rel.parent, 'INSTALLFOLDER')
        comp_id = wix_id('CMP', rel)
        file_id = wix_id('FIL', rel)
        src = str(file_path.resolve()).replace('&', '&amp;').replace('"', '&quot;')
        components.append(f'    <Component Id="{comp_id}" Directory="{dir_id}" Guid="{wix_guid(rel)}"><File Id="{file_id}" Source="{src}" KeyPath="yes" /></Component>')
    upgrade_code = wix_guid('Prompt Upgrade Code')
    directory_lines = '\n'.join(directory_xml_lines(Path('.')))
    component_lines = '\n'.join(components)
    schema_key = str(schema_version or 'v3').lower()
    if schema_key in {'v4', 'v5', 'v6', 'v7', 'modern'}:
        File.writeText(wxs, f'''<?xml version="1.0" encoding="UTF-8"?>
<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs">
  <Package Name="Prompt" Language="1033" Version="1.0.0.0" Manufacturer="AcquisitionInvest LLC" UpgradeCode="{{{upgrade_code}}}" Scope="perMachine">
    <MajorUpgrade DowngradeErrorMessage="A newer version of Prompt is already installed." />
    <MediaTemplate />
    <StandardDirectory Id="ProgramFilesFolder">
      <Directory Id="INSTALLFOLDER" Name="Prompt">
{directory_lines}
      </Directory>
    </StandardDirectory>
    <Feature Id="DefaultFeature" Level="1" Title="Prompt">
      <ComponentGroupRef Id="PromptComponents" />
    </Feature>
    <ComponentGroup Id="PromptComponents">
{component_lines}
    </ComponentGroup>
  </Package>
</Wix>
''', encoding='utf-8')
    else:
        File.writeText(wxs, f'''<?xml version="1.0" encoding="UTF-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="*" Name="Prompt" Language="1033" Version="1.0.0.0" Manufacturer="AcquisitionInvest LLC" UpgradeCode="{{{upgrade_code}}}">
    <Package InstallerVersion="500" Compressed="yes" InstallScope="perMachine" />
    <MajorUpgrade DowngradeErrorMessage="A newer version of Prompt is already installed." />
    <MediaTemplate />
    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="ProgramFilesFolder">
        <Directory Id="INSTALLFOLDER" Name="Prompt">
{directory_lines}
        </Directory>
      </Directory>
    </Directory>
    <Feature Id="DefaultFeature" Level="1" Title="Prompt">
      <ComponentGroupRef Id="PromptComponents" />
    </Feature>
    <ComponentGroup Id="PromptComponents">
{component_lines}
    </ComponentGroup>
  </Product>
</Wix>
''', encoding='utf-8')
    log(f'MSI:WXS path={wxs} source={source} file_count={len(files)} schema={schema_key}')
    return wxs


def build_msi(root: Path, selected: Path | None, dry_run: bool, *, force: bool = False) -> Path | None:
    primary = dist_dir(root) / 'PromptSetup-WiX.msi'
    if not force and msi_artifact_exists(root):
        log('BUILD:SKIP installer-msi reason=existing-outfile delete dist/PromptSetup-WiX.msi to rebuild')
        return first_existing_outfile(root, INSTALLER_MSI_NAMES, label='installer-msi-return')
    if selected is None or not selected.exists():
        warn(f'MSI:SKIP reason=no-selected-source selected={selected}')
        return None
    try:
        from tools.installer_tools import WixInstallerTool
        wix_tool = WixInstallerTool(root, logger=log, dry_run=dry_run)
        if dry_run:
            schema_version = 'v4'
            commands = [(['wix', 'build', '<wxs>', '-o', str(primary)], 'MSI WiX build dry-run placeholder')]
        else:
            wix_tool.ensure_installed()
            schema_version = 'v4' if wix_tool.path and Path(wix_tool.path).name.lower() in {'wix.exe', 'wix'} else 'v3'
            commands = []
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='wix-ensure-installed')
        raise RuntimeError(
            'WiX tool discovery/install failed; cannot build PromptSetup-WiX.msi. '
            'The builder now checks PATH, WIX_* environment variables, %USERPROFILE%\\.dotnet\\tools, '
            'registry InstallRoot/App Paths/uninstall keys, and common Program Files locations. '
            'Install/check with: winget install Microsoft.DotNet.SDK.9 && dotnet tool install --global wix && wix --version'
        ) from error
    try:
        wxs = write_wix(root, selected, schema_version=schema_version)
    except Exception as error:
        captureException(None, source='run_prompt_release.py', context='except@613')
        warn(f'MSI:WXS:FAILED {type(error).__name__}: {error}')
        return None
    log_now_creating(primary, wxs, f'WiX MSI installer schema={schema_version}')
    if dry_run:
        log(f'Dry run: would create {primary} from {wxs} using schema={schema_version}')
        return primary
    commands = wix_tool.build_commands(wxs, primary, wix_work_dir(root))
    for cmd, label in commands:
        rc = run(cmd, cwd=root, label=label, timeout=1800)
        if rc != 0:
            raise RuntimeError(f'{label} failed with exit code {rc}')
    if not is_valid_release_artifact(primary):
        raise RuntimeError(f'MSI output is not a valid Windows installer: {primary} validator={release_artifact_label(primary) if primary.exists() else "missing"}')
    log(f'MSI:VALID output={primary} validator={release_artifact_label(primary)} size={primary.stat().st_size} uninstaller=Windows Installer registered product uninstall')
    log_artifact_success(primary, 'WiX MSI installer')
    return primary


def find_msi_under(path: Path) -> list[Path]:
    if not path.exists():
        return []
    if path.is_file() and path.suffix.lower() == '.msi':
        return [path]
    return sorted([item for item in path.rglob('*.msi') if item.is_file()], key=lambda candidate: (len(str(candidate)), str(candidate).lower()))


def materialize_first_msi_from_tree(root: Path, search_root: Path, final_msi: Path, *, label: str) -> Path:
    candidates = find_msi_under(search_root)
    log(f'{label}:MSI-CANDIDATES count={len(candidates)} root={search_root} candidates=' + json.dumps([str(p) for p in candidates[:20]]))
    if not candidates:
        raise RuntimeError(f'{label} produced no MSI under {search_root}')
    source = candidates[0]
    log_now_creating(final_msi, source, label)
    _copy_file_with_retries(source, final_msi, label=label)
    if not is_valid_release_artifact(final_msi):
        raise RuntimeError(f'{label} output is not a valid MSI: {final_msi} validator={release_artifact_label(final_msi)}')
    log_artifact_success(final_msi, label)
    return final_msi


def build_inno_installer(root: Path, selected: Path | None, dry_run: bool, *, force: bool = False) -> Path | None:
    primary = dist_dir(root) / 'PromptSetup-Inno.exe'
    if not force and primary.exists() and is_valid_release_artifact(primary):
        log(f'BUILD:SKIP installer-inno reason=existing-outfile path={primary}')
        return primary
    if selected is None or not selected.exists():
        if dry_run:
            selected = temp_build_root(root) / 'selected_package_exe' / PACKAGE_ALIAS_EXE_NAME
        else:
            warn(f'INNO:SKIP reason=no-selected-source selected={selected}')
            return None
    from tools.installer_builders import build_optional_installers
    result = build_optional_installers(
        root=root,
        artifact_dir=installer_script_dir(root),
        output_dir=dist_dir(root),
        source_path=installer_content_root(selected),
        metadata=METADATA,
        app_name=APP_NAME,
        app_rel=app_exe_rel(selected),
        icon_path=icon_path(root),
        dry_run=dry_run,
        logger=log,
        build_wix=False,
    )
    log('INNO:RESULT ' + json.dumps(result, sort_keys=True))
    return primary


def build_cxfreeze_msi(root: Path, selected: Path | None, dry_run: bool, *, force: bool = False) -> Path | None:
    primary = dist_dir(root) / CXFREEZE_MSI_NAME
    if not force and primary.exists() and is_valid_release_artifact(primary):
        log(f'BUILD:SKIP installer-cxfreeze-msi reason=existing-outfile path={primary}')
        return primary
    ensure_module('cx_Freeze', 'cx_Freeze', root, dry_run)
    target = root / 'prompt_app.py'
    script = write_cxfreeze_setup(root, target)
    outdir = temp_build_root(root) / 'cx_freeze_msi_dist'
    bdist = temp_build_root(root) / 'cx_freeze_msi_bdist'
    for folder in (outdir, bdist):
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
    log('CXFREEZE-MSI:MODE command=bdist_msi note=cx_Freeze bdist_msi creates a Windows installer for executables and dependencies')
    log_now_creating(primary, script, 'cx_Freeze MSI installer')
    rc = run([sys.executable, str(script), 'bdist_msi', '--dist-dir', str(outdir), '--bdist-dir', str(bdist)], cwd=root, label='cx_Freeze bdist_msi installer build', timeout=3600, dry_run=dry_run, raw_log_path=root / 'logs' / 'cx_Freeze_bdist_msi.raw.log')
    if rc != 0:
        raise RuntimeError(f'cx_Freeze bdist_msi failed with exit code {rc}')
    if dry_run:
        log(f'Dry run: would create {primary} from cx_Freeze bdist_msi output')
        return primary
    return materialize_first_msi_from_tree(root, outdir, primary, label='cx_Freeze MSI installer')


def build_briefcase_msi(root: Path, selected: Path | None, dry_run: bool, *, force: bool = False) -> Path | None:
    primary = dist_dir(root) / BRIEFCASE_MSI_NAME
    if not force and primary.exists() and is_valid_release_artifact(primary):
        log(f'BUILD:SKIP installer-briefcase-msi reason=existing-outfile path={primary}')
        return primary
    ensure_module('briefcase', 'briefcase', root, dry_run)
    target = root / 'prompt_app.py'
    project = write_briefcase_project(root, target)
    log('BRIEFCASE-MSI:MODE command=create+build+package windows -p msi note=Briefcase Windows MSI uses WiX under the hood')
    log_now_creating(primary, project / 'pyproject.toml', 'Briefcase/BeeWare MSI installer')
    for label, command, raw_name in (
        ('Briefcase MSI create', [sys.executable, '-m', 'briefcase', 'create', 'windows', 'app', '-v'], 'Briefcase_msi_create.raw.log'),
        ('Briefcase MSI build', [sys.executable, '-m', 'briefcase', 'build', 'windows', 'app', '-u', '-r', '--update-resources', '-v'], 'Briefcase_msi_build.raw.log'),
        ('Briefcase MSI package', [sys.executable, '-m', 'briefcase', 'package', 'windows', 'app', '-p', 'msi', '-v'], 'Briefcase_msi_package.raw.log'),
    ):
        rc = run(command, cwd=project, label=label, timeout=7200, dry_run=dry_run, raw_log_path=root / 'logs' / raw_name)
        if rc != 0:
            raise RuntimeError(f'{label} failed with exit code {rc}: {quote_cmd(command)}')
    if dry_run:
        log(f'Dry run: would create {primary} from Briefcase package windows -p msi output')
        return primary
    return materialize_first_msi_from_tree(root, project, primary, label='Briefcase/BeeWare MSI installer')


def run_installer_phase(root: Path, name: str, action, errors: list[str]) -> object:
    log(f'INSTALLER-PHASE:{name}:START')
    started = time.monotonic()
    try:
        result = action()
        elapsed = int(time.monotonic() - started)
        log(f'INSTALLER-PHASE:{name}:COMPLETE elapsed={elapsed}s result={result}')
        return result
    except Exception as error:
        elapsed = int(time.monotonic() - started)
        captureException(error, source='run_prompt_release.py', context=f'installer-phase:{name}', handled=True)
        message = f'{name} {type(error).__name__}: {error}'
        errors.append(message)
        warn(f'INSTALLER-PHASE:{name}:FAILED elapsed={elapsed}s {type(error).__name__}: {error}')
        warn(f'INSTALLER-PHASE:{name}:CONTINUE reason=package build must attempt every installer backend')
        return None


def zip_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    with zipfile.ZipFile(dst, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for p in src.rglob('*'):
            if p.is_file():
                z.write(p, p.relative_to(src))


def expected_release_artifact_matrix(root: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for backend in executable_backend_names():
        mode = backend_release_mode(backend)
        exe = backend_final_exe_path(root, backend)
        bundle = backend_final_bundle_path(root, backend)
        rows.append({
            'backend': backend,
            'display': mode.get('display'),
            'mode': mode.get('mode'),
            'standalone_exe_expected': bool(mode.get('standalone')),
            'bundle_zip_required': bool(mode.get('bundle_zip')),
            'exe_name': exe.name,
            'exe_exists': exe.exists(),
            'exe_valid': is_valid_release_artifact(exe) if exe.exists() else False,
            'exe_md5': artifact_digest(exe),
            'bundle_name': bundle.name if backend_bundle_required(backend) else '',
            'bundle_exists': bundle.exists() if backend_bundle_required(backend) else False,
            'bundle_valid': is_valid_release_artifact(bundle) if backend_bundle_required(backend) and bundle.exists() else (not backend_bundle_required(backend)),
            'bundle_md5': artifact_digest(bundle) if backend_bundle_required(backend) else '',
            'note': mode.get('note'),
        })
    return rows


def write_release_evidence(root: Path, *, dry_run: bool = False, reason: str = '') -> Path:
    log_dir = Path(root) / 'logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / 'release_evidence.log'
    data = {
        'app': APP_NAME,
        'version': VERSION,
        'patch': PROMPT_RELEASE_PATCH,
        'created_utc': utc_now(),
        'dry_run': bool(dry_run),
        'reason': str(reason or ''),
        'handbook_rules_applied': [
            'AST before edits',
            'one canonical current working version',
            'logs reset at run start and bounded during long builds',
            'do not hide evidence: keep raw child/build logs and failure tails',
            'do not pretend dependent EXEs are standalone: ship bundle ZIPs/installer source',
            'write MD5/readback release evidence to logs instead of repo JSON/MD/TXT clutter',
        ],
        'log_policy': {
            'debug_log_max_mb': os.environ.get('PROMPT_DEBUG_LOG_MAX_MB', '25'),
            'builder_raw_log_max_mb': os.environ.get('PROMPT_BUILDER_RAW_LOG_MAX_MB', '25'),
            'auto_log_max_mb': os.environ.get('PROMPT_AUTO_LOG_MAX_MB', '20'),
            'append_debug_log': os.environ.get('PROMPT_APPEND_DEBUG_LOG', '0'),
            'append_build_log': os.environ.get('PROMPT_APPEND_BUILD_LOG', '0'),
            'append_builder_raw_log': os.environ.get('PROMPT_APPEND_BUILDER_RAW_LOG', '0'),
        },
        'support_files': [],
        'artifacts': expected_release_artifact_matrix(root),
    }
    with File.tracedOpen(path, 'a', encoding='utf-8', errors='replace') as handle:
        handle.write(_dt.datetime.now().isoformat(timespec='seconds') + ' RELEASE-EVIDENCE ' + json.dumps(data, sort_keys=True) + '\n')
    log_artifact_success(path, 'release evidence log')
    return path


def materialize_uploads(root: Path, *, dry_run: bool = False) -> list[Path]:
    output = dist_dir(root)
    output.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    write_release_evidence(root, dry_run=dry_run, reason='materialize-uploads')
    log(f'MATERIALIZE:BEGIN artifact-only-dist={output}')
    for name in final_artifact_names():
        path = output / name
        if path.exists() and path.is_file() and path.stat().st_size > 0:
            valid = is_valid_release_artifact(path)
            label = release_artifact_label(path)
            log(f'MATERIALIZE:OUTFILE name={name} path={path} size={path.stat().st_size} md5={artifact_digest(path)} valid={valid} validator={label}')
            if valid:
                files.append(path)
            else:
                warn(f'MATERIALIZE:OUTFILE:SKIP-INVALID name={name} path={path} validator={label}')
        else:
            log(f'MATERIALIZE:OUTFILE:MISSING name={name} path={path}')
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in files:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    enforce_artifact_only_dist(root, dry_run=dry_run)
    log('MATERIALIZE:DONE files=' + json.dumps([str(path) for path in unique]))
    return unique


def verify_required_build_outputs(root: Path, *, dry_run: bool = False) -> None:
    if dry_run:
        log('VERIFY:DRY-RUN expected final artifacts=' + ', '.join(str(dist_dir(root) / name) for name in final_artifact_names()))
        return
    missing: list[str] = []
    invalid: list[str] = []
    for name in final_artifact_names():
        path = dist_dir(root) / name
        if not path.exists():
            missing.append(str(path))
            continue
        if not is_valid_release_artifact(path):
            invalid.append(f'{path} validator={release_artifact_label(path)}')
            continue
        log_artifact_success(path, f'final artifact {name}')
    enforce_artifact_only_dist(root, dry_run=dry_run)
    if missing or invalid:
        raise RuntimeError('Required build outputs failed verification. missing=' + json.dumps(missing) + ' invalid=' + json.dumps(invalid))


def md5(path: Path) -> str:
    h = hashlib.md5()
    with File.tracedOpen(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def release_artifact_label(path: Path) -> str:
    try:
        head = path.read_bytes()[:16]
    except Exception as exc:
        captureException(None, source='run_prompt_release.py', context='except@724')
        return f'unreadable:{type(exc).__name__}:{exc}'
    suffix = path.suffix.lower()
    if suffix == '.exe':
        return 'pe-mz' if head.startswith(b'MZ') else 'invalid-exe-missing-MZ'
    if suffix == '.msi':
        return 'msi-ole' if head.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1') else 'invalid-msi-missing-OLE-header'
    if suffix == '.zip':
        try:
            return 'zip-ok' if zipfile.is_zipfile(path) else 'invalid-zip-central-directory'
        except Exception as exc:
            captureException(None, source='run_prompt_release.py', context='except@734')
            return f'invalid-zip:{type(exc).__name__}:{exc}'
    return 'metadata'


def is_valid_release_artifact(path: Path) -> bool:
    if not path.exists() or not path.is_file() or path.stat().st_size <= 0:
        return False
    suffix = path.suffix.lower()
    if suffix == '.exe':
        return path.read_bytes()[:2] == b'MZ'
    if suffix == '.msi':
        return path.read_bytes()[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
    if suffix == '.zip':
        return zipfile.is_zipfile(path)
    if suffix in {'.nsi', '.wxs', '.log'}:
        return True
    return False



def expected_upload_names() -> list[str]:
    return list(final_artifact_names())


def prepare_release_dir(root: Path, files: list[Path], *, dry_run: bool = False) -> Path:
    release = release_stage_dir(root)
    if release.exists():
        shutil.rmtree(release, ignore_errors=True)
    release.mkdir(parents=True, exist_ok=True)
    records = []
    for f in files:
        if f.exists() and f.is_file():
            dst = release / f.name
            File.copy2(f, dst)
            record = {'name': f.name, 'md5': md5(dst), 'size': dst.stat().st_size, 'local_path': str(dst)}
            records.append(record)
            log(f'RELEASE:STAGE name={record["name"]} size={record["size"]} md5={record["md5"]} path={dst}')
    if dry_run and not records:
        manifest = release / 'dry_run_expected_uploads.log'
        File.writeText(manifest, json.dumps({'dry_run': True, 'expected_names': expected_upload_names()}, indent=2), encoding='utf-8')
        records.append({'name': manifest.name, 'md5': md5(manifest), 'size': manifest.stat().st_size, 'local_path': str(manifest)})
        log('DRY-RUN manifest written without fake exe/msi/zip artifacts: ' + str(manifest))
    File.writeText(release / 'latest.log', json.dumps({'product': 'Prompt', 'version': VERSION, 'updated_utc': utc_now(), 'files': records}, indent=2), encoding='utf-8')
    File.writeText(release / 'md5s.txt', '\n'.join(f"{r['md5']}  {r['name']}" for r in records) + '\n', encoding='utf-8')
    for generated in (release / 'latest.log', release / 'md5s.txt'):
        if generated.exists() and generated.name not in {r['name'] for r in records}:
            records.append({'name': generated.name, 'md5': md5(generated), 'size': generated.stat().st_size, 'local_path': str(generated)})
    log(('Dry run expected upload manifest: ' if dry_run else 'Built upload manifest: ') + ', '.join(record['name'] for record in records))
    return release


class Plugin:
    """Base class for release/push plugins with consistent tracing."""

    name = 'plugin'

    def __init__(self, root: Path, *, dry_run: bool = False):
        self.root = Path(root).resolve()
        self.dry_run = bool(dry_run)  # noqa: nonconform

    def log(self, message: str) -> None:
        log(f'{self.name}:{message}')  # recursion-ok wrapper delegates to module-level helper

    def warn(self, message: str) -> None:
        warn(f'{self.name}:{message}')  # recursion-ok wrapper delegates to module-level helper



class Registry(Plugin):
    """Windows Registry helper used by release plugins.

    The release pipeline needs to know what WinSCP actually has stored before
    it starts worker processes. Keeping this in one class prevents every plugin
    from half-implementing winreg discovery differently.
    """

    name = 'REGISTRY'

    HIVE_NAMES = {
        'HKCU': 'HKEY_CURRENT_USER',
        'HKLM': 'HKEY_LOCAL_MACHINE',
        'HKCR': 'HKEY_CLASSES_ROOT',
    }

    WINSCP_SESSION_KEYS = [
        ('HKCU', r'SOFTWARE\Martin Prikryl\WinSCP 2\Sessions'),
        ('HKCU', r'SOFTWARE\WOW6432Node\Martin Prikryl\WinSCP 2\Sessions'),
        ('HKLM', r'SOFTWARE\Martin Prikryl\WinSCP 2\Sessions'),
        ('HKLM', r'SOFTWARE\WOW6432Node\Martin Prikryl\WinSCP 2\Sessions'),
    ]

    WINSCP_INSTALL_VALUE_KEYS = [
        ('HKCR', r'dav\shell\open\command', ''),
        ('HKCR', r'dav\DefaultIcon', ''),
        ('HKCR', r'CLSID\{E15E1D68-0D1C-49F7-BEB8-812B1E00FA60}\InProcServer32', ''),
    ]

    def __init__(self, root: Path, *, dry_run: bool = False):
        super().__init__(root, dry_run=dry_run)
        self._winreg = None
        self._hives: dict[str, object] = {}

    def is_windows(self) -> bool:
        return os.name == 'nt'

    def load(self) -> bool:
        if not self.is_windows():
            self.log('SKIP reason=not-windows')
            return False
        if self._winreg is not None:
            return True
        try:
            import winreg  # type: ignore[import-not-found]
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@862')
            self.warn(f'IMPORT-FAILED {type(error).__name__}: {error}')
            return False
        self._winreg = winreg
        self._hives = {
            'HKCU': winreg.HKEY_CURRENT_USER,
            'HKLM': winreg.HKEY_LOCAL_MACHINE,
            'HKCR': winreg.HKEY_CLASSES_ROOT,
        }
        self.log('READY winreg imported')
        return True

    def hive(self, hive_name: str):
        if not self.load():
            return None
        key = str(hive_name or '').upper()
        return self._hives.get(key)

    def location(self, hive_name: str, subkey: str) -> str:
        return f'{hive_name.upper()}\\{subkey}'

    def enum_subkeys(self, hive_name: str, subkey: str) -> list[str]:
        winreg = self._winreg
        hive = self.hive(hive_name)
        location = self.location(hive_name, subkey)
        if winreg is None or hive is None:
            self.log(f'ENUM-SUBKEYS:SKIP location={location}')
            return []
        names: list[str] = []
        try:
            with winreg.OpenKey(hive, subkey) as key:
                index = 0
                while True:  # noqa: badcode reviewed detector-style finding
                    try:
                        names.append(str(winreg.EnumKey(key, index)))
                        index += 1
                    except OSError:
                        captureException(None, source='run_prompt_release.py', context='except@898')
                        break
            self.log(f'ENUM-SUBKEYS:READ location={location} count={len(names)}')
        except FileNotFoundError:
            captureException(None, source='run_prompt_release.py', context='except@901')
            self.log(f'ENUM-SUBKEYS:MISS location={location}')
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@903')
            self.warn(f'ENUM-SUBKEYS:FAILED location={location} {type(error).__name__}: {error}')
        return names

    def read_value(self, hive_name: str, subkey: str, value_name: str = '') -> str:
        winreg = self._winreg
        hive = self.hive(hive_name)
        location = self.location(hive_name, subkey)
        label = value_name or '(Default)'
        if winreg is None or hive is None:
            self.log(f'READ:SKIP location={location} value={label}')
            return ''
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _kind = winreg.QueryValueEx(key, value_name)
            text = str(value or '')
            self.log(f'READ:OK location={location} value={label} chars={len(text)}')
            return text
        except FileNotFoundError:
            captureException(None, source='run_prompt_release.py', context='except@921')
            self.log(f'READ:MISS location={location} value={label}')
        except OSError:
            captureException(None, source='run_prompt_release.py', context='except@923')
            self.log(f'READ:MISS location={location} value={label}')
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@925')
            self.warn(f'READ:FAILED location={location} value={label} {type(error).__name__}: {error}')
        return ''

    def list_winscp_session_records(self, decode_name) -> list[dict[str, str]]:
        records: list[dict[str, str]] = []
        winreg = self._winreg
        for hive_name, subkey in self.WINSCP_SESSION_KEYS:
            location = self.location(hive_name, subkey)
            raw_names = self.enum_subkeys(hive_name, subkey)
            hive = self.hive(hive_name)
            for raw_name in raw_names:
                decoded = decode_name(raw_name)
                record = {'source': 'registry', 'raw': raw_name, 'name': decoded, 'location': location}
                if winreg is not None and hive is not None:
                    child_subkey = subkey + '\\' + raw_name
                    try:
                        with winreg.OpenKey(hive, child_subkey) as child:
                            for field in ('HostName', 'UserName', 'PortNumber', 'FSProtocol', 'RemoteDirectory', 'PublicKeyFile', 'PingType'):
                                try:
                                    value, _kind = winreg.QueryValueEx(child, field)
                                    record[field] = str(value or '')
                                except (FileNotFoundError, OSError):
                                    captureException(None, source='run_prompt_release.py', context='except@947')
                                    record[field] = ''
                            for secret_field in ('Password', 'Passphrase', 'ProxyPassword'):
                                try:
                                    value, _kind = winreg.QueryValueEx(child, secret_field)
                                    record[secret_field + 'Present'] = 'yes' if str(value or '') else 'no'
                                except (FileNotFoundError, OSError):
                                    captureException(None, source='run_prompt_release.py', context='except@953')
                                    record[secret_field + 'Present'] = 'no'
                    except Exception as error:
                        captureException(None, source='run_prompt_release.py', context='except@955')
                        record['read_error'] = f'{type(error).__name__}: {error}'
                records.append(record)
                self.log(
                    f'WINSCP:SESSION name={decoded} raw={raw_name} location={location} '
                    f'host={record.get("HostName", "")} user={record.get("UserName", "")} '
                    f'port={record.get("PortNumber", "")} protocol={record.get("FSProtocol", "")} '
                    f'remote={record.get("RemoteDirectory", "")} password_saved={record.get("PasswordPresent", "unknown")} password_logged=no'
                )
        return records

    def winscp_executable_candidates(self) -> list[str]:
        candidates: list[str] = []
        for hive_name, subkey, value_name in self.WINSCP_INSTALL_VALUE_KEYS:
            raw = self.read_value(hive_name, subkey, value_name)
            if not raw:
                continue
            self.log(f'WINSCP:INSTALL:RAW key={self.location(hive_name, subkey)} value={raw}')
            # Values commonly look like:
            #   "C:\\Program Files (x86)\\WinSCP\\WinSCP.exe" /Unsafe "%1"
            #   "C:\\Program Files (x86)\\WinSCP\\WinSCP.exe",0
            quoted = re.findall(r'"([^"\r\n]*WinSCP(?:\.com|\.exe))"', raw, flags=re.IGNORECASE)
            bare = re.findall(r'([A-Za-z]:\\[^,\s"]*WinSCP(?:\.com|\.exe))', raw, flags=re.IGNORECASE)
            for item in quoted + bare:
                p = Path(item)
                candidates.append(str(p))
                if p.suffix.lower() == '.exe':
                    candidates.append(str(p.with_name('WinSCP.com')))
                    candidates.append(str(p.with_name('winscp.com')))
        unique: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = candidate.lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)
        self.log(f'WINSCP:INSTALL:CANDIDATES count={len(unique)}')
        return unique

class WinSCP(Plugin):
    """WinSCP SFTP plugin. Uses one command per file and validates stored sessions."""

    name = 'WINSCP'

    def __init__(self, root: Path, *, dry_run: bool = False, session: str = WINSCP_SESSION, remote_path: str = REMOTE_PATH):
        super().__init__(root, dry_run=dry_run)
        self.session = session
        self.remote_path = remote_path
        self._resolved_path: str = ''
        self._session_inventory: list[dict[str, str]] | None = None
        self.registry = Registry(self.root, dry_run=dry_run)  # noqa: nonconform

    def candidate_paths(self) -> list[str]:
        candidates: list[str] = []
        for name in ('winscp.com', 'WinSCP.com', 'winscp.exe', 'WinSCP.exe'):
            found = shutil.which(name)
            self.log(f'FIND:PATH name={name} result={found or ""}')
            if found:
                candidates.append(found)
        for env_name in ('WINSCP', 'WINSCP_COM', 'WINSCP_EXE', 'WINSCP_PATH', 'WINSCP_HOME', 'WINSCP_ROOT'):
            raw = os.environ.get(env_name, '')
            self.log(f'FIND:ENV name={env_name} value={raw}')
            if not raw:
                continue
            value = Path(raw)
            candidates.extend([str(value), str(value / 'WinSCP.com'), str(value / 'winscp.com'), str(value / 'WinSCP.exe')])
        for registry_candidate in self.registry.winscp_executable_candidates():
            self.log(f'FIND:REGISTRY-CANDIDATE path={registry_candidate}')
            candidates.append(registry_candidate)
        roots = []
        if os.name == 'nt':
            roots = [
                os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'),
                os.environ.get('ProgramFiles', r'C:\Program Files'),
                os.environ.get('LOCALAPPDATA', ''),
            ]
        else:
            roots = ['/usr/bin', '/usr/local/bin', '/opt/WinSCP']
        for raw_root in roots:
            if not raw_root:
                continue
            root = Path(raw_root)
            candidates.extend([
                str(root / 'WinSCP' / 'WinSCP.com'),
                str(root / 'WinSCP' / 'winscp.com'),
                str(root / 'Programs' / 'WinSCP' / 'WinSCP.com'),
                str(root / 'winscp.com'),
                str(root / 'WinSCP.com'),
            ])
        unique: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)
        return unique

    def discover(self) -> str:
        self.log('FIND:BEGIN console client winscp.com')
        for candidate in self.candidate_paths():
            exists = Path(candidate).exists()
            self.log(f'FIND:CANDIDATE exists={exists} path={candidate}')
            if exists:
                self._resolved_path = str(Path(candidate).resolve())
                self.log(f'FIND:SELECTED path={self._resolved_path}')
                self.probe_version(self._resolved_path)
                return self._resolved_path
        self.warn('FIND:FAILED WinSCP.com not found')
        return ''

    def probe_version(self, winscp_path: str) -> None:
        if self.dry_run:
            self.log('VERSION:SKIP reason=dry-run')
            return
        for args in ([winscp_path, '/info'], [winscp_path, '/help']):
            try:
                self.log('VERSION:COMMAND ' + json.dumps([str(x) for x in args]))
                proc = PhaseProcess.run([str(x) for x in args], cwd=str(self.root), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20, phase_name='winscp-version-probe')
                output = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
                preview = ' | '.join(output.splitlines()[:8])
                self.log(f'VERSION:RESULT exit_code={proc.returncode} preview={preview}')
                if output:
                    break
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@1079')
                self.warn(f'VERSION:FAILED command={args[1]} {type(error).__name__}: {error}')

    def session_looks_like_url(self) -> bool:
        value = str(self.session or '').strip().lower()
        return '://' in value or value.startswith('sftp:') or value.startswith('scp:') or value.startswith('ftp:')

    @staticmethod
    def _decode_stored_session_name(raw_name: str) -> str:
        # WinSCP stores site names in registry/INI section names; foldered sites use
        # path syntax when opened from command line. Decode percent escapes when present
        # but preserve the raw spelling too in traces.
        return urllib.parse.unquote(str(raw_name).replace('\\', '/'))

    def _session_record(self, *, source: str, raw_name: str, decoded_name: str, location: str) -> dict[str, str]:
        return {'source': source, 'raw': raw_name, 'name': decoded_name, 'location': location}

    def _list_registry_sessions(self) -> list[dict[str, str]]:
        records = self.registry.list_winscp_session_records(self._decode_stored_session_name)
        if os.name != 'nt':
            self.log('SESSION:REGISTRY:SKIP reason=not-windows')
        elif records:
            locations = sorted({record.get('location', '') for record in records})
            for location in locations:
                count = sum(1 for record in records if record.get('location') == location)
                self.log(f'SESSION:REGISTRY:READ location={location} count={count}')
        else:
            self.warn('SESSION:REGISTRY:NONE no sessions found under WinSCP registry keys')
        return records

    def _ini_candidate_paths(self) -> list[Path]:
        candidates: list[Path] = []
        env_ini = os.environ.get('WINSCP_INI', '')
        if env_ini:
            candidates.append(Path(env_ini))
        configured_ini = ''
        try:
            config = configparser.ConfigParser()
            cfg_path = self.root / CONFIG_FILENAME
            if cfg_path.exists():
                config.read(cfg_path, encoding='utf-8')
                configured_ini = config.get('push', 'winscp_ini', fallback='')
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1121')
            self.warn(f'SESSION:INI:CONFIG-READ-FAILED {type(error).__name__}: {error}')
        if configured_ini:
            candidates.append(Path(configured_ini))
        exe_path = self._resolved_path
        if exe_path:
            exe_dir = Path(exe_path).resolve().parent
            candidates.extend([exe_dir / 'WinSCP.ini', exe_dir / 'winscp.ini'])
        for env_name in ('USERPROFILE', 'APPDATA', 'LOCALAPPDATA'):
            raw = os.environ.get(env_name, '')
            if raw:
                candidates.extend([Path(raw) / 'WinSCP.ini', Path(raw) / 'winscp.ini'])
        candidates.extend([self.root / 'WinSCP.ini', self.root / 'winscp.ini'])
        unique: list[Path] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)
        return unique

    def _list_ini_sessions(self) -> list[dict[str, str]]:
        records: list[dict[str, str]] = []
        for ini_path in self._ini_candidate_paths():
            exists = ini_path.exists()
            self.log(f'SESSION:INI:CANDIDATE exists={exists} path={ini_path}')
            if not exists or not ini_path.is_file():
                continue
            try:
                parser = configparser.RawConfigParser(strict=False)
                parser.optionxform = str  # type: ignore[assignment]
                parser.read(ini_path, encoding='utf-8')
                count_before = len(records)
                for section in parser.sections():
                    if section.startswith('Sessions\\') or section.startswith('Sessions/'):
                        raw = section.split('\\', 1)[1] if '\\' in section else section.split('/', 1)[1]
                        decoded = self._decode_stored_session_name(raw)
                        records.append(self._session_record(source='ini', raw_name=raw, decoded_name=decoded, location=str(ini_path)))
                self.log(f'SESSION:INI:READ path={ini_path} count={len(records) - count_before}')
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@1161')
                self.warn(f'SESSION:INI:FAILED path={ini_path} {type(error).__name__}: {error}')
        return records

    def list_stored_sessions(self) -> list[dict[str, str]]:
        if self._session_inventory is not None:
            return list(self._session_inventory)
        records = self._list_registry_sessions() + self._list_ini_sessions()
        unique: list[dict[str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        for record in records:
            key = (record.get('source', ''), record.get('location', ''), record.get('name', ''))
            if key in seen:
                continue
            seen.add(key)
            unique.append(record)
        self._session_inventory = unique
        if unique:
            for record in unique:
                self.log(
                    'SESSION:STORED name={name} raw={raw} source={source} location={location} host={host} user={user} port={port} protocol={protocol} remote={remote} password_saved={password_saved} password_logged=no'.format(
                        name=record.get('name', ''),
                        raw=record.get('raw', ''),
                        source=record.get('source', ''),
                        location=record.get('location', ''),
                        host=record.get('HostName', ''),
                        user=record.get('UserName', ''),
                        port=record.get('PortNumber', ''),
                        protocol=record.get('FSProtocol', ''),
                        remote=record.get('RemoteDirectory', ''),
                        password_saved=record.get('PasswordPresent', 'unknown'),
                    )
                )
        else:
            self.warn('SESSION:STORED:NONE no WinSCP stored sessions found in registry/INI candidates')
        return list(unique)

    def session_candidates(self) -> list[str]:
        wanted = str(self.session or '').strip() or WINSCP_SESSION
        raw_candidates: list[str]
        if wanted.lower() == 'vps':
            # The saved WinSCP session for this project is lowercase "vps".
            # Do not probe alternate case variants; that creates the exact wrong script/session trace.
            raw_candidates = ['vps', wanted]
        else:
            raw_candidates = [wanted, wanted.lower(), 'vps']
        candidates: list[str] = []
        seen: set[str] = set()
        for candidate in raw_candidates:
            candidate = str(candidate or '').strip()  # noqa: badcode reviewed detector-style finding
            if candidate and candidate not in seen:
                seen.add(candidate)
                candidates.append(candidate)
        self.log('SESSION:CANDIDATES ' + json.dumps(candidates))
        return candidates

    def format_session_inventory(self, records: list[dict[str, str]]) -> str:
        if not records:
            return '[]'
        items = []
        for idx, record in enumerate(records, start=1):
            items.append(f'{idx}. {record.get("name", "")} source={record.get("source", "")} location={record.get("location", "")} raw={record.get("raw", "")}')
        return '\n'.join(items)

    def maybe_prompt_for_session(self, records: list[dict[str, str]]) -> str:
        if not records:
            return ''
        inventory = self.format_session_inventory(records)
        self.warn('SESSION:PICK:AVAILABLE\n' + inventory)
        if not sys.stdin.isatty():
            self.warn('SESSION:PICK:SKIP reason=stdin-not-interactive set config.ini [push] winscp_session to one of the names above')
            return ''
        try:
            answer = input('WinSCP stored session was not found. Type a session number or exact name to use: ').strip()
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1235')
            self.warn(f'SESSION:PICK:FAILED {type(error).__name__}: {error}')
            return ''
        if not answer:
            return ''
        if answer.isdigit():
            index = int(answer) - 1
            if 0 <= index < len(records):
                return records[index].get('name', '')
        names = {record.get('name', '') for record in records} | {record.get('raw', '') for record in records}
        if answer in names:
            return answer
        self.warn(f'SESSION:PICK:INVALID answer={answer!r}')
        return ''

    def resolve_session_name(self, *, strict: bool) -> str:
        if self.session_looks_like_url():
            self.log(f'SESSION:RESOLVE:SKIP reason=session-url session={self.session}')
            return str(self.session or '')
        records = self.list_stored_sessions()
        names_to_record: dict[str, dict[str, str]] = {}
        for record in records:
            for key in (record.get('name', ''), record.get('raw', '')):
                if key and key not in names_to_record:
                    names_to_record[key] = record
        candidates = self.session_candidates()
        self.log(f'SESSION:RESOLVE wanted={self.session!r} stored_count={len(records)}')
        for candidate in candidates:
            if candidate in names_to_record:
                record = names_to_record[candidate]
                selected = record.get('name') or record.get('raw') or candidate
                self.log(f'SESSION:RESOLVE:EXACT selected={selected} candidate={candidate} source={record.get("source", "")} location={record.get("location", "")}')
                self.session = selected
                return selected
        lower_map: dict[str, list[str]] = {}
        for name in names_to_record:
            lower_map.setdefault(name.lower(), []).append(name)
        for candidate in candidates:
            matches = sorted(lower_map.get(candidate.lower(), []))
            if matches:
                self.warn(f'SESSION:RESOLVE:CASE-MISMATCH candidate={candidate!r} matches={matches!r}; trying exact stored spelling {matches[0]!r}')
                selected = matches[0]
                self.session = selected
                return selected
        if records:
            picked = self.maybe_prompt_for_session(records)
            if picked:
                self.log(f'SESSION:RESOLVE:PICKED selected={picked}')
                self.session = picked
                return picked
            message = f'WinSCP stored session not found. Tried {candidates!r}. Available sessions:\n{self.format_session_inventory(records)}\nSet config.ini [push] winscp_session to the exact stored name.'
            self.warn('SESSION:RESOLVE:FAILED ' + message.replace('\n', ' | '))
            if strict:
                raise RuntimeError(message)
            return str(self.session or '')
        message = f'No WinSCP stored sessions found in registry/INI. Tried {candidates!r}; create a stored session or set config.ini [push] winscp_session to a full sftp:// URL.'
        self.warn('SESSION:RESOLVE:UNKNOWN ' + message)
        if strict and os.name == 'nt':
            raise RuntimeError(message)
        return str(self.session or '')

    def validate_stored_session(self, *, strict: bool) -> bool:
        selected = self.resolve_session_name(strict=strict)
        return bool(selected)

    def selected_session_record(self) -> dict[str, str]:
        selected = self.resolve_session_name(strict=False)
        selected_lower = str(selected or '').lower()
        for record in self.list_stored_sessions():
            names = {str(record.get('name', '')), str(record.get('raw', ''))}
            if selected in names or selected_lower in {name.lower() for name in names}:
                self.log(
                    'SESSION:SELECTED:DETAIL name={name} host={host} user={user} port={port} protocol={protocol} remote={remote} password_saved={password_saved} password_logged=no'.format(
                        name=record.get('name', ''),
                        host=record.get('HostName', ''),
                        user=record.get('UserName', ''),
                        port=record.get('PortNumber', ''),
                        protocol=record.get('FSProtocol', ''),
                        remote=record.get('RemoteDirectory', ''),
                        password_saved=record.get('PasswordPresent', 'unknown'),
                    )
                )
                return dict(record)
        self.warn(f'SESSION:SELECTED:DETAIL-MISSING selected={selected!r}')
        return {}

    def script_for_file(self, local_path: Path, remote_name: str, worker_id: str) -> Path:
        script = self.root / f'winscp_push_worker_{worker_id}_{Path(remote_name).name}.txt'
        local_dir = str(local_path.resolve().parent)
        local_name = Path(local_path).name
        remote_file = f'{self.remote_path.rstrip("/")}/{remote_name}'
        size = local_path.stat().st_size if local_path.exists() else 0
        digest = md5(local_path) if local_path.exists() else ''
        lines = [
            'option echo on',
            'option batch abort',
            'option confirm off',
            f'echo PROMPT-PUSH worker={worker_id} begin session={self.session} remote={self.remote_path}',
            f'echo PROMPT-PUSH worker={worker_id} open saved session {self.session}',
            f'open "{self.session}"',
            f'echo PROMPT-PUSH worker={worker_id} connected; remote pwd before mkdir',
            'pwd',
            'option batch continue',
            f'echo PROMPT-PUSH worker={worker_id} ensure remote directory {self.remote_path}',
            f'mkdir "{self.remote_path}"',
            'option batch abort',
            f'echo PROMPT-PUSH worker={worker_id} cd remote directory {self.remote_path}',
            f'cd "{self.remote_path}"',
            f'echo PROMPT-PUSH worker={worker_id} lcd local directory {local_dir}',
            f'lcd "{local_dir}"',
            f'echo PROMPT-PUSH worker={worker_id} local pwd after lcd',
            'lpwd',
            f'echo PROMPT-PUSH worker={worker_id} put begin name={Path(remote_name).name} bytes={size} md5={digest}',
            f'echo PROMPT-PUSH worker={worker_id} put local name {local_name}',
            f'echo PROMPT-PUSH worker={worker_id} put remote {remote_file}',
            f'put -nopreservetime -transfer=binary "{local_name}" "{remote_file}"',
            f'echo PROMPT-PUSH worker={worker_id} verify remote file {remote_file}',
            'pwd',
            f'ls "{remote_file}"',
            f'echo PROMPT-PUSH worker={worker_id} final remote listing',
            'ls',
            f'echo PROMPT-PUSH worker={worker_id} script complete; exiting WinSCP',
            'exit',
        ]
        File.writeText(script, '\n'.join(lines) + '\n', encoding='utf-8')
        self.log(f'PUSH:SCRIPT path={script} bytes={script.stat().st_size if script.exists() else 0}')
        for index, line in enumerate(lines, start=1):
            self.log(f'PUSH:SCRIPT-LINE worker={worker_id} index={index:03d} {line}')
        return script

    def command_for_file(self, local_path: Path, remote_name: str, worker_id: str) -> list[str]:
        winscp = self.discover()
        if not winscp:
            raise RuntimeError('WinSCP.com not found; install WinSCP or set WINSCP_COM/WINSCP_EXE/WINSCP_PATH')
        self.validate_stored_session(strict=not self.dry_run)
        script = self.script_for_file(local_path, remote_name, worker_id)
        log_path = self.root / f'winscp_push_worker_{worker_id}.log'
        xml_log_path = self.root / f'winscp_push_worker_{worker_id}.xml'
        cmd = [winscp, f'/log={log_path}', f'/xmllog={xml_log_path}', '/xmlgroups', '/loglevel=2', '/nointeractiveinput', f'/script={script}']
        self.log(f'PUSH:COMMAND:VERBATIM worker={worker_id} {json.dumps(cmd)}')
        self.log(f'PUSH:COMMAND:SHELL worker={worker_id} {quote_cmd(cmd)}')
        self.log(f'PUSH:COMMAND:CONTEXT worker={worker_id} cwd={self.root} script={script} script_exists={script.exists()} script_bytes={script.stat().st_size if script.exists() else 0} log={log_path} xml_log={xml_log_path} loglevel=2 xmlgroups=True')
        return cmd

    def push_file(self, local_path: Path, remote_name: str, worker_id: str, timeout: int = 1800) -> int:
        if self.dry_run:
            self.discover()
            self.validate_stored_session(strict=False)
            self.log(f'PUSH:DRY-RUN worker={worker_id} local={local_path} remote={self.remote_path}/{remote_name}')
            return 0
        cmd = self.command_for_file(local_path, remote_name, worker_id)
        log_path = self.root / f'winscp_push_worker_{worker_id}.log'
        xml_log_path = self.root / f'winscp_push_worker_{worker_id}.xml'
        started = time.time()
        rc = run(cmd, cwd=self.root, label=f'WinSCP worker {worker_id} put {remote_name}', timeout=timeout)
        elapsed = time.time() - started
        self.log(f'PUSH:RESULT worker={worker_id} exit_code={rc} elapsed={elapsed:.3f}s log={log_path} exists={log_path.exists()} size={log_path.stat().st_size if log_path.exists() else 0} xml_log={xml_log_path} xml_exists={xml_log_path.exists()} xml_size={xml_log_path.stat().st_size if xml_log_path.exists() else 0}')
        for label, path in (('WINSCP-SCRIPT', self.root / f'winscp_push_worker_{worker_id}_{Path(remote_name).name}.txt'), ('WINSCP-LOG', log_path), ('WINSCP-XMLLOG', xml_log_path)):
            if path.exists():
                try:
                    self.log(f'PUSH:{label}:TAIL worker={worker_id}\n' + '\n'.join(File.readText(path, encoding='utf-8', errors='replace').splitlines()[-180:]))
                except Exception as error:
                    captureException(None, source='run_prompt_release.py', context='except@1396')
                    self.warn(f'PUSH:{label}:TAIL-FAILED worker={worker_id} {type(error).__name__}: {error}')
        if int(rc) != 0:
            failure = self.root / f'winscp_push_worker_{worker_id}.failure.txt'
            try:
                File.writeText(failure, '\n'.join([
                    'Prompt WinSCP Worker Failure Summary',
                    f'utc={utc_now()}',
                    f'worker={worker_id}',
                    f'exit_code={rc}',
                    f'command={json.dumps([str(part) for part in cmd])}',
                    f'local={local_path}',
                    f'remote={self.remote_path}/{remote_name}',
                    '',
                    '--- script tail ---',
                    File.readText((self.root / f'winscp_push_worker_{worker_id}_{Path(remote_name).name}.txt'), encoding='utf-8', errors='replace') if (self.root / f'winscp_push_worker_{worker_id}_{Path(remote_name).name}.txt').exists() else '<missing script>',
                    '',
                    '--- log tail ---',
                    '\n'.join(File.readText(log_path, encoding='utf-8', errors='replace').splitlines()[-240:]) if log_path.exists() else '<missing log>',
                    '',
                    '--- xml log tail ---',
                    '\n'.join(xml_File.readText(log_path, encoding='utf-8', errors='replace').splitlines()[-240:]) if xml_log_path.exists() else '<missing xml log>',
                ]) + '\n', encoding='utf-8')
                self.warn(f'PUSH:FAILURE-SUMMARY worker={worker_id} path={failure}')
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@1420')
                self.warn(f'PUSH:FAILURE-SUMMARY-FAILED worker={worker_id} {type(error).__name__}: {error}')
        return rc


class ParamikoSftp(Plugin):
    """Paramiko SFTP fallback transport.

    WinSCP remains the primary transport because it can use the user's saved
    site/session. This fallback intentionally does not decode WinSCP passwords.
    It uses [push] push_password, PROMPT_PUSH_PASSWORD, an SSH key, ssh-agent,
    or interactive prompt provided once by the supervising push process.
    """

    name = 'PARAMIKO'

    def __init__(self, root: Path, *, dry_run: bool = False, session: str = WINSCP_SESSION, remote_path: str = REMOTE_PATH, config: configparser.ConfigParser | None = None):
        super().__init__(root, dry_run=dry_run)
        self.session = str(session or WINSCP_SESSION).strip() or WINSCP_SESSION
        self.remote_path = str(remote_path or REMOTE_PATH).strip() or REMOTE_PATH
        self.config = config or self._load_config()  # noqa: nonconform
        self._session_record: dict[str, str] = {}

    def _load_config(self) -> configparser.ConfigParser:
        config = configparser.ConfigParser()
        path = self.root / CONFIG_FILENAME
        if path.exists():
            config.read(path, encoding='utf-8')
        if not config.has_section('push'):
            config.add_section('push')
        return config

    def _config(self, key: str, default: str = '') -> str:
        return str(self.config.get('push', key, fallback=default) or '').strip()

    def enabled(self) -> bool:
        value = self._config('paramiko_enabled', 'true').lower()
        enabled = value not in {'0', 'false', 'no', 'off', 'disabled'}
        self.log(f'ENABLED value={value!r} enabled={enabled}')
        return enabled

    def ensure_runtime(self):
        if self.dry_run:
            self.log('DEPENDENCY:DRY-RUN module=paramiko')
            return None
        try:
            import site
            with contextlib.suppress(Exception):
                site.main()
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1469')
            self.warn(f'DEPENDENCY:SITE-WARN {type(error).__name__}: {error}')
        try:
            import paramiko  # type: ignore[import-not-found]
            self.log(f'DEPENDENCY:IMPORT-OK module=paramiko version={getattr(paramiko, "__version__", "unknown")}')
            return paramiko
        except Exception as first_error:
            captureException(None, source='run_prompt_release.py', context='except@1475')
            self.warn(f'DEPENDENCY:IMPORT-MISSING module=paramiko {type(first_error).__name__}: {first_error}')
        ensure_module('paramiko', 'paramiko', self.root, self.dry_run)
        try:
            import site
            with contextlib.suppress(Exception):
                site.main()
            import paramiko  # type: ignore[import-not-found]
            self.log(f'DEPENDENCY:IMPORT-AFTER-INSTALL module=paramiko version={getattr(paramiko, "__version__", "unknown")}')
            return paramiko
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1485')
            raise RuntimeError(f'Paramiko fallback unavailable after install attempt: {type(error).__name__}: {error}') from error

    def load_session_record(self) -> dict[str, str]:
        if self._session_record:
            return dict(self._session_record)
        winscp = WinSCP(self.root, dry_run=self.dry_run, session=self.session, remote_path=self.remote_path)
        with contextlib.suppress(Exception):
            winscp.discover()
        self._session_record = winscp.selected_session_record()
        return dict(self._session_record)

    def connection_settings(self) -> dict[str, str]:
        record = self.load_session_record()
        host = self._config('paramiko_host') or record.get('HostName', '')
        user = self._config('paramiko_user') or record.get('UserName', '')
        port = self._config('paramiko_port') or record.get('PortNumber', '') or '22'
        key_file = self._config('paramiko_key_file') or record.get('PublicKeyFile', '')
        password = os.environ.get('PROMPT_PUSH_PASSWORD', '') or self._config('push_password')
        remote = self.remote_path or self._config('remote_path', REMOTE_PATH) or record.get('RemoteDirectory', '') or REMOTE_PATH
        settings = {
            'host': str(host or '').strip(),
            'user': str(user or '').strip(),
            'port': str(port or '22').strip(),
            'key_file': str(key_file or '').strip(),
            'password': str(password or ''),
            'remote_path': str(remote or REMOTE_PATH).strip(),
        }
        self.log(
            'CONNECTION host={host} user={user} port={port} key_file_set={key_file_set} password_set={password_set} password_logged=no remote={remote}'.format(
                host=settings['host'],
                user=settings['user'],
                port=settings['port'],
                key_file_set=bool(settings['key_file']),
                password_set=bool(settings['password']),
                remote=settings['remote_path'],
            )
        )
        return settings

    def ensure_remote_dir(self, sftp, remote_dir: str) -> None:
        remote_dir = '/' + str(remote_dir or '').strip('/')
        current = ''
        for piece in [part for part in remote_dir.split('/') if part]:
            current += '/' + piece
            try:
                sftp.stat(current)
                self.log(f'MKDIR:EXISTS path={current}')
            except Exception:
                captureException(None, source='run_prompt_release.py', context='except@1533')
                self.log(f'MKDIR:CREATE path={current}')
                sftp.mkdir(current)

    def push_file(self, local_path: Path, remote_name: str, worker_id: str, timeout: int = 1800) -> int:
        if not self.enabled():
            raise RuntimeError('Paramiko fallback disabled by config.ini [push] paramiko_enabled')
        if self.dry_run:
            self.log(f'PUSH:DRY-RUN worker={worker_id} local={local_path} remote={self.remote_path}/{remote_name}')
            return 0
        settings = self.connection_settings()
        host = settings['host']
        user = settings['user']
        if not host or not user:
            raise RuntimeError('Paramiko fallback needs host/user. Set [push] paramiko_host and paramiko_user, or use a WinSCP session with HostName/UserName.')
        port = int(settings['port'] or '22')
        key_file = settings['key_file'] or None
        password = settings['password'] or None
        if not password and not key_file:
            self.warn('AUTH:NO-PASSWORD-OR-KEY Paramiko will try ssh-agent/default keys only. Set config.ini [push] push_password or paramiko_key_file if this fails.')
        paramiko = self.ensure_runtime()
        remote_root = settings['remote_path'].rstrip('/') or REMOTE_PATH
        remote_file = f'{remote_root}/{remote_name}'
        size = local_path.stat().st_size if local_path.exists() else 0
        digest = md5(local_path) if local_path.exists() else ''
        self.log(f'PUSH:BEGIN worker={worker_id} local={local_path} remote={remote_file} bytes={size} md5={digest}')
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        auto_add = self._config('paramiko_auto_add_host_key', 'true').lower() not in {'0', 'false', 'no', 'off'}
        if auto_add:
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            self.warn('HOSTKEY:POLICY auto-add enabled for fallback. Prefer a pinned known_hosts entry for production.')
        else:
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            self.log(f'CONNECT:BEGIN host={host} port={port} user={user} key_file_set={bool(key_file)} password_set={bool(password)} password_logged=no')
            client.connect(
                hostname=host,
                port=port,
                username=user,
                password=password,
                key_filename=key_file,
                timeout=30,
                banner_timeout=30,
                auth_timeout=30,
                look_for_keys=True,
                allow_agent=True,
            )
            self.log('CONNECT:OK')
            sftp = client.open_sftp()
            try:
                self.log(f'REMOTE:MKDIRS root={remote_root}')
                self.ensure_remote_dir(sftp, remote_root)
                self.log(f'PUT:BEGIN local={local_path} remote={remote_file}')
                sftp.put(str(local_path), remote_file)
                stat = sftp.stat(remote_file)
                remote_size = int(getattr(stat, 'st_size', -1))
                self.log(f'PUT:DONE remote={remote_file} remote_size={remote_size} local_size={size}')
                if remote_size != int(size):
                    raise RuntimeError(f'Paramiko uploaded size mismatch local={size} remote={remote_size}')
            finally:
                with contextlib.suppress(Exception):
                    sftp.close()
        finally:
            with contextlib.suppress(Exception):
                client.close()
        self.log(f'PUSH:OK worker={worker_id} remote={remote_file}')
        return 0


class PushDatabase:
    """SQLAlchemy ORM queue for push_files."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._engine = None
        self._SessionFactory = None
        self._Record = None
        self._Base = None

    def _load_orm(self):
        if self._SessionFactory is not None and self._Record is not None:
            return self._SessionFactory, self._Record
        try:
            from sqlalchemy import Column, Integer, Text, create_engine, func
            from sqlalchemy.orm import DeclarativeBase, sessionmaker
        except Exception as error:
            captureException(error, source='run_prompt_release.py', context='PushDatabase._load_orm')
            raise RuntimeError('PushDatabase requires SQLAlchemy ORM. Install SQLAlchemy before running --push.') from error

        class PushBase(DeclarativeBase):
            pass

        class PushFileRecord(PushBase):
            __tablename__ = PUSH_TABLE_NAME
            id = Column(Integer, primary_key=True, autoincrement=True)
            filename = Column(Text, nullable=False)
            local_path = Column(Text, nullable=False, unique=True)
            remote_path = Column(Text, nullable=False)
            md5 = Column(Text, nullable=False, default='')
            size = Column(Integer, nullable=False, default=0)
            status = Column(Text, nullable=False, default='pending')
            attempts = Column(Integer, nullable=False, default=0)
            worker_id = Column(Text, nullable=False, default='')
            process_id = Column(Integer, nullable=False, default=0)
            exit_code = Column(Integer, nullable=True)
            command = Column(Text, nullable=False, default='')
            last_error = Column(Text, nullable=False, default='')
            last_traceback = Column(Text, nullable=False, default='')
            created_at = Column(Text, nullable=False)
            updated_at = Column(Text, nullable=False)
            started_at = Column(Text, nullable=False, default='')
            completed_at = Column(Text, nullable=False, default='')

        engine = create_engine(f'sqlite:///{self.path}', future=True, connect_args={'timeout': 30})
        PushBase.metadata.create_all(engine)
        self._engine = engine
        self._Base = PushBase
        self._Record = PushFileRecord
        self._SessionFactory = sessionmaker(bind=engine, future=True, expire_on_commit=False)
        return self._SessionFactory, self._Record

    def _session(self):
        SessionFactory, _Record = self._load_orm()
        return SessionFactory()

    @staticmethod
    def _row(record) -> dict[str, object] | None:
        if record is None:
            return None
        return {
            'id': int(getattr(record, 'id', 0) or 0),
            'filename': str(getattr(record, 'filename', '') or ''),
            'local_path': str(getattr(record, 'local_path', '') or ''),
            'remote_path': str(getattr(record, 'remote_path', '') or ''),
            'md5': str(getattr(record, 'md5', '') or ''),
            'size': int(getattr(record, 'size', 0) or 0),
            'status': str(getattr(record, 'status', '') or ''),
            'attempts': int(getattr(record, 'attempts', 0) or 0),
            'worker_id': str(getattr(record, 'worker_id', '') or ''),
            'process_id': int(getattr(record, 'process_id', 0) or 0),
            'exit_code': getattr(record, 'exit_code', None),
            'command': str(getattr(record, 'command', '') or ''),
            'last_error': str(getattr(record, 'last_error', '') or ''),
            'last_traceback': str(getattr(record, 'last_traceback', '') or ''),
            'created_at': str(getattr(record, 'created_at', '') or ''),
            'updated_at': str(getattr(record, 'updated_at', '') or ''),
            'started_at': str(getattr(record, 'started_at', '') or ''),
            'completed_at': str(getattr(record, 'completed_at', '') or ''),
        }

    def initialize(self) -> None:
        self._load_orm()
        log(f'PUSH:DB:READY orm=sqlalchemy path={self.path} table={PUSH_TABLE_NAME}')

    def reset_for_manifest(self, files: list[Path], remote_path: str) -> None:
        self.initialize()
        now = utc_now()
        wanted = {str(path.resolve()) for path in files if path.exists() and path.is_file()}
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            for path in files:
                if not path.exists() or not path.is_file():
                    continue
                resolved = str(path.resolve())
                digest = md5(path)
                size = path.stat().st_size
                existing = session.query(Record).filter(Record.local_path == resolved).one_or_none()
                if existing:
                    old_status = str(existing.status or '')
                    existing.filename = path.name
                    existing.remote_path = remote_path
                    existing.md5 = digest
                    existing.size = int(size)
                    existing.status = 'pending'
                    existing.attempts = 0
                    existing.worker_id = ''
                    existing.process_id = 0
                    existing.exit_code = None
                    existing.command = ''
                    existing.last_error = ''
                    existing.last_traceback = ''
                    existing.updated_at = now
                    existing.started_at = ''
                    existing.completed_at = ''
                    log(f'PUSH:DB:QUEUE id={existing.id} old_status={old_status} file={path.name} size={size} md5={digest}')
                else:
                    record = Record(filename=path.name, local_path=resolved, remote_path=remote_path, md5=digest, size=int(size), status='pending', attempts=0, created_at=now, updated_at=now)
                    session.add(record)
                    session.flush()
                    log(f'PUSH:DB:ADD id={record.id} file={path.name} size={size} md5={digest}')
            if wanted:
                for record in session.query(Record).all():
                    if str(record.local_path) not in wanted:
                        record.status = 'stale'
                        record.updated_at = now
            session.commit()

    def next_pending(self) -> dict[str, object] | None:  # noqa: nonconform reviewed return contract
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.query(Record).filter(Record.status == 'pending').order_by(Record.id.asc()).first()
            return self._row(record)

    def mark_running(self, file_id: int, worker_id: str, process_id: int = 0) -> None:
        now = utc_now()
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.get(Record, int(file_id))
            if record is not None:
                record.status = 'running'
                record.worker_id = worker_id
                record.process_id = int(process_id or 0)
                record.attempts = int(record.attempts or 0) + 1
                record.updated_at = now
                record.started_at = now
            session.commit()

    def mark_process_id(self, file_id: int, process_id: int) -> None:
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.get(Record, int(file_id))
            if record is not None:
                record.process_id = int(process_id or 0)
                record.updated_at = utc_now()
            session.commit()

    def update_command(self, file_id: int, command: str) -> None:
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.get(Record, int(file_id))
            if record is not None:
                record.command = str(command or '')
                record.updated_at = utc_now()
            session.commit()

    def mark_done(self, file_id: int, exit_code: int = 0, command: str = '') -> None:
        now = utc_now()
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.get(Record, int(file_id))
            if record is not None:
                record.status = 'done'
                record.exit_code = int(exit_code or 0)
                record.command = str(command or record.command or '')
                record.updated_at = now
                record.completed_at = now
            session.commit()

    def mark_fault(self, file_id: int, error: str, trace: str = '', exit_code: int | None = None, command: str = '') -> None:
        now = utc_now()
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            record = session.get(Record, int(file_id))
            if record is not None:
                record.status = 'fault'
                record.exit_code = exit_code
                record.command = str(command or record.command or '')
                record.last_error = str(error)
                record.last_traceback = str(trace or '')
                record.updated_at = now
                record.completed_at = now
            session.commit()

    def counts(self) -> dict[str, int]:  # noqa: nonconform reviewed return contract
        _SessionFactory, Record = self._load_orm()
        try:
            from sqlalchemy import func
        except Exception as error:
            captureException(error, source='run_prompt_release.py', context='PushDatabase.counts')
            return {}
        with self._session() as session:
            rows = session.query(Record.status, func.count(Record.id)).group_by(Record.status).all()
            return {str(status): int(count or 0) for status, count in rows}

    def row(self, file_id: int) -> dict[str, object] | None:  # noqa: nonconform reviewed return contract
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            return self._row(session.get(Record, int(file_id)))

    def rows_by_status(self, statuses: tuple[str, ...]) -> list[dict[str, object]]:  # noqa: nonconform reviewed return contract
        if not statuses:
            return []
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            records = session.query(Record).filter(Record.status.in_(tuple(statuses))).order_by(Record.id.asc()).all()
            rows: list[dict[str, object]] = []
            for record in records:
                row = self._row(record)
                if row is not None:
                    rows.append(row)
            return rows

    def reset_orphan_running(self) -> None:
        now = utc_now()
        _SessionFactory, Record = self._load_orm()
        with self._session() as session:
            rows = session.query(Record).filter(Record.status == 'running').all()
            for row in rows:
                old_worker = str(row.worker_id or '')
                old_pid = int(row.process_id or 0)
                row.status = 'pending'
                row.worker_id = ''
                row.process_id = 0
                row.last_error = f'recovered stale running worker {old_worker} pid={old_pid}'
                row.updated_at = now
                log(f'PUSH:DB:RECOVER-RUNNING id={row.id} file={row.filename} old_worker={old_worker} old_pid={old_pid}')
            session.commit()

    def reset_faults_to_pending(self, reason: str) -> int:
        now = utc_now()
        _SessionFactory, Record = self._load_orm()
        count = 0
        with self._session() as session:
            rows = session.query(Record).filter(Record.status == 'fault').order_by(Record.id.asc()).all()
            for row in rows:
                old_error = str(row.last_error or '')
                row.status = 'pending'
                row.worker_id = ''
                row.process_id = 0
                row.exit_code = None
                row.last_error = f'retrying through fallback transport after: {old_error} :: {reason}'
                row.last_traceback = ''
                row.updated_at = now
                row.started_at = ''
                row.completed_at = ''
                count += 1
                log(f'PUSH:DB:RESET-FAULT id={row.id} file={row.filename} reason={reason}')
            session.commit()
        return count


class Worker:
    """One push worker process; uploads one push_files row with WinSCP."""

    def __init__(self, root: Path, file_id: int, *, dry_run: bool = False, session: str | None = None, remote_path: str | None = None):
        self.root = Path(root).resolve()
        self.file_id = int(file_id)  # noqa: nonconform
        self.dry_run = bool(dry_run)  # noqa: nonconform
        config = configparser.ConfigParser()
        cfg_path = self.root / CONFIG_FILENAME
        if cfg_path.exists():
            config.read(cfg_path, encoding='utf-8')
        self.config = config  # noqa: nonconform
        self.session = session or config.get('push', 'winscp_session', fallback=WINSCP_SESSION)
        self.remote_path = remote_path or config.get('push', 'remote_path', fallback=REMOTE_PATH)
        self.transport_mode = os.environ.get('PROMPT_PUSH_TRANSPORT', 'winscp').strip().lower() or 'winscp'  # noqa: nonconform
        self.db = PushDatabase(self.root / PUSH_DATABASE_FILENAME)  # noqa: nonconform
        self.worker_id = f'worker-{os.getpid()}-{self.file_id}'
        self.command_text = ''  # noqa: nonconform

    def log(self, message: str) -> None:
        log(f'WORKER:{self.worker_id}:{message}')  # recursion-ok wrapper delegates to module-level helper

    def on_exception(self, error: BaseException) -> int:
        trace = traceback.format_exc()
        self.log(f'EXCEPTION type={type(error).__name__} message={error}')
        self.log('EXCEPTION:TRACEBACK ' + trace.replace('\n', '\\n'))
        self.db.mark_fault(self.file_id, f'{type(error).__name__}: {error}', trace, command=self.command_text)
        return 1

    def on_fault_handler(self, error: str, exit_code: int | None = None) -> int:
        self.log(f'FAULT exit_code={exit_code} error={error}')
        self.db.mark_fault(self.file_id, error, exit_code=exit_code, command=self.command_text)
        return int(exit_code or 1)

    def run(self) -> int:
        try:
            self.db.initialize()
            row = self.db.row(self.file_id)
            if row is None:
                return self.on_fault_handler(f'push_files row not found: {self.file_id}', 2)
            local_path = Path(str(row['local_path']))
            remote_path = str(row['remote_path'] or self.remote_path or REMOTE_PATH)
            filename = str(row['filename'])
            self.log(f'START file_id={self.file_id} filename={filename} local={local_path} remote={remote_path}/{filename}')
            if not local_path.exists():
                return self.on_fault_handler(f'local file missing: {local_path}', 3)
            self.log(f'TRANSPORT selected={self.transport_mode}')
            if self.transport_mode == 'paramiko':
                self.command_text = 'PARAMIKO-FALLBACK'
                self.db.update_command(self.file_id, self.command_text)
                paramiko_transport = ParamikoSftp(self.root, dry_run=self.dry_run, remote_path=remote_path, session=self.session, config=self.config)
                fallback_rc = paramiko_transport.push_file(local_path, filename, self.worker_id)
                if int(fallback_rc) == 0:
                    self.db.mark_done(self.file_id, fallback_rc, self.command_text)
                    self.log(f'DONE file_id={self.file_id} filename={filename} transport=paramiko-fallback')
                    return 0
                return self.on_fault_handler(f'Paramiko fallback exited with code {fallback_rc}', int(fallback_rc))

            plugin = WinSCP(self.root, dry_run=self.dry_run, remote_path=remote_path, session=self.session)
            if self.dry_run:
                self.command_text = 'DRY-RUN-WINSCP'
                plugin.push_file(local_path, filename, self.worker_id)
                self.db.mark_done(self.file_id, 0, self.command_text)
                self.log(f'DONE file_id={self.file_id} filename={filename} dry_run=True transport=winscp')
                return 0

            # Build once first so the exact command is in the table before execution.
            cmd = plugin.command_for_file(local_path, filename, self.worker_id)
            self.command_text = json.dumps(cmd)
            self.db.update_command(self.file_id, self.command_text)
            rc = run(cmd, cwd=self.root, label=f'WinSCP worker {self.worker_id} put {filename}', timeout=1800)  # recursion-ok wrapper delegates to module-level helper
            if rc != 0:
                self.log(f'WINSCP:FAILED exit_code={rc}; supervisor will decide whether Paramiko fallback is allowed')
                return self.on_fault_handler(f'WinSCP exited with code {rc}; exact command is stored in push_files.command and worker log', rc)
            self.db.mark_done(self.file_id, rc, self.command_text)
            self.log(f'DONE file_id={self.file_id} filename={filename} transport=winscp')
            return 0
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1833')
            return self.on_exception(error)


class Push:
    """Push queue controller; runs in its own process and supervises workers."""

    def __init__(self, root: Path, *, dry_run: bool = False, default_workers: int | None = None, session: str | None = None, remote_path: str | None = None):
        self.root = Path(root).resolve()
        self.dry_run = bool(dry_run)  # noqa: nonconform
        self.config = self.load_config()  # noqa: nonconform
        configured = self.config.getint('push', 'default_workers', fallback=4)
        self.default_workers = int(default_workers or configured or 4)  # noqa: nonconform
        self.remote_path = remote_path or self.config.get('push', 'remote_path', fallback=REMOTE_PATH)
        self.session = session or self.config.get('push', 'winscp_session', fallback=WINSCP_SESSION)
        self.transport_mode = 'winscp'  # noqa: nonconform
        self.db = PushDatabase(self.root / PUSH_DATABASE_FILENAME)  # noqa: nonconform
        self.running: dict[int, tuple[subprocess.Popen, Path, object]] = {}

    def log(self, message: str) -> None:
        log(f'PUSH:{message}')  # recursion-ok wrapper delegates to module-level helper

    def warn(self, message: str) -> None:
        warn(f'PUSH:{message}')  # recursion-ok wrapper delegates to module-level helper

    def on_exception(self, error: BaseException) -> int:
        trace = traceback.format_exc()
        self.log(f'EXCEPTION type={type(error).__name__} message={error}')
        self.log('EXCEPTION:TRACEBACK ' + trace.replace('\n', '\\n'))
        return 1

    def on_fault_handler(self, error: str, exit_code: int | None = None) -> int:
        self.log(f'FAULT exit_code={exit_code} error={error}')
        return int(exit_code or 1)

    def load_config(self) -> configparser.ConfigParser:
        config = configparser.ConfigParser()
        path = self.root / CONFIG_FILENAME
        if path.exists():
            config.read(path, encoding='utf-8')
        changed = False
        if not config.has_section('push'):
            config.add_section('push')
            changed = True
        defaults = {
            'default_workers': '4',
            'winscp_session': WINSCP_SESSION,
            'remote_path': REMOTE_PATH,
            'poll_seconds': '0.50',
            'winscp_ini': '',
            'paramiko_enabled': 'true',
            'push_password': '',
            'paramiko_host': '',
            'paramiko_user': '',
            'paramiko_port': '',
            'paramiko_key_file': '',
            'paramiko_auto_add_host_key': 'true',
            'paramiko_prompt_for_password': 'true',
        }
        for key, value in defaults.items():
            if not config.has_option('push', key):
                config.set('push', key, value)
                changed = True
        if changed:
            with File.tracedOpen(path, 'w', encoding='utf-8') as f:
                config.write(f)
            log(f'PUSH:CONFIG:WRITE path={path} default_workers={config.get("push", "default_workers", fallback="4")}')
        return config

    def paramiko_enabled(self) -> bool:
        return self.config.get('push', 'paramiko_enabled', fallback='true').strip().lower() not in {'0', 'false', 'no', 'off', 'disabled'}

    def prepare_paramiko_credentials(self, *, allow_prompt: bool) -> bool:
        enabled = self.paramiko_enabled()
        if not enabled:
            self.log('PARAMIKO:CREDENTIALS:SKIP reason=disabled')
            return False
        configured_password = str(self.config.get('push', 'push_password', fallback='') or '')
        if configured_password:
            os.environ['PROMPT_PUSH_PASSWORD'] = configured_password
            self.log('PARAMIKO:CREDENTIALS:INI password_set=True password_logged=no')
            return True
        if os.environ.get('PROMPT_PUSH_PASSWORD', ''):
            self.log('PARAMIKO:CREDENTIALS:ENV password_set=True password_logged=no')
            return True
        key_file = self.config.get('push', 'paramiko_key_file', fallback='').strip()
        if key_file:
            self.log(f'PARAMIKO:CREDENTIALS:KEY key_file={key_file} password_set=False')
            return True
        if not allow_prompt:
            self.log('PARAMIKO:CREDENTIALS:DEFERRED reason=winscp-primary-not-yet-failed')
            return False
        prompt_enabled = self.config.get('push', 'paramiko_prompt_for_password', fallback='true').strip().lower() not in {'0', 'false', 'no', 'off', 'disabled'}
        if not prompt_enabled:
            self.warn('PARAMIKO:CREDENTIALS:ABSENT prompt_disabled=True set config.ini [push] push_password or paramiko_key_file for fallback')
            return False
        if not sys.stdin.isatty():
            self.warn('PARAMIKO:CREDENTIALS:ABSENT stdin_not_interactive=True set config.ini [push] push_password or paramiko_key_file for fallback')
            return False
        try:
            password = getpass.getpass('Paramiko fallback SSH password for Prompt push (asked once after WinSCP failure; not echoed): ')
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@1934')
            self.warn(f'PARAMIKO:CREDENTIALS:PROMPT-FAILED {type(error).__name__}: {error}')
            return False
        if password:
            os.environ['PROMPT_PUSH_PASSWORD'] = password
            self.log('PARAMIKO:CREDENTIALS:PROMPT password_set=True password_logged=no')
            return True
        self.warn('PARAMIKO:CREDENTIALS:PROMPT empty password; fallback will try keys/agent only')
        return bool(os.environ.get('PROMPT_PUSH_PASSWORD', '') or key_file)

    def enqueue(self, files: list[Path]) -> None:
        self.db.reset_for_manifest(files, self.remote_path)
        counts = self.db.counts()
        self.log('QUEUE:COUNTS ' + json.dumps(counts, sort_keys=True))

    def start_separate_process(self) -> int:
        cmd = [sys.executable, '-S', str(Path(__file__).resolve()), '--push-process', '--root', str(self.root), '--winscp-session', str(self.session), '--remote-path', str(self.remote_path)]
        if self.dry_run:
            cmd.append('--dry-run')
        self.log(f'PROCESS:COMMAND:VERBATIM {json.dumps(cmd)}')
        self.log(f'PROCESS:COMMAND:SHELL {quote_cmd(cmd)}')
        os.environ['PROMPT_RUN_LOG'] = str(run_log_path(self.root))
        rc = run(cmd, cwd=self.root, label='PUSH-PROCESS', timeout=1800, dry_run=False)
        self.log(f'PROCESS:EXIT code={rc}')
        return int(rc)

    def start_worker(self, row: dict[str, object]) -> None:
        file_id = int(row['id'])
        worker_id = f'worker-{file_id}-{int(time.time() * 1000)}'
        self.db.mark_running(file_id, worker_id, 0)
        cmd = [sys.executable, '-S', str(Path(__file__).resolve()), '--push-worker', '--push-file-id', str(file_id), '--root', str(self.root), '--winscp-session', str(self.session), '--remote-path', str(self.remote_path)]
        if self.dry_run:
            cmd.append('--dry-run')
        self.log(f'WORKER:COMMAND:VERBATIM file_id={file_id} {json.dumps(cmd)}')
        self.log(f'WORKER:COMMAND:SHELL file_id={file_id} {quote_cmd(cmd)}')
        worker_log = self.root / f'push_worker_{file_id}.log'
        handle = File.tracedOpen(worker_log, 'w', encoding='utf-8', errors='replace')
        env = os.environ.copy()
        env['PROMPT_PUSH_TRANSPORT'] = self.transport_mode
        env['PROMPT_RUN_LOG'] = str(run_log_path(self.root))
        env['PROMPT_RELEASE_ROOT'] = str(self.root)
        self.log(f'WORKER:ENV file_id={file_id} transport={self.transport_mode} PROMPT_PUSH_PASSWORD_SET={bool(env.get("PROMPT_PUSH_PASSWORD", ""))} password_logged=no')
        proc = PhaseProcess.popen(cmd, cwd=str(self.root), stdout=handle, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=env, phase_name=f'winscp-worker:{file_id}')
        self.db.mark_process_id(file_id, int(proc.pid))
        self.running[file_id] = (proc, worker_log, handle)
        self.log(f'WORKER:STARTED file_id={file_id} pid={proc.pid} log={worker_log}')

    def poll_workers(self) -> None:
        finished: list[int] = []
        for file_id, entry in list(self.running.items()):
            proc, worker_log, handle = entry
            rc = proc.poll()
            if rc is None:
                continue
            finished.append(file_id)
            try:
                handle.close()
            except Exception:
                captureException(None, source='run_prompt_release.py', context='except@1988')
                pass
            self.log(f'WORKER:FINISHED file_id={file_id} pid={proc.pid} exit_code={rc} log={worker_log}')
            try:
                if worker_log.exists():
                    for raw_line in File.readText(worker_log, encoding='utf-8', errors='replace').splitlines():
                        self.log(f'WORKER:LOG file_id={file_id} {raw_line}')
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@1995')
                self.log(f'WORKER:LOG-READ-FAILED file_id={file_id} {type(error).__name__}: {error}')
            row = self.db.row(file_id)
            if row is not None and str(row['status']) == 'running':
                if int(rc) == 0:
                    self.db.mark_done(file_id, int(rc))
                else:
                    self.db.mark_fault(file_id, f'worker process exited {rc}', exit_code=int(rc))
        for file_id in finished:
            self.running.pop(file_id, None)

    def run_transport_until_idle(self, *, poll_seconds: float) -> dict[str, int]:  # noqa: nonconform reviewed return contract
        while True:  # noqa: badcode reviewed detector-style finding
            self.poll_workers()
            while len(self.running) < self.default_workers:
                row = self.db.next_pending()
                if row is None:
                    break
                self.start_worker(row)
            counts = self.db.counts()
            self.log('POLL counts=' + json.dumps(counts, sort_keys=True) + f' running_processes={len(self.running)} transport={self.transport_mode}')
            pending = int(counts.get('pending', 0))
            running_count = int(counts.get('running', 0))
            if pending == 0 and running_count == 0 and not self.running:
                return counts
            time.sleep(max(0.10, float(poll_seconds)))

    def run_process(self) -> int:
        try:
            self.db.initialize()
            self.db.reset_orphan_running()
            self.prepare_paramiko_credentials(allow_prompt=False)
            plugin = WinSCP(self.root, dry_run=self.dry_run, remote_path=self.remote_path, session=self.session)
            plugin.discover()
            plugin.validate_stored_session(strict=False)
            self.session = plugin.session
            self.log(f'PROCESS:SESSION selected={self.session}')
            self.transport_mode = 'winscp'
            self.log(f'PROCESS:BEGIN default_workers={self.default_workers} dry_run={self.dry_run} remote={self.remote_path} transport={self.transport_mode}')
            poll_seconds = self.config.getfloat('push', 'poll_seconds', fallback=0.50)
            final_counts = self.run_transport_until_idle(poll_seconds=poll_seconds)
            self.log('PROCESS:WINSCP:DONE counts=' + json.dumps(final_counts, sort_keys=True))

            if int(final_counts.get('fault', 0)) > 0 and self.paramiko_enabled():
                self.warn('PROCESS:WINSCP:FAILED switching_to_paramiko_fallback=True; WinSCP command/script/log were printed in worker logs')
                if not self.prepare_paramiko_credentials(allow_prompt=True):
                    return self.on_fault_handler('WinSCP failed and Paramiko fallback has no password/key credentials', 1)
                reset_count = self.db.reset_faults_to_pending('WinSCP failed; retrying faulted rows through Paramiko fallback')
                if reset_count > 0:
                    self.transport_mode = 'paramiko'
                    self.log(f'PROCESS:PARAMIKO:BEGIN reset_faults={reset_count} default_workers={self.default_workers}')
                    final_counts = self.run_transport_until_idle(poll_seconds=poll_seconds)
                    self.log('PROCESS:PARAMIKO:DONE counts=' + json.dumps(final_counts, sort_keys=True))

            self.log('PROCESS:DONE counts=' + json.dumps(final_counts, sort_keys=True))
            if int(final_counts.get('fault', 0)) > 0:
                return self.on_fault_handler('one or more push workers failed', 1)
            return 0
        except Exception as error:
            captureException(None, source='run_prompt_release.py', context='except@2053')
            return self.on_exception(error)


def select_existing_source_for_installer(root: Path) -> Path | None:
    selected = Path(root) / 'build' / 'selected_backend'
    if selected.exists() and any(selected.rglob('*.exe')):
        log(f'INSTALLER:SOURCE selected=existing-selected path={selected}')
        return selected
    sizes = {name: tree_size(backend_stage_dir(root, name)) for name in executable_backend_names() if backend_stage_dir(root, name).exists()}
    log('INSTALLER:SOURCE:CHECK sizes=' + json.dumps(sizes, sort_keys=True))
    if sizes:
        return select_smaller(root)
    for name in APP_EXE_OUTFILE_NAMES:
        path = dist_dir(root) / name
        if path.exists() and path.is_file() and path.stat().st_size > 0:
            log(f'INSTALLER:SOURCE selected=raw-exe path={path}')
            return path
    log('INSTALLER:SOURCE selected=None reason=no-backend-or-raw-exe')
    return None


def ensure_push_outfiles(root: Path, target: Path, dry: bool, *, force: bool = False) -> None:
    """Prepare the actual upload outfiles for --push without rebuilding backends.

    This is the push rule: look for the files that will actually be uploaded.
    Existing outfiles win. Do not rebuild Nuitka because a backend directory is
    missing. Delete an outfile or pass --rebuild/--force-rebuild to force work.
    """
    log('PUSH:OUTFILES:BEGIN force=' + str(bool(force)) + f' root={root}')
    log('PUSH:OUTFILES:POLICY existing outfiles are source-of-truth; delete an outfile or pass --rebuild to rebuild')

    # Materialize/check only the final artifact shelf. Backend-specific dumps
    # stay in temp and never become upload candidates in dist/.
    materialize_uploads(root, dry_run=dry)

    app_exists = app_exe_outfile_exists(root)
    installer_exists = installer_artifact_exists(root)
    msi_exists = msi_artifact_exists(root)
    log(f'PUSH:OUTFILES:STATUS app_exe={app_exists} installer_exe={installer_exists} installer_msi={msi_exists}')

    if dry:
        log('PUSH:OUTFILES:DRY-RUN status-only; no builders will run')
        return

    if force:
        log('PUSH:OUTFILES:FORCE rebuilding requested by --rebuild/--force-rebuild')

    # App executable: only build PyInstaller if there is no real app executable
    # outfile and no materializable backend. Never build Nuitka from --push.
    if force or not app_exists:
        if not force and backend_artifact_exists(root, 'pyinstaller'):
            log('PUSH:OUTFILES:APP build=skip reason=pyinstaller-backend-folder-exists materializing only')
        else:
            log('PUSH:OUTFILES:APP build=pyinstaller reason=no-existing-app-exe-outfile')
            try:
                build_pyinstaller(root, target, dry, force=force)
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@2111')
                warn(f'PUSH:OUTFILES:APP:FAILED {type(error).__name__}: {error}')
        materialize_uploads(root, dry_run=dry)
    else:
        log('PUSH:OUTFILES:APP build=skip reason=existing-app-exe-outfile')

    # Installer EXE: NSIS is fast compared with app builds; try it only if the
    # install.exe/PromptSetup.exe outfile is missing. Failure should not block
    # pushing existing app files; it must trace loudly and continue.
    source = select_existing_source_for_installer(root)
    if force or not installer_artifact_exists(root):
        if source is None:
            warn('PUSH:OUTFILES:INSTALLER-EXE:SKIP reason=no-source-for-nsis')
        else:
            log(f'PUSH:OUTFILES:INSTALLER-EXE build=nsis source={source}')
            try:
                build_installer(root, source, dry, force=force)
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@2128')
                warn(f'PUSH:OUTFILES:INSTALLER-EXE:FAILED {type(error).__name__}: {error}')
    else:
        log('PUSH:OUTFILES:INSTALLER-EXE build=skip reason=existing-install-exe')

    # Installer MSI: WiX if available; trace and continue if not.
    source = select_existing_source_for_installer(root)
    if force or not msi_artifact_exists(root):
        if source is None:
            warn('PUSH:OUTFILES:INSTALLER-MSI:SKIP reason=no-source-for-msi')
        else:
            log(f'PUSH:OUTFILES:INSTALLER-MSI build=wix source={source}')
            try:
                build_msi(root, source, dry, force=force)
            except Exception as error:
                captureException(None, source='run_prompt_release.py', context='except@2142')
                warn(f'PUSH:OUTFILES:INSTALLER-MSI:FAILED {type(error).__name__}: {error}')
    else:
        log('PUSH:OUTFILES:INSTALLER-MSI build=skip reason=existing-install-msi')

    materialize_uploads(root, dry_run=dry)
    log('PUSH:OUTFILES:DONE')


class ReleaseBuildPhase:
    def __init__(self, name: str, action):
        self.name = str(name or 'phase')
        self.action = action  # noqa: nonconform

    def run(self) -> object:
        log(f'PHASE:{self.name}:START')
        started = time.monotonic()
        try:
            result = self.action()
            elapsed = int(time.monotonic() - started)
            log(f'PHASE:{self.name}:COMPLETE elapsed={elapsed}s result={result}')
            return result
        except Exception as error:
            elapsed = int(time.monotonic() - started)
            captureException(error, source='run_prompt_release.py', context=f'phase:{self.name}')
            warn(f'PHASE:{self.name}:FAILED elapsed={elapsed}s {type(error).__name__}: {error}')
            raise




def package_mode_requested(argv: list[str] | None = None) -> bool:
    tokens = [str(item or '').strip().lower().lstrip('-/') for item in list(argv or [])]
    return any(token in {'package', 'packages', 'installer', 'installers', 'nsis', 'msi', 'wix', 'inno', 'build-package', 'package-build'} for token in tokens)



def _truthy_env(name: str) -> bool:
    return str(os.environ.get(name, '') or '').strip().lower() in {'1', 'true', 'yes', 'on'}


def build_resume_enabled() -> bool:
    """Resume already-created EXEs across repeated auto-build attempts.

    The auto builder normally runs with --force-rebuild.  When a large backend
    succeeds and a later optional backend fails or times out, blindly cleaning
    dist on the next run throws away the good EXE and makes the watcher look
    like it built 0 files.  Default to resume-on, but only reuse an EXE when it
    is newer than the source files that define frozen startup/build behavior.
    Set PROMPT_BUILD_RESUME=0 for a true from-scratch rebuild.
    """
    raw = str(os.environ.get('PROMPT_BUILD_RESUME', '1') or '').strip().lower()
    return raw not in {'0', 'false', 'no', 'off'}


def _release_source_fingerprint_mtime(root: Path) -> float:
    names = ('frozen_prompt_entry.py', 'prompt_app.py', 'DebugLog.py', 'tools/run_prompt_release.py')
    newest = 0.0
    for name in names:
        path = root / name
        try:
            if path.exists():
                newest = max(newest, float(path.stat().st_mtime))
        except Exception:
            pass
    return newest


def existing_exe_is_resume_eligible(root: Path, backend: str) -> bool:
    path = backend_final_exe_path(root, backend)
    if not (path.exists() and path.is_file() and is_valid_release_artifact(path)):
        return False
    try:
        source_mtime = _release_source_fingerprint_mtime(root)
        exe_mtime = float(path.stat().st_mtime)
    except Exception:
        return False
    # Give Windows archive extraction a tiny timestamp tolerance, but do not
    # reuse an EXE from the previous broken source zip.
    return exe_mtime + 2.0 >= source_mtime


def configured_executable_backends(default: tuple[str, ...]) -> tuple[str, ...]:
    raw = str(os.environ.get('PROMPT_EXE_BACKENDS', '') or os.environ.get('PROMPT_BUILD_EXE_BACKENDS', '') or '').strip()
    if not raw:
        return tuple(default)
    aliases = {
        'py': 'pyinstaller',
        'pyinstaller': 'pyinstaller',
        'nuitka': 'nuitka',
        'nikita': 'nuitka',
        'cx': 'cx_freeze',
        'cx-freeze': 'cx_freeze',
        'cxfreeze': 'cx_freeze',
        'cx_freeze': 'cx_freeze',
        'py2exe': 'py2exe',
        'pyoxidizer': 'pyoxidizer',
        'pyapp': 'pyapp',
        'briefcase': 'briefcase',
        'beeware': 'briefcase',
        'all': 'all',
    }
    selected: list[str] = []
    for token in re.split(r'[,;\s]+', raw):
        key = token.strip().lower().lstrip('-/')
        if not key:
            continue
        mapped = aliases.get(key)
        if mapped == 'all':
            return executable_backend_names()
        if mapped and mapped not in selected:
            selected.append(mapped)
        elif not mapped:
            warn(f'EXECUTABLES:BACKEND-FILTER:UNKNOWN token={token!r} env=PROMPT_EXE_BACKENDS')
    return tuple(selected or default)


def _executable_failure_is_fatal(backend: str, *, explicit_backends: bool) -> bool:
    """Return whether one backend failure should make --build exit nonzero.

    v214 technically created Prompt-PyInstaller.exe, then one smoke/import bug
    plus optional backend failures made the whole command fail, so the watcher
    reported 0 EXEs.  Default --build should preserve usable EXEs and return
    success when at least one valid executable exists.  Strict mode is still
    available for release audits.
    """
    if _truthy_env('PROMPT_REQUIRE_ALL_EXE_BACKENDS') or _truthy_env('PROMPT_STRICT_BUILD'):
        return True
    if explicit_backends:
        return True
    return False


def valid_executable_outputs(root: Path, backends: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for backend in backends:
        path = backend_final_exe_path(root, backend)
        if path.exists() and is_valid_release_artifact(path):
            out.append(path)
    return out


def backend_release_ready(root: Path, backend: str) -> bool:
    """Return True when a backend produced a shippable artifact set.

    Standalone backends only need a valid EXE.  Dependent backends, such as
    cx_Freeze/py2exe/Briefcase-style outputs, need both the EXE and the bundle
    ZIP.  Earlier builds incorrectly required bundle zips for every requested
    dependent backend, even when that backend failed before producing an EXE.
    That made a successful PyInstaller/Nuitka/cx_Freeze run exit red.
    """
    exe = backend_final_exe_path(root, backend)
    if not (exe.exists() and is_valid_release_artifact(exe)):
        return False
    if not backend_bundle_required(backend):
        return True
    bundle = backend_final_bundle_path(root, backend)
    return bundle.exists() and is_valid_release_artifact(bundle)


def release_ready_backends(root: Path, backends: tuple[str, ...]) -> list[str]:
    return [backend for backend in backends if backend_release_ready(root, backend)]


def valid_installer_outputs(root: Path) -> list[Path]:
    out: list[Path] = []
    for name in installer_artifact_names():
        path = dist_dir(root) / name
        if path.exists() and is_valid_release_artifact(path):
            out.append(path)
    return out


def strict_release_required() -> bool:
    return _truthy_env('PROMPT_REQUIRE_ALL_EXE_BACKENDS') or _truthy_env('PROMPT_STRICT_BUILD') or _truthy_env('PROMPT_REQUIRE_ALL_INSTALLERS')

def _build_executables_unlocked(root: Path, target: Path, dry: bool, *, force: bool = False, backends: tuple[str, ...] | None = None, build_py: bool = True, build_nk: bool = True) -> None:
    explicit_backends = backends is not None
    requested = tuple(backends or configured_executable_backends(executable_backend_names()))
    if backends is None:
        if not build_py:
            requested = tuple(name for name in requested if name != 'pyinstaller')
        if not build_nk:
            requested = tuple(name for name in requested if name != 'nuitka')
    log('EXECUTABLES:POLICY requested=' + ','.join(requested) + f' explicit={int(explicit_backends)} resume={int(build_resume_enabled())} env_backends={os.environ.get("PROMPT_EXE_BACKENDS", "")}')
    ensure_release_support_files(root)
    log('EXECUTABLES:BEGIN backends=' + ', '.join(requested) + ' outputs=' + ', '.join(str(dist_dir(root) / backend_final_exe_name(name)) for name in requested))
    for backend in requested:
        mode = backend_release_mode(backend)
        log(f'EXECUTABLES:BACKEND-MODE backend={backend} mode={mode.get("mode")} standalone={bool(mode.get("standalone"))} bundle_zip_required={bool(mode.get("bundle_zip"))} note={mode.get("note")}')
    if force and not build_resume_enabled():
        clean_dist(root)
    else:
        if force and build_resume_enabled():
            log('DIST:RESUME enabled; preserving fresh valid EXEs across --force-rebuild retries')
        dist_dir(root).mkdir(parents=True, exist_ok=True)
        enforce_artifact_only_dist(root, dry_run=dry)
    builders = executable_backend_builders()
    backend_errors: list[str] = []
    fatal_errors: list[str] = []
    successful_backends: list[str] = []
    for index, backend in enumerate(requested):
        if force and build_resume_enabled() and existing_exe_is_resume_eligible(root, backend):
            log(f'BUILD:RESUME-SKIP backend={backend} reason=fresh-valid-existing-exe path={backend_final_exe_path(root, backend)}')
            log_executable_md5_for_backend(root, backend, context='resume-skip')
            if backend not in successful_backends:
                successful_backends.append(backend)
            continue
        builder = builders.get(backend)
        if builder is None:
            message = f'backend={backend} missing-builder'
            backend_errors.append(message)
            if _executable_failure_is_fatal(backend, explicit_backends=explicit_backends):
                fatal_errors.append(message)
            warn(f'EXECUTABLES:BACKEND:FAILED backend={backend} reason=missing-builder')
            continue
        try:
            builder(root, target, dry, force=force)  # type: ignore[misc]
            log_executable_md5_for_backend(root, backend, context='post-backend')
            if backend not in successful_backends and (dry or backend_release_ready(root, backend) or (backend_final_exe_path(root, backend).exists() and is_valid_release_artifact(backend_final_exe_path(root, backend)))):
                successful_backends.append(backend)
        except Exception as error:
            captureException(error, source='run_prompt_release.py', context=f'build-executables:{backend}', handled=True)
            message = f'backend={backend} {type(error).__name__}: {error}'
            backend_errors.append(message)
            if _executable_failure_is_fatal(backend, explicit_backends=explicit_backends):
                fatal_errors.append(message)
            warn(f'EXECUTABLES:BACKEND:FAILED {message}')
            if not _executable_failure_is_fatal(backend, explicit_backends=explicit_backends):
                warn(f'EXECUTABLES:BACKEND:SOFT-FAIL backend={backend} reason=default-build-keeps-usable-exes; set PROMPT_REQUIRE_ALL_EXE_BACKENDS=1 for strict failure')
            log_executable_md5_for_backend(root, backend, context='backend-failed', reason=f'{type(error).__name__}:{error}')
            remaining = list(requested[index + 1:])
            if remaining:
                warn('EXECUTABLES:CONTINUE remaining=' + ','.join(remaining) + ' reason=--build must attempt every requested EXE backend')
    log_all_executable_md5s(root, requested, context='pre-verify')
    try:
        verify_executable_build_outputs(root, dry_run=dry, require_all=False, expected_names=tuple(backend_final_exe_name(name) for name in requested))
        # Only verify bundle zips for dependent backends that actually produced
        # an EXE.  Missing bundles from failed optional backends must be logged
        # as backend failures, not turn a successful build red.
        verify_backend_bundle_outputs(root, tuple(successful_backends), dry_run=dry)
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='build-executables:verify', handled=True)
        backend_errors.append(f'verify {type(error).__name__}: {error}')
        if _truthy_env('PROMPT_REQUIRE_ALL_EXE_BACKENDS') or _truthy_env('PROMPT_STRICT_BUILD'):
            fatal_errors.append(f'verify {type(error).__name__}: {error}')
        warn(f'EXECUTABLES:VERIFY:FAILED {type(error).__name__}: {error}')
    log_all_executable_md5s(root, requested, context='final')
    valid_outputs = valid_executable_outputs(root, requested)
    ready_backends = release_ready_backends(root, requested)
    if valid_outputs:
        log('EXECUTABLES:PARTIAL-SUCCESS count=' + str(len(valid_outputs)) + ' release_ready=' + str(len(ready_backends)) + ' ready_backends=' + ','.join(ready_backends) + ' outputs=' + ', '.join(str(path) for path in valid_outputs))
    write_release_evidence(root, dry_run=dry, reason='build-executables')
    if fatal_errors or (not dry and not ready_backends):
        if not ready_backends and backend_errors and not fatal_errors:
            fatal_errors.extend(backend_errors)
        raise RuntimeError('Executable build completed with failures after attempting requested backends: ' + ' | '.join(fatal_errors or backend_errors))
    if backend_errors:
        warn('EXECUTABLES:DONE-WITH-SOFT-FAILURES ' + ' | '.join(backend_errors))
    else:
        log('EXECUTABLES:DONE')

def choose_package_executable(root: Path) -> Path | None:
    preferred = str(os.environ.get('PROMPT_PACKAGE_BACKEND', '') or '').strip().lower()
    candidates: list[Path] = []
    preference_map = {
        'pyinstaller': PYINSTALLER_EXE_NAME,
        'py': PYINSTALLER_EXE_NAME,
        'prompt-pyinstaller': PYINSTALLER_EXE_NAME,
        'nuitka': NUITKA_EXE_NAME,
        'nikita': NUITKA_EXE_NAME,
        'nuitka-onefile': NUITKA_EXE_NAME,
        'prompt-nuitka': NUITKA_EXE_NAME,
        'cx_freeze': CXFREEZE_EXE_NAME,
        'cxfreeze': CXFREEZE_EXE_NAME,
        'cx-freeze': CXFREEZE_EXE_NAME,
        'py2exe': PY2EXE_EXE_NAME,
        'pyoxidizer': PYOXIDIZER_EXE_NAME,
        'pyapp': PYAPP_EXE_NAME,
        'briefcase': BRIEFCASE_EXE_NAME,
        'beeware': BRIEFCASE_EXE_NAME,
    }
    if preferred in preference_map:
        candidates.append(dist_dir(root) / preference_map[preferred])
    candidates.extend(dist_dir(root) / name for name in executable_artifact_names())
    seen: set[Path] = set()
    valid: list[Path] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if candidate.exists() and is_valid_release_artifact(candidate):
            valid.append(candidate)
    if not valid:
        return None
    selected = valid[0]
    log(f'PACKAGE:SELECTED-EXE path={selected} md5={artifact_digest(selected)} bytes={selected.stat().st_size}')
    return selected


def prepare_package_source(root: Path) -> Path:
    selected = choose_package_executable(root)
    if selected is None:
        raise RuntimeError('No runnable Prompt executable found for packaging. Run `python start.py --build` first and test Prompt-PyInstaller.exe / Prompt-Nuitka.exe before `python start.py --build package`.')
    selected_dir = temp_build_root(root) / 'selected_package_exe'
    if selected_dir.exists():
        shutil.rmtree(selected_dir, ignore_errors=True)
    selected_dir.mkdir(parents=True, exist_ok=True)
    backend = backend_from_exe_name(selected.name)
    if backend and backend_bundle_required(backend) and backend_stage_dir(root, backend).exists():
        source_dir = backend_stage_dir(root, backend)
        log(f'PACKAGE:SOURCE-BUNDLE backend={backend} source={source_dir} reason=selected-exe-needs-sibling-runtime-files')
        for child in source_dir.iterdir():
            dst = selected_dir / child.name
            if child.is_dir():
                File.copytree(child, dst, dirs_exist_ok=True)
            else:
                File.copy2(child, dst)
        matches = find_executables_under(selected_dir)
        if matches:
            log_artifact_success(matches[0], f'package source full bundle from {selected.name}')
            return selected_dir
        raise RuntimeError(f'Selected backend {backend} bundle had no executable after copy: {source_dir}')
    packaged_exe = selected_dir / PACKAGE_ALIAS_EXE_NAME
    File.copy2(selected, packaged_exe)
    copy_release_support_files(root, selected_dir)
    write_backend_release_manifest(root, backend or 'selected-exe', selected_dir, packaged_exe)
    log_artifact_success(packaged_exe, f'package source copied from {selected.name}')
    return packaged_exe


def verify_backend_bundle_outputs(root: Path, backends: tuple[str, ...], *, dry_run: bool = False) -> None:
    expected = tuple(backend_final_bundle_name(backend) for backend in backends if backend_bundle_required(backend))
    if dry_run:
        if expected:
            log('VERIFY:DRY-RUN expected dependency bundle artifacts=' + ', '.join(str(dist_dir(root) / name) for name in expected))
        else:
            log('VERIFY:DRY-RUN dependency bundle artifacts none-required-for-successful-backends')
        return
    if not expected:
        log('VERIFY:BUNDLES none-required-for-successful-backends')
        return
    missing: list[str] = []
    invalid: list[str] = []
    for name in expected:
        path = dist_dir(root) / name
        if not path.exists():
            missing.append(str(path))
            continue
        if not is_valid_release_artifact(path):
            invalid.append(f'{path} validator={release_artifact_label(path)}')
            continue
        log_artifact_success(path, f'dependency bundle artifact {name}')
    if missing or invalid:
        raise RuntimeError('Backend dependency bundle outputs failed verification for successful dependent backends only. missing=' + json.dumps(missing) + ' invalid=' + json.dumps(invalid))


def verify_executable_build_outputs(root: Path, *, dry_run: bool = False, require_all: bool = True, expected_names: tuple[str, ...] | None = None) -> None:
    if dry_run:
        names = tuple(expected_names or executable_artifact_names())
        log('VERIFY:DRY-RUN expected executable artifacts=' + ', '.join(str(dist_dir(root) / name) for name in names))
        return
    missing: list[str] = []
    invalid: list[str] = []
    for name in tuple(expected_names or executable_artifact_names()):
        path = dist_dir(root) / name
        if not path.exists():
            missing.append(str(path))
            continue
        if not is_valid_release_artifact(path):
            invalid.append(f'{path} validator={release_artifact_label(path)}')
            continue
        log_artifact_success(path, f'executable artifact {name}')
    enforce_artifact_only_dist(root, dry_run=dry_run)
    if (require_all and missing) or invalid:
        raise RuntimeError('Executable build outputs failed verification. missing=' + json.dumps(missing) + ' invalid=' + json.dumps(invalid))


def verify_package_build_outputs(root: Path, *, dry_run: bool = False, require_all: bool = True) -> None:
    if dry_run:
        log('VERIFY:DRY-RUN expected installer artifacts=' + ', '.join(str(dist_dir(root) / name) for name in installer_artifact_names()))
        return
    missing: list[str] = []
    invalid: list[str] = []
    valid: list[str] = []
    for name in installer_artifact_names():
        path = dist_dir(root) / name
        if not path.exists():
            missing.append(str(path))
            continue
        if not is_valid_release_artifact(path):
            invalid.append(f'{path} validator={release_artifact_label(path)}')
            continue
        valid.append(str(path))
        log_artifact_success(path, f'installer artifact {name}')
    enforce_artifact_only_dist(root, dry_run=dry_run)
    if invalid or (require_all and missing) or (not require_all and not valid):
        raise RuntimeError('Installer package outputs failed verification. require_all=' + str(int(require_all)) + ' valid=' + json.dumps(valid) + ' missing=' + json.dumps(missing) + ' invalid=' + json.dumps(invalid))
    if missing and not require_all:
        warn('PACKAGE:VERIFY:SOFT-MISSING optional installers missing=' + json.dumps(missing))


def _build_package_installers_unlocked(root: Path, dry: bool, *, force: bool = False) -> None:
    log('PACKAGE:BEGIN installers-only mode; no EXE rebuild will run unless you run --build separately; expected-installers=' + ', '.join(installer_artifact_names()))
    selected = None if dry else prepare_package_source(root)
    if dry:
        selected = temp_build_root(root) / 'selected_package_exe' / PACKAGE_ALIAS_EXE_NAME
        selected.parent.mkdir(parents=True, exist_ok=True)
        if not selected.exists():
            selected.write_bytes(b'MZ dry-run placeholder for installer script generation only')
    installer_errors: list[str] = []
    run_installer_phase(root, 'nsis-exe', lambda: build_installer(root, selected, dry, force=force), installer_errors)
    run_installer_phase(root, 'inno-exe', lambda: build_inno_installer(root, selected, dry, force=force), installer_errors)
    run_installer_phase(root, 'wix-msi', lambda: build_msi(root, selected, dry, force=force), installer_errors)
    run_installer_phase(root, 'cxfreeze-msi', lambda: build_cxfreeze_msi(root, selected, dry, force=force), installer_errors)
    run_installer_phase(root, 'briefcase-msi', lambda: build_briefcase_msi(root, selected, dry, force=force), installer_errors)
    write_release_evidence(root, dry_run=dry, reason='build-package-installers')
    require_all_installers = _truthy_env('PROMPT_REQUIRE_ALL_INSTALLERS') or _truthy_env('PROMPT_STRICT_BUILD')
    try:
        verify_package_build_outputs(root, dry_run=dry, require_all=require_all_installers)
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='build-package-installers:verify', handled=True)
        installer_errors.append(f'verify {type(error).__name__}: {error}')
        warn(f'PACKAGE:VERIFY:FAILED {type(error).__name__}: {error}')
    valid_installers = [] if dry else valid_installer_outputs(root)
    if valid_installers:
        log('PACKAGE:PARTIAL-SUCCESS count=' + str(len(valid_installers)) + ' outputs=' + ', '.join(str(path) for path in valid_installers))
    if installer_errors and (require_all_installers or (not dry and not valid_installers)):
        raise RuntimeError('Installer package build completed with failures after attempting all installers: ' + ' | '.join(installer_errors))
    if installer_errors:
        warn('PACKAGE:DONE-WITH-SOFT-FAILURES ' + ' | '.join(installer_errors))
    else:
        log('PACKAGE:DONE')


def build_package_installers(root: Path, dry: bool, *, force: bool = False) -> None:
    with PromptBuildLock(root, purpose='installers', dry_run=dry):
        return _build_package_installers_unlocked(root, dry, force=force)

class ReleaseBuildPipeline:
    """Sequential release phases with loud progress logs.

    The whole pipeline is intended to run in its own process. Individual
    phases run external build/download tools as child processes and emit
    heartbeats so the GUI/autoload watcher never looks frozen.
    """

    def __init__(self, root: Path, target: Path, dry: bool, *, force: bool = False):
        self.root = Path(root).resolve()
        self.target = Path(target).resolve()  # noqa: nonconform
        self.dry = bool(dry)  # noqa: nonconform
        self.force = bool(force)  # noqa: nonconform
        self.selected: Path | None = None

    def build_selected_backend(self) -> Path | None:
        py_exists = backend_artifact_exists(self.root, 'pyinstaller')
        if self.force or not py_exists:
            build_pyinstaller(self.root, self.target, self.dry, force=self.force)
        else:
            log('PHASE:pyinstaller:SKIP reason=existing-artifact')
        nuitka_exists = backend_artifact_exists(self.root, 'nuitka')
        if nuitka_exists:
            log('PHASE:nuitka:SKIP reason=existing-artifact')
        else:
            log('PHASE:nuitka:SKIP reason=optional-backend-not-required; run --nuitka for explicit Nuitka build')
        self.selected = select_smaller(self.root)
        return self.selected

    def build_nsis(self) -> Path | None:
        if installer_artifact_exists(self.root) and not self.force:
            log('PHASE:nsis:SKIP reason=existing-installer')
            return first_existing_outfile(self.root, INSTALLER_EXE_NAMES, label='phase-nsis-existing')
        if self.selected is None:
            self.selected = select_smaller(self.root)
        if self.selected is None:
            if self.dry:
                warn('PHASE:nsis:DRY-RUN reason=no-selected-source generating installer script in temp installer_scripts')
                return build_installer(self.root, None, self.dry, force=self.force)
            warn('PHASE:nsis:SKIP reason=no-selected-source')
            return None
        return build_installer(self.root, self.selected, self.dry, force=self.force)

    def build_inno_optional(self) -> dict[str, str]:
        if self.selected is None:
            self.selected = select_smaller(self.root)
        if self.selected is None and not self.dry:
            warn('PHASE:inno:SKIP reason=no-selected-source')
            return {'inno_rc': 'no-selected-source'}
        try:
            from tools.installer_builders import build_optional_installers
            return build_optional_installers(
                root=self.root,
                artifact_dir=installer_script_dir(self.root),
                output_dir=dist_dir(self.root),
                source_path=installer_content_root(self.selected) if self.selected is not None else None,
                metadata=METADATA,
                app_name=APP_NAME,
                app_rel=app_exe_rel(self.selected),
                icon_path=icon_path(self.root),
                dry_run=self.dry,
                logger=log,
                build_wix=False,
            )
        except Exception as error:
            captureException(error, source='run_prompt_release.py', context='phase:inno-optional')
            warn(f'PHASE:inno:FAILED {type(error).__name__}: {error}')
            raise

    def build_wix_msi(self) -> Path | None:
        if msi_artifact_exists(self.root) and not self.force:
            log('PHASE:wix-msi:SKIP reason=existing-msi')
            return first_existing_outfile(self.root, INSTALLER_MSI_NAMES, label='phase-msi-existing')
        if self.selected is None:
            self.selected = select_smaller(self.root)
        if self.selected is None:
            if self.dry:
                warn('PHASE:wix-msi:DRY-RUN reason=no-selected-source; optional WiX template is generated in temp installer_scripts')
                return dist_dir(self.root) / 'PromptSetup-WiX.msi'
            warn('PHASE:wix-msi:SKIP reason=no-selected-source')
            return None
        return build_msi(self.root, self.selected, self.dry, force=self.force)

    def prepare_release(self) -> Path:
        files = [] if self.dry else materialize_uploads(self.root, dry_run=self.dry)
        return prepare_release_dir(self.root, files, dry_run=self.dry)

    def run(self) -> None:
        os.environ['PROMPT_RELEASE_ROOT'] = str(self.root)
        log('PIPELINE:BEGIN separate-process=1 phases=backend,nsis,inno-exe,wix-msi,cxfreeze-msi,briefcase-msi,release')
        for phase in (
            ReleaseBuildPhase('backend-exe', self.build_selected_backend),
            ReleaseBuildPhase('nsis-installer', self.build_nsis),
            ReleaseBuildPhase('inno-setup', self.build_inno_optional),
            ReleaseBuildPhase('wix-msi', self.build_wix_msi),
            ReleaseBuildPhase('cxfreeze-msi', lambda: build_cxfreeze_msi(self.root, self.selected or select_smaller(self.root), self.dry, force=self.force)),
            ReleaseBuildPhase('briefcase-msi', lambda: build_briefcase_msi(self.root, self.selected or select_smaller(self.root), self.dry, force=self.force)),
            ReleaseBuildPhase('release-dir', self.prepare_release),
        ):
            phase.run()
        enforce_artifact_only_dist(self.root, dry_run=self.dry)
        log('PIPELINE:DONE')



def build_executables(root: Path, target: Path, dry: bool, *, force: bool = False, backends: tuple[str, ...] | None = None, build_py: bool = True, build_nk: bool = True) -> None:
    with PromptBuildLock(root, purpose='executables', dry_run=dry):
        return _build_executables_unlocked(root, target, dry, force=force, backends=backends, build_py=build_py, build_nk=build_nk)

def ensure_release_artifacts(root: Path, target: Path, dry: bool, *, force: bool = False) -> None:
    # Compatibility path: full release still means executables first, then installers.
    build_executables(root, target, dry, force=force)
    build_package_installers(root, dry, force=force)
    verify_required_build_outputs(root, dry_run=dry)



def main(argv: list[str] | None = None) -> int:  # phase-hooks-ok main delegates into Prompt lifecycle/CLI phase runner
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='.')
    parser.add_argument('--package-dry-run', '--packager-dry-run', '--dry-run', action='store_true')
    parser.add_argument('--push', '--publish', '--upload-release', action='store_true')
    parser.add_argument('--push-process', action='store_true')
    parser.add_argument('--push-worker', action='store_true')
    parser.add_argument('--push-file-id', type=int, default=0)
    parser.add_argument('--winscp-session', default='')
    parser.add_argument('--remote-path', default='')
    parser.add_argument('--build', '--rebuild-all', action='store_true')
    parser.add_argument('--installer', '--nsis', '--build-installer', action='store_true')
    parser.add_argument('--pyinstaller', '--build-pyinstaller', action='store_true')
    parser.add_argument('--nikita', '--nuitka', '--build-nikita', '--build-nuitka', action='store_true', dest='nuitka')
    parser.add_argument('--cx-freeze', '--cxfreeze', '--cx_freeze', '--build-cx-freeze', action='store_true', dest='cx_freeze')
    parser.add_argument('--py2exe', '--build-py2exe', action='store_true')
    parser.add_argument('--pyoxidizer', '--build-pyoxidizer', action='store_true')
    parser.add_argument('--pyapp', '--build-pyapp', action='store_true')
    parser.add_argument('--briefcase', '--beeware', '--build-briefcase', '--build-beeware', action='store_true')
    parser.add_argument('--force-rebuild', '--rebuild', action='store_true')
    parser.add_argument('--package', '--packages', '--build-package', action='store_true')
    parser.add_argument('--exe-backends', '--backends', default='', help='Comma-separated EXE backends to build: pyinstaller,nuitka,cx_freeze,py2exe,pyoxidizer,pyapp,briefcase,all')
    args, extras = parser.parse_known_args(argv)
    root = Path(args.root).resolve()
    target = root / 'prompt_app.py'
    dry = bool(args.package_dry_run)
    os.environ['PROMPT_RELEASE_ROOT'] = str(root)
    if str(getattr(args, 'exe_backends', '') or '').strip():
        os.environ['PROMPT_EXE_BACKENDS'] = str(args.exe_backends).strip()
    prepare_release_log(root)
    log(f'RELEASE:BEGIN root={root} target={target} remote={args.remote_path or REMOTE_PATH} session={args.winscp_session or WINSCP_SESSION} argv={json.dumps(list(argv or []))}')
    clean_release_runtime_state(root, dry_run=dry)
    if args.push_worker:
        if not args.push_file_id:
            raise RuntimeError('--push-worker requires --push-file-id')
        return Worker(root, int(args.push_file_id), dry_run=dry, session=args.winscp_session or None, remote_path=args.remote_path or None).run()
    if args.push_process:
        return Push(root, dry_run=dry, session=args.winscp_session or None, remote_path=args.remote_path or None).run_process()
    package_mode = bool(args.package or args.installer or package_mode_requested(list(argv or []) + list(extras or [])))
    if args.force_rebuild and not args.build and not package_mode and not args.push and not args.pyinstaller and not args.nuitka and not args.installer and not args.cx_freeze and not args.py2exe and not args.pyoxidizer and not args.pyapp and not args.briefcase:
        args.build = True
        log('BUILD:IMPLIED explicit --build because --force-rebuild was supplied by itself')
    if (args.pyinstaller or args.nuitka or args.cx_freeze or args.py2exe or args.pyoxidizer or args.pyapp or args.briefcase or args.installer or args.package) and not args.build:
        warn('BUILD:BLOCKED packaging flags require --build; use `start.py --build` for EXEs or `start.py --build package` for installers')
        return 2
    selected_backends: list[str] = []
    if args.pyinstaller:
        selected_backends.append('pyinstaller')
    if args.nuitka:
        selected_backends.append('nuitka')
    if args.cx_freeze:
        selected_backends.append('cx_freeze')
    if args.py2exe:
        selected_backends.append('py2exe')
    if args.pyoxidizer:
        selected_backends.append('pyoxidizer')
    if args.pyapp:
        selected_backends.append('pyapp')
    if args.briefcase:
        selected_backends.append('briefcase')
    if selected_backends and not package_mode and not args.push:
        build_executables(root, target, dry, force=args.force_rebuild, backends=tuple(selected_backends))
        return 0
    if package_mode and not args.push:
        build_package_installers(root, dry, force=args.force_rebuild)
        return 0
    if args.push:
        log(f'PUSH:REQUEST session={args.winscp_session or WINSCP_SESSION} remote={args.remote_path or REMOTE_PATH}')
        if args.build:
            ensure_push_outfiles(root, target, dry, force=args.force_rebuild)
        else:
            log('BUILD:SKIP reason=no-build-flag push will use existing artifacts only')
        files = [] if dry else materialize_uploads(root, dry_run=dry)
        release = prepare_release_dir(root, files, dry_run=dry)
        push_files = sorted([p for p in release.iterdir() if p.is_file()], key=lambda p: p.name.lower())
        push = Push(root, dry_run=dry, session=args.winscp_session or None, remote_path=args.remote_path or None)
        push.enqueue(push_files)
        rc = push.start_separate_process()
        if rc == 0 and not dry:
            state = {p.name: md5(p) for p in push_files if p.exists()}
            File.writeText(root / 'md5s.txt', '\n'.join(f'{digest}  {name}' for name, digest in sorted(state.items())) + '\n', encoding='utf-8')
            File.writeText(root / 'last_update_check.txt', utc_now() + '\n', encoding='utf-8')
            log(f'PUSH:COMPLETE md5_state={root / "md5s.txt"}')
        return int(rc)
    # Full release build without push.
    if not args.build:
        warn('BUILD:BLOCKED full release build requires --build')
        return 2
    build_executables(root, target, dry, force=args.force_rebuild, build_py=True, build_nk=True)
    return 0


if __name__ == '__main__':
    exit_code = 1
    try:
        exit_code = int(main(sys.argv[1:]) or 0)
    except Exception as error:
        captureException(error, source='run_prompt_release.py', context='main')
        warn(f'FATAL {type(error).__name__}: {error}')
        print(traceback.format_exc(), file=sys.stderr, flush=True)
        exit_code = 1
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    finally:
        os._exit(exit_code)
