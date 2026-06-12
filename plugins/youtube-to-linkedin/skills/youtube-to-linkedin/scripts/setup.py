#!/usr/bin/env python3
"""Preflight / installer for /youtube-to-linkedin.

Mirrors the watch skill's setup.py contract:
  setup.py --check    Silent preflight. Exit 0 if ready, non-zero otherwise.
  setup.py --json     Machine-readable status.
  setup.py            Idempotent installer.

Exit codes for --check:
  0  all good
  2  missing system deps (yt-dlp / ffmpeg / ffprobe)
  3  missing API keys (OPENAI_API_KEY, BUFFER_ACCESS_TOKEN, BUFFER_LINKEDIN_CHANNEL_ID)
  4  both missing
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))
from common import CONFIG_DIR, CONFIG_FILE, read_env_key  # noqa: E402

REQUIRED_BINARIES = ["ffmpeg", "ffprobe", "yt-dlp"]

ENV_TEMPLATE = """# /youtube-to-linkedin configuration
# (mode 0600 — keep this file private; never commit it)

# ── Required ────────────────────────────────────────────────────────────────
# OpenAI API key — used for gpt-image-2 slide image generation.
# Get one at: https://platform.openai.com/api-keys
OPENAI_API_KEY=

# Buffer access token — for scheduling the LinkedIn carousel post.
# Get one at: https://publish.buffer.com (Settings → Apps & Extras / developer).
BUFFER_ACCESS_TOKEN=

# Buffer LinkedIn channel ID — the profile/page to post to.
# Find it by running: python3 scripts/buffer_probe.py
BUFFER_LINKEDIN_CHANNEL_ID=

# ── Buffer org (optional — auto-discovered if blank) ─────────────────────────
BUFFER_ORG_ID=

# ── Brand identity (optional — used in prompts & captions) ───────────────────
CREATOR_NAME=
BRAND_NAME=
BRAND_WEBSITE=

