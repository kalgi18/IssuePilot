"""Unit tests for GitHub URL / issue parsing."""

from __future__ import annotations

import pytest

from issuepilot.github import parse_issue_ref, parse_repository_url


@pytest.mark.parametrize(
    "url,owner,name",
    [
        ("https://github.com/owner/repo", "owner", "repo"),
        ("https://github.com/owner/repo.git", "owner", "repo"),
        ("github.com/acme/widgets", "acme", "widgets"),
        ("https://www.github.com/org/pkg/", "org", "pkg"),
    ],
)
def test_parse_repository_url(url: str, owner: str, name: str) -> None:
    parsed = parse_repository_url(url)
    assert parsed.owner == owner
    assert parsed.name == name
    assert parsed.url == f"https://github.com/{owner}/{name}"


def test_parse_repository_url_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        parse_repository_url("https://gitlab.com/owner/repo")


@pytest.mark.parametrize(
    "raw,number",
    [
        ("483", 483),
        ("#483", 483),
        ("https://github.com/owner/repo/issues/12", 12),
    ],
)
def test_parse_issue_ref(raw: str, number: int) -> None:
    parsed = parse_issue_ref(raw)
    assert parsed.number == number


def test_parse_issue_ref_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        parse_issue_ref("not-an-issue")
