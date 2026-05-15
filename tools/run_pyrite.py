#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Pyrite/Pyright or a conservative AST fallback report.")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--targets", nargs="*", default=[])
    parser.add_argument("--json-only", action="store_true")
    return parser.parse_args()


def collect_targets(base: Path, names: list[str]) -> list[Path]:
    if not names:
        names = ["start.py", "start_full.py", "cutiepy.py", "data.py", "languages.py", "classes"]
    out: list[Path] = []
    for name in names:
        path = (base / name).resolve()
        if path.is_dir():
            out.extend(sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts))
        elif path.exists() and path.suffix == ".py":
            out.append(path)
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in out:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def run_external_pyright(base: Path) -> tuple[bool, str, str, int]:
    pyright = shutil.which("pyright") or shutil.which("pyright-langserver")
    if not pyright or pyright.endswith("pyright-langserver"):
        return False, "", "pyright CLI not found", 127
    try:
        proc = subprocess_run_managed([pyright, "--project", str(base / "pyrightconfig.json")], cwd=str(base), text=True, capture_output=True, timeout=180)
        return True, proc.stdout, proc.stderr, proc.returncode
    except Exception as exc:
        return False, "", f"pyright failed: {type(exc).__name__}: {exc}", 2


def ast_fallback(base: Path, targets: list[Path]) -> tuple[list[dict[str, object]], list[str]]:
    diagnostics: list[dict[str, object]] = []
    lines: list[str] = []
    for path in targets:
        rel = str(path.relative_to(base)) if path.is_relative_to(base) else str(path)
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
            ast.parse(source, filename=rel)
            compile(source, rel, "exec")  # monkeypatch-ok: syntax-only compile check
            lines.append(f"OK {rel}")
        except SyntaxError as exc:
            diagnostics.append({"file": rel, "line": exc.lineno or 0, "column": exc.offset or 0, "message": exc.msg, "severity": "error"})
            lines.append(f"ERROR {rel}:{exc.lineno}:{exc.offset} {exc.msg}")
        except Exception as exc:
            diagnostics.append({"file": rel, "line": 0, "column": 0, "message": f"{type(exc).__name__}: {exc}", "severity": "error"})
            lines.append(f"ERROR {rel}: {type(exc).__name__}: {exc}")
    return diagnostics, lines



def subprocess_run_managed(command, **kwargs):
    timeout_value = kwargs.pop("timeout", None)
    check = bool(kwargs.pop("check", False))
    capture_output = bool(kwargs.pop("capture_output", False))
    if capture_output:
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
    proc = subprocess.Popen(command, **kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout_value)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
        raise subprocess.TimeoutExpired(command, timeout_value, output=stdout, stderr=stderr)
    completed = subprocess.CompletedProcess(command, int(proc.returncode or 0), stdout, stderr)
    if check and completed.returncode != 0:
        raise subprocess.CalledProcessError(completed.returncode, command, output=stdout, stderr=stderr)
    return completed

def main() -> int:
    args = parse_args()
    base = Path(args.base_dir).resolve()
    targets = collect_targets(base, list(args.targets or []))
    json_path = base / "Pyrite.json"
    text_path = base / "Pyrite.txt"
    used_external, stdout, stderr, code = run_external_pyright(base)
    diagnostics: list[dict[str, object]] = []
    mode = "pyright"
    detail_lines: list[str] = []
    if used_external:
        detail_lines = [stdout.strip(), stderr.strip()]
        if code != 0:
            diagnostics.append({"file": "pyright", "line": 0, "column": 0, "message": f"pyright exited {code}", "severity": "error"})
    else:
        mode = "fallback-ast"
        diagnostics, detail_lines = ast_fallback(base, targets)
        code = 0 if not diagnostics else 1
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "base_dir": str(base),
        "targets": [str(path.relative_to(base)) if path.is_relative_to(base) else str(path) for path in targets],
        "errors": sum(1 for d in diagnostics if d.get("severity") == "error"),
        "warnings": sum(1 for d in diagnostics if d.get("severity") == "warning"),
        "diagnostics": diagnostics,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report = ["PYRITE / PYRIGHT REPORT", "=======================", "", f"Generated at: {payload['generated_at']}", f"Mode: {mode}", f"Errors: {payload['errors']}", f"Warnings: {payload['warnings']}", "", "DETAILS:", *[line for line in detail_lines if line], ""]
    text_path.write_text("\n".join(report), encoding="utf-8")
    if args.json_only:
        print(json.dumps(payload, indent=2))
    else:
        print("\n".join(report))
        print(f"[PYRITE] Report written to {text_path}")
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
