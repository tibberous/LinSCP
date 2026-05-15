#!/usr/bin/env python3
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.lnk_resolve import parse_lnk, resolve_lnk_directory

HEADER_SIZE = 0x4C
CLSID = bytes.fromhex("0114020000000000c000000000000046")
HAS_RELATIVE_PATH = 0x00000008
IS_UNICODE = 0x00000080
FILE_ATTRIBUTE_DIRECTORY = 0x00000010


def make_relative_folder_lnk(relative: str) -> bytes:
    flags = HAS_RELATIVE_PATH | IS_UNICODE
    data = bytearray(HEADER_SIZE)
    struct.pack_into("<I", data, 0, HEADER_SIZE)
    data[4:20] = CLSID
    struct.pack_into("<I", data, 20, flags)
    struct.pack_into("<I", data, 24, FILE_ATTRIBUTE_DIRECTORY)
    encoded = relative.encode("utf-16le")
    data.extend(struct.pack("<H", len(relative)))
    data.extend(encoded)
    return bytes(data)


def main() -> int:
    with tempfile.TemporaryDirectory() as root_text:
        root = Path(root_text)
        target = root / "Target Folder"
        target.mkdir()
        shortcut = root / "Open Target.lnk"
        shortcut.write_bytes(make_relative_folder_lnk("Target Folder"))

        parsed = parse_lnk(shortcut)
        assert parsed is not None
        assert parsed.is_directory_hint
        assert parsed.relative_path == "Target Folder"

        resolved = resolve_lnk_directory(shortcut)
        assert resolved == target.resolve(), (resolved, target.resolve())

        missing = root / "Missing.lnk"
        missing.write_bytes(make_relative_folder_lnk("No Such Folder"))
        assert resolve_lnk_directory(missing) is None

    print("LinSCP .lnk folder shortcut resolver smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
