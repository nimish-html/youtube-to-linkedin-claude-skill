# Carousel Brand Spec & gpt-image-2 Recipe  (EXAMPLE — customize for your brand)

> **This is a worked example** (the author's "Empulse Labs" orange-grid brand). Replace the
> template PNGs in this folder and the color/typography/footer details below with your own.
> See `docs/PERSONALIZATION.md`. The *recipe* and *rules* sections are brand-agnostic — keep them.
>
> Reference images in this folder ARE the source of truth — gpt-image-2 conditions on them via `/v1/images/edits`.

## Template files
| File | Use |
|---|---|
| `01_cover_template.png` | Cover slide (default ref — sorts first) |
| `02–05_content_template.png` | Body/content slides |
| `06_closer_template.png` | Final CTA / save-this slide |

## Visual system (the orange grid template)
- **Format:** portrait, white canvas + faint light-grey square graph-paper grid
- **Borders:** flat peach band (`#FBC9A5`) across the very top and very bottom edges
- **Brand orange:** `#F26B21` (bookmark icon, number badges, subtitle text, chevron pill)
- **Top-left:** solid-orange bookmark/ribbon icon (cover & closer) OR orange rounded number badge (content slides)
- **Top-right:** `Nimish Gahlot` in italic serif
- **Title treatment (the signature look):** two stacked lines —
  - Line 1: short lead-in in a **fine elegant italic serif** (Didot/Playfair style)
  - Line 2: the punch in a **heavy black italic grotesque sans-serif**
  - Subtitle below: **bold orange sans**
- **Footer:** `www.empulselabs.com` in italic serif + thin horizontal rule + solid-orange rounded pill with black right-chevron (bottom-right)

## WINNING gpt-image-2 PROMPT RECIPE (validated 2026-06-12)
Tested 4 strategies against the template. **Faithful-copy framing + exact-glyph text + explicit negative constraints**, run through `/images/edits` with the template as the reference image, wins decisively. Use `--size 1024x1536` (closest portrait to the 4:5 template).

Per-slide `visual_notes` template — fill in `<L1>`, `<L2>`, `<SUB>`:

```
FAITHFUL COPY + CONSTRAINTS. Reproduce the reference image EXACTLY: identical light
graph-paper grid background, identical peach/light-orange horizontal border bands at the
very top and very bottom edges, identical solid-orange bookmark icon top-left, identical
'Nimish Gahlot' label in italic serif top-right, identical footer 'www.empulselabs.com' in
italic serif with a thin horizontal rule and a solid-orange rounded pill button containing a
black right-chevron in the bottom-right. Keep every layout element, margin and proportion
identical. ONLY change the centre title block. Render this EXACT text, copying the glyphs
verbatim with correct spelling: line 1 '<L1>' in a fine elegant italic serif; line 2 '<L2>'
in a heavy black italic grotesque sans-serif; subtitle '<SUB>' in bold orange sans.
MUST AVOID: blurry, warped or misspelled text, wavy or broken grid lines, gradients, drop
shadows, 3D effects, photographic textures, extra clutter. Flat 2D vector aesthetic,
razor-sharp legible typography.
```

## Rules learned (do / don't)
- **DO** give the model the exact glyph: write `6`, not `six` (spelled-out numbers leak into the render).
- **DO** drop apostrophes in the rendered text (`dont`, not `don't`) — gpt-image-2 frequently garbles apostrophes.
- **DO** keep subtitles short; long subtitles get cramped.
- **DO** always pass the template as an `/images/edits` reference — text-only generation cannot reproduce this look.
- **DON'T** spell out numbers, use fancy punctuation, or describe gradients/shadows (the template is flat 2D).
