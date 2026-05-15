#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
import re
from datetime import datetime
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run lightweight Claude-style project detectors.")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--detector", required=True, choices=["monkey", "bypass", "rawsql", "recursion", "swallowed"])
    parser.add_argument("--targets", nargs="*", default=[])
    return parser.parse_args()


def collect_targets(base: Path, names: list[str]) -> list[Path]:
    if not names:
        names = ["start.py", "start_full.py", "cutiepy.py"]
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


def line_findings(base: Path, targets: list[Path], detector: str) -> list[dict[str, object]]:
    patterns = {
        "rawsql": [r"\.cursor\s*\(", r"sqlite3\.connect\s*\(", r"pymysql\.connect\s*\(", r"mysql\.connector\.connect\s*\(", r"session\.execute\s*\(", r"exec_driver_sql\s*\("],
        "monkey": [r"setattr\s*\([^,]+,\s*['\"][A-Za-z_][A-Za-z0-9_]+['\"]", r"\.\s*[A-Za-z_][A-Za-z0-9_]+\s*=\s*types\.MethodType"],
        "bypass": [r"processing\.Process\s*\(", r"processing\.Timer\s*\(", r"subprocess\.run\s*\(", r"subprocess\.Popen\s*\(", r"QTimer\.singleShot\s*\("],
    }
    findings: list[dict[str, object]] = []
    for path in targets:
        rel = str(path.relative_to(base)) if path.is_relative_to(base) else str(path)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for lineno, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for pattern in patterns.get(detector, []):
                if re.search(pattern, line):
                    if detector == "rawsql" and "Detector" in line:
                        continue
                    severity = "medium" if detector == "bypass" else "high"
                    findings.append({"file": rel, "line": lineno, "severity": severity, "message": f"{detector} pattern: {pattern}", "text": stripped[:220]})
    return findings


def recursion_findings(base: Path, targets: list[Path]) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for path in targets:
        rel = str(path.relative_to(base)) if path.is_relative_to(base) else str(path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError as exc:
            findings.append({"file": rel, "line": exc.lineno or 0, "severity": "high", "message": f"syntax error during recursion scan: {exc.msg}"})
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == node.name:
                        findings.append({"file": rel, "line": getattr(child, "lineno", node.lineno), "severity": "medium", "message": f"possible direct recursion: {node.name}"})
    return findings


def swallowed_findings(base: Path, targets: list[Path]) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for path in targets:
        rel = str(path.relative_to(base)) if path.is_relative_to(base) else str(path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                body = [item for item in node.body if not (isinstance(item, ast.Expr) and isinstance(getattr(item, "value", None), ast.Constant) and isinstance(item.value.value, str))]
                if len(body) == 1 and isinstance(body[0], ast.Pass):
                    findings.append({"file": rel, "line": node.lineno, "severity": "high", "message": "except block only passes"})
                elif len(body) == 1 and isinstance(body[0], (ast.Return, ast.Continue, ast.Break)):
                    findings.append({"file": rel, "line": node.lineno, "severity": "medium", "message": "except block exits without logging"})
    return findings


def main() -> int:
    args = parse_args()
    base = Path(args.base_dir).resolve()
    targets = collect_targets(base, list(args.targets or []))
    if args.detector == "recursion":
        findings = recursion_findings(base, targets)
    elif args.detector == "swallowed":
        findings = swallowed_findings(base, targets)
    else:
        findings = line_findings(base, targets, args.detector)
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "detector": args.detector,
        "base_dir": str(base),
        "target_count": len(targets),
        "finding_count": len(findings),
        "high_count": sum(1 for f in findings if f.get("severity") == "high"),
        "medium_count": sum(1 for f in findings if f.get("severity") == "medium"),
        "findings": findings,
    }
    name_map = {"monkey": "MonkeyPatch", "bypass": "LifecycleBypass", "rawsql": "RawSQL", "recursion": "Recursion", "swallowed": "SwallowedExceptions"}
    stem = name_map[args.detector]
    (base / f"{stem}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    lines = [f"{stem} REPORT", "=" * (len(stem) + 7), "", f"Generated at: {payload['generated_at']}", f"Findings: {payload['finding_count']}", f"High: {payload['high_count']}", f"Medium: {payload['medium_count']}", ""]
    if findings:
        for item in findings[:250]:
            lines.append(f"{item['severity'].upper()} {item['file']}:{item['line']} {item['message']} :: {item.get('text', '')}")
        if len(findings) > 250:
            lines.append(f"... truncated {len(findings) - 250} additional findings")
    else:
        lines.append("No findings.")
    (base / f"{stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"[{stem}] Report written to {base / (stem + '.txt')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
