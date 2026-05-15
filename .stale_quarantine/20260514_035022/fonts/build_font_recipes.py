#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import tempfile
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

try:
    import brotli  # noqa: F401
except Exception:
    brotli = None

try:
    import zopfli  # noqa: F401
except Exception:
    zopfli = None

try:
    import cairosvg
except Exception:
    cairosvg = None


def _ensure_root_on_sys_path(root_dir: Path) -> None:
    root_text = str(Path(root_dir).resolve())
    if root_text not in sys.path:
        sys.path.insert(0, root_text)


def _module_optional(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


@dataclass
class GlyphSpec:
    codepoint: int
    source: str


@dataclass
class FontSpec:
    name: str
    format: str
    out: str
    base: str
    glyphs: List[GlyphSpec] = field(default_factory=list)


@dataclass
class MergePlan:
    fonts: List[FontSpec] = field(default_factory=list)


class EmbeddedFontStore:
    FONTS: Dict[str, str] = {}
    _loaded_from_trio = False

    @classmethod
    def populateFromTrioEmbeddedData(cls, root_dir: Path) -> None:
        if cls._loaded_from_trio:
            return
        _ensure_root_on_sys_path(root_dir)
        try:
            from triodesktop_embedded_data import TrioDesktopEmbeddedData
        except Exception:
            return
        factory = TrioDesktopEmbeddedData.StoredFilesLibrary.FileFactory
        for key in list(factory.allNames() or []):
            payload = factory.getBytes(key)
            if payload:
                cls.register(key, payload)
        cls._loaded_from_trio = True

    @classmethod
    def register(cls, name: str, raw_bytes: bytes) -> None:
        key = str(name or '').strip()
        if key:
            cls.FONTS[key] = base64.b64encode(raw_bytes).decode('ascii')

    @classmethod
    def hasKey(cls, key: str) -> bool:
        return str(key or '').strip() in cls.FONTS

    @classmethod
    def extractToTempPath(cls, key: str) -> Path:
        norm = str(key or '').strip()
        if norm not in cls.FONTS:
            raise KeyError(f'Embedded font key not found: {norm}')
        raw = base64.b64decode(cls.FONTS[norm])
        suffix = Path(norm).suffix or '.ttf'
        temp_dir = Path(tempfile.mkdtemp(prefix='fontmerge_'))
        out_path = temp_dir / f'{Path(norm).stem}{suffix}'
        out_path.write_bytes(raw)
        return out_path


class GlyphRecipeParser:
    @staticmethod
    def parseCodepoint(raw: str) -> int:
        value = str(raw or '').strip()
        if not value:
            raise ValueError('Empty glyph code')
        if value.startswith(('U+', 'u+')):
            return int(value[2:], 16)
        if value.startswith(('0x', '0X')):
            return int(value, 16)
        if value.isdigit():
            return int(value, 10)
        if len(value) == 1:
            return ord(value)
        raise ValueError(f'Unsupported glyph code format: {raw}')

    @classmethod
    def parseXml(cls, xml_path: str | Path) -> MergePlan:
        tree = ET.parse(str(xml_path))
        root = tree.getroot()
        if root.tag != 'glyphs':
            raise ValueError('Root tag must be <glyphs>')
        plan = MergePlan()
        for font_node in root.findall('font'):
            spec = FontSpec(
                name=str(font_node.get('name') or '').strip(),
                format=str(font_node.get('format') or '').strip().lower(),
                out=str(font_node.get('out') or '').strip(),
                base=str(font_node.get('base') or '').strip(),
            )
            if spec.format not in {'ttf', 'otf', 'woff', 'woff2'}:
                raise ValueError(f'Unsupported format: {spec.format}')
            if not spec.base or not spec.out:
                raise ValueError(f'Font spec missing base/out: {spec}')
            for glyph_node in font_node.findall('glyph'):
                code_text = glyph_node.get('code')
                source_text = str(glyph_node.get('source') or '').strip()
                if not code_text or not source_text:
                    raise ValueError(f'<glyph> in {spec.name!r} missing code/source')
                spec.glyphs.append(GlyphSpec(codepoint=cls.parseCodepoint(code_text), source=source_text))
            plan.fonts.append(spec)
        return plan


class FontResolver:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)

    def resolve(self, reference: str) -> Path:
        text = str(reference or '').strip()
        as_path = Path(text)
        if as_path.exists():
            return as_path
        rooted = self.root_dir / text
        if rooted.exists():
            return rooted
        fonts_rooted = self.root_dir / 'fonts' / text
        if fonts_rooted.exists():
            return fonts_rooted
        EmbeddedFontStore.populateFromTrioEmbeddedData(self.root_dir)
        if EmbeddedFontStore.hasKey(text):
            return EmbeddedFontStore.extractToTempPath(text)
        alias_name = Path(text).name
        if EmbeddedFontStore.hasKey(alias_name):
            return EmbeddedFontStore.extractToTempPath(alias_name)
        raise FileNotFoundError(f'Font source not found: {text}')


