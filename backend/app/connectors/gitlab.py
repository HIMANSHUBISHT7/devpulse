from app.connectors.base import ReadOnlyConnector, VerifyResult


class GitLabConnector(ReadOnlyConnector):
    platform = "gitlab"
    base_url = "https://gitlab.com/api/v4"

    async def verify(self, username: str) -> VerifyResult:
        users = await self._get("/users", username=username)
        if not users:
            return VerifyResult(False, self.platform, username, "user not found")
        return VerifyResult(True, self.platform, username, f"user id {users[0]['id']} found")

    async def summary(self, username: str) -> dict:
        users = await self._get("/users", username=username)
        if not users:
            return {"profile": None, "projects": []}
        projects = await self._get(f"/users/{users[0]['id']}/projects", per_page=100)
        return {
            "profile": {"username": users[0]["username"], "id": users[0]["id"]},
            "projects": [
                {"path": p["path_with_namespace"], "last_activity_at": p["last_activity_at"]}
                for p in projects
            ],
        }
