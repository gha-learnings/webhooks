from __future__ import annotations

import logging
from typing import Any

import httpx

from app.models import Incident, severity_for_impact

logger = logging.getLogger(__name__)

DEDUP_PREFIX = "github-status"


def dedup_key_for_incident(incident_id: str) -> str:
    return f"{DEDUP_PREFIX}:{incident_id}"


class PagerDutyClient:
    """Thin Events API v2 client for trigger / resolve."""

    def __init__(
        self,
        routing_key: str,
        *,
        events_url: str = "https://events.pagerduty.com/v2/enqueue",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.routing_key = routing_key
        self.events_url = events_url
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> PagerDutyClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("PagerDutyClient must be used as an async context manager")
        return self._client

    async def trigger_incident(self, incident: Incident) -> dict[str, Any]:
        summary = f"[GitHub Status] {incident.name} ({incident.impact})"
        if len(summary) > 1024:
            summary = summary[:1021] + "..."

        custom_details: dict[str, Any] = {
            "github_status_incident_id": incident.id,
            "status": str(incident.status),
            "impact": str(incident.impact),
            "is_maintenance": incident.is_maintenance,
        }
        if incident.latest_update_body:
            custom_details["latest_update"] = incident.latest_update_body
        if incident.shortlink:
            custom_details["shortlink"] = incident.shortlink

        payload: dict[str, Any] = {
            "routing_key": self.routing_key,
            "event_action": "trigger",
            "dedup_key": dedup_key_for_incident(incident.id),
            "client": "github-status-pagerduty",
            "client_url": incident.shortlink or "https://www.githubstatus.com",
            "payload": {
                "summary": summary,
                "source": "githubstatus.com",
                "severity": severity_for_impact(incident.impact),
                "component": "github",
                "group": "github-status",
                "class": "statuspage-incident",
                "custom_details": custom_details,
            },
        }
        if incident.shortlink:
            payload["links"] = [
                {"href": incident.shortlink, "text": "GitHub Status incident"}
            ]

        return await self._enqueue(payload)

    async def resolve_incident(self, incident: Incident) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "routing_key": self.routing_key,
            "event_action": "resolve",
            "dedup_key": dedup_key_for_incident(incident.id),
            "payload": {
                "summary": f"[GitHub Status] Resolved: {incident.name}",
                "source": "githubstatus.com",
                "severity": severity_for_impact(incident.impact),
                "custom_details": {
                    "github_status_incident_id": incident.id,
                    "status": str(incident.status),
                },
            },
        }
        return await self._enqueue(payload)

    async def _enqueue(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.client.post(self.events_url, json=payload)
        body: dict[str, Any]
        try:
            body = response.json()
        except Exception:
            body = {"raw": response.text}

        if response.status_code >= 400:
            logger.error(
                "PagerDuty Events API error status=%s body=%s",
                response.status_code,
                body,
            )
            response.raise_for_status()

        logger.info(
            "PagerDuty event accepted action=%s dedup_key=%s status=%s",
            payload.get("event_action"),
            payload.get("dedup_key"),
            body.get("status"),
        )
        return body