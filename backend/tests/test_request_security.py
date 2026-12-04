import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_request_security.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-request-security")
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("RATE_LIMITS_ENABLED", "false")

from app.core.request_security import validate_jira_url  # noqa: E402


def test_validate_jira_url_fails_closed_on_dns_error():
    with patch("app.core.request_security.socket.getaddrinfo", side_effect=socket.gaierror("boom")):
        with pytest.raises(HTTPException) as exc:
            validate_jira_url("https://evil.example.com")

    assert exc.value.status_code == 400
    assert "could not be resolved" in exc.value.detail


def test_validate_jira_url_rejects_private_resolved_ip():
    with patch(
        "app.core.request_security.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    ):
        with pytest.raises(HTTPException) as exc:
            validate_jira_url("https://public-looking.example.com")

    assert exc.value.status_code == 400
    assert "public internet host" in exc.value.detail
