#!/usr/bin/env python3
"""Verify the dist/TossFaceFontMac-{00..11}.{woff,woff2} chunks built by build-colr.py.

Checks (exit code 1 on any failure):
  1. Every chunk is COLR version 0 with a CPAL table and no sbix table.
     COLRv1 never renders in Safari, and does not fall back either.
  2. Sequence ligatures (flag, skin tone, ZWJ family, ZWJ profession, keycap)
     exist in every chunk whose unicode-range covers all of their codepoints,
     and U+FE0F is a GDEF mark that every GSUB lookup ignores, so 1\uFE0F\u20E3
     still ligates.
  3. Every chunk's cmap covers its unicode-range, for the codepoints that
     dist/svg provides at all.
  4. head.created / head.modified are pinned, so rebuilds are byte-identical.
  5. Advance width, vertical metrics and the empty U+FE0F glyph match upstream.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

_spec = importlib.util.spec_from_file_location("build_colr", ROOT / "scripts" / "build-colr.py")
build_colr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_colr)

ZWJ, VS16 = 0x200D, 0xFE0F
# Emoji tag characters (subdivision flags) only ever appear inside sequences.
TAG_CHARS = set(range(0xE0020, 0xE0080))

SEQUENCES = {
    "\U0001F1F0\U0001F1F7 flag":          (0x1F1F0, 0x1F1F7),
    "\U0001F44B\U0001F3FB skin tone":     (0x1F44B, 0x1F3FB),
    "\U0001F468‍\U0001F469‍\U0001F467 ZWJ family": (0x1F468, ZWJ, 0x1F469, ZWJ, 0x1F467),
    "\U0001F9D1‍\U0001F4BB ZWJ profession": (0x1F9D1, ZWJ, 0x1F4BB),
    "1⃣ keycap":                     (0x31, 0x20E3),
}


def find_ligature(font: TTFont, codepoints: tuple[int, ...]) -> str | None:
    """Return the ligature glyph name for the codepoint sequence, if the GSUB has one."""
    if "GSUB" not in font:
        return None
    cmap = font.getBestCmap()
    try:
        glyphs = [cmap[cp] for cp in codepoints]
    except KeyError:
        return None
    first, rest = glyphs[0], glyphs[1:]
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for st in lookup.SubTable:
            if st.LookupType == 7:  # extension
                st = st.ExtSubTable
            if st.LookupType != 4:
                continue
            for lig in st.ligatures.get(first, []):
                if lig.Component == rest:
                    return lig.LigGlyph
    return None


def svg_codepoints() -> set[int]:
    cps: set[int] = set()
    for name, _ in build_colr.collect_svgs(build_colr.SVG_DIR):
        for tok in name[:-4].lstrip("u").split("_"):
            cps.add(int(tok, 16))
    return cps


def main() -> int:
    chunks = build_colr.parse_chunks(build_colr.CSS.read_text())
    provided = svg_codepoints() | build_colr.EMPTY_GLYPHS
    failures: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("  ok  " if ok else "  FAIL") + " " + msg)
        if not ok:
            failures.append(msg)

    fonts: dict[tuple[int, str], TTFont] = {}
    for i in range(len(chunks)):
        for ext in ("woff2", "woff"):
            path = DIST / f"TossFaceFontMac-{i:02d}.{ext}"
            fonts[(i, ext)] = TTFont(str(path))

    print("1. color table format")
    for (i, ext), font in fonts.items():
        colr = font["COLR"].version if "COLR" in font else None
        check(colr == 0 and "CPAL" in font and "sbix" not in font,
              f"{i:02d}.{ext}: COLR v{colr}, CPAL={'CPAL' in font}, sbix={'sbix' in font}")

    print("2. sequence ligatures")
    for label, seq in SEQUENCES.items():
        expected = {i for i, cps in enumerate(chunks) if all(cp in cps for cp in seq)}
        found = {i for i in range(len(chunks)) if find_ligature(fonts[(i, "woff2")], seq)}
        found_woff = {i for i in range(len(chunks)) if find_ligature(fonts[(i, "woff")], seq)}
        check(bool(expected) and found == expected and found_woff == expected,
              f"{label}: chunks {sorted(found)} (expected {sorted(expected)})")

    for (i, ext), font in fonts.items():
        cmap = font.getBestCmap()
        classes = font["GDEF"].table.GlyphClassDef.classDefs if "GDEF" in font else {}
        flags = [lk.LookupFlag for lk in font["GSUB"].table.LookupList.Lookup] if "GSUB" in font else []
        check(classes.get(cmap.get(VS16)) == build_colr.GDEF_CLASS_MARK
              and all(f & build_colr.LOOKUP_FLAG_IGNORE_MARKS for f in flags),
              f"{i:02d}.{ext}: U+FE0F GDEF class={classes.get(cmap.get(VS16))}, lookup flags={flags}")

    print("3. cmap coverage of unicode-range")
    for i, cps in enumerate(chunks):
        for ext in ("woff2", "woff"):
            cmap = set(fonts[(i, ext)].getBestCmap())
            wanted = (cps & provided) - TAG_CHARS
            missing = wanted - cmap
            check(not missing,
                  f"{i:02d}.{ext}: {len(cmap)} codepoints; missing "
                  f"{[f'U+{c:04X}' for c in sorted(missing)[:8]]}" if missing else
                  f"{i:02d}.{ext}: {len(cmap)} codepoints cover the range")

    print("4. pinned timestamps")
    for (i, ext), font in fonts.items():
        head = font["head"]
        check(head.created == head.modified == build_colr.PINNED_TIMESTAMP,
              f"{i:02d}.{ext}: created={head.created} modified={head.modified}")

    print("5. metrics")
    for (i, ext), font in fonts.items():
        cmap = font.getBestCmap()
        hhea, os2, hmtx = font["hhea"], font["OS/2"], font["hmtx"]
        sample = next(cp for cp in sorted(cmap) if cp not in build_colr.EMPTY_GLYPHS and cp != ZWJ)
        adv = hmtx[cmap[sample]][0]
        vs16 = hmtx[cmap[VS16]][0] if VS16 in cmap else None
        check(font["head"].unitsPerEm == build_colr.UPEM and adv == build_colr.ADVANCE
              and (hhea.ascent, hhea.descent) == (build_colr.ASCENDER, build_colr.DESCENDER)
              and (os2.sTypoAscender, os2.sTypoDescender) == (build_colr.ASCENDER, build_colr.DESCENDER)
              and (os2.usWinAscent, os2.usWinDescent) == (build_colr.ASCENDER, -build_colr.DESCENDER)
              and vs16 == 0,
              f"{i:02d}.{ext}: upem={font['head'].unitsPerEm} advance(U+{sample:04X})={adv} "
              f"hhea={hhea.ascent}/{hhea.descent} typo={os2.sTypoAscender}/{os2.sTypoDescender} "
              f"win={os2.usWinAscent}/{os2.usWinDescent} FE0F advance={vs16}")

    if failures:
        print(f"\n{len(failures)} check(s) failed")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
