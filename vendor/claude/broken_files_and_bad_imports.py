#!/usr/bin/env python3
"""Detects wrong pip install names and dead file references in read contexts.

Two rules:
  WRONG_PIP_NAME  — import name differs from pip package name (e.g. cv2 → opencv-python)
  UNKNOWN_IMPORT  — import not found in stdlib, knownimports.txt, or pip list
  DEAD_FILE_READ  — string literal passed to open/read_text/read_bytes that doesn't exist on disk
"""
from __future__ import annotations
import ast, subprocess, sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding, build_parent_map
from vendor.claude.detector_runtime import tracedWriteText

OK_IMPORT   = 'badimport-ok'
OK_FILE     = 'deadfile-ok'

# ---------------------------------------------------------------------------
# WeirdImports: import_name → [correct pip package(s)]
# First entry is the preferred pip name.
# ---------------------------------------------------------------------------
WeirdImports: dict[str, list[str]] = {
    # Font / system packages — cannot pip install
    "fontforge":        ["fontforge (system package — apt/brew, not pip)"],
    "psMat":            ["fontforge (system package — apt/brew, not pip)"],

    # Famous import-name ≠ pip-name cases
    "PIL":              ["Pillow"],
    "cv2":              ["opencv-python", "opencv-python-headless"],
    "sklearn":          ["scikit-learn"],
    "skimage":          ["scikit-image"],
    "yaml":             ["PyYAML"],
    "bs4":              ["beautifulsoup4"],
    "serial":           ["pyserial"],
    "dateutil":         ["python-dateutil"],
    "dotenv":           ["python-dotenv"],
    "fitz":             ["PyMuPDF"],
    "wx":               ["wxPython"],

    # Windows / COM — all from one package
    "win32api":         ["pywin32"],
    "win32con":         ["pywin32"],
    "win32gui":         ["pywin32"],
    "win32com":         ["pywin32"],
    "pythoncom":        ["pywin32"],
    "pywintypes":       ["pywin32"],

    # Database / client drivers
    "MySQLdb":          ["mysqlclient"],
    "psycopg2":         ["psycopg2-binary", "psycopg2"],
    "pymysql":          ["PyMySQL"],

    # Crypto / security
    "OpenSSL":          ["pyOpenSSL"],
    "Crypto":           ["pycryptodome"],
    "Cryptodome":       ["pycryptodomex"],
    "jwt":              ["PyJWT"],
    "jose":             ["python-jose"],
    "dns":              ["dnspython"],

    # Documents / files
    "docx":             ["python-docx"],
    "pptx":             ["python-pptx"],
    "magic":            ["python-magic", "python-magic-bin"],
    "barcode":          ["python-barcode"],
    "slugify":          ["python-slugify"],

    # Google / cloud namespace packages
    "google.genai":           ["google-genai"],
    "google.generativeai":    ["google-generativeai"],
    "googleapiclient":        ["google-api-python-client"],
    "google.auth":            ["google-auth"],
    "google.protobuf":        ["protobuf"],
    "grpc":                   ["grpcio"],

    # Linux GUI / native bindings
    "gi":               ["PyGObject", "python3-gi"],
    "gi.repository":    ["PyGObject", "python3-gi"],
    "cairo":            ["pycairo"],
    "dbus":             ["dbus-python"],
    "apt":              ["python3-apt (system)"],
    "apt_pkg":          ["python3-apt (system)"],
    "rpm":              ["python3-rpm (system)"],
    "dnf":              ["python3-dnf (system)"],

    # Misc common traps
    "usb":              ["pyusb"],
    "Levenshtein":      ["python-Levenshtein"],
    "Bio":              ["biopython"],
    "pkg_resources":    ["setuptools"],
    "mpl_toolkits":     ["matplotlib"],
    "qdarkstyle":       ["QDarkStyle"],
    "zmq":              ["pyzmq"],
    "attr":             ["attrs"],
    "pynput":           ["pynput"],
    "pygetwindow":      ["PyGetWindow"],
    "pyperclip":        ["pyperclip"],
}

# Project-local top-level names we always skip
_LOCAL_ROOTS = frozenset({
    'classes', 'languages', 'vendor', 'tools', 'data', 'trio',
    'models', 'hooks', 'start', 'cutiepy', 'config', 'check_font',
    'pyaudioencoder_gui',
})

# Known system-installed extensions not on PyPI
_KNOWN_SYSTEM = frozenset({'openshot', 'libopenshot', 'shiboken6', 'shiboken2'})

