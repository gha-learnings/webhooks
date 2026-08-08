# GitHub Status → PagerDuty Webhook

FastAPI service that receives **GitHub Status** (Statuspage) incident webhooks and opens or resolves matching **PagerDuty** incidents via the Events API v2.

GitHub Status does not expose a first-party push API of its own. It runs on [Atlassian Statuspage](https://www.githubstatus.com), which can POST webhook notifications to a URL you subscribe. This service also optionally **polls** the public Status API as a backup.

## Architecture

```text
githubstatus.com (Statuspage)
        │  webhook POST (incident / component_update)
        ▼
┌───────────────────────────────┐
│  FastAPI  /webhooks/github-status
│  (+ optional poller every N s)│
└───────────────┬───────────────┘
                │  Events API v2 (trigger / resolve)
                ▼
         PagerDuty Service
```

| Path | Purpose |
|------|---------|
| `GET /health` | Liveness |
| `POST /webhooks/github-status` | Statuspage webhook receiver |
| `POST /admin/poll-once` | Manually sync unresolved incidents from the Status API |

## How it works

1. **Webhook (preferred)** – Subscribe on [githubstatus.com](https://www.githubstatus.com) → *Subscribe to Updates* → **Webhook**, and point it at your public `/webhooks/github-status` URL.
2. On each incident create/update, Statuspage POSTs a JSON body. This app:
   - **Triggers** a PagerDuty alert when the incident is active and impact ≥ `MIN_IMPACT`
   - **Resolves** the PagerDuty alert when the incident status is `resolved` / `postmortem` / `completed`
   - Uses a stable `dedup_key` of `github-status:<incident_id>` so updates collapse into one PD alert
3. **Poller (optional)** – If `ENABLE_POLLER=true`, the app periodically fetches `https://www.githubstatus.com/api/v2/incidents/unresolved.json` and triggers any missing alerts (same dedup keys → idempotent).

Component-only updates are ignored by default (`IGNORE_COMPONENT_UPDATES=true`). Scheduled maintenance is ignored unless `INCLUDE_MAINTENANCE=true`.

## Prerequisites

1. A **PagerDuty** service with an **Events API v2** integration (copy the Integration / Routing Key).
2. A publicly reachable HTTPS URL for the webhook (Statuspage will not call `localhost`).
3. Python 3.11+ (or Docker).

## Quick start

```bash
cp .env.example .env
# edit .env and set PAGERDUTY_ROUTING_KEY

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Or with Docker:

```bash
cp .env.example .env   # set PAGERDUTY_ROUTING_KEY
docker compose up --build
```

## Configure the GitHub Status webhook

1. Open https://www.githubstatus.com and click **Subscribe to Updates**.
2. Choose the **Webhook** tab (Statuspage must have webhook delivery enabled for that page; GitHub’s public page supports subscriber webhooks).
3. Enter:
   - **Endpoint URL**: `https://<your-host>/webhooks/github-status`
   - Optional email for subscription management
4. If you set `WEBHOOK_SECRET` in `.env`, configure your reverse proxy / edge to inject header `X-Webhook-Secret: <same value>` (Statuspage does not send a custom shared secret; put the secret at your ingress, or leave `WEBHOOK_SECRET` empty and rely on network controls).

> **Note:** Statuspage requires your endpoint to respond with **2xx within 30 seconds**. This service calls PagerDuty inline and returns quickly on success; on PagerDuty failure it returns **502** so Statuspage can retry.

## Environment variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `PAGERDUTY_ROUTING_KEY` | yes | — | Events API v2 integration key |
| `WEBHOOK_SECRET` | no | empty | If set, require `X-Webhook-Secret` header |
| `ENABLE_POLLER` | no | `true` | Poll GitHub Status API as backup |
| `POLL_INTERVAL_SECONDS` | no | `60` | Poll cadence (min 15) |
| `GITHUB_STATUS_API_BASE` | no | `https://www.githubstatus.com/api/v2` | Status API base |
| `MIN_IMPACT` | no | `minor` | `none` / `minor` / `major` / `critical` |
| `INCLUDE_MAINTENANCE` | no | `false` | Page scheduled maintenance to PD |
| `IGNORE_COMPONENT_UPDATES` | no | `true` | Skip component-only webhooks |

## Local test without waiting for a real outage

With the API running and a real (or test) routing key:

```bash
export WEBHOOK_URL=http://127.0.0.1:8000/webhooks/github-status
# export WEBHOOK_SECRET=...
python scripts/send_test_webhook.py
```

Or sync whatever is currently open on GitHub Status:

```bash
curl -X POST http://127.0.0.1:8000/admin/poll-once
```

## Tests

```bash
pip install -r requirements.txt
pytest -q
```

## Project layout

```text
app/
  main.py           # FastAPI routes + lifespan (poller)
  config.py         # Settings from env
  models.py         # Statuspage / incident models
  processor.py      # Trigger / resolve decision logic
  pagerduty.py      # Events API v2 client
  github_status.py  # Status API client
  poller.py         # Background poll loop
scripts/send_test_webhook.py
tests/
```

## Operational tips

- Prefer the **webhook** for low latency; keep the **poller** on as a safety net in case a delivery is missed.
- Tune `MIN_IMPACT` so minor GitHub blips do not page on-call.
- Dedup keys mean re-triggers for the same GitHub incident update the same PagerDuty alert instead of opening duplicates.
- Protect `/admin/poll-once` in production (set `WEBHOOK_SECRET` or restrict at the load balancer).
