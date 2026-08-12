"""Safe repository walker tests."""

from __future__ import annotations

from pathlib import Path

from issuepilot.indexing.clone import walk_repository_files


def test_walk_skips_excluded_and_gitignore(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.js").write_text("module.exports=1\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (tmp_path / "ignored.txt").write_text("secret-ish\n", encoding="utf-8")
    (tmp_path / "keep.md").write_text("# keep\n", encoding="utf-8")
    (tmp_path / ".env").write_text("X=1\n", encoding="utf-8")

    files = walk_repository_files(tmp_path)
    rels = {f.relative_path for f in files}
    assert "src/app.py" in rels
    assert "keep.md" in rels
    assert "node_modules/pkg.js" not in rels
    assert "ignored.txt" not in rels
    assert ".env" not in rels