class FontComposer:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)
        self.resolver = FontResolver(self.root_dir)
        self._opened: Dict[str, TTFont] = {}

    def _load(self, reference: str) -> TTFont:
        key = str(reference or '').strip()
        if key not in self._opened:
            self._opened[key] = TTFont(str(self.resolver.resolve(reference)))
        return self._opened[key]

    @staticmethod
    def _best_cmap(font: TTFont) -> Dict[int, str]:
        cmap = font.getBestCmap() or {}
        if not cmap:
            raise ValueError('Font has no usable cmap')
        return cmap

    @staticmethod
    def _ensure_outline_font(font: TTFont) -> None:
        if 'glyf' not in font or 'hmtx' not in font or 'cmap' not in font:
            raise ValueError('This builder currently supports glyf/hmtx/cmap fonts')

    @staticmethod
    def _base_cell_width(font: TTFont) -> int:
        cmap = font.getBestCmap() or {}
        hmtx = font['hmtx']
        for cp in (0x30, 0x4D, 0x41, 0x20):
            name = cmap.get(cp)
            if name and name in hmtx.metrics:
                return int(hmtx.metrics[name][0])
        return int(round(font['head'].unitsPerEm * 0.60))

    @staticmethod
    def _target_box(font: TTFont, codepoint: int) -> Tuple[float, float, float]:
        asc = float(font['hhea'].ascent)
        desc = float(font['hhea'].descent)
        full_height = asc - desc
        cell_width = float(FontComposer._base_cell_width(font))
        if 0x2800 <= codepoint <= 0x28FF:
            return cell_width * 0.72, full_height * 0.74, cell_width
        if 0x2500 <= codepoint <= 0x259F or 0x1FB00 <= codepoint <= 0x1FBFF:
            return cell_width * 0.98, full_height * 0.96, cell_width
        if codepoint >= 0x1F000:
            return cell_width * 0.86, full_height * 0.78, cell_width
        return cell_width * 0.90, full_height * 0.88, cell_width

    @staticmethod
    def _unique_glyph_name(dest: TTFont, codepoint: int) -> str:
        existing = (dest.getBestCmap() or {}).get(codepoint)
        if existing:
            return existing
        order = set(dest.getGlyphOrder())
        base = f'trio_u{codepoint:04X}' if codepoint <= 0xFFFF else f'trio_u{codepoint:06X}'
        if base not in order:
            return base
        index = 2
        while f'{base}_{index}' in order:
            index += 1
        return f'{base}_{index}'

    def _transform_outline(self, donor: TTFont, donor_name: str, dest: TTFont, codepoint: int):
        self._ensure_outline_font(donor)
        self._ensure_outline_font(dest)
        glyph_set = donor.getGlyphSet()
        donor_glyph = glyph_set[donor_name]
        bounds_pen = BoundsPen(glyph_set)
        donor_glyph.draw(bounds_pen)
        bounds = bounds_pen.bounds
        _, _, advance_width = self._target_box(dest, codepoint)
        pen = TTGlyphPen(dest.getGlyphSet())
        if not bounds:
            return pen.glyph(), int(round(advance_width))
        x_min, y_min, x_max, y_max = [float(v) for v in bounds]
        glyph_w = max(x_max - x_min, 1.0)
        glyph_h = max(y_max - y_min, 1.0)
        box_w, box_h, advance_width = self._target_box(dest, codepoint)
        scale = min(box_w / glyph_w, box_h / glyph_h)
        if codepoint >= 0x1F000:
            scale = min(scale, 0.76)
        else:
            scale = min(scale, 1.10)
        glyph_center_x = ((x_min + x_max) / 2.0) * scale
        glyph_center_y = ((y_min + y_max) / 2.0) * scale
        dest_center_x = advance_width / 2.0
        dest_center_y = (float(dest['hhea'].ascent) + float(dest['hhea'].descent)) / 2.0
        dx = dest_center_x - glyph_center_x
        dy = dest_center_y - glyph_center_y
        transform_pen = TransformPen(pen, (scale, 0, 0, scale, dx, dy))
        donor_glyph.draw(transform_pen)
        return pen.glyph(), int(round(advance_width))


    @staticmethod
    def _default_vertical_metrics(dest: TTFont):
        if 'vmtx' not in dest:
            return None
        metrics = getattr(dest['vmtx'], 'metrics', {}) or {}
        default_metrics = metrics.get('.notdef')
        if default_metrics is None and metrics:
            default_metrics = next(iter(metrics.values()))
        if default_metrics is not None:
            advance_height = int(round(default_metrics[0]))
            top_side_bearing = int(round(default_metrics[1]))
            return advance_height, top_side_bearing
        advance_height = int(round(getattr(dest.get('vhea'), 'advanceHeightMax', getattr(dest['head'], 'unitsPerEm', 1000))))
        return advance_height, 0

    @staticmethod
    def _set_unicode_mapping(dest: TTFont, codepoint: int, glyph_name: str) -> None:
        updated = False
        for table in dest['cmap'].tables:
            if not table.isUnicode():
                continue
            if codepoint <= 0xFFFF and table.format in {4, 12, 13}:
                table.cmap[codepoint] = glyph_name
                updated = True
            elif codepoint > 0xFFFF and table.format in {12, 13}:
                table.cmap[codepoint] = glyph_name
                updated = True
        if not updated:
            raise ValueError('Destination font has no compatible Unicode cmap table')

    @staticmethod
    def _apply_name(dest: TTFont, name_text: str) -> None:
        if 'name' not in dest:
            return
        post_name = str(name_text or '').replace(' ', '')
        for record in dest['name'].names:
            try:
                if record.nameID in {1, 4}:
                    record.string = str(name_text or '').encode(record.getEncoding(), errors='replace')
                elif record.nameID == 6:
                    record.string = post_name.encode(record.getEncoding(), errors='replace')
            except Exception:
                pass

    @staticmethod
    def _set_output_flavor(dest: TTFont, fmt: str) -> None:
        dest.flavor = None
        if fmt == 'woff':
            dest.flavor = 'woff'
        elif fmt == 'woff2':
            if not _module_optional('brotli'):
                raise RuntimeError('WOFF2 output requires brotli')
            dest.flavor = 'woff2'
        elif fmt in {'ttf', 'otf'}:
            dest.flavor = None
        else:
            raise ValueError(f'Unsupported output format: {fmt}')

    def composeFont(self, spec: FontSpec) -> Path:
        base_path = self.resolver.resolve(spec.base)
        dest = TTFont(str(base_path), recalcBBoxes=True, recalcTimestamp=True)
        for glyph_spec in spec.glyphs:
            donor = self._load(glyph_spec.source)
            cmap = self._best_cmap(donor)
            donor_name = cmap.get(glyph_spec.codepoint)
            if not donor_name:
                raise ValueError(f'U+{glyph_spec.codepoint:04X} missing from donor {glyph_spec.source}')
            glyph_name = self._unique_glyph_name(dest, glyph_spec.codepoint)
            glyph_obj, advance_width = self._transform_outline(donor, donor_name, dest, glyph_spec.codepoint)
            dest['glyf'][glyph_name] = glyph_obj
            dest['hmtx'].metrics[glyph_name] = (advance_width, 0)
            vertical_metrics = self._default_vertical_metrics(dest)
            if vertical_metrics is not None:
                dest['vmtx'].metrics[glyph_name] = vertical_metrics
            order = list(dest.getGlyphOrder())
            if glyph_name not in order:
                order.append(glyph_name)
                dest.setGlyphOrder(order)
            self._set_unicode_mapping(dest, glyph_spec.codepoint, glyph_name)
        self._apply_name(dest, spec.name)
        self._set_output_flavor(dest, spec.format)
        out_path = self.root_dir / spec.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        dest.save(str(out_path))
        return out_path

    def composePlan(self, plan: MergePlan) -> List[Path]:
        return [self.composeFont(spec) for spec in plan.fonts]


