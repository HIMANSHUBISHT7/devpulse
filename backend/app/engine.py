"""Pure, deterministic analysis logic (no I/O) so every output is testable and explainable.
Every suggestion carries a `why` that points at the data it came from."""

from datetime import date, datetime

TARGET_SKILLS: dict[str, list[str]] = {
    "Fundamentals": ["Data Structures & Algorithms", "System Design", "SQL", "Git"],
    "Backend": ["Python", "FastAPI", "PostgreSQL", "Redis", "REST API design", "Docker"],
    "Frontend": ["TypeScript", "React", "Next.js", "Tailwind CSS"],
    "AI Engineering": ["LLM APIs", "Prompt engineering", "RAG", "Evaluation", "Vector databases"],
    "DevOps": ["CI/CD", "Linux", "Cloud deployment", "Monitoring"],
}


def profile_quality(github: dict) -> list[dict]:
    """Checks from public GitHub data. Returns findings, most important first."""
    p, repos = github["profile"], github["repos"]
    found: list[dict] = []
    if not p.get("bio"):
        found.append({"id": "gh-bio", "severity": "high", "text": "GitHub profile has no bio.",
                      "fix": "Add a one-line headline (role + focus)."})
    if not p.get("name"):
        found.append({"id": "gh-name", "severity": "medium", "text": "GitHub profile has no display name.",
                      "fix": "Set your real name in profile settings."})
    if not any(r["name"].lower() == p["login"].lower() for r in repos):
        found.append({"id": "gh-readme", "severity": "high",
                      "text": "No profile README repository.",
                      "fix": f"Create the public repo '{p['login']}/{p['login']}' with a README."})
    undocumented = [r["name"] for r in repos if not r.get("description") and not r["fork"]]
    if undocumented:
        found.append({"id": "gh-desc", "severity": "medium",
                      "text": f"{len(undocumented)} original repos lack a description.",
                      "fix": "Add one-line descriptions to: " + ", ".join(undocumented[:5])})
    if github.get("recent_public_events", 0) == 0:
        found.append({"id": "gh-quiet", "severity": "high",
                      "text": "No public GitHub activity in the recent window.",
                      "fix": "Ship one small, real improvement to a project this week."})
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(found, key=lambda f: order[f["severity"]])


def skill_gaps(known: dict[str, int]) -> list[dict]:
    """known: skill name -> self-rated level 0-5 (manual). Missing skills count as 0."""
    lowered = {k.lower(): v for k, v in known.items()}
    gaps = []
    for category, skills in TARGET_SKILLS.items():
        for s in skills:
            level = lowered.get(s.lower(), 0)
            if level < 3:
                gaps.append({"skill": s, "category": category, "level": level})
    return sorted(gaps, key=lambda g: (g["level"], g["category"]))


def build_plan(
    today: date,
    practice: list[dict],
    quality: list[dict],
    gaps: list[dict],
    last_snapshot: date | None,
) -> list[dict]:
    """Returns 3-5 proposed tasks. Tracks: 'you' (you do it) or 'agent' (agent drafts, you review)."""
    tasks: list[dict] = []
    lc = next((p for p in practice if p["platform"] == "leetcode"), None)
    if lc and lc["total"]:
        why = (f"LeetCode snapshot: {lc['hard']} Hard of {lc['total']} solved "
               f"({lc['hard_share']:.1%}); Medium/Hard is where interviews are decided.")
        tasks.append({"title": "Solve 2 LeetCode Medium problems on your own, then 1 Hard attempt "
                      "(hints only after 25 minutes)", "track": "you", "minutes": 90, "why": why})
    else:
        tasks.append({"title": "Log your current LeetCode/CodeChef/GfG counts as a snapshot",
                      "track": "you", "minutes": 10, "why": "No practice data recorded yet."})
    agent_ids = ("gh-readme", "gh-desc")
    picks = quality[:1]
    if quality and quality[0]["id"] not in agent_ids:
        picks += [q for q in quality if q["id"] in agent_ids][:1]  # something the agent can draft
    for q in picks:
        agent_ok = q["id"] in agent_ids
        tasks.append({
            "title": q["fix"],
            "track": "agent" if agent_ok else "you",
            "minutes": 30,
            "why": f"Profile check: {q['text']}"
                   + (" Agent drafts it; you review and publish." if agent_ok else ""),
        })
    if gaps:
        g = gaps[0]
        tasks.append({"title": f"Learn and write notes on: {g['skill']} (45 min), then explain it "
                      "back in your own words", "track": "you", "minutes": 45,
                      "why": f"Skill gap: '{g['skill']}' ({g['category']}) is rated {g['level']}/5."})
    already = {q["id"] for q in picks}
    if "gh-quiet" in {q["id"] for q in quality} and "gh-quiet" not in already:
        tasks.append({"title": "Make one real improvement in a project you understand "
                      "(bug fix, test, or README) and commit it", "track": "you", "minutes": 60,
                      "why": "No recent public GitHub activity."})
    if last_snapshot and (today - last_snapshot).days >= 7:
        tasks.append({"title": "Update your practice snapshot with current counts", "track": "you",
                      "minutes": 5, "why": f"Last snapshot was {(today - last_snapshot).days} days ago."})
    return tasks[:5]


def daily_report(tasks: list[dict]) -> dict:
    done = [t for t in tasks if t["status"] == "done"]
    return {
        "planned": len(tasks),
        "completed": len(done),
        "you_did": [t["title"] for t in done if t["completed_by"] == "you"],
        "agent_did": [t["title"] for t in done if t["completed_by"] == "agent"],
        "not_done": [t["title"] for t in tasks if t["status"] != "done"],
        "needs_understanding": [t["title"] for t in done if t["completed_by"] == "agent"],
        "note": "Only items you or the agent marked complete (with evidence) are counted.",
    }


def parse_dt(v: datetime | None) -> date | None:
    return v.date() if v else None
