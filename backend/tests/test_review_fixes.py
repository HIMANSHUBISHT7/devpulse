"""Regression tests for the three must-fix findings of the 2026-12-23 review."""

import asyncio
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

from app import config, connectors, db
from app.connectors.github import GitHubConnector
from tests.test_batch1 import CREDS, auth
from tests.test_batch4 import _stub_github


def _github_answers(monkeypatch, response):
    monkeypatch.setattr(connectors, "get_connector", lambda p, t=None: GitHubConnector(
        transport=httpx.MockTransport(lambda req: response)))


def test_github_failure_is_an_error_and_nothing_is_saved(client, monkeypatch):
    h = auth(client)
    client.post("/profiles", json={"platform": "github", "username": "HIMANSHUBISHT7"}, headers=h)

    _github_answers(monkeypatch, httpx.Response(429, headers={"retry-after": "60"}))
    assert client.post("/daily/start", headers=h).status_code == 429
    assert client.get("/analytics/profile-quality", headers=h).status_code == 429

    _github_answers(monkeypatch, httpx.Response(403))  # a refusal that is not a rate limit
    assert client.post("/daily/start", headers=h).status_code == 502
    assert client.get("/daily/report", headers=h).json()["planned"] == 0  # no frozen plan

    _stub_github(monkeypatch)  # GitHub is back: the plan is built, with its profile tasks
    r = client.post("/daily/start", headers=h).json()
    assert r["created"] is True and any("README" in t["title"] or "bio" in t["title"] for t in r["tasks"])


def test_no_github_profile_still_builds_a_plan(client):
    h = auth(client)
    r = client.post("/daily/start", headers=h)
    assert r.status_code == 201 and r.json()["created"] is True


async def test_two_starts_at_once_store_one_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    monkeypatch.setenv("APP_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    config.get_settings.cache_clear()
    from app.main import app

    await db.create_all()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            await c.post("/auth/setup", json=CREDS)
            token = (await c.post("/auth/login", json=CREDS)).json()["access_token"]
            h = {"Authorization": f"Bearer {token}"}
            a, b = await asyncio.gather(c.post("/daily/start", headers=h), c.post("/daily/start", headers=h))
            assert sorted([a.json()["created"], b.json()["created"]]) == [False, True]
            assert a.json()["tasks"] == b.json()["tasks"]
            planned = (await c.get("/daily/report", headers=h)).json()["planned"]
            assert planned == len(a.json()["tasks"])
    finally:
        await db.reset_engine()
        config.get_settings.cache_clear()


def test_dashboard_does_not_default_to_the_port_of_another_project():
    page = Path(__file__).resolve().parents[2] / "frontend" / "src" / "components" / "dashboard.tsx"
    src = page.read_text(encoding="utf-8")
    assert '?? "http://localhost:8001"' in src and "localhost:8000" not in src
