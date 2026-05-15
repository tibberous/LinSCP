#!/usr/bin/env python3
"""Extract Windows PE icon resources into ICO/PNG files for LinSCP.

This module is intentionally dependency-light. It parses the PE/COFF resource
section directly, reconstructs an ICO from RT_GROUP_ICON + RT_ICON resources,
and optionally uses Pillow to create a PNG preview for Tk.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

RT_ICON = 3
RT_GROUP_ICON = 14
RESOURCE_DIRECTORY_INDEX = 2
MAX_PE_BYTES = 256 * 1024 * 1024


class PEIconError(Exception):
    """Raised when a PE file does not contain an extractable icon."""


@dataclass(frozen=True)
class Section:
    name: str
    virtual_address: int
    virtual_size: int
    raw_pointer: int
    raw_size: int


@dataclass(frozen=True)
class PEView:
    data: bytes
    resource_rva: int
    resource_size: int
    resource_offset: int
    sections: tuple[Section, ...]


def _u16(data: bytes, offset: int) -> int:
    if offset + 2 > len(data):
        raise PEIconError("truncated u16")
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    if offset + 4 > len(data):
        raise PEIconError("truncated u32")
    return struct.unpack_from("<I", data, offset)[0]


def _read_file(path: Path) -> bytes:
    size = path.stat().st_size
    if size <= 0:
        raise PEIconError("empty file")
    if size > MAX_PE_BYTES:
        raise PEIconError(f"PE file is too large for icon preview safety limit: {size} bytes")
    return path.read_bytes()


def _parse_pe(path: Path) -> PEView:
    data = _read_file(path)
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise PEIconError("not a DOS/PE executable")
    pe_offset = _u32(data, 0x3C)
    if pe_offset <= 0 or pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise PEIconError("missing PE signature")

    file_header = pe_offset + 4
    section_count = _u16(data, file_header + 2)
    optional_size = _u16(data, file_header + 16)
    optional_offset = file_header + 20
    optional_end = optional_offset + optional_size
    if section_count <= 0 or optional_end > len(data):
        raise PEIconError("invalid PE optional header")

    magic = _u16(data, optional_offset)
    if magic == 0x10B:  # PE32
        data_directory_offset = optional_offset + 96
    elif magic == 0x20B:  # PE32+
        data_directory_offset = optional_offset + 112
    else:
        raise PEIconError(f"unsupported optional header magic: 0x{magic:04x}")

    resource_dir_offset = data_directory_offset + RESOURCE_DIRECTORY_INDEX * 8
    if resource_dir_offset + 8 > optional_end:
        raise PEIconError("PE resource directory not present")
    resource_rva = _u32(data, resource_dir_offset)
    resource_size = _u32(data, resource_dir_offset + 4)
    if resource_rva == 0 or resource_size == 0:
        raise PEIconError("PE has no resource directory")

    sections: list[Section] = []
    section_offset = optional_end
    for index in range(section_count):
        off = section_offset + index * 40
        if off + 40 > len(data):
            raise PEIconError("truncated PE section table")
        name = data[off:off + 8].split(b"\0", 1)[0].decode("ascii", "replace")
        virtual_size = _u32(data, off + 8)
        virtual_address = _u32(data, off + 12)
        raw_size = _u32(data, off + 16)
        raw_pointer = _u32(data, off + 20)
        sections.append(Section(name, virtual_address, virtual_size, raw_pointer, raw_size))

    def rva_to_offset(rva: int) -> int:
        for section in sections:
            span = max(section.virtual_size, section.raw_size)
            if section.virtual_address <= rva < section.virtual_address + span:
                delta = rva - section.virtual_address
                offset = section.raw_pointer + delta
                if offset < 0 or offset > len(data):
                    raise PEIconError("RVA maps beyond file")
                return offset
        raise PEIconError(f"RVA 0x{rva:x} does not map to a section")

    resource_offset = rva_to_offset(resource_rva)
    if resource_offset + min(resource_size, 16) > len(data):
        raise PEIconError("resource section maps beyond file")
    return PEView(data, resource_rva, resource_size, resource_offset, tuple(sections))


def _resource_directory_entries(view: PEView, directory_offset: int) -> list[tuple[int, int, bool]]:
    base = view.resource_offset
    absolute = base + directory_offset
    if absolute + 16 > len(view.data):
        raise PEIconError("truncated resource directory")
    named_count = _u16(view.data, absolute + 12)
    id_count = _u16(view.data, absolute + 14)
    total = named_count + id_count
    entries: list[tuple[int, int, bool]] = []
    table = absolute + 16
    for index in range(total):
        entry = table + index * 8
        if entry + 8 > len(view.data):
            raise PEIconError("truncated resource directory entry")
        name_raw = _u32(view.data, entry)
        offset_raw = _u32(view.data, entry + 4)
        # LinSCP icon preview currently ignores string-named resources and uses
        # numeric IDs. That covers standard icon groups in EXE/DLL files.
        if name_raw & 0x80000000:
            name_id = -1
        else:
            name_id = name_raw & 0xFFFF
        is_directory = bool(offset_raw & 0x80000000)
        offset = offset_raw & 0x7FFFFFFF
        entries.append((name_id, offset, is_directory))
    return entries


def _find_resource_leaf(view: PEView, resource_type: int, resource_id: Optional[int] = None) -> tuple[int, int] | None:
    for type_id, type_offset, type_is_dir in _resource_directory_entries(view, 0):
        if type_id != resource_type or not type_is_dir:
            continue
        for name_id, name_offset, name_is_dir in _resource_directory_entries(view, type_offset):
            if resource_id is not None and name_id != resource_id:
                continue
            if not name_is_dir:
                continue
            for _lang_id, data_entry_offset, lang_is_dir in _resource_directory_entries(view, name_offset):
                if lang_is_dir:
                    continue
                data_entry = view.resource_offset + data_entry_offset
                if data_entry + 16 > len(view.data):
                    raise PEIconError("truncated resource data entry")
                data_rva = _u32(view.data, data_entry)
                data_size = _u32(view.data, data_entry + 4)
                return data_rva, data_size
    return None


def _read_resource_data(view: PEView, data_rva: int, data_size: int) -> bytes:
    offset = _rva_to_offset(view, data_rva)
    if data_size < 0 or offset + data_size > len(view.data):
        raise PEIconError("resource data maps beyond file")
    return view.data[offset:offset + data_size]


def _rva_to_offset(view: PEView, rva: int) -> int:
    for section in view.sections:
        span = max(section.virtual_size, section.raw_size)
        if section.virtual_address <= rva < section.virtual_address + span:
            return section.raw_pointer + (rva - section.virtual_address)
    raise PEIconError(f"resource RVA 0x{rva:x} does not map to a section")


def extract_icon_bytes(path: os.PathLike[str] | str) -> bytes:
    """Return a reconstructed ICO file from the first PE icon group."""
    view = _parse_pe(Path(path))
    group_leaf = _find_resource_leaf(view, RT_GROUP_ICON, None)
    if group_leaf is None:
        raise PEIconError("PE has no RT_GROUP_ICON resource")
    group = _read_resource_data(view, *group_leaf)
    if len(group) < 6:
        raise PEIconError("truncated RT_GROUP_ICON data")
    reserved, icon_type, count = struct.unpack_from("<HHH", group, 0)
    if reserved != 0 or icon_type not in (1, 2) or count <= 0:
        raise PEIconError("invalid icon group header")
    expected = 6 + count * 14
    if expected > len(group):
        raise PEIconError("truncated icon group entries")

    icon_images: list[bytes] = []
    ico_entries = bytearray()
    image_offset = 6 + count * 16
    for index in range(count):
        entry_offset = 6 + index * 14
        width, height, colors, reserved_byte, planes, bit_count, bytes_in_res, icon_id = struct.unpack_from("<BBBBHHIH", group, entry_offset)
        leaf = _find_resource_leaf(view, RT_ICON, icon_id)
        if leaf is None:
            raise PEIconError(f"RT_ICON id {icon_id} referenced by group is missing")
        image = _read_resource_data(view, *leaf)
        if bytes_in_res and len(image) != bytes_in_res:
            # Some resource tools lie, so preserve the actual data length and keep going.
            bytes_in_res = len(image)
        ico_entries.extend(struct.pack("<BBBBHHII", width, height, colors, reserved_byte, planes, bit_count, len(image), image_offset))
        icon_images.append(image)
        image_offset += len(image)

    return struct.pack("<HHH", 0, 1, count) + bytes(ico_entries) + b"".join(icon_images)


def extract_icon_to_ico(path: os.PathLike[str] | str, output_path: os.PathLike[str] | str) -> Path:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(extract_icon_bytes(path))
    return output


def cache_key(path: os.PathLike[str] | str) -> str:
    source = Path(path)
    try:
        stat = source.stat()
        seed = f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8", "surrogatepass")
    except OSError:
        seed = str(source).encode("utf-8", "surrogatepass")
    return hashlib.sha256(seed).hexdigest()[:24]


def is_probable_windows_executable(path: os.PathLike[str] | str) -> bool:
    source = Path(path)
    if source.suffix.lower() not in {".exe", ".dll", ".scr", ".cpl", ".ocx", ".icl"}:
        return False
    try:
        with source.open("rb") as handle:
            return handle.read(2) == b"MZ"
    except OSError:
        return False


def ensure_cached_icon(path: os.PathLike[str] | str, cache_dir: os.PathLike[str] | str) -> Path | None:
    if not is_probable_windows_executable(path):
        return None
    cache = Path(cache_dir)
    ico = cache / f"{cache_key(path)}.ico"
    if ico.exists() and ico.stat().st_size > 0:
        return ico
    try:
        return extract_icon_to_ico(path, ico)
    except PEIconError:
        return None


def ensure_cached_png(path: os.PathLike[str] | str, cache_dir: os.PathLike[str] | str, size: int = 24) -> Path | None:
    ico = ensure_cached_icon(path, cache_dir)
    if ico is None:
        return None
    png = ico.with_suffix(".png")
    if png.exists() and png.stat().st_size > 0:
        return png
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    try:
        with Image.open(ico) as image:
            frames = []
            for frame_index in range(getattr(image, "n_frames", 1)):
                try:
                    image.seek(frame_index)
                except Exception:
                    break
                frame = image.copy().convert("RGBA")
                frames.append(frame)
            if not frames:
                return None
            best = max(frames, key=lambda img: (img.width * img.height, img.width))
            best.thumbnail((size, size))
            best.save(png, "PNG")
            return png
    except Exception:
        return None


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Extract the first Windows PE RT_GROUP_ICON/RT_ICON resource as an ICO file.")
    parser.add_argument("input", help="Windows EXE/DLL/SCR/CPL/OCX/ICL file")
    parser.add_argument("-o", "--output", help="Output .ico path")
    parser.add_argument("--png", action="store_true", help="Also create a PNG preview next to the ICO when Pillow is installed")
    parser.add_argument("--cache-dir", default=".cache/linscp/icons", help="Cache directory used when --output is omitted")
    args = parser.parse_args(argv)

    source = Path(args.input)
    output = Path(args.output) if args.output else Path(args.cache_dir) / f"{cache_key(source)}.ico"
    try:
        ico = extract_icon_to_ico(source, output)
        print(f"ico={ico}")
        if args.png:
            png = ensure_cached_png(source, ico.parent)
            print(f"png={png if png else '(pillow-unavailable-or-conversion-failed)'}")
        return 0
    except PEIconError as exc:
        print(f"pe-icon-error={exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