class GlyphExtractor:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)
        self.resolver = FontResolver(self.root_dir)

    def extract(self, font_reference: str, code_text: str, out_path: Optional[str] = None, size: int = 256) -> Path:
        font_path = self.resolver.resolve(font_reference)
        codepoint = GlyphRecipeParser.parseCodepoint(code_text)
        font = TTFont(str(font_path))
        cmap = font.getBestCmap() or {}
        glyph_name = cmap.get(codepoint)
        if not glyph_name:
            raise ValueError(f'U+{codepoint:04X} not found in {font_reference}')
        if 'glyf' not in font:
            raise ValueError('Glyph extraction currently supports glyf outlines only')
        glyph_set = font.getGlyphSet()
        glyph = glyph_set[glyph_name]
        bounds_pen = BoundsPen(glyph_set)
        glyph.draw(bounds_pen)
        bounds = bounds_pen.bounds
        if not bounds:
            raise ValueError(f'U+{codepoint:04X} is blank or has no outline')
        x_min, y_min, x_max, y_max = [float(v) for v in bounds]
        path_pen = SVGPathPen(glyph_set)
        glyph.draw(path_pen)
        path_data = path_pen.getCommands()
        width = max(x_max - x_min, 1.0)
        height = max(y_max - y_min, 1.0)
        padding = size * 0.10
        scale = min((size - 2 * padding) / width, (size - 2 * padding) / height)
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}"><rect width="100%" height="100%" fill="white"/><path d="{path_data}" fill="black" transform="translate({padding - x_min * scale},{size - padding + y_min * scale}) scale({scale},-{scale})"/></svg>'''
        out = Path(out_path) if out_path else (self.root_dir / 'fonts' / 'previews' / f'{font_path.stem}_U{codepoint:04X}.png')
        out.parent.mkdir(parents=True, exist_ok=True)
        if not cairosvg:
            raise RuntimeError('cairosvg is required for --extract-glyph')
        cairosvg.svg2png(bytestring=svg.encode('utf-8'), write_to=str(out))
        return out


