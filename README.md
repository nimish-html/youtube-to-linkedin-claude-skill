# YouTube → LinkedIn Carousel (a Claude Code skill)

Turn any YouTube video into a polished, **on-brand LinkedIn carousel** and schedule it — without leaving Claude Code.

It watches the video (frames + transcript), writes a caption and a per-slide plan, renders branded slides with **gpt-image-2**, stitches a PDF, shows you a preview for approval, then schedules the post through **Buffer**.

> Built by [Nimish Gahlot](https://github.com/nimish-html). Self-contained — **no other plugins required**.

---

## What you get

- 🎬 **Video → context**: downloads the video, extracts frames, and pulls the transcript (captions, with a Whisper fallback).
- ✍️ **Caption + slide plan**: drafted from the actual video content, in your voice — shown for approval before any image is generated.
- 🎨 **Branded slides**: gpt-image-2 renders each slide conditioned on *your* template images (cover / content / closer), with a validated prompt recipe.
- 📄 **PDF**: slides stitched into a LinkedIn-ready document carousel.
- 📅 **Scheduling**: posts via the Buffer GraphQL API; optionally auto-hosts the PDF on Cloudflare R2.

---

## Prerequisites

- **Claude Code** (to install and run the skill).
- **`ffmpeg`, `ffprobe`, `yt-dlp`** — auto-installed by the setup script on macOS (Homebrew); Linux users get exact commands to run.
- **OpenAI API key** — for gpt-image-2.
- **Buffer account** with a connected LinkedIn channel — for scheduling.
- *(Optional, recommended)* **Cloudflare R2** (or any S3-compatible bucket) — to host the PDF so Buffer can fetch it automatically. See [docs/PERSONALIZATION.md](docs/PERSONALIZATION.md).

No external Claude plugin is needed — the video-ingestion scripts are vendored in (`scripts/watch/`, MIT, credited in [NOTICE](NOTICE)).

---

## Install

### Option A — Plugin marketplace (recommended)

In Claude Code:

```text
/plugin marketplace add nimish-html/youtube-to-linkedin-claude-skill
/plugin install youtube-to-linkedin@youtube-to-linkedin-marketplace
```

Then reload plugins (or restart Claude Code). The skill becomes available and Claude will also trigger it automatically when you ask to "turn this video into a LinkedIn post."

### Option B — Manual copy

```bash
git clone https://github.com/nimish-html/youtube-to-linkedin-claude-skill.git
cp -R youtube-to-linkedin-claude-skill/plugins/youtube-to-linkedin/skills/youtube-to-linkedin \
      ~/.claude/skills/youtube-to-linkedin
```

---

## First-run setup

Run the guided wizard — it prompts for your keys, auto-discovers your Buffer org, lets you pick the LinkedIn channel, and writes `~/.config/youtube-to-linkedin/.env`:

```bash
python3 ~/.claude/skills/youtube-to-linkedin/scripts/setup.py --personalize
# (or the path under plugins/… if you installed via marketplace)
```

Verify any time:

```bash
python3 .../scripts/setup.py --check    # exit 0 = ready
```

Your secrets live **only** in `~/.config/youtube-to-linkedin/.env` (mode `0600`) — never in this repo.

---

## Usage

In Claude Code:

```text
/youtube-to-linkedin https://youtu.be/XXXXXXXXXXX
```

or just: *"make a LinkedIn carousel from this video: <url>"*

You'll review the caption + slide plan, then the rendered slides, and approve before anything is scheduled.

---

## How it works

```
YouTube URL
   │  scripts/watch/watch.py        → frames + transcript
   ▼
Caption + slides.json               (Claude drafts, you approve)
   │  scripts/generate_carousel.py  → gpt-image-2, per-slide template refs
   ▼
PNG slides → scripts/build_pdf.py   → carousel.pdf
   │  scripts/upload_to_r2.py       → public PDF + thumbnail URLs (optional)
   ▼
scripts/post_to_buffer.py           → Buffer GraphQL → scheduled LinkedIn post
```

---

## Make it yours

This repo ships with the author's orange-grid brand as a **working example**. To rebrand:
swap the template PNGs, tweak the prompt recipe, set your name/site. The full guide is in
**[docs/PERSONALIZATION.md](docs/PERSONALIZATION.md)** — keys & tokens, R2 hosting, brand
templates, the gpt-image-2 recipe, voice, and a complete env-var table.

---

## Security

- Secrets are read from `~/.config/youtube-to-linkedin/.env` only; nothing sensitive is in this repo.
- The video is processed locally; only text prompts + your template images go to OpenAI, and the caption + hosted PDF URL go to Buffer.
- The skill never commits or pushes to any repository.

---

## Credits

- Video ingestion adapted from the MIT-licensed **watch** skill © 2026 Bradley Bonanno (see [NOTICE](NOTICE)).
- Everything else © 2026 Nimish Gahlot, MIT (see [LICENSE](LICENSE)).
