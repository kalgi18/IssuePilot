"""Indexing package — clone, walk, and later AST indexing."""

from issuepilot.indexing.clone import (
    CloneResult,
    RepositorySizeError,
    WalkedFile,
    clone_or_update_repository,
    walk_repository_files,
)

__all__ = [
    "CloneResult",
    "RepositorySizeError",
    "WalkedFile",
    "clone_or_update_repository",
    "walk_repository_files",
]
