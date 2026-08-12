"""Optional MCP server exposing IssuePilot tools to external AI clients.

The core REST app works without MCP. This module is an optional sidecar.

Why MCP exists:
- Lets Cursor/Claude Desktop/other MCP clients call search/plan tools directly
- Differs from REST: tool-oriented, resource-oriented protocol for agent hosts
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def run() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise SystemExit(
            "MCP extras not installed. Run: pip install -e \".[mcp]\""
        ) from exc

    mcp = FastMCP("IssuePilot")

    @mcp.tool()
    def search_code(repository_id: int, query: str) -> str:
        """Search indexed repository code (use REST /search for full hybrid results)."""
        return (
            f"Use POST /api/repositories/{repository_id}/search "
            f"with queries=['{query}']. MCP thin wrapper — prefer REST in v0.1."
        )

    @mcp.tool()
    def get_implementation_plan(analysis_id: int) -> str:
        """Fetch a stored implementation plan by analysis id."""
        return f"Use GET /api/analyses/{analysis_id}/plan"

    @mcp.resource("issuepilot://health")
    def health() -> str:
        return "IssuePilot MCP sidecar is running. Core app: GET /api/health"

    logger.info("Starting IssuePilot MCP server")
    mcp.run()


if __name__ == "__main__":
    run()
