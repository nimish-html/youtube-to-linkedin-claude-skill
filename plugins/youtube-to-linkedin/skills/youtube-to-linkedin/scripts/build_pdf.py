#!/usr/bin/env python3
"""Stitch slide PNGs into a single multi-page PDF for LinkedIn carousel upload.

Usage:
  python3 build_pdf.py --images workdir/slides --out workdir/carousel.pdf

Each PNG becomes one page; pages are ordered by filename (alphabetical = index order
since filenames are zero-padded: 01_headline.png, 02_…).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Stitch slide PNGs into a PDF")
    ap.add_argument("--images", required=True, help="Folder containing slide PNGs")
    ap.add_argument("--out", required=True, help="Output PDF path")
    args = ap.parse_args()

    try:
        from PIL import Image
    except ImportError:
        raise SystemExit(
            "Pillow is required: pip install pillow  (or run: python3 scripts/setup.py)"
        )

    images_dir = Path(args.images)
    if not images_dir.is_dir():
        raise SystemExit(f"Images folder not found: {images_dir}")

    slide_paths = sorted(
        p for p in images_dir.iterdir()
        if p.suffix.lower() in (".png", ".jpg", ".jpeg") and not p.name.startswith(".")
    )
    if not slide_paths:
        raise SystemExit(f"No PNG/JPG files found in {images_dir}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[ytli] stitching {len(slide_paths)} slides into PDF…", file=sys.stderr)

    images: list[Image.Image] = []
    for p in slide_paths:
        img = Image.open(p).convert("RGB")
        images.append(img)
        print(f"[ytli]   {p.name}: {img.width}x{img.height}", file=sys.stderr)

    first, rest = images[0], images[1:]
    first.save(
        out_path,
        format="PDF",
        save_all=True,
        append_images=rest,
        resolution=150,
    )

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[ytli] PDF written: {out_path} ({size_mb:.1f} MB, {len(images)} pages)", file=sys.stderr)

    print()
    print(f"# PDF built: `{out_path}`")
    print(f"- Pages: {len(images)}")
    print(f"- Size: {size_mb:.1f} MB")
    print(f"- Dimensions: {images[0].width}x{images[0].height} (first page)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
