---
name: youtube-to-linkedin
description: >
  Transforms a YouTube video into a scheduled LinkedIn carousel post. Extracts frames +
  transcript with bundled ingestion scripts, writes a caption and per-slide plan, renders
  branded slides via gpt-image-2, stitches a PDF, shows a preview for approval, then
  schedules to LinkedIn through the Buffer API.

  Trigger when the user says things like:
  - "turn this YouTube video into a LinkedIn post"
  - "make a carousel from this video"
  - "post this video to LinkedIn"
  - "/youtube-to-linkedin <url>"
  - "create a carousel post from <url>"
user-invocable: true
argument-hint: "<youtube-url> [--schedule DATETIME] [--slides N]"
allowed-tools: Bash, Read, AskUserQuestion
---

# /youtube-to-linkedin

Turn a YouTube video into a LinkedIn carousel post — frames → caption + slides plan →
gpt-image-2 renders each slide → PDF → your approval → Buffer schedules it.

---

## Step 0 — Preflight (every run, silent on success)

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/setup.py" --check
```

Exit 0 → proceed silently. Non-zero → run the installer:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/setup.py"
```

| Exit | Meaning | Action |
|------|---------|--------|
| `2` | Missing binaries (ffmpeg / yt-dlp) | Installer auto-installs via brew on macOS |
| `3` | Missing API keys | Edit `~/.config/youtube-to-linkedin/.env` |
| `4` | Both | Both of the above |

**Keys needed:**
- `OPENAI_API_KEY` — for gpt-image-2 slide generation
- `BUFFER_ACCESS_TOKEN` — for scheduling the post
- `BUFFER_LINKEDIN_CHANNEL_ID` — which LinkedIn profile to post to

Use `AskUserQuestion` for any missing key, then write it into
`~/.config/youtube-to-linkedin/.env`. First-time users can instead run the guided wizard
in a terminal: `python3 "${CLAUDE_SKILL_DIR}/scripts/setup.py" --personalize`.

---

## Step 1 — Ingest the video (bundled, no external plugin)

The video ingestion scripts are vendored into this skill at `scripts/watch/` (adapted from
the MIT-licensed `/watch` skill — see `scripts/watch/LICENSE`). Run with a dedicated workdir:

```bash
WORKDIR=$(mktemp -d /tmp/ytli-XXXXXX)
python3 "${CLAUDE_SKILL_DIR}/scripts/watch/watch.py" "<youtube-url>" --out-dir "$WORKDIR"
```

- **Read every frame path** printed by watch (parallel `Read` calls) to see the video.
- Keep the full transcript in context.
- Note the video title for use in the caption.

---

## Step 2 — Generate content (native reasoning)

Read the style guide and any design references:
- `${CLAUDE_SKILL_DIR}/references/style-guide.md`
- List images in `${CLAUDE_SKILL_DIR}/references/design/` (so you know what brand assets exist)

Using the transcript, frames, and style guide, write two files into `$WORKDIR`:

### `$WORKDIR/caption.txt`
The LinkedIn post caption. Follow all rules in the style guide (hook, length, CTA, hashtags).
If the style guide is still a placeholder, write a clean professional caption in the creator's
voice (set `CREATOR_NAME` / `BRAND_NAME` in the `.env`; default tone: direct, practical,
value-first, no fluff).

### `$WORKDIR/slides.json`
An ordered array of slide objects — one per carousel slide (aim for 6–10 slides):

```json
[
  {
    "index": 1,
    "headline": "Short punchy headline",
    "body": "2–3 lines of supporting text",
    "visual_notes": "What the slide should show visually (layout hints for gpt-image-2)"
  }
]
```

Slide 1 should be a **cover slide** (title + hook). Last slide should be a **CTA**
("Follow for more", "Save this", "Watch the full video: <url>").

Show the user the caption and slide plan **before** generating images, and ask for a
thumbs-up or any edits before proceeding to Step 3.

---

## Step 3 — Render slides via gpt-image-2

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/generate_carousel.py" \
  --slides "$WORKDIR/slides.json" \
  --design-refs "${CLAUDE_SKILL_DIR}/references/design" \
  --style-guide "${CLAUDE_SKILL_DIR}/references/style-guide.md" \
  --out "$WORKDIR/slides"
```

The script generates one PNG per slide. After it finishes, **Read each PNG** so you can
see the result. Progress is printed to stderr; each saved path is echoed to stdout.

---

## Step 4 — Build PDF

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/build_pdf.py" \
  --images "$WORKDIR/slides" \
  --out "$WORKDIR/carousel.pdf"
```

---

## Step 5 — Preview + approval

Read the slide PNGs again (or confirm you already have them in context). Show the user:

- The caption (from `$WORKDIR/caption.txt`)
- Each slide image (Read the PNGs)
- The PDF path

Ask the user via `AskUserQuestion`:
- "Approve and schedule" → go to Step 6
- "Edit caption" → update `caption.txt` and re-ask
- "Redo slides" → loop back to Step 2 with their feedback
- "Edit specific slide(s)" → regenerate only those slide indices (re-run generate_carousel.py with a modified slides.json) then rebuild the PDF

