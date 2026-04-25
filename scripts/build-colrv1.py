#!/usr/bin/env python3
"""Rebuild dist/TossFaceFontMac-{00..11}.{woff,woff2} as COLRv1 vector chunks.

Pipeline:
  1. Parse unicode-range chunks from dist/tossface.css (12 @font-face blocks).
  2. Collect uXXXX[_uYYYY...].svg from dist/svg, excluding raster-only uE11E.
  3. Build a single COLRv1 master with nanoemoji.
  4. Subset the master to each chunk's codepoint set; emit woff2 + woff.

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
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SVG_DIR = DIST / "svg"
CSS = DIST / "tossface.css"

SVG_NAME_RE = re.compile(r"^u[0-9A-Fa-f]+(?:_u[0-9A-Fa-f]+)*\.svg$")
# uE11E is the toss logo bitmap (sbix-only); excluded from COLRv1 build.
SKIP_GLYPHS = {"uE11E"}
INCOMPATIBLE_TAGS = re.compile(r"<image\b")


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


def collect_svgs(svg_dir: Path) -> list[Path]:
    out: list[Path] = []
    for p in sorted(svg_dir.iterdir()):
        if not p.is_file() or not SVG_NAME_RE.match(p.name):
            continue
        if p.stem in SKIP_GLYPHS:
            continue
        if INCOMPATIBLE_TAGS.search(p.read_text(errors="ignore")):
            continue
        out.append(p)
    return out


def build_master(svgs: list[Path], work: Path) -> Path:
    cmd = [
        "nanoemoji",
        "--color_format", "glyf_colr_1",
        "--family", "Tossface",
        "--output_file", "Tossface.ttf",
        "--build_dir", str(work),
        *map(str, svgs),
    ]
    subprocess.check_call(cmd)
    return work / "Tossface.ttf"


def emit_chunk(master: Path, codepoints: set[int], out_woff2: Path, out_woff: Path) -> None:
    options = subset.Options()
    options.layout_features = ["*"]
    options.notdef_outline = True
    options.drop_tables = []
    options.passthrough_tables = True

    for flavor, dest in (("woff2", out_woff2), ("woff", out_woff)):
        font = TTFont(str(master))
        sub = subset.Subsetter(options=options)
        sub.populate(unicodes=codepoints)
        sub.subset(font)
        font.flavor = flavor
        font.save(str(dest))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-work", action="store_true", help="keep build dir")
    args = ap.parse_args()

    chunks = parse_chunks(CSS.read_text())
    print(f"chunks: {len(chunks)}; sizes: {[len(c) for c in chunks]}")

    svgs = collect_svgs(SVG_DIR)
    print(f"svgs: {len(svgs)}")

    work = Path(tempfile.mkdtemp(prefix="tossface-colrv1-"))
    print(f"work: {work}")
    try:
        master = build_master(svgs, work)
        print(f"master: {master.stat().st_size:,} bytes")

        for i, cps in enumerate(chunks):
            woff2 = DIST / f"TossFaceFontMac-{i:02d}.woff2"
            woff = DIST / f"TossFaceFontMac-{i:02d}.woff"
            emit_chunk(master, cps, woff2, woff)
            print(f"  {i:02d}: woff2={woff2.stat().st_size:,}  woff={woff.stat().st_size:,}")
    finally:
        if not args.keep_work:
            shutil.rmtree(work, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
