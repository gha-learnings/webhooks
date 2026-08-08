from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Impact(str, Enum):
    NONE = "none"
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"


IMPACT_RANK = {
    Impact.NONE: 0,
    Impact.MINOR: 1,
    Impact.MAJOR: 2,
    Impact.CRITICAL: 3,
}


class IncidentStatus(str, Enum):
    INVESTIGATING = "investigating"
    IDENTIFIED = "identified"
    MONITORING = "monitoring"
    RESOLVED = "resolved"
    POSTMORTEM = "postmortem"
    # Scheduled maintenance statuses
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    VERIFYING = "verifying"
    COMPLETED = "completed"


ACTIVE_INCIDENT_STATUSES = {
    IncidentStatus.INVESTIGATING,
    IncidentStatus.IDENTIFIED,
    IncidentStatus.MONITORING,
    IncidentStatus.IN_PROGRESS,
    IncidentStatus.VERIFYING,
}

RESOLVED_INCIDENT_STATUSES = {
    IncidentStatus.RESOLVED,
    IncidentStatus.POSTMORTEM,
    IncidentStatus.COMPLETED,
}


class Meta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    unsubscribe: str | None = None
    documentation: str | None = None


class Page(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    status_indicator: str | None = None
    status_description: str | None = None


class IncidentUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    incident_id: str | None = None
    status: str | None = None
    body: str | None = None
    created_at: datetime | str | None = None
    display_at: datetime | str | None = None
    updated_at: datetime | str | None = None


class Incident(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    status: IncidentStatus | str
    impact: Impact | str = Impact.NONE
    shortlink: str | None = None
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None
    resolved_at: datetime | str | None = None
    monitoring_at: datetime | str | None = None
    scheduled_for: datetime | str | None = None
    scheduled_until: datetime | str | None = None
    incident_updates: list[IncidentUpdate] = Field(default_factory=list)

    @property
    def is_maintenance(self) -> bool:
        return self.scheduled_for is not None

    @property
    def is_active(self) -> bool:
        try:
            return IncidentStatus(self.status) in ACTIVE_INCIDENT_STATUSES
        except ValueError:
            return str(self.status).lower() not in {
                s.value for s in RESOLVED_INCIDENT_STATUSES
            } | {"scheduled"}

    @property
    def is_resolved(self) -> bool:
        try:
            return IncidentStatus(self.status) in RESOLVED_INCIDENT_STATUSES
        except ValueError:
            return False

    @property
    def latest_update_body(self) -> str | None:
        if not self.incident_updates:
            return None
        return self.incident_updates[0].body


class Component(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    status: str
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None


class ComponentUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    component_id: str
    old_status: str
    new_status: str
    created_at: datetime | str | None = None


class StatuspageWebhookPayload(BaseModel):
    """Statuspage (GitHub Status) outbound webhook body.

    Discrimination is by top-level key: `incident` vs `component_update`.
    """

    model_config = ConfigDict(extra="ignore")

    meta: Meta | None = None
    page: Page | None = None
    incident: Incident | None = None
    component_update: ComponentUpdate | None = None
    component: Component | None = None

    @property
    def kind(self) -> str:
        if self.incident is not None:
            return "incident"
        if self.component_update is not None:
            return "component_update"
        return "unknown"


class UnresolvedIncidentsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    page: dict[str, Any] | None = None
    incidents: list[Incident] = Field(default_factory=list)


class ProcessResult(BaseModel):
    action: str
    dedup_key: str | None = None
    incident_id: str | None = None
    skipped_reason: str | None = None
    pagerduty_status: str | None = None


def impact_meets_threshold(impact: Impact | str, minimum: Impact | str) -> bool:
    def _as_impact(value: Impact | str) -> Impact:
        if isinstance(value, Impact):
            return value
        try:
            return Impact(str(value).lower())
        except ValueError:
            return Impact.NONE

    return IMPACT_RANK[_as_impact(impact)] >= IMPACT_RANK[_as_impact(minimum)]


def severity_for_impact(impact: Impact | str) -> str:
    mapping = {
        Impact.NONE: "info",
        Impact.MINOR: "warning",
        Impact.MAJOR: "error",
        Impact.CRITICAL: "critical",
    }
    if isinstance(impact, Impact):
        return mapping[impact]
    try:
        return mapping[Impact(str(impact).lower())]
    except ValueError:
        return "warning"