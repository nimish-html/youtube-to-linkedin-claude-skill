#!/usr/bin/env python3
"""Shared utilities: .env reader, load_api_key(), http POST with retry.

Pure stdlib, no SDK deps.
"""
from __future__ import annotations

import io
import json
import os
import ssl
import sys
import time
import uuid
import urllib.error
from pathlib import Path
from urllib.request import Request, urlopen


CONFIG_DIR = Path.home() / ".config" / "youtube-to-linkedin"
CONFIG_FILE = CONFIG_DIR / ".env"

MAX_ATTEMPTS = 4
RETRY_BASE_DELAY = 2.0


def _check_file_permissions(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        if mode & 0o044:
            sys.stderr.write(
                f"[ytli] WARNING: {path} is readable by other users. Run: chmod 600 {path}\n"
            )
    except OSError:
        pass


def read_env_key(name: str, extra_paths: list[Path] | None = None) -> str | None:
    value = os.environ.get(name)
    if value and value.strip():
        return value.strip()

    search_paths = [CONFIG_FILE, Path.home() / ".config" / "watch" / ".env", Path.cwd() / ".env"]
    if extra_paths:
        search_paths = extra_paths + search_paths

    for path in search_paths:
        if not path.exists():
            continue
        _check_file_permissions(path)
        try:
            for line in path.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, raw = line.partition("=")
                if key.strip() != name:
                    continue
                raw = raw.strip()
                if len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
                    raw = raw[1:-1]
                return raw or None
        except OSError:
            pass
    return None


def load_openai_key() -> str | None:
    return read_env_key("OPENAI_API_KEY")


def load_buffer_token() -> str | None:
    return read_env_key("BUFFER_ACCESS_TOKEN")


def load_buffer_channel_id() -> str | None:
    return read_env_key("BUFFER_LINKEDIN_CHANNEL_ID")


def load_media_public_base_url() -> str | None:
    return read_env_key("MEDIA_PUBLIC_BASE_URL")


def load_buffer_org_id() -> str | None:
    return read_env_key("BUFFER_ORG_ID")


def load_brand() -> dict[str, str]:
    """Return the user's brand identity for prompts/captions.

    Falls back to generic placeholders so the skill still runs before personalization.
    Set CREATOR_NAME / BRAND_NAME / BRAND_WEBSITE in the .env to customise.
    """
    return {
        "creator_name": read_env_key("CREATOR_NAME") or "Your Name",
        "brand_name": read_env_key("BRAND_NAME") or "",
        "brand_website": read_env_key("BRAND_WEBSITE") or "",
    }


def _build_multipart(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    """Build a multipart/form-data body — pure stdlib, no requests dependency."""
    boundary = f"----YTLIBoundary{uuid.uuid4().hex}"
    eol = b"\r\n"
    buf = io.BytesIO()

    for name, value in fields.items():
        buf.write(f"--{boundary}".encode()); buf.write(eol)
        buf.write(f'Content-Disposition: form-data; name="{name}"'.encode()); buf.write(eol)
        buf.write(eol)
        buf.write(str(value).encode()); buf.write(eol)

    for field_name, file_path in files:
        import mimetypes
        mimetype = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        buf.write(f"--{boundary}".encode()); buf.write(eol)
        buf.write(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"'.encode()
        )
        buf.write(eol)
        buf.write(f"Content-Type: {mimetype}".encode()); buf.write(eol)
        buf.write(eol)
        buf.write(file_path.read_bytes())
        buf.write(eol)

    buf.write(f"--{boundary}--".encode()); buf.write(eol)
    return buf.getvalue(), boundary


def http_post_json(
    url: str,
    payload: dict,
    headers: dict[str, str],
) -> dict:
    """POST JSON body, parse JSON response. Retries on transient errors."""
    body = json.dumps(payload).encode()
    h = {"Content-Type": "application/json", **headers}
    return _do_request(url, body, h)


def http_post_multipart(
    url: str,
    fields: dict[str, str],
    files: list[tuple[str, Path]],
    headers: dict[str, str],
) -> dict:
    """POST multipart/form-data. Retries on transient errors."""
    body, boundary = _build_multipart(fields, files)
    h = {"Content-Type": f"multipart/form-data; boundary={boundary}", **headers}
    return _do_request(url, body, h)


def _do_request(url: str, body: bytes, headers: dict[str, str]) -> dict:
    context = ssl.create_default_context()
    base_headers = {
        "User-Agent": "youtube-to-linkedin-skill/1.0 (+claude-code; python-urllib)",
        **headers,
    }
    last_exc: Exception | None = None
    rate_limit_hits = 0

    for attempt in range(MAX_ATTEMPTS):
        request = Request(url, data=body, headers=base_headers, method="POST")
        try:
            with urlopen(request, timeout=120, context=context) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            last_exc = exc
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                detail = ""

            if 400 <= exc.code < 500 and exc.code != 429:
                raise SystemExit(f"HTTP {exc.code}: {detail}")

            if exc.code == 429:
                rate_limit_hits += 1
                if rate_limit_hits >= 3:
                    raise SystemExit(f"Rate limited after {rate_limit_hits} retries: {detail}")
                retry_after = None
                if hasattr(exc, "headers") and exc.headers:
                    try:
                        retry_after = float(exc.headers.get("Retry-After") or 0)
                    except ValueError:
                        pass
                delay = retry_after or RETRY_BASE_DELAY * (2 ** attempt) + 1
            else:
                delay = RETRY_BASE_DELAY * (2 ** attempt)

            if attempt < MAX_ATTEMPTS - 1:
                sys.stderr.write(f"[ytli] HTTP {exc.code} — retry in {delay:.1f}s (attempt {attempt+2}/{MAX_ATTEMPTS})\n")
                time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as exc:
            last_exc = exc
            if attempt < MAX_ATTEMPTS - 1:
                delay = RETRY_BASE_DELAY * (attempt + 1)
                sys.stderr.write(f"[ytli] Network error ({type(exc).__name__}) — retry in {delay:.1f}s\n")
                time.sleep(delay)

    raise SystemExit(f"Request failed after {MAX_ATTEMPTS} attempts: {last_exc}")
