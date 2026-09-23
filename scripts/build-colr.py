#!/usr/bin/env python3
"""Rebuild dist/TossFaceFontMac-{00..11}.{woff,woff2} as COLRv0 vector chunks.

Pipeline:
  1. Parse unicode-range chunks from dist/tossface.css (12 @font-face blocks).
  2. Collect uXXXX[_uYYYY...].svg from dist/svg (excluding the raster-only
     uE11E) plus the bare digit / keycap-base glyphs (zero.svg .. nine.svg,
     numbersign.svg, asterisk.svg) that upstream maps to U+0030-0039, U+0023
     and U+002A.
  3. Stage the SVGs under nanoemoji's file naming (u1F1F0_1F1F7.svg): nanoemoji's
     filename parser stops at the second "u" of u1F1F0_u1F1F7.svg and would
     compile the sequence as a single-codepoint glyph, losing the ligature.
  4. Build one COLRv0 master with nanoemoji, using upstream's advance width and
     glyph box so the vector glyphs sit exactly where the sbix bitmaps did.
  5. Add the zero-advance empty glyphs upstream has for U+FE0F and the emoji
     tag characters, mark U+FE0F as a GDEF mark that the ligature lookups
     ignore, and copy upstream's vertical metrics.
  6. Subset the master to each chunk's codepoint set, pin the head timestamps
     so a rebuild from the same SVGs is byte-identical, and emit woff2 + woff.

COLRv0 (not v1) because Safari has never shipped COLRv1 and does not fall back
when the glyf outlines are empty. Tossface artwork is solid fills only, so
COLRv0 reproduces it exactly.

Output filenames and chunk boundaries match the existing tossface.css; no CSS
or HTML change is required for downstream consumers.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SVG_DIR = DIST / "svg"
CSS = DIST / "tossface.css"

SVG_NAME_RE = re.compile(r"^u[0-9A-Fa-f]+(?:_u[0-9A-Fa-f]+)*\.svg$")
# uE11E is the toss logo bitmap (sbix-only); it has no vector artwork.
SKIP_GLYPHS = {"uE11E"}
INCOMPATIBLE_TAGS = re.compile(r"<image\b")
# Bare digits and keycap bases. Upstream (sbix and TossFaceFontWeb.otf) maps
# these codepoints to their own glyphs, and the keycap ligatures need them
# in cmap anyway.
BASE_GLYPHS = {
    "zero": 0x30, "one": 0x31, "two": 0x32, "three": 0x33, "four": 0x34,
    "five": 0x35, "six": 0x36, "seven": 0x37, "eight": 0x38, "nine": 0x39,
    "numbersign": 0x23, "asterisk": 0x2A,
}

# Upstream metrics (TossFaceFontMac sbix and TossFaceFontWeb.otf are 2048 upem),
# halved for the 1024 upem master: advance 2340, bitmap box y -380..1960,
# hhea/OS2 ascender 2030 and descender -534.
UPEM = 1024
ADVANCE = 1170
ART_ASCENDER, ART_DESCENDER = 980, -190  # where nanoemoji places the 40x40 viewBox
ASCENDER, DESCENDER = 1015, -267  # line metrics consumers already lay out with
# Upstream maps these to an empty zero-advance glyph so that a sequence never
# falls out of the font: U+FE0F and the emoji tag characters (U+E0061-E007A,
# U+E007F) that tossface.css lists in its unicode-ranges.
VS16 = 0xFE0F
EMPTY_GLYPHS = {VS16, *range(0xE0061, 0xE007B), 0xE007F}
# The SVG names carry no U+FE0F, so every ligature is built without it. A
# shaper only skips a mapped U+FE0F while matching if the font says so: HarfBuzz
# treats default-ignorables leniently, CoreText does not, and 1\uFE0F\u20E3 or
# \U0001F3F3\uFE0F\u200D\U0001F308 come apart in Safari. Classing U+FE0F as a
# GDEF mark and setting IgnoreMarks on the lookups makes every shaper skip it.
GDEF_CLASS_MARK = 3
LOOKUP_FLAG_IGNORE_MARKS = 0x0008

# 2000-01-01T00:00:00Z on the OpenType 1904 epoch. Zero makes fontTools warn
# that the timestamp "seems very low".
PINNED_TIMESTAMP = 3_029_529_600


def parse_chunks(css_text: str) -> list[set[int]]:
    chunks: list[set[int]] = []
    for _, body in re.findall(r"/\*\s*(\d+)\s*\*/[\s\S]*?unicode-range:\s*([^;]+);", css_text):
        cps: set[int] = set()
        for tok in re.split(r"[,\s]+", body.strip()):
            if not tok.upper().startswith("U+"):
                continue
            v = tok[2:]
            try:
                if "-" in v:
                    a, b = v.split("-")
                    lo, hi = int(a, 16), int(b, 16)
                else:
                    lo = hi = int(v, 16)
            except ValueError:
                continue
            if lo > 0x10FFFF or hi > 0x10FFFF:
                continue  # composite sequences in CSS are not single codepoints
            cps.update(range(lo, hi + 1))
        chunks.append(cps)
    return chunks


def collect_svgs(svg_dir: Path) -> list[tuple[str, Path]]:
    """Return (staged file name, source path) pairs for nanoemoji."""
    out: list[tuple[str, Path]] = []
    for p in sorted(svg_dir.iterdir()):
        if not p.is_file():
            continue
        if p.stem in BASE_GLYPHS:
            out.append((f"u{BASE_GLYPHS[p.stem]:04X}.svg", p))
            continue
        if not SVG_NAME_RE.match(p.name):
            continue
        if p.stem in SKIP_GLYPHS:
            continue
        if INCOMPATIBLE_TAGS.search(p.read_text(errors="ignore")):
            continue
        # u1F1F0_u1F1F7.svg -> u1F1F0_1F1F7.svg (see module docstring, step 3)
        out.append((p.name.replace("_u", "_"), p))
    return out


def build_master(svgs: list[tuple[str, Path]], work: Path) -> Path:
    staged = work / "svg"
    staged.mkdir()
    for name, src in svgs:
        shutil.copyfile(src, staged / name)
    cmd = [
        "nanoemoji",
        "--color_format", "glyf_colr_0",
        "--family", "Tossface",
        "--upem", str(UPEM),
        "--width", str(ADVANCE),
        "--ascender", str(ART_ASCENDER),
        "--descender", str(ART_DESCENDER),
        "--output_file", "Tossface.ttf",
        "--build_dir", str(work / "build"),
        *map(str, sorted(staged.glob("*.svg"))),
    ]
    subprocess.check_call(cmd)
    return finish_master(work / "build" / "Tossface.ttf", work / "Tossface-master.ttf")


def finish_master(src: Path, dest: Path) -> Path:
    """Add upstream's empty glyphs and vertical metrics to the nanoemoji output."""
    font = TTFont(str(src), recalcTimestamp=False)
    order = font.getGlyphOrder()
    glyf, hmtx = font["glyf"], font["hmtx"]
    for cp in sorted(EMPTY_GLYPHS - set(font.getBestCmap())):
        name = f"u{cp:04X}"
        order.append(name)
        glyf[name] = Glyph()
        hmtx[name] = (0, 0)
        for table in font["cmap"].tables:
            if table.isUnicode() and (cp <= 0xFFFF or table.format == 12):
                table.cmap[cp] = name
    font.setGlyphOrder(order)

    gdef = newTable("GDEF")
    gdef.table = otTables.GDEF()
    gdef.table.Version = 0x00010000
    gdef.table.GlyphClassDef = otTables.GlyphClassDef()
    gdef.table.GlyphClassDef.classDefs = {font.getBestCmap()[VS16]: GDEF_CLASS_MARK}
    gdef.table.AttachList = gdef.table.LigCaretList = gdef.table.MarkAttachClassDef = None
    font["GDEF"] = gdef
    for lookup in font["GSUB"].table.LookupList.Lookup:
        lookup.LookupFlag |= LOOKUP_FLAG_IGNORE_MARKS

    font["hhea"].ascent, font["hhea"].descent = ASCENDER, DESCENDER
    os2 = font["OS/2"]
    os2.sTypoAscender, os2.sTypoDescender = ASCENDER, DESCENDER
    os2.usWinAscent, os2.usWinDescent = ASCENDER, -DESCENDER
    font.save(str(dest))
    return dest


