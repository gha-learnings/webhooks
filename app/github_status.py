from __future__ import annotations

import logging

import httpx

from app.models import Incident, UnresolvedIncidentsResponse

logger = logging.getLogger(__name__)


class GitHubStatusClient:
    """Read-only client for the public GitHub Status (Statuspage) API."""

    def __init__(
        self,
        base_url: str = "https://www.githubstatus.com/api/v2",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> GitHubStatusClient:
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
            raise RuntimeError(
                "GitHubStatusClient must be used as an async context manager"
            )
        return self._client

    async def get_unresolved_incidents(self) -> list[Incident]:
        url = f"{self.base_url}/incidents/unresolved.json"
        response = await self.client.get(url)
        response.raise_for_status()
        parsed = UnresolvedIncidentsResponse.model_validate(response.json())
        logger.debug("Fetched %s unresolved GitHub Status incidents", len(parsed.incidents))
        return parsed.incidents

    async def get_all_incidents(self) -> list[Incident]:
        url = f"{self.base_url}/incidents.json"
        response = await self.client.get(url)
        response.raise_for_status()
        parsed = UnresolvedIncidentsResponse.model_validate(response.json())
        return parsed.incidents