# File extensions that make a string literal look like a file path
_FILE_EXTS = frozenset({
    '.py', '.txt', '.json', '.yaml', '.yml', '.xml', '.html', '.htm',
    '.css', '.js', '.ts', '.csv', '.tsv', '.cfg', '.ini', '.toml',
    '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.svg', '.webp', '.ico',
    '.otf', '.ttf', '.woff', '.woff2',
    '.mp3', '.mp4', '.wav', '.ogg', '.flac',
    '.pdf', '.docx', '.xlsx', '.pptx',
    '.zip', '.tar', '.gz', '.bz2', '.7z',
    '.db', '.sqlite', '.sqlite3', '.log', '.md',
})

_WRITE_CHARS = frozenset('wax')

_KNOWN_IMPORTS_TXT = Path(__file__).resolve().parent / 'knownimports.txt'


# ---------------------------------------------------------------------------
# KnownImports builder
# ---------------------------------------------------------------------------

def _build_known_imports() -> set[str]:
    """Load known import names from stdlib + knownimports.txt + pip list."""
    known: set[str] = set(sys.stdlib_module_names) | {
        '__future__', '_thread', 'antigravity', 'typing_extensions',
    }
    if _KNOWN_IMPORTS_TXT.exists():
        for raw in _KNOWN_IMPORTS_TXT.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if line and not line.startswith('#'):
                known.add(line)
    # Extend with whatever is actually installed right now
    try:
        out = subprocess.check_output(
            [sys.executable, '-m', 'pip', 'list', '--format=freeze'],
            text=True, stderr=subprocess.DEVNULL, timeout=20,
        )
        for pkg_line in out.splitlines():
            name = pkg_line.split('==')[0].strip()
            if not name:
                continue
            known.add(name)
            known.add(name.lower())
            known.add(name.lower().replace('-', '_'))
    except Exception:
        pass
    return known


# ---------------------------------------------------------------------------
# File-path literal extraction helpers
# ---------------------------------------------------------------------------

