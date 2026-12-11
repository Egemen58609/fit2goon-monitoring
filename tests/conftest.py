"""Gedeelde test-instellingen.

De tests draaien zonder MariaDB: alle databasefuncties worden vervangen door
nepfuncties met vaste testdata (monkeypatch). Zo kunnen ze ook in GitHub
Actions draaien, waar geen database en geen agents zijn.
"""
import os
from datetime import datetime, timedelta

import pytest

# Moet vóór het importeren van config gebeuren.
os.environ.setdefault("SECRET_KEY", "test-secret-alleen-voor-ci")
os.environ.setdefault("DB_PASS", "test")

import app as server_app  # noqa: E402
import auth  # noqa: E402
import database  # noqa: E402

NOW = datetime.now().replace(microsecond=0)


def make_rows(n=20, step=30):
    """Maak n nepmetingen met 'step' seconden ertussen, oudste eerst."""
    rows = []
    for i in range(n):
        rows.append({
            "measured_at": NOW - timedelta(seconds=(n - 1 - i) * step),
            "cpu_percent": 10 + (i * 7) % 80,
            "mem_percent": 40 + i % 30,
            "disk_percent": 55.0,
            "load_1min": 0.2 + i / 20,
            "process_count": 150 + i,
            "net_sent_mb": 100 + i * 2.5,
            "net_recv_mb": 300 + i * 6.0,
        })
    return rows


FAKE_AGENTS = [
    {"id": 1, "hostname": "rocky1", "os": "Linux", "os_version": "Rocky 9", "ip_address": "192.168.88.246",
     "first_seen": NOW - timedelta(days=3), "last_seen": NOW, "measured_at": NOW,
     "cpu_percent": 23.0, "mem_percent": 61.0, "disk_percent": 55.0, "uptime_seconds": 7200,
     "recent": [], "total": 20},
    {"id": 2, "hostname": "nextcloud01", "os": "Linux", "os_version": "Rocky 9", "ip_address": "192.168.88.239",
     "first_seen": NOW - timedelta(days=3), "last_seen": NOW, "measured_at": NOW,
     "cpu_percent": 91.0, "mem_percent": 47.0, "disk_percent": 30.0, "uptime_seconds": 3600,
     "recent": [], "total": 20},
]

FAKE_USER = {"id": 1, "username": "tester", "role": "viewer"}


@pytest.fixture
def app(monkeypatch):
    """Flask-app met een nepdatabase."""
    monkeypatch.setattr(database, "get_overview", lambda: [dict(a) for a in FAKE_AGENTS])
    monkeypatch.setattr(database, "get_series", lambda host, minutes: make_rows() if host != "onbekend" else [])
    monkeypatch.setattr(database, "get_history_all", lambda minutes: [
        dict(r, hostname=h) for h in ("rocky1", "nextcloud01") for r in make_rows()])
    monkeypatch.setattr(database, "get_agent_detail", lambda host: (
        dict(FAKE_AGENTS[0]), [], {"cpu_avg": 20, "cpu_max": 80, "mem_avg": 50, "mem_max": 70, "n": 20},
        [{"service_name": "sshd", "status": "active"}]) if host == "rocky1" else None)
    monkeypatch.setattr(auth, "get_user", lambda uid: dict(FAKE_USER) if uid == 1 else None)
    application = server_app.create_app()
    application.config.update(TESTING=True)
    return application


@pytest.fixture
def client(app):
    """Testclient zonder login."""
    return app.test_client()


@pytest.fixture
def logged_in(app):
    """Testclient die al ingelogd is als viewer."""
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = 1
        s["username"] = "tester"
        s["role"] = "viewer"
        s["csrf"] = "x"
    return c
