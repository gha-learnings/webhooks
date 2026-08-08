from __future__ import annotations

import logging

from app.config import Settings
from app.models import (
    Impact,
    ProcessResult,
    StatuspageWebhookPayload,
    impact_meets_threshold,
)
from app.pagerduty import PagerDutyClient, dedup_key_for_incident

logger = logging.getLogger(__name__)


class IncidentProcessor:
    """Map GitHub Status / Statuspage events onto PagerDuty trigger/resolve."""

    def __init__(self, settings: Settings, pagerduty: PagerDutyClient) -> None:
        self.settings = settings
        self.pagerduty = pagerduty

    async def process_webhook(self, payload: StatuspageWebhookPayload) -> ProcessResult:
        if payload.kind == "component_update":
            if self.settings.ignore_component_updates:
                return ProcessResult(
                    action="skipped",
                    skipped_reason="component_update_ignored",
                    incident_id=payload.component.id if payload.component else None,
                )
            # Component-only changes without an incident are informational.
            return ProcessResult(
                action="skipped",
                skipped_reason="component_update_no_pagerduty_mapping",
                incident_id=payload.component.id if payload.component else None,
            )

        if payload.kind != "incident" or payload.incident is None:
            return ProcessResult(action="skipped", skipped_reason="unknown_payload")

        return await self.process_incident(payload.incident)

    async def process_incident(self, incident) -> ProcessResult:
        if incident.is_maintenance and not self.settings.include_maintenance:
            return ProcessResult(
                action="skipped",
                skipped_reason="maintenance_ignored",
                incident_id=incident.id,
                dedup_key=dedup_key_for_incident(incident.id),
            )

        if incident.is_resolved:
            result = await self.pagerduty.resolve_incident(incident)
            return ProcessResult(
                action="resolve",
                incident_id=incident.id,
                dedup_key=dedup_key_for_incident(incident.id),
                pagerduty_status=str(result.get("status")),
            )

        if not impact_meets_threshold(incident.impact, self.settings.min_impact):
            return ProcessResult(
                action="skipped",
                skipped_reason=f"impact_below_threshold:{incident.impact}",
                incident_id=incident.id,
                dedup_key=dedup_key_for_incident(incident.id),
            )

        if not incident.is_active and str(incident.status).lower() == "scheduled":
            return ProcessResult(
                action="skipped",
                skipped_reason="scheduled_not_started",
                incident_id=incident.id,
                dedup_key=dedup_key_for_incident(incident.id),
            )

        result = await self.pagerduty.trigger_incident(incident)
        return ProcessResult(
            action="trigger",
            incident_id=incident.id,
            dedup_key=dedup_key_for_incident(incident.id),
            pagerduty_status=str(result.get("status")),
        )

    async def sync_unresolved(self, incidents) -> list[ProcessResult]:
        """Trigger (idempotently via dedup_key) for each unresolved incident."""
        results: list[ProcessResult] = []
        for incident in incidents:
            # Force active path; unresolved endpoint should already exclude resolved.
            if incident.is_resolved:
                continue
            # Ensure impact is comparable even if API omits it.
            if not incident.impact:
                incident.impact = Impact.MINOR
            results.append(await self.process_incident(incident))
        return results