# ── PDF hosting via Cloudflare R2 (optional, recommended) ────────────────────
# Buffer fetches the carousel PDF from a public URL (no direct upload). With these
# set, the skill auto-uploads the PDF + thumbnail to R2. See docs/PERSONALIZATION.md.
MEDIA_PUBLIC_BASE_URL=
AWS_ENDPOINT_URL=
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_S3_BUCKET=
AWS_REGION=auto
"""


def _check_binaries() -> list[str]:
    return [b for b in REQUIRED_BINARIES if not shutil.which(b)]


def _check_keys() -> list[str]:
    missing = []
    # OPENAI_API_KEY: also accepted from ~/.config/watch/.env (shared with /watch skill)
    openai_key = read_env_key("OPENAI_API_KEY") or read_env_key(
        "OPENAI_API_KEY",
        extra_paths=[Path.home() / ".config" / "watch" / ".env"],
    )
    if not openai_key:
        missing.append("OPENAI_API_KEY")
    if not read_env_key("BUFFER_ACCESS_TOKEN"):
        missing.append("BUFFER_ACCESS_TOKEN")
    if not read_env_key("BUFFER_LINKEDIN_CHANNEL_ID"):
        missing.append("BUFFER_LINKEDIN_CHANNEL_ID")
    return missing


def _check_pillow() -> bool:
    try:
        import importlib
        importlib.import_module("PIL")
        return True
    except ImportError:
        return False


def _scaffold_env() -> bool:
    if CONFIG_FILE.exists():
        return False
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(ENV_TEMPLATE)
    try:
        CONFIG_FILE.chmod(0o600)
    except OSError:
        pass
    return True


def _write_setup_complete() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    existing = CONFIG_FILE.read_text() if CONFIG_FILE.exists() else ""
    for line in existing.splitlines():
        if line.strip().startswith("SETUP_COMPLETE="):
            return
    if existing and not existing.endswith("\n"):
        existing += "\n"
    CONFIG_FILE.write_text(existing + "SETUP_COMPLETE=true\n")
    try:
        CONFIG_FILE.chmod(0o600)
    except OSError:
        pass


def _status() -> dict:
    missing_bins = _check_binaries()
    missing_keys = _check_keys()
    has_pillow = _check_pillow()

    if not missing_bins and not missing_keys and has_pillow:
        status = "ready"
    elif missing_bins and missing_keys:
        status = "needs_install_and_keys"
    elif missing_bins:
        status = "needs_install"
    elif missing_keys:
        status = "needs_keys"
    else:
        status = "needs_pillow"

    return {
        "status": status,
        "first_run": read_env_key("SETUP_COMPLETE") != "true",
        "missing_binaries": missing_bins,
        "missing_keys": missing_keys,
        "has_pillow": has_pillow,
        "config_file": str(CONFIG_FILE),
        "platform": platform.system(),
    }


def cmd_check() -> int:
    s = _status()
    if s["status"] == "ready":
        return 0

    parts = []
    if s["missing_binaries"]:
        parts.append(f"missing binaries: {', '.join(s['missing_binaries'])}")
    if s["missing_keys"]:
        parts.append(f"missing keys: {', '.join(s['missing_keys'])}")
    if not s["has_pillow"]:
        parts.append("Pillow not installed")

    installer = Path(__file__).resolve()
    sys.stderr.write(
        f"[ytli] setup incomplete ({'; '.join(parts)}). Run: python3 {installer}\n"
    )

    if s["missing_binaries"] and s["missing_keys"]:
        return 4
    if s["missing_binaries"]:
        return 2
    return 3


def cmd_json() -> int:
    json.dump(_status(), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _install_macos(missing: list[str]) -> tuple[bool, str]:
    if not shutil.which("brew"):
        return False, "Homebrew not found. Install from https://brew.sh then retry."
    pkgs = list(dict.fromkeys(
        "ffmpeg" if b in ("ffmpeg", "ffprobe") else b for b in missing
    ))
    cmd = ["brew", "install", *pkgs]
    print(f"[setup] running: {' '.join(cmd)}", file=sys.stderr)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        return False, f"brew install failed (exit {result.returncode})"
    return True, f"installed: {', '.join(pkgs)}"


def _install_pillow() -> bool:
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--user", "pillow"],
        capture_output=True, text=True,
    )
    return result.returncode == 0


def cmd_install() -> int:
    missing_bins = _check_binaries()
    if missing_bins:
        system = platform.system()
        if system == "Darwin":
            ok, msg = _install_macos(missing_bins)
            print(f"[setup] {msg}", file=sys.stderr)
            if not ok:
                return 2
            if _check_binaries():
                print("[setup] binaries still missing after install", file=sys.stderr)
                return 2
        elif system == "Linux":
            print("[setup] install missing deps:", file=sys.stderr)
            print("  sudo apt install ffmpeg  &&  pipx install yt-dlp", file=sys.stderr)
            return 2
        else:
            print("[setup] install ffmpeg and yt-dlp for your platform, then retry.", file=sys.stderr)
            return 2

    if not _check_pillow():
        print("[setup] installing Pillow…", file=sys.stderr)
        if _install_pillow():
            print("[setup] Pillow installed.", file=sys.stderr)
        else:
            print("[setup] Could not install Pillow. Run: pip install pillow", file=sys.stderr)
            return 3

    created = _scaffold_env()
    if created:
        print(f"[setup] created config: {CONFIG_FILE}")
    else:
        print(f"[setup] config exists: {CONFIG_FILE}")

    missing_keys = _check_keys()
    if missing_keys:
        print(f"\n[setup] Missing keys in {CONFIG_FILE}:", file=sys.stderr)
        for k in missing_keys:
            print(f"  {k}=", file=sys.stderr)
        print("\nEdit that file and re-run, or set them as environment variables.", file=sys.stderr)
        return 3

    _write_setup_complete()
    print("[setup] ready.", file=sys.stderr)
    return 0


def _parse_env(text: str) -> dict:
    vals: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        vals[k.strip()] = v.strip()
    return vals


def _render_env(values: dict) -> str:
    """Fill the ENV_TEMPLATE `KEY=` lines with collected values, preserving comments."""
    out = []
    for line in ENV_TEMPLATE.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            key = s.split("=", 1)[0].strip()
            if values.get(key):
                out.append(f"{key}={values[key]}")
                continue
        out.append(line)
    return "\n".join(out) + "\n"


def _prompt(label: str, current: str | None, secret: bool = False, url: str | None = None) -> str:
    hint = f"  ({url})" if url else ""
    if current:
        shown = (current[:4] + "…") if secret else current
        ans = input(f"\n{label}{hint}\n  current: {shown}\n  new value (Enter to keep): ").strip()
        return ans or current
    return input(f"\n{label}{hint}\n  value (Enter to skip): ").strip()


def cmd_personalize() -> int:
    """Interactive wizard: collect keys/tokens/brand and write the .env."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    v = _parse_env(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}

    print("── youtube-to-linkedin · personalize ──")
    print("Press Enter to keep/skip any field. Stored at:", CONFIG_FILE)

    v["OPENAI_API_KEY"] = _prompt("OpenAI API key", v.get("OPENAI_API_KEY"), secret=True,
                                  url="https://platform.openai.com/api-keys")
    v["BUFFER_ACCESS_TOKEN"] = _prompt("Buffer access token", v.get("BUFFER_ACCESS_TOKEN"), secret=True,
                                       url="https://publish.buffer.com")

    # Use buffer_probe to auto-resolve org + let the user pick a LinkedIn channel.
    if v.get("BUFFER_ACCESS_TOKEN"):
        try:
            probe = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "buffer_probe.py"), "--token", v["BUFFER_ACCESS_TOKEN"]],
                capture_output=True, text=True,
            )
            if probe.returncode == 0:
                data = json.loads(probe.stdout)
                if data.get("organization_id"):
                    v["BUFFER_ORG_ID"] = data["organization_id"]
                    print(f"\n  ✓ Buffer org: {v['BUFFER_ORG_ID']}")
                channels = data.get("linkedin_channels") or []
                if channels:
                    print("\n  LinkedIn channels:")
                    for i, c in enumerate(channels):
                        print(f"   [{i}] {c.get('name')}  ({c.get('id')})")
                    pick = input("  pick channel number (Enter for 0): ").strip() or "0"
                    try:
                        v["BUFFER_LINKEDIN_CHANNEL_ID"] = channels[int(pick)]["id"]
                    except (ValueError, IndexError):
                        print("  (invalid choice — leaving channel unset)")
                else:
                    print("  (no LinkedIn channels found — connect one in Buffer, then re-run)")
            else:
                print(f"  buffer_probe failed: {probe.stderr.strip()[:200]}")
        except Exception as exc:
            print(f"  buffer probe error: {exc}")

    if not v.get("BUFFER_LINKEDIN_CHANNEL_ID"):
        v["BUFFER_LINKEDIN_CHANNEL_ID"] = _prompt("Buffer LinkedIn channel ID",
                                                  v.get("BUFFER_LINKEDIN_CHANNEL_ID"))

    # Brand identity
    v["CREATOR_NAME"] = _prompt("Creator name (shown on slides)", v.get("CREATOR_NAME"))
    v["BRAND_NAME"] = _prompt("Brand name", v.get("BRAND_NAME"))
    v["BRAND_WEBSITE"] = _prompt("Brand website (e.g. www.example.com)", v.get("BRAND_WEBSITE"))

    # Optional R2 hosting
    if input("\nConfigure Cloudflare R2 for PDF hosting now? [y/N]: ").strip().lower() == "y":
        v["AWS_ENDPOINT_URL"] = _prompt("R2 S3 endpoint (https://<acct>.r2.cloudflarestorage.com)",
                                        v.get("AWS_ENDPOINT_URL"))
        v["MEDIA_PUBLIC_BASE_URL"] = _prompt("R2 public base URL (https://pub-xxxx.r2.dev)",
                                             v.get("MEDIA_PUBLIC_BASE_URL"))
        v["AWS_ACCESS_KEY_ID"] = _prompt("R2 access key id", v.get("AWS_ACCESS_KEY_ID"), secret=True)
        v["AWS_SECRET_ACCESS_KEY"] = _prompt("R2 secret access key", v.get("AWS_SECRET_ACCESS_KEY"), secret=True)
        v["AWS_S3_BUCKET"] = _prompt("R2 bucket name", v.get("AWS_S3_BUCKET"))
        v.setdefault("AWS_REGION", "auto")

    CONFIG_FILE.write_text(_render_env(v))
    try:
        CONFIG_FILE.chmod(0o600)
    except OSError:
        pass
    _write_setup_complete()
    print(f"\n[setup] wrote {CONFIG_FILE}")
    print("[setup] run `python3 scripts/setup.py --check` to verify.")
    return 0


def main() -> int:
    if len(sys.argv) > 1:
        if sys.argv[1] == "--check":
            return cmd_check()
        if sys.argv[1] == "--json":
            return cmd_json()
        if sys.argv[1] == "--personalize":
            return cmd_personalize()
    return cmd_install()


if __name__ == "__main__":
    raise SystemExit(main())
