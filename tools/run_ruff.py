#!/usr/bin/env python3
from __future__ import annotations

import sys as _prompt_sys
from pathlib import Path as _PromptPath
_PROMPT_TOOL_ROOT = _PromptPath(__file__).resolve().parents[1]
if str(_PROMPT_TOOL_ROOT) not in _prompt_sys.path:
    _prompt_sys.path.insert(0, str(_PROMPT_TOOL_ROOT))

import argparse
import datetime as _dt
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
import traceback
import threading  # thread-ok

from File import File
from PhaseProcess import PhaseProcess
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
        created = datetime.datetime.now().isoformat(sep=' ', timespec='microseconds')
        source_text = str(source or Path(__file__).name)
        context_text = str(context or '')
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
                    handle.write(f'{datetime.datetime.now().isoformat(sep=" ", timespec="microseconds")} [CAPTURED-EXCEPTION-DB-FAILED] {type(db_error).__name__}: {db_error}\n')
            except Exception:  # swallow-ok: final fallback
                pass
        return row_id
    finally:
        _EXCEPTION_CAPTURE_REENTRANT = False


def hard_exit(code: int = 0) -> None:
    try:
        sys.stdout.flush(); sys.stderr.flush()
    except Exception:
        captureException(None, source='run_ruff.py', context='except@17')
        pass
    os._exit(int(code or 0))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Run real Ruff diagnostics for Prompt without launching the app.')
    parser.add_argument('--root', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--output', default='ruff.txt')
    parser.add_argument('--ruff-command', default=os.environ.get('RUFF_COMMAND', ''))
    parser.add_argument('--pythonpath', '--ruff-pythonpath', default=os.environ.get('RUFF_PYTHONPATH', sys.executable))
    parser.add_argument('--timeout', type=int, default=int(os.environ.get('RUFF_TIMEOUT', '90') or '90'))
    parser.add_argument('--install-timeout', type=int, default=int(os.environ.get('RUFF_INSTALL_TIMEOUT', '30') or '30'))
    parser.add_argument('--no-install', action='store_true', default=bool(os.environ.get('RUFF_NO_INSTALL')))
    parser.add_argument('targets', nargs='*')
    return parser.parse_args(argv)


def find_bootstrap_target(root: Path) -> Path | None:
    for name in ('prompt_app.py', 'gtp.py', 'flop.py', 'main.py', 'app.py'):
        candidate = root / name
        if candidate.exists() and candidate.name != 'start.py':
            return candidate
    return None


def command_exists(cmd: list[str], root: Path, timeout: int) -> tuple[bool, str]:
    try:
        proc = PhaseProcess.run(cmd + ['--version'], cwd=str(root), text=True, capture_output=True, timeout=timeout)
        out = (proc.stdout or proc.stderr or '').strip()
        return proc.returncode == 0, out
    except Exception as exc:
        captureException(None, source='run_ruff.py', context='except@48')
        return False, f'{type(exc).__name__}: {exc}'


def ensure_ruff(root: Path, pythonpath: str, explicit: str, install_timeout: int, no_install: bool) -> tuple[list[str] | None, list[str]]:
    attempts: list[str] = []
    if explicit:
        cmd = shlex.split(explicit)
        ok, version = command_exists(cmd, root, 20)
        attempts.append(f'explicit {explicit!r}: {version}')
        if ok:
            return cmd, attempts
    found = shutil.which('ruff')
    if found:
        cmd = [found]
        ok, version = command_exists(cmd, root, 20)
        attempts.append(f'PATH {found}: {version}')
        if ok:
            return cmd, attempts
    module_cmd = [pythonpath or sys.executable, '-m', 'ruff']
    ok, version = command_exists(module_cmd, root, 20)
    attempts.append(f'python module before install: {version}')
    if ok:
        return module_cmd, attempts
    if no_install:
        attempts.append('auto-install skipped by RUFF_NO_INSTALL/--no-install')
        return None, attempts
    install_variants = [
        [pythonpath or sys.executable, '-m', 'pip', 'install', 'ruff'],
        [pythonpath or sys.executable, '-m', 'pip', 'install', 'ruff', '--user'],
        [pythonpath or sys.executable, '-m', 'pip', 'install', 'ruff', '--break-system-packages', '--timeout', '15', '--retries', '0'],
    ]
    for install_cmd in install_variants:
        try:
            proc = PhaseProcess.run(install_cmd, cwd=str(root), text=True, capture_output=True, timeout=max(10, install_timeout))
            attempts.append('install attempt: ' + ' '.join(install_cmd))
            attempts.append(f'  rc={proc.returncode}')
            if proc.stdout.strip():
                attempts.append('  stdout=' + proc.stdout.strip()[:1500])
            if proc.stderr.strip():
                attempts.append('  stderr=' + proc.stderr.strip()[:1500])
            if proc.returncode == 0:
                found = shutil.which('ruff')
                if found:
                    cmd = [found]
                    ok, version = command_exists(cmd, root, 20)
                    attempts.append(f'PATH after install {found}: {version}')
                    if ok:
                        return cmd, attempts
                ok, version = command_exists(module_cmd, root, 20)
                attempts.append(f'python module after install: {version}')
                if ok:
                    return module_cmd, attempts
        except subprocess.TimeoutExpired:
            captureException(None, source='run_ruff.py', context='except@101')
            attempts.append('install attempt timed out: ' + ' '.join(install_cmd))
        except Exception as exc:
            captureException(None, source='run_ruff.py', context='except@103')
            attempts.append('install attempt failed: ' + ' '.join(install_cmd) + f' ({type(exc).__name__}: {exc})')
    return None, attempts


def resolve_targets(root: Path, raw_targets: list[str]) -> list[Path]:
    if raw_targets:
        candidates = [Path(item) for item in raw_targets]
    else:
        candidates = [root / 'start.py']
        target = find_bootstrap_target(root)
        if target:
            candidates.append(target)
    out: list[Path] = []
    for item in candidates:
        path = item if item.is_absolute() else root / item
        if path.exists() and path.is_file() and path.suffix == '.py' and path.resolve() not in out:
            out.append(path.resolve())
    return out


def main(argv: list[str] | None = None) -> int:  # phase-hooks-ok main delegates into Prompt lifecycle/CLI phase runner
    args = parse_args(argv)
    root = Path(args.root).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    targets = resolve_targets(root, args.targets)
    command, attempts = ensure_ruff(root, args.pythonpath, args.ruff_command, args.install_timeout, args.no_install)
    lines = [
        'ROUGH / RUFF REPORT',
        '===================',
        '',
        f'Generated at: {_dt.datetime.now().isoformat(timespec="seconds")}',
        f'Project root: {root}',
        f'Files requested: {", ".join(str(p.relative_to(root)) for p in targets) or "<none>"}',
        '',
        'Setup attempts:',
        *('  - ' + line for line in attempts),
        '',
    ]
    exit_code = 2
    if not targets:
        lines.append('ERROR: no Python files selected for Ruff.')
    elif command is None:
        lines.append('ERROR: Ruff is not installed/available, and auto-install did not produce a runnable Ruff command.')
    else:
        rel_targets = [str(p.relative_to(root)) for p in targets]
        cmd = command + ['check', *rel_targets]
        version_ok, version = command_exists(command, root, 20)
        try:
            proc = PhaseProcess.run(cmd, cwd=str(root), text=True, capture_output=True, timeout=max(20, int(args.timeout or 90)))
            exit_code = int(proc.returncode)
            diagnostic_count = 0
            for stream in (proc.stdout or '', proc.stderr or ''):
                for line in stream.splitlines():
                    if ': ' in line and any(code in line for code in (' F', ' E', ' W', ' C', ' I', ' N', ' UP', 'B', 'SIM', 'RUF')):
                        diagnostic_count += 1
            lines.extend([
                f'Ruff version: {version if version_ok else "unknown"}',
                f'Command: {" ".join(shlex.quote(part) for part in cmd)}',
                f'Exit code: {proc.returncode}',
                f'Diagnostic count: {diagnostic_count}',
                '',
                'STDOUT:',
                proc.stdout.rstrip() or '<empty>',
                '',
                'STDERR:',
                proc.stderr.rstrip() or '<empty>',
                '',
            ])
        except subprocess.TimeoutExpired:
            captureException(None, source='run_ruff.py', context='except@174')
            lines.extend([f'Command timed out after {args.timeout} seconds: {" ".join(cmd)}', ''])
            exit_code = 2
        except Exception as exc:
            captureException(None, source='run_ruff.py', context='except@177')
            lines.extend([f'Ruff execution failed: {type(exc).__name__}: {exc}', ''])
            exit_code = 2
    lines.extend([
        'NEXT STEPS:',
        '1. Fix any real Ruff diagnostics carefully.',
        '2. Re-run: python start.py --ruff',
        '3. Repeat until Ruff reports: All checks passed!',
        '',
    ])
    report = '\n'.join(lines).rstrip() + '\n'
    output.parent.mkdir(parents=True, exist_ok=True)
    File.writeText(output, report, encoding='utf-8')
    rough = root / 'rough.txt'
    try:
        if output.resolve() != rough.resolve():
            File.writeText(rough, report, encoding='utf-8')
    except Exception:
        captureException(None, source='run_ruff.py', context='except@194')
        pass
    print(report, flush=True)
    print(f'[RUFF] Report written: {output}', flush=True)
    return exit_code


if __name__ == '__main__':
    try:
        code = main(sys.argv[1:])
    except BaseException as exc:
        captureException(None, source='run_ruff.py', context='except@204')
        print(f'[RUFF] fatal: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        code = 1
    hard_exit(code)
