import httpx

from app.connectors.others import DockerHubConnector, HuggingFaceConnector, StackOverflowConnector
from tests.test_batch1 import auth


def mock(fn):
    return httpx.MockTransport(fn)


async def test_huggingface_ok_and_missing():
    ok = HuggingFaceConnector(transport=mock(lambda r: httpx.Response(200, json={"numModels": 0})))
    assert (await ok.verify("u")).ok
    gone = HuggingFaceConnector(transport=mock(lambda r: httpx.Response(404)))
    assert not (await gone.verify("u")).ok


async def test_dockerhub_verify():
    def h(req):
        if "/repositories/" in req.url.path:
            return httpx.Response(200, json={"count": 0})
        return httpx.Response(200, json={"username": "himanshubisht77"})

    res = await DockerHubConnector(transport=mock(h)).verify("himanshubisht77")
    assert res.ok and "0 public repos" in res.detail


async def test_stackoverflow_requires_numeric_id_and_handles_empty():
    c = StackOverflowConnector(transport=mock(lambda r: httpx.Response(200, json={"items": []})))
    assert not (await c.verify("himanshu-bisht")).ok
    assert not (await c.verify("123")).ok
    c2 = StackOverflowConnector(transport=mock(lambda r: httpx.Response(
        200, json={"items": [{"display_name": "H", "reputation": 1}]})))
    assert (await c2.verify("28876914")).ok


def test_practice_requires_auth(client):
    assert client.get("/practice/summary").status_code == 401


def test_practice_snapshots_are_manual_and_summarised(client):
    h = auth(client)
    first = {"platform": "LeetCode", "taken_on": "2026-11-17", "easy": 403, "medium": 194,
             "hard": 6, "evidence": "profile screenshot 2026-11-17"}
    r = client.post("/practice/snapshots", json=first, headers=h)
    assert r.status_code == 201 and r.json()["source"] == "manual" and r.json()["total"] == 603
    client.post("/practice/snapshots", json={**first, "taken_on": "2026-11-24", "medium": 199},
                headers=h)
    s = client.get("/practice/summary", headers=h).json()
    p = s["platforms"][0]
    assert s["source"].startswith("manual")
    assert p["platform"] == "leetcode" and p["total"] == 608 and p["solved_since_previous"] == 5
    assert p["hard_share"] == round(6 / 608, 3)


def test_kaggle_and_others_are_manual_only(client):
    h = auth(client)
    pid = client.post("/profiles", json={"platform": "kaggle", "username": "himanshubisht7"},
                      headers=h).json()["id"]
    assert client.post(f"/profiles/{pid}/verify", headers=h).status_code == 422
