from datetime import date, timedelta

import httpx

from app import connectors, engine
from app.connectors.github import GitHubConnector
from tests.test_batch1 import auth

GH = {
    "profile": {"login": "HIMANSHUBISHT7", "name": None, "bio": None, "followers": 1,
                "public_repos": 2},
    "repos": [{"name": "Restro-Maker", "fork": False, "description": None},
              {"name": "fork-x", "fork": True, "description": None}],
    "recent_public_events": 0,
}


def test_profile_quality_flags_real_gaps_in_priority_order():
    f = engine.profile_quality(GH)
    ids = [x["id"] for x in f]
    assert {"gh-bio", "gh-readme", "gh-quiet", "gh-desc", "gh-name"} <= set(ids)
    assert f[0]["severity"] == "high"
    assert "fork-x" not in f[[x["id"] for x in f].index("gh-desc")]["fix"]


def test_profile_quality_clean_profile_has_no_findings():
    ok = {"profile": {"login": "a", "name": "A", "bio": "x"},
          "repos": [{"name": "a", "fork": False, "description": "d"}],
          "recent_public_events": 5}
    assert engine.profile_quality(ok) == []


def test_skill_gaps_sorted_and_respect_ratings():
    g = engine.skill_gaps({"Python": 4, "Docker": 1})
    names = [x["skill"] for x in g]
    assert "Python" not in names and "Docker" in names
    assert g[0]["level"] == 0


def test_plan_is_grounded_and_marks_tracks():
    practice = [{"platform": "leetcode", "total": 603, "hard": 6, "hard_share": 6 / 603}]
    plan = engine.build_plan(date(2026, 11, 17), practice, engine.profile_quality(GH),
                             engine.skill_gaps({}), date(2026, 11, 1))
    assert 3 <= len(plan) <= 5
    assert all(t["why"] for t in plan)
    assert plan[0]["track"] == "you" and "LeetCode" in plan[0]["why"]
    assert any(t["track"] == "agent" for t in plan)
    assert any("days ago" in t["why"] for t in plan) or len(plan) == 5


def test_report_separates_agent_and_you():
    tasks = [
        {"title": "a", "status": "done", "completed_by": "you"},
        {"title": "b", "status": "done", "completed_by": "agent"},
        {"title": "c", "status": "todo", "completed_by": None},
    ]
    r = engine.daily_report(tasks)
    assert r["you_did"] == ["a"] and r["agent_did"] == ["b"] and r["not_done"] == ["c"]
    assert r["needs_understanding"] == ["b"]


def _stub_github(monkeypatch):
    def h(req):
        p = req.url.path
        if p.endswith("/events/public"):
            return httpx.Response(200, json=[])
        if p.endswith("/repos"):
            return httpx.Response(200, json=[{"name": "Restro-Maker", "language": "TypeScript",
                                              "fork": False, "pushed_at": "2026-07-08",
                                              "description": None}])
        return httpx.Response(200, json={"login": "HIMANSHUBISHT7", "name": None, "bio": None,
                                         "followers": 1, "public_repos": 1})

    monkeypatch.setattr(connectors, "get_connector",
                        lambda p, t=None: GitHubConnector(transport=httpx.MockTransport(h)))


def test_start_today_end_to_end(client, monkeypatch):
    _stub_github(monkeypatch)
    h = auth(client)
    client.post("/profiles", json={"platform": "github", "username": "HIMANSHUBISHT7"}, headers=h)
    client.post("/practice/snapshots", headers=h, json={
        "platform": "leetcode", "taken_on": (date.today() - timedelta(days=10)).isoformat(),
        "easy": 403, "medium": 194, "hard": 6})
    r = client.post("/daily/start", headers=h)
    assert r.status_code == 201 and r.json()["created"] is True
    tasks = r.json()["tasks"]
    assert tasks and all(t["status"] == "todo" for t in tasks)
    again = client.post("/daily/start", headers=h).json()
    assert again["created"] is False and len(again["tasks"]) == len(tasks)

    you = next(t for t in tasks if t["track"] == "you")
    bad = client.post(f"/daily/tasks/{you['id']}/complete", headers=h,
                      json={"completed_by": "agent", "evidence": "nope"})
    assert bad.status_code == 422
    assert client.post(f"/daily/tasks/{you['id']}/complete", headers=h,
                       json={"completed_by": "you", "evidence": ""}).status_code == 422
    ok = client.post(f"/daily/tasks/{you['id']}/complete", headers=h,
                     json={"completed_by": "you", "evidence": "solved 2 mediums, notes in repo"})
    assert ok.json()["status"] == "done"
    rep = client.get("/daily/report", headers=h).json()
    assert rep["completed"] == 1 and len(rep["you_did"]) == 1 and rep["agent_did"] == []


def test_skills_upsert_and_gaps(client):
    h = auth(client)
    client.put("/skills", json={"name": "Python", "level": 4}, headers=h)
    client.put("/skills", json={"name": "Python", "level": 5}, headers=h)
    g = client.get("/skills/gaps", headers=h).json()["gaps"]
    assert "Python" not in [x["skill"] for x in g] and len(g) > 5
    assert client.put("/skills", json={"name": "X", "level": 9}, headers=h).status_code == 422


def test_plan_has_no_duplicate_activity_task():
    quality = [{"id": "gh-quiet", "severity": "high", "text": "No public GitHub activity.",
                "fix": "Ship one small, real improvement to a project this week."}]
    plan = engine.build_plan(date(2026, 11, 19), [], quality, [], None)
    titles = [t["title"] for t in plan]
    assert len(titles) == len(set(titles))
    assert sum("improvement" in t for t in titles) == 1
