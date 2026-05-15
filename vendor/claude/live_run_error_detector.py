#!/usr/bin/env python3
"""
Live Run Error Detector
=======================

Runtime detector for PyEncoder/FlatLine-style projects.

What it does:
  1. Clears run.log at the project root every run.
  2. Runs the app through start.py with --offscreen by default, redirecting
     stdout/stderr to run.log.
  3. Waits up to 7 minutes by default so slow startup/dependency buckets can reach GUI paint.
  4. Scans the newly appended debug.log content plus run.log for runtime-failure
     markers:
        ^^^, warn, false, error, failed, except
  5. Consolidates duplicate findings between run.log and debug.log.
  6. Prints: Found X Runtime errors.
  7. Prints each consolidated finding with its source log(s), line numbers, and
     matched marker(s).

Portable rules:
  - No third-party imports.
  - Works with python -S.
  - Designed to live at vendor/claude/live_run_error_detector.py.
  - Defaults repo root to two parents above this file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_MARKERS: Tuple[str, ...] = ("^^^", "warn", "false", "error", "failed", "except", "timeout", "traceback", "childexit")
DEFAULT_TIMEOUT_SECONDS = 420
RUN_LOG_NAME = "run.log"
DEBUG_LOG_NAME = "debug.log"
DETECTOR_NAME = "live-run-error-detector"


@dataclass
class Finding:
    key: str
    text: str
    sources: Dict[str, List[int]] = field(default_factory=dict)
    markers: List[str] = field(default_factory=list)

    def add_source(self, source: str, line_number: int) -> None:
        self.sources.setdefault(source, [])
        if line_number not in self.sources[source]:
            self.sources[source].append(line_number)

    def add_markers(self, markers: Iterable[str]) -> None:
        for marker in markers:
            if marker not in self.markers:
                self.markers.append(marker)


def repo_root_from_script() -> Path:
    # vendor/claude/live_run_error_detector.py -> repo root
    return Path(__file__).resolve().parents[2]


def safe_text(value: object) -> str:
    return str(value if value is not None else "")


def append_debug_log(repo_root: Path, message: str) -> None:
    """Append detector status to root debug.log without crashing the detector."""
    try:
        debug_log = repo_root / DEBUG_LOG_NAME
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with debug_log.open("a", encoding="utf-8", errors="replace") as handle:
            handle.write(f"[{timestamp}] [{DETECTOR_NAME}] {message.rstrip()}\n")
    except Exception:
        # The detector itself should never fail just because logging failed.
        pass


def file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def read_text_from_offset(path: Path, offset: int = 0) -> str:
    if not path.exists():
        return ""
    try:
        current_size = path.stat().st_size
        start = offset if 0 <= offset <= current_size else 0
        with path.open("rb") as handle:
            handle.seek(start)
            data = handle.read()
        return data.decode("utf-8", errors="replace")
    except Exception as error:
        return f"[WARN:{DETECTOR_NAME}] failed to read {path}: {type(error).__name__}: {error}\n"


def clear_run_log(run_log: Path) -> None:
    run_log.parent.mkdir(parents=True, exist_ok=True)
    # Explicit truncate so every detector run starts with a clean run.log.
    with run_log.open("w", encoding="utf-8", errors="replace") as handle:
        handle.write("")


def marker_hits(line: str, markers: Sequence[str]) -> List[str]:
    lower_line = line.lower()
    hits: List[str] = []
    for marker in markers:
        if marker == "^^^":
            if "^^^" in line:
                hits.append(marker)
        elif marker.lower() in lower_line:
            hits.append(marker)
    return hits


_TIMESTAMP_RE = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*){0,4}(?:\[[A-Za-z0-9_:\-. ]+\]\s*){0,4}"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_WS_RE = re.compile(r"\s+")
_PID_RE = re.compile(r"\bpid=\d+\b", re.IGNORECASE)
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}:\d{2}(?:\.\d+)?\b")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[-+]\d{2}:?\d{2})?\b")


def normalize_finding_line(line: str) -> str:
    text = _ANSI_RE.sub("", line).strip()
    text = _TIMESTAMP_RE.sub("", text).strip()
    text = _ISO_TS_RE.sub("<timestamp>", text)
    text = _TIME_RE.sub("<time>", text)
    text = _PID_RE.sub("pid=<pid>", text)
    text = _WS_RE.sub(" ", text).strip()
    # Keep a short hash-safe key. Lowercase so run.log/debug.log duplicates merge.
    return text.lower()


def scan_log_text(source: str, text: str, markers: Sequence[str]) -> Dict[str, Finding]:
    findings: Dict[str, Finding] = {}
    for index, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\r\n")
        hits = marker_hits(line, markers)
        if not hits:
            continue
        key = normalize_finding_line(line)
        if not key:
            key = hashlib.sha1(line.encode("utf-8", errors="replace")).hexdigest()
        finding = findings.get(key)
        if finding is None:
            finding = Finding(key=key, text=line.strip())
            findings[key] = finding
        finding.add_source(source, index)
        finding.add_markers(hits)
    return findings


def consolidate_findings(*finding_maps: Dict[str, Finding]) -> Dict[str, Finding]:
    merged: Dict[str, Finding] = {}
    for finding_map in finding_maps:
        for key, finding in finding_map.items():
            target = merged.get(key)
            if target is None:
                target = Finding(key=key, text=finding.text)
                merged[key] = target
            for source, lines in finding.sources.items():
                for line_number in lines:
                    target.add_source(source, line_number)
            target.add_markers(finding.markers)
    return merged


def windows_taskkill_tree(pid: int, timeout: float = 15.0) -> None:
    if os.name != "nt":
        return
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except Exception:
        pass


def terminate_process_tree(process: subprocess.Popen[bytes], repo_root: Path, reason: str) -> None:
    pid = process.pid
    append_debug_log(repo_root, f"terminating process tree pid={pid} reason={reason}")
    if os.name == "nt":
        windows_taskkill_tree(pid)
        return
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except Exception:
        try:
            process.terminate()
        except Exception:
            pass
    try:
        process.wait(timeout=8)
        return
    except Exception:
        pass
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def build_default_command(repo_root: Path, python_exe: str, target: str, app_args: Sequence[str]) -> List[str]:
    target_path = Path(target)
    if not target_path.is_absolute():
        target_path = repo_root / target
    return [python_exe, str(target_path), *app_args]


def run_app_to_log(
    repo_root: Path,
    command: Sequence[str],
    run_log: Path,
    timeout_seconds: int,
) -> Tuple[Optional[int], bool, float]:
    start_time = time.monotonic()
    timed_out = False
    creationflags = 0
    preexec_fn = None
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        preexec_fn = os.setsid

    with run_log.open("ab") as handle:
        handle.write(f"[{DETECTOR_NAME}] command={' '.join(command)}\n".encode("utf-8", errors="replace"))
        handle.flush()
        process = subprocess.Popen(
            list(command),
            cwd=str(repo_root),
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
            preexec_fn=preexec_fn,
        )
        try:
            returncode = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            handle.write(
                f"[{DETECTOR_NAME}] WARN timeout after {timeout_seconds}s; killing process tree pid={process.pid}\n".encode(
                    "utf-8", errors="replace"
                )
            )
            handle.flush()
            terminate_process_tree(process, repo_root, f"{DETECTOR_NAME} timeout")
            try:
                returncode = process.wait(timeout=10)
            except Exception:
                returncode = None
        elapsed = time.monotonic() - start_time
        handle.write(f"[{DETECTOR_NAME}] process returncode={returncode} elapsed={elapsed:.3f}s timeout={timed_out}\n".encode("utf-8", errors="replace"))
        handle.flush()
    return returncode, timed_out, time.monotonic() - start_time


def source_lines_summary(sources: Dict[str, List[int]]) -> str:
    chunks: List[str] = []
    for source in sorted(sources):
        lines = sorted(sources[source])
        if not lines:
            chunks.append(source)
        elif len(lines) <= 6:
            chunks.append(f"{source}:{','.join(str(v) for v in lines)}")
        else:
            chunks.append(f"{source}:{','.join(str(v) for v in lines[:6])},+{len(lines)-6} more")
    return "; ".join(chunks)


def print_findings(findings: Dict[str, Finding], returncode: Optional[int], timed_out: bool, elapsed: float) -> None:
    ordered = sorted(
        findings.values(),
        key=lambda item: (min((min(lines) for lines in item.sources.values() if lines), default=10**9), item.text.lower()),
    )
    print(f"Found {len(ordered)} Runtime errors.")
    print(f"Run returncode={returncode} timeout={timed_out} elapsed={elapsed:.3f}s")
    print("Mode note: deep mode should run normal start.py, not --fast, so dependency gates and GUI paint are exercised.")
    if not ordered:
        return
    print("")
    for number, finding in enumerate(ordered, start=1):
        markers = ",".join(finding.markers)
        sources = source_lines_summary(finding.sources)
        print(f"[{number}] markers={markers} sources={sources}")
        print(f"    {finding.text}")


def write_json_report(path: Path, findings: Dict[str, Finding], returncode: Optional[int], timed_out: bool, elapsed: float) -> None:
    payload = {
        "detector": DETECTOR_NAME,
        "count": len(findings),
        "returncode": returncode,
        "timeout": timed_out,
        "elapsed_seconds": elapsed,
        "findings": [
            {
                "text": item.text,
                "markers": item.markers,
                "sources": {source: sorted(lines) for source, lines in item.sources.items()},
            }
            for item in sorted(findings.values(), key=lambda f: f.text.lower())
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def run_detector(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve() if args.repo_root else repo_root_from_script()
    run_log = repo_root / args.run_log
    debug_log = repo_root / args.debug_log
    markers = tuple(args.marker or DEFAULT_MARKERS)

    if args.selftest:
        return run_selftest(repo_root)

    if not repo_root.exists():
        print(f"Found 1 Runtime errors.")
        print(f"[1] markers=error sources=detector")
        print(f"    ERROR repo root does not exist: {repo_root}")
        return 2

    command: List[str]
    if args.command:
        command = list(args.command)
    else:
        app_args = list(args.app_arg or [])
        if not app_args:
            # --offscreen is the correct app spelling. --ofscreen can still be
            # supplied by passing --app-arg --ofscreen if a project uses that alias.
            app_args = ["--offscreen", "--no-term"]
        command = build_default_command(repo_root, args.python, args.target, app_args)

    clear_run_log(run_log)
    debug_offset = 0 if args.scan_all_debug_log else file_size(debug_log)

    append_debug_log(repo_root, f"start repo={repo_root} run_log={run_log} timeout={args.timeout}s command={' '.join(command)}")
    returncode, timed_out, elapsed = run_app_to_log(repo_root, command, run_log, int(args.timeout))

    run_text = read_text_from_offset(run_log, 0)
    debug_text = read_text_from_offset(debug_log, debug_offset)

    run_findings = scan_log_text(RUN_LOG_NAME, run_text, markers)
    debug_findings = scan_log_text(DEBUG_LOG_NAME, debug_text, markers)
    findings = consolidate_findings(debug_findings, run_findings)

    # A timeout/nonzero process return with no marker lines is still runtime evidence.
    if timed_out or (returncode not in (0, None) and args.count_nonzero_exit):
        synthetic = f"ERROR process returncode={returncode} timeout={timed_out} elapsed={elapsed:.3f}s"
        key = normalize_finding_line(synthetic)
        finding = findings.get(key) or Finding(key=key, text=synthetic)
        finding.add_source("detector", 0)
        finding.add_markers(["error"])
        findings[key] = finding

    print_findings(findings, returncode, timed_out, elapsed)

    if args.json_report:
        write_json_report(Path(args.json_report), findings, returncode, timed_out, elapsed)

    append_debug_log(repo_root, f"complete findings={len(findings)} returncode={returncode} timeout={timed_out} elapsed={elapsed:.3f}s")
    return 1 if findings and args.fail_on_findings else 0


def run_selftest(repo_root: Path) -> int:
    temp_root = repo_root / ".live_run_error_detector_selftest"
    temp_root.mkdir(parents=True, exist_ok=True)
    run_log = temp_root / RUN_LOG_NAME
    debug_log = temp_root / DEBUG_LOG_NAME
    clear_run_log(run_log)
    run_log.write_text(
        "WARN duplicate thing\nERROR only in run\nnormal\n^^^ marker\n",
        encoding="utf-8",
    )
    debug_log.write_text(
        "[2026-01-01 00:00:00] WARN duplicate thing\nexcept only in debug\nfalse setting maybe bad\n",
        encoding="utf-8",
    )
    merged = consolidate_findings(
        scan_log_text(DEBUG_LOG_NAME, debug_log.read_text(encoding="utf-8"), DEFAULT_MARKERS),
        scan_log_text(RUN_LOG_NAME, run_log.read_text(encoding="utf-8"), DEFAULT_MARKERS),
    )
    expected = 5
    ok = len(merged) == expected
    print(f"selftest findings={len(merged)} expected={expected} ok={ok}")
    if not ok:
        for item in merged.values():
            print(item)
    return 0 if ok else 1


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run app offscreen and consolidate runtime errors from debug.log and run.log.")
    parser.add_argument("--repo-root", default=None, help="Project root. Defaults to two parents above this script.")
    parser.add_argument("--python", default=sys.executable, help="Python executable used to run start.py.")
    parser.add_argument("--target", default="start.py", help="App launcher target relative to repo root.")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Runtime timeout in seconds. Default: 420. Use 120 only for quick smoke tests; deep startup bugs can appear after 180s.")
    parser.add_argument("--run-log", default=RUN_LOG_NAME, help="Run log path relative to repo root. Default: run.log.")
    parser.add_argument("--debug-log", default=DEBUG_LOG_NAME, help="Debug log path relative to repo root. Default: debug.log.")
    parser.add_argument("--scan-all-debug-log", action="store_true", help="Scan all debug.log instead of only new content appended during this run.")
    parser.add_argument("--marker", action="append", help="Marker to scan for. Can be repeated. Defaults to built-in markers.")
    parser.add_argument("--app-arg", action="append", help="Argument passed to start.py. Defaults to --offscreen if none supplied.")
    parser.add_argument("--json-report", default=None, help="Optional JSON report output path.")
    parser.add_argument("--fail-on-findings", action="store_true", help="Exit 1 when runtime findings are detected.")
    parser.add_argument("--no-count-nonzero-exit", dest="count_nonzero_exit", action="store_false", help="Do not synthesize an error finding on nonzero process exit.")
    parser.set_defaults(count_nonzero_exit=True)
    parser.add_argument("--selftest", action="store_true", help="Run detector selftest and exit.")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Optional explicit command after --, e.g. -- python start.py --offscreen")
    parsed = parser.parse_args(argv)
    if parsed.command and parsed.command[0] == "--":
        parsed.command = parsed.command[1:]
    return parsed


def main(argv: Optional[Sequence[str]] = None) -> int:
    return run_detector(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
