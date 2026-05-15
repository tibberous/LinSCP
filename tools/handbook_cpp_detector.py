#!/usr/bin/env python3
"""LinSCP C++ handbook detector.

This is a lightweight, dependency-free detector that turns the uploaded
codebot handbook into enforceable checks for this C++/Tk repo. It is not a
style linter; it is a handoff/debuggability gate.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List

EXCLUDED_DIRS = {
    ".git",
    "build",
    "reports",
    "__pycache__",
    ".pytest_cache",
    "vendor/clang",
}

SOURCE_EXTS = {".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".hh", ".py", ".sh", ".md", ".txt", ".ini"}
CPP_EXTS = {".cpp", ".cc", ".cxx"}
HEADER_EXTS = {".h", ".hpp", ".hh"}

@dataclass
class Finding:
    level: str
    key: str
    detail: str


def is_excluded(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = path.as_posix()
    parts = rel.split("/")
    if any(part in {"build", "reports", "__pycache__", ".git", ".pytest_cache"} for part in parts):
        return True
    return rel.startswith("vendor/clang/")


def iter_files(root: Path) -> Iterable[Path]:
    for base, dirs, files in os.walk(root):
        base_path = Path(base)
        dirs[:] = [d for d in dirs if not is_excluded(base_path / d, root)]
        for name in files:
            path = base_path / name
            if is_excluded(path, root):
                continue
            yield path


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def first_version(root: Path) -> str:
    text = read_text(root / "src" / "app" / "AppCore.cpp")
    match = re.search(r"0\.\d+\.0", text)
    return match.group(0) if match else "unknown"


def add(findings: List[Finding], level: str, key: str, detail: str) -> None:
    findings.append(Finding(level, key, detail))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run LinSCP C++ handbook-derived detector checks.")
    parser.add_argument("root", nargs="?", default=".", help="Repository root")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as a non-zero result")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    findings: List[Finding] = []
    files = list(iter_files(root)) if root.exists() else []
    rels = [p.relative_to(root).as_posix() for p in files]

    cpp_files = [p for p in files if p.suffix.lower() in CPP_EXTS]
    header_files = [p for p in files if p.suffix.lower() in HEADER_EXTS]
    tests = [p for p in files if p.relative_to(root).as_posix().startswith("tests/")]
    porting_status = [p for p in files if p.name.startswith("PORTING_PASS") and "STATUS" in p.name]
    nested_zips = [p for p in files if p.suffix.lower() == ".zip"]
    pycache_or_pyc = [p for p in files if p.suffix.lower() == ".pyc" or "__pycache__" in p.parts]

    if not (root / "Makefile").is_file():
        add(findings, "FAIL", "root-makefile", "missing root Makefile")
    if not (root / "build.sh").is_file():
        add(findings, "FAIL", "root-build-sh", "missing root build.sh")
    if not (root / "scripts" / "run-clang-ast.sh").is_file():
        add(findings, "WARN", "clang-ast-script", "missing scripts/run-clang-ast.sh")
    if not (root / "include" / "linscp" / "DebugLog.h").is_file():
        add(findings, "FAIL", "debug-log-header", "missing include/linscp/DebugLog.h")
    if not (root / "debug.log").exists():
        add(findings, "WARN", "root-debug-log", "root debug.log is absent before runtime")
    if not (root / "config.ini").is_file() or not (root / "linscp.sqlite3").is_file():
        add(findings, "WARN", "portable-profile", "missing config.ini or linscp.sqlite3 test profile")
    if not (root / "docs" / "HANDBOOK_CPP_APPLICATION.md").is_file():
        add(findings, "WARN", "handbook-doc", "missing docs/HANDBOOK_CPP_APPLICATION.md")
    if not (root / "tools" / "handbook_cpp_detector.py").is_file():
        add(findings, "FAIL", "detector-self", "missing tools/handbook_cpp_detector.py")
    if not cpp_files or not header_files:
        add(findings, "FAIL", "cpp-inventory", f"cpp={len(cpp_files)} headers={len(header_files)}")
    if not tests:
        add(findings, "WARN", "tests-present", "tests/ contains no files")
    if porting_status:
        add(findings, "FAIL", "porting-status-clutter", f"{len(porting_status)} status files remain")
    if nested_zips:
        add(findings, "FAIL", "nested-zips", f"{len(nested_zips)} zip files remain inside repo")
    if pycache_or_pyc:
        add(findings, "WARN", "python-cache", f"{len(pycache_or_pyc)} cache artifacts remain")

    session_store = read_text(root / "src" / "core" / "SessionStore.cpp")
    non_store_sqlite = []
    for path in files:
        if path.suffix.lower() not in CPP_EXTS | HEADER_EXTS:
            continue
        rel = path.relative_to(root).as_posix()
        text = read_text(path)
        if "sqlite3_open" in text and rel != "src/core/SessionStore.cpp":
            non_store_sqlite.append(rel)
        if "sqlite3_exec" in text and rel != "src/core/SessionStore.cpp":
            non_store_sqlite.append(rel)
    if non_store_sqlite:
        add(findings, "FAIL", "db-abstraction", "raw sqlite use outside SessionStore: " + ", ".join(sorted(set(non_store_sqlite))[:12]))
    if "sqlite3_busy_timeout" not in session_store:
        add(findings, "FAIL", "sqlite-busy-timeout", "SessionStore lacks sqlite3_busy_timeout")
    if "sqlite-busy-retry" not in session_store:
        add(findings, "WARN", "sqlite-retry-trace", "SessionStore lacks sqlite busy retry trace")

    debug_sources = [p for p in files if p.suffix.lower() in CPP_EXTS | HEADER_EXTS and "DebugLogLine" in read_text(p)]
    if len(debug_sources) < 3:
        add(findings, "WARN", "debug-coverage", f"only {len(debug_sources)} C++ files call DebugLogLine")

    appcore_text = read_text(root / "src" / "app" / "AppCore.cpp") + "\n" + read_text(root / "src" / "core" / "WinSCP.cpp")
    required_tokens = [
        "winscp-registry-export-scan-file",
        "winscp-registry-session-section",
        "winscp-import-session-save",
        "core-command-start",
        "release-package-audit",
        "handbook-audit",
        "PROCESS core-command",
        "SUCCESS!",
        "FAILED!",
    ]
    for token in required_tokens:
        if token not in appcore_text:
            add(findings, "WARN", "trace-token", f"missing trace token {token}")

    gui_text = read_text(root / "linscp-gui")
    for token in ["gui-trace", "remote-render-start", "sessions-refresh", "winscp-prepaint-import", "step-verify", "PROCESS", "SUCCESS!", "FAILED!"]:
        if token not in gui_text:
            add(findings, "WARN", "gui-trace-token", f"missing GUI trace/verification token {token}")

    makefile = read_text(root / "Makefile")
    for target in ["ast", "build-only", "check-core", "handbook-audit", "handbook-detector"]:
        if not re.search(rf"(^|\n){re.escape(target)}\s*:", makefile):
            add(findings, "WARN", "make-target", f"missing make {target}")

    version = first_version(root)
    blockers = sum(1 for f in findings if f.level == "FAIL")
    warnings = sum(1 for f in findings if f.level == "WARN")

    print("handbook-detector=start")
    print(f"root={root.as_posix()}")
    print(f"version={version}")
    print(f"cpp-file-count={len(cpp_files)}")
    print(f"header-file-count={len(header_files)}")
    print(f"test-file-count={len(tests)}")
    print(f"file-count={len(files)}")
    for finding in findings:
        print(f"check.{finding.key}={finding.level.lower()} {finding.detail}")
    print(f"handbook-detector-blockers={blockers}")
    print(f"handbook-detector-warnings={warnings}")
    if blockers or (args.strict and warnings):
        print("handbook-detector=warn")
        return 2 if blockers else 4
    print("handbook-detector=pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
