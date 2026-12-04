import os
from pathlib import Path
import sys

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_monitoring_auth.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-monitoring-auth")
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("RATE_LIMITS_ENABLED", "false")

from app.main import app as fastapi_app  # noqa: E402


@pytest.fixture
def client():
    test_client = TestClient(fastapi_app)
    yield test_client
    test_client.close()


def test_monitoring_disabled_without_secret(monkeypatch, client):
    from app.core import config

    monkeypatch.setattr(config.settings, "MONITORING_SECRET_TOKEN", None)

    response = client.get("/api/v1/monitoring/queue")

    assert response.status_code == 503
    assert "MONITORING_SECRET_TOKEN" in response.text


def test_monitoring_rejects_missing_token(monkeypatch, client):
    from app.core import config

    monkeypatch.setattr(config.settings, "MONITORING_SECRET_TOKEN", "super-secret-monitor-token")

    response = client.get("/api/v1/monitoring/queue")

    assert response.status_code == 401
    assert "Invalid or missing monitoring token" in response.text


def test_monitoring_rejects_wrong_token(monkeypatch, client):
    from app.core import config

    monkeypatch.setattr(config.settings, "MONITORING_SECRET_TOKEN", "super-secret-monitor-token")

    response = client.get(
        "/api/v1/monitoring/queue",
        headers={"X-Monitoring-Token": "wrong-token"},
    )

    assert response.status_code == 401


def test_monitoring_accepts_header_token(monkeypatch, client):
    from app.core import config
    from app.api.v1 import monitoring as monitoring_module

    monkeypatch.setattr(config.settings, "MONITORING_SECRET_TOKEN", "super-secret-monitor-token")

    class FakeRedis:
        def llen(self, _key):
            return 0

    monkeypatch.setattr(monitoring_module, "_redis_client", lambda: FakeRedis())

    response = client.get(
        "/api/v1/monitoring/queue",
        headers={"X-Monitoring-Token": "super-secret-monitor-token"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
