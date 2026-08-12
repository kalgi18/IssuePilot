"""GitHub integration: URL parsing + REST client."""

from issuepilot.github.client import GitHubAPIError, GitHubClient, GitHubRateLimitError
from issuepilot.github.parsing import (
    ParsedIssueRef,
    ParsedRepo,
    parse_issue_ref,
    parse_repository_url,
)

__all__ = [
    "ParsedRepo",
    "ParsedIssueRef",
    "parse_repository_url",
    "parse_issue_ref",
    "GitHubClient",
    "GitHubAPIError",
    "GitHubRateLimitError",
]
