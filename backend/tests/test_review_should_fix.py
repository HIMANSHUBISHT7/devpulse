"""Regression tests for findings 4-12 of the 2026-12-23 review."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import String

from app import api, config, connectors, daily, engine, practice, weekly
from app.connectors.github import GitHubConnector
from app.models import AuditLog, Credential, PlatformProfile
from tests.test_batch1 import CREDS, auth


def _snap(client, h, total, days_ago=0):
    day = datetime.now(UTC).date() - timedelta(days=days_ago)
    return client.post("/practice/snapshots", headers=h, json={
        "platform": "leetcode", "taken_on": day.isoformat(), "easy": total})


def test_a_done_record_cannot_be_rewritten(client):
    h = auth(client)
    task = client.post("/daily/start", headers=h).json()["tasks"][0]
    url = f"/daily/tasks/{task['id']}/complete"
    assert client.post(url, headers=h, json={"completed_by": "you", "evidence": "first"}).status_code == 200
    again = client.post(url, headers=h, json={"completed_by": "you", "evidence": "second"})
    assert again.status_code == 409
    assert client.post("/daily/start", headers=h).json()["tasks"][0]["evidence"] == "first"

    item = client.post("/learning", headers=h, json={"title": "RAG"}).json()["id"]
    notes = {"notes": "first notes, long enough to count"}
    assert client.post(f"/learning/{item}/complete", headers=h, json=notes).status_code == 200
    assert client.post(f"/learning/{item}/complete", headers=h, json=notes).status_code == 409


def test_future_snapshot_is_rejected_but_a_browser_one_day_ahead_is_not(client):
    h = auth(client)
    assert _snap(client, h, 5, days_ago=-2).status_code == 422
    assert _snap(client, h, 5, days_ago=-1).status_code == 201


@pytest.mark.parametrize(("body", "table"), [
    (api.ProfileIn, PlatformProfile), (api.CredentialIn, Credential), (daily.SkillIn, daily.Skill),
    (daily.CompleteIn, daily.DailyTask), (practice.SnapshotIn, practice.PracticeSnapshot),
    (weekly.CertIn, weekly.Certification), (weekly.LearnIn, weekly.LearningItem),
    (weekly.LearnDoneIn, weekly.LearningItem),
])
def test_text_limits_match_the_columns(body, table):
    """SQLite ignores column sizes and Postgres does not, so compare the declarations."""
    checked = 0
    for name, field in body.model_fields.items():
        col = table.__table__.columns.get(name)
        if col is None or not isinstance(col.type, String):
            continue
        rules = {k: getattr(m, k) for m in field.metadata for k in ("max_length", "pattern")
                 if getattr(m, k, None)}
        same = rules.get("max_length") == col.type.length
        assert same or rules.get("pattern"), f"{body.__name__}.{name}"
        checked += 1
    assert checked


def test_long_generated_text_is_cut_to_the_columns(client):
    h = auth(client)
    assert client.post("/skills", headers=h, json={}).status_code == 405  # PUT only
    r = client.put("/skills", headers=h, json={"name": "x" * 81, "level": 1})
    assert r.status_code == 422 and "80" in r.json()["detail"][0]["msg"]
    cert = client.post("/certifications", headers=h, json={"name": "a", "issuer": "b"}).json()["id"]
    assert client.put(f"/certifications/{cert}", headers=h, json={
        "status": "earned", "earned_on": "2026-01-01",
        "credential_url": "https://example.com/" + "a" * 500}).status_code == 422

    fix = {"id": "gh-desc", "severity": "medium", "text": "t", "fix": "r" * 530}
    plan = engine.build_plan(date(2026, 1, 1), [], [fix], [], None)
    assert max(len(t["title"]) for t in plan) == 300


async def test_audit_cuts_long_values():
    from app import audit

    rows = []

    class Session:
        add = staticmethod(rows.append)

        async def commit(self):
            pass

    await audit.record(Session(), "e" * 254, "learning.add", "t" * 300)
    assert len(rows[0].actor) == AuditLog.actor.type.length
    assert len(rows[0].target) == AuditLog.target.type.length


def _tokens_seen(monkeypatch, response):
    seen = []

    def make(platform, token=None):
        seen.append(token)
        return GitHubConnector(token, transport=httpx.MockTransport(lambda req: response))

    monkeypatch.setattr(connectors, "get_connector", make)
    return seen


def _github(client, h, *tokens):
    for i, t in enumerate(tokens):
        client.post("/credentials", headers=h, json={"platform": "github", "label": f"k{i}", "secret": t})
    profile = {"platform": "github", "username": "someone"}
    return client.post("/profiles", headers=h, json=profile).json()["id"]


def test_newest_token_is_used_for_verify_and_for_the_quality_check(client, monkeypatch):
    h = auth(client)
    seen = _tokens_seen(monkeypatch, httpx.Response(401))
    pid = _github(client, h, "old", "new")
    r = client.post(f"/profiles/{pid}/verify", headers=h)
    assert r.status_code == 502 and "token was rejected" in r.json()["detail"]
    assert client.get("/analytics/profile-quality", headers=h).status_code == 502
    assert seen == ["new", "new"]


@pytest.mark.parametrize(("response", "status"), [
    (httpx.Response(200, text="<html>maintenance</html>"), 502),
    (httpx.Response(429, headers={"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}), 429),
])
def test_odd_platform_answers_are_clear_errors(client, monkeypatch, response, status):
    h = auth(client)
    _tokens_seen(monkeypatch, response)
    pid = _github(client, h)
    assert client.post(f"/profiles/{pid}/verify", headers=h).status_code == status


@pytest.mark.parametrize(("key", "message"), [
    (Fernet.generate_key().decode(), "cannot decrypt"), ("not-a-key", "not a valid Fernet key")])
def test_changed_encryption_key_is_a_clear_error(client, monkeypatch, key, message):
    h = auth(client)
    pid = _github(client, h, "tok")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", key)
    config.get_settings.cache_clear()
    r = client.post(f"/profiles/{pid}/verify", headers=h)
    assert r.status_code == 500 and message in r.json()["detail"]


def test_a_corrected_total_is_not_negative_progress(client):
    h = auth(client)
    _snap(client, h, 400, days_ago=1)
    _snap(client, h, 395)
    assert client.get("/practice/summary", headers=h).json()["platforms"][0]["solved_since_previous"] == 0
    end = datetime.now(UTC).date().isoformat()
    week = client.get(f"/reports/weekly?week_end={end}", headers=h).json()
    assert week["practice"][0]["solved_this_week"] == 0 and week["practice"][0]["latest_total"] == 395


def test_failed_logins_are_limited_and_the_limit_expires(client, monkeypatch):
    auth(client)
    wrong = {**CREDS, "password": "not-the-password"}
    codes = [client.post("/auth/login", json=wrong).status_code for _ in range(api.MAX_FAILED_LOGINS + 1)]
    assert codes == [401] * api.MAX_FAILED_LOGINS + [429]
    assert client.post("/auth/login", json=CREDS).status_code == 429
    monkeypatch.setattr(api, "LOGIN_WINDOW", 0)
    assert client.post("/auth/login", json=CREDS).status_code == 200
    assert api._failed_logins == []  # a good login resets the count
