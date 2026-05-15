#!/usr/bin/env python3
"""
check_startpy_debugger_compliance.py

Static analysis tool that verifies a PyEncoder child process implementation
correctly implements the start.py debugger protocol.

Analyzes Python source files using AST and text search to detect compliance
issues and common bugs.

Usage:
    python check_startpy_debugger_compliance.py [path/to/pyencoder.py] [--classes-dir path/to/classes]

Exit codes:
    0 - All checks pass
    1 - One or more FAIL results
    2 - Only WARNings (no FAILs)
"""

import ast
import os
import sys
import re
import argparse
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# ANSI color helpers
# ---------------------------------------------------------------------------

def _supports_color() -> bool:
    """Return True if the terminal supports ANSI color codes."""
    if os.environ.get('NO_COLOR'):
        return False
    if sys.platform == 'win32':
        # Windows 10 build 14393+ supports VT sequences; enable them.
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            return True
        except Exception:
            return False
    return hasattr(sys.stdout, 'isatty') and sys.stdout.isatty()

USE_COLOR = _supports_color()

def green(s: str) -> str:
    return f'\033[92m{s}\033[0m' if USE_COLOR else s

def yellow(s: str) -> str:
    return f'\033[93m{s}\033[0m' if USE_COLOR else s

def red(s: str) -> str:
    return f'\033[91m{s}\033[0m' if USE_COLOR else s

def bold(s: str) -> str:
    return f'\033[1m{s}\033[0m' if USE_COLOR else s

def cyan(s: str) -> str:
    return f'\033[96m{s}\033[0m' if USE_COLOR else s

# ---------------------------------------------------------------------------
# Result data structures
# ---------------------------------------------------------------------------

PASS = 'PASS'
WARN = 'WARN'
FAIL = 'FAIL'

@dataclass
class Issue:
    level: str          # WARN or FAIL
    message: str
    file_ref: Optional[str] = None   # "filename.py:42" style reference
    snippet: Optional[str] = None    # short code excerpt

@dataclass
class CheckResult:
    name: str
    status: str = PASS              # PASS / WARN / FAIL
    issues: list = field(default_factory=list)
    notes: list = field(default_factory=list)   # informational notes (no status impact)

    def add_fail(self, message: str, file_ref: str = None, snippet: str = None):
        self.issues.append(Issue(FAIL, message, file_ref, snippet))
        self.status = FAIL

    def add_warn(self, message: str, file_ref: str = None, snippet: str = None):
        self.issues.append(Issue(WARN, message, file_ref, snippet))
        if self.status == PASS:
            self.status = WARN

    def add_note(self, message: str):
        self.notes.append(message)

# ---------------------------------------------------------------------------
# File loader / AST cache
# ---------------------------------------------------------------------------

