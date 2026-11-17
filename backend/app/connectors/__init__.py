from app.connectors.base import ReadOnlyConnector
from app.connectors.github import GitHubConnector
from app.connectors.gitlab import GitLabConnector
from app.connectors.others import DockerHubConnector, HuggingFaceConnector, StackOverflowConnector

REGISTRY: dict[str, type[ReadOnlyConnector]] = {
    "github": GitHubConnector,
    "gitlab": GitLabConnector,
    "huggingface": HuggingFaceConnector,
    "dockerhub": DockerHubConnector,
    "stackoverflow": StackOverflowConnector,
}

# Platforms with no official/usable API: handled by manual import, never scraped.
# Kaggle's official API needs a user-created API token, so it stays manual until one is provided.
MANUAL_ONLY = {"leetcode", "hackerrank", "codechef", "geeksforgeeks", "linkedin", "codolio", "kaggle"}


def get_connector(platform: str, token: str | None = None) -> ReadOnlyConnector | None:
    cls = REGISTRY.get(platform)
    return cls(token=token) if cls else None
