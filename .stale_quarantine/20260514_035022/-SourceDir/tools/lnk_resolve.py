#!/usr/bin/env python3
"""Resolve safe local-directory targets from Windows Shell Link (.lnk) files.

LinSCP uses this only for local-pane navigation. It does not execute shortcut
commands, arguments, icon locations, or remote targets. A .lnk is treated like a
folder symlink only when the resolved target already exists as a local directory.
"""
from __future__ import annotations

import os
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

_HEADER_SIZE = 0x4C
_LINK_CLSID = bytes.fromhex("0114020000000000c000000000000046")
_HAS_LINK_TARGET_ID_LIST = 0x00000001
_HAS_LINK_INFO = 0x00000002
_HAS_NAME = 0x00000004
_HAS_RELATIVE_PATH = 0x00000008
_HAS_WORKING_DIR = 0x00000010
_HAS_ARGUMENTS = 0x00000020
_HAS_ICON_LOCATION = 0x00000040
_IS_UNICODE = 0x00000080
_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_VOLUME_ID_AND_LOCAL_BASE_PATH = 0x00000001
_COMMON_NETWORK_RELATIVE_LINK_AND_PATH_SUFFIX = 0x00000002


@dataclass(frozen=True)
class ShellLinkTarget:
    """Best-effort parsed target details from a .lnk file."""

    is_directory_hint: bool
    link_info_path: str | None
    relative_path: str | None
    working_dir: str | None

    @property
    def candidates(self) -> tuple[str, ...]:
        values: list[str] = []
        for value in (self.link_info_path, self.relative_path):
            if value and value not in values:
                values.append(value)
        if self.working_dir and self.relative_path:
            joined = _join_windowsish(self.working_dir, self.relative_path)
            if joined and joined not in values:
                values.append(joined)
        return tuple(values)


def _u16(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        return 0
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        return 0
    return struct.unpack_from("<I", data, offset)[0]


def _read_c_string(data: bytes, offset: int, encoding: str = "mbcs") -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    raw = data[offset:end]
    if encoding == "mbcs":
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return raw.decode(enc, errors="replace").strip("\x00")
            except Exception:
                continue
        return raw.decode("latin-1", errors="replace").strip("\x00")
    return raw.decode(encoding, errors="replace").strip("\x00")


def _read_utf16z(data: bytes, offset: int) -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    end = offset
    limit = len(data) - 1
    while end < limit:
        if data[end : end + 2] == b"\x00\x00":
            break
        end += 2
    raw = data[offset:end]
    return raw.decode("utf-16le", errors="replace").strip("\x00")


def _read_string_data(data: bytes, offset: int, unicode_strings: bool) -> tuple[str, int]:
    if offset + 2 > len(data):
        return "", offset
    count = _u16(data, offset)
    offset += 2
    if unicode_strings:
        byte_count = count * 2
        raw = data[offset : offset + byte_count]
        return raw.decode("utf-16le", errors="replace").strip("\x00"), offset + byte_count
    raw = data[offset : offset + count]
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc, errors="replace").strip("\x00"), offset + count
        except Exception:
            continue
    return raw.decode("latin-1", errors="replace").strip("\x00"), offset + count


def _join_windowsish(base: str, suffix: str) -> str:
    if not base:
        return suffix
    if not suffix:
        return base
    if re.match(r"^[A-Za-z]:[\\/]", suffix) or suffix.startswith(("\\\\", "/")):
        return suffix
    return base.rstrip("\\/") + "\\" + suffix.lstrip("\\/")


def _parse_link_info(data: bytes, offset: int) -> tuple[str | None, int]:
    size = _u32(data, offset)
    if size < 0x1C or offset + size > len(data):
        return None, offset
    block = data[offset : offset + size]
    header_size = _u32(block, 4)
    flags = _u32(block, 8)
    local_base_offset = _u32(block, 16)
    common_path_suffix_offset = _u32(block, 24)
    local_base_unicode_offset = _u32(block, 28) if header_size >= 0x24 else 0
    suffix_unicode_offset = _u32(block, 32) if header_size >= 0x24 else 0

    local_base = ""
    suffix = ""
    if flags & _VOLUME_ID_AND_LOCAL_BASE_PATH:
        if local_base_unicode_offset:
            local_base = _read_utf16z(block, local_base_unicode_offset)
        if suffix_unicode_offset:
            suffix = _read_utf16z(block, suffix_unicode_offset)
        if not local_base and local_base_offset:
            local_base = _read_c_string(block, local_base_offset)
        if not suffix and common_path_suffix_offset:
            suffix = _read_c_string(block, common_path_suffix_offset)

    if not local_base and (flags & _COMMON_NETWORK_RELATIVE_LINK_AND_PATH_SUFFIX):
        if suffix_unicode_offset:
            suffix = _read_utf16z(block, suffix_unicode_offset)
        elif common_path_suffix_offset:
            suffix = _read_c_string(block, common_path_suffix_offset)

    target = _join_windowsish(local_base, suffix) if (local_base or suffix) else None
    return target or None, offset + size


