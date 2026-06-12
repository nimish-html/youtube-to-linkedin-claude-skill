# Design References — PLACEHOLDER

> **STATUS: PLACEHOLDER** — Drop your brand template images here before running the skill.

---

## What goes here

Place one or more **branded slide template images** (PNG or JPG) in this folder.

`generate_carousel.py` passes the **first image** it finds as the reference to
`gpt-image-2`'s `/v1/images/edits` endpoint, so the generated slides inherit your
brand's layout, colours, and visual style.

## Recommended files

| File | Purpose |
|---|---|
| `slide-template.png` | Your standard carousel slide background/layout |
| `cover-template.png` | Optional cover slide (different from body slides) |
| `cta-template.png` | Optional CTA / follow-me final slide |

Name doesn't matter — the script picks up any `.png` / `.jpg` file alphabetically.
If you want a specific image used first, prefix its name with `01_`.

## What makes a good reference image

- 1080×1350 px (portrait) — native LinkedIn carousel format
- Shows your colour palette, typography style, and general layout
- Can be a real past slide you liked, a Canva export, or a Figma frame
- Transparent elements are fine (they'll be rendered on white)

## Without reference images

The skill still works — it falls back to `/v1/images/generations` with a text-only prompt
describing the slide. The output will be generic but readable. Add references here whenever
you're ready to lock in the brand look.
