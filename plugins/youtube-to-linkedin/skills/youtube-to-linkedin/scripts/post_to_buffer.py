#!/usr/bin/env python3
"""Schedule a LinkedIn carousel (PDF document) + caption via the Buffer GraphQL API.

Buffer requires media at a public URL (no direct file upload). This script:
  1. Ensures the PDF is hosted at a public URL — auto-uploads to R2 if AWS_ENDPOINT_URL
     is configured (via upload_to_r2.py), otherwise uses --public-url / MEDIA_PUBLIC_BASE_URL.
  2. Ensures a thumbnail image is hosted (LinkedIn document posts require a thumbnailUrl) —
     uploads --thumbnail to R2 if given.
  3. Creates the post through the modern GraphQL API (api.buffer.com/graphql) using the
     createPost mutation with a `document` asset. This is the endpoint that accepts modern
     OIDC access tokens (the legacy REST v1 endpoint rejects them with HTTP 401).

Usage:
  python3 post_to_buffer.py \
    --pdf workdir/carousel.pdf \
    --caption workdir/caption.txt \
    --channel BUFFER_LINKEDIN_CHANNEL_ID \
    --thumbnail workdir/slides/01_cover.png \
    [--title "Carousel title"] \
    [--schedule "2026-06-15T09:00:00+05:30"]  # omit -> add to queue \
    [--public-url https://...hosted.../carousel.pdf]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))
from common import (  # noqa: E402
    http_post_json,
    load_buffer_token,
    load_buffer_channel_id,
    load_media_public_base_url,
    read_env_key,
)

BUFFER_GRAPHQL = "https://api.buffer.com/graphql"

CREATE_POST_MUTATION = """
mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id } }
    ... on RestProxyError { message code }
    ... on InvalidInputError { message }
    ... on UnauthorizedError { message }
    ... on NotFoundError { message }
    ... on LimitReachedError { message }
    ... on UnexpectedError { message }
  }
}
"""


def _upload_to_r2(path: Path) -> str | None:
    """Upload a file to R2 via the bundled uploader; return its public URL or None."""
    uploader = SCRIPT_DIR / "upload_to_r2.py"
    result = subprocess.run(
        [sys.executable, str(uploader), "--file", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return result.stdout.strip()
    print(f"[ytli] R2 upload failed for {path.name}: {result.stderr.strip()}", file=sys.stderr)
    return None


def _public_url_for(path: Path, explicit: str | None) -> str | None:
    if explicit:
        return explicit
    r2_endpoint = read_env_key("AWS_ENDPOINT_URL")
    base = load_media_public_base_url()
    if r2_endpoint:
        return _upload_to_r2(path)
    if base:
        return base.rstrip("/") + "/" + path.name
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Schedule carousel + caption to Buffer (GraphQL)")
    ap.add_argument("--pdf", required=True, help="Path to carousel.pdf")
    ap.add_argument("--caption", required=True, help="Path to caption.txt")
    ap.add_argument("--channel", default=None, help="Buffer LinkedIn channel ID")
    ap.add_argument("--thumbnail", default=None, help="Path to a cover image for the document thumbnail")
    ap.add_argument("--title", default="LinkedIn carousel", help="Document title")
    ap.add_argument("--schedule", default=None, help="ISO 8601 datetime; omit to add to queue")
    ap.add_argument("--public-url", default=None, help="Public URL of the hosted PDF (skips upload)")
    ap.add_argument("--thumbnail-url", default=None, help="Public URL of the hosted thumbnail (skips upload)")
    args = ap.parse_args()

    token = load_buffer_token()
    if not token:
        raise SystemExit("[ytli] BUFFER_ACCESS_TOKEN not set.")

    channel_id = args.channel or load_buffer_channel_id()
    if not channel_id:
        raise SystemExit(
            "[ytli] BUFFER_LINKEDIN_CHANNEL_ID not set. Run buffer_probe.py to find your channel ID."
        )

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")

    caption_path = Path(args.caption)
    if not caption_path.exists():
        raise SystemExit(f"Caption file not found: {caption_path}")
    caption_text = caption_path.read_text().strip()
    if not caption_text:
        raise SystemExit("Caption file is empty.")

    # 1. Host the PDF
    pdf_public_url = _public_url_for(pdf_path, args.public_url)
    if not pdf_public_url:
        print("[ytli] No public URL available for the PDF.", file=sys.stderr)
        print(f"**PDF:** `{pdf_path.resolve()}`")
        print("Set AWS_ENDPOINT_URL (R2) or MEDIA_PUBLIC_BASE_URL, or pass --public-url.")
        return 0

    # 2. Host the thumbnail (required for LinkedIn document posts)
    thumb_url = args.thumbnail_url
    if not thumb_url and args.thumbnail:
        thumb_path = Path(args.thumbnail)
        if thumb_path.exists():
            thumb_url = _public_url_for(thumb_path, None)
    if not thumb_url:
        # Fall back to the PDF URL; LinkedIn doc posts still require a value here.
        print("[ytli] WARNING: no thumbnail provided — pass --thumbnail <cover.png> for a proper preview.", file=sys.stderr)
        thumb_url = pdf_public_url

    # 3. Build the createPost input
    if args.schedule:
        mode = "customScheduled"
    else:
        mode = "addToQueue"

    post_input: dict = {
        "channelId": channel_id,
        "schedulingType": "automatic",
        "mode": mode,
        "text": caption_text,
        "assets": [
            {
                "document": {
                    "url": pdf_public_url,
                    "title": args.title,
                    "thumbnailUrl": thumb_url,
                }
            }
        ],
    }
    if args.schedule:
        post_input["dueAt"] = args.schedule

    print(f"[ytli] scheduling Buffer post to channel {channel_id} (mode={mode})…", file=sys.stderr)
    resp = http_post_json(
        BUFFER_GRAPHQL,
        payload={"query": CREATE_POST_MUTATION, "variables": {"input": post_input}},
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.get("errors"):
        raise SystemExit(f"Buffer GraphQL errors: {json.dumps(resp['errors'], indent=2)}")

    payload = (resp.get("data") or {}).get("createPost") or {}
    typename = payload.get("__typename")
    if typename != "PostActionSuccess":
        raise SystemExit(
            f"Buffer rejected the post ({typename}): {payload.get('message') or json.dumps(payload)}"
        )

    post_id = ((payload.get("post") or {}).get("id"))

    print()
    print("# Scheduled to LinkedIn via Buffer")
    print()
    if post_id:
        print(f"- **Post ID:** `{post_id}`")
    print(f"- **Channel:** `{channel_id}`")
    if args.schedule:
        print(f"- **Scheduled for:** {args.schedule}")
    else:
        print("- Added to Buffer queue (next available slot)")
    print(f"- **PDF URL:** {pdf_public_url}")
    print(f"- **Thumbnail:** {thumb_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