---

## Step 6 — Schedule via Buffer (probe first)

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/buffer_probe.py"
```

Read the JSON output:
- `organization_id` — auto-discovered if `BUFFER_ORG_ID` isn't set; persist it to the `.env`
- `linkedin_channels` — confirm the right channel; use its `id` as `BUFFER_LINKEDIN_CHANNEL_ID` if not yet set

Then attempt to schedule:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/post_to_buffer.py" \
  --pdf "$WORKDIR/carousel.pdf" \
  --caption "$WORKDIR/caption.txt" \
  --channel "$BUFFER_LINKEDIN_CHANNEL_ID" \
  --thumbnail "$WORKDIR/slides/01_cover.png" \
  --title "<post title>" \
  [--schedule "2026-06-15T09:00:00+05:30"]   # omit -> add to queue
```

**Posting internals (important):**
- The Buffer token is a modern **OIDC token**, so `post_to_buffer.py` posts via the
  **GraphQL API** (`api.buffer.com/graphql`, `createPost` mutation). The legacy REST v1
  endpoint returns HTTP 401 for OIDC tokens — do not use it.
- The script **auto-uploads** the PDF (and the `--thumbnail` cover image) to **Cloudflare R2**
  when `AWS_ENDPOINT_URL` is set in `.env` (via `upload_to_r2.py`), then passes the public
  URLs to Buffer. No manual hosting step needed.
- A LinkedIn document (PDF carousel) post **requires a `thumbnailUrl`**, so always pass
  `--thumbnail` pointing at the cover PNG.

**Fallback (no public URL configured):** if neither `AWS_ENDPOINT_URL` nor
`MEDIA_PUBLIC_BASE_URL` / `--public-url` is available, the script prints the local PDF path
for manual upload. Tell the user clearly:
> "Your PDF and caption are ready at `$WORKDIR`. Buffer needs the PDF hosted at a public
> URL to schedule automatically. Paste the PDF into Buffer or LinkedIn directly, or configure
> R2 credentials in `~/.config/youtube-to-linkedin/.env` to enable one-click scheduling."

---

## Step 7 — Cleanup

Print the working directory. Ask the user if they want to keep it (for iteration) or
delete it:

```bash
rm -rf "$WORKDIR"
```

---

## Placeholders (intentional)

- `references/style-guide.md` — skeleton with TODO sections. The skill works without it
  (Claude uses sensible defaults). Fill it in to lock in your voice and format.
- `references/design/` — populated with the orange grid brand templates
  (`01_cover_template.png` … `06_closer_template.png`). The validated gpt-image-2 prompt
  recipe lives in `references/design/brand_prompt.md`. Slides support a per-slide `"ref"`
  field in slides.json to pick which template each slide is conditioned on.

---

## Failure modes

| Failure | Action |
|---------|--------|
| `watch.py` fails (missing ffmpeg/yt-dlp) | Run `setup.py` to install them; on Linux follow its printed instructions |
| yt-dlp fails (login-required / geo-blocked) | Report the error; do not retry |
| `gpt-image-2` returns an error | Print the error; offer to retry that slide or skip it |
| Buffer API HTTP 4xx | Check token validity (`buffer_probe.py`); re-prompt for correct credentials |
| No public URL for PDF | Use the manual-upload fallback (Step 6) |
| Pillow not installed | `setup.py` installs it; if it fails, print the pip command |

---

## Security & Permissions

**What this skill does:**
- Runs bundled `scripts/watch/` to download + extract frames/transcript (local processing via ffmpeg/yt-dlp)
- POSTs text prompts + reference images to `api.openai.com/v1/images/edits|generations` (gpt-image-2)
- POSTs to `api.buffer.com/graphql` to schedule the LinkedIn post; optionally uploads the PDF to Cloudflare R2
- Reads `~/.config/youtube-to-linkedin/.env` (mode `0600`) for API keys
- Writes to a temp workdir under `/tmp/ytli-*` (deleted in Step 7)

**What it does NOT do:**
- Never uploads the video to any API
- Never commits or pushes to any repository
- Never reads or modifies anything outside the workdir and the skill's own config

---

## Bundled scripts

| Script | Purpose |
|--------|---------|
| `scripts/setup.py` | Preflight + installer + `--personalize` wizard |
| `scripts/common.py` | Shared utilities: .env reader, HTTP retry, multipart builder, brand loaders |
| `scripts/watch/` | Vendored video ingestion (watch/download/frames/transcribe/whisper) — MIT, see LICENSE |
| `scripts/generate_carousel.py` | Renders slide PNGs via gpt-image-2 (per-slide `ref`, brand vars) |
| `scripts/build_pdf.py` | Stitches PNGs into a multi-page PDF (Pillow) |
| `scripts/buffer_probe.py` | Validates Buffer token, resolves org, lists LinkedIn channels |
| `scripts/post_to_buffer.py` | Schedules the carousel + caption via Buffer GraphQL API |
| `scripts/upload_to_r2.py` | Uploads PDF/thumbnail to Cloudflare R2 (S3-compatible) |
