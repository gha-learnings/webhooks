from __future__ import annotations

import asyncio
import logging

from app.config import Settings
from app.github_status import GitHubStatusClient
from app.pagerduty import PagerDutyClient
from app.processor import IncidentProcessor

logger = logging.getLogger(__name__)


class GitHubStatusPoller:
    """Periodically poll GitHub Status unresolved incidents as a webhook backup."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    async def start(self) -> None:
        if not self.settings.enable_poller:
            logger.info("GitHub Status poller disabled")
            return
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="github-status-poller")
        logger.info(
            "GitHub Status poller started interval=%ss",
            self.settings.poll_interval_seconds,
        )

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None

    async def poll_once(self) -> list:
        async with GitHubStatusClient(
            self.settings.github_status_api_base
        ) as gh, PagerDutyClient(
            self.settings.pagerduty_routing_key,
            events_url=self.settings.pagerduty_events_url,
        ) as pd:
            processor = IncidentProcessor(self.settings, pd)
            incidents = await gh.get_unresolved_incidents()
            results = await processor.sync_unresolved(incidents)
            logger.info(
                "Poll complete unresolved=%s processed=%s",
                len(incidents),
                len(results),
            )
            return results

    async def _run(self) -> None:
        # Initial delay so webhook path is preferred on cold start when both run.
        try:
            await asyncio.wait_for(
                self._stop.wait(), timeout=min(5, self.settings.poll_interval_seconds)
            )
            return
        except TimeoutError:
            pass

        while not self._stop.is_set():
            try:
                await self.poll_once()
            except Exception:
                logger.exception("GitHub Status poll failed")

            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.settings.poll_interval_seconds
                )
                break
            except TimeoutError:
                continue