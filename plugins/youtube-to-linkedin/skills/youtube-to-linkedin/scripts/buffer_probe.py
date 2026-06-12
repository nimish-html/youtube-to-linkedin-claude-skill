#!/usr/bin/env python3
"""Probe the Buffer GraphQL API to:
  1. Validate the access token.
  2. Resolve the Buffer organization (flag -> BUFFER_ORG_ID env -> auto-discover).
  3. List connected channels for the organization.
  4. Identify the LinkedIn channel ID.

Usage:
  python3 buffer_probe.py [--token BUFFER_ACCESS_TOKEN] [--org-id ORG_ID]
"""
from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.error
from pathlib import Path
from urllib.request import Request, urlopen

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))
from common import load_buffer_token, read_env_key  # noqa: E402

BUFFER_GRAPHQL = "https://api.buffer.com/graphql"
UA = "youtube-to-linkedin-skill/1.0 (+claude-code; python-urllib)"


def _graphql(query: str, token: str) -> dict:
    body = json.dumps({"query": query}).encode()
    req = Request(
        BUFFER_GRAPHQL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": UA,
        },
        method="POST",
    )
    context = ssl.create_default_context()
    try:
        with urlopen(req, timeout=30, context=context) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body_text = ""
        try:
            body_text = exc.read().decode()[:600]
        except Exception:
            pass
        raise SystemExit(f"Buffer API HTTP {exc.code}: {body_text}")
    except Exception as exc:
        raise SystemExit(f"Buffer API error: {exc}")


ACCOUNT_ORGS_QUERY = """
query MyOrganizations {
  account {
    organizations { id name }
  }
}
"""

CHANNELS_QUERY = """
query ListChannels {
  channels(input: { organizationId: "%s" }) {
    id
    name
    service
    serviceId
    avatar
  }
}
"""


def discover_organizations(token: str) -> list[dict]:
    """Return the account's organizations [{id, name}, ...]."""
    result = _graphql(ACCOUNT_ORGS_QUERY, token)
    if "errors" in result:
        raise SystemExit(f"GraphQL errors discovering org: {json.dumps(result['errors'], indent=2)}")
    return ((result.get("data") or {}).get("account") or {}).get("organizations") or []


def resolve_org_id(token: str, explicit: str | None) -> tuple[str, list[dict]]:
    """Resolve the org id: explicit flag -> BUFFER_ORG_ID env -> auto-discover (first org)."""
    orgs: list[dict] = []
    org_id = explicit or read_env_key("BUFFER_ORG_ID")
    if not org_id:
        orgs = discover_organizations(token)
        if not orgs:
            raise SystemExit("[ytli] No Buffer organizations found for this token.")
        org_id = orgs[0]["id"]
    return org_id, orgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe Buffer GraphQL API")
    ap.add_argument("--token", default=None)
    ap.add_argument("--org-id", default=None)
    args = ap.parse_args()

    token = args.token or load_buffer_token()
    if not token:
        raise SystemExit(
            "[ytli] BUFFER_ACCESS_TOKEN not set. Add it to ~/.config/youtube-to-linkedin/.env"
        )

    org_id, discovered_orgs = resolve_org_id(token, args.org_id)

    result = _graphql(CHANNELS_QUERY % org_id, token)
    if "errors" in result:
        raise SystemExit(f"GraphQL errors: {json.dumps(result['errors'], indent=2)}")

    channels_raw = (result.get("data") or {}).get("channels") or []

    channels = []
    linkedin_channels = []
    for ch in channels_raw:
        info = {
            "id": ch.get("id"),
            "name": ch.get("name"),
            "service": ch.get("service"),
            "service_id": ch.get("serviceId"),
            "is_connected": ch.get("isConnected"),
        }
        channels.append(info)
        svc = (ch.get("service") or "").lower()
        if "linkedin" in svc:
            linkedin_channels.append(info)

    report = {
        "token_valid": True,
        "organization_id": org_id,
        "organizations": discovered_orgs,  # populated when auto-discovered
        "total_channels": len(channels),
        "channels": channels,
        "linkedin_channels": linkedin_channels,
        "note": (
            "Copy 'organization_id' into BUFFER_ORG_ID and the 'id' from linkedin_channels "
            "into BUFFER_LINKEDIN_CHANNEL_ID in ~/.config/youtube-to-linkedin/.env"
        ),
    }

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
