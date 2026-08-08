from __future__ import annotations

import httpx
import pytest
import respx

from app.models import Incident, Impact, IncidentStatus, impact_meets_threshold, severity_for_impact
from app.pagerduty import PagerDutyClient, dedup_key_for_incident
from app.processor import IncidentProcessor


def test_impact_threshold():
    assert impact_meets_threshold("major", "minor")
    assert impact_meets_threshold("critical", "major")
    assert not impact_meets_threshold("none", "minor")
    assert not impact_meets_threshold("minor", "major")


def test_severity_mapping():
    assert severity_for_impact(Impact.CRITICAL) == "critical"
    assert severity_for_impact("major") == "error"
    assert severity_for_impact("minor") == "warning"


def test_dedup_key():
    assert dedup_key_for_incident("abc") == "github-status:abc"


@pytest.mark.asyncio
@respx.mock
async def test_trigger_incident(settings):
    route = respx.post("https://events.pagerduty.com/v2/enqueue").mock(
        return_value=httpx.Response(202, json={"status": "success", "dedup_key": "github-status:inc-1"})
    )
    incident = Incident(
        id="inc-1",
        name="Git down",
        status=IncidentStatus.INVESTIGATING,
        impact=Impact.CRITICAL,
        shortlink="https://www.githubstatus.com/incidents/inc-1",
        incident_updates=[],
    )
    async with PagerDutyClient(settings.pagerduty_routing_key) as pd:
        body = await pd.trigger_incident(incident)

    assert body["status"] == "success"
    assert route.called
    sent = route.calls[0].request
    import json

    payload = json.loads(sent.content)
    assert payload["event_action"] == "trigger"
    assert payload["dedup_key"] == "github-status:inc-1"
    assert payload["payload"]["severity"] == "critical"
    assert "GitHub Status" in payload["payload"]["summary"]


@pytest.mark.asyncio
@respx.mock
async def test_resolve_incident(settings):
    respx.post("https://events.pagerduty.com/v2/enqueue").mock(
        return_value=httpx.Response(202, json={"status": "success", "dedup_key": "github-status:inc-1"})
    )
    incident = Incident(
        id="inc-1",
        name="Git down",
        status=IncidentStatus.RESOLVED,
        impact=Impact.MAJOR,
    )
    async with PagerDutyClient(settings.pagerduty_routing_key) as pd:
        processor = IncidentProcessor(settings, pd)
        result = await processor.process_incident(incident)

    assert result.action == "resolve"
    assert result.dedup_key == "github-status:inc-1"


@pytest.mark.asyncio
@respx.mock
async def test_skip_below_threshold(settings):
    incident = Incident(
        id="inc-2",
        name="Tiny blip",
        status=IncidentStatus.INVESTIGATING,
        impact=Impact.NONE,
    )
    async with PagerDutyClient(settings.pagerduty_routing_key) as pd:
        processor = IncidentProcessor(settings, pd)
        result = await processor.process_incident(incident)

    assert result.action == "skipped"
    assert result.skipped_reason.startswith("impact_below_threshold")


@pytest.mark.asyncio
@respx.mock
async def test_skip_maintenance_by_default(settings):
    incident = Incident(
        id="maint-1",
        name="Planned DB upgrade",
        status="scheduled",
        impact=Impact.MINOR,
        scheduled_for="2026-08-09T00:00:00Z",
        scheduled_until="2026-08-09T02:00:00Z",
    )
    async with PagerDutyClient(settings.pagerduty_routing_key) as pd:
        processor = IncidentProcessor(settings, pd)
        result = await processor.process_incident(incident)

    assert result.action == "skipped"
    assert result.skipped_reason == "maintenance_ignored"