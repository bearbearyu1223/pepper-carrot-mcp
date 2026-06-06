"""A thin MCP server wrapping the deployed Pepper & Carrot RAG app.

Exposes two tools — `search` (retrieval) and `ask` (full pipeline) — plus comic
resources and one prompt. Holds no domain logic; forwards JSON and accumulates
one SSE stream. See docs/DESIGN.md.
"""
