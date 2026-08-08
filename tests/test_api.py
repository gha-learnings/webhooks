from __future__ import annotations

import httpx
import respx

INCIDENT_PAYLOAD = {
    "meta": {"unsubscribe": "https://example.com/u", "documentation": "https://example.com/d"},
    "page": {
        "id": "kctbh9vrtdwd",
        "status_indicator": "major",
        "status_description": "Partial System Outage",
    },
    "incident": {
        "id": "inc-123",
        "name": "Actions degraded",
        "status": "investigating",
        "impact": "major",
        "shortlink": "https://www.githubstatus.com/incidents/inc-123",
        "created_at": "2026-08-08T03:00:00Z",
        "updated_at": "2026-08-08T03:05:00Z",
        "resolved_at": None,
        "scheduled_for": None,
        "scheduled_until": None,
        "incident_updates": [
            {
                "id": "u1",
                "incident_id": "inc-123",
                "status": "investigating",
                "body": "Investigating Actions degradation.",
                "created_at": "2026-08-08T03:05:00Z",
            }
        ],
    },
}

COMPONENT_PAYLOAD = {
    "meta": {"unsubscribe": "https://example.com/u", "documentation": "https://example.com/d"},
    "page": {"id": "kctbh9vrtdwd", "status_indicator": "minor", "status_description": "Minor"},
    "component_update": {
        "id": "cu-1",
        "component_id": "c-1",
        "old_status": "operational",
        "new_status": "degraded_performance",
        "created_at": "2026-08-08T03:00:00Z",
    },
    "component": {
        "id": "c-1",
        "name": "API Requests",
        "status": "degraded_performance",
        "created_at": "2020-01-01T00:00:00Z",
    },
}


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@respx.mock
def test_webhook_triggers_pagerduty(client):
    route = respx.post("https://events.pagerduty.com/v2/enqueue").mock(
        return_value=httpx.Response(
            202, json={"status": "success", "dedup_key": "github-status:inc-123"}
        )
    )
    response = client.post("/webhooks/github-status", json=INCIDENT_PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "trigger"
    assert body["incident_id"] == "inc-123"
    assert body["dedup_key"] == "github-status:inc-123"
    assert route.called


@respx.mock
def test_webhook_resolve(client):
    payload = {
        **INCIDENT_PAYLOAD,
        "incident": {
            **INCIDENT_PAYLOAD["incident"],
            "status": "resolved",
            "resolved_at": "2026-08-08T04:00:00Z",
        },
    }
    respx.post("https://events.pagerduty.com/v2/enqueue").mock(
        return_value=httpx.Response(
            202, json={"status": "success", "dedup_key": "github-status:inc-123"}
        )
    )
    response = client.post("/webhooks/github-status", json=payload)
    assert response.status_code == 200
    assert response.json()["action"] == "resolve"


def test_webhook_skips_component_update(client):
    response = client.post("/webhooks/github-status", json=COMPONENT_PAYLOAD)
    assert response.status_code == 200
    assert response.json()["action"] == "skipped"
    assert response.json()["skipped_reason"] == "component_update_ignored"


def test_webhook_secret_required(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("WEBHOOK_SECRET", "super-secret")
    get_settings.cache_clear()

    response = client.post("/webhooks/github-status", json=INCIDENT_PAYLOAD)
    assert response.status_code == 401

    with respx.mock:
        respx.post("https://events.pagerduty.com/v2/enqueue").mock(
            return_value=httpx.Response(
                202, json={"status": "success", "dedup_key": "github-status:inc-123"}
            )
        )
        response = client.post(
            "/webhooks/github-status",
            json=INCIDENT_PAYLOAD,
            headers={"X-Webhook-Secret": "super-secret"},
        )
    assert response.status_code == 200
    get_settings.cache_clear()


@respx.mock
def test_poll_once(client):
    respx.get("https://www.githubstatus.com/api/v2/incidents/unresolved.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "page": {"id": "kctbh9vrtdwd", "name": "GitHub"},
                "incidents": [INCIDENT_PAYLOAD["incident"]],
            },
        )
    )
    respx.post("https://events.pagerduty.com/v2/enqueue").mock(
        return_value=httpx.Response(
            202, json={"status": "success", "dedup_key": "github-status:inc-123"}
        )
    )
    response = client.post("/admin/poll-once")
    assert response.status_code == 200
    results = response.json()
    assert len(results) == 1
    assert results[0]["action"] == "trigger"