class SourceFile:
    """Holds raw text, lines, and parsed AST for a single Python source file."""

    def __init__(self, path: str):
        self.path = path
        self.name = os.path.basename(path)
        self.lines: list[str] = []
        self.source: str = ''
        self.tree: Optional[ast.Module] = None
        self.parse_error: Optional[str] = None
        self._load()

    def _load(self):
        try:
            with open(self.path, 'r', encoding='utf-8', errors='replace') as fh:
                self.source = fh.read()
            self.lines = self.source.splitlines()
            try:
                self.tree = ast.parse(self.source, filename=self.path)
            except SyntaxError as exc:
                self.parse_error = str(exc)
        except OSError as exc:
            self.parse_error = f'Cannot read file: {exc}'

    def ref(self, lineno: int) -> str:
        """Return a 'file.py:lineno' reference string."""
        return f'{self.name}:{lineno}'

    def line_text(self, lineno: int) -> str:
        """Return the source text of the given 1-based line number."""
        if 1 <= lineno <= len(self.lines):
            return self.lines[lineno - 1].strip()
        return ''

    # --- Convenience search helpers ----------------------------------------

    def grep(self, pattern: str, flags: int = 0) -> list[tuple[int, str]]:
        """
        Return list of (lineno, line_text) for lines matching the regex pattern.
        lineno is 1-based.
        """
        rx = re.compile(pattern, flags)
        results = []
        for i, line in enumerate(self.lines, 1):
            if rx.search(line):
                results.append((i, line.strip()))
        return results

    def contains(self, pattern: str, flags: int = 0) -> bool:
        """Return True if source contains at least one match for pattern."""
        return bool(re.search(pattern, self.source, flags))

    def first_match(self, pattern: str, flags: int = 0) -> Optional[tuple[int, str]]:
        """Return (lineno, text) of the first matching line, or None."""
        hits = self.grep(pattern, flags)
        return hits[0] if hits else None

    # --- AST helpers --------------------------------------------------------

    def all_nodes(self) -> list[ast.AST]:
        if self.tree is None:
            return []
        return list(ast.walk(self.tree))

    def string_constants(self) -> list[tuple[int, str]]:
        """Return all string literal values with their line numbers."""
        results = []
        for node in self.all_nodes():
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                results.append((node.lineno, node.value))
        return results

    def function_names(self) -> list[str]:
        if self.tree is None:
            return []
        return [node.name for node in ast.walk(self.tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]

    def call_names(self) -> list[tuple[int, str]]:
        """
        Return (lineno, dotted_name) for every Call node whose func is a
        Name or Attribute chain.
        """
        results = []
        for node in self.all_nodes():
            if isinstance(node, ast.Call):
                name = _dotted_name(node.func)
                if name:
                    results.append((getattr(node, 'lineno', 0), name))
        return results


def _dotted_name(node) -> str:
    """Recursively build a dotted name string from an AST Attribute/Name node."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f'{parent}.{node.attr}' if parent else node.attr
    return ''


# ---------------------------------------------------------------------------
# Loader helpers
# ---------------------------------------------------------------------------

def load_file(path: str) -> Optional[SourceFile]:
    """Load a SourceFile; return None if the path does not exist."""
    if not os.path.isfile(path):
        return None
    return SourceFile(path)


def load_classes_dir(classes_dir: str) -> list[SourceFile]:
    """
    Walk classes_dir and return SourceFile objects for every .py file whose
    name contains 'DebuggerClient' or 'debugger' (case-insensitive).
    Also always includes DebuggerClient.py if present.
    """
    files: list[SourceFile] = []
    if not os.path.isdir(classes_dir):
        return files
    for entry in os.scandir(classes_dir):
        if not entry.name.endswith('.py'):
            continue
        lower = entry.name.lower()
        if 'debugger' in lower or 'debuggerclient' in lower:
            sf = load_file(entry.path)
            if sf:
                files.append(sf)
    return files


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def check_debugger_query_surfaces(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 1: --debugger-query-surfaces flag support.

    The child must:
    - Define DEBUGGER_SURFACES (or reference '--debugger-query-surfaces')
    - Check sys.argv for '--debugger-query-surfaces'
    - Print and exit(0) when the flag is present
    - Include all 6 required surface names in DEBUGGER_SURFACES
    """
    r = CheckResult('CHECK 1: --debugger-query-surfaces')
    REQUIRED_SURFACES = {
        'heartbeat',
        'poll',
        'vardump',
        'debugger-exec-command',
        'debugger-cron-command',
        'accepts-proxy',
    }

    found_surfaces_def = False
    found_argv_check = False
    found_print_exit = False
    declared_surfaces: set[str] = set()
    surfaces_ref: Optional[str] = None

    for sf in sources:
        if sf.parse_error:
            continue

        # Look for DEBUGGER_SURFACES assignment
        for node in ast.walk(sf.tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    tname = _dotted_name(target)
                    if 'DEBUGGER_SURFACES' in tname:
                        found_surfaces_def = True
                        surfaces_ref = sf.ref(node.lineno)
                        # Collect tuple/list string elements
                        val = node.value
                        elts = []
                        if isinstance(val, (ast.Tuple, ast.List)):
                            elts = val.elts
                        for elt in elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                declared_surfaces.add(elt.value)

        # Check sys.argv for '--debugger-query-surfaces'
        if sf.contains(r"'--debugger-query-surfaces'|\"--debugger-query-surfaces\""):
            found_argv_check = True
            hits = sf.grep(r'--debugger-query-surfaces')
            for lineno, text in hits:
                if 'sys.argv' in text or 'argv' in text:
                    found_argv_check = True

        # Check for print + exit(0) in proximity to the flag check
        # Use a looser grep: any exit(0) near the flag region
        if sf.contains(r'exit\s*\(\s*0\s*\)') and sf.contains(r'--debugger-query-surfaces'):
            found_print_exit = True

    if not found_surfaces_def:
        r.add_fail("DEBUGGER_SURFACES tuple not defined (and '--debugger-query-surfaces' not referenced)")
    else:
        r.add_note(f'DEBUGGER_SURFACES defined at {surfaces_ref}')
        missing = REQUIRED_SURFACES - declared_surfaces
        extra = declared_surfaces - REQUIRED_SURFACES
        if missing:
            r.add_fail(
                f'DEBUGGER_SURFACES is missing required surface(s): {sorted(missing)}',
                file_ref=surfaces_ref
            )
        if extra:
            r.add_warn(f'DEBUGGER_SURFACES has unrecognized surface(s): {sorted(extra)}', file_ref=surfaces_ref)

    if not found_argv_check:
        r.add_fail("No sys.argv check found for '--debugger-query-surfaces'")

    if not found_print_exit:
        r.add_fail("No print+exit(0) found for '--debugger-query-surfaces' handling")

    return r


def check_env_vars(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 2: Correct environment variable names (TRIO_ prefix, not PYENCODER_).

    BUG pattern: using PYENCODER_DEBUGGER_ENABLED / PYENCODER_DEBUGGER_PORT etc.
    Correct: TRIO_DEBUGGER_ENABLED, TRIO_DEBUGGER_PORT, TRIO_DEBUGGER_TOKEN, TRIO_DEBUGGER_HOST
    """
    r = CheckResult('CHECK 2: Environment variable reading (TRIO_ prefix)')

    REQUIRED_VARS = [
        'TRIO_DEBUGGER_ENABLED',
        'TRIO_DEBUGGER_PORT',
        'TRIO_DEBUGGER_TOKEN',
        'TRIO_DEBUGGER_HOST',
    ]
    WRONG_PREFIX_VARS = [
        'PYENCODER_DEBUGGER_ENABLED',
        'PYENCODER_DEBUGGER_PORT',
        'PYENCODER_DEBUGGER_TOKEN',
        'PYENCODER_DEBUGGER_HOST',
    ]

    found_correct: set[str] = set()
    found_wrong: dict[str, tuple[str, int]] = {}   # varname -> (file_ref, lineno)

    for sf in sources:
        for var in REQUIRED_VARS:
            if sf.contains(re.escape(var)):
                found_correct.add(var)

        for var in WRONG_PREFIX_VARS:
            hits = sf.grep(re.escape(var))
            if hits:
                lineno, text = hits[0]
                found_wrong[var] = (sf.ref(lineno), text)

    # Report wrong-prefix bugs first (these are the known bugs)
    for var, (ref, snippet) in found_wrong.items():
        # Only flag as FAIL if the correct variant is NOT also present,
        # otherwise flag as WARN (transitional code).
        correct_variant = var.replace('PYENCODER_', 'TRIO_')
        if correct_variant not in found_correct:
            r.add_fail(
                f'Uses wrong env var {var!r} instead of {correct_variant!r}',
                file_ref=ref,
                snippet=snippet,
            )
        else:
            r.add_warn(
                f'Both {var!r} (wrong) and {correct_variant!r} (correct) found — remove the PYENCODER_ variant',
                file_ref=ref,
            )

    # Report missing correct vars (only if no wrong-prefix substitute was found)
    for var in REQUIRED_VARS:
        wrong = var.replace('TRIO_', 'PYENCODER_')
        if var not in found_correct and wrong not in found_wrong:
            r.add_fail(f'Env var {var!r} is never read')

    return r


def check_heartbeat_source(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 3: Heartbeat writes must use source='pyencoder.py'.

    BUG: source='main.py' or source='trio.py'.
    start.py looks up heartbeats via primaryChildSourceName() = 'pyencoder.py'.
    """
    r = CheckResult("CHECK 3: Heartbeat source='pyencoder.py'")

    CORRECT_SOURCE = 'pyencoder.py'
    WRONG_SOURCES = {'main.py', 'trio.py'}

    found_correct = False
    found_wrong: list[tuple[str, str]] = []   # (file_ref, bad_value)

    for sf in sources:
        # AST: look for keyword argument source=<string> in any call
        for node in ast.walk(sf.tree) if sf.tree else []:
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == 'source' and isinstance(kw.value, ast.Constant):
                        val = kw.value.value
                        ref = sf.ref(getattr(kw.value, 'lineno', 0))
                        if val == CORRECT_SOURCE:
                            found_correct = True
                        elif isinstance(val, str) and (val in WRONG_SOURCES or val.endswith('.py')):
                            # Any .py source string that isn't correct is suspicious
                            found_wrong.append((ref, val))

        # Also text-grep for explicit string patterns in case AST misses f-strings
        for lineno, text in sf.grep(r"source\s*=\s*['\"]"):
            match = re.search(r"source\s*=\s*['\"]([^'\"]+)['\"]", text)
            if match:
                val = match.group(1)
                ref = sf.ref(lineno)
                if val == CORRECT_SOURCE:
                    found_correct = True
                elif val.endswith('.py') and val != CORRECT_SOURCE:
                    # Avoid duplicate reporting with AST pass
                    entry = (ref, val)
                    if entry not in found_wrong:
                        found_wrong.append(entry)

    for ref, val in found_wrong:
        r.add_fail(
            f"Heartbeat uses source={val!r} — should be source='pyencoder.py'",
            file_ref=ref,
            snippet=f"source='{val}'",
        )

    if not found_correct and not found_wrong:
        r.add_warn("No heartbeat write_heartbeat(source=...) call found — cannot verify")
    elif not found_correct and found_wrong:
        # Already reported as FAIL above; no additional note needed.
        pass

    return r


def check_heartbeat_loop(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 4: Periodic heartbeat sending.

    Expects:
    - A loop (while True, asyncio loop, threading timer) that sends heartbeats
    - Interval <= 30 seconds
    - Writes to heartbeat DB table
    """
    r = CheckResult('CHECK 4: Heartbeat loop (periodic, <= 30s)')

    found_loop = False
    found_sleep = False
    found_db_write = False
    interval_ok = True
    interval_refs: list[tuple[str, int]] = []   # (file_ref, value)

    for sf in sources:
        # Detect any loop-like construct near heartbeat
        if sf.contains(r'while\s+True') or sf.contains(r'asyncio\.sleep') or \
           sf.contains(r'threading\.Timer') or sf.contains(r'LoopingCall') or \
           sf.contains(r'schedule\b'):
            found_loop = True

        # Detect sleep calls with numeric argument
        for node in ast.walk(sf.tree) if sf.tree else []:
            if isinstance(node, ast.Call):
                name = _dotted_name(node.func)
                if name in ('time.sleep', 'asyncio.sleep', 'sleep'):
                    if node.args and isinstance(node.args[0], ast.Constant):
                        val = node.args[0].value
                        if isinstance(val, (int, float)):
                            found_sleep = True
                            ref = sf.ref(getattr(node, 'lineno', 0))
                            interval_refs.append((ref, int(val)))
                            if val > 30:
                                interval_ok = False
                                r.add_fail(
                                    f'Sleep interval {val}s exceeds 30s maximum for heartbeat loop',
                                    file_ref=ref,
                                    snippet=f'{name}({val})',
                                )

        # Detect DB writes for heartbeat table
        if sf.contains(r'write_heartbeat|heartbeat.*insert|INSERT.*heartbeat', re.IGNORECASE):
            found_db_write = True

    if not found_loop:
        r.add_fail('No periodic loop found for heartbeat sending (while True / asyncio.sleep / threading.Timer)')
    elif not found_sleep and not sf_has_timer(sources):
        r.add_warn('Loop detected but no explicit sleep interval found — verify interval <= 30s manually')

    if not found_db_write:
        r.add_fail('No heartbeat DB write call detected (write_heartbeat / INSERT INTO heartbeat)')

    if interval_ok and interval_refs:
        r.add_note(f'Sleep intervals found: {interval_refs}')

    return r


def sf_has_timer(sources: list[SourceFile]) -> bool:
    """Return True if any source uses a Timer-based interval mechanism."""
    for sf in sources:
        if sf.contains(r'threading\.Timer|LoopingCall|schedule\.every'):
            return True
    return False


def check_exec_dispatch(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 5: debugger-exec-command dispatch.

    Must:
    - Poll for 'debugger-exec-request' rows
    - Write result rows with event_kind='debugger-exec-result'
    - Write reason='DEBUGGER-EXEC:{row_id}'
    - Mark processed=1 after handling
    """
    r = CheckResult('CHECK 5: exec command dispatch')

    patterns = {
        'polls_exec_request': r'debugger-exec-request|debugger_exec_request',
        'writes_exec_result': r'debugger-exec-result|debugger_exec_result',
        'writes_reason_prefix': r'DEBUGGER-EXEC:',
        'marks_processed': r'processed\s*=\s*1',
    }

    for sf in sources:
        for key, pattern in list(patterns.items()):
            if sf.contains(pattern, re.IGNORECASE):
                del patterns[key]

        if not patterns:
            break

    for key, pattern in patterns.items():
        label = key.replace('_', ' ')
        r.add_fail(f"exec dispatch: '{label}' not found (pattern: {pattern})")

    return r


def check_cron_dispatch(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 6: debugger-cron-command dispatch.

    Must:
    - Poll for 'debugger-cron-request' rows
    - Spawn a repeating task
    - Write acknowledgment rows
    """
    r = CheckResult('CHECK 6: cron command dispatch')

    patterns = {
        'polls_cron_request': r'debugger-cron-request|debugger_cron_request',
        'spawns_repeating_task': r'threading\.Timer|LoopingCall|asyncio\.create_task|Thread\(|schedule\b',
        'writes_ack': r'debugger-cron-ack|cron.*ack|ack.*cron|debugger_cron_ack',
    }

    for sf in sources:
        for key, pattern in list(patterns.items()):
            if sf.contains(pattern, re.IGNORECASE):
                del patterns[key]

        if not patterns:
            break

    for key, pattern in patterns.items():
        label = key.replace('_', ' ')
        r.add_fail(f"cron dispatch: '{label}' not found (pattern: {pattern})")

    return r


def check_exception_hooks(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 7: sys.excepthook and threading.excepthook replacement/wrapping.

    Must write to 'exceptions' DB table.
    """
    r = CheckResult('CHECK 7: Exception hooks')

    found_sys_hook = False
    found_threading_hook = False
    found_db_write = False

    for sf in sources:
        if sf.contains(r'sys\.excepthook\s*='):
            found_sys_hook = True
        if sf.contains(r'threading\.excepthook\s*='):
            found_threading_hook = True
        if sf.contains(r"'exceptions'|\"exceptions\"|exceptions.*table|INSERT.*exceptions", re.IGNORECASE):
            found_db_write = True

    if not found_sys_hook:
        r.add_fail('sys.excepthook is never replaced/wrapped')
    if not found_threading_hook:
        r.add_fail('threading.excepthook is never replaced/wrapped')
    if not found_db_write:
        r.add_fail("Exception handlers do not appear to write to the 'exceptions' DB table")

    return r


def check_fault_recording(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 8: faulthandler.enable() called early (within first 100 lines)
    with a module-level file handle variable.
    """
    r = CheckResult('CHECK 8: faulthandler.enable() (early, module-level handle)')

    found_enable = False
    early_enough = False
    module_level_handle = False
    enable_ref: Optional[str] = None

    for sf in sources:
        hits = sf.grep(r'faulthandler\.enable\s*\(')
        if not hits:
            continue

        found_enable = True
        lineno, text = hits[0]
        enable_ref = sf.ref(lineno)

        if lineno <= 100:
            early_enough = True
        else:
            r.add_fail(
                f'faulthandler.enable() called at line {lineno} — should be within first 100 lines',
                file_ref=enable_ref,
                snippet=text,
            )

        # Heuristic: look for a module-level variable assignment that opens a file
        # and is referenced in the faulthandler.enable call.
        # We look for top-level assignments of open(...) near the call.
        if sf.tree:
            for node in ast.walk(sf.tree):
                if isinstance(node, ast.Assign):
                    # Top-level: col_offset == 0
                    if getattr(node, 'col_offset', -1) == 0:
                        # Check if value is a Call to open()
                        if isinstance(node.value, ast.Call):
                            name = _dotted_name(node.value.func)
                            if name == 'open':
                                module_level_handle = True
                                break
                        # Also accept NamedExpr or attribute assignments to self
                        tname = _dotted_name(target) if (target := node.targets[0] if node.targets else None) else ''
                        # module-level variables that look like file handles
                        if any(kw in tname.lower() for kw in ('fault', 'handler', 'log', 'fh', 'file')):
                            module_level_handle = True
                            break

        if not module_level_handle:
            r.add_warn(
                'Cannot confirm a module-level file handle for faulthandler.enable() — '
                'ensure the file handle is not a local variable (GC would close it)',
                file_ref=enable_ref,
            )

        break   # Only check first occurrence

    if not found_enable:
        r.add_fail('faulthandler.enable() is never called')
    elif not early_enough:
        pass  # Already reported above

    return r


def check_relay_connection(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 9: Relay connection to TRIO_DEBUGGER_HOST:TRIO_DEBUGGER_PORT.

    Must:
    - Connect to host:port
    - Send 'attach' message with pid and control_port
    - Include TRIO_DEBUGGER_TOKEN in relay messages
    """
    r = CheckResult('CHECK 9: Relay connection')

    patterns = {
        'connects_to_relay': r'connect\s*\(|socket\.connect|asyncio.*connect|websockets.*connect',
        'sends_attach': r"'attach'|\"attach\"",
        'includes_pid': r'\bpid\b|os\.getpid',
        'includes_control_port': r'control_port',
        'includes_token': r'TRIO_DEBUGGER_TOKEN|debugger.*token|token.*debugger',
    }

    for sf in sources:
        for key, pattern in list(patterns.items()):
            if sf.contains(pattern, re.IGNORECASE):
                del patterns[key]

        if not patterns:
            break

    for key, pattern in patterns.items():
        label = key.replace('_', ' ')
        r.add_fail(f"relay connection: '{label}' not found (pattern: {pattern})")

    return r


def check_control_tcp_server(sources: list[SourceFile]) -> CheckResult:
    """
    CHECK 10: Control TCP server on a random port handling required commands.

    Must handle: heartbeat, poll, vardump/vars, accepts-proxy/surfaces, close/quit
    """
    r = CheckResult('CHECK 10: Control TCP server')

    # Check for TCP server setup
    server_patterns = [
        r'socket\.socket|asyncio\.start_server|socketserver|TCPServer|StreamServer',
        r'bind\s*\(|listen\s*\(',
        r'random.*port|port\s*=\s*0|getsockname',
    ]

    command_patterns = {
        'heartbeat command': r"'heartbeat'|\"heartbeat\"",
        'poll command': r"'poll'|\"poll\"",
        'vardump/vars command': r"'vardump'|\"vardump\"|'vars'|\"vars\"",
        'accepts-proxy/surfaces command': r"'accepts-proxy'|\"accepts-proxy\"|'surfaces'|\"surfaces\"",
        'close/quit command': r"'close'|\"close\"|'quit'|\"quit\"",
    }

    found_server = False

    for sf in sources:
        for pat in server_patterns:
            if sf.contains(pat, re.IGNORECASE):
                found_server = True
                break

        for key, pattern in list(command_patterns.items()):
            if sf.contains(pattern):
                del command_patterns[key]

        if not command_patterns and found_server:
            break

    if not found_server:
        r.add_fail('No TCP server setup found (socket.socket / asyncio.start_server / TCPServer)')

    for key in command_patterns:
        r.add_fail(f"Control server does not appear to handle {key}")

    return r


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def run_all_checks(main_file: Optional[SourceFile], class_files: list[SourceFile]) -> list[CheckResult]:
    """Run all 10 checks and return the list of CheckResult objects."""

    # Build the combined source list: main file + all class files
    all_sources: list[SourceFile] = []
    if main_file:
        all_sources.append(main_file)
    all_sources.extend(class_files)

    # Gracefully handle case where no sources could be loaded
    parseable = [sf for sf in all_sources if sf.tree is not None]

    results = [
        check_debugger_query_surfaces(parseable or all_sources),
        check_env_vars(parseable or all_sources),
        check_heartbeat_source(parseable or all_sources),
        check_heartbeat_loop(parseable or all_sources),
        check_exec_dispatch(parseable or all_sources),
        check_cron_dispatch(parseable or all_sources),
        check_exception_hooks(parseable or all_sources),
        check_fault_recording(parseable or all_sources),
        check_relay_connection(parseable or all_sources),
        check_control_tcp_server(parseable or all_sources),
    ]

    return results


# ---------------------------------------------------------------------------
# Output / reporting
# ---------------------------------------------------------------------------

def _status_label(status: str) -> str:
    if status == PASS:
        return green(f'[ {PASS} ]')
    if status == WARN:
        return yellow(f'[ {WARN} ]')
    return red(f'[ {FAIL} ]')


def _issue_prefix(level: str) -> str:
    if level == WARN:
        return yellow('  WARN ')
    return red('  FAIL ')


def print_report(results: list[CheckResult], file_list: list[str]):
    """Print a formatted compliance report to stdout."""
    print()
    print(bold('=' * 70))
    print(bold('  start.py Debugger Protocol Compliance Report'))
    print(bold('=' * 70))
    print()

    if file_list:
        print(cyan('  Files analysed:'))
        for f in file_list:
            print(f'    {f}')
        print()

    total_pass = sum(1 for r in results if r.status == PASS)
    total_warn = sum(1 for r in results if r.status == WARN)
    total_fail = sum(1 for r in results if r.status == FAIL)

    for r in results:
        print(f'  {_status_label(r.status)}  {bold(r.name)}')

        for note in r.notes:
            print(f'         {cyan("note")} {note}')

        for issue in r.issues:
            prefix = _issue_prefix(issue.level)
            msg = issue.message
            if issue.file_ref:
                msg += f'  [{cyan(issue.file_ref)}]'
            print(f'{prefix} {msg}')
            if issue.snippet:
                print(f'         {issue.snippet}')

        print()

    print(bold('-' * 70))
    print(
        f'  Results: '
        f'{green(str(total_pass) + " PASS")}  '
        f'{yellow(str(total_warn) + " WARN")}  '
        f'{red(str(total_fail) + " FAIL")}'
    )
    print(bold('=' * 70))
    print()


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description='Static analysis — verify PyEncoder child implements the start.py debugger protocol.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        'child_file',
        nargs='?',
        default=r'C:\PyEncoder\pyencoder.py',
        help='Path to the child Python file to analyse (default: C:\\PyEncoder\\pyencoder.py)',
    )
    parser.add_argument(
        '--classes-dir',
        default=r'C:\PyEncoder\classes',
        help='Path to the classes/ directory (default: C:\\PyEncoder\\classes)',
    )
    args = parser.parse_args()

    # --- Load main file -------------------------------------------------------
    main_sf = load_file(args.child_file)
    analysed_files: list[str] = []

    if main_sf is None:
        print(yellow(f'WARNING: Main file not found: {args.child_file}'))
        print(yellow('         Continuing with class files only.'))
    else:
        if main_sf.parse_error:
            print(red(f'ERROR parsing {args.child_file}: {main_sf.parse_error}'))
        analysed_files.append(args.child_file)

    # --- Load classes dir -----------------------------------------------------
    class_files = load_classes_dir(args.classes_dir)
    if not class_files:
        print(yellow(f'WARNING: No debugger-related class files found in {args.classes_dir}'))
    for sf in class_files:
        analysed_files.append(sf.path)
        if sf.parse_error:
            print(red(f'ERROR parsing {sf.path}: {sf.parse_error}'))

    # --- Always try to include DebuggerClient.py directly --------------------
    dc_path = os.path.join(args.classes_dir, 'DebuggerClient.py')
    dc_paths_already = {sf.path for sf in class_files}
    if os.path.isfile(dc_path) and dc_path not in dc_paths_already:
        dc_sf = load_file(dc_path)
        if dc_sf:
            class_files.append(dc_sf)
            analysed_files.append(dc_path)

    if not main_sf and not class_files:
        print(red('FATAL: No source files could be loaded. Aborting.'))
        sys.exit(1)

    # --- Run checks -----------------------------------------------------------
    results = run_all_checks(main_sf, class_files)

    # --- Print report ---------------------------------------------------------
    print_report(results, analysed_files)

    # --- Exit code ------------------------------------------------------------
    if any(r.status == FAIL for r in results):
        sys.exit(1)
    if any(r.status == WARN for r in results):
        sys.exit(2)
    sys.exit(0)


if __name__ == '__main__':
    main()
