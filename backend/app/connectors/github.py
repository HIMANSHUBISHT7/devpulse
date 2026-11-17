from app.connectors.base import NotFound, ReadOnlyConnector, VerifyResult


class GitHubConnector(ReadOnlyConnector):
    platform = "github"
    base_url = "https://api.github.com"

    async def verify(self, username: str) -> VerifyResult:
        try:
            u = await self._get(f"/users/{username}")
        except NotFound:
            return VerifyResult(False, self.platform, username, "user not found")
        if u.get("login", "").lower() != username.lower():
            return VerifyResult(False, self.platform, username, "login mismatch")
        mode = "authenticated" if self.authenticated else "public"
        detail = f"{mode} check ok; {u.get('public_repos')} public repos"
        return VerifyResult(True, self.platform, username, detail)

    async def summary(self, username: str) -> dict:
        user = await self._get(f"/users/{username}")
        repos = await self._get(f"/users/{username}/repos", per_page=100, sort="pushed")
        events = await self._get(f"/users/{username}/events/public", per_page=100)
        langs: dict[str, int] = {}
        for r in repos:
            if r.get("language") and not r.get("fork"):
                langs[r["language"]] = langs.get(r["language"], 0) + 1
        return {
            "profile": {k: user.get(k) for k in ("login", "name", "bio", "followers", "public_repos")},
            "repos": [
                {"name": r["name"], "language": r.get("language"), "fork": r["fork"],
                 "pushed_at": r["pushed_at"], "description": r.get("description")}
                for r in repos
            ],
            "languages": langs,
            "recent_public_events": len(events),
        }
