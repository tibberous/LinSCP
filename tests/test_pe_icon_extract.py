#!/usr/bin/env python3
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.pe_icon_extract import extract_icon_bytes, is_probable_windows_executable


def build_synthetic_pe_icon(path: Path) -> None:
    resource_rva = 0x1000
    resource_raw = 0x400
    resource_size = 0x400
    optional_size = 240
    pe_offset = 0x80

    # A tiny, intentionally fake icon payload. It only needs to prove that the
    # PE RT_GROUP_ICON -> RT_ICON reconstruction pipeline preserves bytes.
    icon_payload = b"LINSCPIconPayload"
    group_data = struct.pack("<HHH", 0, 1, 1)
    group_data += struct.pack("<BBBBHHIH", 16, 16, 0, 0, 1, 32, len(icon_payload), 1)

    root_dir = 0
    icon_type_dir = 32
    icon_name_dir = 56
    group_type_dir = 80
    group_name_dir = 104
    icon_data_entry = 128
    group_data_entry = 144
    group_payload_offset = 160
    icon_payload_offset = 192

    rsrc = bytearray(resource_size)

    def dir_header(offset: int, id_count: int) -> None:
        struct.pack_into("<IIHHHH", rsrc, offset, 0, 0, 0, 0, 0, id_count)

    def entry(offset: int, name_id: int, target: int, is_dir: bool) -> None:
        struct.pack_into("<II", rsrc, offset, name_id, target | (0x80000000 if is_dir else 0))

    dir_header(root_dir, 2)
    entry(16, 3, icon_type_dir, True)
    entry(24, 14, group_type_dir, True)

    dir_header(icon_type_dir, 1)
    entry(icon_type_dir + 16, 1, icon_name_dir, True)
    dir_header(icon_name_dir, 1)
    entry(icon_name_dir + 16, 1033, icon_data_entry, False)

    dir_header(group_type_dir, 1)
    entry(group_type_dir + 16, 1, group_name_dir, True)
    dir_header(group_name_dir, 1)
    entry(group_name_dir + 16, 1033, group_data_entry, False)

    struct.pack_into("<IIII", rsrc, icon_data_entry, resource_rva + icon_payload_offset, len(icon_payload), 0, 0)
    struct.pack_into("<IIII", rsrc, group_data_entry, resource_rva + group_payload_offset, len(group_data), 0, 0)
    rsrc[group_payload_offset:group_payload_offset + len(group_data)] = group_data
    rsrc[icon_payload_offset:icon_payload_offset + len(icon_payload)] = icon_payload

    dos = bytearray(pe_offset)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, pe_offset)

    pe = bytearray()
    pe.extend(b"PE\0\0")
    # IMAGE_FILE_HEADER
    pe.extend(struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, optional_size, 0x0002))
    optional = bytearray(optional_size)
    struct.pack_into("<H", optional, 0, 0x20B)
    data_dir = 112 + 2 * 8
    struct.pack_into("<II", optional, data_dir, resource_rva, resource_size)
    pe.extend(optional)
    # IMAGE_SECTION_HEADER for .rsrc
    section = bytearray(40)
    section[0:8] = b".rsrc\0\0\0"
    struct.pack_into("<IIIIIIHHI", section, 8, resource_size, resource_rva, resource_size, resource_raw, 0, 0, 0, 0, 0x40000040)
    pe.extend(section)

    full = dos + pe
    if len(full) > resource_raw:
        raise AssertionError("synthetic PE headers overran resource raw offset")
    full.extend(b"\0" * (resource_raw - len(full)))
    full.extend(rsrc)
    path.write_bytes(bytes(full))


def main() -> int:
    work = ROOT / "build" / "pe-icon-test"
    work.mkdir(parents=True, exist_ok=True)
    sample = work / "sample.exe"
    build_synthetic_pe_icon(sample)
    if not is_probable_windows_executable(sample):
        print("FAILED: sample was not detected as probable PE executable")
        return 1
    ico = extract_icon_bytes(sample)
    if ico[:6] != struct.pack("<HHH", 0, 1, 1):
        print("FAILED: ICO header mismatch")
        return 1
    if b"LINSCPIconPayload" not in ico:
        print("FAILED: icon payload was not preserved")
        return 1
    print("LinSCP PE icon extraction smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
