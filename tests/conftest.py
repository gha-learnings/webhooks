from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Ensure settings load before app import in CI / local without a real .env
os.environ.setdefault("PAGERDUTY_ROUTING_KEY", "test-routing-key-0123456789abcdef")
os.environ.setdefault("ENABLE_POLLER", "false")
os.environ.setdefault("WEBHOOK_SECRET", "")


@pytest.fixture
def settings(monkeypatch):
    from app.config import Settings, get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("PAGERDUTY_ROUTING_KEY", "test-routing-key-0123456789abcdef")
    monkeypatch.setenv("ENABLE_POLLER", "false")
    monkeypatch.setenv("MIN_IMPACT", "minor")
    monkeypatch.setenv("IGNORE_COMPONENT_UPDATES", "true")
    monkeypatch.setenv("INCLUDE_MAINTENANCE", "false")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    yield Settings()
    get_settings.cache_clear()


@pytest.fixture
def client(settings, monkeypatch):
    from app.config import get_settings
    from app.main import app

    get_settings.cache_clear()
    monkeypatch.setenv("ENABLE_POLLER", "false")

    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()