def subset_chunk(master: Path, codepoints: set[int], flavor: str, dest: Path) -> None:
    options = subset.Options()
    options.layout_features = ["*"]
    options.notdef_outline = True
    options.drop_tables = []
    options.passthrough_tables = True

    font = TTFont(str(master), recalcTimestamp=False)
    font["head"].created = font["head"].modified = PINNED_TIMESTAMP
    sub = subset.Subsetter(options=options)
    sub.populate(unicodes=codepoints)
    sub.subset(font)
    font.flavor = flavor
    font.save(str(dest))


def emit_chunk(master: Path, codepoints: set[int], out_woff2: Path, out_woff: Path,
               check_reproducible: bool) -> None:
    for flavor, dest in (("woff2", out_woff2), ("woff", out_woff)):
        subset_chunk(master, codepoints, flavor, dest)
        if check_reproducible:
            again = dest.with_suffix(dest.suffix + ".again")
            subset_chunk(master, codepoints, flavor, again)
            same = again.read_bytes() == dest.read_bytes()
            again.unlink()
            if not same:
                raise SystemExit(f"{dest.name}: subsetting twice gave different bytes")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-work", action="store_true", help="keep build dir")
    ap.add_argument("--no-check-reproducible", action="store_true",
                    help="skip subsetting each chunk twice to prove byte-identical output")
    ap.add_argument("--master", type=Path, metavar="TTF",
                    help="reuse this nanoemoji output (build/Tossface.ttf of a --keep-work run) "
                         "instead of running nanoemoji again")
    args = ap.parse_args()

    chunks = parse_chunks(CSS.read_text())
    print(f"chunks: {len(chunks)}; sizes: {[len(c) for c in chunks]}")

    svgs = collect_svgs(SVG_DIR)
    print(f"svgs: {len(svgs)}")

    work = Path(tempfile.mkdtemp(prefix="tossface-colr-"))
    print(f"work: {work}")
    try:
        if args.master:
            master = finish_master(args.master, work / "Tossface-master.ttf")
        else:
            master = build_master(svgs, work)
        print(f"master: {master.stat().st_size:,} bytes")

        for i, cps in enumerate(chunks):
            woff2 = DIST / f"TossFaceFontMac-{i:02d}.woff2"
            woff = DIST / f"TossFaceFontMac-{i:02d}.woff"
            emit_chunk(master, cps, woff2, woff, not args.no_check_reproducible)
            print(f"  {i:02d}: woff2={woff2.stat().st_size:,}  woff={woff.stat().st_size:,}")
    finally:
        if not args.keep_work:
            shutil.rmtree(work, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
