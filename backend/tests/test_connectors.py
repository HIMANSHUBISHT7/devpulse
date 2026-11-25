import httpx
import pytest

from app import connectors
from app.connectors.base import RateLimited, ReadOnlyConnector
from app.connectors.github import GitHubConnector
from app.connectors.gitlab import GitLabConnector
from tests.test_batch1 import CREDS, auth

GH_USER = {"login": "HIMANSHUBISHT7", "public_repos": 11, "followers": 1, "name": None, "bio": None}


def mock(handler):
    return httpx.MockTransport(handler)


async def test_github_verify_ok_and_only_get():
    seen = []

    def h(req):
        seen.append(req.method)
        return httpx.Response(200, json=GH_USER)

    c = GitHubConnector(transport=mock(h))
    res = await c.verify("himanshubisht7")
    assert res.ok and "public" in res.detail
    assert set(seen) == {"GET"}


async def test_github_verify_not_found():
    c = GitHubConnector(transport=mock(lambda r: httpx.Response(404)))
    assert (await c.verify("nobody")).ok is False


async def test_retries_transient_then_succeeds():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, json=GH_USER)

    c = GitHubConnector(transport=mock(h))
    c.max_attempts = 3
    assert (await c.verify("HIMANSHUBISHT7")).ok
    assert calls["n"] == 3


async def test_rate_limit_raises_not_hammers():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    c = GitHubConnector(transport=mock(h))
    with pytest.raises(RateLimited):
        await c.verify("x")
    assert calls["n"] == 1


async def test_gitlab_verify_and_empty_projects():
    def h(req):
        if req.url.path.endswith("/users"):
            return httpx.Response(200, json=[{"id": 7, "username": "u"}])
        return httpx.Response(200, json=[])

    c = GitLabConnector(transport=mock(h))
    assert (await c.verify("u")).ok
    assert (await c.summary("u"))["projects"] == []


def test_no_write_methods_anywhere():
    forbidden = {"post", "put", "patch", "delete", "create", "update", "publish", "submit"}
    for cls in [ReadOnlyConnector, *connectors.REGISTRY.values()]:
        public = {n.lower() for n in dir(cls) if not n.startswith("_")}
        assert not (public & forbidden), cls


def test_verify_endpoint_marks_connected_only_after_live_check(client, monkeypatch):
    h = auth(client)
    pid = client.post("/profiles", json={"platform": "github", "username": "HIMANSHUBISHT7"},
                      headers=h).json()["id"]
    assert client.get("/profiles", headers=h).json()[0]["status"] == "unverified"

    monkeypatch.setattr(connectors, "get_connector",
                        lambda p, t=None: GitHubConnector(transport=mock(
                            lambda r: httpx.Response(200, json=GH_USER))))
    r = client.post(f"/profiles/{pid}/verify", headers=h)
    assert r.json()["status"] == "connected"


def test_verify_failure_is_not_connected(client, monkeypatch):
    h = auth(client)
    pid = client.post("/profiles", json={"platform": "github", "username": "ghost"},
                      headers=h).json()["id"]
    monkeypatch.setattr(connectors, "get_connector",
                        lambda p, t=None: GitHubConnector(transport=mock(
                            lambda r: httpx.Response(404))))
    assert client.post(f"/profiles/{pid}/verify", headers=h).json()["status"] == "failed"


def test_manual_only_platforms_refuse_verify(client):
    h = auth(client)
    pid = client.post("/profiles", json={"platform": "leetcode", "username": "user0886uG"},
                      headers=h).json()["id"]
    assert client.post(f"/profiles/{pid}/verify", headers=h).status_code == 422
    assert client.get("/profiles", headers=h).json()[0]["status"] == "unverified"


assert CREDS  # imported helper fixtures


async def test_github_summary_counts_recent_pushes_not_events():
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    repos = [
        {"name": "new", "language": "Python", "fork": False, "description": "d",
         "pushed_at": (now - timedelta(days=1)).strftime(fmt)},
        {"name": "old", "language": "C", "fork": False, "description": "d",
         "pushed_at": (now - timedelta(days=90)).strftime(fmt)},
        {"name": "forky", "language": "C", "fork": True, "description": "d",
         "pushed_at": now.strftime(fmt)},
    ]

    def h(req):
        return httpx.Response(200, json=repos if req.url.path.endswith("/repos") else GH_USER)

    s = await GitHubConnector(transport=mock(h)).summary("x")
    assert s["recent_pushes"] == 1
