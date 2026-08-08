from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from app import __version__
from app.config import Settings, get_settings
from app.models import ProcessResult, StatuspageWebhookPayload
from app.pagerduty import PagerDutyClient
from app.poller import GitHubStatusPoller
from app.processor import IncidentProcessor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    poller = GitHubStatusPoller(settings)
    app.state.poller = poller
    await poller.start()
    yield
    await poller.stop()


app = FastAPI(
    title="GitHub Status → PagerDuty",
    description=(
        "Receives GitHub Status (Statuspage) webhooks and raises/resolves "
        "PagerDuty incidents via the Events API v2."
    ),
    version=__version__,
    lifespan=lifespan,
)


def require_webhook_secret(
    settings: Annotated[Settings, Depends(get_settings)],
    x_webhook_secret: Annotated[str | None, Header()] = None,
) -> None:
    expected = settings.webhook_secret
    if not expected:
        return
    if not x_webhook_secret or not secrets.compare_digest(x_webhook_secret, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook secret",
        )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post(
    "/webhooks/github-status",
    response_model=ProcessResult,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_webhook_secret)],
)
async def github_status_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProcessResult:
    """Statuspage webhook endpoint for githubstatus.com subscribers.

    Subscribe at https://www.githubstatus.com → Subscribe to Updates → Webhook,
    pointing at this URL. Statuspage requires a 2xx within 30 seconds.
    """
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must be JSON",
        ) from exc

    try:
        payload = StatuspageWebhookPayload.model_validate(body)
    except Exception as exc:
        logger.warning("Invalid Statuspage payload: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unrecognized Statuspage webhook payload",
        ) from exc

    async with PagerDutyClient(
        settings.pagerduty_routing_key,
        events_url=settings.pagerduty_events_url,
    ) as pd:
        processor = IncidentProcessor(settings, pd)
        try:
            result = await processor.process_webhook(payload)
        except Exception as exc:
            logger.exception("Failed to process GitHub Status webhook")
            # Non-2xx so Statuspage retries delivery.
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to notify PagerDuty",
            ) from exc

    logger.info(
        "Webhook processed action=%s incident_id=%s reason=%s",
        result.action,
        result.incident_id,
        result.skipped_reason,
    )
    return result


@app.post(
    "/admin/poll-once",
    response_model=list[ProcessResult],
    dependencies=[Depends(require_webhook_secret)],
)
async def poll_once(request: Request) -> list[ProcessResult]:
    """Manually trigger one GitHub Status API poll (useful for testing)."""
    poller: GitHubStatusPoller = request.app.state.poller
    try:
        return await poller.poll_once()
    except Exception:
        logger.exception("Manual poll failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Poll failed",
        ) from None


def create_app() -> FastAPI:
    return app