#!/usr/bin/env python3
"""
Comport detector: FlatLine / CutiePy / TrioDesktop architecture-contract audit.

This detector is intentionally louder than a normal linter. It is designed for
LLM/manual review, not automatic search-and-replace. A finding means: "stop and
check this against the handbook before claiming the app is healthy." The verbose
messages cite vendor/claude/handbook.txt line ranges so a codebot can open the
local handbook and apply the rule.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import (  # noqa: E402
    Detector,
    Finding,
    build_parent_map,
    discover_project_root,
    dotted_name,
    enclosing_class_name,
    enclosing_function_name,
    has_ok_marker,
    iter_py,
    sample_line,
)
from vendor.claude.detector_runtime import tracedReadText, tracedWriteText  # noqa: E402

OK_MARKERS = frozenset({
    'comport-ok',
    'noqa: comport',
    'noqa: nonconform',
    'handbook-ok',
    'thread-ok',
    'file-io-ok',
    'raw-sql-ok',
    'swallow-ok',
    'lifecycle-bypass-ok',
    'phase-ownership-ok',
})

HANDBOOK = 'vendor/claude/handbook.txt'


@dataclass(frozen=True)
class RuleDoc:
    title: str
    cite: str
    why: str
    fix: str
    sample: str = ''

    def guidance(self) -> str:
        bits = [
            f'Handbook citation: {HANDBOOK}{self.cite} — {self.title}.',
            f'Why this matters: {self.why}',
            f'How to fix it: {self.fix}',
        ]
        if self.sample:
            bits.append(f'Safe pattern: {self.sample}')
        return ' '.join(bits)


RULES: dict[str, RuleDoc] = {
    'CORE_EVIDENCE': RuleDoc(
        'survive launch, surface failure, preserve CWV, never hide evidence',
        '#L11035-L11036',
        'FlatLine is supposed to keep enough evidence alive after failure for the next codebot to diagnose it.',
        'Capture stdout/stderr, record exceptions, print explicit SUCCESS!/FAILED!, and never replace a real error with silence.',
    ),
    'CANONICAL_REPO_SHAPE': RuleDoc(
        'canonical repo and auto-deploy shape',
        '#L11104-L11117; #L11658-L11678',
        'The user auto-deploys by extracting over the project root and running start.py. Wrapper folders or missing root files break that flow.',
        'Keep start.py and the app entry point at archive/project root; detectors and handbook belong under vendor/claude or vendor/cloud.',
    ),
    'START_SINGLE_FILE': RuleDoc(
        'start.py must be copyable and should not need helper creep',
        '#L11127-L11152',
        'The launcher is the rescue/debugger process. If it depends on helper modules that are missing or stale, it can die before reporting the failure.',
        'Inline or guard critical RuntimeLog/font/process/status rescue paths in start.py. If a helper remains, it must be optional and loudly warned.',
    ),
    'AST_FIRST': RuleDoc(
        'AST-first workflow',
        '#L11171-L11198',
        'Blind edits to large Python launchers cause regressions. AST validates syntax and exposes classes/functions before surgery.',
        'Run ast.parse inventory before edits and py_compile after edits; include counts in the handoff report.',
    ),
    'MERGE_DIFF_WORKFLOW': RuleDoc(
        'proper merge/diff workflow',
        '#L11209-L11226',
        'Branch transplant work must be reviewed hunk-by-hunk. Blind copy can import another app’s wrong child target or stale launcher behavior.',
        'Stage one CWV, diff incoming against it, apply only useful hunks, diff again, then validate and zip from the CWV only.',
    ),
    'PHASE_VERIFY_SUCCESS': RuleDoc(
        'Phase.verifySuccess contract',
        '#L11094-L11095; #L11265-L11283',
        'A phase callback returning does not prove the phase succeeded. Missing verifySuccess lets broken startup paths look green.',
        'Every startup/risky phase should provide verifySuccess or a documented suppression, and the lifecycle must mark FAILED! when verification fails.',
        "StartPhase(key='font-install', callback=installFont, verifySuccess=verifyFontInstallPhase)",
    ),
    'THREADZERO_PROCESS': RuleDoc(
        'ThreadZero and process-backed risky work',
        '#L11289-L11318; #L11419-L11427',
        'Hidden threads share process memory with the debugger and can poison or hang the parent that is supposed to survive.',
        'Use StartProcess/Process phases with PID, TTL, callbacks, stdout/stderr capture, fault recording, and cleanup.',
        "StartProcess([sys.executable, 'start.py', '--dependency-worker'], ttlSeconds=300)",
    ),
    'PID_TASKKILL': RuleDoc(
        'managed PID registry and safe taskkill',
        '#L11315-L11328',
        'Killing random python.exe can kill the live launcher or unrelated work. The app must kill only owned process trees.',
        'Persist logs/start_pids.json with pid, command, cwd, phase, TTL, exit status, and kill only registered/project-root children.',
    ),
    'DEAD_WINDOW': RuleDoc(
        'dead-window detection and WindowPolicy',
        '#L11330-L11345',
        'A process can be alive while showing the wrong dead console window. GUI health needs real window policy checks.',
        'Route launches through one path, declare WindowPolicy, use CREATE_NO_WINDOW for helpers, and inspect visible windows/class/title/PID/command line.',
    ),
    'DEBUGGER_SURFACES': RuleDoc(
        'child debugger surfaces and captured stderr/stdout',
        '#L11347-L11360',
        'A child crash with no stderr/logs is a launcher bug. The parent needs queryable health surfaces.',
        'Expose heartbeat, status, crash lines, exceptions, process records, API traces, shell results, AST route, and kill/restart routes.',
    ),
    'STATUS_OUTPUT': RuleDoc(
        'logging/status/SUCCESS!/FAILED! output',
        '#L11362-L11380',
        'Ambiguous traces make failures look like success. File/process/config operations need explicit status and evidence.',
        'Use printStatus or equivalent. Include filename/path/MD5 for files, PID/phase for processes, and section/key for config.',
    ),
    'SWALLOWED_EXCEPTION': RuleDoc(
        'swallowed exception rules',
        '#L11383-L11406',
        'Trace-only catches and pass blocks hide the actual failure from the user and from later codebots.',
        'In every except block, recordException/InsertDebuggerException, warn or print FAILED!, return explicit failure, retry, or re-raise.',
    ),
    'COMPORT_SCOPE': RuleDoc(
        'comport is architecture contract, not style lint',
        '#L11408-L11418',
        'This detector should catch architectural drift even when the code still runs.',
        'Treat findings as manual-review prompts; suppress only with a local documented marker after checking the handbook.',
    ),
    'FILE_WRAPPERS': RuleDoc(
        'Files/File/JSFile discipline',
        '#L11429-L11441',
        'Raw file writes can silently truncate generated assets or skip MD5/readback/syntax proof.',
        'Route generated/transformed/copied files through File/Files/JSFile/traced helpers with MD5 before/after and SUCCESS!/FAILED! traces.',
    ),
    'REGISTRY_ELEVATION': RuleDoc(
        'Registry/Windows discovery/elevated work',
        '#L11443-L11458',
        'Windows registry and elevation work are fragile and should not be scattered through app code.',
        'Use Registry/WindowsRegistry helpers and spawn elevated work as an explicit phase with verifySuccess.',
    ),
    'FONT_MD5': RuleDoc(
        'Fonts, glyphs, MD5 gates, and elevated install',
        '#L11461-L11483',
        'Repeated font install messages mean the code is trying to install without proving whether the installed font already matches.',
        'Compute source and installed target MD5 first, skip install when hashes match, suppress repeated permission/cache failures, and never claim success until target MD5 equals source MD5.',
    ),
    'CONFIG_SYNC': RuleDoc(
        'config.ini comment preservation and DB newest-wins sync',
        '#L11491-L11560',
        'config.ini is both docs and settings. Blind DB-over-file or file-over-DB behavior loses user edits and API keys.',
        'Preserve comments, mask secrets, keep per-setting modified timestamps, compare DB modified vs settings_last_modified/file mtime, normalize endpoints, and reload after sync.',
    ),
    'SQL_LAYER': RuleDoc(
        'SQLAlchemy/SQLite database layer rules',
        '#L11561-L11565',
        'Scattered sqlite3/cursor/execute calls bypass schema migration, tracing, and affected-row checks.',
        'Keep DB access in data.py or the DB layer, record DB errors with context, and verify important mutations.',
    ),
    'QT_OFFSCREEN_TESTS': RuleDoc(
        'Qt/PySide6 startup and offscreen tests',
        '#L11567-L11579',
        'Syntax success is not GUI success. Headless/debugger/offscreen routes catch launch bugs before handoff.',
        'Run --no-bootstrap, --file-test, child --headless --debugger-query-surfaces, and --offscreen --verbose-trace where available.',
    ),
    'DEPENDENCY_FILE_TEST': RuleDoc(
        'dependency checks and imported symbols',
        '#L11581-L11597',
        'Importing a module is not enough; missing names like Dictionary/WordNet can crash later after startup looks healthy.',
        'File-test should import required modules and assert required symbols exist, then print SUCCESS!/FAILED! evidence.',
    ),
    'DETECTOR_POLICY': RuleDoc(
        'detector implementation guide',
        '#L11599-L11622',
        'Detectors are diagnostic tools; they must not mutate app files, launch Qt, or install packages while auditing.',
        'Parse/read/report only, skip vendor/cache/binaries, write logs, and exit nonzero for real HIGH findings.',
    ),
    'STATIC_CHECKS': RuleDoc(
        'Ruff, Pyright/Pyrite/Plyrite, and Vulture honesty',
        '#L11624-L11635',
        'Ruff clean is not architecture clean, and a Pyright timeout is not a pass.',
        'Run available checks, record timeouts honestly, and do not substitute py_compile for type/static analysis.',
    ),
    'AUTO_DEPLOY': RuleDoc(
        'auto.ps1 quiet deploy rules',
        '#L11637-L11642',
        'The deployer should not relaunch in loops or spam stale errors while the user is trying to test zips.',
        'Track processed zip filemtime, extract over root, delete zip, support R rerun, write detailed sidecar logs, and keep the console compact.',
    ),
    'PACKAGING': RuleDoc(
        'packaging, zip size, and multipart delivery',
        '#L11644-L11678',
        'A valid zip can still be the wrong zip. Old zips, nested wrappers, DBs, logs, or font binaries can break or leak handoffs.',
        'Rebuild from CWV, verify zip integrity and changed-file hashes, keep under 50 MB or multipart, no old zips inside, and start.py at archive root.',
    ),
}


def doc(rule: str) -> RuleDoc:
    return RULES.get(rule, RULES['COMPORT_SCOPE'])


def source_at(lines: list[str], lineno: int) -> str:
    return sample_line(lines, lineno, 160)


def has_ok(lines: list[str], lineno: int) -> bool:
    return has_ok_marker(lines, lineno, OK_MARKERS)


def parent_function(node: ast.AST, parents: dict[int, ast.AST]) -> str:
    return enclosing_function_name(node, parents)


def parent_class(node: ast.AST, parents: dict[int, ast.AST]) -> str:
    return enclosing_class_name(node, parents)


def relname(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def make_finding(
    path: Path,
    line: int,
    severity: str,
    rule: str,
    message: str,
    lines: list[str] | None = None,
    column: int = 0,
) -> Finding:
    rd = doc(rule)
    src = source_at(lines or [], line)
    return Finding(
        path=path,
        line=max(1, int(line or 1)),
        column=column,
        severity=severity,
        rule=rule,
        message=f'{message} {rd.guidance()}',
        source=src,
        fix_hint=rd.fix,
        sample_code=rd.sample,
    )


def call_name(node: ast.Call) -> str:
    return dotted_name(node.func)


def attr_name(node: ast.AST) -> str:
    return dotted_name(node)


def contains_any(text: str, needles: Iterable[str]) -> bool:
    return any(needle in text for needle in needles)


def string_constants(tree: ast.AST) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append((getattr(node, 'lineno', 1), node.value))
    return out


SAFE_SUBPROCESS_FUNCTIONS = frozenset({
    'launcherRunCommand',
    'managedSubprocessRun',
    'lifecycleSubprocessRun',
    '_run',
    '_runTerminalProbeCommand',
    '_early_run_health_command',
    'runHealthCommand',
    'runDetectorCommand',
})

RISKY_PHASE_CALLS = frozenset({
    'StartPhase',
    'Phase',
    'StartupPhase',
    'LifecyclePhase',
    'registerPhase',
    'addPhase',
    'addStartupPhase',
    'spawnAndRegisterElevatedPhase',
})

PROCESS_CALLS = frozenset({
    'StartProcess',
    'Process',
    'LauncherProcess',
    'subprocess.Popen',
    'Popen',
})

RAW_FILE_CALLS = frozenset({
    'open',
    'Path.open',
    'Path.write_text',
    'Path.write_bytes',
    'Path.read_text',
    'Path.read_bytes',
    'write_text',
    'write_bytes',
    'read_text',
    'read_bytes',
    'shutil.copy',
    'shutil.copy2',
    'shutil.move',
    'copy',
    'copy2',
    'move',
})

RAW_SQL_MARKERS = (
    'sqlite3.connect',
    'pymysql.connect',
    'mysql.connector.connect',
    'sqlite3.Cursor.execute',
    'sqlite3.Cursor.executemany',
    'session.execute',
)

SECRET_PATTERNS = (
    'sk-proj-',
    'sk-ant-',
    'AIza',
    'BEGIN PRIVATE KEY',
)


class ComportDetector(Detector):
    NAME = 'comport'
    VERSION = '4.1.0-handbook-verbose'
    REPORT_HEADER = 'COMPORT ARCHITECTURE CONTRACT DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/comport.txt'
    VERBOSE = True

    def __init__(self) -> None:
        self._no_symbol_check = False
        self._strict_state = False
        self._base_abstracts: dict[str, set[str]] = {}

    # ------------------------------------------------------------------
    # CLI / collection
    # ------------------------------------------------------------------
    def _run(self, argv: Sequence[str] | None = None) -> int:
        discovered = discover_project_root()
        ap = argparse.ArgumentParser(description=self.REPORT_HEADER)
        ap.add_argument('--root', default=str(discovered))
        ap.add_argument('--output', default=self.DEFAULT_OUTPUT)
        ap.add_argument('--no-symbol-check', action='store_true')
        ap.add_argument('--strict-state', action='store_true', help='Also flag public self.x state exposure aggressively.')
        ap.add_argument('paths', nargs='*')
        ns = ap.parse_args(list(argv) if argv is not None else None)

        root = Path(ns.root).resolve()
        self._no_symbol_check = bool(ns.no_symbol_check)
        self._strict_state = bool(ns.strict_state)

        if ns.paths:
            seeds = [Path(x).resolve() for x in ns.paths]
        else:
            default_seeds = [
                root / 'start.py',
                root / 'cutiepy.py',
                root / 'data.py',
                root / 'models.py',
                root / 'languages.py',
                root / 'classes',
            ]
            seeds = [p for p in default_seeds if p.exists()] or [root]

        files = iter_py(seeds, root)
        self._base_abstracts = self._collect_abstract_base_methods(files)
        findings = self.run_parallel(files, root)
        findings.extend(self._project_findings(root, files))
        findings.sort(key=lambda f: (str(f.path), f.line, f.rule, f.message))

        report = self.render_report(root, files, findings)
        out = Path(ns.output)
        if not out.is_absolute():
            out = root / out
        out.parent.mkdir(parents=True, exist_ok=True)
        tracedWriteText(out, report, encoding='utf-8')
        print(report)
        return self._exit_code(findings)

    def render_rules(self) -> list[str]:
        return [
            'Mode: LLM/manual-review architecture audit. This detector intentionally catches too much rather than too little.',
            f'Local handbook: {HANDBOOK}',
            'Suppression markers: # comport-ok, # noqa: comport, # handbook-ok, or rule-specific markers after manual review.',
            '',
            'Important handbook anchors checked by this detector:',
            f'  - Core evidence rule: {HANDBOOK}#L11035-L11036',
            f'  - Canonical repo/zip shape: {HANDBOOK}#L11104-L11117 and #L11658-L11678',
            f'  - Phase.verifySuccess: {HANDBOOK}#L11265-L11283',
            f'  - ThreadZero/process ownership: {HANDBOOK}#L11289-L11318',
            f'  - Dead-window/WindowPolicy: {HANDBOOK}#L11330-L11345',
            f'  - Debugger surfaces: {HANDBOOK}#L11347-L11360',
            f'  - Swallowed exceptions: {HANDBOOK}#L11383-L11406',
            f'  - Comport scope: {HANDBOOK}#L11408-L11418',
            f'  - File wrappers: {HANDBOOK}#L11429-L11441',
            f'  - Fonts/MD5: {HANDBOOK}#L11461-L11483',
            f'  - Config/DB sync: {HANDBOOK}#L11491-L11560',
            f'  - SQL layer: {HANDBOOK}#L11561-L11565',
            f'  - Required tests: {HANDBOOK}#L11567-L11579',
            f'  - Detector policy: {HANDBOOK}#L11599-L11622',
        ]

    # ------------------------------------------------------------------
    # File-level AST scans
    # ------------------------------------------------------------------
    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        findings: list[Finding] = []
        rel = relname(path, root)
        parents = build_parent_map(tree)

        findings.extend(self._thread_findings(path, lines, tree, parents))
        findings.extend(self._subprocess_findings(path, lines, tree, parents, rel))
        findings.extend(self._phase_findings(path, lines, tree))
        findings.extend(self._exception_findings(path, lines, tree))
        findings.extend(self._return_findings(path, lines, tree))
        findings.extend(self._async_findings(path, lines, tree))
        findings.extend(self._file_io_findings(path, lines, tree, parents, rel))
        findings.extend(self._sql_findings(path, lines, tree, rel))
        findings.extend(self._string_findings(path, lines, tree, rel))
        findings.extend(self._surface_contract_findings(path, lines, tree))
        findings.extend(self._super_init_findings(path, lines, tree))
        findings.extend(self._prefix_findings(path, lines, tree))
        if self._strict_state:
            findings.extend(self._state_exposure_findings(path, lines, tree))
        return findings

    def _thread_findings(self, path: Path, lines: list[str], tree: ast.AST, parents: dict[int, ast.AST]) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'threading' or alias.name.startswith('threading.'):
                        out.append(make_finding(path, lineno, 'HIGH', 'THREADZERO_PROCESS', f'Raw import {alias.name!r} creates a path to hidden threads.', lines))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ''
                if mod == 'threading' or mod.startswith('threading'):
                    out.append(make_finding(path, lineno, 'HIGH', 'THREADZERO_PROCESS', f'Raw threading import from {mod!r}; risky work must be process/phase-owned.', lines))
                if mod in {'concurrent.futures', 'multiprocessing'}:
                    out.append(make_finding(path, lineno, 'MEDIUM', 'THREADZERO_PROCESS', f'Import from {mod!r}; make sure work has TTL/PID/fault cleanup under a phase.', lines))
            elif isinstance(node, ast.Call):
                name = call_name(node)
                if name in {'Thread', 'threading.Thread', 'ThreadPoolExecutor', 'concurrent.futures.ThreadPoolExecutor', 'QThread'}:
                    out.append(make_finding(path, lineno, 'HIGH', 'THREADZERO_PROCESS', f'{name}(...) starts hidden/shared worker work.', lines))
                if name in PROCESS_CALLS or name.endswith('.Popen'):
                    keywords = {kw.arg for kw in node.keywords if kw.arg}
                    if not ({'ttl', 'ttlSeconds', 'timeout', 'timeoutSeconds'} & keywords):
                        out.append(make_finding(path, lineno, 'MEDIUM', 'THREADZERO_PROCESS', f'{name}(...) is process-like work without an obvious TTL/timeout keyword.', lines))
        return out

    def _subprocess_findings(self, path: Path, lines: list[str], tree: ast.AST, parents: dict[int, ast.AST], rel: str) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            name = call_name(node)
            if name in {'subprocess.run', 'subprocess.Popen', 'subprocess.call', 'subprocess.check_call', 'subprocess.check_output', 'Popen', 'run'}:
                func = parent_function(node, parents)
                if func not in SAFE_SUBPROCESS_FUNCTIONS:
                    out.append(make_finding(path, lineno, 'HIGH', 'THREADZERO_PROCESS', f'Raw subprocess call {name}(...) inside {func}(); route it through lifecycle-owned launcher wrappers.', lines))
            if name.endswith('taskkill') or name in {'taskkill', 'Tasks.taskkill'}:
                # start.py has a global managed-PID registry and the taskkill
                # helper is the central safe wrapper.  For other files, require
                # local evidence near the kill call.
                whole_file = '\n'.join(lines)
                if rel == 'start.py' and ('start_pids.json' in whole_file or 'START_PID_REGISTRY' in whole_file):
                    continue
                src_window = '\n'.join(lines[max(0, lineno - 5):min(len(lines), lineno + 5)])
                if 'start_pids.json' not in src_window and 'pid registry' not in src_window.lower():
                    out.append(make_finding(path, lineno, 'HIGH', 'PID_TASKKILL', 'taskkill appears without nearby managed PID registry evidence.', lines))
        return out

    def _phase_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            name = call_name(node).split('.')[-1]
            if name not in RISKY_PHASE_CALLS:
                continue
            keywords = {kw.arg for kw in node.keywords if kw.arg}
            if 'verifySuccess' not in keywords and 'verify' not in keywords:
                out.append(make_finding(path, lineno, 'HIGH', 'PHASE_VERIFY_SUCCESS', f'{name}(...) has no verifySuccess/verify keyword.', lines))
            if name in {'StartPhase', 'Phase', 'StartupPhase', 'LifecyclePhase'} and not ({'ttl', 'ttlSeconds', 'timeout', 'timeoutSeconds'} & keywords):
                out.append(make_finding(path, lineno, 'MEDIUM', 'THREADZERO_PROCESS', f'{name}(...) has no obvious TTL/timeout keyword.', lines))
        return out

    def _exception_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id in {'Exception', 'BaseException'})
            calls = {call_name(c) for c in ast.walk(node) if isinstance(c, ast.Call)}
            has_record = any(any(token in c for token in ('recordException', 'InsertDebuggerException', 'printStatus', 'warn', 'warning', 'traceback')) for c in calls)
            has_raise = any(isinstance(n, ast.Raise) for n in ast.walk(node))
            has_return = any(isinstance(n, ast.Return) for n in ast.walk(node))
            only_pass = all(isinstance(stmt, (ast.Pass, ast.Expr)) for stmt in node.body)
            # A call-expression-only handler is acceptable when the expression is
            # a real failure-surfacing call such as recordException(), warn(),
            # printStatus(... FAILED!), or traceback output. Earlier versions of
            # this detector treated every Expr-only handler as swallowed, which
            # punished the handbook-approved pattern.
            if only_pass and not (has_record or has_raise or has_return):
                out.append(make_finding(path, lineno, 'HIGH', 'SWALLOWED_EXCEPTION', 'except block only passes/logs expression and hides the failure.', lines))
            elif broad and not (has_record or has_raise or has_return):
                out.append(make_finding(path, lineno, 'HIGH', 'SWALLOWED_EXCEPTION', 'Broad except block lacks record/warn/return/re-raise evidence.', lines))
            elif not (has_record or has_raise or has_return):
                out.append(make_finding(path, lineno, 'MEDIUM', 'SWALLOWED_EXCEPTION', 'except block lacks explicit failure-surfacing action.', lines))
        return out

    def _return_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        def has_value_return(func: ast.AST) -> bool:
            return any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(func))

        def terminal(stmts: list[ast.stmt]) -> bool:
            if not stmts:
                return False
            for stmt in reversed(stmts):
                if isinstance(stmt, (ast.Return, ast.Raise)):
                    return True
                if isinstance(stmt, ast.If) and stmt.orelse:
                    return terminal(stmt.body) and terminal(stmt.orelse)  # recursion-ok
                if isinstance(stmt, ast.Try):
                    bodies = [stmt.body] + [h.body for h in stmt.handlers]
                    return all(terminal(b) for b in bodies)  # recursion-ok
                break
            return False

        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            if has_value_return(node) and not terminal(node.body):
                out.append(make_finding(path, lineno, 'LOW', 'CORE_EVIDENCE', f'{node.name}() returns values on some paths but can fall off the end.', lines))
        return out

    def _async_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.AsyncFunctionDef):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            if not any(isinstance(n, ast.Await) for n in ast.walk(node)):
                out.append(make_finding(path, lineno, 'MEDIUM', 'THREADZERO_PROCESS', f'async def {node.name}() contains no await; fake async hides lifecycle ownership.', lines))
            for n in ast.walk(node):
                if not isinstance(n, ast.Await) or not isinstance(n.value, ast.Call):
                    continue
                name = call_name(n.value)
                if name.endswith('sleep') and n.value.args and isinstance(n.value.args[0], ast.Constant) and n.value.args[0].value == 0:
                    out.append(make_finding(path, getattr(n, 'lineno', lineno), 'MEDIUM', 'THREADZERO_PROCESS', 'await asyncio.sleep(0) is a scheduler-yield hack instead of a command queue/phase.', lines))
        return out

    def _file_io_findings(self, path: Path, lines: list[str], tree: ast.AST, parents: dict[int, ast.AST], rel: str) -> list[Finding]:
        allowed = rel in {'data.py'} or rel.startswith('vendor/') or rel.endswith('detector_runtime.py')
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            name = call_name(node)
            short = name.split('.')[-1]
            if name.endswith('os.environ.copy') or name == 'os.environ.copy':
                continue
            if name in RAW_FILE_CALLS or short in {'open', 'write_text', 'write_bytes', 'read_text', 'read_bytes', 'copy', 'copy2', 'move'}:
                if not allowed:
                    out.append(make_finding(path, lineno, 'MEDIUM', 'FILE_WRAPPERS', f'Raw file operation {name}(...) outside data.py/File/Files/JSFile wrapper area.', lines))
        return out

    def _sql_findings(self, path: Path, lines: list[str], tree: ast.AST, rel: str) -> list[Finding]:
        if rel == 'data.py' or rel.startswith('vendor/'):
            return []
        out: list[Finding] = []
        for node in ast.walk(tree):
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            if isinstance(node, ast.Call):
                name = call_name(node)
                if contains_any(name, RAW_SQL_MARKERS):
                    out.append(make_finding(path, lineno, 'HIGH', 'SQL_LAYER', f'Raw DB call {name}(...) outside data.py/DB layer.', lines))
            elif isinstance(node, ast.Attribute):
                name = attr_name(node)
                if name.endswith('.cursor') or name.endswith('.execute') or name.endswith('.executemany'):
                    out.append(make_finding(path, lineno, 'HIGH', 'SQL_LAYER', f'Raw DB attribute {name} outside data.py/DB layer.', lines))
        return out

    def _string_findings(self, path: Path, lines: list[str], tree: ast.AST, rel: str) -> list[Finding]:
        out: list[Finding] = []
        for lineno, value in string_constants(tree):
            if has_ok(lines, lineno):
                continue
            low = value.lower()
            if 'pip install' in low and rel.startswith('vendor/claude'):
                out.append(make_finding(path, lineno, 'MEDIUM', 'DETECTOR_POLICY', 'Detector string contains pip install; detectors must not install packages while auditing.', lines))
            if 'endpoint = https:' in value:
                out.append(make_finding(path, lineno, 'HIGH', 'CONFIG_SYNC', 'String contains malformed endpoint = https: pattern.', lines))
            if any(secret in value for secret in SECRET_PATTERNS):
                out.append(make_finding(path, lineno, 'MEDIUM', 'CONFIG_SYNC', 'String literal looks like a live API secret; mask in logs and avoid shipping real secrets.', lines))
        return out

    def _surface_contract_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            lineno = getattr(node, 'lineno', 1)
            if has_ok(lines, lineno):
                continue
            base_names = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else '' for b in node.bases]
            public_methods = {m.name for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith('_')}
            for base in base_names:
                required = self._base_abstracts.get(base, set())
                missing = required - public_methods
                for name in sorted(missing):
                    out.append(make_finding(path, lineno, 'HIGH', 'CORE_EVIDENCE', f'{node.name} inherits {base} but does not implement abstract/public contract method {name}().', lines))
        return out

    def _super_init_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or not node.bases:
                continue
            init = next((m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name == '__init__'), None)
            if init is None:
                continue
            lineno = getattr(init, 'lineno', getattr(node, 'lineno', 1))
            if has_ok(lines, lineno):
                continue
            calls_super = False
            for n in ast.walk(init):
                if not isinstance(n, ast.Call):
                    continue
                name = call_name(n)
                if name in {'super', 'super.__init__'} or name.endswith('.__init__'):
                    if 'super' in name or (isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Call) and call_name(n.func.value) == 'super'):
                        calls_super = True
            # Qt multiple inheritance and pure interface classes cause false positives; keep as LOW manual-review.
            if not calls_super:
                out.append(make_finding(path, lineno, 'LOW', 'CORE_EVIDENCE', f'{node.name}.__init__ does not visibly call super().__init__().', lines))
        return out

    def _prefix_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        splitter = re.compile(r'[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+')
        def tokens(name: str) -> set[str]:
            return {m.group(0).lower() for part in name.split('_') for m in splitter.finditer(part)}
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            class_tokens = tokens(cls.name)
            if not ({'cutie', 'py'} <= class_tokens or 'cutiepy' in cls.name.lower()):
                continue
            for item in cls.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name.startswith('_'):
                    continue
                lineno = getattr(item, 'lineno', 1)
                if has_ok(lines, lineno):
                    continue
                member_tokens = tokens(item.name)
                if {'cutie', 'py'} <= member_tokens or 'cutiepy' in item.name.lower():
                    out.append(make_finding(path, lineno, 'LOW', 'COMPORT_SCOPE', f'{cls.name}.{item.name} repeats the app prefix inside an already-prefixed class.', lines))
        return out

    def _state_exposure_findings(self, path: Path, lines: list[str], tree: ast.AST) -> list[Finding]:
        out: list[Finding] = []
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            writes: dict[str, int] = {}
            reads: set[str] = set()
            for node in ast.walk(cls):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'self':
                    if isinstance(node.ctx, ast.Store) and not node.attr.startswith('_'):
                        writes.setdefault(node.attr, getattr(node, 'lineno', 1))
                    elif isinstance(node.ctx, ast.Load):
                        reads.add(node.attr)
            for attr, lineno in writes.items():
                if attr not in reads and not has_ok(lines, lineno):
                    out.append(make_finding(path, lineno, 'LOW', 'COMPORT_SCOPE', f'Public self.{attr} is written in {cls.name} but not read in the class; likely internal state.', lines))
        return out

    # ------------------------------------------------------------------
    # Project-level checks
    # ------------------------------------------------------------------
    def _project_findings(self, root: Path, files: list[Path]) -> list[Finding]:
        out: list[Finding] = []

        def add(path: Path, severity: str, rule: str, message: str, line: int = 1) -> None:
            out.append(make_finding(path, line, severity, rule, message, []))

        start_py = root / 'start.py'
        app_py = root / 'cutiepy.py'
        config_ini = root / 'config.ini'
        handbook = root / 'vendor' / 'claude' / 'handbook.txt'
        detector = root / 'vendor' / 'claude' / 'comport.py'

        if not start_py.exists():
            add(root, 'HIGH', 'CANONICAL_REPO_SHAPE', 'start.py is missing at project root.')
            return out
        if not app_py.exists():
            add(root, 'HIGH', 'CANONICAL_REPO_SHAPE', 'cutiepy.py is missing at project root; launcher has no canonical child target.')
        if not handbook.exists():
            add(root, 'HIGH', 'DETECTOR_POLICY', 'vendor/claude/handbook.txt is missing; detector findings cannot cite local handbook guidance.')
        else:
            # Check rough 80-column wrapping, with slack for URLs/code/table fragments.
            try:
                long_lines = [i for i, line in enumerate(handbook.read_text(encoding='utf-8', errors='replace').splitlines(), 1) if len(line) > 100]
                if long_lines:
                    add(handbook, 'LOW', 'DETECTOR_POLICY', f'handbook.txt has {len(long_lines)} lines over 100 chars; requested wrapped handbook should stay codebot-readable.', long_lines[0])
            except OSError:
                add(handbook, 'MEDIUM', 'DETECTOR_POLICY', 'Could not read handbook.txt for wrap verification.')

        start_text = start_py.read_text(encoding='utf-8', errors='replace') if start_py.exists() else ''
        lower_start = start_text.lower()
        required_start_needles: list[tuple[str, str, str, str]] = [
            ('cutiepy.py', 'HIGH', 'CANONICAL_REPO_SHAPE', 'start.py does not reference cutiepy.py as the canonical child target.'),
            ('RuntimeLog', 'HIGH', 'START_SINGLE_FILE', 'RuntimeLog is not visibly present in start.py.'),
            ('debug.log', 'HIGH', 'DEBUGGER_SURFACES', 'start.py does not visibly route logs to debug.log.'),
            ('start_pids.json', 'HIGH', 'PID_TASKKILL', 'start.py does not reference logs/start_pids.json managed PID registry.'),
            ('StartProcess', 'HIGH', 'THREADZERO_PROCESS', 'start.py lacks StartProcess process-owned work surface.'),
            ('StartPhase', 'HIGH', 'PHASE_VERIFY_SUCCESS', 'start.py lacks StartPhase lifecycle surface.'),
            ('verifySuccess', 'HIGH', 'PHASE_VERIFY_SUCCESS', 'start.py lacks verifySuccess lifecycle contract.'),
            ('WindowPolicy', 'HIGH', 'DEAD_WINDOW', 'start.py lacks WindowPolicy surface.'),
            ('DeadWindowMonitor', 'HIGH', 'DEAD_WINDOW', 'start.py lacks DeadWindowMonitor surface.'),
            ('CREATE_NO_WINDOW', 'MEDIUM', 'DEAD_WINDOW', 'start.py lacks CREATE_NO_WINDOW helper/probe protection.'),
            ('printStatus', 'MEDIUM', 'STATUS_OUTPUT', 'start.py lacks printStatus status surface.'),
            ('SUCCESS!', 'MEDIUM', 'STATUS_OUTPUT', 'start.py lacks literal SUCCESS! trace/status text.'),
            ('FAILED!', 'MEDIUM', 'STATUS_OUTPUT', 'start.py lacks literal FAILED! trace/status text.'),
            ('Fonts', 'HIGH', 'FONT_MD5', 'start.py lacks Fonts class/surface.'),
            ('md5', 'HIGH', 'FONT_MD5', 'start.py lacks visible MD5 hashing for file/font gates.'),
            ('Registry', 'MEDIUM', 'REGISTRY_ELEVATION', 'start.py lacks Registry/Windows registry helper surface.'),
            ('spawnAndRegisterElevatedPhase', 'MEDIUM', 'REGISTRY_ELEVATION', 'start.py lacks explicit elevated phase registration helper.'),
            ('--file-test', 'MEDIUM', 'DEPENDENCY_FILE_TEST', 'start.py does not expose --file-test route.'),
            ('--no-bootstrap', 'MEDIUM', 'QT_OFFSCREEN_TESTS', 'start.py does not expose --no-bootstrap route.'),
            ('--offscreen', 'MEDIUM', 'QT_OFFSCREEN_TESTS', 'start.py does not expose --offscreen route.'),
        ]
        for needle, sev, rule, msg in required_start_needles:
            if needle not in start_text:
                add(start_py, sev, rule, msg)
        residue_lines = [line for line in start_text.splitlines() if ('trio.py' in line or 'gtp.py' in line) and not line.lstrip().startswith('#') and 'backward' not in line.lower()]
        if residue_lines:
            add(start_py, 'HIGH', 'CANONICAL_REPO_SHAPE', 'start.py still contains active trio.py/gtp.py residue in a CutiePy package.')
        if 'runtime_log import' in lower_start or 'from runtime_log' in lower_start:
            add(start_py, 'MEDIUM', 'START_SINGLE_FILE', 'start.py imports runtime_log; handbook prefers critical launcher logging to be inlined or optional.')
        if 'ensureStartExe' in start_text and 'CUTIEPY_ENABLE_START_EXE_BOOTSTRAP' not in start_text:
            add(start_py, 'HIGH', 'START_SINGLE_FILE', 'start.exe bootstrap code exists without obvious opt-in guard; this previously caused startup hangs.')
        if 'taskkill' in start_text and 'os.getpid' not in start_text and 'getppid' not in start_text:
            add(start_py, 'HIGH', 'PID_TASKKILL', 'taskkill exists but self/parent PID protection is not obvious.')
        if 'font-install-md5-gate' not in start_text and 'font-user-copy-md5-gate' not in start_text and 'md5' in lower_start:
            add(start_py, 'MEDIUM', 'FONT_MD5', 'font MD5 code exists but no explicit font-install-md5-gate/font-user-copy-md5-gate trace marker was found.')
        if 'recordException' not in start_text and 'InsertDebuggerException' not in start_text:
            add(start_py, 'HIGH', 'SWALLOWED_EXCEPTION', 'start.py lacks visible exception recording surface.')

        if config_ini.exists():
            cfg = config_ini.read_text(encoding='utf-8', errors='replace')
            if '[settings_last_modified]' not in cfg:
                add(config_ini, 'HIGH', 'CONFIG_SYNC', 'config.ini lacks [settings_last_modified] per-setting timestamps.')
            if 'application = TrioDesktop' in cfg or 'TrioDesktop.com' in cfg:
                add(config_ini, 'MEDIUM', 'CANONICAL_REPO_SHAPE', 'config.ini still carries TrioDesktop branding inside CutiePy package.')
            if re.search(r'(?im)^\s*endpoint\s*=\s*https:\s*$', cfg):
                add(config_ini, 'HIGH', 'CONFIG_SYNC', 'config.ini contains malformed bare endpoint = https: value.')
            if any(secret in cfg for secret in SECRET_PATTERNS):
                add(config_ini, 'MEDIUM', 'CONFIG_SYNC', 'config.ini appears to contain live-looking API secrets; mask logs and do not ship real keys unless this is local-private only.')
        else:
            add(root, 'MEDIUM', 'CONFIG_SYNC', 'config.ini is missing; comment-preserving config/DB sync cannot run.')

        root_files = [p for p in root.iterdir()] if root.exists() else []
        for p in root.rglob('*'):
            if any(part in {'.git', '__pycache__', '.mypy_cache', '.ruff_cache', 'node_modules'} for part in p.parts):
                continue
            rel = relname(p, root)
            if p.suffix.lower() in {'.zip', '.7z', '.rar'}:
                add(p, 'HIGH', 'PACKAGING', f'Nested archive {rel} should not ship inside the CWV handoff.')
            if p.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}:
                add(p, 'MEDIUM', 'PACKAGING', f'Runtime database artifact {rel} should not ship unless explicitly intended.')
            if p.suffix.lower() in {'.log'}:
                add(p, 'MEDIUM', 'PACKAGING', f'Runtime log artifact {rel} should not ship in a clean handoff.')
            if p.suffix.lower() in {'.otf', '.ttf', '.woff', '.woff2'}:
                add(p, 'MEDIUM', 'PACKAGING', f'Font binary {rel} should not be shared in ChatGPT handoffs; use recipes/reports unless explicitly requested.')

        if detector.exists():
            det = detector.read_text(encoding='utf-8', errors='replace')
            if re.search(r'subprocess\.(run|Popen|call|check_call|check_output)\s*\([^\n]*(pip|python\s+-m\s+pip)', det):
                add(detector, 'HIGH', 'DETECTOR_POLICY', 'comport.py appears to run pip via subprocess; detectors must not install packages while auditing.')
            if 'ComportDetector.main' not in det:
                add(detector, 'HIGH', 'DETECTOR_POLICY', 'comport.py lacks Detector.main() entrypoint.')
            if HANDBOOK not in det or '#L11408-L11418' not in det:
                add(detector, 'HIGH', 'COMPORT_SCOPE', 'comport.py does not cite the handbook/comport section in its own guidance.')

        return out

    def _collect_abstract_base_methods(self, files: list[Path]) -> dict[str, set[str]]:
        surfaces: dict[str, set[str]] = {}
        for path in files:
            try:
                tree = ast.parse(tracedReadText(path, encoding='utf-8', errors='replace'), filename=str(path))
            except Exception:
                continue
            for cls in ast.walk(tree):
                if not isinstance(cls, ast.ClassDef):
                    continue
                abstracts: set[str] = set()
                for member in cls.body:
                    if not isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    for dec in member.decorator_list:
                        name = dotted_name(dec)
                        if name.endswith('abstractmethod'):
                            abstracts.add(member.name)
                if abstracts:
                    surfaces[cls.name] = abstracts
        return surfaces


if __name__ == '__main__':
    ComportDetector.main()
