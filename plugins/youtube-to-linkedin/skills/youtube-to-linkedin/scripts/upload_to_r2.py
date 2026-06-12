#!/usr/bin/env python3
"""Upload a file to Cloudflare R2 (S3-compatible) and return its public URL.

Reads credentials from ~/.config/youtube-to-linkedin/.env:
  AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_S3_BUCKET,
  AWS_ENDPOINT_URL, MEDIA_PUBLIC_BASE_URL

Usage:
  python3 upload_to_r2.py --file workdir/carousel.pdf
  # prints: https://pub-xxx.r2.dev/carousel.pdf
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import sys
import urllib.parse
import urllib.request
import urllib.error
import ssl
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))
from common import read_env_key  # noqa: E402


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def _signing_key(secret: str, date: str, region: str, service: str) -> bytes:
    k = _sign(("AWS4" + secret).encode(), date)
    k = _sign(k, region)
    k = _sign(k, service)
    return _sign(k, "aws4_request")


def upload(file_path: Path, bucket: str, endpoint: str, key_id: str, secret: str,
           region: str, public_base: str) -> str:
    now = datetime.now(timezone.utc)
    datestamp = now.strftime("%Y%m%d")
    amzdate = now.strftime("%Y%m%dT%H%M%SZ")

    object_key = file_path.name
    content = file_path.read_bytes()
    content_hash = hashlib.sha256(content).hexdigest()
    content_type = "application/pdf" if file_path.suffix == ".pdf" else "application/octet-stream"

    host = endpoint.removeprefix("https://").removeprefix("http://")
    url = f"{endpoint.rstrip('/')}/{bucket}/{urllib.parse.quote(object_key)}"

    canonical_headers = (
        f"content-type:{content_type}\n"
        f"host:{host}\n"
        f"x-amz-content-sha256:{content_hash}\n"
        f"x-amz-date:{amzdate}\n"
    )
    signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([
        "PUT",
        f"/{bucket}/{urllib.parse.quote(object_key)}",
        "",
        canonical_headers,
        signed_headers,
        content_hash,
    ])

    credential_scope = f"{datestamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amzdate,
        credential_scope,
        hashlib.sha256(canonical_request.encode()).hexdigest(),
    ])

    signing_key = _signing_key(secret, datestamp, region, "s3")
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    req = urllib.request.Request(url, data=content, method="PUT")
    req.add_header("Authorization", auth_header)
    req.add_header("Content-Type", content_type)
    req.add_header("x-amz-content-sha256", content_hash)
    req.add_header("x-amz-date", amzdate)

    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
            status = resp.status
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode()[:600]
        except Exception:
            pass
        raise SystemExit(f"R2 upload failed HTTP {exc.code}: {body}")

    if status not in (200, 204):
        raise SystemExit(f"R2 upload unexpected status {status}")

    public_url = public_base.rstrip("/") + "/" + urllib.parse.quote(object_key)
    return public_url


def main() -> int:
    ap = argparse.ArgumentParser(description="Upload file to Cloudflare R2")
    ap.add_argument("--file", required=True, help="Path to file to upload")
    args = ap.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        raise SystemExit(f"File not found: {file_path}")

    key_id = read_env_key("AWS_ACCESS_KEY_ID")
    secret = read_env_key("AWS_SECRET_ACCESS_KEY")
    bucket = read_env_key("AWS_S3_BUCKET")
    endpoint = read_env_key("AWS_ENDPOINT_URL")
    region = read_env_key("AWS_REGION") or "auto"
    public_base = read_env_key("MEDIA_PUBLIC_BASE_URL")

    missing = [n for n, v in [
        ("AWS_ACCESS_KEY_ID", key_id), ("AWS_SECRET_ACCESS_KEY", secret),
        ("AWS_S3_BUCKET", bucket), ("AWS_ENDPOINT_URL", endpoint),
        ("MEDIA_PUBLIC_BASE_URL", public_base),
    ] if not v]
    if missing:
        raise SystemExit(f"[ytli] Missing env vars: {', '.join(missing)}")

    print(f"[ytli] uploading {file_path.name} to R2 bucket '{bucket}'…", file=sys.stderr)
    public_url = upload(file_path, bucket, endpoint, key_id, secret, region, public_base)
    print(public_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
