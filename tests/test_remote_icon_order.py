#!/usr/bin/env python3
"""Regression test for the "icons jump around when you click into a folder" bug.

The remote file panel populates ``remote_entries_cache`` from raw SFTP server
output, which is unordered (often inode order).  Without an explicit sort, the
same folder renders differently on every click, and any re-render triggered by
an async thumbnail completion can also cause a visible reflow.

The fix in ``linscp-gui`` adds a stable "dirs first, then alpha" sort applied
once after parsing (matching the local-side ``refresh_local`` behavior and
WinSCP's default).  This test asserts:

1. The sort is deterministic (same input -> same output).
2. The sort is stable across repeated populates -- two different SFTP server
   orderings of the same listing collapse to the same display order.
3. Directories always come before files.
4. Within each group, ordering is case-insensitive alphabetical.
"""
from __future__ import annotations

import ast
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# linscp-gui is not a regular .py file (it's an unsuffixed executable script),
# so we extract the sort function via AST and exec it in an isolated namespace.
def _load_sort_remote_entries():
    source = (ROOT / "linscp-gui").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "sort_remote_entries":
            module = ast.Module(body=[node], type_ignores=[])
            ast.fix_missing_locations(module)
            namespace: dict = {}
            exec(compile(module, str(ROOT / "linscp-gui"), "exec"), namespace)
            return namespace["sort_remote_entries"]
    raise RuntimeError("sort_remote_entries not found in linscp-gui")


sort_remote_entries = _load_sort_remote_entries()


# Sample listing as it might come back from an SFTP server (unsorted).
SAMPLE = [
    ("Zebra.txt", "file", "1.2 KB", "/srv/Zebra.txt"),
    ("apple", "dir", "", "/srv/apple"),
    ("Banana", "dir", "", "/srv/Banana"),
    ("readme.md", "file", "512 B", "/srv/readme.md"),
    ("artwork.png", "file", "44 KB", "/srv/artwork.png"),
    ("docs", "dir", "", "/srv/docs"),
    (".hidden", "file", "0 B", "/srv/.hidden"),
    ("Alpha", "dir", "", "/srv/Alpha"),
]

EXPECTED_ORDER = [
    "Alpha", "apple", "Banana", "docs",      # dirs, case-insensitive alpha
    ".hidden", "artwork.png", "readme.md", "Zebra.txt",  # files, same
]


def test_deterministic():
    a = sort_remote_entries(SAMPLE)
    b = sort_remote_entries(SAMPLE)
    assert a == b, "sort should be deterministic for identical input"


def test_stable_across_server_orderings():
    """The fix: regardless of what order SFTP returns, display order is the same."""
    rng = random.Random(42)
    for trial in range(20):
        shuffled = list(SAMPLE)
        rng.shuffle(shuffled)
        result = sort_remote_entries(shuffled)
        names = [row[0] for row in result]
        assert names == EXPECTED_ORDER, (
            f"trial {trial} produced {names}, expected {EXPECTED_ORDER}"
        )


def test_dirs_before_files():
    result = sort_remote_entries(SAMPLE)
    seen_file = False
    for name, kind, _size, _full in result:
        if kind == "dir":
            assert not seen_file, f"directory {name} appeared after a file"
        else:
            seen_file = True


def test_alpha_within_groups():
    result = sort_remote_entries(SAMPLE)
    dirs = [name for name, kind, _s, _f in result if kind == "dir"]
    files = [name for name, kind, _s, _f in result if kind != "dir"]
    assert dirs == sorted(dirs, key=str.lower), "directories should be case-insensitive alpha"
    assert files == sorted(files, key=str.lower), "files should be case-insensitive alpha"


def test_status_entries_treated_as_files():
    """Status rows ('Empty directory', 'Not connected') use kind='status'."""
    rows = [
        ("Not connected", "status", "", "/"),
        ("alpha", "dir", "", "/alpha"),
    ]
    result = sort_remote_entries(rows)
    # 'alpha' is a dir, so it should come first, then status row.
    assert result[0][0] == "alpha"
    assert result[1][0] == "Not connected"


def test_empty_input():
    assert sort_remote_entries([]) == []


def test_single_entry():
    rows = [("only.txt", "file", "1 B", "/only.txt")]
    assert sort_remote_entries(rows) == rows


def main() -> int:
    tests = [
        test_deterministic,
        test_stable_across_server_orderings,
        test_dirs_before_files,
        test_alpha_within_groups,
        test_status_entries_treated_as_files,
        test_empty_input,
        test_single_entry,
    ]
    failures = 0
    for fn in tests:
        name = fn.__name__
        try:
            fn()
        except AssertionError as exc:
            print(f"  FAIL {name}: {exc}")
            failures += 1
        except Exception as exc:
            print(f"  ERROR {name}: {type(exc).__name__}: {exc}")
            failures += 1
        else:
            print(f"  ok   {name}")
    print(f"{len(tests) - failures}/{len(tests)} passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
