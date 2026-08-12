"""GitHub URL / issue reference parsing utilities."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ParsedRepo:
    owner: str
    name: str
    url: str


@dataclass(frozen=True)
class ParsedIssueRef:
    number: int | None
    url: str | None
    raw: str


_REPO_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_ISSUE_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+)/issues/(?P<num>\d+)/?$",
    re.IGNORECASE,
)
_ISSUE_NUM_RE = re.compile(r"^#?(?P<num>\d+)$")


def parse_repository_url(value: str) -> ParsedRepo:
    cleaned = value.strip().rstrip("/")
    match = _REPO_RE.match(cleaned)
    if not match:
        raise ValueError(
            "Invalid repository URL. Expected https://github.com/owner/repo"
        )
    owner = match.group("owner")
    name = match.group("name")
    return ParsedRepo(
        owner=owner,
        name=name,
        url=f"https://github.com/{owner}/{name}",
    )


def parse_issue_ref(value: str) -> ParsedIssueRef:
    cleaned = value.strip()
    url_match = _ISSUE_URL_RE.match(cleaned)
    if url_match:
        num = int(url_match.group("num"))
        return ParsedIssueRef(number=num, url=cleaned, raw=cleaned)
    num_match = _ISSUE_NUM_RE.match(cleaned)
    if num_match:
        return ParsedIssueRef(number=int(num_match.group("num")), url=None, raw=cleaned)
    raise ValueError(
        "Invalid issue reference. Expected issue number (e.g. 483) or GitHub issue URL."
    )
