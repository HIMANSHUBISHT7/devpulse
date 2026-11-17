"""Read-only connectors for Hugging Face, Docker Hub and Stack Overflow (public endpoints)."""

from app.connectors.base import NotFound, ReadOnlyConnector, VerifyResult


class HuggingFaceConnector(ReadOnlyConnector):
    platform = "huggingface"
    base_url = "https://huggingface.co/api"

    async def verify(self, username: str) -> VerifyResult:
        try:
            u = await self._get(f"/users/{username}/overview")
        except NotFound:
            return VerifyResult(False, self.platform, username, "user not found")
        detail = (f"found; models={u.get('numModels', 0)} datasets={u.get('numDatasets', 0)} "
                  f"spaces={u.get('numSpaces', 0)}")
        return VerifyResult(True, self.platform, username, detail)


class DockerHubConnector(ReadOnlyConnector):
    platform = "dockerhub"
    base_url = "https://hub.docker.com/v2"

    async def verify(self, username: str) -> VerifyResult:
        try:
            u = await self._get(f"/users/{username}/")
        except NotFound:
            return VerifyResult(False, self.platform, username, "user not found")
        repos = await self._get(f"/repositories/{username}/", page_size=100)
        return VerifyResult(True, self.platform, username,
                            f"found {u.get('username')}; {repos.get('count', 0)} public repos")


class StackOverflowConnector(ReadOnlyConnector):
    """username must be the numeric Stack Exchange user id (e.g. 28876914)."""

    platform = "stackoverflow"
    base_url = "https://api.stackexchange.com/2.3"

    async def verify(self, username: str) -> VerifyResult:
        if not username.isdigit():
            return VerifyResult(False, self.platform, username, "use the numeric user id")
        data = await self._get(f"/users/{username}", site="stackoverflow")
        items = data.get("items", [])
        if not items:
            return VerifyResult(False, self.platform, username, "user not found")
        u = items[0]
        return VerifyResult(True, self.platform, username,
                            f"{u['display_name']}; reputation {u['reputation']}")