def _str_literal(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_read_mode(mode_node: ast.AST | None) -> bool:
    if mode_node is None:
        return True
    s = _str_literal(mode_node)
    if s is None:
        return False  # dynamic mode — skip
    return not any(c in _WRITE_CHARS for c in s)


def _looks_like_path(s: str) -> bool:
    if not s or len(s) > 300 or '\n' in s:
        return False
    p = Path(s)
    return p.suffix.lower() in _FILE_EXTS or ('/' in s or '\\' in s)


def _find_read_file_literals(tree: ast.AST) -> list[tuple[int, str]]:
    """Return (lineno, path_string) for string literals used in read-only file opens."""
    results: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func

        # open("path") or open("path", "r")
        if isinstance(fn, ast.Name) and fn.id == 'open':
            if not node.args:
                continue
            path_str = _str_literal(node.args[0])
            if not path_str or not _looks_like_path(path_str):
                continue
            mode_node = node.args[1] if len(node.args) > 1 else None
            for kw in node.keywords:
                if kw.arg == 'mode':
                    mode_node = kw.value
            if _is_read_mode(mode_node):
                results.append((node.lineno, path_str))

        # Path("...").read_text() / .read_bytes()
        elif (isinstance(fn, ast.Attribute)
              and fn.attr in ('read_text', 'read_bytes')
              and isinstance(fn.value, ast.Call)):
            inner = fn.value
            if (isinstance(inner.func, ast.Name)
                    and inner.func.id == 'Path'
                    and inner.args):
                path_str = _str_literal(inner.args[0])
                if path_str and _looks_like_path(path_str):
                    results.append((node.lineno, path_str))

    return results


# ---------------------------------------------------------------------------
# Local-module check
# ---------------------------------------------------------------------------

def _is_project_local(top: str, root: Path, path: Path) -> bool:
    if top in _LOCAL_ROOTS:
        return True
    if (root / f'{top}.py').exists() or (root / top / '__init__.py').exists():
        return True
    if (root / 'hooks' / f'{top}.py').exists():
        return True
    return False


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------

class BrokenFilesAndBadImportsDetector(Detector):
    NAME    = 'bfabi'
    VERSION = '1.0.0'
    REPORT_HEADER  = 'BROKEN FILES AND BAD IMPORTS DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/bfabi.txt'

    def __init__(self):
        self._known: set[str] | None = None

    def _get_known(self) -> set[str]:
        if self._known is None:
            self._known = _build_known_imports()
        return self._known

    # --- import analysis ---

    def _check_import(self, module: str, lineno: int, lines: list[str],
                      path: Path, root: Path, findings: list[Finding]) -> None:
        snippet = '\n'.join(lines[max(0, lineno - 2):min(len(lines), lineno + 1)])
        if OK_IMPORT in snippet:
            return

        top = module.split('.')[0]

        # WeirdImports: wrong pip name
        pip_names = WeirdImports.get(module) or WeirdImports.get(top)
        if pip_names:
            sample = lines[lineno - 1].strip()[:120] if 0 < lineno <= len(lines) else ''
            findings.append(Finding(
                path, lineno, 0, 'HIGH', 'WRONG_PIP_NAME',
                f"'import {top}' → pip install {pip_names[0]}  (NOT 'pip install {top}')",
                sample,
            ))
            return

        # stdlib / known system extension
        known = self._get_known()
        if top in known or top in _KNOWN_SYSTEM:
            return

        # project-local
        if _is_project_local(top, root, path):
            return

        sample = lines[lineno - 1].strip()[:120] if 0 < lineno <= len(lines) else ''
        findings.append(Finding(
            path, lineno, 0, 'LOW', 'UNKNOWN_IMPORT',
            f"'{top}' not found in stdlib, knownimports.txt, or pip list — verify pip package name",
            sample,
        ))

    # --- file-existence analysis ---

    def _check_file_reads(self, path: Path, lines: list[str], tree: ast.AST,
                          root: Path, findings: list[Finding]) -> None:
        for lineno, fpath in _find_read_file_literals(tree):
            snippet = '\n'.join(lines[max(0, lineno - 2):min(len(lines), lineno + 1)])
            if OK_FILE in snippet:
                continue
            for base in (path.parent, root):
                if (base / fpath).resolve().exists():
                    break
            else:
                sample = lines[lineno - 1].strip()[:120] if 0 < lineno <= len(lines) else ''
                findings.append(Finding(
                    path, lineno, 0, 'MEDIUM', 'DEAD_FILE_READ',
                    f"File not found: '{fpath}'",
                    sample,
                ))

    # --- Detector API ---

    def scan_file(self, path: Path, source: str, lines: list[str],
                  tree: ast.AST, root: Path) -> list[Finding]:
        findings: list[Finding] = []
        seen_top: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split('.')[0]
                    if top not in seen_top:
                        seen_top.add(top)
                        self._check_import(alias.name, node.lineno, lines, path, root, findings)
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    continue
                if node.module:
                    top = node.module.split('.')[0]
                    if top not in seen_top:
                        seen_top.add(top)
                        self._check_import(node.module, node.lineno, lines, path, root, findings)

        self._check_file_reads(path, lines, tree, root, findings)
        return findings

    def render_report(self, root: Path, files: list[Path], findings: list[Finding]) -> str:
        import datetime
        wrong_pip = [f for f in findings if f.rule == 'WRONG_PIP_NAME']
        unknown   = [f for f in findings if f.rule == 'UNKNOWN_IMPORT']
        dead_file = [f for f in findings if f.rule == 'DEAD_FILE_READ']

        lines_out = [
            self.REPORT_HEADER,
            '=' * len(self.REPORT_HEADER),
            f'Version: {self.VERSION}',
            f'Generated: {datetime.datetime.now().isoformat(timespec="seconds")}',
            f'Root: {root}',
            f'Files scanned: {len(files)}',
            f'WRONG_PIP_NAME: {len(wrong_pip)}  |  UNKNOWN_IMPORT: {len(unknown)}  |  DEAD_FILE_READ: {len(dead_file)}',
            '',
            'Suppress false positives:',
            '  imports  →  add  # badimport-ok  on or near the import line',
            '  files    →  add  # deadfile-ok   on or near the open() call',
            '',
        ]

        if wrong_pip:
            lines_out.append('── WRONG_PIP_NAME ─────────────────────────────────────────────')
            for f in wrong_pip:
                lines_out.append(f'  {f.render(root)}')
            lines_out.append('')

        if unknown:
            lines_out.append('── UNKNOWN_IMPORT ─────────────────────────────────────────────')
            for f in unknown:
                lines_out.append(f'  {f.render(root)}')
            lines_out.append('')

        if dead_file:
            lines_out.append('── DEAD_FILE_READ ─────────────────────────────────────────────')
            for f in dead_file:
                lines_out.append(f'  {f.render(root)}')
            lines_out.append('')

        if not findings:
            lines_out.append('All imports and file reads look clean.')

        return '\n'.join(lines_out) + '\n'


if __name__ == '__main__':
    BrokenFilesAndBadImportsDetector.main()
