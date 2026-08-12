"""Security helper unit tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from issuepilot.security import (
    PathSecurityError,
    ensure_within_root,
    looks_like_secret_file,
    should_skip_file,
)


def test_ensure_within_root_allows_nested(tmp_path: Path) -> None:
    child = tmp_path / "src" / "main.py"
    child.parent.mkdir(parents=True)
    child.write_text("x = 1\n", encoding="utf-8")
    resolved = ensure_within_root(tmp_path, child)
    assert resolved == child.resolve()


def test_ensure_within_root_blocks_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / "other"
    with pytest.raises(PathSecurityError):
        ensure_within_root(tmp_path, outside)


def test_secret_and_binary_skip(tmp_path: Path) -> None:
    secret = tmp_path / ".env"
    secret.write_text("TOKEN=abc\n", encoding="utf-8")
    assert looks_like_secret_file(secret)
    skip, reason = should_skip_file(secret)
    assert skip
    assert reason == "secret-like filename"

    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\x00\x01\x02\x03" * 100)
    skip, reason = should_skip_file(binary)
    assert skip
    assert reason in {"binary", "excluded suffix"}