def dependency_report() -> str:
    checks = [
        ('fontTools.ttLib', _module_optional('fontTools.ttLib')),
        ('fontTools.merge', _module_optional('fontTools.merge')),
        ('fontTools.subset', _module_optional('fontTools.subset')),
        ('fontTools.ttx', _module_optional('fontTools.ttx')),
        ('brotli', _module_optional('brotli')),
        ('zopfli', _module_optional('zopfli')),
        ('cairosvg', _module_optional('cairosvg')),
        ('nanoemoji', _module_optional('nanoemoji')),
        ('fontforge', _module_optional('fontforge')),
        ('psMat', _module_optional('psMat')),
    ]
    return '\n'.join(f"{name}: {'SUCCESS' if ok else 'MISSING'}" for name, ok in checks)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument('--font-merge', dest='xml_path', help='Path to glyphs.xml recipe file')
    parser.add_argument('--extract-glyph', dest='extract_args', nargs=2, metavar=('FONT', 'CODE'), help='Extract one glyph image as PNG')
    parser.add_argument('--out', dest='out_path', help='Output path for --extract-glyph')
    parser.add_argument('--size', dest='size', type=int, default=256, help='Output pixel size for --extract-glyph')
    parser.add_argument('--report', action='store_true', help='Print dependency report before work')
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.report:
        print(dependency_report())
    if not args.xml_path and not args.extract_args:
        parser.error('Specify --font-merge <glyphs.xml> or --extract-glyph <font> <code>')
    root_dir = Path(__file__).resolve().parents[1]
    EmbeddedFontStore.populateFromTrioEmbeddedData(root_dir)
    if args.extract_args:
        out = GlyphExtractor(root_dir).extract(args.extract_args[0], args.extract_args[1], args.out_path, args.size)
        print(f'[EXTRACT-GLYPH] SUCCESS {out}')
        return 0
    xml_path = root_dir / args.xml_path if not Path(args.xml_path).is_absolute() else Path(args.xml_path)
    outputs = FontComposer(root_dir).composePlan(GlyphRecipeParser.parseXml(xml_path))
    for output in outputs:
        print(f'[FONT-MERGE] SUCCESS {output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
