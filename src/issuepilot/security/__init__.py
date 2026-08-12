"""Path sandboxing and repository content safety helpers."""

from __future__ import annotations

import os
import stat
from pathlib import Path

# Directories never indexed (in addition to .gitignore).
DEFAULT_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "venv",
        ".venv",
        "dist",
        "build",
        "coverage",
        "target",
        "__pycache__",
        ".next",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "vendor",
        "Pods",
    }
)

DEFAULT_EXCLUDE_FILE_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".map",
    ".lock",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".wasm",
    ".pyc",
    ".pyo",
    ".class",
    ".o",
    ".a",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
)

SECRET_NAME_HINTS = (
    ".env",
    "credentials",
    "secrets",
    "id_rsa",
    "id_ed25519",
    ".pem",
    ".p12",
    ".keystore",
)


class PathSecurityError(ValueError):
    """Raised when a path escapes the repository sandbox."""


def ensure_within_root(root: Path, candidate: Path) -> Path:
    """Resolve candidate and ensure it stays under root (no traversal / symlink escape)."""
    root_resolved = root.resolve()
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise PathSecurityError(f"Cannot resolve path: {candidate}") from exc

    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise PathSecurityError(
            f"Path escapes repository root: {candidate} not under {root_resolved}"
        ) from exc
    return resolved


def is_probably_binary(path: Path, sample_size: int = 8192) -> bool:
    try:
        with path.open("rb") as fh:
            chunk = fh.read(sample_size)
    except OSError:
        return True
    if b"\x00" in chunk:
        return True
    # High ratio of non-text bytes → treat as binary
    if not chunk:
        return False
    text_chars = sum(1 for b in chunk if b in (9, 10, 13) or 32 <= b <= 126)
    return (text_chars / len(chunk)) < 0.75


def looks_like_secret_file(path: Path) -> bool:
    name = path.name.lower()
    return any(hint in name for hint in SECRET_NAME_HINTS)


def should_skip_file(
    path: Path,
    *,
    max_file_bytes: int = 1_000_000,
) -> tuple[bool, str | None]:
    """Return (skip, reason)."""
    if looks_like_secret_file(path):
        return True, "secret-like filename"
    lower = path.name.lower()
    if any(lower.endswith(suf) for suf in DEFAULT_EXCLUDE_FILE_SUFFIXES):
        return True, "excluded suffix"
    try:
        st = path.stat()
    except OSError:
        return True, "stat failed"
    if stat.S_ISLNK(st.st_mode):
        return True, "symlink"
    if st.st_size > max_file_bytes:
        return True, "file too large"
    if is_probably_binary(path):
        return True, "binary"
    return False, None


def safe_relative_path(root: Path, path: Path) -> str:
    resolved = ensure_within_root(root, path)
    return resolved.relative_to(root.resolve()).as_posix()