def parse_lnk(path: str | Path) -> ShellLinkTarget | None:
    """Parse enough of a Shell Link to recover likely local target paths."""

    source = Path(path)
    data = source.read_bytes()
    if len(data) < _HEADER_SIZE:
        return None
    if _u32(data, 0) != _HEADER_SIZE or data[4:20] != _LINK_CLSID:
        return None
    flags = _u32(data, 20)
    file_attrs = _u32(data, 24)
    is_dir_hint = bool(file_attrs & _FILE_ATTRIBUTE_DIRECTORY)
    offset = _HEADER_SIZE
    if flags & _HAS_LINK_TARGET_ID_LIST:
        id_list_size = _u16(data, offset)
        offset += 2 + id_list_size
        if offset > len(data):
            return ShellLinkTarget(is_dir_hint, None, None, None)

    link_info_path: str | None = None
    if flags & _HAS_LINK_INFO:
        link_info_path, offset = _parse_link_info(data, offset)

    unicode_strings = bool(flags & _IS_UNICODE)
    relative_path: str | None = None
    working_dir: str | None = None
    for bit, name in (
        (_HAS_NAME, "name"),
        (_HAS_RELATIVE_PATH, "relative"),
        (_HAS_WORKING_DIR, "working"),
        (_HAS_ARGUMENTS, "args"),
        (_HAS_ICON_LOCATION, "icon"),
    ):
        if not (flags & bit):
            continue
        value, offset = _read_string_data(data, offset, unicode_strings)
        if name == "relative" and value:
            relative_path = value
        elif name == "working" and value:
            working_dir = value

    return ShellLinkTarget(is_dir_hint, link_info_path, relative_path, working_dir)


def _strip_file_url(value: str) -> str:
    if value.lower().startswith("file://"):
        return value[7:]
    return value


def _windows_to_posixish(value: str) -> str:
    value = _strip_file_url(value).strip().strip("\x00")
    value = value.replace("/", os.sep).replace("\\", os.sep)
    # Keep drive-letter paths relative by default; candidates below add common roots.
    if re.match(r"^[A-Za-z]:" + re.escape(os.sep), value):
        return value[2:]
    return value


def candidate_paths_for_lnk_target(target: str, shortcut_path: str | Path) -> tuple[Path, ...]:
    """Return safe local candidate paths for a parsed LNK target string."""

    shortcut = Path(shortcut_path).expanduser()
    parent = shortcut.parent
    raw = target.strip().strip("\x00")
    if not raw:
        return ()
    if raw.startswith("\\\\"):
        return ()
    candidates: list[Path] = []
    posixish = _windows_to_posixish(raw)
    raw_path = Path(posixish).expanduser()
    if raw_path.is_absolute():
        candidates.append(raw_path)
    else:
        candidates.append(parent / raw_path)

    drive_match = re.match(r"^([A-Za-z]):[\\/](.*)$", raw)
    if drive_match:
        drive = drive_match.group(1).lower()
        tail = drive_match.group(2).replace("\\", os.sep).replace("/", os.sep)
        home = Path.home()
        extra_roots = [
            Path(f"/mnt/{drive}"),
            Path(f"/media/{os.environ.get('USER', '')}"),
            Path(f"/run/media/{os.environ.get('USER', '')}"),
            home / "mnt" / drive,
        ]
        for root in extra_roots:
            if root.name == "":
                continue
            candidates.append(root / tail)
        # If the shortcut sits on a mounted Windows volume, a same-volume tail
        # often resolves better than hardcoding /mnt/c.
        parts = [part for part in Path(tail).parts if part not in (os.sep, "")]
        for ancestor in (parent, *parent.parents):
            if not parts:
                break
            probe = ancestor.joinpath(*parts)
            candidates.append(probe)

    if raw.startswith("."):
        candidates.append((parent / raw.replace("\\", os.sep)).resolve(strict=False))

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = str(candidate.expanduser().resolve(strict=False))
        except Exception:
            key = str(candidate)
        if key not in seen:
            seen.add(key)
            deduped.append(Path(key))
    return tuple(deduped)


def resolve_lnk_directory(path: str | Path) -> Path | None:
    """Resolve a .lnk to an existing local directory, or return None."""

    source = Path(path).expanduser()
    if source.suffix.lower() != ".lnk" or not source.is_file():
        return None
    try:
        parsed = parse_lnk(source)
    except Exception:
        return None
    if parsed is None:
        return None
    for target in parsed.candidates:
        for candidate in candidate_paths_for_lnk_target(target, source):
            try:
                if candidate.exists() and candidate.is_dir():
                    return candidate.resolve()
            except OSError:
                continue
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: lnk_resolve.py SHORTCUT.lnk", file=sys.stderr)
        return 2
    resolved = resolve_lnk_directory(argv[1])
    if resolved is None:
        print("lnk-target-directory=")
        return 1
    print(f"lnk-target-directory={resolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
