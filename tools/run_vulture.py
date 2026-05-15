#!/usr/bin/env python3
from __future__ import annotations

import sys as _prompt_sys
from pathlib import Path as _PromptPath
_PROMPT_TOOL_ROOT = _PromptPath(__file__).resolve().parents[1]
if str(_PROMPT_TOOL_ROOT) not in _prompt_sys.path:
    _prompt_sys.path.insert(0, str(_PROMPT_TOOL_ROOT))

import argparse
import datetime
import os
import sys
from pathlib import Path
import traceback
import threading  # thread-ok

from File import File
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
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        captureException(None, source='run_vulture.py', context='except@15')
        pass
    os._exit(int(code or 0))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Run vendored Vulture and write Prompt dead-code report.')
    parser.add_argument('--root', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--output', default='Vulture.txt')
    parser.add_argument('--min-confidence', type=int, default=60)
    parser.add_argument('targets', nargs='*')
    return parser.parse_args(argv)


def main(argv=None) -> int:  # phase-hooks-ok main delegates into Prompt lifecycle/CLI phase runner
    args = parse_args(argv)
    root = Path(args.root).resolve()
    vendor_root = root / 'vendor' / 'vulture'
    sys.path.insert(0, str(vendor_root))
    try:
        from vulture.core import Vulture
        using_fallback = False
    except Exception as exc:
        captureException(None, source='run_vulture.py', context='except@37')
        Vulture = None  # type: ignore[assignment]  # noqa: badcode reviewed detector-style finding
        using_fallback = True
        import ast
        class _FallbackItem:
            def __init__(self, filename: str, name: str, first_lineno: int, typ: str = 'symbol', confidence: int = 60):
                self.filename = filename
                self.name = name
                self.first_lineno = first_lineno
                self.typ = typ  # noqa: nonconform
                self.confidence = confidence  # noqa: nonconform
            def get_report(self) -> str:
                return f"{self.filename}:{self.first_lineno}: unused {self.typ} '{self.name}' ({self.confidence}% confidence)"
        class _FallbackVulture:
            def __init__(self):
                self.defs = []  # noqa: nonconform
                self.refs = set()  # noqa: nonconform
            def scan(self, source: str, filename: str = '<unknown>') -> None:
                tree = ast.parse(source, filename=filename)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.Name, ast.Attribute)):
                        self.refs.add(getattr(node, 'id', getattr(node, 'attr', '')))
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if not (node.name.startswith('__') and node.name.endswith('__')):
                            self.defs.append((filename, node.name, node.lineno, 'function'))
                    elif isinstance(node, ast.ClassDef):
                        self.defs.append((filename, node.name, node.lineno, 'class'))
                    elif isinstance(node, ast.Assign):
                        for target in node.targets:
                            if isinstance(target, ast.Name) and target.id.isupper():
                                self.defs.append((filename, target.id, node.lineno, 'variable'))
            def get_unused_code(self, min_confidence: int = 60):
                items = []
                for filename, name, line, typ in self.defs:
                    if name.startswith('_') or name in self.refs:
                        continue
                    items.append(_FallbackItem(filename, name, line, typ, max(60, min(100, min_confidence))))
                return items
        Vulture = _FallbackVulture  # type: ignore[assignment]  # noqa: badcode reviewed fallback assignment
        import_error_text = f'{type(exc).__name__}: {exc}'

    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    targets = [Path(value) for value in args.targets]
    if not targets:
        targets = [root / 'start.py', root / 'prompt_app.py']
    resolved_targets: list[Path] = []

    def append_target(path: Path) -> None:
        try:
            resolved = path.resolve()
        except Exception:
            captureException(None, source='run_vulture.py', context='except@89')
            return
        if resolved not in resolved_targets:
            resolved_targets.append(resolved)

    for target in targets:
        candidate = target if target.is_absolute() else root / target
        if candidate.exists() and candidate.is_file() and candidate.suffix.lower() == '.py':
            append_target(candidate)
        elif candidate.exists() and candidate.is_dir():
            for py_file in sorted(candidate.rglob('*.py')):
                parts = {part.lower() for part in py_file.parts}
                if '__pycache__' in parts or '.venv' in parts or 'venv' in parts:
                    continue
                append_target(py_file)

    lines = [
        'Prompt vendored Vulture report',
        f'Generated: {datetime.datetime.now(datetime.timezone.utc).isoformat()}',
        f'Vendored Vulture root: {vendor_root}',
        'Engine: ' + ('fallback AST scanner (vendored Vulture import unavailable: ' + import_error_text + ')' if using_fallback else 'vendored Vulture'),
        f'Min confidence: {max(0, min(100, int(args.min_confidence or 60)))}',
        'Targets: ' + (', '.join(str(path.relative_to(root)) if str(path).startswith(str(root)) else str(path) for path in resolved_targets) if resolved_targets else '(none)'),
        '',
    ]

    if not resolved_targets:
        lines.append('ERROR: no Python target files found.')
        output.parent.mkdir(parents=True, exist_ok=True)
        File.writeText(output, '\n'.join(lines).rstrip() + '\n', encoding='utf-8')
        print(f'[VULTURE] no targets: {output}', file=sys.stderr, flush=True)
        return 2

    items = []
    confidence = max(0, min(100, int(args.min_confidence or 60)))
    # Vulture does not execute imports or discover the full live import graph for
    # us.  The launcher supplies start.py first and then the bootstrapped app file;
    # directories passed on the CLI are expanded here so every Python file we care
    # about is explicitly scanned.  Use one visitor for all files so cross-file
    # references count before findings are reported.
    visitor = Vulture()
    for path in resolved_targets:
        source = File.readText(path, encoding='utf-8', errors='replace')
        display_name = str(path.relative_to(root)) if str(path).startswith(str(root)) else str(path)
        visitor.scan(source, filename=display_name)
    items.extend(visitor.get_unused_code(min_confidence=confidence))
    items.sort(key=lambda item: (str(item.filename).lower(), int(item.first_lineno or 0), str(item.name).lower()))
    if items:
        lines.extend(item.get_report() for item in items)
    else:
        lines.append('No unused code found by Vulture at the configured confidence threshold.')
    output.parent.mkdir(parents=True, exist_ok=True)
    File.writeText(output, '\n'.join(lines).rstrip() + '\n', encoding='utf-8')
    print(f'[VULTURE] Report written: {output}', flush=True)
    if items:
        for item in items:
            print(item.get_report(), flush=True)
    else:
        print('No unused code found by Vulture at the configured confidence threshold.', flush=True)
    return 0


if __name__ == '__main__':
    try:
        result = main(sys.argv[1:])
    except BaseException as exc:
        captureException(None, source='run_vulture.py', context='except@154')
        print(f'[VULTURE] fatal: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        result = 1
    hard_exit(result)
