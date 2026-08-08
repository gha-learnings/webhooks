#!/usr/bin/env python3
"""Simulate a GitHub Status (Statuspage) incident webhook locally.

Usage:
  export WEBHOOK_URL=http://127.0.0.1:8000/webhooks/github-status
  export WEBHOOK_SECRET=optional-secret
  python scripts/send_test_webhook.py
"""

from __future__ import annotations

import os
import sys

import httpx

PAYLOAD = {
    "meta": {
        "unsubscribe": "https://example.com/unsubscribe",
        "documentation": (
            "https://support.atlassian.com/statuspage/docs/enable-webhook-notifications/"
        ),
    },
    "page": {
        "id": "kctbh9vrtdwd",
        "status_indicator": "major",
        "status_description": "Partial System Outage",
    },
    "incident": {
        "id": "test-incident-001",
        "name": "API Requests experiencing elevated error rates",
        "status": "investigating",
        "impact": "major",
        "shortlink": "https://www.githubstatus.com",
        "created_at": "2026-08-08T03:00:00Z",
        "updated_at": "2026-08-08T03:05:00Z",
        "resolved_at": None,
        "scheduled_for": None,
        "scheduled_until": None,
        "incident_updates": [
            {
                "id": "update-1",
                "incident_id": "test-incident-001",
                "status": "investigating",
                "body": "We are investigating elevated error rates on API Requests.",
                "created_at": "2026-08-08T03:05:00Z",
            }
        ],
    },
}


def main() -> int:
    url = os.getenv("WEBHOOK_URL", "http://127.0.0.1:8000/webhooks/github-status")
    secret = os.getenv("WEBHOOK_SECRET")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Webhook-Secret"] = secret

    response = httpx.post(url, json=PAYLOAD, headers=headers, timeout=20.0)
    print(f"HTTP {response.status_code}")
    print(response.text)
    return 0 if response.is_success else 1


if __name__ == "__main__":
    sys.exit(main())