"""Dependency graph unit tests."""

from __future__ import annotations

from issuepilot.graph import (
    DependencyGraph,
    extract_python_import_edges,
    infer_test_edges,
)


def test_extract_imports_and_inherit() -> None:
    source = (
        "import os\n"
        "from auth.tokens import refresh\n"
        "class Handler(BaseHandler):\n"
        "    pass\n"
    )
    edges = extract_python_import_edges("src/auth/handler.py", source)
    types = {e.edge_type for e in edges}
    assert "import" in types
    assert "inherit" in types
    assert any(e.target_symbol and "refresh" in e.target_symbol for e in edges)


def test_infer_test_edges() -> None:
    edges = infer_test_edges("tests/test_callback.py", ["handle_callback"])
    assert edges
    assert edges[0].edge_type == "test"


def test_graph_neighbors() -> None:
    g = DependencyGraph()
    from issuepilot.graph import GraphEdge

    g.add_edge(
        GraphEdge(
            source_symbol="handler",
            source_file="a.py",
            target_symbol="tokens",
            target_file="b.py",
            edge_type="import",
        )
    )
    outs = g.neighbors("a.py", "handler", direction="out")
    assert outs
    assert outs[0]["symbol"] == "tokens"
