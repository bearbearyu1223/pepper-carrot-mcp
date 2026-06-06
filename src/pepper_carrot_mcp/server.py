"""FastMCP server wiring + entrypoint.

Registers the two tools, three resources, and one prompt on a FastMCP instance
and serves them over Streamable HTTP at `/mcp`. The functions themselves live in
`tools`/`resources`/`prompts`; here we only attach them — so this module stays a
registration manifest, and the logic stays independently testable.

`http_app(stateless_http=True)` is deliberate: stateless mode makes each HTTP
request self-contained, so the server survives running behind a load balancer
across multiple machines / autoscaling without sticky sessions. (The default
stateful mode keeps per-session state in one process's memory, so a follow-up
request routed to a different replica fails with "Session terminated".)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp import FastMCP

from . import prompts, resources, tools
from .config import get_config

if TYPE_CHECKING:
    from starlette.applications import Starlette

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

# Module-level ASGI app, served at /mcp over Streamable HTTP. Stateless so it
# scales horizontally; authless (public CC BY data).
app: Starlette = mcp.http_app(stateless_http=True)


def main() -> None:
    """Run the ASGI app under uvicorn (the container entrypoint)."""
    import uvicorn

    cfg = get_config()
    uvicorn.run(app, host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()
