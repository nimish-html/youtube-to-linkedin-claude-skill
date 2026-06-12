#!/usr/bin/env python3
"""Generate slide images for a LinkedIn carousel using gpt-image-2.

For each slide in slides.json, POST to OpenAI's image API:
  - If design reference images exist in --design-refs:  /v1/images/edits
    (passes the reference image so the output inherits the brand template)
  - Otherwise:  /v1/images/generations  (text-only, still produces a nice slide)

Output: one PNG per slide at --out/<index:02d>_<slug>.png

Usage:
  python3 generate_carousel.py \
    --slides slides.json \
    --design-refs ../references/design \
    --out workdir/slides \
    [--size 1024x1792]  # portrait default
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))
from common import http_post_json, http_post_multipart, load_openai_key, load_brand  # noqa: E402

OPENAI_GEN_URL = "https://api.openai.com/v1/images/generations"
OPENAI_EDIT_URL = "https://api.openai.com/v1/images/edits"
MODEL = "gpt-image-2"
DEFAULT_SIZE = "1024x1536"   # portrait — closest gpt-image-2 size to the 4:5 template


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:40].strip("-")


def _build_prompt(slide: dict, style_guide: str, slide_count: int, brand: dict | None = None) -> str:
    headline = slide.get("headline", "")
    body = slide.get("body", "")
    visual_notes = slide.get("visual_notes", "")
    idx = slide.get("index", 1)

    brand = brand or {}
    brand_bits = []
    if brand.get("creator_name"):
        brand_bits.append(f"creator name '{brand['creator_name']}'")
    if brand.get("brand_website"):
        brand_bits.append(f"website '{brand['brand_website']}'")
    brand_line = (
        "Where the reference shows a creator name or website, render " + " and ".join(brand_bits) + "."
        if brand_bits else ""
    )

    parts = [
        f"LinkedIn carousel slide {idx} of {slide_count}.",
        f"Headline: {headline}" if headline else "",
        f"Body text: {body}" if body else "",
        f"Visual notes: {visual_notes}" if visual_notes else "",
        "",
        "Design requirements: clean, professional, branded LinkedIn carousel slide.",
        "Text must be clearly legible. Use the reference image's layout, fonts, and colour palette.",
        brand_line,
        style_guide.strip() if style_guide else "",
    ]
    return "\n".join(p for p in parts if p).strip()


def _generate_slide(
    prompt: str,
    size: str,
    api_key: str,
    ref_image: Path | None,
) -> bytes:
    """Return raw PNG bytes for one slide."""
    auth_header = {"Authorization": f"Bearer {api_key}"}

    if ref_image and ref_image.exists():
        # /v1/images/edits — pass reference image; model stays on-brand
        resp = http_post_multipart(
            OPENAI_EDIT_URL,
            fields={
                "model": MODEL,
                "prompt": prompt,
                "size": size,
                "n": "1",
            },
            files=[("image[]", ref_image)],
            headers=auth_header,
        )
    else:
        # /v1/images/generations — text-only (no design refs yet)
        resp = http_post_json(
            OPENAI_GEN_URL,
            payload={
                "model": MODEL,
                "prompt": prompt,
                "size": size,
                "n": 1,
            },
            headers=auth_header,
        )

    data = resp.get("data") or []
    if not data:
        raise SystemExit(f"OpenAI returned no image data: {resp}")
    b64 = data[0].get("b64_json") or data[0].get("b64_json", "")
    if not b64:
        raise SystemExit(f"No b64_json in response: {data[0]}")
    return base64.b64decode(b64)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate carousel slide images via gpt-image-2")
    ap.add_argument("--slides", required=True, help="Path to slides.json")
    ap.add_argument("--design-refs", required=True, help="Folder with design reference images")
    ap.add_argument("--out", required=True, help="Output folder for slide PNGs")
    ap.add_argument("--size", default=DEFAULT_SIZE, help="Image size (default 1024x1792)")
    ap.add_argument("--style-guide", default=None, help="Path to style-guide.md (optional)")
    args = ap.parse_args()

    api_key = load_openai_key()
    if not api_key:
        raise SystemExit(
            "[ytli] OPENAI_API_KEY not set. Add it to ~/.config/youtube-to-linkedin/.env"
        )

    slides_path = Path(args.slides)
    if not slides_path.exists():
        raise SystemExit(f"slides.json not found: {slides_path}")
    slides: list[dict] = json.loads(slides_path.read_text())
    if not slides:
        raise SystemExit("slides.json is empty")

    design_refs_dir = Path(args.design_refs)
    ref_images = sorted(design_refs_dir.glob("*.png")) + sorted(design_refs_dir.glob("*.jpg")) + sorted(design_refs_dir.glob("*.jpeg")) if design_refs_dir.is_dir() else []
    ref_image = ref_images[0] if ref_images else None
    ref_by_name = {p.name: p for p in ref_images}
    if ref_image:
        print(f"[ytli] default design reference: {ref_image.name}", file=sys.stderr)
    else:
        print("[ytli] no design references found — using text-only generation", file=sys.stderr)

    style_guide = ""
    if args.style_guide and Path(args.style_guide).exists():
        style_guide = Path(args.style_guide).read_text()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    slide_count = len(slides)
    brand = load_brand()
    output_paths: list[Path] = []

    for slide in slides:
        idx = slide.get("index", slides.index(slide) + 1)
        headline = slide.get("headline", f"slide-{idx}")
        prompt = _build_prompt(slide, style_guide, slide_count, brand)
        out_file = out_dir / f"{idx:02d}_{_slug(headline)}.png"

        slide_ref = ref_by_name.get(slide.get("ref", ""), ref_image)
        if slide.get("ref") and slide["ref"] not in ref_by_name:
            print(f"[ytli] WARNING: ref {slide['ref']!r} not found — using default {ref_image.name if ref_image else 'none'}", file=sys.stderr)

        print(f"[ytli] generating slide {idx}/{slide_count}: {headline!r} (ref: {slide_ref.name if slide_ref else 'none'})…", file=sys.stderr)
        png_bytes = _generate_slide(prompt, args.size, api_key, slide_ref)
        out_file.write_bytes(png_bytes)
        print(f"[ytli] saved: {out_file}", file=sys.stderr)
        output_paths.append(out_file)

    print()
    print("# Slide generation complete")
    print()
    for p in output_paths:
        print(f"- `{p}`")
    print()
    print(f"Total: {len(output_paths)} slides in `{out_dir}`")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
