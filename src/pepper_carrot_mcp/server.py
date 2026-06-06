"""FastMCP server wiring + entrypoint.

Registers the two tools, three resources, and one prompt on a FastMCP instance
and serves them over Streamable HTTP at `/mcp`. The functions themselves live in
`tools`/`resources`/`prompts`; here we only attach them — so this module stays a
registration manifest, and the logic stays independently testable.
"""

from __future__ import annotations

from fastmcp import FastMCP

from . import prompts, resources, tools
from .config import get_config

mcp: FastMCP = FastMCP("pepper-carrot")

# Tools — the two eval instruments.
mcp.tool()(tools.search)
mcp.tool()(tools.ask)

# Resources — read-only comic content (connector demo).
mcp.resource("episodes://catalog")(resources.episodes_catalog)
mcp.resource("episode://{slug}")(resources.episode_detail)
mcp.resource("worldgraph://{slug}/{page}")(resources.world_graph)

# Prompt — the spoiler-safe reading contract.
mcp.prompt()(prompts.reading_companion)


def main() -> None:
    """Serve over Streamable HTTP (authless; public CC BY data)."""
    cfg = get_config()
    mcp.run(transport="http", host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()
