"""Repository cloning and safe filesystem walking."""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from git import Repo
from git.exc import GitCommandError, InvalidGitRepositoryError

from issuepilot.config import Settings, get_settings
from issuepilot.security import (
    DEFAULT_EXCLUDE_DIRS,
    ensure_within_root,
    safe_relative_path,
    should_skip_file,
)

logger = logging.getLogger(__name__)

try:
    import pathspec
except ImportError:  # optional until pathspec installed
    pathspec = None  # type: ignore[assignment]


@dataclass(frozen=True)
class WalkedFile:
    path: Path
    relative_path: str
    size_bytes: int
    mtime: float


@dataclass
class CloneResult:
    local_path: Path
    commit_sha: str
    default_branch: str | None
    reused_existing: bool


class RepositorySizeError(ValueError):
    pass


def repo_storage_path(settings: Settings, owner: str, name: str) -> Path:
    base = settings.repository_storage.resolve()
    return ensure_within_root(base, base / owner / name)


def _load_gitignore_spec(root: Path):
    if pathspec is None:
        return None
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return None
    try:
        lines = gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
        return pathspec.PathSpec.from_lines("gitignore", lines)
    except OSError:
        return None


def clone_or_update_repository(
    *,
    owner: str,
    name: str,
    clone_url: str,
    commit_sha: str | None = None,
    settings: Settings | None = None,
) -> CloneResult:
    """
    Clone a repository into REPOSITORY_STORAGE or fetch/reset if already present.
    """
    cfg = settings or get_settings()
    dest = repo_storage_path(cfg, owner, name)
    dest.parent.mkdir(parents=True, exist_ok=True)

    reused = False
    try:
        if dest.exists() and (dest / ".git").exists():
            reused = True
            repo = Repo(str(dest))
            origin = repo.remotes.origin
            origin.fetch(prune=True)
            if commit_sha:
                repo.git.checkout("--force", commit_sha)
            else:
                try:
                    repo.git.pull("--ff-only")
                except GitCommandError:
                    logger.info("ff-only pull failed for %s/%s; keeping local HEAD", owner, name)
        else:
            if dest.exists():
                shutil.rmtree(dest)
            # Shallow clone for speed; deepen if a specific SHA is required.
            if commit_sha:
                repo = Repo.clone_from(clone_url, str(dest))
                try:
                    repo.git.checkout("--force", commit_sha)
                except GitCommandError as exc:
                    raise RuntimeError(
                        f"Could not checkout commit {commit_sha}: {exc}"
                    ) from exc
            else:
                repo = Repo.clone_from(clone_url, str(dest), depth=1)
    except (GitCommandError, InvalidGitRepositoryError) as exc:
        raise RuntimeError(f"Failed to clone/update {owner}/{name}: {exc}") from exc

    total = _directory_size_bytes(dest)
    max_bytes = cfg.max_repository_size_mb * 1024 * 1024
    if total > max_bytes:
        shutil.rmtree(dest, ignore_errors=True)
        raise RepositorySizeError(
            f"Repository exceeds MAX_REPOSITORY_SIZE_MB ({cfg.max_repository_size_mb} MB)"
        )

    head_sha = repo.head.commit.hexsha
    branch = None
    try:
        branch = repo.active_branch.name
    except TypeError:
        branch = None

    return CloneResult(
        local_path=dest,
        commit_sha=head_sha,
        default_branch=branch,
        reused_existing=reused,
    )


def _directory_size_bytes(root: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os_walk_filtered(root):
        for name in filenames:
            fp = Path(dirpath) / name
            try:
                total += fp.stat().st_size
            except OSError:
                continue
    return total


def os_walk_filtered(root: Path):
    """os.walk that prunes DEFAULT_EXCLUDE_DIRS in-place."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in DEFAULT_EXCLUDE_DIRS and d != ".git"
        ]
        yield dirpath, dirnames, filenames


def walk_repository_files(
    root: Path,
    *,
    max_file_bytes: int = 1_000_000,
) -> list[WalkedFile]:
    """
    Walk repository files safely.

    Honors .gitignore when `pathspec` is installed; always skips default exclude dirs,
    binaries, secrets-like names, and oversized files.
    """
    root = root.resolve()
    spec = _load_gitignore_spec(root)
    results: list[WalkedFile] = []

    for dirpath, _dirnames, filenames in os_walk_filtered(root):
        for filename in filenames:
            path = Path(dirpath) / filename
            try:
                ensure_within_root(root, path)
            except Exception:
                continue
            rel = safe_relative_path(root, path)
            if spec is not None and spec.match_file(rel):
                continue
            skip, _reason = should_skip_file(path, max_file_bytes=max_file_bytes)
            if skip:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            results.append(
                WalkedFile(
                    path=path,
                    relative_path=rel,
                    size_bytes=st.st_size,
                    mtime=st.st_mtime,
                )
            )
    return results
