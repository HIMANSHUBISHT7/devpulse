from datetime import date, timedelta

from app.weekly import weekly_report
from tests.test_batch1 import auth

END = date(2026, 11, 22)


def task(i, day, by, status="done"):
    return {"id": i, "day": day, "title": f"t{i}", "status": status, "completed_by": by}


def test_weekly_only_counts_window_and_cites():
    tasks = [task(1, END, "you"), task(2, END - timedelta(days=3), "agent"),
             task(3, END - timedelta(days=10), "you"), task(4, END, None, "todo")]
    r = weekly_report(END, tasks, [], [], [])
    assert r["tasks"]["planned"] == 3 and r["tasks"]["completed"] == 2
    assert r["tasks"]["you"] == [{"title": "t1", "cite": "task#1"}]
    assert r["tasks"]["agent"] == [{"title": "t2", "cite": "task#2"}]


def test_practice_delta_uses_prior_snapshot_and_is_manual():
    snaps = [
        {"id": 1, "platform": "leetcode", "taken_on": date(2026, 11, 17), "total": 603},
        {"id": 2, "platform": "leetcode", "taken_on": date(2026, 11, 24), "total": 700},
    ]
    r = weekly_report(date(2026, 11, 30), [], snaps, [], [])
    p = r["practice"][0]
    assert p["solved_this_week"] == 97 and p["source"].startswith("manual")
    assert p["cites"] == ["snapshot#2"]


def test_single_snapshot_gives_no_fake_delta():
    snaps = [{"id": 1, "platform": "leetcode", "taken_on": END, "total": 603}]
    assert weekly_report(END, [], snaps, [], [])["practice"][0]["solved_this_week"] is None


def test_unproven_cert_never_reported_as_earned():
    certs = [{"id": 1, "name": "X", "issuer": "Y", "status": "earned", "earned_on": END,
              "credential_url": None}]
    assert weekly_report(END, [], [], [], certs)["certifications_earned"] == []


def test_empty_week_is_empty_not_invented():
    r = weekly_report(END, [], [], [], [])
    assert r["tasks"]["completed"] == 0 and r["practice"] == [] and r["learning"]["minutes"] == 0


def test_cert_earned_requires_proof(client):
    h = auth(client)
    cid = client.post("/certifications", json={"name": "AZ-900", "issuer": "Microsoft"},
                      headers=h).json()["id"]
    assert client.put(f"/certifications/{cid}", json={"status": "earned"}, headers=h).status_code == 422
    ok = client.put(f"/certifications/{cid}", headers=h, json={
        "status": "earned", "earned_on": date.today().isoformat(),
        "credential_url": "https://learn.microsoft.com/credentials/x"})
    assert ok.status_code == 200
    listed = client.get("/certifications", headers=h).json()[0]
    assert listed["status"] == "earned" and listed["verified"] is False


def test_learning_needs_real_notes_and_appears_in_report(client):
    h = auth(client)
    lid = client.post("/learning", json={"title": "LLM APIs", "minutes": 45}, headers=h).json()["id"]
    assert client.post(f"/learning/{lid}/complete", json={"notes": "short"}, headers=h).status_code == 422
    notes = "Messages API takes model, max_tokens and messages; system sets behaviour."
    assert client.post(f"/learning/{lid}/complete", json={"notes": notes}, headers=h).status_code == 200
    rep = client.get("/reports/weekly", headers=h).json()
    assert rep["learning"]["minutes"] == 45
    assert rep["learning"]["items"][0]["cite"] == f"learning#{lid}"


def test_weekly_requires_auth(client):
    assert client.get("/reports/weekly").status_code == 401


def test_learning_list(client):
    h = auth(client)
    client.post("/learning", json={"title": "LLM APIs", "minutes": 45}, headers=h)
    items = client.get("/learning", headers=h).json()
    assert [i["title"] for i in items] == ["LLM APIs"] and items[0]["status"] == "todo"
